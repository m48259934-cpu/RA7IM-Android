import unittest
from unittest.mock import patch
from tool.filesystem import present_files

class PresentFilesTests(unittest.TestCase):
    def test_presents_only_requested_verified_artifacts(self):
        listing = {"outputs": [{"path": "final/a.pdf", "download_url": "/a"}, {"path": "final/b.png", "download_url": "/b"}]}
        with patch("tool.filesystem.list_task_outputs", return_value=listing) as mocked:
            result = present_files("a" * 32, ["final/b.png", "final/a.pdf"])
        mocked.assert_called_once_with("a" * 32, limit=200)
        self.assertEqual([x["path"] for x in result["files"]], ["final/b.png", "final/a.pdf"])
        self.assertEqual(result["presentation"], "download_cards")
        self.assertTrue(result["verified_artifacts_only"])
    def test_rejects_unverified_artifacts(self):
        with patch("tool.filesystem.list_task_outputs", return_value={"outputs": [{"path": "ok.txt"}]}):
            with self.assertRaisesRegex(ValueError, "غير موجودة"):
                present_files("a" * 32, ["../secret.txt"])
    def test_rejects_invalid_selection_and_duplicates(self):
        for paths in ([], "x", ["x", "x"], ["  "], ["x"] * 201):
            with self.subTest(paths=paths):
                with self.assertRaises(ValueError):
                    present_files("a" * 32, paths)

if __name__ == "__main__":
    unittest.main()
