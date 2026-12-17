import os
import sys
import types
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from engine.runtime.environment_checker import _playwright_chromium_probe


class FakePage:
    def evaluate(self, expression):
        return 2


class FakeBrowser:
    version = "test-chromium"

    def new_page(self):
        return FakePage()

    def close(self):
        pass


class FakeChromium:
    def __init__(self, accept_executable):
        self.accept_executable = accept_executable
        self.calls = []

    def launch(self, **kwargs):
        self.calls.append(kwargs)
        if kwargs.get("executable_path") == self.accept_executable:
            return FakeBrowser()
        if self.accept_executable is None and "executable_path" not in kwargs:
            return FakeBrowser()
        raise RuntimeError("browser binary unavailable")


class FakePlaywrightContext:
    def __init__(self, chromium):
        self.chromium = chromium

    def __enter__(self):
        return types.SimpleNamespace(chromium=self.chromium)

    def __exit__(self, *args):
        return False


class PlaywrightBrowserProbeTests(unittest.TestCase):
    def _mock_playwright(self, chromium):
        package = types.ModuleType("playwright")
        package.__path__ = []
        sync_api = types.ModuleType("playwright.sync_api")
        sync_api.sync_playwright = lambda: FakePlaywrightContext(chromium)
        return patch.dict(sys.modules, {
            "playwright": package,
            "playwright.sync_api": sync_api,
        })

    def test_system_chromium_is_used_when_configured_outside_path(self):
        with TemporaryDirectory() as directory:
            executable = Path(directory) / "chromium"
            executable.write_text("#!/bin/sh\\nexit 0\\n", encoding="utf-8")
            executable.chmod(0o755)
            chromium = FakeChromium(str(executable.resolve()))

            with self._mock_playwright(chromium), patch.dict(
                os.environ,
                {"RA7IM_CHROMIUM_EXECUTABLE": str(executable)},
                clear=False,
            ), patch(
                "engine.runtime.environment_checker.shutil.which",
                return_value=None,
            ):
                result = _playwright_chromium_probe("chromium")

            self.assertTrue(result["operational"], result)
            self.assertEqual(result["version"], "test-chromium")
            self.assertEqual(
                chromium.calls[0]["executable_path"],
                str(executable.resolve()),
            )
            self.assertIn("--no-sandbox", chromium.calls[0]["args"])

    def test_playwright_managed_browser_remains_supported(self):
        chromium = FakeChromium(None)
        with self._mock_playwright(chromium), patch.dict(
            os.environ,
            {"RA7IM_CHROMIUM_EXECUTABLE": ""},
            clear=False,
        ), patch(
            "engine.runtime.environment_checker.shutil.which",
            return_value=None,
        ):
            result = _playwright_chromium_probe("chromium")

        self.assertTrue(result["operational"], result)
        self.assertIn("Playwright-managed", result["details"])


if __name__ == "__main__":
    unittest.main()
