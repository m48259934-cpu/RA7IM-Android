import subprocess
import unittest
from unittest.mock import patch

from engine.runtime.environment_checker import _probe, check_skill_environment
from engine.runtime.skill_analyzer import analyze_skill_data


class GenericSkillDependencyTests(unittest.TestCase):
    def test_manifest_dependencies_are_not_limited_to_known_video_tools(self):
        result = analyze_skill_data({
            "ok": True,
            "skill_id": "generic-manifest-skill",
            "skill_md": "# Generic skill",
            "files": [
                {
                    "path": "SKILL.md",
                    "kind": "text",
                    "content": "# Generic skill\nUse the manifests to resolve dependencies.",
                },
                {
                    "path": "package.json",
                    "kind": "text",
                    "content": (
                        '{\n'
                        '  "dependencies": {\n'
                        '    "custom-render-kit": "^2.1.0",\n'
                        '    "@scope/asset-tool": "1.0.0"\n'
                        '  }\n'
                        '}'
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
                    "content": '[dependencies]\nimage_pipeline = "0.4"\n',
                },
            ],
        })

        names = {item["name"] for item in result["dependencies"]}
        self.assertTrue({
            "custom-render-kit",
            "@scope/asset-tool",
            "specialized-python-lib",
            "image_pipeline",
        }.issubset(names))

    def test_arbitrary_shell_prompt_commands_are_extracted_from_skill_docs(self):
        result = analyze_skill_data({
            "ok": True,
            "skill_id": "custom-cli-skill",
            "skill_md": "# Custom CLI skill",
            "files": [{
                "path": "SKILL.md",
                "kind": "text",
                "content": (
                    "# Workflow\n"
                    "1. Produce output\n"
                    "$ custom-renderer render --preset clean\n"
                ),
            }],
        })

        self.assertEqual(len(result["commands"]), 1)
        self.assertEqual(
            result["commands"][0]["command"],
            "custom-renderer render --preset clean",
        )

    def test_unknown_executable_is_discovered_without_running_it(self):
        with patch(
            "engine.runtime.environment_checker.shutil.which",
            return_value="/usr/local/bin/custom-renderer",
        ), patch(
            "engine.runtime.environment_checker.subprocess.run"
        ) as run:
            result = _probe("custom-renderer")

        self.assertEqual(result["status"], "available")
        self.assertEqual(result["probe"], "generic_executable_discovery")
        self.assertIsNone(result["operational"])
        run.assert_not_called()

    def test_unknown_dependency_is_reported_as_unknown_not_missing(self):
        with patch(
            "engine.runtime.environment_checker.shutil.which",
            return_value=None,
        ), patch(
            "engine.runtime.environment_checker.importlib.util.find_spec",
            return_value=None,
        ):
            result = _probe("unknown-specialized-tool")

        self.assertEqual(result["status"], "unknown")
        self.assertIsNone(result["operational"])
        self.assertEqual(result["verification_status"], "unsupported_probe")

    def test_chromium_probe_uses_playwright_launch_check(self):
        with patch(
            "engine.runtime.environment_checker._playwright_chromium_probe",
            return_value={
                "name": "chromium",
                "probe": "playwright_chromium_launch",
                "verification_status": "operational",
                "operational": True,
            },
        ) as launch_probe, patch(
            "engine.runtime.environment_checker.shutil.which"
        ) as which:
            result = _probe("chromium")
        launch_probe.assert_called_once_with("chromium")
        which.assert_not_called()
        self.assertEqual(result["probe"], "playwright_chromium_launch")


    def test_requirements_manifest_marks_dependencies_required_unless_docs_mark_optional(self):
        result = analyze_skill_data({
            "ok": True,
            "skill_id": "video-skill",
            "skill_md": "# Video skill\nUse faster-whisper when available; otherwise use the fallback.",
            "files": [
                {
                    "path": "SKILL.md",
                    "kind": "text",
                    "content": (
                        "# Video skill\n"
                        "The renderer requires FFmpeg and Playwright Chromium.\n"
                        "Use faster-whisper when available; otherwise use the fallback.\n"
                        "Install fonts-noto-core if Arabic glyphs are missing."
                    ),
                },
                {
                    "path": "requirements.txt",
                    "kind": "text",
                    "content": "numpy\nplaywright\nfaster-whisper\n",
                },
            ],
        })

        requirements = {item["name"]: item["requirement"] for item in result["dependencies"]}
        self.assertEqual(requirements["numpy"], "explicitly_required")
        self.assertEqual(requirements["playwright"], "explicitly_required")
        self.assertEqual(requirements["faster-whisper"], "optional")
        self.assertEqual(requirements["ffmpeg"], "explicitly_required")
        self.assertEqual(requirements["chromium"], "explicitly_required")
        self.assertEqual(requirements["fonts-noto-core"], "optional")


    def test_arabic_font_probe_checks_fontconfig_language_coverage(self):
        with patch(
            "engine.runtime.environment_checker.shutil.which",
            return_value="/usr/bin/fc-match",
        ), patch(
            "engine.runtime.environment_checker.subprocess.run",
            return_value=subprocess.CompletedProcess(
                ["fc-match"], 0, stdout="Noto Naskh Arabic", stderr=""
            ),
        ) as run:
            result = _probe("fonts-noto-core")

        self.assertEqual(result["status"], "available")
        self.assertTrue(result["operational"])
        self.assertEqual(result["version"], "Noto Naskh Arabic")
        self.assertEqual(result["probe"], "fc_match_arabic_font")
        run.assert_called_once()


    def test_playwright_dependency_uses_api_operational_probe(self):
        with patch(
            "engine.runtime.environment_checker._playwright_import_probe",
            return_value={
                "name": "playwright",
                "status": "available",
                "verification_status": "operational",
                "operational": True,
                "probe": "playwright_api_import",
            },
        ) as api_probe:
            result = _probe("playwright")

        api_probe.assert_called_once_with("playwright")
        self.assertTrue(result["operational"])
        self.assertEqual(result["probe"], "playwright_api_import")

    def test_motion_comic_renderer_dependencies_have_safe_probes(self):
        with patch(
            "engine.runtime.environment_checker._module_probe",
            return_value={
                "status": "available",
                "discovery_status": "discovered",
                "verification_status": "discovered_only",
                "operational": None,
                "probe": "importlib.util.find_spec",
                "version": "2.0",
            },
        ) as module_probe:
            cairo = _probe("cairosvg")
            pillow = _probe("pillow")

        self.assertEqual(module_probe.call_args_list[0].args, ("cairosvg",))
        self.assertEqual(module_probe.call_args_list[1].args, ("PIL",))
        self.assertEqual(cairo["status"], "available")
        self.assertEqual(pillow["status"], "available")
        self.assertIsNone(cairo["operational"])
        self.assertIsNone(pillow["operational"])

    def test_ffprobe_is_checked_as_a_known_media_verification_executable(self):
        with patch(
            "engine.runtime.environment_checker._executable_probe",
            return_value={
                "name": "ffprobe",
                "status": "available",
                "verification_status": "operational",
                "operational": True,
                "probe": "shutil.which+version_check",
            },
        ) as executable_probe:
            result = _probe("ffprobe")

        executable_probe.assert_called_once_with("ffprobe", ["ffprobe"], ["-version"])
        self.assertTrue(result["operational"])


    def test_motion_comic_dependencies_are_extracted_and_classified(self):
        result = analyze_skill_data({
            "ok": True,
            "skill_id": "motion-comic-skill",
            "skill_md": "# Motion comic\\nThe renderer requires FFmpeg and ffprobe.",
            "files": [
                {
                    "path": "SKILL.md",
                    "kind": "text",
                    "content": (
                        "# Motion comic\\n"
                        "The renderer requires FFmpeg and ffprobe.\\n"
                        "CairoSVG converts scene SVGs and Pillow encodes frames."
                    ),
                },
                {
                    "path": "requirements.txt",
                    "kind": "text",
                    "content": "CairoSVG>=2.7\\nPillow>=10\\n",
                },
            ],
        })

        dependencies = {item["name"]: item for item in result["dependencies"]}
        self.assertTrue({"ffmpeg", "ffprobe", "cairosvg", "pillow"}.issubset(dependencies))
        self.assertEqual(dependencies["ffmpeg"]["requirement"], "explicitly_required")
        self.assertEqual(dependencies["ffprobe"]["requirement"], "explicitly_required")
        self.assertEqual(dependencies["cairosvg"]["requirement"], "explicitly_required")
        self.assertEqual(dependencies["pillow"]["requirement"], "explicitly_required")


    def test_analyzed_skill_dependencies_flow_into_read_only_environment_check(self):
        analysis = analyze_skill_data({
            "ok": True,
            "skill_id": "motion-comic-integration",
            "skill_md": "# Motion comic\nThe renderer requires FFmpeg and ffprobe.",
            "files": [
                {
                    "path": "SKILL.md",
                    "kind": "text",
                    "content": (
                        "# Motion comic\n"
                        "The renderer requires FFmpeg and ffprobe.\n"
                        "CairoSVG converts SVGs and Pillow encodes frames.\n"
                    ),
                },
                {
                    "path": "requirements.txt",
                    "kind": "text",
                    "content": "CairoSVG>=2.7\nPillow>=10\n",
                },
            ],
        })

        expected = {"ffmpeg", "ffprobe", "cairosvg", "pillow"}
        declared = {
            item["name"]
            for group in ("explicit", "optional", "unverified")
            for item in analysis["dependency_assessment"][group]
        }
        self.assertTrue(expected.issubset(declared))

        def safe_probe(name):
            return {
                "name": name,
                "status": "available" if name in {"ffmpeg", "ffprobe"} else "unknown",
                "discovery_status": "discovered" if name in {"ffmpeg", "ffprobe"} else "unknown",
                "verification_status": "operational" if name in {"ffmpeg", "ffprobe"} else "unsupported_probe",
                "operational": True if name in {"ffmpeg", "ffprobe"} else None,
                "probe": "test_safe_probe",
                "version": None,
            }

        with patch(
            "engine.runtime.environment_checker._probe",
            side_effect=safe_probe,
        ) as probe:
            report = check_skill_environment(analysis)

        checked = {call.args[0] for call in probe.call_args_list}
        self.assertTrue(expected.issubset(checked))
        self.assertEqual(report["summary"]["total"], len(checked))
        self.assertEqual(report["summary"]["operational"], 2)
        self.assertEqual(report["summary"]["unknown"], 2)
        self.assertTrue(report["read_only"])
        self.assertFalse(report["installed_anything"])
        self.assertFalse(report["executed_skill_code"])


if __name__ == "__main__":
    unittest.main()
