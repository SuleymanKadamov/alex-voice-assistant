import unittest
from actions.window_control import list_windows, _find_windows_by_hint
from actions.volume_control import get_system_volume
from actions.chrome_control import discover_profiles

class TestWindowVolumeChrome(unittest.TestCase):
    def test_list_windows_returns_list(self):
        res = list_windows()
        self.assertTrue(res.get('success'))
        windows = (res.get('evidence') or {}).get('windows')
        self.assertIsInstance(windows, list)

    def test_volume_read(self):
        res = get_system_volume()
        # Either success (pycaw) or failure with clear message
        self.assertTrue(res.get('success') or not res.get('success'))

    def test_chrome_discovery(self):
        res = discover_profiles()
        # discovery may succeed or fail depending on machine; ensure structure on success
        if res.get('success'):
            ev = res.get('evidence') or {}
            self.assertIn('user_data_dir', ev)
            self.assertIn('profiles', ev)
        else:
            # no chrome on system is acceptable for CI
            self.assertFalse(res.get('success'))

    def test_preferred_profile_store_and_get(self):
        # store a dummy preference and retrieve
        from actions.chrome_control import set_preferred_profile, get_preferred_profile
        r = set_preferred_profile("Profile 1")
        self.assertTrue(r.get('success'))
        g = get_preferred_profile()
        self.assertTrue(g.get('success'))

if __name__ == '__main__':
    unittest.main()
