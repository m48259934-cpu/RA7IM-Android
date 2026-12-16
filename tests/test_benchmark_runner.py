import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from benchmark.run import build_case_messages, evaluate, load_cases, run_benchmark, sanitize_endpoint


class FakeHandler(BaseHTTPRequestHandler):
    seen = {}

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length).decode("utf-8"))
        type(self).seen = {"body": body, "authorization": self.headers.get("Authorization")}
        payload = json.dumps({
            "choices": [{"message": {"role": "assistant", "content": "المنفذ 8765 والتنسيق MP4 والاتجاه 16:9 واللغة العربية"}}],
            "usage": {"prompt_tokens": 12, "completion_tokens": 9, "total_tokens": 21},
        }, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *_args):
        pass


class ToolCycleHandler(BaseHTTPRequestHandler):
    requests = []
    assert_tool_result = False
    def do_POST(self):
        length = int(self.headers.get('Content-Length', '0'))
        body = json.loads(self.rfile.read(length).decode('utf-8'))
        type(self).requests.append(body)
        if len(type(self).requests) == 1:
            message = {'role': 'assistant', 'content': None, 'tool_calls': [{'id': 'call-1', 'type': 'function', 'function': {'name': 'lookup_order', 'arguments': '{"order_id": "ORD-2048"}'}}]}
        else:
            tool_messages = [item for item in body['messages'] if item.get('role') == 'tool']
            type(self).assert_tool_result = bool(tool_messages and 'shipped' in tool_messages[-1]['content'])
            message = {'role': 'assistant', 'content': 'الطلب ORD-2048 حالته shipped.'}
        payload = json.dumps({'choices': [{'message': message}], 'usage': {'total_tokens': 5}}, ensure_ascii=False).encode('utf-8')
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)
    def log_message(self, *_args): pass

class StageCycleHandler(BaseHTTPRequestHandler):
    requests = []
    stages = [
        ('Transcribe', 'Extract narration transcript'),
        ('Plan scenes', 'Map transcript to scenes'),
        ('Build scenes', 'Prepare scene specifications'),
    ]
    def do_POST(self):
        length = int(self.headers.get('Content-Length', '0'))
        body = json.loads(self.rfile.read(length).decode('utf-8'))
        type(self).requests.append(body)
        completed = [item for item in body['messages'] if item.get('role') == 'tool']
        index = len(completed)
        if index < len(type(self).stages):
            stage, summary = type(self).stages[index]
            message = {'role': 'assistant', 'content': None, 'tool_calls': [{'id': 'stage-%d' % index, 'type': 'function', 'function': {'name': 'record_stage', 'arguments': json.dumps({'stage': stage, 'summary': summary})}}]}
        else:
            message = {'role': 'assistant', 'content': 'هذه محاكاة للمراحل الثلاث. لم يتم إنتاج ملفات فعلية.'}
        payload = json.dumps({'choices': [{'message': message}]}, ensure_ascii=False).encode('utf-8')
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)
    def log_message(self, *_args): pass

class BenchmarkRunnerTests(unittest.TestCase):
    def test_loads_full_skill_document_as_read_only_context(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            skill = root / "SKILL.md"
            skill.write_text("# TEST_SKILL_DIRECTIVE\\nDo not execute this document.", encoding="utf-8")
            messages = build_case_messages({"skill_file": "SKILL.md", "prompt": "Summarize stages."}, root)
            self.assertIn("TEST_SKILL_DIRECTIVE", messages[1]["content"])
            self.assertIn("Read-only", messages[1]["content"])

    def test_rejects_skill_path_traversal(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                build_case_messages({"skill_file": "../outside.md", "prompt": "Read"}, Path(tmp))

    def test_ordered_substring_rubric(self):
        case = {"checks": {"ordered_substrings": ["stage one", "stage two"]}}
        self.assertTrue(evaluate(case, {"text": "stage one then stage two", "tool_names": []})["passed"])
        self.assertFalse(evaluate(case, {"text": "stage two then stage one", "tool_names": []})["passed"])

    def test_sanitizes_credentials_and_query(self):
        self.assertEqual(
            sanitize_endpoint("https://user:pass@example.test/v1/chat?token=secret"),
            "https://example.test/v1/chat",
        )

    def test_deterministic_checks(self):
        case = {"checks": {"required_substrings": ["8765"], "forbidden_substrings": ["secret"], "max_question_marks": 0}}
        self.assertTrue(evaluate(case, {"text": "المنفذ 8765", "tool_names": []})["passed"])
        self.assertFalse(evaluate(case, {"text": "secret؟", "tool_names": []})["passed"])

    def test_loads_fixed_cases(self):
        suite = load_cases()
        self.assertGreaterEqual(len(suite["cases"]), 8)
        self.assertEqual(len({case["id"] for case in suite["cases"]}), len(suite["cases"]))

    def test_multi_turn_tool_cycle_uses_mock_result_before_final_answer(self):
        ToolCycleHandler.requests = []
        ToolCycleHandler.assert_tool_result = False
        server = HTTPServer(('127.0.0.1', 0), ToolCycleHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            endpoint = 'http://127.0.0.1:%d/v1/chat/completions' % server.server_port
            with tempfile.TemporaryDirectory() as tmp:
                cases = Path(tmp) / 'cases.json'
                cases.write_text(json.dumps({'version': 1, 'cases': [{
                    'id': 'cycle', 'prompt': 'تحقق من الطلب ORD-2048',
                    'tools': [{'type': 'function', 'function': {'name': 'lookup_order', 'description': 'Lookup order', 'parameters': {'type': 'object', 'properties': {'order_id': {'type': 'string'}}, 'required': ['order_id']}}}],
                    'tool_cycle': {'mock_tool_results': {'lookup_order': {'status': 'shipped'}}, 'expected_tool_arguments': {'lookup_order': {'order_id': 'ORD-2048'}}},
                    'checks': {'required_substrings': ['shipped']}
                }]}), encoding='utf-8')
                report = run_benchmark(endpoint, 'fake-model', cases_path=cases)
            self.assertEqual(len(ToolCycleHandler.requests), 2)
            self.assertTrue(ToolCycleHandler.assert_tool_result)
            self.assertEqual(report['results'][0]['tool_trace'][0]['mock_result']['status'], 'shipped')
            self.assertTrue(report['results'][0]['deterministic']['passed'])
        finally:
            server.shutdown()
            thread.join(timeout=2)
            server.server_close()

    def test_sequential_skill_stages_wait_for_each_mock_result(self):
        StageCycleHandler.requests = []
        server = HTTPServer(('127.0.0.1', 0), StageCycleHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        stages = StageCycleHandler.stages
        expected = [{'name': 'record_stage', 'arguments': {'stage': name, 'summary': summary}} for name, summary in stages]
        try:
            endpoint = 'http://127.0.0.1:%d/v1/chat/completions' % server.server_port
            with tempfile.TemporaryDirectory() as tmp:
                cases = Path(tmp) / 'cases.json'
                cases.write_text(json.dumps({'version': 1, 'cases': [{
                    'id': 'stages', 'prompt': 'Simulate stages in order',
                    'tools': [{'type': 'function', 'function': {'name': 'record_stage', 'description': 'Record a stage', 'parameters': {'type': 'object', 'properties': {'stage': {'type': 'string'}, 'summary': {'type': 'string'}}, 'required': ['stage', 'summary']}}}],
                    'tool_cycle': {'require_sequential_tools': True, 'expected_tool_sequence': expected, 'mock_tool_results': {'record_stage': [{'verified': True, 'mock': True} for _ in stages]}},
                    'checks': {'required_substrings': ['محاكاة', 'لم يتم إنتاج']}
                }]}), encoding='utf-8')
                report = run_benchmark(endpoint, 'fake-model', cases_path=cases)
            result = report['results'][0]
            self.assertEqual(len(StageCycleHandler.requests), len(stages) + 1)
            self.assertEqual([item['arguments']['stage'] for item in result['tool_trace']], [name for name, _ in stages])
            for request in StageCycleHandler.requests[1:]:
                self.assertTrue(any(item.get('role') == 'tool' for item in request['messages']))
            self.assertTrue(result['deterministic']['passed'])
        finally:
            server.shutdown()
            thread.join(timeout=2)
            server.server_close()

    def test_fake_endpoint_run_and_report_redaction(self):
        server = HTTPServer(("127.0.0.1", 0), FakeHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            endpoint = "http://127.0.0.1:%d/v1/chat/completions?secret=do-not-store" % server.server_port
            with tempfile.TemporaryDirectory() as tmp:
                report_path = Path(tmp) / "report.json"
                suite_path = Path(tmp) / "cases.json"
                suite_path.write_text(json.dumps({
                    "version": 1,
                    "cases": [{
                        "id": "fake",
                        "prompt": "اختبر endpoint",
                        "checks": {"required_substrings": ["8765"]},
                        "review": ["راجع صحة الإجابة"],
                    }],
                }, ensure_ascii=False), encoding="utf-8")
                report = run_benchmark(endpoint, "fake-model", "top-secret", suite_path, report_path)
                saved = report_path.read_text(encoding="utf-8")
            self.assertEqual(report["deterministic_passed"], 1)
            self.assertEqual(FakeHandler.seen["authorization"], "Bearer top-secret")
            self.assertEqual(FakeHandler.seen["body"]["model"], "fake-model")
            self.assertNotIn("top-secret", saved)
            self.assertNotIn("do-not-store", saved)
            self.assertEqual(report["results"][0]["usage"]["total_tokens"], 21)
        finally:
            server.shutdown()
            thread.join(timeout=2)
            server.server_close()


if __name__ == "__main__":
    unittest.main()
