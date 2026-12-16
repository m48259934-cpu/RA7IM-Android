import unittest

from engine.runtime.skill_analyzer import analyze_skill_data


class ReferencedSkillAnalysisTests(unittest.TestCase):

    def test_inputs_outputs_stages_dependencies_and_gates_include_references(self):
        result = analyze_skill_data({
            "ok": True,
            "skill_id": "reference-driven-skill",
            "skill_md": (
                "---\nname: Reference Driven\ndescription: Test skill\n---\n"
                "Read the detailed documents in references/.\n"
            ),
            "files": [
                {
                    "path": "SKILL.md",
                    "kind": "text",
                    "content": (
                        "---\nname: Reference Driven\n"
                        "description: Test skill\n---\n"
                        "Read references/requirements.md.\n"
                    ),
                },
                {
                    "path": "references/requirements.md",
                    "kind": "text",
                    "content": (
                        "# Inputs\n"
                        "- Required narration audio\n"
                        "- Optional brand logo\n"
                        "# Outputs\n"
                        "- Final MP4 video\n"
                        "Python and ffmpeg are required.\n"
                        "## Workflow\n"
                        "1. Prepare assets\n"
                        "2. Render final video\n"
                        "Ask the user for approval before publishing.\n"
                        "Verify that the final video matches the audio duration.\n"
                        "ffmpeg -version\n"
                    ),
                },
            ],
        })

        self.assertTrue(result["ok"])
        self.assertEqual(
            [item["value"] for item in result["inputs"]],
            ["Required narration audio", "Optional brand logo"],
        )
        self.assertEqual(
            [item["value"] for item in result["outputs"]],
            ["Final MP4 video"],
        )
        self.assertEqual(
            [item["title"] for item in result["stages"]],
            ["1. Prepare assets", "2. Render final video"],
        )
        self.assertEqual(
            [item["title"] for item in result["stage_documentation"]],
            ["1. Prepare assets", "2. Render final video"],
        )

        dependencies = {item["name"]: item for item in result["dependencies"]}
        self.assertEqual(dependencies["python"]["requirement"], "explicitly_required")
        self.assertEqual(dependencies["ffmpeg"]["requirement"], "explicitly_required")

        self.assertTrue(any("approval" in item["instruction"] for item in result["user_gates"]))
        self.assertTrue(any("matches the audio duration" in item["check"] for item in result["quality_checks"]))
        self.assertTrue(any(item["command"].startswith("ffmpeg") for item in result["commands"]))

    def test_sections_do_not_bleed_between_separate_documents(self):
        result = analyze_skill_data({
            "ok": True,
            "skill_id": "isolated-sections",
            "skill_md": "# Skill",
            "files": [
                {"path": "SKILL.md", "kind": "text", "content": "# Inputs\n"},
                {
                    "path": "references/outputs.md",
                    "kind": "text",
                    "content": "# Outputs\n- Final PDF report\n",
                },
            ],
        })

        self.assertEqual(result["inputs"], [])
        self.assertEqual(
            [item["value"] for item in result["outputs"]],
            ["Final PDF report"],
        )


if __name__ == "__main__":
    unittest.main()
