import tempfile
import unittest
from pathlib import Path

from engine.runtime.execution_controller import ExecutionController
from engine.runtime.execution_engine import prepare_execution
from engine.runtime.execution_planner import build_execution_plan
from engine.runtime.skill_analyzer import analyze_skill_data
from engine.runtime.stage_execution import execute_single_stage
from engine.runtime.verification_engine import snapshot_workspace


SKILL_CASES = [
    {
        "domain": "data analysis",
        "input": "sales CSV file",
        "output": "cleaned sales CSV",
        "stage_one": "Clean sales data",
        "command_one": "python scripts/clean_sales.py",
        "stage_two": "Export sales report",
        "command_two": "python scripts/export_sales.py",
    },
    {
        "domain": "document production",
        "input": "meeting transcript",
        "output": "meeting minutes document",
        "stage_one": "Extract decisions",
        "command_one": "python scripts/extract_decisions.py",
        "stage_two": "Generate minutes",
        "command_two": "python scripts/generate_minutes.py",
    },
    {
        "domain": "image processing",
        "input": "product image",
        "output": "optimized product image",
        "stage_one": "Inspect product image",
        "command_one": "python scripts/inspect_image.py",
        "stage_two": "Export optimized image",
        "command_two": "python scripts/export_image.py",
    },
]


class GenericSkillAgentPipelineTests(unittest.TestCase):
    def _analysis(self, case):
        skill_md = (
            "# Synthetic " + case["domain"] + " skill\n\n"
            "## Inputs\n"
            "Input: " + case["input"] + "\n\n"
            "## Outputs\n"
            "Output: " + case["output"] + "\n\n"
            "## Workflow\n"
            "### 1. " + case["stage_one"] + "\n"
            + case["command_one"] + "\n\n"
            "### 2. " + case["stage_two"] + "\n"
            + case["command_two"] + "\n"
        )
        return analyze_skill_data({
            "ok": True,
            "skill_id": "synthetic-" + case["domain"].replace(" ", "-"),
            "skill_md": skill_md,
            "files": [{
                "path": "SKILL.md",
                "kind": "text",
                "content": skill_md,
            }],
            "file_count": 1,
            "truncated": False,
            "errors": [],
        })

    def test_multiple_domains_flow_from_analysis_to_approved_verified_stages(self):
        for case in SKILL_CASES:
            with self.subTest(domain=case["domain"]), tempfile.TemporaryDirectory() as temp:
                analysis = self._analysis(case)
                self.assertTrue(analysis["ok"])
                self.assertEqual(len(analysis["stages"]), 2)
                self.assertEqual(len(analysis["commands"]), 2)

                plan = build_execution_plan(
                    analysis,
                    {"dependencies": []},
                    available_inputs=[
                        "User supplied " + case["input"] + " attachment"
                    ],
                    compatibility={
                        "status": "compatible",
                        "unsupported_dependencies": [],
                        "failed_dependencies": [],
                    },
                )
                self.assertEqual(plan["status"], "ready_for_review", plan["reasons"])
                self.assertEqual(
                    [item["category"] for item in plan["commands"]],
                    ["production_candidate", "production_candidate"],
                )

                preparation = prepare_execution(plan)
                self.assertTrue(preparation["execution_ready"], preparation)
                self.assertTrue(preparation["commands_executable"], preparation)
                plan["execution_preparation"] = preparation

                root = Path(temp)
                workspace = root / "workspace"
                (workspace / "skill").mkdir(parents=True)
                (workspace / "inputs").mkdir()
                (workspace / "outputs").mkdir()
                controller = ExecutionController(root / "tasks.sqlite3")
                task = controller.create_task(analysis["skill_id"])
                task_id = task["task_id"]

                for state in ("analyzing", "checking", "planning"):
                    controller.transition(task_id, state)
                controller.set_plan(task_id, plan)
                reviewed = controller.get_task(task_id)
                self.assertEqual(reviewed["state"], "awaiting_approval")
                self.assertFalse(reviewed["execution_authorized"])

                controller.approve_task(task_id, True)
                controller.transition(task_id, "running")

                def fake_runner(_task_id, argv, cwd="skill", timeout=300):
                    output = workspace / "outputs" / (case["domain"].replace(" ", "_") + ".txt")
                    output.write_text("synthetic result from " + argv[-1], encoding="utf-8")
                    return {
                        "ok": True,
                        "returncode": 0,
                        "stdout": "synthetic command completed",
                        "stderr": "",
                    }

                for stage in preparation["stages"]:
                    result = execute_single_stage(
                        task_id,
                        plan,
                        stage["stage_id"],
                        controller,
                        fake_runner,
                        workspace,
                        snapshot_workspace,
                    )
                    self.assertTrue(result["ok"], result)

                final_task = controller.get_task(task_id)
                self.assertEqual(
                    [item["status"] for item in final_task["stage_progress"]],
                    ["verified", "verified"],
                )
                self.assertTrue(final_task["execution_authorized"])
                self.assertFalse(final_task["executed_skill_code"])
                self.assertEqual(
                    [item["status"] for item in final_task["execution_progress"]],
                    ["completed", "completed"],
                )
                self.assertTrue((workspace / "outputs" /
                                 (case["domain"].replace(" ", "_") + ".txt")).is_file())

    def test_missing_required_input_never_reaches_approval(self):
        case = SKILL_CASES[0]
        analysis = self._analysis(case)
        plan = build_execution_plan(
            analysis,
            {"dependencies": []},
            available_inputs=[],
            compatibility={
                "status": "compatible",
                "unsupported_dependencies": [],
                "failed_dependencies": [],
            },
        )
        self.assertEqual(plan["status"], "partially_ready")
        self.assertIn("Required inputs are not supplied.", plan["reasons"])
        self.assertFalse(plan["execution_authorized"])


if __name__ == "__main__":
    unittest.main()
