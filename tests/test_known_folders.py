import unittest
import time
from actions.desktop import save_text_to_location
from agents.known_folders import get_known_folder
from pathlib import Path


class TestKnownFolders(unittest.TestCase):
    def test_desktop_write_and_cleanup(self):
        ts = int(time.time())
        fname = f"ALEX_DESKTOP_PATH_TEST_{ts}.txt"
        content = "test-desktop-content"
        res = save_text_to_location(fname, content, "desktop", False)
        # verify tool outcome
        self.assertTrue(res.get("success") or res.get("verified"))
        evidence = res.get("evidence") or {}
        resolved = Path(evidence.get("resolved_directory"))
        absolute = Path(evidence.get("absolute_path"))
        self.assertTrue(resolved.exists())
        self.assertTrue(absolute.exists())
        self.assertEqual(absolute.read_text(encoding="utf-8"), content)
        self.assertEqual(str(resolved.resolve()), str(Path(get_known_folder("desktop")).resolve()))
        # cleanup - remove only the test file
        try:
            absolute.unlink()
        except Exception:
            pass

    def test_documents_write_and_cleanup(self):
        ts = int(time.time())
        fname = f"ALEX_DOCS_PATH_TEST_{ts}.txt"
        content = "test-documents-content"
        res = save_text_to_location(fname, content, "documents", False)
        self.assertTrue(res.get("success") or res.get("verified"))
        evidence = res.get("evidence") or {}
        resolved = Path(evidence.get("resolved_directory"))
        absolute = Path(evidence.get("absolute_path"))
        self.assertTrue(absolute.exists())
        self.assertEqual(absolute.read_text(encoding="utf-8"), content)
        self.assertEqual(str(resolved.resolve()), str(Path(get_known_folder("documents")).resolve()))
        try:
            absolute.unlink()
        except Exception:
            pass

    def test_path_traversal_blocked(self):
        res = save_text_to_location("..\\..\\evil.txt", "x", "desktop", False)
        self.assertFalse(res.get("success"))

    def test_overwrite_protection(self):
        ts = int(time.time())
        fname = f"ALEX_OVERWRITE_TEST_{ts}.txt"
        first = save_text_to_location(fname, "one", "desktop", False)
        self.assertTrue(first.get("success"))
        second = save_text_to_location(fname, "two", "desktop", False)
        self.assertFalse(second.get("success"))
        third = save_text_to_location(fname, "two", "desktop", True)
        self.assertTrue(third.get("success"))
        path = Path((third.get("evidence") or {}).get("absolute_path"))
        try:
            if path.exists():
                path.unlink()
        except Exception:
            pass


if __name__ == "__main__":
    unittest.main()
