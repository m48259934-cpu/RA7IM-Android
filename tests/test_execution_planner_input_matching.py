import unittest

from engine.runtime.execution_planner import build_execution_plan


class ExecutionPlannerInputMatchingTests(unittest.TestCase):

    def build(self, required, supplied):
        analysis = {
            "ok": True,
            "metadata": {"name": "Input matching test"},
            "description": "",
            "inputs": [
                {
                    "value": required,
                    "requirement": "required",
                    "source": "references/inputs.md",
                    "confidence": "high",
                }
            ],
            "outputs": [],
            "dependencies": [],
            "stages": [],
            "stage_documentation": [],
            "user_gates": [],
            "quality_checks": [],
            "warnings": [],
        }
        return build_execution_plan(
            analysis,
            {"dependencies": []},
            available_inputs=supplied,
            compatibility={"status": "compatible"},
        )

    def test_generic_short_input_does_not_satisfy_specific_requirement(self):
        plan = self.build("Audio narration file", ["audio"])
        self.assertEqual(plan["status"], "partially_ready")
        self.assertEqual(plan["inputs"][0]["available"], False)
        self.assertIn("Required inputs are not supplied.", plan["reasons"])

    def test_complete_phrase_inside_attachment_description_matches(self):
        plan = self.build(
            "Narration audio (MP3/WAV)",
            ["User attached narration audio file named voice.mp3"],
        )
        self.assertEqual(plan["status"], "ready_for_review")
        self.assertEqual(plan["inputs"][0]["available"], True)

    def test_matching_is_case_insensitive_and_respects_word_boundaries(self):
        plan = self.build("Image reference", ["IMAGE REFERENCE supplied"])
        self.assertEqual(plan["inputs"][0]["available"], True)

        unrelated = self.build("Image reference", ["imagegeneration prompt"])
        self.assertEqual(unrelated["inputs"][0]["available"], False)
        self.assertEqual(unrelated["status"], "partially_ready")


    def test_partially_compatible_environment_remains_available_for_explicit_approval(self):
        analysis = {
            "ok": True,
            "metadata": {"name": "Platform-sensitive skill"},
            "description": "",
            "inputs": [],
            "outputs": [],
            "dependencies": [],
            "stages": [{"title": "Render output", "source": "SKILL.md", "line": 1}],
            "stage_documentation": [],
            "user_gates": [],
            "quality_checks": [],
            "warnings": [],
        }
        plan = build_execution_plan(
            analysis,
            {"dependencies": []},
            compatibility={"status": "partially_compatible"},
        )

        self.assertEqual(plan["status"], "ready_for_review")
        self.assertIn(
            "Some platform or optional execution paths require verification.",
            plan["reasons"],
        )


if __name__ == "__main__":
    unittest.main()
