import unittest

from engine.runtime.verification_engine import verify_execution_result


class ExecutionResultVerificationTests(unittest.TestCase):
    def test_all_commands_successful_passes(self):
        result = verify_execution_result({
            "ok": True, "commands_total": 3, "commands_run": 3,
            "commands_executed": True, "results": [{}, {}, {}],
        })
        self.assertTrue(result["passed"])

    def test_partial_execution_fails(self):
        result = verify_execution_result({
            "ok": False, "commands_total": 3, "commands_run": 2,
            "commands_executed": True,
        })
        self.assertFalse(result["passed"])

    def test_zero_commands_fails_closed(self):
        result = verify_execution_result({
            "ok": True, "commands_total": 0, "commands_run": 0,
            "commands_executed": False,
        })
        self.assertFalse(result["passed"])

    def test_missing_result_fails_closed(self):
        self.assertFalse(verify_execution_result(None)["passed"])

    def test_invalid_counts_fail_closed(self):
        result = verify_execution_result({
            "ok": True, "commands_total": 2, "commands_run": 3,
            "commands_executed": True,
        })
        self.assertFalse(result["passed"])


if __name__ == "__main__":
    unittest.main()
