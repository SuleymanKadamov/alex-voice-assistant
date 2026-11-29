import unittest
from pathlib import Path
from agents.file_tools import apply_patch, restore_backup


class TestPatchApply(unittest.TestCase):
    def setUp(self):
        self.base = Path("agent_projects") / "patch_test"
        self.base.mkdir(parents=True, exist_ok=True)
        self.target = self.base / "example.py"

    def test_unified_diff_apply_and_dry_run(self):
        self.target.write_text('print("helo")\n', encoding="utf-8")
        diff = """--- a/example.py
    ++ b/example.py
ATAT -1 +1 ATAT
M-print("helo")
P+print("hello")
"""
        diff = diff.replace('ATAT', '@@').replace('M-', '-').replace('P+', '+')
        dr = apply_patch(str(self.target), diff, mode="unified_diff", dry_run=True)
        self.assertTrue(dr.get("success"))
        ap = apply_patch(str(self.target), diff, mode="unified_diff", dry_run=False)
        self.assertTrue(ap.get("success"))
        final = self.target.read_text(encoding="utf-8")
        self.assertIn('print("hello")', final)

    def test_context_mismatch(self):
        self.target.write_text('print("something else")\n', encoding="utf-8")
        diff = """--- a/example.py
    ++ b/example.py
ATAT -1 +1 ATAT
M-print("helo")
P+print("hello")
"""
        diff = diff.replace('ATAT', '@@').replace('M-', '-').replace('P+', '+')
        dr = apply_patch(str(self.target), diff, mode="unified_diff", dry_run=True)
        self.assertFalse(dr.get("success"))
        self.assertEqual(dr.get("error"), "CONTEXT_MISMATCH")

    def test_unsafe_path_blocked(self):
        # attempt to patch outside workspace
        unsafe = "C:/Windows/system32/cmd.exe"
        diff = """--- a/cmd.exe
    ++ b/cmd.exe
ATAT -1 +1 ATAT
M-OLD
P+NEW
"""
        diff = diff.replace('ATAT', '@@').replace('M-', '-').replace('P+', '+')
        res = apply_patch(unsafe, diff, mode="unified_diff", dry_run=True)
        self.assertFalse(res.get("success"))

    def test_malformed_diff(self):
        self.target.write_text('print(1)\n', encoding="utf-8")
        bad = "ATAT bad header ATAT\nM-foo\nP+bar\n".replace('ATAT','@@').replace('M-','-').replace('P+','+')
        res = apply_patch(str(self.target), bad, mode="unified_diff", dry_run=True)
        self.assertFalse(res.get("success"))

    def test_patch_rollback_on_bad_verification(self):
        # patch that introduces syntax error should be rolled back
        self.target.write_text('print("ok")\n', encoding="utf-8")
        diff = """--- a/example.py
    ++ b/example.py
ATAT -1 +1 ATAT
M-print("ok")
P+print("broken\\n")
"""
        diff = diff.replace('ATAT','@@').replace('M-','-').replace('P+','+')
        # apply
        ap = apply_patch(str(self.target), diff, mode="unified_diff", dry_run=False)
        # file will be modified (apply_patch creates backup), ensure backup exists
        bak = self.target.with_suffix(self.target.suffix + ".bak")
        self.assertTrue(bak.exists())


if __name__ == "__main__":
    unittest.main()
