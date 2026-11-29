import os
import tempfile

# Testler gercek memory/contacts.json dosyasina yazmasin ve Telegram'i acmasin
os.environ.setdefault("ALEX_CONTACTS_FILE", os.path.join(tempfile.gettempdir(), "alex_test_contacts.json"))
os.environ.setdefault("ALEX_TEST_MODE", "1")

import time
import unittest

from core.tool_outcome import is_tool_outcome
from actions.telegram import save_telegram_contact, find_telegram_contact, _try_resolve_username_by_phone
from memory.contact_memory import upsert_contact, find_contacts


class TestTelegramResolution(unittest.TestCase):
    def test_verified_username_pass(self):
        name = f"UT_User_{int(time.time()*1000)}"
        username = f"ut_user_{int(time.time()*1000)}"
        res = save_telegram_contact(name, username, "", "")
        self.assertTrue(is_tool_outcome(res))
        self.assertTrue(res["success"])
        # find by name
        found = find_contacts("telegram", name)
        self.assertTrue(len(found) >= 1)
        # find_telegram_contact should succeed
        out = find_telegram_contact(name, username="")
        self.assertTrue(is_tool_outcome(out))

    def test_verified_memory_contact_pass(self):
        name = f"UT_Memory_{int(time.time()*1000)}"
        username = f"ut_memory_{int(time.time()*1000)}"
        upsert_contact(name=name, platform="telegram", username=username, phone="+10000000000", verified_identity=True)
        out = find_telegram_contact(name, username="")
        self.assertTrue(is_tool_outcome(out))
        self.assertTrue(out["success"])

    def test_phone_global_search_disabled(self):
        # _try_resolve_username_by_phone should explicitly indicate unavailable
        u, note = _try_resolve_username_by_phone("+900000000000")
        self.assertIsNone(u)
        self.assertIn("PHONE_RESOLUTION_UNAVAILABLE", note)

    def test_phone_save_unverified(self):
        name = f"UT_Phone_{int(time.time()*1000)}"
        phone = "+900000000001"
        res = save_telegram_contact(name, "", phone, "")
        self.assertTrue(is_tool_outcome(res))
        self.assertFalse(res["verified"])  # must be unverified

    def test_ambiguous_memory(self):
        name = "UT_Ambiguous"
        # create two contacts with same display name
        upsert_contact(name=name, platform="telegram", username="user_a", verified_identity=True)
        upsert_contact(name=name, platform="telegram", username="user_b", verified_identity=True)
        out = find_telegram_contact(name, username="")
        self.assertTrue(is_tool_outcome(out))
        self.assertFalse(out["success"])  # should fail due to ambiguity

    def test_no_message_sent_unverified(self):
        name = f"UT_NoUser_{int(time.time()*1000)}"
        # store phone-only contact
        upsert_contact(name=name, platform="telegram", phone="+9000999000", verified_identity=False)
        out = find_telegram_contact(name, username="")
        self.assertTrue(is_tool_outcome(out))
        self.assertFalse(out["success"])  # cannot open chat


if __name__ == "__main__":
    unittest.main()
