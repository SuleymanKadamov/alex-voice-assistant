import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from core.tool_outcome import outcome_success


class TestReliabilityPaths(unittest.TestCase):
    def test_chrome_discover_safe_metadata(self):
        from actions import chrome_control

        internal = outcome_success(
            "Profiles discovered",
            {
                "chrome_executable": "C:/Chrome/chrome.exe",
                "chrome_user_data_dir": "C:/Users/X/AppData/Local/Google/Chrome/User Data",
                "profiles": [
                    {
                        "profile_id": "Profile 1",
                        "directory_name": "Profile 1",
                        "display_name": "Suleyman",
                        "account_email": "user@example.com",
                        "is_running": True,
                        "internal": {
                            "profile_dir": "C:/Users/X/AppData/Local/Google/Chrome/User Data/Profile 1",
                            "chrome_user_data_dir": "C:/Users/X/AppData/Local/Google/Chrome/User Data",
                        },
                    }
                ],
            },
            verified=True,
        )

        with patch.object(chrome_control, "discover_profiles_internal", return_value=internal):
            out = chrome_control.discover_profiles()

        self.assertTrue(out.get("success"))
        ev = out.get("evidence") or {}
        self.assertEqual(ev.get("user_data_dir"), "available")
        p = (ev.get("profiles") or [])[0]
        self.assertIn("directory_name", p)
        self.assertIn("account_email", p)
        self.assertNotIn("internal", p)

    def test_chrome_context_preference_resolution(self):
        from actions.chrome_control import get_preferred_profile_for_context

        mem = {
            "preferences": {
                "preferred_chrome_profile": {"value": "Profile 1"},
                "preferred_research_chrome_profile": {"value": "Profile 4"},
            }
        }
        with patch("actions.chrome_control.load_memory", return_value=mem):
            r = get_preferred_profile_for_context("research")
            g = get_preferred_profile_for_context("general")

        self.assertTrue(r.get("success"))
        self.assertEqual((r.get("evidence") or {}).get("preferred_profile"), "Profile 4")
        self.assertTrue(g.get("success"))
        self.assertEqual((g.get("evidence") or {}).get("preferred_profile"), "Profile 1")

    def test_chrome_account_mapping_and_persist(self):
        from actions.chrome_control import configure_default_profiles_by_email

        payload = outcome_success(
            "Profiles discovered",
            {
                "profiles": [
                    {"profile_id": "Profile 1", "display_name": "Suleyman", "account_email": "user@example.com"},
                    {"profile_id": "Profile 4", "display_name": "Salaman", "account_email": "research@example.com"},
                ]
            },
            verified=True,
        )

        calls = []

        def _capture(data):
            calls.append(data)

        with patch("actions.chrome_control.discover_profiles_internal", return_value=payload), patch("actions.chrome_control.update_memory", side_effect=_capture):
            out = configure_default_profiles_by_email("user@example.com", "research@example.com")

        self.assertTrue(out.get("success"))
        self.assertTrue(len(calls) >= 1)
        prefs = (((calls[-1] or {}).get("preferences") or {}))
        self.assertEqual(((prefs.get("preferred_chrome_profile") or {}).get("value")), "Profile 1")
        self.assertEqual(((prefs.get("preferred_research_chrome_profile") or {}).get("value")), "Profile 4")

    def test_volume_increase_blocked_without_pycaw(self):
        from actions import volume_control

        with patch.object(volume_control, "HAS_PYCAW", False):
            out = volume_control.increase_system_volume(5)

        self.assertFalse(out.get("success"))
        self.assertEqual(out.get("result"), "BLOCKED")

    def test_media_control_blocked_without_active_session(self):
        from actions import media_control

        # Sessions cannot be read -> never press play/pause blindly.
        with patch.object(media_control, "_audio_sessions", return_value=([], "OSError: test")), \
                patch.object(media_control, "_send_vk") as send:
            out = media_control.control_media("pause")
        self.assertFalse(out.get("success"))
        self.assertEqual(out.get("result"), "BLOCKED")
        send.assert_not_called()

        # Nothing playing -> pause must not press play/pause (it would START music).
        idle = [{"process_name": "chrome.exe", "state": 0, "active": False}]
        with patch.object(media_control, "_audio_sessions", return_value=(idle, "")), \
                patch.object(media_control, "_send_vk") as send:
            out = media_control.control_media("pause")
        self.assertFalse(out.get("success"))
        self.assertEqual(out.get("result"), "NOTHING_PLAYING")
        send.assert_not_called()

    def test_media_resume_works_when_paused(self):
        from actions import media_control

        state = {"playing": False}

        def sessions():
            return ([{"process_name": "chrome.exe", "state": 1 if state["playing"] else 0,
                      "active": state["playing"]}], "")

        def press(_vk):
            state["playing"] = not state["playing"]
            return True

        with patch.object(media_control, "_audio_sessions", side_effect=sessions), \
                patch.object(media_control, "_send_vk", side_effect=press), \
                patch.object(media_control.time, "sleep", return_value=None):
            out = media_control.control_media("resume")
        self.assertTrue(out.get("success"))
        self.assertTrue(out.get("verified"))

    def test_vscode_open_requires_path_or_memory(self):
        from agents import vscode_helper

        with patch.object(vscode_helper, "load_memory", return_value={}):
            out = vscode_helper.open_in_editor("", None)

        self.assertFalse(out.get("success"))
        self.assertEqual(out.get("result"), "FILE_PATH_REQUIRED")

    def test_vscode_open_uses_last_saved_file(self):
        from agents import vscode_helper

        with tempfile.NamedTemporaryFile(delete=False, suffix=".py") as tmp:
            tmp_path = Path(tmp.name)
            tmp.write(b"print('ok')\n")

        mem = {"preferences": {"last_saved_file": {"value": str(tmp_path)}}}

        with patch.object(vscode_helper, "load_memory", return_value=mem), patch.object(vscode_helper, "_find_vscode_executable", return_value="C:/VSCode/Code.exe"), patch.object(vscode_helper.subprocess, "Popen", return_value=SimpleNamespace(pid=1234)) as popen_mock:
            out = vscode_helper.open_in_editor("", None)

        self.assertTrue(out.get("success"))
        cmd = popen_mock.call_args[0][0]
        self.assertIn(str(tmp_path), cmd)
        tmp_path.unlink(missing_ok=True)

    def test_window_control_numeric_hwnd_route(self):
        from actions import window_control

        with patch.object(window_control, "_window_exists", return_value=True), patch.object(window_control, "_get_window_title", return_value="Notepad"), patch.object(window_control, "focus_window", return_value=outcome_success("ok", {"hwnd": 111}, verified=True)):
            out = window_control.find_and_act("111", "focus")

        self.assertTrue(out.get("success"))
        ev = out.get("evidence") or {}
        self.assertEqual(ev.get("window_handle"), 111)
        self.assertEqual(ev.get("requested_action"), "focus")


if __name__ == "__main__":
    unittest.main()
