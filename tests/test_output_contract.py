import unittest
from pathlib import Path
from unittest.mock import patch

from engine.runtime.output_contract import validate_output_path
from engine.runtime.verification_engine import verify_declared_outputs
from tool.filesystem import _safe_task_artifact_path


class OutputContractTests(unittest.TestCase):
    def test_accepts_only_canonical_paths_below_outputs(self):
        for value in ("outputs/final.mp4", "outputs/video/final.mp4"):
            self.assertEqual(validate_output_path(value), value)

    def test_rejects_paths_outside_outputs_and_unsafe_components(self):
        invalid = (
            "final.mp4", "inputs/source.wav", "skill/SKILL.md",
            "../outputs/final.mp4", "outputs/../secret.txt",
            "outputs/.hidden", "outputs/credentials.json",
            "outputs/private.pem", "/outputs/final.mp4",
            "outputs\\final.mp4", "outputs//final.mp4",
        )
        for value in invalid:
            with self.subTest(value=value), self.assertRaises(ValueError):
                validate_output_path(value)

    def test_declared_outputs_match_only_files_inside_outputs(self):
        result = verify_declared_outputs(
            workspace=Path("."),
            outputs=["final.mp4"],
            changed_files=[
                "skill/final.mp4", "inputs/final.mp4", "final.mp4",
                "outputs/final.mp4",
            ],
        )
        self.assertTrue(result["passed"])
        self.assertEqual(result["matched_files"], ["outputs/final.mp4"])

    def test_rejects_artifact_path_before_filesystem_resolution(self):
        with patch("tool.filesystem._verified_artifact_paths",
                   return_value=["skill/secret.txt"]):
            with self.assertRaises(ValueError):
                _safe_task_artifact_path("a" * 32, "skill/secret.txt",
                                          ["skill/secret.txt"])


if __name__ == "__main__":
    unittest.main()
