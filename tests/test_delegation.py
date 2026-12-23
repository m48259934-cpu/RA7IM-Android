import json
import unittest
from unittest.mock import patch

from tool.agent import _call_model
from tool.registry import TOOL_SCHEMAS, validate_tool_arguments, dispatch_tool


class DelegationContractTests(unittest.TestCase):
    def valid_arguments(self):
        return {
            "goal": "حلل خطة تنفيذ المشاهد",
            "context": "سياق المهمة",
            "constraints": ["لا تدّع تنفيذًا غير حاصل"],
            "expected_output": "خطة مع المخاطر والتحقق",
        }

    def test_delegate_tool_is_registered_with_strict_contract(self):
        schema = next(
            item["function"] for item in TOOL_SCHEMAS
            if item["function"]["name"] == "delegate_to_specialist"
        )
        self.assertEqual(
            set(schema["parameters"]["required"]),
            {"goal", "context", "constraints", "expected_output"},
        )
        self.assertIs(schema["parameters"]["additionalProperties"], False)
        self.assertEqual(schema["parameters"]["properties"]["goal"]["maxLength"], 3000)
        self.assertEqual(schema["parameters"]["properties"]["context"]["maxLength"], 12000)

    def test_valid_delegation_arguments_are_accepted(self):
        args = self.valid_arguments()
        self.assertEqual(validate_tool_arguments("delegate_to_specialist", args), args)

    def test_missing_and_unknown_arguments_are_rejected(self):
        args = self.valid_arguments()
        del args["goal"]
        with self.assertRaises(ValueError):
            validate_tool_arguments("delegate_to_specialist", args)
        args = self.valid_arguments()
        args["unexpected"] = "not allowed"
        with self.assertRaises(ValueError):
            validate_tool_arguments("delegate_to_specialist", args)

    def test_oversized_fields_and_constraints_are_rejected(self):
        cases = [
            {**self.valid_arguments(), "goal": "x" * 3001},
            {**self.valid_arguments(), "context": "x" * 12001},
            {**self.valid_arguments(), "constraints": ["x"] * 21},
            {**self.valid_arguments(), "constraints": ["x" * 1001]},
            {**self.valid_arguments(), "expected_output": "x" * 2001},
        ]
        for args in cases:
            with self.subTest(args=list(args)):
                with self.assertRaises(ValueError):
                    validate_tool_arguments("delegate_to_specialist", args)

    def test_dispatch_forwards_validated_payload_to_registered_handler(self):
        captured = {}
        def handler(**kwargs):
            captured.update(kwargs)
            return {"ok": True}
        result = dispatch_tool(
            "delegate_to_specialist", self.valid_arguments(),
            extra_handlers={"delegate_to_specialist": handler},
        )
        self.assertTrue(result["ok"])
        self.assertEqual(captured, self.valid_arguments())

    def test_empty_tools_list_really_disables_model_tools(self):
        class Response:
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
            def read(self):
                return json.dumps({
                    "choices": [{"message": {"role": "assistant", "content": "analysis"}}]
                }).encode()

        with patch("tool.agent._open_request", return_value=Response()) as opened:
            _call_model(
                "https://specialist.invalid/v1/chat/completions",
                "", "specialist", [{"role": "user", "content": "test"}],
                tools=[],
            )
        request = opened.call_args.args[0]
        body = json.loads(request.data.decode())
        self.assertEqual(body["tools"], [])
        self.assertEqual(body["tool_choice"], "auto")


if __name__ == "__main__":
    unittest.main()
