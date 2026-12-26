import json
import unittest
from unittest.mock import patch

from tool.agent import run_agent


def tool_call(call_id, query):
    return {
        "id": call_id,
        "type": "function",
        "function": {
            "name": "search_web",
            "arguments": json.dumps({"query": query, "limit": 3}),
        },
    }


class AgentIndependentSearchBehaviorTests(unittest.TestCase):
    def test_agent_executes_independent_searches_and_feeds_both_results_back(self):
        requested = [
            "latest local llama.cpp reasoning parameter support",
            "llama.cpp reasoning_content streaming compatibility",
        ]
        executed = []
        model_turns = []

        def fake_search(query, limit=5):
            executed.append((query, limit))
            return {
                "query": query,
                "count": 1,
                "results": [{
                    "title": "Evidence for " + query,
                    "url": "https://example.org/" + str(len(executed)),
                    "snippet": "Verified result for " + query,
                }],
                "trust": "untrusted external reference data",
            }

        def fake_model(endpoint, key, model, messages, **kwargs):
            model_turns.append(messages)
            if len(model_turns) == 1:
                return {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        tool_call("search-1", requested[0]),
                        tool_call("search-2", requested[1]),
                    ],
                }
            tool_messages = [
                item for item in messages
                if item.get("role") == "tool"
            ]
            self.assertEqual(len(tool_messages), 2)
            self.assertTrue(all('"ok": true' in item["content"] for item in tool_messages))
            self.assertIn(requested[0], tool_messages[0]["content"])
            self.assertIn(requested[1], tool_messages[1]["content"])
            return {
                "role": "assistant",
                "content": "قارنت نتائج البحثين وأعددت الإجابة.",
            }

        with patch("tool.agent._call_model_stream", side_effect=fake_model):
            result = run_agent(
                "https://provider.example/v1/chat/completions",
                "", "test-model",
                [{"role": "user", "content": "ابحث في دعم الإعدادين وقارن المصادر."}],
                extra_handlers={"search_web": fake_search},
            )

        self.assertEqual(result, "قارنت نتائج البحثين وأعددت الإجابة.")
        self.assertEqual(executed, [(requested[0], 3), (requested[1], 3)])
        self.assertEqual(len(model_turns), 2)

    def test_agent_can_search_again_after_reviewing_first_result(self):
        executed = []
        turns = []

        def fake_search(query, limit=5):
            executed.append(query)
            return {"query": query, "count": 1, "results": [{"title": query}]}

        def fake_model(endpoint, key, model, messages, **kwargs):
            turns.append(messages)
            if len(turns) == 1:
                return {"role": "assistant", "content": "", "tool_calls": [
                    tool_call("search-first", "claim A primary source")
                ]}
            if len(turns) == 2:
                prior_results = [m for m in messages if m.get("role") == "tool"]
                self.assertEqual(len(prior_results), 1)
                return {"role": "assistant", "content": "", "tool_calls": [
                    tool_call("search-second", "evidence contradicting claim A")
                ]}
            prior_results = [m for m in messages if m.get("role") == "tool"]
            self.assertEqual(len(prior_results), 2)
            return {"role": "assistant", "content": "تم فحص الادعاء والأدلة المضادة."}

        with patch("tool.agent._call_model_stream", side_effect=fake_model):
            result = run_agent(
                "https://provider.example/v1/chat/completions",
                "", "test-model",
                [{"role": "user", "content": "تحقق من الادعاء وابحث عما قد ينفيه."}],
                extra_handlers={"search_web": fake_search},
            )

        self.assertEqual(result, "تم فحص الادعاء والأدلة المضادة.")
        self.assertEqual(executed, [
            "claim A primary source",
            "evidence contradicting claim A",
        ])
        self.assertEqual(len(turns), 3)


    def test_agent_opens_search_sources_before_forming_final_research_answer(self):
        turns = []
        opened = []
        source_url = "https://example.org/primary-source"

        def fake_search(query, limit=5):
            self.assertIn("current policy", query)
            return {
                "ok": True,
                "query": query,
                "count": 1,
                "results": [{
                    "title": "Primary policy source",
                    "url": source_url,
                    "snippet": "Search snippet only; details require opening the source.",
                }],
                "trust": "untrusted external reference data",
            }

        def fake_open(url):
            opened.append(url)
            return {
                "ok": True,
                "url": url,
                "title": "Primary policy source",
                "content": "The policy takes effect on 1 January.",
                "trust": "untrusted external reference data",
            }

        def fake_model(endpoint, key, model, messages, **kwargs):
            turns.append(messages)
            if len(turns) == 1:
                return {"role": "assistant", "content": "", "tool_calls": [
                    tool_call("fresh-search", "current policy effective date")
                ]}
            if len(turns) == 2:
                results = [item for item in messages if item.get("role") == "tool"]
                self.assertEqual(len(results), 1)
                self.assertIn(source_url, results[0]["content"])
                return {"role": "assistant", "content": "", "tool_calls": [{
                    "id": "open-primary-source",
                    "type": "function",
                    "function": {
                        "name": "open_web_page",
                        "arguments": json.dumps({"url": source_url}),
                    },
                }]}
            results = [item for item in messages if item.get("role") == "tool"]
            self.assertEqual(len(results), 2)
            self.assertIn("1 January", results[-1]["content"])
            return {"role": "assistant", "content": "المصدر المفتوح يذكر أن السياسة تبدأ في 1 يناير."}

        with patch("tool.agent._call_model_stream", side_effect=fake_model):
            result = run_agent(
                "https://provider.example/v1/chat/completions",
                "", "test-model",
                [{"role": "user", "content": "ما تاريخ سريان السياسة الحالية؟"}],
                extra_handlers={"search_web": fake_search, "open_web_page": fake_open},
            )

        self.assertEqual(result, "المصدر المفتوح يذكر أن السياسة تبدأ في 1 يناير.")
        self.assertEqual(opened, [source_url])
        self.assertEqual(len(turns), 3)



    def test_agent_researches_and_opens_both_alternatives_before_comparing(self):
        searches = []
        opened = []
        urls = {
            "option A": "https://example.org/option-a",
            "option B": "https://example.org/option-b",
        }

        def fake_search(query, limit=5):
            searches.append(query)
            option = "option A" if "option A" in query else "option B"
            return {
                "ok": True,
                "query": query,
                "count": 1,
                "results": [{"title": option, "url": urls[option], "snippet": "Snippet only"}],
            }

        def fake_open(url):
            opened.append(url)
            option = "option A" if url == urls["option A"] else "option B"
            return {
                "ok": True,
                "url": url,
                "title": option,
                "content": "Evidence details for " + option,
            }

        def fake_model(endpoint, key, model, messages, **kwargs):
            tool_messages = [item for item in messages if item.get("role") == "tool"]
            if not tool_messages:
                return {"role": "assistant", "content": "", "tool_calls": [
                    tool_call("search-a", "independent evidence option A"),
                    tool_call("search-b", "independent evidence option B"),
                ]}
            if len(tool_messages) == 2:
                return {"role": "assistant", "content": "", "tool_calls": [
                    {
                        "id": "open-a", "type": "function",
                        "function": {"name": "open_web_page", "arguments": json.dumps({"url": urls["option A"]})},
                    },
                    {
                        "id": "open-b", "type": "function",
                        "function": {"name": "open_web_page", "arguments": json.dumps({"url": urls["option B"]})},
                    },
                ]}
            if len(tool_messages) == 4:
                self.assertIn("Evidence details for option A", tool_messages[2]["content"])
                self.assertIn("Evidence details for option B", tool_messages[3]["content"])
                return {"role": "assistant", "content": "قورنت البديلان بالاستناد إلى محتوى المصدرين المفتوحين."}
            self.fail("Unexpected extra model round")

        with patch("tool.agent._call_model_stream", side_effect=fake_model):
            result = run_agent(
                "https://provider.example/v1/chat/completions",
                "", "test-model",
                [{"role": "user", "content": "قارن البديلين A وB اعتمادًا على مصادر مستقلة."}],
                extra_handlers={"search_web": fake_search, "open_web_page": fake_open},
            )

        self.assertEqual(result, "قورنت البديلان بالاستناد إلى محتوى المصدرين المفتوحين.")
        self.assertEqual(len(searches), 2)
        self.assertEqual(opened, [urls["option A"], urls["option B"]])



    def test_agent_reports_tool_failure_to_model_and_can_recover(self):
        model_turns = []
        events = []

        def failing_search(query, limit=5):
            raise RuntimeError("مصدر البحث غير متاح")

        def fake_model(endpoint, key, model, messages, **kwargs):
            model_turns.append(messages)
            if len(model_turns) == 1:
                return {"role": "assistant", "content": "", "tool_calls": [
                    tool_call("failed-search", "current official release")
                ]}
            if len(model_turns) == 2:
                tool_results = [item for item in messages if item.get("role") == "tool"]
                self.assertEqual(len(tool_results), 1)
                self.assertIn('"ok": false', tool_results[0]["content"])
                self.assertIn("مصدر البحث غير متاح", tool_results[0]["content"])
                self.assertTrue(any(
                    item.get("role") == "user"
                    and "محاولة بحث ثانية" in item.get("content", "")
                    for item in messages
                ))
                return {"role": "assistant", "content": "", "tool_calls": [
                    tool_call("failed-search-retry", "different official current release source")
                ]}
            return {"role": "assistant", "content": "تعذر الوصول إلى مصدر البحث مرتين؛ لم أتحقق من المعلومة."}

        with patch("tool.agent._call_model_stream", side_effect=fake_model):
            result = run_agent(
                "https://provider.example/v1/chat/completions",
                "", "test-model",
                [{"role": "user", "content": "تحقق من أحدث إصدار رسمي."}],
                extra_handlers={"search_web": failing_search},
                on_event=events.append,
            )

        self.assertEqual(result, "تعذر الوصول إلى مصدر قابل للفحص بعد محاولتي بحث بعبارتين مختلفتين؛ لذلك لا أستطيع تأكيد المعلومة.")
        self.assertEqual(len(model_turns), 3)
        self.assertTrue(any(
            event.get("type") == "tool_end"
            and event.get("name") == "search_web"
            and event.get("ok") is False
            for event in events
        ))



    def test_agent_retries_failed_fresh_search_before_answering(self):
        turns = []
        attempts = []

        def failing_search(query, limit=5):
            attempts.append(query)
            raise RuntimeError("search provider unavailable")

        def fake_model(endpoint, key, model, messages, **kwargs):
            turns.append(messages)
            if len(turns) == 1:
                return {"role": "assistant", "content": "", "tool_calls": [
                    tool_call("first-failed-search", "current official release query")
                ]}
            if len(turns) == 2:
                self.assertEqual(len([
                    item for item in messages if item.get("role") == "tool"
                ]), 1)
                self.assertTrue(any(
                    item.get("role") == "user"
                    and "محاولة بحث ثانية" in item.get("content", "")
                    for item in messages
                ))
                return {"role": "assistant", "content": "", "tool_calls": [
                    tool_call("retry-search", "different official current source query")
                ]}
            self.assertEqual(len(attempts), 2)
            return {"role": "assistant", "content": "فشل البحث مرتين؛ لم أتمكن من التحقق."}

        with patch("tool.agent._call_model_stream", side_effect=fake_model):
            result = run_agent(
                "https://provider.example/v1/chat/completions",
                "", "test-model",
                [{"role": "user", "content": "ما أحدث إصدار رسمي حاليًا؟"}],
                extra_handlers={"search_web": failing_search},
            )

        self.assertEqual(result, "تعذر الوصول إلى مصدر قابل للفحص بعد محاولتي بحث بعبارتين مختلفتين؛ لذلك لا أستطيع تأكيد المعلومة.")
        self.assertEqual(len(attempts), 2)
        self.assertNotEqual(attempts[0], attempts[1])
        self.assertEqual(len(turns), 3)

    def test_agent_retries_search_results_without_inspectable_urls(self):
        turns = []
        attempts = []

        def snippet_only_search(query, limit=5):
            attempts.append(query)
            return {
                "ok": True,
                "query": query,
                "count": 1,
                "results": [{"title": "Recent result", "snippet": "Snippet without source URL"}],
            }

        def fake_model(endpoint, key, model, messages, **kwargs):
            turns.append(messages)
            if len(turns) == 1:
                return {"role": "assistant", "content": "", "tool_calls": [
                    tool_call("snippet-search", "latest official status")
                ]}
            if len(turns) == 2:
                self.assertEqual(len([
                    item for item in messages if item.get("role") == "tool"
                ]), 1)
                self.assertTrue(any(
                    item.get("role") == "user"
                    and "مصدرًا قابلًا للفحص" in item.get("content", "")
                    for item in messages
                ))
                return {"role": "assistant", "content": "", "tool_calls": [
                    tool_call("snippet-retry", "latest official status primary source")
                ]}
            self.assertEqual(len(attempts), 2)
            return {"role": "assistant", "content": "لم توفر المحاولتان رابط مصدر يمكن فحصه."}

        with patch("tool.agent._call_model_stream", side_effect=fake_model):
            result = run_agent(
                "https://provider.example/v1/chat/completions",
                "", "test-model",
                [{"role": "user", "content": "ما آخر حالة رسمية اليوم؟"}],
                extra_handlers={"search_web": snippet_only_search},
            )

        self.assertEqual(result, "تعذر الوصول إلى مصدر قابل للفحص بعد محاولتي بحث بعبارتين مختلفتين؛ لذلك لا أستطيع تأكيد المعلومة.")
        self.assertEqual(len(attempts), 2)
        self.assertNotEqual(attempts[0], attempts[1])
        self.assertEqual(len(turns), 3)

    def test_agent_does_not_treat_empty_search_results_as_verified_evidence(self):
        turns = []

        def empty_search(query, limit=5):
            return {"ok": True, "query": query, "count": 0, "results": []}

        def fake_model(endpoint, key, model, messages, **kwargs):
            turns.append(messages)
            if len(turns) == 1:
                return {"role": "assistant", "content": "", "tool_calls": [
                    tool_call("empty-search", "official current status")
                ]}
            if len(turns) == 2:
                tool_results = [item for item in messages if item.get("role") == "tool"]
                self.assertEqual(len(tool_results), 1)
                self.assertIn('"count": 0', tool_results[0]["content"])
                self.assertIn('"results": []', tool_results[0]["content"])
                return {"role": "assistant", "content": "", "tool_calls": [
                    tool_call("empty-search-retry", "different official current status source")
                ]}
            self.assertEqual(len([
                item for item in messages if item.get("role") == "tool"
            ]), 2)
            return {"role": "assistant", "content": "لم أعثر على نتائج بعد محاولتين؛ لا أستطيع تأكيد الحالة الحالية."}

        with patch("tool.agent._call_model_stream", side_effect=fake_model):
            result = run_agent(
                "https://provider.example/v1/chat/completions",
                "", "test-model",
                [{"role": "user", "content": "أكد الحالة الرسمية الحالية."}],
                extra_handlers={"search_web": empty_search},
            )

        self.assertEqual(result, "تعذر الوصول إلى مصدر قابل للفحص بعد محاولتي بحث بعبارتين مختلفتين؛ لذلك لا أستطيع تأكيد المعلومة.")
        self.assertEqual(len(turns), 3)

    def test_agent_replaces_oversized_tool_output_with_explicit_limit_error(self):
        turns = []

        def oversized_search(query, limit=5):
            return {"payload": "x" * 200000}

        def fake_model(endpoint, key, model, messages, **kwargs):
            turns.append(messages)
            if len(turns) == 1:
                return {"role": "assistant", "content": "", "tool_calls": [
                    tool_call("large-search", "large result")
                ]}
            tool_results = [item for item in messages if item.get("role") == "tool"]
            self.assertEqual(len(tool_results), 1)
            self.assertIn("Tool result exceeded the response size limit", tool_results[0]["content"])
            self.assertNotIn("xxxxx", tool_results[0]["content"])
            return {"role": "assistant", "content": "تعذر استخدام نتيجة الأداة لأنها تجاوزت حد الحجم."}

        with patch("tool.agent._call_model_stream", side_effect=fake_model):
            result = run_agent(
                "https://provider.example/v1/chat/completions",
                "", "test-model",
                [{"role": "user", "content": "حلل نتيجة البحث."}],
                extra_handlers={"search_web": oversized_search},
            )

        self.assertEqual(result, "تعذر استخدام نتيجة الأداة لأنها تجاوزت حد الحجم.")
        self.assertEqual(len(turns), 2)



if __name__ == "__main__":
    unittest.main()
