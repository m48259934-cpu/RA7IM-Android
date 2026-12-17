import unittest

from engine.runtime.command_mapper import classify_and_map_commands
from engine.runtime.execution_engine import prepare_execution


class CommandClassificationTests(unittest.TestCase):
    def analysis(self, command, line=12, stage_text=None):
        return {
            "commands": [{
                "command": command,
                "source": "SKILL.md",
                "line": line,
                "executed": False,
            }],
            "stages": [{"title": "Render final video", "source": "SKILL.md", "line": 10}],
            "stage_documentation": [{
                "stage_id": "stage_001",
                "title": "Render final video",
                "source": "SKILL.md",
                "line": 10,
                "end_line": 20,
                "text": stage_text or "## 1. Render final video\\nCreate and export the final video.",
            }],
        }

    def test_production_command_maps_to_documented_stage(self):
        result = classify_and_map_commands(self.analysis("python render_video.py"))
        self.assertEqual(result[0]["category"], "production_candidate")
        self.assertEqual(result[0]["stage_id"], "stage_001")
        self.assertTrue(result[0]["eligible_for_execution"])

    def test_custom_cli_install_command_is_blocked(self):
        result = classify_and_map_commands(
            self.analysis("custom-tool install extension")
        )
        self.assertEqual(result[0]["category"], "installation")
        self.assertFalse(result[0]["eligible_for_execution"])

    def test_validation_command_is_never_production(self):
        result = classify_and_map_commands(self.analysis("python tools/validate_project.py"))
        self.assertEqual(result[0]["category"], "validation")
        self.assertFalse(result[0]["eligible_for_execution"])

    def test_install_command_is_blocked(self):
        result = classify_and_map_commands(self.analysis("pip install package"))
        self.assertEqual(result[0]["category"], "installation")
        self.assertFalse(result[0]["eligible_for_execution"])

    def test_unmapped_command_is_blocked(self):
        result = classify_and_map_commands(self.analysis("python render_video.py", line=90))
        self.assertEqual(result[0]["category"], "unmapped")
        self.assertIsNone(result[0]["stage_id"])


    def test_planner_preserves_classification_and_stage_mapping(self):
        from engine.runtime.execution_planner import build_execution_plan
        analysis = {
            "ok": True,
            "metadata": {"name": "Synthetic"},
            "description": "",
            "inputs": [],
            "outputs": [],
            "dependencies": [],
            "stages": [{"title": "Render final video", "source": "SKILL.md", "line": 10}],
            "stage_documentation": [{
                "stage_id": "stage_001", "title": "Render final video",
                "source": "SKILL.md", "line": 10, "end_line": 20,
                "text": "## 1. Render final video\\nCreate the final video.",
            }],
            "commands": [{
                "command": "python render_video.py",
                "source": "SKILL.md", "line": 12,
            }],
            "user_gates": [], "quality_checks": [], "warnings": [],
        }
        plan = build_execution_plan(
            analysis, {"dependencies": []}, available_inputs=[],
            compatibility={"status": "compatible", "unsupported_dependencies": [], "failed_dependencies": []},
        )
        self.assertEqual(plan["commands"][0]["category"], "production_candidate")
        self.assertEqual(plan["commands"][0]["stage_id"], "stage_001")
        self.assertTrue(plan["commands"][0]["requires_review"])
        self.assertFalse(plan["execution_authorized"])

    def test_execution_engine_rejects_validation_command(self):
        plan = {
            "ok": True,
            "status": "ready_for_review",
            "stages": [{"title": "Render"}],
            "commands": [{
                "command": "python tools/validate_project.py",
                "category": "validation",
                "stage_id": "stage_001",
            }],
        }
        result = prepare_execution(plan)
        self.assertFalse(result["execution_ready"])
        self.assertEqual(result["status"], "unsupported_commands")

    def test_execution_engine_rejects_unknown_stage(self):
        plan = {
            "ok": True,
            "status": "ready_for_review",
            "stages": [{"title": "Render"}],
            "commands": [{
                "command": "python render_video.py",
                "category": "production_candidate",
                "stage_id": "stage_099",
            }],
        }
        result = prepare_execution(plan)
        self.assertFalse(result["execution_ready"])


    def test_transcription_stdout_redirection_remains_a_mapped_production_command(self):
        command = (
            "python scripts/transcribe.py ../inputs/voice.mp3 "
            "../work/script.txt > ../work/words.json"
        )
        analysis = self.analysis(command)
        mapped = classify_and_map_commands(analysis)
        self.assertEqual(mapped[0]["category"], "production_candidate")
        self.assertEqual(mapped[0]["stage_id"], "stage_001")

        preparation = prepare_execution({
            "ok": True,
            "status": "ready_for_review",
            "stages": analysis["stages"],
            "commands": mapped,
        })
        self.assertTrue(preparation["execution_ready"], preparation)
        self.assertEqual(
            preparation["execution_manifest"][0]["stdout_path"],
            "work/words.json",
        )
        self.assertEqual(
            preparation["execution_manifest"][0]["argv"],
            [
                "python", "scripts/transcribe.py",
                "../inputs/voice.mp3", "../work/script.txt",
            ],
        )

    def test_render_preview_flag_is_a_production_stage_not_validation(self):
        command = (
            "python scripts/render.py ../work/scenes.json "
            "--audio ../inputs/voice.mp3 --preview"
        )
        result = classify_and_map_commands(self.analysis(command))
        self.assertEqual(result[0]["category"], "production_candidate")
        self.assertTrue(result[0]["eligible_for_execution"])


if __name__ == "__main__":
    unittest.main()
