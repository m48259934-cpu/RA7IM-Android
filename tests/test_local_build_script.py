import unittest
from pathlib import Path


class LocalBuildScriptTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).parents[1]
        cls.script = (root / "tools/build_ui_apk.py").read_text(encoding="utf-8")
        cls.ignore = (root / ".gitignore").read_text(encoding="utf-8")
        cls.readme = (root / "README-ANDROID-REBUILD-AR.md").read_text(encoding="utf-8")
        cls.gradle = (root / "app/build.gradle").read_text(encoding="utf-8")

    def test_build_uses_current_react_and_gradle_sources(self):
        self.assertIn('"npm", "ci"', self.script)
        self.assertIn('"npm", "run", "build"', self.script)
        self.assertIn('"gradle", "--no-daemon", "assembleRelease"', self.script)
        self.assertIn("RA7IM_APK_KS_PASS", self.script)
        self.assertIn("ra7im-test.keystore", self.script)
        self.assertNotIn("RA7IM-FilePicker.apk", self.script)
        self.assertIn("app-release.apk", self.script)

    def test_build_downloads_and_verifies_real_model(self):
        self.assertIn("MODEL_SHA1", self.script)
        self.assertIn("sha1_file", self.script)
        self.assertIn("70 * 1024 * 1024", self.script)
        self.assertIn("assets/models/ggml-tiny.bin", self.script)

    def test_build_checks_ui_native_library_signature_and_minimum_size(self):
        self.assertIn("assets/web/index.html", self.script)
        self.assertIn("lib/arm64-v8a/libwhisper.so", self.script)
        self.assertIn("apksigner", self.script)
        self.assertIn("60 * 1024 * 1024", self.script)

    def test_generated_large_assets_are_not_committed(self):
        self.assertIn("ra7im-web/node_modules/", self.ignore)
        self.assertIn("/app/src/main/assets/models/ggml-tiny.bin", self.ignore)

    def test_release_variant_uses_the_existing_local_keystore_when_present(self):
        self.assertIn('tools/ra7im-test.keystore', self.gradle)
        self.assertIn('RA7IM_APK_KS_PASS', self.gradle)
        self.assertIn('signingConfig signingConfigs.release', self.gradle)

    def test_readme_documents_local_transcription_constraints(self):
        self.assertIn("تفريغ محلي", self.readme)
        self.assertIn("M4A", self.readme)
        self.assertIn("Termux", self.readme)


if __name__ == "__main__":
    unittest.main()
