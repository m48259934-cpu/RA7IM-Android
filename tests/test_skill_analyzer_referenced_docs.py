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

    def test_discovers_unlisted_dependencies_from_common_manifests(self):
        result = analyze_skill_data({
            "ok": True,
            "skill_id": "manifest-driven-skill",
            "skill_md": "# Manifest skill",
            "files": [
                {
                    "path": "SKILL.md",
                    "kind": "text",
                    "content": "# Manifest skill\nFollow package manifests.",
                },
                {
                    "path": "package.json",
                    "kind": "text",
                    "content": (
                        '{\n  "dependencies": {\n'
                        '    "custom-render-kit": "^2.1.0",\n'
                        '    "@scope/asset-tool": "1.0.0"\n'
                        '  }\n}'
                    ),
                },
                {
                    "path": "requirements.txt",
                    "kind": "text",
                    "content": "specialized-python-lib>=1.2\n",
                },
                {
                    "path": "Cargo.toml",
                    "kind": "text",
                    "content": (
                        "[dependencies]\n"
                        'image_pipeline = "0.4"\n'
                    ),
                },
            ],
        })

        names = {item["name"] for item in result["dependencies"]}
        self.assertIn("custom-render-kit", names)
        self.assertIn("@scope/asset-tool", names)
        self.assertIn("specialized-python-lib", names)
        self.assertIn("image_pipeline", names)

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


    def test_arabic_approval_gates_and_visual_quality_checks_are_detected(self):
        result = analyze_skill_data({
            "ok": True,
            "skill_id": "arabic-story-skill",
            "skill_md": "# مهارة",
            "files": [{
                "path": "SKILL.md",
                "kind": "text",
                "content": (
                    "# مهارة\n"
                    "انتظر اختياره قبل الانتقال للمرحلة التالية.\n"
                    "انتظر الموافقة على السكريبت.\n"
                    "لا تكمل بدونه؛ اطلب تسجيل الراوي.\n"
                    "افتح الصورة وانظر إليها قبل الإخراج.\n"
                ),
            }],
        })

        gate_text = [item["instruction"] for item in result["user_gates"]]
        quality_text = [item["check"] for item in result["quality_checks"]]
        self.assertTrue(any("انتظر اختياره" in item for item in gate_text))
        self.assertTrue(any("انتظر الموافقة" in item for item in gate_text))
        self.assertTrue(any("لا تكمل بدونه" in item for item in gate_text))
        self.assertTrue(any("افتح الصورة" in item for item in quality_text))


    def test_requirement_manifest_can_document_a_fallback_dependency_as_optional(self):
        result = analyze_skill_data({
            "ok": True,
            "skill_id": "optional-transcriber",
            "skill_md": (
                "# Optional transcription backend\n"
                "faster-whisper is optional; when unavailable, use the "
                "FFmpeg and NumPy fallback.\n"
            ),
            "files": [
                {
                    "path": "SKILL.md",
                    "kind": "text",
                    "content": (
                        "# Optional transcription backend\n"
                        "faster-whisper is optional; when unavailable, use the "
                        "FFmpeg and NumPy fallback.\n"
                    ),
                },
                {
                    "path": "requirements.txt",
                    "kind": "text",
                    "content": "numpy\nplaywright\n",
                },
                {
                    "path": "requirements-optional.txt",
                    "kind": "text",
                    "content": "faster-whisper\n",
                },
            ],
        })

        dependencies = {item["name"]: item for item in result["dependencies"]}
        self.assertEqual(
            dependencies["faster-whisper"]["requirement"], "optional"
        )
        self.assertNotIn(
            "faster-whisper",
            {item["name"] for item in result["dependency_assessment"]["explicit"]},
        )


if __name__ == "__main__":
    unittest.main()
