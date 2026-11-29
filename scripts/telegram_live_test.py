import sys, os, json, time
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from memory.contact_memory import find_contacts
from actions.telegram import find_telegram_contact, send_telegram_message

USERNAME = "@Arabiyy_3"
MESSAGE = "Merhaba, bu ALEX Telegram gönderim testidir."

out = {"timestamp": int(time.time()), "steps": {}}

print("Checking contact memory for", USERNAME)
# search both name and username
found_by_name = find_contacts("telegram", USERNAME)
found_by_base = find_contacts("telegram", USERNAME.lstrip("@"))

out['steps']['memory_search_raw'] = {'found_by_name': len(found_by_name), 'found_by_base': len(found_by_base)}
print("Memory search results:", out['steps']['memory_search_raw'])

if len(found_by_name) > 0 or len(found_by_base) > 0:
    contact = (found_by_name or found_by_base)[0]
    print("Contact in memory:", contact)
    out['contact'] = contact
else:
    print("Contact not found in memory for", USERNAME)
    out['contact'] = None

# Now attempt to send (this function will open app / trace steps)
print("Attempting to send message via send_telegram_message...")
res = send_telegram_message(MESSAGE, recipient_name="", username=USERNAME, send_now=True)
print(json.dumps(res, ensure_ascii=False, indent=2))
out['send_result'] = res
# If duplicate protection blocked identical message, retry with a unique suffix for testing
if res.get('evidence', {}).get('duplicate_prevented'):
    unique_msg = MESSAGE + f" [{int(time.time())}]"
    print("Duplicate prevented; retrying with unique message:", unique_msg)
    res2 = send_telegram_message(unique_msg, recipient_name="", username=USERNAME, send_now=True)
    print(json.dumps(res2, ensure_ascii=False, indent=2))
    out['send_result_retry'] = res2
# Save to log file
log_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'telegram_send_debug.json')
with open(log_path, 'w', encoding='utf-8') as f:
    json.dump(out, f, ensure_ascii=False, indent=2)

print('\nSaved debug log to', log_path)
