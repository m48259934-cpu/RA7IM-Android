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


    def test_agent_stage_completion_cannot_be_batched_with_other_tools(self):
        model = Mock(side_effect=[
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    tool_call("call-1", "complete_agent_stage", {
                        "task_id": "task-1", "stage_id": "stage-1",
                        "summary": "Collected the required project details.",
                    }),
                    tool_call("call-2", "list_installed_skills", {}),
                ],
            },
            {"role": "assistant", "content": "سأكمل المرحلة المستقلة أولًا."},
        ])
        complete = Mock(return_value={"ok": True})
        with patch("tool.agent._call_model_stream", model):
            result = run_agent(
                "https://example.invalid", "key", "model",
                [{"role": "user", "content": "تابع"}],
                extra_handlers={"complete_agent_stage": complete},
            )
        self.assertEqual(result, "سأكمل المرحلة المستقلة أولًا.")
        complete.assert_not_called()


    def test_file_revision_cannot_be_batched_with_other_tools(self):
        model = Mock(side_effect=[
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    tool_call("call-1", "revise_task_file", {
                        "task_id": "a" * 32,
                        "stage_id": "stage-1",
                        "path": "outputs/draft.md",
                        "expected_sha256": "0" * 64,
                        "content": "Revised draft.",
                    }),
                    tool_call("call-2", "list_installed_skills", {}),
                ],
            },
            {"role": "assistant", "content": "سأراجع الملف وحده بعد فحص نتيجة المراجعة."},
        ])
        revise = Mock(return_value={"ok": True})
        with patch("tool.agent._call_model_stream", model):
            result = run_agent(
                "https://example.invalid", "key", "model",
                [{"role": "user", "content": "راجع المخرج"}],
                extra_handlers={"revise_task_file": revise},
            )
        self.assertEqual(result, "سأراجع الملف وحده بعد فحص نتيجة المراجعة.")
        revise.assert_not_called()


if __name__ == "__main__":
    unittest.main()
