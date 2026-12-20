import unittest
from pathlib import Path


class LocalSpeechTranscriptionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).parents[1]
        cls.gradle = (root / "app/build.gradle").read_text(encoding="utf-8")
        cls.workflow = (root / ".github/workflows/android.yml").read_text(encoding="utf-8")
        cls.main = (root / "app/src/main/java/com/ra7im/explainer/MainActivity.java").read_text(encoding="utf-8")
        cls.bridge = (root / "app/src/main/java/com/ra7im/explainer/LocalSpeechBridge.kt").read_text(encoding="utf-8")
        cls.ui = (root / "ra7im-web/src/App.tsx").read_text(encoding="utf-8")

    def test_real_multilingual_model_is_downloaded_and_checksum_verified(self):
        self.assertIn("ggml-tiny.bin", self.workflow)
        self.assertIn("bd577a113a864445d4c299885e0cb97d4ba92b5f", self.workflow)
        self.assertIn("sha1sum -c", self.workflow)
        self.assertIn("70 * 1024 * 1024", self.workflow)
        self.assertIn("Verify APK contents, model checksum, and signature", self.workflow)
        self.assertIn("unzip -p", self.workflow)
        self.assertIn('APKSIGNER=$(find "$ANDROID_HOME/build-tools"', self.workflow)
        self.assertIn('verify --verbose "$APK"', self.workflow)
        license_path = Path(__file__).parents[1] / "app/src/main/assets/licenses/OPENAI-WHISPER-MIT.txt"
        self.assertTrue(license_path.is_file())
        self.assertIn("Copyright (c) 2022 OpenAI", license_path.read_text(encoding="utf-8"))

    def test_model_is_uncompressed_and_native_abi_is_explicit(self):
        self.assertIn("noCompress += ['bin']", self.gradle)
        self.assertIn("abiFilters 'arm64-v8a'", self.gradle)
        self.assertIn("jvmTarget = '17'", self.gradle)
        self.assertIn("dev.ffmpegkit-maintained:whisper-android:1.0.0", self.gradle)

    def test_native_bridge_is_exposed_only_with_local_web_navigation(self):
        self.assertIn('addJavascriptInterface(localSpeechBridge, "RA7IMNative")', self.main)
        self.assertIn("appassets.androidplatform.net", self.main)
        self.assertIn("shouldOverrideUrlLoading", self.main)
        self.assertIn("@JavascriptInterface", self.bridge)

    def test_bridge_limits_input_and_uses_multilingual_transcription(self):
        self.assertIn("MAX_AUDIO_BYTES", self.bridge)
        self.assertIn("Whisper.loadModelFromAsset", self.bridge)
        self.assertIn("Whisper.transcribe", self.bridge)
        self.assertIn("WhisperConfig(", self.bridge)
        self.assertIn("language = selectedLanguage", self.bridge)
        self.assertIn('setOf("mp3", "wav", "flac")', self.bridge)

    def test_ui_keeps_original_audio_file_for_explicit_local_transcription(self):
        self.assertIn("localAudioFiles", self.ui)
        self.assertIn("transcribeAudioAttachment", self.ui)
        self.assertIn("window.RA7IMNative!.transcribeAudio", self.ui)
        self.assertIn("تفريغ الصوت محليًا", self.ui)
        self.assertIn("يمكنك إرفاق M4A", self.ui)
        self.assertIn(r"/\.(mp3|wav|flac)$/i", self.ui)
        self.assertIn("التفريغ المحلي لا يدعم هذه الصيغة", self.ui)
        self.assertNotIn('"m4a"', self.bridge)


if __name__ == "__main__":
    unittest.main()
