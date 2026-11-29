import os
import tempfile

# Testler gercek memory/contacts.json dosyasina yazmasin ve Telegram'i acmasin
os.environ.setdefault("ALEX_CONTACTS_FILE", os.path.join(tempfile.gettempdir(), "alex_test_contacts.json"))
os.environ.setdefault("ALEX_TEST_MODE", "1")

import time
import unittest

from core.tool_outcome import is_tool_outcome
from actions.telegram import save_telegram_contact, find_telegram_contact, send_telegram_message
from memory.contact_memory import find_contacts

class TestTelegramContacts(unittest.TestCase):
    def test_save_username_contact(self):
        name = f"UnitAli_{int(time.time()*1000)}"
        username = f"unit_alias_{int(time.time()*1000)}"
        res = save_telegram_contact(name, username, "", "testalias")
        self.assertTrue(is_tool_outcome(res))
        self.assertTrue(res["success"])
        # verify memory
        found = find_contacts("telegram", name)
        self.assertTrue(len(found) >= 1)
        self.assertIn("name", found[0])

    def test_save_phone_contact(self):
        name = f"UnitPhone_{int(time.time()*1000)}"
        phone = "+900000000000"
        res = save_telegram_contact(name, "", phone, "phonealias")
        self.assertTrue(is_tool_outcome(res))
        self.assertTrue(res["success"])
        # phone-only saves should be unverified
        self.assertFalse(res["verified"])
        # verify memory contains the contact
        found = find_contacts("telegram", name)
        self.assertTrue(len(found) >= 1)
        self.assertIn("phone", found[0])

    def test_send_draft_by_name(self):
        name = f"UnitDraft_{int(time.time()*1000)}"
        username = f"unit_draft_{int(time.time()*1000)}"
        save_telegram_contact(name, username, "", "")
        res = send_telegram_message("merhaba", recipient_name=name, username="", send_now=False)
        self.assertTrue(is_tool_outcome(res))
        self.assertTrue(res["success"])

if __name__ == "__main__":
    unittest.main()
