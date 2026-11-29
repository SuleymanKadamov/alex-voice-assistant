import os, sys, json, time, subprocess
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from actions.telegram_webdriver import TelegramWebDriverAdapter

DEBUG_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'telegram_send_debug.json')

def chrome_running():
    try:
        out = subprocess.check_output(['tasklist', '/FI', 'IMAGENAME eq chrome.exe'], text=True)
        return 'chrome.exe' in out
    except Exception:
        return False


def main():
    evidence = {'method': 'webdriver_profile_fallback', 'steps': {}, 'timestamp': int(time.time())}

    local_app = os.environ.get('LOCALAPPDATA')
    if not local_app:
        print('LOCALAPPDATA not found; abort')
        return
    user_data_dir = os.path.join(local_app, 'Google', 'Chrome', 'User Data')
    profile_dir = 'Default'

    evidence['profile'] = {'user_data_dir': user_data_dir, 'profile_dir': profile_dir}
    is_chrome_running = chrome_running()
    evidence['chrome_running'] = is_chrome_running

    # Try to start Chrome using the real user profile (only if it's safe)
    adapter = TelegramWebDriverAdapter(headless=False)
    user_data_dir_env = os.environ.get('LOCALAPPDATA')
    real_user_data = os.path.join(user_data_dir_env, 'Google', 'Chrome', 'User Data') if user_data_dir_env else None
    profile_dir = 'Default'
    evidence['profile_candidate'] = {'user_data_dir': real_user_data, 'profile_dir': profile_dir}

    # If Chrome is running, report blocked profile lock
    if real_user_data and is_chrome_running:
        evidence['final'] = {'status': 'BLOCKED', 'reason': 'profile_locked_by_running_chrome', 'profile_path': real_user_data}
        with open(DEBUG_PATH, 'w', encoding='utf-8') as f:
            json.dump(evidence, f, ensure_ascii=False, indent=2)
        print(json.dumps(evidence, ensure_ascii=False, indent=2))
        return

    ok_open = False
    open_info = ''
    # Attempt to start using real profile if it exists
    if real_user_data:
        ok_prof, prof_info, prof_meta = adapter.start_with_profile(real_user_data, profile_dir)
        evidence['steps']['start_with_profile'] = {'ok': bool(ok_prof), 'info': prof_info, 'meta': prof_meta}
        if ok_prof:
            ok_open, open_info = adapter.open_telegram_web()
        else:
            # fall back: report blocked (do not try temp profile automatically)
            evidence['final'] = {'status': 'BLOCKED', 'reason': 'WEBDRIVER_PROFILE_START_FAILED', 'detail': prof_info, 'meta': prof_meta}
            with open(DEBUG_PATH, 'w', encoding='utf-8') as f:
                json.dump(evidence, f, ensure_ascii=False, indent=2)
            print(json.dumps(evidence, ensure_ascii=False, indent=2))
            return
    else:
        evidence['final'] = {'status': 'BLOCKED', 'reason': 'LOCALAPPDATA_NOT_FOUND'}
        with open(DEBUG_PATH, 'w', encoding='utf-8') as f:
            json.dump(evidence, f, ensure_ascii=False, indent=2)
        print(json.dumps(evidence, ensure_ascii=False, indent=2))
        return

    evidence['steps']['open_web'] = {'ok': bool(ok_open), 'info': open_info}

    if not ok_open:
        # detect profile lock
        if is_chrome_running and ('profile' in str(open_info).lower() or 'user-data' in str(open_info).lower() or 'already in use' in str(open_info).lower()):
            evidence['final'] = {'status': 'BLOCKED', 'reason': 'profile_locked_by_running_chrome', 'detail': open_info}
        else:
            evidence['final'] = {'status': 'FAIL', 'reason': 'webdriver_open_failed', 'detail': open_info}
        with open(DEBUG_PATH, 'w', encoding='utf-8') as f:
            json.dump(evidence, f, ensure_ascii=False, indent=2)
        print(json.dumps(evidence, ensure_ascii=False, indent=2))
        return

    # check auth
    auth_ok, auth_info = adapter.is_authenticated()
    evidence['steps']['authenticated'] = {'ok': bool(auth_ok), 'info': auth_info}
    if not auth_ok:
        evidence['final'] = {'status': 'BLOCKED', 'reason': 'WEB_SESSION_NOT_AUTHENTICATED', 'detail': auth_info}
        adapter.stop()
        with open(DEBUG_PATH, 'w', encoding='utf-8') as f:
            json.dump(evidence, f, ensure_ascii=False, indent=2)
        print(json.dumps(evidence, ensure_ascii=False, indent=2))
        return

    # Now attempt to use the real Chrome profile if available and not locked
    user_data_dir_env = os.environ.get('LOCALAPPDATA')
    if user_data_dir_env:
        real_user_data = os.path.join(user_data_dir_env, 'Google', 'Chrome', 'User Data')
        real_profile = 'Default'
    else:
        real_user_data = None
        real_profile = 'Default'

    evidence['steps']['real_profile_candidate'] = {'path': real_user_data, 'profile': real_profile, 'chrome_running': is_chrome_running}

    if real_user_data and not is_chrome_running:
        # Try starting a Chrome instance reusing the real profile (safe only if Chrome not running)
        adapter.stop()
        adapter2 = TelegramWebDriverAdapter(headless=False)
        ok_prof, prof_info, prof_meta = adapter2.start_with_profile(real_user_data, real_profile)
        evidence['steps']['start_real_profile'] = {'ok': bool(ok_prof), 'info': prof_info, 'meta': prof_meta}
        if not ok_prof:
            evidence['final'] = {'status': 'BLOCKED', 'reason': 'WEBDRIVER_PROFILE_START_FAILED', 'detail': prof_info, 'meta': prof_meta}
            try:
                adapter2.stop()
            except Exception:
                pass
            with open(DEBUG_PATH, 'w', encoding='utf-8') as f:
                json.dump(evidence, f, ensure_ascii=False, indent=2)
            print(json.dumps(evidence, ensure_ascii=False, indent=2))
            return

        # With profile started, open telegram web and proceed
        ok_open2, open_info2 = adapter2.open_telegram_web()
        evidence['steps']['open_web_with_profile'] = {'ok': bool(ok_open2), 'info': open_info2}
        if not ok_open2:
            adapter2.stop()
            evidence['final'] = {'status': 'FAIL', 'reason': 'OPEN_WEB_FAILED', 'detail': open_info2}
            with open(DEBUG_PATH, 'w', encoding='utf-8') as f:
                json.dump(evidence, f, ensure_ascii=False, indent=2)
            print(json.dumps(evidence, ensure_ascii=False, indent=2))
            return

        auth_ok2, auth_info2 = adapter2.is_authenticated()
        evidence['steps']['authenticated_with_profile'] = {'ok': bool(auth_ok2), 'info': auth_info2}
        if not auth_ok2:
            adapter2.stop()
            evidence['final'] = {'status': 'BLOCKED', 'reason': 'WEB_SESSION_NOT_AUTHENTICATED_WITH_PROFILE', 'detail': auth_info2}
            with open(DEBUG_PATH, 'w', encoding='utf-8') as f:
                json.dump(evidence, f, ensure_ascii=False, indent=2)
            print(json.dumps(evidence, ensure_ascii=False, indent=2))
            return

        # open chat and send
        ok_chat2, chat_info2 = adapter2.open_chat_by_username('@Arabiyy_3')
        evidence['steps']['open_chat_with_profile'] = {'ok': bool(ok_chat2), 'info': chat_info2}
        if not ok_chat2:
            adapter2.stop()
            evidence['final'] = {'status': 'FAIL', 'reason': 'CHAT_NOT_FOUND_WITH_PROFILE', 'detail': chat_info2}
            with open(DEBUG_PATH, 'w', encoding='utf-8') as f:
                json.dump(evidence, f, ensure_ascii=False, indent=2)
            print(json.dumps(evidence, ensure_ascii=False, indent=2))
            return

        unique_msg = f"Merhaba, bu ALEX Telegram gönderim testidir. [{int(time.time())}]"
        ok_send2, send_info2, send_meta2 = adapter2.send_message_and_verify(unique_msg, verify_timeout=8.0)
        evidence['steps']['send_with_profile'] = {'ok': bool(ok_send2), 'info': send_info2, 'meta': send_meta2, 'message': unique_msg}
        if ok_send2:
            evidence['final'] = {'status': 'PASS', 'result': 'SENT_VERIFIED', 'message': unique_msg}
        else:
            evidence['final'] = {'status': 'FAIL', 'reason': send_info2}
        adapter2.stop()
        with open(DEBUG_PATH, 'w', encoding='utf-8') as f:
            json.dump(evidence, f, ensure_ascii=False, indent=2)
        print(json.dumps(evidence, ensure_ascii=False, indent=2))
        return
    else:
        # Chrome is running or profile not found; report blocked
        evidence['final'] = {'status': 'BLOCKED', 'reason': 'PROFILE_LOCK_OR_NOT_FOUND', 'profile_path': real_user_data, 'chrome_running': is_chrome_running}
        with open(DEBUG_PATH, 'w', encoding='utf-8') as f:
            json.dump(evidence, f, ensure_ascii=False, indent=2)
        print(json.dumps(evidence, ensure_ascii=False, indent=2))
        return

    # open chat
    username = '@Arabiyy_3'
    ok_chat, chat_info = adapter.open_chat_by_username(username)
    evidence['steps']['open_chat'] = {'ok': bool(ok_chat), 'info': chat_info}
    if not ok_chat:
        evidence['final'] = {'status': 'FAIL', 'reason': 'CHAT_NOT_FOUND', 'detail': chat_info}
        adapter.stop()
        with open(DEBUG_PATH, 'w', encoding='utf-8') as f:
            json.dump(evidence, f, ensure_ascii=False, indent=2)
        print(json.dumps(evidence, ensure_ascii=False, indent=2))
        return

    # ensure message box present
    # send unique test message
    unique_msg = f"Merhaba, bu ALEX Telegram gönderim testidir. [{int(time.time())}]"
    ok_send, send_info, send_meta = adapter.send_message_and_verify(unique_msg, verify_timeout=8.0)
    evidence['steps']['send'] = {'ok': bool(ok_send), 'info': send_info, 'meta': send_meta, 'message': unique_msg}

    if ok_send:
        evidence['final'] = {'status': 'PASS', 'result': 'SENT_VERIFIED', 'message': unique_msg}
    else:
        evidence['final'] = {'status': 'FAIL' if send_info=='message_not_found_in_dom' else 'UNVERIFIED', 'reason': send_info}

    adapter.stop()
    with open(DEBUG_PATH, 'w', encoding='utf-8') as f:
        json.dump(evidence, f, ensure_ascii=False, indent=2)
    print(json.dumps(evidence, ensure_ascii=False, indent=2))

if __name__ == '__main__':
    main()
