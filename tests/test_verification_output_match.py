import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from engine.runtime.verification_engine import (
    snapshot_workspace,
    verify_workspace,
    verify_declared_outputs,
)


class DeclaredOutputVerificationTests(unittest.TestCase):
    def test_extension_match_passes_for_new_file(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            baseline = snapshot_workspace(root)
            (root / "final.mp4").write_bytes(b"synthetic-output")
            report = verify_workspace(root, baseline)
            result = verify_declared_outputs(
                root,
                [{"value": "Final MP4 video"}],
                report["evidence"]["changed_files"],
            )
            self.assertTrue(result["passed"], result)
            self.assertEqual(result["matched_files"], ["final.mp4"])

    def test_missing_declared_extension_fails(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            baseline = snapshot_workspace(root)
            (root / "final.mp4").write_bytes(b"synthetic-output")
            report = verify_workspace(root, baseline)
            result = verify_declared_outputs(
                root,
                [{"value": "final.wav"}],
                report["evidence"]["changed_files"],
            )
            self.assertFalse(result["passed"], result)

    def test_empty_output_specification_fails_closed(self):
        result = verify_declared_outputs(".", [], ["final.mp4"])
        self.assertFalse(result["passed"], result)


if __name__ == "__main__":
    unittest.main()
