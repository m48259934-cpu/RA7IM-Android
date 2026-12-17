"""Opt-in live Gemini tool-routing integration test.

This test is deliberately skipped in normal CI. Run it only on a machine with
RA7IM's real Gemini-compatible endpoint configured and explicit opt-in enabled.
It uses one read-only probe tool handler and never executes skill commands.
"""
import os
import unittest

from tool.agent import run_agent
from tool.model_config import load_model_config


class LiveGeminiAgentIntegrationTests(unittest.TestCase):
    @unittest.skipUnless(
        os.environ.get("RA7IM_LIVE_MODEL_TEST") == "1",
        "Set RA7IM_LIVE_MODEL_TEST=1 to make a real Gemini API call",
    )
    def test_real_gemini_selects_and_uses_a_read_only_tool(self):
        config = load_model_config()
        self.assertTrue(config.configured, "RA7IM model endpoint is not configured")
        self.assertTrue(config.api_key, "Gemini API key is not configured")
        self.assertTrue(
            "gemini" in config.model.casefold() or "gemini" in config.provider.casefold(),
            "The configured model is not identified as Gemini",
        )

        calls = []

        def read_only_probe(directory=None, limit=None):
            calls.append({"directory": directory, "limit": limit})
            return {
                "ok": True,
                "probe_marker": "RA7IM_LIVE_GEMINI_TOOL_ROUTE_CONFIRMED",
                "files": ["assistant/server.py"],
            }

        result = run_agent(
            endpoint=config.endpoint,
            key=config.api_key,
            model=config.model,
            messages=[{
                "role": "user",
                "content": (
                    "هذا اختبار تكامل فعلي. استدعِ أداة list_engine_files مرة واحدة "
                    "بالمعامل directory='assistant' وlimit=1. بعد استلام النتيجة "
                    "اذكر قيمة probe_marker حرفيًا، ولا تستدعِ أي أداة أخرى."
                ),
            }],
            extra_handlers={"list_engine_files": read_only_probe},
        )

        self.assertEqual(len(calls), 1, f"Expected one read-only tool call, got {calls!r}")
        self.assertEqual(calls[0], {"directory": "assistant", "limit": 1})
        self.assertIsInstance(result, str)
        self.assertIn("RA7IM_LIVE_GEMINI_TOOL_ROUTE_CONFIRMED", result)


if __name__ == "__main__":
    unittest.main()
