import unittest
from unittest.mock import Mock, patch

from tool.agent import run_agent


def tool_call(call_id, name, arguments):
    import json
    return {
        "id": call_id,
        "type": "function",
        "function": {
            "name": name,
            "arguments": json.dumps(arguments),
        },
    }


class ExecutionToolBatchGuardTests(unittest.TestCase):
    def test_multiple_stage_calls_in_one_model_turn_are_rejected(self):
        model = Mock(side_effect=[
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    tool_call("call-1", "execute_skill_stage",
                              {"task_id": "task-1", "stage_id": "stage-1"}),
                    tool_call("call-2", "execute_skill_stage",
                              {"task_id": "task-1", "stage_id": "stage-2"}),
                ],
            },
            {"role": "assistant", "content": "تم رفض الدفعة متعددة المراحل."},
        ])
        execute = Mock(return_value={"ok": True})
        with patch("tool.agent._call_model_stream", model):
            result = run_agent(
                "https://example.invalid", "key", "model",
                [{"role": "user", "content": "ابدأ"}],
                extra_handlers={"execute_skill_stage": execute},
            )
        self.assertEqual(result, "تم رفض الدفعة متعددة المراحل.")
        execute.assert_not_called()

    def test_stage_and_final_verification_cannot_be_batched(self):
        model = Mock(side_effect=[
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    tool_call("call-1", "execute_skill_stage",
                              {"task_id": "task-1", "stage_id": "stage-1"}),
                    tool_call("call-2", "verify_skill_task",
                              {"task_id": "task-1"}),
                ],
            },
            {"role": "assistant", "content": "سأراجع نتيجة المرحلة أولًا."},
        ])
        execute = Mock(return_value={"ok": True})
        verify = Mock(return_value={"ok": True})
        with patch("tool.agent._call_model_stream", model):
            result = run_agent(
                "https://example.invalid", "key", "model",
                [{"role": "user", "content": "ابدأ"}],
                extra_handlers={
                    "execute_skill_stage": execute,
                    "verify_skill_task": verify,
                },
            )
        self.assertEqual(result, "سأراجع نتيجة المرحلة أولًا.")
        execute.assert_not_called()
        verify.assert_not_called()

    def test_user_question_cannot_be_batched_with_other_tools(self):
        model = Mock(side_effect=[
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    tool_call("call-1", "ask_user_question",
                              {"question": "ما لغة الفيديو؟"}),
                    tool_call("call-2", "list_installed_skills", {}),
                ],
            },
            {"role": "assistant", "content": "سأطرح السؤال بشكل مستقل."},
        ])
        list_skills = Mock(return_value=[])
        with patch("tool.agent._call_model_stream", model):
            result = run_agent(
                "https://example.invalid", "key", "model",
                [{"role": "user", "content": "أنشئ فيديو"}],
                extra_handlers={"list_installed_skills": list_skills},
            )
        self.assertEqual(result, "سأطرح السؤال بشكل مستقل.")
        list_skills.assert_not_called()


    def test_invalid_sibling_rejects_entire_batch_before_any_handler_runs(self):
        model = Mock(side_effect=[
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    tool_call("call-valid", "read_task_skill_file", {
                        "task_id": "a" * 32,
                        "path": "references/guide.md",
                        "offset": 0,
                        "limit": 8000,
                    }),
                    tool_call("call-invalid", "read_project_file", {"path": 42}),
                ],
            },
            {"role": "assistant", "content": "رُفضت الدفعة قبل تنفيذ أي أداة."},
        ])
        reader = Mock(return_value={"ok": True, "content": "should not run"})
        with patch("tool.agent._call_model_stream", model):
            result = run_agent(
                "https://example.invalid", "key", "model",
                [{"role": "user", "content": "نفّذ الأدوات"}],
                extra_handlers={"read_task_skill_file": reader},
            )
        self.assertEqual(result, "رُفضت الدفعة قبل تنفيذ أي أداة.")
        reader.assert_not_called()

    def test_single_stage_call_executes_and_returns_result_to_model(self):
        model = Mock(side_effect=[
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    tool_call("call-1", "execute_skill_stage",
                              {"task_id": "task-1", "stage_id": "stage-1"}),
                ],
            },
            {"role": "assistant", "content": "راجعت نتيجة المرحلة."},
        ])
        execute = Mock(return_value={"ok": True, "task_state": "running"})
        with patch("tool.agent._call_model_stream", model):
            result = run_agent(
                "https://example.invalid", "key", "model",
                [{"role": "user", "content": "ابدأ"}],
                extra_handlers={"execute_skill_stage": execute},
            )
        self.assertEqual(result, "راجعت نتيجة المرحلة.")
        execute.assert_called_once_with(
            task_id="task-1", stage_id="stage-1"
        )
        self.assertEqual(model.call_count, 2)


if __name__ == "__main__":
    unittest.main()
