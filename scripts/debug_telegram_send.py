import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from actions.telegram import save_telegram_contact, send_telegram_message
from memory.contact_memory import find_contacts
import time
name = f"DbgUnit_{int(time.time()*1000)}"
username = f"dbg_user_{int(time.time()*1000)}"
print('saving', name, username)
print(save_telegram_contact(name, username, '', ''))
print('contacts found', find_contacts('telegram', name))
res = send_telegram_message('merhaba', recipient_name=name, username='', send_now=False)
print('send res:', res)
