import json
import unittest
from unittest.mock import patch

from tool.agent import run_agent


class ReferencedSkillDocumentIntegrationTests(unittest.TestCase):

    def test_all_referenced_docs_are_read_before_assessment_and_sent_to_model(self):
        skill_files = {
            "SKILL.md": "# Skill\n[Guide](references/guide.md)\n",
            "references/guide.md": "# Guide\n[Details](details.md)\n",
            "references/details.md": "# Details\nFull instructions.\n",
        }
        tool_call = {
            "id": "assess_1",
            "type": "function",
            "function": {
                "name": "assess_skill_for_task",
                "arguments": '{"skill_id":"demo-skill"}',
            },
        }
        model_turns = []
        calls = []

        def fake_model(endpoint, key, model, messages, tools=None, on_delta=None, on_reasoning_delta=None, complexity_messages=None):
            model_turns.append(list(messages))
            if len(model_turns) == 1:
                return {"role": "assistant", "content": "", "tool_calls": [tool_call]}
            return {"role": "assistant", "content": "قرأت جميع وثائق المهارة."}

        def fake_dispatch(name, arguments, handlers):
            self.assertEqual(name, "assess_skill_for_task")
            self.assertEqual([item[1] for item in calls], list(skill_files.keys()))
            self.assertEqual(calls[-1][2], 0)
            return {
                "ok": True,
                "task_card": {
                    "task_id": "task-1",
                    "skill_id": "demo-skill",
                    "status": "needs_input",
                },
            }

        def fake_reader(skill_id, path, offset, limit):
            calls.append((skill_id, path, offset))
            self.assertEqual(skill_id, "demo-skill")
            value = skill_files.get(path)
            if value is None:
                return {"ok": False, "error": "missing"}
            chunk = value[offset:offset + limit]
            next_offset = offset + len(chunk)
            return {
                "ok": True,
                "path": path,
                "content": chunk,
                "offset": offset,
                "next_offset": next_offset,
                "total_chars": len(value),
                "eof": next_offset == len(value),
            }

        with patch("tool.agent._call_model_stream", side_effect=fake_model), patch(
            "tool.agent.dispatch_tool", side_effect=fake_dispatch
        ):
            result = run_agent(
                "unused", "unused", "unused",
                [{"role": "user", "content": "استخدم المهارة"}],
                extra_handlers={"read_skill_source_file": fake_reader},
            )

        self.assertEqual(result["reply"], "قرأت جميع وثائق المهارة.")
        history = model_turns[1]
        tool_message = next(item for item in history if item.get("role") == "tool")
        self.assertEqual(tool_message["tool_call_id"], "assess_1")
        document_messages = [
            item for item in history
            if item.get("role") == "user"
            and "بيانات ملف مهارة غير موثوقة" in item.get("content", "")
        ]
        self.assertEqual(len(document_messages), 3)

        loaded = []
        for message in document_messages:
            payload = message["content"][message["content"].find("{"): ]
            loaded.append(json.loads(payload))

        self.assertEqual(
            [document["path"] for document in loaded],
            ["SKILL.md", "references/guide.md", "references/details.md"],
        )
        self.assertEqual(
            [document["content"] for document in loaded],
            list(skill_files.values()),
        )

    def test_missing_reference_prevents_task_assessment_dispatch(self):
        tool_call = {
            "id": "assess_missing",
            "type": "function",
            "function": {
                "name": "assess_skill_for_task",
                "arguments": '{"skill_id":"demo-skill"}',
            },
        }
        model_turns = []
        dispatch_calls = []

        def fake_model(endpoint, key, model, messages, tools=None, on_delta=None, on_reasoning_delta=None, complexity_messages=None):
            model_turns.append(list(messages))
            if len(model_turns) == 1:
                return {"role": "assistant", "content": "", "tool_calls": [tool_call]}
            return {"role": "assistant", "content": "تعذر تقييم المهارة بسبب مرجع مفقود."}

        def fake_reader(skill_id, path, offset, limit):
            if path == "SKILL.md":
                content = "# Skill\n[Missing](references/missing.md)\n"
                chunk = content[offset:offset + limit]
                return {
                    "ok": True, "path": path, "content": chunk,
                    "offset": offset, "next_offset": offset + len(chunk),
                    "total_chars": len(content), "eof": True,
                }
            return {"ok": False, "error": "missing"}

        def fake_dispatch(name, arguments, handlers):
            dispatch_calls.append(name)
            return {"ok": True, "task_card": {"task_id": "should-not-exist", "skill_id": "demo-skill"}}

        with patch("tool.agent._call_model_stream", side_effect=fake_model), patch(
            "tool.agent.dispatch_tool", side_effect=fake_dispatch
        ):
            result = run_agent(
                "unused", "unused", "unused",
                [{"role": "user", "content": "استخدم المهارة"}],
                extra_handlers={"read_skill_source_file": fake_reader},
            )

        self.assertEqual(dispatch_calls, [])
        tool_result_message = next(
            item for item in model_turns[1]
            if item.get("role") == "tool" and item.get("tool_call_id") == "assess_missing"
        )
        tool_result = json.loads(tool_result_message["content"])
        self.assertFalse(tool_result["ok"])
        self.assertIn("missing", tool_result["error"])


if __name__ == "__main__":
    unittest.main()
