import unittest
from types import SimpleNamespace

from tool.model_router import (
    GENERAL_ROLE,
    SPECIALIST_ROLE,
    resolve_brain_route,
    route_chat,
    select_brain_role,
)


class ModelRouterTests(unittest.TestCase):
    def setUp(self):
        self.default = SimpleNamespace(
            provider="legacy_provider",
            endpoint="https://legacy.example/v1/chat/completions",
            model="legacy-model",
            api_key="legacy-secret",
        )

    def test_general_conversation_routes_to_rahim(self):
        route = route_chat([{"role": "user", "content": "اشرح لي الجاذبية"}], self.default, {})
        self.assertEqual(route.role, GENERAL_ROLE)
        self.assertEqual(route.display_name, "RAHIM")
        self.assertFalse(route.dedicated)
        self.assertEqual(route.model, "legacy-model")

    def test_actionable_skill_and_video_requests_route_to_specialist(self):
        cases = (
            [{"role": "user", "content": "حلل هذه المهارة"}],
            [{"role": "user", "content": "نفّذ المطلوب", "attachment_type": "skill"}],
            [{"role": "user", "content": "أنشئ فيديو قصير"}],
            [{"role": "user", "content": "حرر هذا الفيديو"}],
            [{"role": "user", "content": "create a video about astronomy"}],
            [{"role": "user", "content": "please edit this video"}],
        )
        for messages in cases:
            with self.subTest(messages=messages):
                self.assertEqual(select_brain_role(messages), SPECIALIST_ROLE)

    def test_informational_media_discussion_stays_with_rahim(self):
        cases = (
            "اشرح لي كيف يعمل مونتاج الفيديو",
            "ما الفرق بين الرندر والتحريك؟",
            "اشرح مراحل صناعة الفيديو",
            "How does video editing work?",
            "What is animation rendering?",
            "اشرح لي كيف أنشئ فيديو",
            "علمني كيف أحرر الفيديو",
            "Explain how to create a video",
            "How do I edit an animation?",
            "لا تنشئ فيديو",
            "Do not create a video",
        )
        for content in cases:
            with self.subTest(content=content):
                self.assertEqual(
                    select_brain_role([{"role": "user", "content": content}]),
                    GENERAL_ROLE,
                )

    def test_old_skill_attachment_does_not_capture_new_general_turn(self):
        messages = [
            {"role": "user", "content": "نفّذ هذه المهارة", "attachment_type": "skill"},
            {"role": "assistant", "content": "تمت قراءة المهارة"},
            {"role": "user", "content": "اشرح لي الجاذبية"},
        ]
        self.assertEqual(select_brain_role(messages), GENERAL_ROLE)

    def test_specialist_uses_dedicated_configuration_when_complete(self):
        env = {
            "MORYATYX5_6_ENDPOINT": "http://127.0.0.1:8082/v1/chat/completions",
            "MORYATYX5_6_MODEL": "moryatyx-specialist",
            "MORYATYX5_6_API_KEY": "specialist-secret",
            "MORYATYX5_6_PROVIDER": "llama_cpp",
        }
        route = resolve_brain_route(SPECIALIST_ROLE, self.default, env)
        self.assertTrue(route.configured)
        self.assertTrue(route.dedicated)
        self.assertEqual(route.display_name, "MORYATYX5.6")
        self.assertEqual(route.model, "moryatyx-specialist")
        self.assertEqual(route.api_key, "specialist-secret")

    def test_local_llama_model_is_shared_for_offline_specialist_turns(self):
        local = SimpleNamespace(
            provider="llama_cpp",
            endpoint="http://127.0.0.1:8081/v1/chat/completions",
            model="tiny.gguf",
            api_key="",
        )
        route = resolve_brain_route(SPECIALIST_ROLE, local, {})
        self.assertTrue(route.configured)
        self.assertEqual(route.provider, "llama_cpp")
        self.assertEqual(route.endpoint, local.endpoint)
        self.assertEqual(route.model, "tiny.gguf")
        self.assertEqual(route.api_key, "")

    def test_unconfigured_specialist_fails_closed_without_legacy_fallback(self):
        env = {"MORYATYX5_6_ENDPOINT": "http://127.0.0.1:8082", "MORYATYX5_6_MODEL": ""}
        route = resolve_brain_route(SPECIALIST_ROLE, self.default, env)
        self.assertFalse(route.configured)
        self.assertFalse(route.dedicated)
        self.assertEqual(route.endpoint, "")
        self.assertEqual(route.model, "")
        self.assertEqual(route.api_key, "")
        self.assertNotEqual(route.endpoint, self.default.endpoint)

    def test_general_role_can_use_dedicated_configuration(self):
        env = {
            "RAHIM_ENDPOINT": "http://127.0.0.1:8081",
            "RAHIM_MODEL": "rahim-base",
            "RAHIM_API_KEY": "",
        }
        route = resolve_brain_route(GENERAL_ROLE, self.default, env)
        self.assertTrue(route.dedicated)
        self.assertEqual(route.model, "rahim-base")
        self.assertEqual(route.api_key, "")

    def test_legacy_config_without_provider_remains_compatible(self):
        legacy = SimpleNamespace(
            endpoint="https://legacy.example/v1/chat/completions",
            model="legacy-model",
            api_key="legacy-secret",
        )
        route = route_chat([{"role": "user", "content": "hello"}], legacy, {})
        self.assertTrue(route.configured)
        self.assertEqual(route.provider, "openai_compatible")
        self.assertEqual(route.model, "legacy-model")

    def test_unknown_role_is_rejected(self):
        with self.assertRaises(ValueError):
            resolve_brain_route("other", self.default, {})


if __name__ == "__main__":
    unittest.main()
