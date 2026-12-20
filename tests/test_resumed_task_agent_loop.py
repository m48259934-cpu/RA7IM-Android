import json
import unittest
from unittest.mock import patch

from tool.agent import run_agent


TASK_ID = "a" * 32


def call(call_id, name, arguments):
    return {
        "id": call_id,
        "type": "function",
        "function": {
            "name": name,
            "arguments": json.dumps(arguments),
        },
    }


class ResumedTaskAgentLoopTests(unittest.TestCase):
    def test_resume_reads_each_stage_then_executes_one_and_verifies_last(self):
        model_turns = [
            {"role": "assistant", "content": "", "tool_calls": [
                call("get-1", "get_execution_task", {"task_id": TASK_ID})
            ]},
            {"role": "assistant", "content": "", "tool_calls": [
                call("read-1", "read_task_skill_file", {
                    "task_id": TASK_ID, "path": "stages/01.md", "offset": 0
                })
            ]},
            {"role": "assistant", "content": "", "tool_calls": [
                call("exec-1", "execute_skill_stage", {
                    "task_id": TASK_ID, "stage_id": "stage-1"
                })
            ]},
            {"role": "assistant", "content": "", "tool_calls": [
                call("get-2", "get_execution_task", {"task_id": TASK_ID})
            ]},
            {"role": "assistant", "content": "", "tool_calls": [
                call("read-2", "read_task_skill_file", {
                    "task_id": TASK_ID, "path": "stages/02.md", "offset": 0
                })
            ]},
            {"role": "assistant", "content": "", "tool_calls": [
                call("exec-2", "execute_skill_stage", {
                    "task_id": TASK_ID, "stage_id": "stage-2"
                })
            ]},
            {"role": "assistant", "content": "", "tool_calls": [
                call("verify-1", "verify_skill_task", {"task_id": TASK_ID})
            ]},
            {"role": "assistant", "content": "اكتملت المهمة بعد التحقق النهائي."},
        ]
        dispatched = []

        def dispatch(name, arguments, handlers):
            dispatched.append((name, dict(arguments)))
            if name == "get_execution_task":
                return {"task_id": TASK_ID, "execution_authorized": True}
            if name == "read_task_skill_file":
                return {
                    "ok": True, "path": arguments["path"], "content": "تعليمات كاملة",
                    "offset": 0, "next_offset": 12, "total_chars": 12, "eof": True,
                }
            if name == "execute_skill_stage":
                stage_id = arguments["stage_id"]
                return {
                    "ok": True, "task_id": TASK_ID, "task_state": "running",
                    "stage_result": {"ok": True, "stage_id": stage_id},
                    "stage_progress": [
                        {"stage_id": "stage-1", "status": "verified"},
                        {"stage_id": "stage-2", "status": "verified" if stage_id == "stage-2" else "queued"},
                    ],
                }
            if name == "verify_skill_task":
                return {"ok": True, "task_id": TASK_ID, "task_state": "completed"}
            raise AssertionError("Unexpected tool: " + name)

        with (
            patch("tool.agent._call_model_stream", side_effect=model_turns),
            patch("tool.agent.dispatch_tool", side_effect=dispatch),
        ):
            result = run_agent(
                "unused", "unused", "unused",
                [{"role": "user", "content": "تابع المهمة المعتمدة"}],
            )

        self.assertEqual(result, "اكتملت المهمة بعد التحقق النهائي.")
        self.assertEqual([name for name, _ in dispatched], [
            "get_execution_task",
            "read_task_skill_file",
            "execute_skill_stage",
            "get_execution_task",
            "read_task_skill_file",
            "execute_skill_stage",
            "verify_skill_task",
        ])
        self.assertEqual(
            [args["stage_id"] for name, args in dispatched if name == "execute_skill_stage"],
            ["stage-1", "stage-2"],
        )
        self.assertEqual(
            [args["path"] for name, args in dispatched if name == "read_task_skill_file"],
            ["stages/01.md", "stages/02.md"],
        )

    def test_stage_execution_cannot_be_batched_with_task_read_or_another_tool(self):
        model_turns = [
            {"role": "assistant", "content": "", "tool_calls": [
                call("exec-1", "execute_skill_stage", {
                    "task_id": TASK_ID, "stage_id": "stage-1"
                }),
                call("get-1", "get_execution_task", {"task_id": TASK_ID}),
            ]},
            {"role": "assistant", "content": "توقفت قبل التنفيذ."},
        ]
        dispatched = []

        with (
            patch("tool.agent._call_model_stream", side_effect=model_turns),
            patch("tool.agent.dispatch_tool", side_effect=lambda *args: dispatched.append(args)),
        ):
            result = run_agent(
                "unused", "unused", "unused",
                [{"role": "user", "content": "تابع المهمة"}],
            )

        self.assertEqual(result, "توقفت قبل التنفيذ.")
        self.assertEqual(dispatched, [])


    def test_resume_reads_agent_stage_then_completes_and_verifies_it(self):
        model_turns = [
            {"role": "assistant", "content": "", "tool_calls": [
                call("get-agent-1", "get_execution_task", {"task_id": TASK_ID})
            ]},
            {"role": "assistant", "content": "", "tool_calls": [
                call("read-agent-1", "read_task_skill_file", {
                    "task_id": TASK_ID, "path": "stages/01.md", "offset": 0
                })
            ]},
            {"role": "assistant", "content": "", "tool_calls": [
                call("complete-agent-1", "complete_agent_stage", {
                    "task_id": TASK_ID,
                    "stage_id": "stage-1",
                    "summary": "Created and checked the requested draft.",
                    "artifacts": ["outputs/draft.md"],
                })
            ]},
            {"role": "assistant", "content": "", "tool_calls": [
                call("verify-agent-1", "verify_skill_task", {"task_id": TASK_ID})
            ]},
            {"role": "assistant", "content": "اكتملت المرحلة بعد التحقق النهائي."},
        ]
        dispatched = []

        def dispatch(name, arguments, handlers):
            dispatched.append((name, dict(arguments)))
            if name == "get_execution_task":
                return {
                    "task_id": TASK_ID,
                    "execution_authorized": True,
                    "state": "running",
                }
            if name == "read_task_skill_file":
                return {
                    "ok": True, "path": arguments["path"],
                    "content": "اكتب المسودة وفق متطلبات المهارة.",
                    "offset": 0, "next_offset": 35,
                    "total_chars": 35, "eof": True,
                }
            if name == "complete_agent_stage":
                return {
                    "ok": True, "task_id": TASK_ID, "task_state": "running",
                    "stage_progress": [{"stage_id": "stage-1", "status": "verified"}],
                    "commands_executed": False,
                }
            if name == "verify_skill_task":
                return {"ok": True, "task_id": TASK_ID, "task_state": "completed"}
            raise AssertionError("Unexpected tool: " + name)

        with (
            patch("tool.agent._call_model_stream", side_effect=model_turns),
            patch("tool.agent.dispatch_tool", side_effect=dispatch),
        ):
            result = run_agent(
                "unused", "unused", "unused",
                [{"role": "user", "content": "تابع المهمة المعتمدة"}],
            )

        self.assertEqual(result, "اكتملت المرحلة بعد التحقق النهائي.")
        self.assertEqual([name for name, _ in dispatched], [
            "get_execution_task",
            "read_task_skill_file",
            "complete_agent_stage",
            "verify_skill_task",
        ])
        self.assertEqual(
            dispatched[2][1],
            {
                "task_id": TASK_ID,
                "stage_id": "stage-1",
                "summary": "Created and checked the requested draft.",
                "artifacts": ["outputs/draft.md"],
            },
        )


if __name__ == "__main__":
    unittest.main()
