import unittest
from agents.coding_agent import parse_plan_text, parse_repair_text


class TestJSONParsing(unittest.TestCase):
    def test_pure_json_plan(self):
        txt = '[{"action":"create_file","path":"agent_projects/x/main.py","purpose":"p","verify":"py_compile"}]'
        p = parse_plan_text(txt)
        self.assertTrue(p["ok"])

    def test_fenced_json_plan(self):
        txt = 'Some text\n```json\n[{"action":"create_file","path":"agent_projects/x/main.py","purpose":"p","verify":"py_compile"}]\n```\n'
        p = parse_plan_text(txt)
        self.assertTrue(p["ok"])

    def test_text_plus_json(self):
        txt = 'Explanation...\n[{"action":"create_file","path":"agent_projects/x/main.py","purpose":"p","verify":"py_compile"}]\nThanks'
        p = parse_plan_text(txt)
        self.assertTrue(p["ok"])

    def test_malformed_json(self):
        txt = 'Here is json: {"action": "create_file", "path": "x"'
        p = parse_plan_text(txt)
        self.assertFalse(p["ok"])
        self.assertEqual(p["error"], "JSON_NOT_FOUND")

    def test_missing_fields(self):
        txt = '[{"action":"create_file","purpose":"p"}]'
        p = parse_plan_text(txt)
        self.assertFalse(p["ok"]) 
        self.assertIn(p["error"], ("SCHEMA_INVALID","UNSAFE_PATH"))

    def test_unsafe_path(self):
        txt = '[{"action":"create_file","path":"C:/Windows/system32/cmd.exe","purpose":"p","verify":"none"}]'
        p = parse_plan_text(txt)
        self.assertFalse(p["ok"]) 
        self.assertEqual(p["error"], "UNSAFE_PATH")

    def test_unsupported_action(self):
        txt = '[{"action":"delete_file","path":"agent_projects/x","purpose":"p","verify":"none"}]'
        p = parse_plan_text(txt)
        self.assertFalse(p["ok"]) 
        self.assertEqual(p["error"], "UNSUPPORTED_ACTION")

    def test_repair_parsing(self):
        txt = '{"target_file":"agent_projects/x/main.py","reason":"fix","patch":"print(1)","verification":"py_compile","mode":"full_replace"}'
        r = parse_repair_text(txt)
        self.assertTrue(r["ok"]) 

    def test_repair_missing_mode(self):
        txt = '{"target_file":"agent_projects/x/main.py","reason":"fix","patch":"print(1)","verification":"py_compile"}'
        r = parse_repair_text(txt)
        self.assertFalse(r["ok"]) 
        self.assertEqual(r["error"], "SCHEMA_INVALID")


if __name__ == "__main__":
    unittest.main()
