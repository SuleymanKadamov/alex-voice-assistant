import shutil
import time
import unittest
from pathlib import Path

from core.tool_outcome import is_tool_outcome
from agents.coding_agent import CodingAgent


class TestCodingAgent(unittest.TestCase):
    def test_plan_generation_and_execution_python(self):
        agent = CodingAgent()
        base = Path("agent_projects") / f"unittest_{int(time.time()*1000)}"
        # Test bitince klasoru sil (agent_projects icinde birikmesin)
        self.addCleanup(shutil.rmtree, base, ignore_errors=True)
        # generate plan
        plan = agent.plan_for_request("Create a simple Python hello world project", project_dir=str(base))
        self.assertIsInstance(plan, list)
        self.assertGreaterEqual(len(plan), 2)
        # check structure of first steps
        first = plan[0]
        self.assertIn("action", first)
        self.assertIn("path", first)

        # execute plan
        records = agent.execute_plan(plan)
        self.assertIsInstance(records, list)
        # ensure at least one step succeeded (create file)
        self.assertTrue(any(r.get("status") == "success" for r in records))


if __name__ == "__main__":
    unittest.main()
