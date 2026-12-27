import unittest
from unittest.mock import patch

from assistant import artifact_sharing as sharing


class ArtifactSharingTests(unittest.TestCase):
    def multipart(self, filename="demo.html", payload=b"<h1>hello</h1>"):
        boundary = "test-boundary"
        raw = (
            b"--test-boundary\r\n"
            + ('Content-Disposition: form-data; name="file"; filename="' + filename + '"\r\n').encode()
            + b"Content-Type: text/html\r\n\r\n"
            + payload
            + b"\r\n--test-boundary--\r\n"
        )
        return raw, "multipart/form-data; boundary=" + boundary

    def test_extracts_html_upload(self):
        raw, content_type = self.multipart()
        name, data = sharing.extract_html_upload(raw, content_type)
        self.assertEqual(name, "demo.html")
        self.assertEqual(data, b"<h1>hello</h1>")

    def test_rejects_non_html_upload(self):
        raw, content_type = self.multipart("payload.zip")
        with self.assertRaisesRegex(ValueError, "HTML"):
            sharing.extract_html_upload(raw, content_type)

    def test_rejects_upload_over_16_mib(self):
        raw, content_type = self.multipart(payload=b"x" * (sharing.MAX_ARTIFACT_BYTES + 1))
        with self.assertRaisesRegex(ValueError, "16MB"):
            sharing.extract_html_upload(raw, content_type)

    def test_requires_worker_configuration(self):
        with patch.dict("os.environ", {}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "غير مهيأة"):
                sharing.revoke_share("a" * 64)

    def test_rejects_invalid_revoke_token(self):
        with self.assertRaisesRegex(ValueError, "غير صالح"):
            sharing.revoke_share("../bad")

    def test_rejects_non_https_worker_endpoint(self):
        with patch.dict("os.environ", {
            "RA7IM_ARTIFACT_SHARE_API": "http://example.test",
            "RA7IM_ARTIFACT_SHARE_TOKEN": "secret",
        }, clear=True):
            with self.assertRaisesRegex(RuntimeError, "HTTPS"):
                sharing.revoke_share("a" * 64)


if __name__ == "__main__":
    unittest.main()
