import json
import unittest
from unittest.mock import patch

from tool.agent import run_agent


class SkillDocumentIntegrationTests(unittest.TestCase):

    def test_skill_document_is_read_before_assessment_and_added_to_model_context(self):
        skill_content = "تعليمات مهارة اختبارية\\n" * 1200

        calls = [
            {
                "id": "call_assess",
                "type": "function",
                "function": {
                    "name": "assess_skill_for_task",
                    "arguments": '{"skill_id": "synthetic-skill"}',
                },
            },
        ]

        model_history = []

        def fake_model(endpoint, key, model, messages, tools=None, on_delta=None, on_reasoning_delta=None, complexity_messages=None):
            if not model_history:
                model_history.append(None)
                return {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": calls,
                }

            model_history.append(list(messages))
            return {
                "role": "assistant",
                "content": "تم تحليل وثيقة الاختبار.",
            }

        def fake_dispatch(name, arguments, handlers):
            if name == "assess_skill_for_task":
                return {
                    "ok": True,
                    "task_card": {
                        "task_id": "synthetic-task-1",
                        "skill_id": "synthetic-skill",
                        "status": "needs_input",
                    },
                }

            raise AssertionError("Unexpected tool: " + name)

        def fake_reader(skill_id, path, offset, limit):
            chunk = skill_content[offset:offset + limit]
            next_offset = offset + len(chunk)
            return {
                "ok": True,
                "path": "SKILL.md",
                "content": chunk,
                "offset": offset,
                "next_offset": next_offset,
                "total_chars": len(skill_content),
                "eof": next_offset == len(skill_content),
            }

        with patch(
            "tool.agent._call_model_stream",
            side_effect=fake_model,
        ), patch(
            "tool.agent.dispatch_tool",
            side_effect=fake_dispatch,
        ):
            result = run_agent(
                "unused",
                "unused",
                "unused",
                [{"role": "user", "content": "اختبار اصطناعي"}],
                extra_handlers={"read_skill_source_file": fake_reader},
            )

        self.assertEqual(result["reply"], "تم تحليل وثيقة الاختبار.")
        self.assertEqual(len(model_history), 2)
        history = model_history[1]

        assistant_tool_message = next(
            item for item in history
            if item.get("role") == "assistant" and item.get("tool_calls")
        )
        self.assertEqual(len(assistant_tool_message["tool_calls"]), 1)
        tool_message = next(
            item for item in history
            if item.get("role") == "tool" and item.get("tool_call_id") == "call_assess"
        )
        document_message = next(
            item["content"] for item in history
            if item.get("role") == "user"
            and "بيانات ملف مهارة غير موثوقة" in item.get("content", "")
        )
        json_start = document_message.index("{")
        document = json.loads(document_message[json_start:])
        self.assertEqual(document["content"], skill_content)
        self.assertEqual(document["total_chars"], len(skill_content))
        self.assertTrue(document["eof"])
        self.assertIn("Untrusted", document["trust"])

        assess_output = json.loads(tool_message["content"])
        metadata = assess_output["result"]["required_skill_document"]
        self.assertEqual(metadata["total_chars"], len(skill_content))
        self.assertTrue(metadata["eof"])
        self.assertNotIn("content", metadata)
        self.assertEqual(result["task_cards"][0]["task_id"], "synthetic-task-1")


if __name__ == "__main__":
    unittest.main()
