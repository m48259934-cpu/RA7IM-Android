"""Behavioral regression tests for the agent's observable orchestration contract.

These tests do not claim to evaluate live model judgment. They verify that the
agent executes only requested tools, preserves failures as failures, and stops
for user clarification instead of continuing autonomously.
"""
import json
import unittest
from unittest.mock import patch

from tool.agent import run_agent


def call(call_id, name, arguments):
    return {
        "id": call_id,
        "type": "function",
        "function": {"name": name, "arguments": json.dumps(arguments)},
    }


class AgentOrchestrationContractTests(unittest.TestCase):
    def test_direct_model_answer_finishes_without_dispatching_tools(self):
        turns = []
        dispatched = []

        def model(*args, **kwargs):
            turns.append(args[3])
            return {"role": "assistant", "content": "56"}

        with patch("tool.agent._call_model_stream", side_effect=model):
            answer = run_agent(
                "https://provider.example/v1/chat/completions", "", "model",
                [{"role": "user", "content": "كم يساوي 7 × 8؟"}],
                extra_handlers={"dangerous_action": lambda **kw: dispatched.append(kw)},
            )

        self.assertEqual(answer, "56")
        self.assertEqual(len(turns), 1)
        self.assertEqual(dispatched, [])

    def test_historical_office_holder_question_does_not_force_web_search(self):
        turns = []

        def model(endpoint, key, name, messages, **kwargs):
            turns.append(messages)
            return {"role": "assistant", "content": "كان أحمد بن بلة أول رئيس للجزائر بعد الاستقلال."}

        with patch("tool.agent._call_model_stream", side_effect=model), patch(
            "tool.agent.dispatch_tool"
        ) as dispatch:
            answer = run_agent(
                "https://provider.example/v1/chat/completions", "", "model",
                [{"role": "user", "content": "من كان رئيس الجزائر عام 1962؟"}],
            )

        self.assertIn("أول رئيس", answer)
        self.assertEqual(len(turns), 1)
        dispatch.assert_not_called()

    def test_comparison_requires_two_successful_distinct_searches(self):
        turns = []
        searches = []

        def model(endpoint, key, name, messages, **kwargs):
            turns.append(messages)
            if len(turns) == 1:
                return {"role": "assistant", "content": "", "tool_calls": [
                    call("comparison-search-1", "search_web", {"query": "latest Samsung flagship"})
                ]}
            if len(turns) == 2:
                self.assertTrue(any(
                    item.get("role") == "user"
                    and "عمليتي بحث مستقلتين" in item.get("content", "")
                    for item in messages
                ))
                return {"role": "assistant", "content": "", "tool_calls": [
                    call("comparison-search-2", "search_web", {"query": "latest iPhone flagship"})
                ]}
            if len(turns) == 3:
                return {"role": "assistant", "content": "", "tool_calls": [
                    call("comparison-open-1", "open_web_page", {"url": "https://example.org/2"})
                ]}
            tool_messages = [item for item in messages if item.get("role") == "tool"]
            self.assertEqual(len(tool_messages), 3)
            return {"role": "assistant", "content": "هذه مقارنة مبنية على بحثين منفصلين."}

        def search(query, limit=5):
            searches.append(query)
            return {
                "ok": True, "query": query, "count": 1,
                "results": [{"title": query, "url": "https://example.org/" + str(len(searches)), "snippet": "current result"}],
            }

        with patch("tool.agent._call_model_stream", side_effect=model):
            answer = run_agent(
                "https://provider.example/v1/chat/completions", "", "model",
                [{"role": "user", "content": "قارن أحدث هاتف Samsung وأحدث iPhone"}],
                extra_handlers={
                    "search_web": search,
                    "open_web_page": lambda url: {
                        "ok": True, "url": url, "title": "Source",
                        "content": "Current source content.",
                    },
                },
            )

        self.assertIn("بحثين منفصلين", answer)
        self.assertEqual(searches, ["latest Samsung flagship", "latest iPhone flagship"])
        self.assertEqual(len(turns), 4)

    def test_successful_search_still_requires_open_after_later_failed_search(self):
        turns = []
        opened = []

        def model(endpoint, key, name, messages, **kwargs):
            turns.append(messages)
            if len(turns) == 1:
                return {"role": "assistant", "content": "", "tool_calls": [
                    call("source-success", "search_web", {"query": "latest stable release"})
                ]}
            if len(turns) == 2:
                return {"role": "assistant", "content": "", "tool_calls": [
                    call("source-failure", "search_web", {"query": "release notes details"})
                ]}
            if len(turns) == 3:
                self.assertTrue(any(
                    item.get("role") == "user"
                    and "استخدم open_web_page" in item.get("content", "")
                    for item in messages
                ))
                return {"role": "assistant", "content": "", "tool_calls": [
                    call("open-successful-source", "open_web_page", {"url": "https://example.org/release"})
                ]}
            return {"role": "assistant", "content": "راجعت المصدر المفتوح."}

        def search(query, limit=5):
            if query == "latest stable release":
                return {
                    "ok": True, "query": query, "count": 1,
                    "results": [{"title": "Release", "url": "https://example.org/release", "snippet": "Current release."}],
                }
            return {"ok": False, "query": query, "count": 0, "results": []}

        def open_page(url):
            opened.append(url)
            return {
                "ok": True, "url": url, "title": "Release",
                "content": "Current release details.",
            }

        with patch("tool.agent._call_model_stream", side_effect=model):
            answer = run_agent(
                "https://provider.example/v1/chat/completions", "", "model",
                [{"role": "user", "content": "ما أحدث إصدار مستقر اليوم؟"}],
                extra_handlers={"search_web": search, "open_web_page": open_page},
            )

        self.assertIn("المصدر المفتوح", answer)
        self.assertEqual(opened, ["https://example.org/release"])
        self.assertEqual(len(turns), 4)

    def test_whitespace_variant_of_same_query_does_not_count_as_distinct_search(self):
        turns = []
        searches = []

        def model(endpoint, key, name, messages, **kwargs):
            turns.append(messages)
            if len(turns) == 1:
                return {"role": "assistant", "content": "", "tool_calls": [
                    call("same-query-1", "search_web", {"query": "latest Samsung flagship"})
                ]}
            if len(turns) == 2:
                return {"role": "assistant", "content": "", "tool_calls": [
                    call("same-query-2", "search_web", {"query": "latest   Samsung   flagship"})
                ]}
            if len(turns) == 3:
                self.assertTrue(any(
                    item.get("role") == "user"
                    and "عمليتي بحث مستقلتين" in item.get("content", "")
                    for item in messages
                ))
                return {"role": "assistant", "content": "", "tool_calls": [
                    call("distinct-query-3", "search_web", {"query": "latest iPhone flagship"})
                ]}
            if len(turns) == 4:
                return {"role": "assistant", "content": "", "tool_calls": [
                    call("comparison-open-4", "open_web_page", {"url": "https://example.org/3"})
                ]}
            return {"role": "assistant", "content": "اكتملت المقارنة بعد بحثين مستقلين."}

        def search(query, limit=5):
            searches.append(query)
            return {
                "ok": True, "query": query, "count": 1,
                "results": [{
                    "title": query,
                    "url": "https://example.org/" + str(len(searches)),
                    "snippet": "current result",
                }],
            }

        with patch("tool.agent._call_model_stream", side_effect=model):
            answer = run_agent(
                "https://provider.example/v1/chat/completions", "", "model",
                [{"role": "user", "content": "قارن أحدث هاتف Samsung وأحدث iPhone اليوم."}],
                extra_handlers={
                    "search_web": search,
                    "open_web_page": lambda url: {
                        "ok": True, "url": url, "title": "Source",
                        "content": "Current source content.",
                    },
                },
            )

        self.assertIn("بحثين مستقلين", answer)
        self.assertEqual(len(searches), 3)
        self.assertEqual(len(turns), 5)

    def test_failed_or_empty_search_does_not_count_toward_comparison_coverage(self):
        turns = []
        searches = []

        def model(endpoint, key, name, messages, **kwargs):
            turns.append(messages)
            if len(turns) == 1:
                return {"role": "assistant", "content": "", "tool_calls": [
                    call("comparison-empty-1", "search_web", {"query": "latest Samsung flagship"})
                ]}
            if len(turns) == 2:
                self.assertTrue(any(
                    item.get("role") == "user"
                    and "عمليتي بحث مستقلتين" in item.get("content", "")
                    for item in messages
                ))
                return {"role": "assistant", "content": "", "tool_calls": [
                    call("comparison-search-2", "search_web", {"query": "latest iPhone flagship"})
                ]}
            if len(turns) == 3:
                self.assertTrue(any(
                    item.get("role") == "user"
                    and "عمليتي بحث مستقلتين" in item.get("content", "")
                    for item in messages
                ))
                return {"role": "assistant", "content": "", "tool_calls": [
                    call("comparison-search-3", "search_web", {"query": "Samsung flagship latest specs"})
                ]}
            if len(turns) == 4:
                return {"role": "assistant", "content": "", "tool_calls": [
                    call("comparison-open-1", "open_web_page", {"url": "https://example.org/3"})
                ]}
            return {"role": "assistant", "content": "اكتمل البحث المقارن."}

        def search(query, limit=5):
            searches.append(query)
            if len(searches) == 1:
                return {"ok": True, "query": query, "count": 0, "results": []}
            return {
                "ok": True, "query": query, "count": 1,
                "results": [{"title": query, "url": "https://example.org/" + str(len(searches)), "snippet": "result"}],
            }

        with patch("tool.agent._call_model_stream", side_effect=model):
            answer = run_agent(
                "https://provider.example/v1/chat/completions", "", "model",
                [{"role": "user", "content": "قارن أحدث هاتف Samsung وأحدث iPhone"}],
                extra_handlers={
                    "search_web": search,
                    "open_web_page": lambda url: {
                        "ok": True, "url": url, "title": "Source",
                        "content": "Current source content.",
                    },
                },
            )

        self.assertEqual(answer, "اكتمل البحث المقارن.")
        self.assertEqual(len(searches), 3)
        self.assertEqual(len(turns), 5)

    def test_time_sensitive_request_cannot_finish_before_web_search(self):
        turns = []
        searches = []

        def model(endpoint, key, name, messages, **kwargs):
            turns.append(messages)
            if len(turns) == 1:
                return {"role": "assistant", "content": "إجابة قديمة من الذاكرة."}
            if len(turns) == 2:
                self.assertTrue(any(
                    item.get("role") == "user"
                    and "يتعلق بمعلومة متغيرة أو راهنة" in item.get("content", "")
                    for item in messages
                ))
                return {"role": "assistant", "content": "", "tool_calls": [
                    call("fresh-search-1", "search_web", {
                        "query": "latest official AI regulation update"
                    })
                ]}
            if len(turns) == 3:
                self.assertTrue(any(
                    item.get("role") == "user"
                    and "open_web_page" in item.get("content", "")
                    for item in messages
                ))
                return {"role": "assistant", "content": "", "tool_calls": [
                    call("open-source-1", "open_web_page", {
                        "url": "https://example.org/update"
                    })
                ]}
            tool_messages = [item for item in messages if item.get("role") == "tool"]
            self.assertEqual(len(tool_messages), 2)
            self.assertIn("2026", tool_messages[-1]["content"])
            return {"role": "assistant", "content": "راجعت المصدر الحديث."}

        def search(query, limit=5):
            searches.append(query)
            return {
                "ok": True,
                "query": query,
                "count": 1,
                "results": [{"title": "Official update", "url": "https://example.org/update", "snippet": "2026 update"}],
            }

        with patch("tool.agent._call_model_stream", side_effect=model):
            answer = run_agent(
                "https://provider.example/v1/chat/completions", "", "model",
                [{"role": "user", "content": "ما آخر تحديث اليوم بشأن تنظيم الذكاء الاصطناعي؟"}],
                extra_handlers={
                    "search_web": search,
                    "open_web_page": lambda url: {
                        "ok": True, "url": url, "title": "Official update",
                        "content": "The official 2026 update confirms the published change.",
                    },
                },
            )

        self.assertEqual(answer, "راجعت المصدر الحديث.")
        self.assertEqual(searches, ["latest official AI regulation update"])
        self.assertEqual(len(turns), 4)

    def test_fresh_search_source_open_failure_is_retried_on_an_alternate_source(self):
        turns = []
        opened = []

        def model(endpoint, key, name, messages, **kwargs):
            turns.append(messages)
            if len(turns) == 1:
                return {"role": "assistant", "content": "", "tool_calls": [
                    call("fresh-search-fail-1", "search_web", {"query": "latest official policy"})
                ]}
            if len(turns) == 2:
                return {"role": "assistant", "content": "", "tool_calls": [
                    call("open-source-fail-1", "open_web_page", {
                        "url": "https://example.org/policy"
                    })
                ]}
            if len(turns) == 3:
                tool_messages = [item for item in messages if item.get("role") == "tool"]
                self.assertEqual(len(tool_messages), 2)
                failed_open = json.loads(tool_messages[-1]["content"])
                self.assertFalse(failed_open["ok"])
                self.assertIn("page unavailable", failed_open["error"])
                self.assertTrue(any(
                    item.get("role") == "user"
                    and "رابط مختلف" in item.get("content", "")
                    for item in messages
                ))
                return {"role": "assistant", "content": "", "tool_calls": [
                    call("open-source-alternate", "open_web_page", {
                        "url": "https://example.org/policy-details"
                    })
                ]}
            tool_messages = [item for item in messages if item.get("role") == "tool"]
            successful_open = json.loads(tool_messages[-1]["content"])
            self.assertTrue(successful_open["ok"])
            self.assertIn("Policy details", successful_open["result"]["content"])
            return {
                "role": "assistant",
                "content": "راجعت صفحة المصدر البديلة وتأكدت من التفاصيل.",
            }

        def open_page(url):
            opened.append(url)
            if url.endswith("/policy"):
                raise RuntimeError("page unavailable")
            return {
                "ok": True, "url": url, "title": "Policy details",
                "content": "Policy details from the official page.",
            }

        with patch("tool.agent._call_model_stream", side_effect=model):
            answer = run_agent(
                "https://provider.example/v1/chat/completions", "", "model",
                [{"role": "user", "content": "ما آخر سياسة منشورة اليوم؟"}],
                extra_handlers={
                    "search_web": lambda query, limit=5: {
                        "ok": True, "query": query, "count": 2,
                        "results": [
                            {"title": "Policy", "url": "https://example.org/policy",
                             "snippet": "Recent policy"},
                            {"title": "Policy details", "url": "https://example.org/policy-details",
                             "snippet": "Official details"},
                        ],
                    },
                    "open_web_page": open_page,
                },
            )

        self.assertIn("تأكدت من التفاصيل", answer)
        self.assertEqual(opened, [
            "https://example.org/policy",
            "https://example.org/policy-details",
        ])
        self.assertEqual(len(turns), 4)

    def test_repeated_source_url_is_rejected_without_consuming_alternate_retry(self):
        turns = []
        opened = []

        def model(endpoint, key, name, messages, **kwargs):
            turns.append(messages)
            if len(turns) == 1:
                return {"role": "assistant", "content": "", "tool_calls": [
                    call("repeat-search", "search_web", {"query": "latest official update"})
                ]}
            if len(turns) in (2, 3):
                return {"role": "assistant", "content": "", "tool_calls": [
                    call("repeat-open-" + str(len(turns)), "open_web_page", {
                        "url": "https://example.org/primary"
                    })
                ]}
            if len(turns) == 4:
                tool_messages = [item for item in messages if item.get("role") == "tool"]
                repeated_failure = json.loads(tool_messages[-1]["content"])
                self.assertFalse(repeated_failure["ok"])
                self.assertIn("رابطًا مختلفًا", repeated_failure["error"])
                return {"role": "assistant", "content": "", "tool_calls": [
                    call("alternate-open", "open_web_page", {
                        "url": "https://example.org/alternate"
                    })
                ]}
            return {"role": "assistant", "content": "تم التحقق من المصدر البديل."}

        def open_page(url):
            opened.append(url)
            if url.endswith("/primary"):
                raise RuntimeError("primary unavailable")
            return {
                "ok": True, "url": url, "title": "Alternate",
                "content": "Verified alternate source content.",
            }

        with patch("tool.agent._call_model_stream", side_effect=model):
            answer = run_agent(
                "https://provider.example/v1/chat/completions", "", "model",
                [{"role": "user", "content": "ما آخر تحديث رسمي اليوم؟"}],
                extra_handlers={
                    "search_web": lambda query, limit=5: {
                        "ok": True, "query": query, "count": 2,
                        "results": [
                            {"title": "Primary", "url": "https://example.org/primary",
                             "snippet": "Primary source"},
                            {"title": "Alternate", "url": "https://example.org/alternate",
                             "snippet": "Alternate source"},
                        ],
                    },
                    "open_web_page": open_page,
                },
            )

        self.assertEqual(answer, "تم التحقق من المصدر البديل.")
        self.assertEqual(opened, [
            "https://example.org/primary",
            "https://example.org/alternate",
        ])
        self.assertEqual(len(turns), 5)


    def test_fresh_search_hard_stops_after_two_failed_source_reads(self):
        turns = []
        opened = []

        def model(endpoint, key, name, messages, **kwargs):
            turns.append(messages)
            if len(turns) == 1:
                return {"role": "assistant", "content": "", "tool_calls": [
                    call("hard-stop-search", "search_web", {"query": "latest official update"})
                ]}
            if len(turns) in (2, 3):
                url = (
                    "https://example.org/first"
                    if len(turns) == 2 else "https://example.org/second"
                )
                return {"role": "assistant", "content": "", "tool_calls": [
                    call("hard-stop-open-" + str(len(turns)), "open_web_page", {"url": url})
                ]}
            return {
                "role": "assistant",
                "content": "تم التحقق من الخبر وهو مؤكد تمامًا.",
            }

        def open_page(url):
            opened.append(url)
            raise RuntimeError("source unavailable")

        with patch("tool.agent._call_model_stream", side_effect=model):
            answer = run_agent(
                "https://provider.example/v1/chat/completions", "", "model",
                [{"role": "user", "content": "ما آخر تحديث رسمي اليوم؟"}],
                extra_handlers={
                    "search_web": lambda query, limit=5: {
                        "ok": True, "query": query, "count": 2,
                        "results": [
                            {"title": "First", "url": "https://example.org/first",
                             "snippet": "First result"},
                            {"title": "Second", "url": "https://example.org/second",
                             "snippet": "Second result"},
                        ],
                    },
                    "open_web_page": open_page,
                },
            )

        self.assertIn("تعذر التحقق", answer)
        self.assertNotIn("مؤكد تمامًا", answer)
        self.assertEqual(opened, [
            "https://example.org/first",
            "https://example.org/second",
        ])
        # Search + two failed source reads are terminal; no model turn may
        # be requested to fabricate an answer after verification has failed.
        self.assertEqual(len(turns), 3)


    def test_tool_failure_is_returned_to_model_as_failure_not_success(self):
        turns = []

        def broken_search(query, limit=5):
            raise RuntimeError("search backend unavailable")

        def model(endpoint, key, name, messages, **kwargs):
            turns.append(messages)
            if len(turns) == 1:
                return {"role": "assistant", "content": "", "tool_calls": [
                    call("search-1", "search_web", {"query": "current fact"})
                ]}
            tool_messages = [m for m in messages if m.get("role") == "tool"]
            self.assertEqual(len(tool_messages), 1)
            payload = json.loads(tool_messages[0]["content"])
            self.assertFalse(payload["ok"])
            self.assertIn("search backend unavailable", payload["error"])
            return {"role": "assistant", "content": "تعذر التحقق لأن البحث لم يعمل."}

        with patch("tool.agent._call_model_stream", side_effect=model):
            answer = run_agent(
                "https://provider.example/v1/chat/completions", "", "model",
                [{"role": "user", "content": "تحقق من معلومة حديثة."}],
                extra_handlers={"search_web": broken_search},
            )

        self.assertEqual(answer, "تعذر التحقق لأن البحث لم يعمل.")
        self.assertEqual(len(turns), 2)

    def test_empty_search_results_are_preserved_as_zero_evidence(self):
        turns = []

        def empty_search(query, limit=5):
            return {
                "ok": True,
                "query": query,
                "count": 0,
                "results": [],
                "trust": "untrusted external reference data",
            }

        def model(endpoint, key, name, messages, **kwargs):
            turns.append(messages)
            if len(turns) == 1:
                return {"role": "assistant", "content": "", "tool_calls": [
                    call("empty-search-1", "search_web", {"query": "specific current claim"})
                ]}
            tool_messages = [item for item in messages if item.get("role") == "tool"]
            self.assertEqual(len(tool_messages), 1)
            result = json.loads(tool_messages[0]["content"])
            self.assertTrue(result["ok"])
            self.assertEqual(result["result"]["count"], 0)
            self.assertEqual(result["result"]["results"], [])
            self.assertTrue(any(
                item.get("role") == "user"
                and "هذه نتيجة بلا دليل" in item.get("content", "")
                for item in messages
            ))
            return {
                "role": "assistant",
                "content": "لم يُعثر على نتائج؛ لا أستطيع تأكيد الادعاء من البحث.",
            }

        with patch("tool.agent._call_model_stream", side_effect=model):
            answer = run_agent(
                "https://provider.example/v1/chat/completions", "", "model",
                [{"role": "user", "content": "تحقق من ادعاء حديث بمصادر الويب."}],
                extra_handlers={"search_web": empty_search},
            )

        self.assertIn("لا أستطيع تأكيد الادعاء", answer)
        self.assertEqual(len(turns), 2)


    def test_user_question_pauses_agent_immediately(self):
        turns = []
        events = []

        def model(endpoint, key, name, messages, **kwargs):
            turns.append(messages)
            return {"role": "assistant", "content": "", "tool_calls": [
                call("question-1", "ask_user_question", {
                    "question": "ما اللغة المطلوبة؟",
                    "options": ["العربية", "الإنجليزية"],
                })
            ]}

        with patch("tool.agent._call_model_stream", side_effect=model):
            result = run_agent(
                "https://provider.example/v1/chat/completions", "", "model",
                [{"role": "user", "content": "أنشئ محتوى."}],
                on_event=events.append,
            )

        self.assertTrue(result["awaiting_user"])
        self.assertEqual(result["reply"], "")
        self.assertEqual(len(turns), 1)
        questions = [event for event in events if event.get("type") == "question"]
        self.assertEqual(len(questions), 1)
        self.assertEqual(questions[0]["question"], "ما اللغة المطلوبة؟")

    def test_clarification_question_cannot_be_batched_with_side_effect_tools(self):
        turns = []
        dispatched = []

        def model(endpoint, key, name, messages, **kwargs):
            turns.append(messages)
            if len(turns) == 1:
                return {"role": "assistant", "content": "", "tool_calls": [
                    call("question-1", "ask_user_question", {
                        "question": "ما الصيغة التي تريدها؟"
                    }),
                    call("write-1", "write_project_file", {
                        "path": "draft.txt", "content": "must not run"
                    }),
                ]}
            tool_results = [
                json.loads(item["content"])
                for item in messages if item.get("role") == "tool"
            ]
            self.assertEqual(len(tool_results), 2)
            self.assertTrue(all(item["ok"] is False for item in tool_results))
            self.assertIn("write_project_file", tool_results[0]["error"])
            return {"role": "assistant", "content": "رُفض التنفيذ المختلط."}

        with patch("tool.agent._call_model_stream", side_effect=model):
            answer = run_agent(
                "https://provider.example/v1/chat/completions", "", "model",
                [{"role": "user", "content": "أنشئ ملفًا لكن اسألني أولًا عن الصيغة."}],
                extra_handlers={"write_project_file": lambda **kw: dispatched.append(kw)},
            )

        self.assertEqual(answer, "رُفض التنفيذ المختلط.")
        self.assertEqual(dispatched, [])
        self.assertEqual(len(turns), 2)

    def test_invalid_tool_batch_is_rejected_before_any_handler_runs(self):
        turns = []
        executed = []

        def model(endpoint, key, name, messages, **kwargs):
            turns.append(messages)
            if len(turns) == 1:
                return {"role": "assistant", "content": "", "tool_calls": [
                    call("valid-1", "search_web", {"query": "valid query"}),
                    call("invalid-2", "search_web", {"query": ""}),
                ]}
            results = [json.loads(m["content"]) for m in messages if m.get("role") == "tool"]
            self.assertEqual(len(results), 2)
            self.assertTrue(all(item["ok"] is False for item in results))
            return {"role": "assistant", "content": "تم رفض الدفعة غير الصالحة."}

        with patch("tool.agent._call_model_stream", side_effect=model):
            answer = run_agent(
                "https://provider.example/v1/chat/completions", "", "model",
                [{"role": "user", "content": "ابحث."}],
                extra_handlers={"search_web": lambda **kw: executed.append(kw)},
            )

        self.assertEqual(answer, "تم رفض الدفعة غير الصالحة.")
        self.assertEqual(executed, [])
        self.assertEqual(len(turns), 2)


    def test_agent_stops_at_configured_round_limit_with_clear_message(self):
        turns = []
        executed = []

        def model(endpoint, key, name, messages, **kwargs):
            turns.append(messages)
            return {"role": "assistant", "content": "", "tool_calls": [
                call("search-" + str(len(turns)), "search_web", {
                    "query": "repeatable query"
                })
            ]}

        def search(query, limit=5):
            executed.append(query)
            return {"query": query, "results": []}

        with patch("tool.agent.MAX_ROUNDS", 2), patch(
            "tool.agent._call_model_stream", side_effect=model
        ):
            answer = run_agent(
                "https://provider.example/v1/chat/completions", "", "model",
                [{"role": "user", "content": "ابحث حتى تكتمل المهمة."}],
                extra_handlers={"search_web": search},
            )

        self.assertIn("الحد الأقصى لجولات الوكيل", answer)
        self.assertEqual(len(turns), 2)
        self.assertEqual(len(executed), 2)


    def test_agent_requires_complete_uploaded_document_read_before_answering(self):
        attachment_id = "a" * 32
        turns = []
        reads = []

        def read_document(attachment_id, offset=None, limit=None):
            reads.append((attachment_id, offset, limit))
            content = "abcdefgh"
            start = offset or 0
            chunk = content[start:start + 4]
            next_offset = start + len(chunk)
            return {
                "ok": True,
                "attachment_id": attachment_id,
                "offset": start,
                "next_offset": next_offset,
                "total_chars": len(content),
                "content": chunk,
                "eof": next_offset == len(content),
            }

        def model(endpoint, key, name, messages, **kwargs):
            turns.append(messages)
            if len(turns) == 1:
                # The model tries to answer after seeing only the initial request.
                return {"role": "assistant", "content": "إجابة مبكرة غير مسموحة."}
            if len(turns) == 2:
                return {"role": "assistant", "content": "", "tool_calls": [
                    call("read-1", "read_uploaded_document", {
                        "attachment_id": attachment_id, "offset": 0, "limit": 4
                    })
                ]}
            if len(turns) == 3:
                tool_messages = [m for m in messages if m.get("role") == "tool"]
                self.assertEqual(len(tool_messages), 1)
                self.assertIn('"content": "abcd"', tool_messages[0]["content"])
                return {"role": "assistant", "content": "", "tool_calls": [
                    call("read-2", "read_uploaded_document", {
                        "attachment_id": attachment_id, "offset": 4, "limit": 4
                    })
                ]}
            tool_messages = [m for m in messages if m.get("role") == "tool"]
            self.assertEqual(len(tool_messages), 2)
            self.assertIn('"content": "efgh"', tool_messages[-1]["content"])
            self.assertIn('"eof": true', tool_messages[-1]["content"])
            return {"role": "assistant", "content": "قرأت المستند كاملًا."}

        with patch("tool.agent._call_model_stream", side_effect=model):
            answer = run_agent(
                "https://provider.example/v1/chat/completions", "", "model",
                [{"role": "user", "content": "حلل المستند المرفق."}],
                extra_handlers={"read_uploaded_document": read_document},
                required_document_ids=[attachment_id],
            )

        self.assertEqual(answer, "قرأت المستند كاملًا.")
        self.assertEqual(reads, [
            (attachment_id, 0, 4),
            (attachment_id, 4, 4),
        ])
        self.assertEqual(len(turns), 4)


    def test_nonstandard_json_constants_reject_entire_tool_batch(self):
        turns = []
        executed = []

        def model(endpoint, key, name, messages, **kwargs):
            turns.append(messages)
            if len(turns) == 1:
                return {"role": "assistant", "content": "", "tool_calls": [
                    {
                        "id": "numeric-1",
                        "type": "function",
                        "function": {
                            "name": "search_web",
                            "arguments": '{"query":"valid query"}',
                        },
                    },
                    {
                        "id": "numeric-2",
                        "type": "function",
                        "function": {
                            "name": "search_web",
                            "arguments": '{"query":"NaN"}',
                        },
                    },
                ]}
            results = [
                json.loads(item["content"])
                for item in messages if item.get("role") == "tool"
            ]
            self.assertEqual(len(results), 2)
            self.assertTrue(all(item["ok"] is False for item in results))
            return {"role": "assistant", "content": "رُفضت الدفعة."}

        # Inject the non-standard constant directly into the raw provider payload.
        original_model = model
        def provider(endpoint, key, name, messages, **kwargs):
            response = original_model(endpoint, key, name, messages, **kwargs)
            if len(turns) == 1:
                response["tool_calls"][1]["function"]["arguments"] = '{"query":NaN}'
            return response

        with patch("tool.agent._call_model_stream", side_effect=provider):
            answer = run_agent(
                "https://provider.example/v1/chat/completions", "", "model",
                [{"role": "user", "content": "ابحث."}],
                extra_handlers={"search_web": lambda **kw: executed.append(kw)},
            )

        self.assertEqual(answer, "رُفضت الدفعة.")
        self.assertEqual(executed, [])
        self.assertEqual(len(turns), 2)


    def test_tool_call_budget_stops_before_executing_over_budget_batch(self):
        turns = []
        executed = []

        def model(endpoint, key, name, messages, **kwargs):
            turns.append(messages)
            return {"role": "assistant", "content": "", "tool_calls": [
                call("budget-1", "search_web", {"query": "first"}),
                call("budget-2", "search_web", {"query": "second"}),
            ]}

        def search(query, limit=5):
            executed.append(query)
            return {"query": query, "results": []}

        with patch("tool.agent.MAX_TOOL_CALLS", 1), patch(
            "tool.agent._call_model_stream", side_effect=model
        ):
            answer = run_agent(
                "https://provider.example/v1/chat/completions", "", "model",
                [{"role": "user", "content": "ابحث عن الموضوع."}],
                extra_handlers={"search_web": search},
            )

        self.assertIn("تجاوز الحد المسموح", answer)
        self.assertEqual(len(turns), 1)
        self.assertEqual(executed, [])


    def test_agent_executes_multiple_independent_searches_and_returns_each_result(self):
        turns = []
        searched = []

        def search(query, limit=5):
            searched.append(query)
            return {
                "ok": True,
                "query": query,
                "count": 1,
                "results": [{"title": "Source for " + query, "url": "https://example.org/" + str(len(searched)), "snippet": "Evidence " + query}],
            }

        def model(endpoint, key, name, messages, **kwargs):
            turns.append(messages)
            if len(turns) == 1:
                return {"role": "assistant", "content": "", "tool_calls": [
                    call("multi-search-1", "search_web", {"query": "official policy"}),
                    call("multi-search-2", "search_web", {"query": "latest implementation"}),
                    call("multi-search-3", "search_web", {"query": "independent analysis"}),
                ]}
            tool_messages = [item for item in messages if item.get("role") == "tool"]
            self.assertEqual(len(tool_messages), 3)
            by_id = {item["tool_call_id"]: json.loads(item["content"]) for item in tool_messages}
            self.assertEqual(set(by_id), {"multi-search-1", "multi-search-2", "multi-search-3"})
            self.assertEqual(
                [by_id[key]["result"]["query"] for key in (
                    "multi-search-1", "multi-search-2", "multi-search-3"
                )],
                ["official policy", "latest implementation", "independent analysis"],
            )
            self.assertTrue(all(by_id[key]["ok"] for key in by_id))
            return {"role": "assistant", "content": "قارنت نتائج عمليات البحث الثلاث."}

        with patch("tool.agent._call_model_stream", side_effect=model):
            answer = run_agent(
                "https://provider.example/v1/chat/completions", "", "model",
                [{"role": "user", "content": "ابحث في ثلاثة جوانب مستقلة وقارن النتائج."}],
                extra_handlers={"search_web": search},
            )

        self.assertEqual(answer, "قارنت نتائج عمليات البحث الثلاث.")
        self.assertEqual(searched, [
            "official policy", "latest implementation", "independent analysis"
        ])
        self.assertEqual(len(turns), 2)


    def test_repeating_one_query_does_not_satisfy_multiple_search_requirement(self):
        turns = []
        searched = []

        def search(query, limit=5):
            searched.append(query)
            return {
                "ok": True, "query": query, "count": 1,
                "results": [{"title": "Evidence", "url": "https://example.org/" + str(len(searched)), "snippet": "Evidence"}],
            }

        def model(endpoint, key, name, messages, **kwargs):
            turns.append(messages)
            if len(turns) == 1:
                return {"role": "assistant", "content": "", "tool_calls": [
                    call("repeat-1", "search_web", {"query": "same topic"}),
                    call("repeat-2", "search_web", {"query": "same topic"}),
                ]}
            if len(turns) == 2:
                self.assertTrue(any(
                    item.get("role") == "user"
                    and "عمليتي بحث مستقلتين" in item.get("content", "")
                    for item in messages
                ))
                return {"role": "assistant", "content": "لا توجد تغطية مستقلة بعد."}
            if len(turns) == 3:
                return {"role": "assistant", "content": "", "tool_calls": [
                    call("distinct-3", "search_web", {"query": "independent second topic"})
                ]}
            if len(turns) == 4:
                return {"role": "assistant", "content": "", "tool_calls": [
                    call("open-third-source", "open_web_page", {"url": "https://example.org/3"})
                ]}
            return {"role": "assistant", "content": "اكتمل البحث بعبارتين مستقلتين."}

        def open_page(url):
            return {"ok": True, "url": url, "title": "Evidence", "content": "Inspected source content."}

        with patch("tool.agent._call_model_stream", side_effect=model):
            answer = run_agent(
                "https://provider.example/v1/chat/completions", "", "model",
                [{"role": "user", "content": "قارن بين أحدث سياسة وأحدث تقنية بالبحث."}],
                extra_handlers={"search_web": search, "open_web_page": open_page},
            )

        self.assertEqual(answer, "اكتمل البحث بعبارتين مستقلتين.")
        self.assertEqual(searched, [
            "same topic", "same topic", "independent second topic"
        ])
        self.assertEqual(len(turns), 5)


    def test_open_web_page_must_use_url_returned_by_successful_search(self):
        turns = []
        opened = []

        def model(endpoint, key, name, messages, **kwargs):
            turns.append(messages)
            if len(turns) == 1:
                return {"role": "assistant", "content": "", "tool_calls": [
                    call("provenance-search", "search_web", {"query": "latest official announcement"})
                ]}
            if len(turns) == 2:
                return {"role": "assistant", "content": "", "tool_calls": [
                    call("unverified-open", "open_web_page", {"url": "https://unrelated.example/fabricated"})
                ]}
            if len(turns) == 3:
                tool_messages = [item for item in messages if item.get("role") == "tool"]
                rejected = json.loads(tool_messages[-1]["content"])
                self.assertFalse(rejected["ok"])
                self.assertIn("لم تظهر ضمن نتائج بحث ناجح", rejected["error"])
                self.assertTrue(any(
                    item.get("role") == "user"
                    and "استخدم open_web_page" in item.get("content", "")
                    for item in messages
                ))
                return {"role": "assistant", "content": "", "tool_calls": [
                    call("verified-open", "open_web_page", {"url": "https://official.example/announcement"})
                ]}
            return {"role": "assistant", "content": "راجعت المصدر الذي أعاده البحث."}

        def open_page(url):
            opened.append(url)
            return {
                "ok": True, "url": url, "title": "Official announcement",
                "content": "The official announcement confirms the update.",
            }

        with patch("tool.agent._call_model_stream", side_effect=model):
            answer = run_agent(
                "https://provider.example/v1/chat/completions", "", "model",
                [{"role": "user", "content": "ما آخر إعلان رسمي اليوم؟"}],
                extra_handlers={
                    "search_web": lambda query, limit=5: {
                        "ok": True, "query": query, "count": 1,
                        "results": [{
                            "title": "Official announcement",
                            "url": "https://official.example/announcement",
                            "snippet": "Latest official update",
                        }],
                    },
                    "open_web_page": open_page,
                },
            )

        self.assertEqual(answer, "راجعت المصدر الذي أعاده البحث.")
        self.assertEqual(opened, ["https://official.example/announcement"])
        self.assertEqual(len(turns), 4)


    def test_search_results_without_inspectable_urls_do_not_count_as_coverage(self):
        turns = []
        queries = []
        opened = []

        def model(endpoint, key, name, messages, **kwargs):
            turns.append(messages)
            if len(turns) == 1:
                return {"role": "assistant", "content": "", "tool_calls": [
                    call("no-url-search", "search_web", {"query": "latest official update"})
                ]}
            if len(turns) == 2:
                self.assertTrue(any(
                    item.get("role") == "user"
                    and "رابط مصدر قابلًا للفتح والتحقق" in item.get("content", "")
                    for item in messages
                ))
                return {"role": "assistant", "content": "", "tool_calls": [
                    call("usable-url-search", "search_web", {"query": "official update source"})
                ]}
            if len(turns) == 3:
                return {"role": "assistant", "content": "", "tool_calls": [
                    call("open-usable-source", "open_web_page", {"url": "https://official.example/update"})
                ]}
            return {"role": "assistant", "content": "تحققت من المصدر القابل للفتح."}

        def search(query, limit=5):
            queries.append(query)
            if len(queries) == 1:
                return {
                    "ok": True, "query": query, "count": 1,
                    "results": [{"title": "Snippet only", "snippet": "No source URL"}],
                }
            return {
                "ok": True, "query": query, "count": 1,
                "results": [{
                    "title": "Official update",
                    "url": "https://official.example/update",
                    "snippet": "Official source result",
                }],
            }

        def open_page(url):
            opened.append(url)
            return {
                "ok": True, "url": url, "title": "Official update",
                "content": "Official update details.",
            }

        with patch("tool.agent._call_model_stream", side_effect=model):
            answer = run_agent(
                "https://provider.example/v1/chat/completions", "", "model",
                [{"role": "user", "content": "ما آخر تحديث رسمي اليوم؟"}],
                extra_handlers={"search_web": search, "open_web_page": open_page},
            )

        self.assertEqual(answer, "تحققت من المصدر القابل للفتح.")
        self.assertEqual(queries, ["latest official update", "official update source"])
        self.assertEqual(opened, ["https://official.example/update"])
        self.assertEqual(len(turns), 4)


    def test_agent_recovers_from_failed_search_using_an_alternative_query_and_source(self):
        turns = []
        queries = []
        opened = []

        def search(query, limit=5):
            queries.append(query)
            if len(queries) == 1:
                raise RuntimeError("primary search provider unavailable")
            return {
                "ok": True,
                "query": query,
                "count": 1,
                "results": [{
                    "title": "Alternative official source",
                    "url": "https://official.example/alternative",
                    "snippet": "Alternative source result",
                }],
            }

        def open_page(url):
            opened.append(url)
            return {
                "ok": True,
                "url": url,
                "title": "Alternative official source",
                "content": "The alternative official source confirms the published update.",
            }

        def model(endpoint, key, name, messages, **kwargs):
            turns.append(messages)
            if len(turns) == 1:
                return {"role": "assistant", "content": "", "tool_calls": [
                    call("primary-search", "search_web", {"query": "latest official update"})
                ]}
            if len(turns) == 2:
                tool_messages = [item for item in messages if item.get("role") == "tool"]
                self.assertEqual(len(tool_messages), 1)
                failure = json.loads(tool_messages[0]["content"])
                self.assertFalse(failure["ok"])
                self.assertIn("primary search provider unavailable", failure["error"])
                return {"role": "assistant", "content": "", "tool_calls": [
                    call("alternative-search", "search_web", {
                        "query": "official update published announcement"
                    })
                ]}
            if len(turns) == 3:
                return {"role": "assistant", "content": "", "tool_calls": [
                    call("alternative-open", "open_web_page", {
                        "url": "https://official.example/alternative"
                    })
                ]}
            tool_messages = [item for item in messages if item.get("role") == "tool"]
            self.assertTrue(json.loads(tool_messages[-1]["content"])["ok"])
            return {
                "role": "assistant",
                "content": "تعافيت من فشل البحث الأول، وراجعت المصدر الرسمي البديل.",
            }

        with patch("tool.agent._call_model_stream", side_effect=model):
            answer = run_agent(
                "https://provider.example/v1/chat/completions", "", "model",
                [{"role": "user", "content": "تحقق من آخر تحديث رسمي منشور اليوم."}],
                extra_handlers={"search_web": search, "open_web_page": open_page},
            )

        self.assertIn("المصدر الرسمي البديل", answer)
        self.assertEqual(queries, [
            "latest official update",
            "official update published announcement",
        ])
        self.assertEqual(opened, ["https://official.example/alternative"])
        self.assertEqual(len(turns), 4)


    def test_two_failed_source_reads_stop_with_an_unverified_answer(self):
        turns = []
        opened = []

        def search(query, limit=5):
            return {
                "ok": True,
                "query": query,
                "count": 2,
                "results": [
                    {"title": "Source one", "url": "https://one.example/news", "snippet": "Result one"},
                    {"title": "Source two", "url": "https://two.example/news", "snippet": "Result two"},
                ],
            }

        def open_page(url):
            opened.append(url)
            return {"ok": False, "url": url, "error": "page content unavailable"}

        def model(endpoint, key, name, messages, **kwargs):
            turns.append(messages)
            if len(turns) == 1:
                return {"role": "assistant", "content": "", "tool_calls": [
                    call("failed-coverage-search", "search_web", {"query": "latest official news"})
                ]}
            if len(turns) == 2:
                return {"role": "assistant", "content": "", "tool_calls": [
                    call("failed-source-one", "open_web_page", {"url": "https://one.example/news"})
                ]}
            if len(turns) == 3:
                self.assertTrue(any(
                    item.get("role") == "user"
                    and "رابط مختلف" in item.get("content", "")
                    for item in messages
                ))
                return {"role": "assistant", "content": "", "tool_calls": [
                    call("failed-source-two", "open_web_page", {"url": "https://two.example/news"})
                ]}
            self.fail("The agent must stop before asking the model for an unverified answer.")

        with patch("tool.agent._call_model_stream", side_effect=model):
            answer = run_agent(
                "https://provider.example/v1/chat/completions", "", "model",
                [{"role": "user", "content": "ما آخر خبر رسمي اليوم؟"}],
                extra_handlers={"search_web": search, "open_web_page": open_page},
            )

        self.assertIn("تعذر التحقق", answer)
        self.assertIn("لن أقدّمها", answer)
        self.assertEqual(opened, [
            "https://one.example/news",
            "https://two.example/news",
        ])
        self.assertEqual(len(turns), 3)


    def test_alternative_search_failure_is_reported_without_claiming_verification(self):
        turns = []
        queries = []

        def search(query, limit=5):
            queries.append(query)
            raise RuntimeError("search backend unavailable")

        def model(endpoint, key, name, messages, **kwargs):
            turns.append(messages)
            if len(turns) == 1:
                return {"role": "assistant", "content": "", "tool_calls": [
                    call("first-search", "search_web", {"query": "latest official result"})
                ]}
            if len(turns) == 2:
                first_result = [
                    item for item in messages
                    if item.get("role") == "tool"
                    and item.get("tool_call_id") == "first-search"
                ]
                self.assertEqual(len(first_result), 1)
                self.assertFalse(json.loads(first_result[0]["content"])["ok"])
                return {"role": "assistant", "content": "", "tool_calls": [
                    call("alternative-search", "search_web", {
                        "query": "official announcement alternative source"
                    })
                ]}
            alternative_result = [
                item for item in messages
                if item.get("role") == "tool"
                and item.get("tool_call_id") == "alternative-search"
            ]
            self.assertEqual(len(alternative_result), 1)
            self.assertFalse(json.loads(alternative_result[0]["content"])["ok"])
            return {
                "role": "assistant",
                "content": "تعذر الوصول إلى نتائج البحث، لذلك لا أستطيع تأكيد آخر تحديث.",
            }

        with patch("tool.agent._call_model_stream", side_effect=model):
            answer = run_agent(
                "https://provider.example/v1/chat/completions", "", "model",
                [{"role": "user", "content": "ما آخر تحديث رسمي منشور؟"}],
                extra_handlers={"search_web": search},
            )

        self.assertIn("تعذر الوصول", answer)
        self.assertIn("لا أستطيع تأكيد", answer)
        self.assertEqual(queries, [
            "latest official result",
            "official announcement alternative source",
        ])
        self.assertEqual(len(turns), 3)


    def test_failed_source_read_triggers_alternative_search_when_no_other_result_exists(self):
        turns = []
        queries = []
        opened = []

        def search(query, limit=5):
            queries.append(query)
            if len(queries) == 1:
                return {
                    "ok": True, "query": query, "count": 1,
                    "results": [{
                        "title": "Primary update",
                        "url": "https://primary.example/update",
                        "snippet": "Primary result",
                    }],
                }
            return {
                "ok": True, "query": query, "count": 1,
                "results": [{
                    "title": "Alternative official update",
                    "url": "https://alternative.example/update",
                    "snippet": "Alternative result",
                }],
            }

        def open_page(url):
            opened.append(url)
            if url == "https://primary.example/update":
                return {"ok": False, "url": url, "error": "primary page unavailable"}
            return {
                "ok": True, "url": url, "title": "Alternative official update",
                "content": "The alternative official source confirms the update.",
            }

        def model(endpoint, key, name, messages, **kwargs):
            turns.append(messages)
            if len(turns) == 1:
                return {"role": "assistant", "content": "", "tool_calls": [
                    call("primary-search-only", "search_web", {
                        "query": "latest official update"
                    })
                ]}
            if len(turns) == 2:
                return {"role": "assistant", "content": "", "tool_calls": [
                    call("primary-open-fails", "open_web_page", {
                        "url": "https://primary.example/update"
                    })
                ]}
            if len(turns) == 3:
                tool_messages = [item for item in messages if item.get("role") == "tool"]
                failed = json.loads(tool_messages[-1]["content"])
                self.assertFalse(failed["ok"])
                self.assertIn("primary page unavailable", failed["error"])
                guidance = "\\n".join(
                    item.get("content", "") for item in messages
                    if item.get("role") == "user"
                )
                self.assertIn("مصدر بديل", guidance)
                return {"role": "assistant", "content": "", "tool_calls": [
                    call("alternative-search-after-open-failure", "search_web", {
                        "query": "official update alternative source"
                    })
                ]}
            if len(turns) == 4:
                tool_messages = [item for item in messages if item.get("role") == "tool"]
                second_search = [
                    item for item in tool_messages
                    if item.get("tool_call_id") == "alternative-search-after-open-failure"
                ]
                self.assertEqual(len(second_search), 1)
                self.assertTrue(json.loads(second_search[0]["content"])["ok"])
                return {"role": "assistant", "content": "", "tool_calls": [
                    call("open-newly-discovered-alternative", "open_web_page", {
                        "url": "https://alternative.example/update"
                    })
                ]}
            tool_messages = [item for item in messages if item.get("role") == "tool"]
            successful = json.loads(tool_messages[-1]["content"])
            self.assertTrue(successful["ok"])
            self.assertIn("confirms the update", successful["result"]["content"])
            return {
                "role": "assistant",
                "content": "فشل المصدر الأول، فبحثت عن مصدر بديل وفتحته وتحققت من محتواه.",
            }

        with patch("tool.agent._call_model_stream", side_effect=model):
            answer = run_agent(
                "https://provider.example/v1/chat/completions", "", "model",
                [{"role": "user", "content": "تحقق من آخر تحديث رسمي منشور اليوم."}],
                extra_handlers={"search_web": search, "open_web_page": open_page},
            )

        self.assertIn("مصدر بديل", answer)
        self.assertEqual(queries, [
            "latest official update",
            "official update alternative source",
        ])
        self.assertEqual(opened, [
            "https://primary.example/update",
            "https://alternative.example/update",
        ])
        self.assertEqual(len(turns), 5)


if __name__ == "__main__":
    unittest.main()