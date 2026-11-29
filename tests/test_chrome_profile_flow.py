import unittest
from actions.chrome_control import discover_profiles, set_preferred_profile, get_preferred_profile, clear_preferred_profile
from memory.memory_manager import load_memory

class TestChromeProfileFlow(unittest.TestCase):
    def test_list_profiles(self):
        res = discover_profiles()
        if not res.get('success'):
            self.skipTest('No Chrome profiles discovered on this machine')
        ev = res.get('evidence') or {}
        profiles = ev.get('profiles') or []
        self.assertIsInstance(profiles, list)

    def test_set_get_clear_preference_integration(self):
        res = discover_profiles()
        if not res.get('success'):
            self.skipTest('No Chrome profiles discovered on this machine')
        profiles = (res.get('evidence') or {}).get('profiles') or []
        if not profiles:
            self.skipTest('No profiles to test with')
        # save existing pref
        old = get_preferred_profile()
        old_pref = (old.get('evidence') or {}).get('preferred_profile') if old.get('success') else None
        try:
            pid = profiles[0].get('profile_id')
            s = set_preferred_profile(pid)
            self.assertTrue(s.get('success'))
            g = get_preferred_profile()
            self.assertTrue(g.get('success'))
            self.assertEqual((g.get('evidence') or {}).get('preferred_profile'), pid)
            # clear
            c = clear_preferred_profile()
            self.assertTrue(c.get('success'))
            g2 = get_preferred_profile()
            self.assertFalse(g2.get('success'))
        finally:
            # restore
            if old_pref:
                set_preferred_profile(old_pref)

if __name__ == '__main__':
    unittest.main()
