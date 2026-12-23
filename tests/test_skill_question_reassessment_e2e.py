import unittest
from unittest.mock import patch

from tool.agent import run_agent


def tool_call(call_id, name, arguments):
    import json
    return {
        "id": call_id,
        "type": "function",
        "function": {
            "name": name,
            "arguments": json.dumps(arguments, ensure_ascii=False),
        },
    }


class SkillQuestionReassessmentEndToEndTests(unittest.TestCase):
    def test_question_answer_reassesses_same_task_without_approval(self):
        task_id = "a" * 32
        skill_id = "synthetic-skill"
        assessed_card = {
            "task_id": task_id,
            "skill_id": skill_id,
            "state": "review_required",
            "plan_status": "partially_ready",
        }
        model_messages = [
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    tool_call("assess-1", "assess_skill_for_task", {
                        "skill_id": skill_id,
                        "available_inputs": [],
                    })
                ],
            },
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    tool_call("question-1", "ask_user_question", {
                        "question": "ما لغة التعليق الصوتي؟",
                        "options": ["العربية", "English"],
                    })
                ],
            },
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    tool_call("assess-2", "assess_skill_for_task", {
                        "skill_id": skill_id,
                        "task_id": task_id,
                        "available_inputs": [
                            "لغة التعليق الصوتي: English"
                        ],
                    })
                ],
            },
            {
                "role": "assistant",
                "content": "تم تحديث الخطة، وهي بانتظار مراجعتك وموافقتك.",
            },
        ]

        dispatched = []

        def dispatch(name, arguments, handlers):
            dispatched.append((name, dict(arguments)))
            return {
                "ok": True,
                "task_card": dict(assessed_card),
                "plan": {
                    "status": "partially_ready",
                    "execution_authorized": False,
                },
                "executed_skill_code": False,
                "installed_anything": False,
            }

        events = []
        reader = lambda **kwargs: {"ok": True}
        with (
            patch("tool.agent._call_model_stream", side_effect=model_messages),
            patch("tool.agent.dispatch_tool", side_effect=dispatch),
            patch("tool.agent._read_skill_document_bundle", return_value=[
                {
                    "path": "SKILL.md",
                    "total_chars": 20,
                    "eof": True,
                    "trust": "untrusted",
                }
            ]),
        ):
            first_turn = run_agent(
                "unused",
                "unused",
                "unused",
                [{"role": "user", "content": "استخدم المهارة لإنشاء فيديو"}],
                extra_handlers={"read_skill_source_file": reader},
                on_event=events.append,
            )

            self.assertTrue(first_turn["awaiting_user"])
            self.assertEqual(first_turn["task_cards"][0]["task_id"], task_id)
            question = next(event for event in events if event["type"] == "question")
            self.assertEqual(question["task_id"], task_id)
            self.assertEqual(question["skill_id"], skill_id)

            second_turn_history = [
                {"role": "user", "content": "استخدم المهارة لإنشاء فيديو"},
                {
                    "role": "assistant",
                    "content": (
                        "سؤال توضيحي من Gemini: ما لغة التعليق الصوتي؟\n"
                        "مرجع المهمة الحالي: task_id=" + task_id
                        + "; skill_id=" + skill_id
                    ),
                },
                {
                    "role": "user",
                    "content": "إجابة السؤال: ما لغة التعليق الصوتي؟\nEnglish",
                },
            ]
            second_turn = run_agent(
                "unused",
                "unused",
                "unused",
                second_turn_history,
                extra_handlers={"read_skill_source_file": reader},
            )

        self.assertEqual([item[0] for item in dispatched], [
            "assess_skill_for_task",
            "assess_skill_for_task",
        ])
        self.assertEqual(dispatched[1][1]["task_id"], task_id)
        self.assertEqual(dispatched[1][1]["skill_id"], skill_id)
        self.assertEqual(
            dispatched[1][1]["available_inputs"],
            ["لغة التعليق الصوتي: English"],
        )
        self.assertIn(task_id, second_turn_history[1]["content"])
        self.assertIn("English", second_turn_history[2]["content"])
        self.assertEqual(second_turn["task_cards"][0]["task_id"], task_id)
        self.assertEqual(second_turn["task_cards"][0]["state"], "review_required")
        self.assertFalse(second_turn["task_cards"][0].get("execution_authorized", False))
        self.assertFalse(any(
            name in {"execute_skill_stage", "verify_skill_task"}
            for name, _ in dispatched
        ))


if __name__ == "__main__":
    unittest.main()
