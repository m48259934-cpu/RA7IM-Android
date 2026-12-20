import unittest

from engine.runtime.execution_engine import (
    prepare_execution,
    validate_execution_manifest,
)
from engine.runtime.execution_planner import build_execution_plan
from engine.runtime.skill_analyzer import analyze_skill_data


class InlineSkillCommandTests(unittest.TestCase):
    def test_inline_stage_commands_form_production_manifest(self):
        skill_text = (
            "---\n"
            "name: animator\n"
            "description: Render a narrated 2D video.\n"
            "---\n"
            "## المراحل\n"
            "1. **التفريغ**: `python scripts/transcribe.py ../inputs/voice.mp3 ../work/script.txt > ../work/words.json`\n"
            "2. **فحص اللقطات**: `python scripts/render.py ../work/story.json --stills ../work/sheet.jpg`\n"
            "3. **الإخراج**: `python scripts/render.py ../work/story.json --audio ../inputs/voice.mp3 --out ../outputs/video.mp4`\n"
            "## التثبيت\n"
            "`pip install -r requirements.txt`\n"
        )
        analysis = analyze_skill_data({
            "ok": True,
            "skill_id": "animator",
            "skill_md": skill_text,
            "files": [
                {
                    "path": "SKILL.md",
                    "kind": "text",
                    "content": skill_text,
                },
                {
                    "path": "references/how-it-was-built.md",
                    "kind": "text",
                    "content": (
                        "python scripts/transcribe.py ../inputs/voice.mp3 ../work/script.txt > ../work/words.json\n"
                        "python scripts/render.py ../work/story.json --stills ../work/sheet.jpg\n"
                        "python scripts/render.py ../work/story.json --audio ../inputs/voice.mp3 --out ../outputs/video.mp4"
                    ),
                },
            ],
        })

        self.assertEqual(len(analysis["stages"]), 3)
        self.assertEqual(len(analysis["commands"]), 4)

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
        categories = [item["category"] for item in plan["commands"]]
        self.assertEqual(categories.count("production_candidate"), 3)
        self.assertEqual(categories.count("installation"), 1)

        preparation = prepare_execution(plan)
        self.assertTrue(preparation["execution_ready"], preparation)
        self.assertEqual(preparation["command_count"], 3)
        self.assertEqual(preparation["excluded_command_count"], 1)
        self.assertEqual(
            [item["stage_id"] for item in preparation["execution_manifest"]],
            ["stage_001", "stage_002", "stage_003"],
        )

        reviewed_plan = dict(plan)
        reviewed_plan["execution_preparation"] = preparation
        self.assertTrue(validate_execution_manifest(reviewed_plan)["ok"])


if __name__ == "__main__":
    unittest.main()
