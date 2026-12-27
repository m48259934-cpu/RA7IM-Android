from pathlib import Path
import unittest


class ArtifactPreviewUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = (
            Path(__file__).resolve().parents[1]
            / "app" / "src" / "main" / "assets" / "index.html"
        ).read_text(encoding="utf-8")

    def test_verified_html_outputs_offer_sandboxed_preview(self):
        self.assertIn("معاينة تفاعلية", self.html)
        self.assertIn("frame.setAttribute('sandbox','allow-scripts')", self.html)
        self.assertIn("frame.srcdoc=policy+html", self.html)

    def test_preview_is_size_limited_and_network_restricted(self):
        self.assertIn("Number(file.size)<=16777216", self.html)
        self.assertIn("new Blob([html]).size>16777216", self.html)
        self.assertIn("إنشاء رابط مشاركة خاص", self.html)
        self.assertIn("connect-src 'none'", self.html)
        self.assertIn("default-src 'none'", self.html)
        self.assertIn("form-action 'none'", self.html)

    def test_preview_can_be_closed_and_clears_document(self):
        self.assertIn("frame.removeAttribute('srcdoc')", self.html)
        self.assertIn("preview.setAttribute('aria-expanded','false')", self.html)


if __name__ == "__main__":
    unittest.main()
