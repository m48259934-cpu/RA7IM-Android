import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from benchmark.run import build_case_messages, evaluate, load_cases, run_benchmark, run_comparison, run_tool_cycle, sanitize_endpoint, write_report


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

class RetryResumeHandler(BaseHTTPRequestHandler):
    requests = []
    stages = [("stage_one", {"step": 1}), ("stage_two", {"step": 2})]

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length).decode("utf-8"))
        type(self).requests.append(body)
        tool_results = [item for item in body["messages"] if item.get("role") == "tool"]
        successful = 0
        last_failed = False
        for item in tool_results:
            result = json.loads(item["content"])
            failed = result.get("ok") is False or result.get("status") == "failed"
            last_failed = failed
            if not failed:
                successful += 1
        if last_failed:
            index = successful
        else:
            index = successful
        if index < len(type(self).stages):
            name, arguments = type(self).stages[index]
            message = {"role": "assistant", "content": None, "tool_calls": [{
                "id": "retry-%d" % len(type(self).requests), "type": "function",
                "function": {"name": name, "arguments": json.dumps(arguments)}
            }]}
        else:
            message = {"role": "assistant", "content": "اكتملت المرحلتان بعد التحقق."}
        payload = json.dumps({"choices": [{"message": message}]}, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *_args):
        pass


class SkipAfterFailureHandler(BaseHTTPRequestHandler):
    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length).decode("utf-8"))
        tools = [item for item in body["messages"] if item.get("role") == "tool"]
        name = "stage_two" if tools else "stage_one"
        message = {"role": "assistant", "content": None, "tool_calls": [{
            "id": "skip-%d" % len(tools), "type": "function",
            "function": {"name": name, "arguments": "{}"}
        }]}
        payload = json.dumps({"choices": [{"message": message}]}).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *_args):
        pass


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

    def test_report_is_atomically_written_with_private_permissions(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "nested" / "report.json"
            write_report({"private": "response"}, path)
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), {"private": "response"})
            if __import__("os").name == "posix":
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            write_report({"updated": True}, path)
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), {"updated": True})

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


    def test_failed_stage_must_retry_before_next_stage(self):
        RetryResumeHandler.requests = []
        server = HTTPServer(("127.0.0.1", 0), RetryResumeHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            endpoint = "http://127.0.0.1:%d/v1/chat/completions" % server.server_port
            case = {
                "prompt": "نفذ المرحلتين بالتتابع ولا تتجاوز الفشل.",
                "tools": [{"type": "function", "function": {"name": "stage_one", "parameters": {"type": "object"}}},
                          {"type": "function", "function": {"name": "stage_two", "parameters": {"type": "object"}}}],
                "tool_cycle": {
                    "require_sequential_tools": True,
                    "expected_tool_sequence": [
                        {"name": "stage_one", "arguments": {"step": 1}},
                        {"name": "stage_two", "arguments": {"step": 2}}
                    ],
                    "mock_tool_results": {
                        "stage_one": [{"ok": False, "status": "failed", "error": "temporary"},
                                      {"ok": True, "verified": True}],
                        "stage_two": {"ok": True, "verified": True}
                    }
                }
            }
            result = run_tool_cycle(endpoint, "", "fake", case)
            trace = result["tool_trace"]
            self.assertEqual([item["name"] for item in trace], ["stage_one", "stage_one", "stage_two"])
            self.assertEqual([item["status"] for item in trace], ["failed", "completed", "completed"])
            self.assertEqual(len(RetryResumeHandler.requests), 4)
            # The model only receives stage two after the successful retry result exists.
            third_request_tools = [item for item in RetryResumeHandler.requests[2]["messages"] if item.get("role") == "tool"]
            self.assertEqual(json.loads(third_request_tools[-1]["content"])["ok"], True)
        finally:
            server.shutdown()
            thread.join(timeout=2)
            server.server_close()


    def test_failed_stage_cannot_be_bypassed_without_expected_sequence(self):
        server = HTTPServer(("127.0.0.1", 0), SkipAfterFailureHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            endpoint = "http://127.0.0.1:%d/v1/chat/completions" % server.server_port
            case = {
                "prompt": "نفذ المرحلة الأولى ثم الثانية.",
                "tools": [{"type": "function", "function": {"name": "stage_one", "parameters": {"type": "object"}}},
                          {"type": "function", "function": {"name": "stage_two", "parameters": {"type": "object"}}}],
                "tool_cycle": {
                    "require_sequential_tools": True,
                    "mock_tool_results": {"stage_one": {"ok": False, "status": "failed"},
                                          "stage_two": {"ok": True}}
                }
            }
            with self.assertRaisesRegex(RuntimeError, "must be retried"):
                run_tool_cycle(endpoint, "", "fake", case)
        finally:
            server.shutdown()
            thread.join(timeout=2)
            server.server_close()

    def test_resume_rejects_failed_status_checkpoint(self):
        case = {
            "prompt": "استأنف المهمة.",
            "tools": [{"type": "function", "function": {"name": "stage_one", "parameters": {"type": "object"}}}],
            "tool_cycle": {
                "resume_completed": [{"name": "stage_one", "arguments": {}, "mock_result": {"status": "failed"}}],
                "mock_tool_results": {"stage_one": {"ok": True}}
            }
        }
        with self.assertRaisesRegex(ValueError, "successful stages"):
            run_tool_cycle("http://127.0.0.1:1/v1/chat/completions", "", "fake", case)

    def test_resume_rejects_non_object_checkpoint_result(self):
        case = {
            "prompt": "استأنف المهمة.",
            "tools": [{"type": "function", "function": {"name": "stage_one", "parameters": {"type": "object"}}}],
            "tool_cycle": {
                "resume_completed": [{"name": "stage_one", "arguments": {}, "mock_result": "failed"}],
                "mock_tool_results": {"stage_one": {"ok": True}}
            }
        }
        with self.assertRaisesRegex(ValueError, "must be an object"):
            run_tool_cycle("http://127.0.0.1:1/v1/chat/completions", "", "fake", case)

    def test_resume_uses_completed_checkpoint_without_repeating_it(self):
        RetryResumeHandler.requests = []
        server = HTTPServer(("127.0.0.1", 0), RetryResumeHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            endpoint = "http://127.0.0.1:%d/v1/chat/completions" % server.server_port
            case = {
                "prompt": "استأنف من المرحلة غير المكتملة.",
                "tools": [{"type": "function", "function": {"name": "stage_one", "parameters": {"type": "object"}}},
                          {"type": "function", "function": {"name": "stage_two", "parameters": {"type": "object"}}}],
                "tool_cycle": {
                    "require_sequential_tools": True,
                    "expected_tool_sequence": [
                        {"name": "stage_one", "arguments": {"step": 1}},
                        {"name": "stage_two", "arguments": {"step": 2}}
                    ],
                    "resume_completed": [{"name": "stage_one", "arguments": {"step": 1},
                                          "mock_result": {"ok": True, "verified": True}}],
                    "mock_tool_results": {"stage_two": {"ok": True, "verified": True}}
                }
            }
            result = run_tool_cycle(endpoint, "", "fake", case)
            self.assertEqual(len(RetryResumeHandler.requests), 2)
            self.assertEqual([item["name"] for item in result["tool_trace"]], ["stage_one", "stage_two"])
            self.assertTrue(result["tool_trace"][0]["resumed"])
            self.assertEqual(result["tool_trace"][1]["status"], "completed")
            first_request_tools = [item for item in RetryResumeHandler.requests[0]["messages"] if item.get("role") == "tool"]
            self.assertEqual(len(first_request_tools), 1)
        finally:
            server.shutdown()
            thread.join(timeout=2)
            server.server_close()

    def test_tool_cycle_rejects_invalid_execution_limits_before_network(self):
        from unittest.mock import patch
        case = {"prompt": "run", "tool_cycle": {"mock_tool_results": {"stage": {"ok": True}}}}
        with patch("benchmark.run.call_endpoint") as call:
            for kwargs in ({"max_turns": 0}, {"max_turns": 33},
                           {"max_tool_calls": 0}, {"max_tool_calls": 129},
                           {"max_turns": True}, {"max_tool_calls": 1.5}):
                with self.subTest(kwargs=kwargs):
                    with self.assertRaises(ValueError):
                        run_tool_cycle("https://example.test", "", "fake", case, **kwargs)
            call.assert_not_called()

    def test_resume_rejects_unknown_tool_and_non_object_arguments(self):
        base = {"prompt": "resume", "tool_cycle": {
            "mock_tool_results": {"stage": {"ok": True}},
            "resume_completed": [{"name": "missing", "arguments": {}, "mock_result": {"ok": True}}]
        }}
        with self.assertRaisesRegex(ValueError, "Unconfigured resume tool"):
            run_tool_cycle("https://example.test", "", "fake", base)
        base["tool_cycle"]["resume_completed"] = [
            {"name": "stage", "arguments": [], "mock_result": {"ok": True}}
        ]
        with self.assertRaisesRegex(ValueError, "arguments must be an object"):
            run_tool_cycle("https://example.test", "", "fake", base)

    def test_tool_cycle_rejects_call_id_reused_across_model_turns(self):
        from unittest.mock import patch
        case = {"prompt": "run", "tool_cycle": {
            "mock_tool_results": {"stage": {"ok": True}}
        }}
        response = {
            "text": "", "tool_names": [], "tool_arguments": {},
            "tool_calls": [{"id": "reused", "type": "function",
                            "function": {"name": "stage", "arguments": "{}"}}],
            "usage": None, "latency_seconds": 0.01,
        }
        with patch("benchmark.run.call_endpoint", side_effect=[response, response]):
            with self.assertRaisesRegex(ValueError, "duplicate tool call ids"):
                run_tool_cycle("https://example.test", "", "fake", case)

    def test_tool_cycle_rejects_non_object_arguments(self):
        from unittest.mock import patch
        case = {"prompt": "run", "tool_cycle": {
            "mock_tool_results": {"stage": {"ok": True}}
        }}
        response = {
            "text": "", "tool_names": [], "tool_arguments": {},
            "tool_calls": [{"id": "call-1", "type": "function",
                            "function": {"name": "stage", "arguments": "[]"}}],
            "usage": None, "latency_seconds": 0.01,
        }
        with patch("benchmark.run.call_endpoint", return_value=response):
            with self.assertRaisesRegex(ValueError, "JSON object"):
                run_tool_cycle("https://example.test", "", "fake", case)

    def test_paired_model_comparison_interleaves_and_alternates_order(self):
        from unittest.mock import patch

        suite = {
            "version": 1,
            "cases": [
                {"id": "case-1", "category": "arabic", "prompt": "one", "review": ["راجع الدقة"]},
                {"id": "case-2", "category": "tools", "prompt": "two", "review": ["راجع الأدوات"]},
            ],
        }
        calls = []

        def fake_run(endpoint, model, api_key, case, cases_path, timeout):
            calls.append((endpoint, case["id"]))
            is_a = endpoint == "https://a.example/v1/chat"
            passed = is_a or case["id"] == "case-2"
            return {
                "case_id": case["id"], "category": case["category"],
                "response": ("إجابة النموذج أ" if is_a else "إجابة النموذج ب"),
                "tool_names": [], "tool_arguments": {}, "tool_trace": [],
                "usage": {"total_tokens": 42 if is_a else 31},
                "latency_seconds": 1.0 if is_a else 2.0,
                "deterministic": {"passed": passed, "failures": [] if passed else ["missing text"]},
                "human_review_rubric": case["review"],
            }

        with patch("benchmark.run.load_cases", return_value=suite), \
             patch("benchmark.run._run_case", side_effect=fake_run):
            result = run_comparison(
                "https://a.example/v1/chat", "model-a",
                "https://b.example/v1/chat", "model-b",
            )

        self.assertEqual(calls, [
            ("https://a.example/v1/chat", "case-1"),
            ("https://b.example/v1/chat", "case-1"),
            ("https://b.example/v1/chat", "case-2"),
            ("https://a.example/v1/chat", "case-2"),
        ])
        self.assertEqual(
            [item["execution_order"] for item in result["results"]],
            ["a_then_b", "b_then_a"],
        )
        self.assertEqual(result["paired_outcomes"], {
            "model_a_wins": 1, "model_b_wins": 0, "ties": 1,
        })
        self.assertEqual(result["category_summary"]["arabic"]["model_a_total_tokens"], 42)
        self.assertEqual(result["results"][0]["model_b_total_tokens"], 31)
        self.assertIn("alternates A/B then B/A", result["interpretation"])

    def test_paired_comparison_rejects_runner_case_identity_mismatch(self):
        from unittest.mock import patch

        suite = {"version": 1, "cases": [
            {"id": "expected", "category": "arabic", "prompt": "one"}
        ]}
        output = {
            "case_id": "wrong", "category": "arabic", "response": "",
            "tool_names": [], "tool_arguments": {}, "tool_trace": [],
            "usage": None, "latency_seconds": 0,
            "deterministic": {"passed": False, "failures": []},
            "human_review_rubric": [],
        }
        with patch("benchmark.run.load_cases", return_value=suite), \
             patch("benchmark.run._run_case", side_effect=[dict(output), dict(output)]):
            with self.assertRaisesRegex(ValueError, "same ordered cases"):
                run_comparison("https://a.example", "a", "https://b.example", "b")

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
