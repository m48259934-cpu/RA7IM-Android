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


if __name__ == "__main__":
    unittest.main()
