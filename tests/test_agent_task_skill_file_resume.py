import json
import unittest
from unittest.mock import patch

from tool.agent import run_agent


class TaskSkillFileResumeTests(unittest.TestCase):
    def test_saved_task_id_can_read_skill_docs_in_a_later_agent_turn(self):
        task_id = "a" * 32
        calls = [
            {
                "id": "read_saved_skill",
                "type": "function",
                "function": {
                    "name": "read_task_skill_file",
                    "arguments": json.dumps({
                        "task_id": task_id,
                        "path": "references/guide.md",
                        "offset": 0,
                        "limit": 8000,
                    }),
                },
            }
        ]
        reader_calls = []

        def reader(**arguments):
            reader_calls.append(arguments)
            return {
                "ok": True,
                "path": arguments["path"],
                "content": "# Saved task guide",
                "offset": 0,
                "next_offset": 18,
                "total_chars": 18,
                "eof": True,
            }

        model = [
            {"role": "assistant", "content": "", "tool_calls": calls},
            {"role": "assistant", "content": "قرأت تعليمات المهمة المحفوظة."},
        ]
        with patch("tool.agent._call_model_stream", side_effect=model):
            result = run_agent(
                "unused", "unused", "unused",
                [{"role": "user", "content": "تابع المهمة المعتمدة"}],
                extra_handlers={"read_task_skill_file": reader},
            )

        self.assertEqual(result, "قرأت تعليمات المهمة المحفوظة.")
        self.assertEqual(reader_calls, [{
            "task_id": task_id,
            "path": "references/guide.md",
            "offset": 0,
            "limit": 8000,
        }])


if __name__ == "__main__":
    unittest.main()
