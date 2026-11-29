import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from actions.telegram_webdriver import TelegramWebDriverAdapter

adapter = TelegramWebDriverAdapter(headless=False)
ok, info = adapter.open_telegram_web()
print('open_web:', ok, info)
if ok:
    auth_ok, auth_info = adapter.is_authenticated()
    print('auth:', auth_ok, auth_info)
    adapter.stop()
else:
    print('adapter could not open web:', info)
