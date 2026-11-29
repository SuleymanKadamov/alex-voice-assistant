import time
import unittest

from core.tool_outcome import outcome_success, outcome_failure, is_tool_outcome
from actions.shell import shell_run
from memory.operation_guard import begin_operation


class TestP0Slice1(unittest.TestCase):
    def test_tool_outcome_shapes(self):
        ok = outcome_success("ok", {"k": 1})
        self.assertTrue(is_tool_outcome(ok))
        self.assertTrue(ok["success"])
        self.assertTrue(ok["verified"])

        fail = outcome_failure("err", {"k": 2})
        self.assertTrue(is_tool_outcome(fail))
        self.assertFalse(fail["success"])

    def test_shell_run_structured(self):
        result = shell_run("echo ALEX_TEST")
        self.assertTrue(is_tool_outcome(result))
        self.assertIn("evidence", result)
        self.assertIn("exit_code", result["evidence"])

    def test_shell_run_delete_requires_confirmation(self):
        blocked = shell_run("del test.txt")
        self.assertFalse(blocked["success"])
        self.assertTrue(blocked["verified"])
        self.assertTrue(blocked["evidence"].get("requires_confirmation", False))

    def test_operation_guard_duplicate(self):
        unique = str(int(time.time() * 1000))
        recipient = f"Unit Recipient {unique}"
        message = f"unit-message-{unique}"

        op1, dup1 = begin_operation("whatsapp", recipient, message, "send")
        self.assertTrue(op1)
        self.assertIsNone(dup1)

        op2, dup2 = begin_operation("whatsapp", recipient, message, "send")
        self.assertTrue(op2)
        self.assertIsNotNone(dup2)


if __name__ == "__main__":
    unittest.main()
