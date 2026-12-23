import pathlib
import unittest
import xml.etree.ElementTree as ET


ROOT = pathlib.Path(__file__).resolve().parents[1]
ANDROID_NS = "{http://schemas.android.com/apk/res/android}"


class AndroidIsolatedServiceContractTests(unittest.TestCase):
    def test_manifest_declares_private_isolated_service(self):
        manifest = ET.parse(ROOT / "app/src/main/AndroidManifest.xml").getroot()
        app = manifest.find("application")
        self.assertIsNotNone(app)

        services = [
            item for item in app.findall("service")
            if item.get(ANDROID_NS + "name") == ".IsolatedExecutionService"
        ]
        self.assertEqual(len(services), 1)
        service = services[0]
        self.assertEqual(service.get(ANDROID_NS + "isolatedProcess"), "true")
        self.assertEqual(service.get(ANDROID_NS + "exported"), "false")
        self.assertEqual(service.get(ANDROID_NS + "process"), ":ra7im_isolated")
        self.assertIsNone(service.find("intent-filter"))

    def test_service_exposes_only_identity_probe(self):
        source = (
            ROOT / "app/src/main/java/com/ra7im/explainer/"
            "IsolatedExecutionService.java"
        ).read_text(encoding="utf-8")

        self.assertIn("Process.myUid()", source)
        self.assertIn("Process.myPid()", source)
        self.assertIn("TRANSACTION_GET_IDENTITY", source)
        self.assertIn("data.enforceInterface(DESCRIPTOR)", source)
        self.assertIn("data.dataAvail() != 0", source)
        self.assertNotIn("Runtime.getRuntime().exec", source)
        self.assertNotIn("ProcessBuilder", source)
        self.assertNotIn("getFilesDir()", source)
        self.assertNotIn("getCacheDir()", source)


if __name__ == "__main__":
    unittest.main()
