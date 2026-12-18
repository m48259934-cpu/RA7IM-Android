import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from engine.runtime.skill_reader import read_skill
from engine.runtime.skill_analyzer import analyze_skill_data
from engine.runtime.execution_planner import build_execution_plan


class SkillReadCompletenessTests(unittest.TestCase):
    def test_reader_marks_file_limit_as_incomplete(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            skill = root / "sample"
            skill.mkdir()
            (skill / "SKILL.md").write_text("# Sample skill\n", encoding="utf-8")
            (skill / "guide.md").write_text("# Guide\n", encoding="utf-8")

            with patch("engine.runtime.skill_reader.MAX_FILES", 1):
                result = read_skill("sample", skills_root=root)

        self.assertTrue(result["ok"])
        self.assertTrue(result["truncated"])
        self.assertFalse(result["read_complete"])
        self.assertTrue(result["incomplete_reasons"])

    def test_analyzer_preserves_incomplete_read_state(self):
        result = analyze_skill_data({
            "ok": True,
            "skill_id": "sample",
            "skill_md": "# Sample",
            "files": [{
                "path": "SKILL.md",
                "kind": "text",
                "content": "# Sample",
            }],
            "read_complete": False,
            "incomplete_reasons": ["oversize_file:reference.md"],
            "errors": [],
            "truncated": False,
        })

        self.assertTrue(result["ok"])
        self.assertFalse(result["read_complete"])
        self.assertIn("oversize_file:reference.md", result["incomplete_reasons"])

    def test_planner_blocks_incomplete_analysis(self):
        result = build_execution_plan(
            analysis={
                "ok": True,
                "read_complete": False,
                "incomplete_reasons": ["read_error:guide.md"],
                "inputs": [],
                "outputs": [],
                "stages": [],
            },
            environment={"dependencies": []},
        )

        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], "not_ready")
        self.assertFalse(result["execution_authorized"])
        self.assertIn("read_error:guide.md", result["reasons"])

    def test_planner_blocks_when_completeness_metadata_is_missing(self):
        result = build_execution_plan(
            analysis={
                "ok": True,
                "inputs": [],
                "outputs": [],
                "stages": [],
                "metadata": {},
            },
            environment={"dependencies": []},
        )

        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], "not_ready")

    def test_analyzer_detects_missing_local_reference(self):
        result = analyze_skill_data({
            "ok": True,
            "skill_id": "sample",
            "skill_md": "# Sample\\nSee [guide](references/guide.md).",
            "files": [{
                "path": "SKILL.md",
                "kind": "text",
                "content": "# Sample\\nSee [guide](references/guide.md).",
            }],
            "read_complete": True,
            "incomplete_reasons": [],
            "errors": [],
            "truncated": False,
        })

        self.assertFalse(result["read_complete"])
        self.assertEqual(result["unresolved_references"][0]["status"], "missing")
        self.assertIn("unresolved_reference:references/guide.md", result["incomplete_reasons"])

    def test_analyzer_resolves_present_local_reference(self):
        result = analyze_skill_data({
            "ok": True,
            "skill_id": "sample",
            "skill_md": "# Sample\\nSee [guide](references/guide.md).",
            "files": [
                {"path": "SKILL.md", "kind": "text", "content": "# Sample\\nSee [guide](references/guide.md)."},
                {"path": "references/guide.md", "kind": "text", "content": "# Guide"},
            ],
            "read_complete": True,
            "incomplete_reasons": [],
            "errors": [],
            "truncated": False,
        })

        self.assertTrue(result["read_complete"])
        self.assertEqual(result["references"][0]["status"], "text")


if __name__ == "__main__":
    unittest.main()
