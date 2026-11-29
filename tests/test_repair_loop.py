import shutil
import time
import unittest
from pathlib import Path

from core.tool_outcome import is_tool_outcome
from agents.coding_agent import CodingAgent
from agents.file_tools import read_file


class TestRepairLoop(unittest.TestCase):
    def test_syntax_error_repair(self):
        agent = CodingAgent()
        base = Path("agent_projects") / f"repair_syntax_{int(time.time()*1000)}"
        # Test bitince klasoru sil (agent_projects icinde birikmesin)
        self.addCleanup(shutil.rmtree, base, ignore_errors=True)
        base.mkdir(parents=True, exist_ok=True)
        target = base / "main.py"
        # create a file with a simple syntax error: unbalanced parenthesis
        target.write_text('print("Hello World"\n', encoding="utf-8")

        # Plan: write the broken file, then run py_compile which should fail and trigger repair
        from agents.file_tools import update_file
        from agents.terminal_executor import run_py_compile

        plan = [
            {"action": "update_file", "args": {"path": str(target), "content": target.read_text(encoding="utf-8")}, "fn": update_file},
            {"action": "verify_syntax", "args": {"file_path": str(target)}, "fn": run_py_compile},
        ]

        # Execute with repair callback tied to the agent
        records = agent.plan_executor.execute_plan(plan, repair_callback=agent.request_repair, max_retries=3)
        self.assertIsInstance(records, list)
        # After repair, file should be syntactically correct
        final = target.read_text(encoding="utf-8")
        try:
            compile(final, str(target), 'exec')
        except Exception as e:
            self.fail(f"Final file still has syntax error: {e}")

    def test_unsafe_patch_path_blocked(self):
        agent = CodingAgent()
        # attempt to repair a file outside workspace -> should be blocked by path resolver
        step = {"action": "update_file", "args": {"path": "C:\\Windows\\system32\\cmd.exe", "content": "x"}}
        evidence = {"stderr": "SyntaxError: ..."}
        proposal = agent.request_repair(step, evidence)
        # proposal should be None because path is outside workspace
        self.assertTrue(proposal is None or not proposal.get("target_file", "").startswith("C:"))


if __name__ == "__main__":
    unittest.main()
