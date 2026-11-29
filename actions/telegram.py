from __future__ import annotations

import os
import time
import urllib.parse
import webbrowser

from core.tool_outcome import outcome_failure, outcome_success
from memory.contact_memory import find_contacts, mark_contact_used, upsert_contact
from memory.operation_guard import begin_operation, finish_operation

try:
    import pyautogui
    HAS_PYAUTOGUI = True
except Exception:
    HAS_PYAUTOGUI = False

try:
    import pytesseract
    HAS_PYTESSERACT = True
except Exception:
    HAS_PYTESSERACT = False


def _normalize_username(username: str) -> str:
    value = (username or "").strip()
    if not value:
        return ""
    return value.lstrip("@")


_BROWSER_PROCS = {"chrome", "msedge", "firefox", "opera", "brave"}


def _telegram_desktop_windows():
    try:
        from actions.window_control import find_windows_by_process
        return find_windows_by_process(["telegram"])
    except Exception:
        return []


def _find_telegram_window(hint: str = "") -> tuple[bool, str]:
    """Find a real Telegram window.

    Matches by PROCESS (Telegram.exe), not by title: a title search for
    "telegram" also hits e.g. VS Code editing telegram.py, and typing a
    message into that window would be wrong. Telegram Web in a browser is
    accepted only for detection (never for typing).
    """
    wins = _telegram_desktop_windows()
    if wins:
        return True, wins[0][1]
    try:
        from actions.window_control import _enum_windows, _get_window_pid, _get_process_name, _proc_stem
        for hwnd, title in _enum_windows():
            if "telegram" in title.lower() and _proc_stem(_get_process_name(_get_window_pid(hwnd))) in _BROWSER_PROCS:
                return True, title
    except Exception as exc:
        return False, str(exc)
    return False, ""


def _focus_telegram_window(hint: str = "") -> tuple[bool, str]:
    """Focus the Telegram Desktop window and verify it is really in the foreground."""
    wins = _telegram_desktop_windows()
    if not wins:
        return False, "telegram_desktop_window_not_found"
    try:
        from actions.window_control import focus_window_verified
    except Exception as exc:
        return False, f"window_control_import_failed: {exc}"
    hwnd, title = wins[0]
    if focus_window_verified(hwnd):
        return True, title
    return False, "focus_failed"


def _foreground_is_telegram_desktop() -> bool:
    try:
        import ctypes
        from actions.window_control import _get_window_pid, _get_process_name, _proc_stem
        hwnd = int(ctypes.windll.user32.GetForegroundWindow() or 0)
        return bool(hwnd) and _proc_stem(_get_process_name(_get_window_pid(hwnd))) == "telegram"
    except Exception:
        return False


def _chat_name_from_title(title: str) -> str:
    """Telegram Desktop window title looks like 'ChatName @ AccountName (12)'."""
    t = (title or "").replace("\u200e", "").replace("\u200f", "").strip()
    if " @ " in t:
        return t.split(" @ ", 1)[0].strip()
    return ""


def _input_box_is_empty(message: str):
    """Check that the typed text left the message box (= it was sent).

    Puts a marker in the clipboard, selects all in the focused input and copies.
    Empty box -> clipboard keeps the marker -> True. Message still there -> False.
    Returns None when it cannot tell.
    """
    try:
        import pyperclip
    except Exception:
        return None
    if not _foreground_is_telegram_desktop():
        return None
    marker = f"__alex_check_{int(time.time() * 1000)}__"
    try:
        pyperclip.copy(marker)
        time.sleep(0.1)
        pyautogui.hotkey("ctrl", "a")
        time.sleep(0.05)
        pyautogui.hotkey("ctrl", "c")
        time.sleep(0.25)
        clip = pyperclip.paste() or ""
    except Exception:
        return None
    try:
        pyautogui.press("end")  # drop any selection
    except Exception:
        pass
    if clip == marker:
        return True
    if " ".join(clip.split()) == " ".join((message or "").split()):
        return False
    return None


def _paste_text(text: str) -> tuple[bool, str]:
    """Type text via clipboard. pyautogui.typewrite drops Turkish letters (ç, ş, ğ, ı...)."""
    try:
        import pyperclip
        pyperclip.copy(text)
        time.sleep(0.15)
        pyautogui.hotkey("ctrl", "v")
        return True, "clipboard_paste"
    except Exception as exc:
        try:
            if all(ord(ch) < 128 for ch in text):
                pyautogui.typewrite(text, interval=0.01)
                return True, "typewrite_ascii"
        except Exception:
            pass
        return False, f"paste_failed: {exc}"


def _get_active_window_title() -> str:
    try:
        import ctypes
        hwnd = ctypes.windll.user32.GetForegroundWindow()
        length = ctypes.windll.user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return ""
        buf = ctypes.create_unicode_buffer(length + 1)
        ctypes.windll.user32.GetWindowTextW(hwnd, buf, length + 1)
        return buf.value.strip()
    except Exception:
        return ""


def _open_telegram_app() -> tuple[bool, str]:
    try:
        import os
        os.startfile("tg://")  # type: ignore[attr-defined]
        return True, "tg_scheme"
    except Exception:
        try:
            webbrowser.open("https://web.telegram.org")
            return True, "web_fallback"
        except Exception as exc:
            return False, str(exc)


def _open_chat_by_username(username: str) -> tuple[bool, str, str]:
    clean = _normalize_username(username)
    if not clean:
        return False, "username_missing", ""
    url = f"tg://resolve?domain={urllib.parse.quote(clean)}"
    try:
        import os
        os.startfile(url)  # type: ignore[attr-defined]
        return True, "tg_resolve", url
    except Exception:
        web_url = f"https://t.me/{urllib.parse.quote(clean)}"
        try:
            webbrowser.open(web_url)
            return True, "t_me", web_url
        except Exception as exc:
            return False, str(exc), web_url


def _phone_digits(phone: str) -> str:
    digits = "".join(ch for ch in str(phone or "") if ch.isdigit())
    if digits.startswith("0") and len(digits) == 11:  # 05xx... -> Turkey
        digits = "90" + digits[1:]
    return digits


def _open_chat_by_phone(phone: str) -> tuple[bool, str, str]:
    """Official Telegram deep link: opens the chat of the account with this number
    (works when the number is in your Telegram contacts or its privacy allows it)."""
    digits = _phone_digits(phone)
    if len(digits) < 10:
        return False, "phone_invalid", ""
    url = f"tg://resolve?phone={digits}"
    try:
        import os
        os.startfile(url)  # type: ignore[attr-defined]
        return True, "tg_resolve_phone", url
    except Exception as exc:
        return False, str(exc), url


def _wait_for_chat_title(previous_title: str, timeout: float = 4.0) -> str:
    """Wait until the Telegram window title shows a chat ('Name @ Account') different from before."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        wins = _telegram_desktop_windows()
        if wins:
            title = wins[0][1]
            name = _chat_name_from_title(title)
            if name and title != previous_title:
                return name
        time.sleep(0.3)
    return ""


def verify_phone_on_telegram(phone: str) -> tuple[bool, str]:
    """Open the chat for a phone number and return (found, chat_name)."""
    ok_open, _info = _open_telegram_app()
    if not ok_open:
        return False, ""
    time.sleep(1.2)
    wins = _telegram_desktop_windows()
    before = wins[0][1] if wins else ""
    ok, _info, _url = _open_chat_by_phone(phone)
    if not ok:
        return False, ""
    name = _wait_for_chat_title(before)
    return bool(name), name


def _pick_contact(matches: list) -> tuple[dict | None, str]:
    """Several saved entries with the same name: use the one that can actually be reached."""
    reachable = []
    seen = set()
    for c in matches:
        key = (_normalize_username(str(c.get("username", "") or "")), _phone_digits(c.get("phone", "")))
        if key == ("", "") or key in seen:
            continue
        seen.add(key)
        reachable.append(c)
    if len(reachable) == 1:
        return reachable[0], "central_reachable"
    if not reachable:
        return matches[0], "central_no_identifier"
    return None, "ambiguous"


def _resolve_contact(recipient_name: str, username: str) -> tuple[dict | None, str]:
    if username.strip():
        return {
            "name": recipient_name.strip() or username.strip(),
            "username": _normalize_username(username),
            "verified_identity": False,
        }, "direct_username"

    if not recipient_name.strip():
        return None, "missing"

    matches = find_contacts("telegram", recipient_name)
    if len(matches) > 1:
        return _pick_contact(matches)
    if len(matches) == 1:
        return matches[0], "central"
    return None, "not_found"


def _try_resolve_username_by_phone(phone: str) -> tuple[str | None, str]:
    """Best-effort: try to find a Telegram username by searching the app UI for the phone.

    Returns (username_or_None, note)
    note explains method or reason it failed/blocked.
    """
    # For safety, disable typing phone numbers into Telegram global search.
    # Global-search results are unreliable and must not be used to resolve
    # identities. Return an explicit unavailable notice so callers treat
    # phone-only contacts as unverified.
    return None, "PHONE_RESOLUTION_UNAVAILABLE"
    # Unreachable: behavior disabled above for safety.
    return None, "PHONE_RESOLUTION_UNAVAILABLE"


def save_telegram_contact(display_name: str, username: str = "", phone: str = "", aliases: str = "") -> dict:
    """Save a Telegram contact in central memory.

    Supports username-based saves (preferred). If only phone provided, attempts
    best-effort username resolution via the Telegram desktop/web UI using
    automation+OCR. If resolution is not possible, stores phone-only contact but
    marks it as unverified and includes clear evidence explaining limitation.
    """
    evidence = {"platform": "telegram", "display_name": display_name, "username": username, "phone": phone}
    if not display_name.strip():
        return outcome_failure("Kişi adı boş olamaz.", evidence)

    alias_list = [part.strip() for part in (aliases or "").split(",") if part.strip()]

    clean_username = _normalize_username(username)
    resolved_username = clean_username
    resolved_via_phone = False

    # If username absent but phone provided, attempt a best-effort resolution.
    if not clean_username and phone and phone.strip():
        # try to resolve username by phone via UI automation (best-effort)
        try:
            resolved, note = _try_resolve_username_by_phone(str(phone).strip())
            if resolved:
                resolved_username = resolved
                resolved_via_phone = True
                evidence["resolved_via"] = note
            else:
                evidence["resolved_via"] = note
        except Exception as exc:
            evidence["resolved_via"] = f"error: {exc}"

    if resolved_username:
        contact, created = upsert_contact(
            name=display_name.strip(),
            platform="telegram",
            username=resolved_username,
            phone=phone.strip() or "",
            aliases=alias_list,
            verified_identity=bool(resolved_via_phone or resolved_username),
            metadata={"source": "save_telegram_contact"},
        )
        evidence["contact"] = contact
        evidence["created"] = created
        # verify retrieval
        found = find_contacts("telegram", display_name)
        evidence["verify_search_count"] = len(found)
        verified_flag = bool(contact.get("verified_identity", False))
        if created:
            return outcome_success(f"{display_name.strip()} Telegram kişilerine kaydedildi.", evidence, verified=verified_flag)
        return outcome_success(f"{display_name.strip()} zaten kayıtlıydı, bilgi güncellendi.", evidence, verified=verified_flag)

    # Phone only: try Telegram's official phone deep link and read the opened chat name.
    phone_found, phone_chat = (False, "")
    if phone and phone.strip() and not os.environ.get("ALEX_TEST_MODE"):
        try:
            phone_found, phone_chat = verify_phone_on_telegram(phone.strip())
        except Exception:
            phone_found, phone_chat = (False, "")
    evidence["phone_chat_found"] = phone_found
    evidence["phone_chat_name"] = phone_chat
    if phone_found:
        contact, created = upsert_contact(
            name=display_name.strip(),
            platform="telegram",
            phone=phone.strip(),
            aliases=alias_list,
            verified_identity=True,
            metadata={"source": "save_telegram_contact", "telegram_chat_name": phone_chat},
        )
        evidence["contact"] = contact
        evidence["created"] = created
        return outcome_success(
            f"{display_name.strip()} Telegram için telefon numarasıyla kaydedildi. Telegram'da açılan sohbet: {phone_chat}.",
            evidence,
            verified=True,
        )

    # No username resolved — store phone-only contact but mark unverified.
    # Do NOT attempt unreliable UI-based phone->username resolution; callers
    # should treat such contacts as unverified unless later verified.
    contact, created = upsert_contact(
        name=display_name.strip(),
        platform="telegram",
        phone=phone.strip() or "",
        aliases=alias_list,
        verified_identity=False,
        metadata={"source": "save_telegram_contact", "note": evidence.get("resolved_via")},
    )
    evidence["contact"] = contact
    evidence["created"] = created
    # Verify memory retrieval
    found = find_contacts("telegram", display_name)
    evidence["verify_search_count"] = len(found)
    # Return clear outcome indicating phone resolution is unavailable
    return outcome_success(
        f"{display_name.strip()} telefon numarasıyla kaydedildi ama bu numarayla Telegram'da sohbet açılamadı (numara Telegram'da yok veya rehberde kayıtlı değil). Kullanıcı adı (@...) daha güvenilir.",
        evidence,
        verified=False,
        confidence="LOW",
    )


def find_telegram_contact(recipient_name: str = "", username: str = "") -> dict:
    evidence = {
        "recipient_name": recipient_name,
        "username": username,
        "window_verified": False,
        "window_title": "",
        "chat_open_verified": False,
        "contact_source": "",
    }

    contact, source = _resolve_contact(recipient_name, username)
    evidence["contact_source"] = source
    if source == "ambiguous":
        return outcome_failure(
            "Aynı isimde birden fazla Telegram kişisi bulundu. Lütfen kullanıcı adını belirt.",
            evidence,
            result="Kişi doğrulanamadı.",
            verified=True,
            confidence="HIGH",
        )
    if not contact:
        return outcome_failure("Telegram kişisi bulunamadı.", evidence, result="Kişi bulunamadı.")

    target_username = _normalize_username(str(contact.get("username", "") or ""))
    if not target_username:
            # Contact exists in memory but no Telegram username available.
            # We do NOT attempt unreliable phone->username guessing here. Report clearly.
            info = {"reason": "no_username_in_memory", "phone": contact.get("phone")}
            evidence.update(info)
            return outcome_failure(
                "Kişi kayıtlı ama Telegram kullanıcı adı yok; sohbet otomatik olarak açılamaz.",
                evidence,
                result="Kişi doğrulanamadı.",
                verified=False,
                confidence="LOW",
            )

    ok_open, open_info = _open_telegram_app()
    evidence["open_info"] = open_info
    if not ok_open:
        return outcome_failure(f"Telegram açılamadı: {open_info}", evidence, result="Telegram açılamadı.")

    ok_chat, chat_info, chat_url = _open_chat_by_username(target_username)
    evidence["chat_open_info"] = chat_info
    evidence["chat_url"] = chat_url
    if not ok_chat:
        return outcome_failure(f"Telegram sohbeti açılamadı: {chat_info}", evidence, result="Sohbet açılamadı.")

    time.sleep(1.8)
    win_ok, win_title = _find_telegram_window()
    evidence["window_verified"] = win_ok
    evidence["window_title"] = win_title

    if win_ok:
        evidence["chat_open_verified"] = True
        mark_contact_used("telegram", str(contact.get("name", recipient_name)), target_username)
        return outcome_success(
            f"Telegram'da {str(contact.get('name', recipient_name)).strip() or '@' + target_username} sohbeti açıldı.",
            evidence,
            verified=True,
        )

    return outcome_success(
        "Telegram sohbet açma komutu çalıştı ancak pencere/sohbet doğrulaması yapılamadı.",
        evidence,
        verified=False,
        confidence="MEDIUM",
    )


def send_telegram_message(
    message: str,
    recipient_name: str = "",
    username: str = "",
    send_now: bool = False,
    phone: str = "",
) -> dict:
    clean_message = (message or "").strip()
    evidence = {
        "platform": "telegram",
        "recipient_name": recipient_name,
        "username": username,
        "phone": phone,
        "send_now": bool(send_now),
        "operation_id": "",
        "duplicate_prevented": False,
        "trace": {},  # per-step trace: {step: status, info}
    }

    if not clean_message:
        return outcome_failure("Mesaj boş olamaz.", evidence)

    mode = "send" if send_now else "draft"
    operation_id, duplicate = begin_operation("telegram", recipient_name or username, clean_message, mode)
    evidence["operation_id"] = operation_id
    if duplicate:
        evidence["duplicate_prevented"] = True
        return outcome_failure(
            "Aynı Telegram işlemi kısa süre içinde tekrarlandığı için duplicate gönderim engellendi.",
            evidence,
            result="Duplicate protection devrede: işlem tekrar çalıştırılmadı.",
            verified=True,
            confidence="HIGH",
        )
    # Perform step-by-step trace and execution
    # Steps: open_app, app_open_verified, find_contact, contact_verified, open_chat, window_found_after_open,
    # focus_window, draft_prepared, pyautogui, typed, enter_pressed, post_send_verify
    def _set_step(step: str, status: str, info: str | None = None):
        evidence["trace"][step] = {"status": status, "info": info}

    # 1) Ensure Telegram app/window is open (desktop attempt)
    ok_open, open_info = _open_telegram_app()
    _set_step("open_app", "PASS" if ok_open else "FAIL", str(open_info))
    evidence["open_info"] = open_info
    if not ok_open:
        finish_operation(operation_id, "failed", evidence)
        return outcome_failure(f"Telegram açılamadı: {open_info}", evidence, result="Telegram açılamadı.")

    # small wait for window
    time.sleep(1.5)

    # 2) Check window exists
    win_ok, win_title = _find_telegram_window()
    _set_step("app_open_verified", "PASS" if win_ok else "UNVERIFIED", win_title or "")
    evidence["window_title"] = win_title

    # 3) Resolve contact
    if not (username or "").strip() and _phone_digits(phone):
        contact, source = {"name": recipient_name or phone, "username": "", "phone": phone}, "direct_phone"
    else:
        contact, source = _resolve_contact(recipient_name or "", username or "")
    if contact is None:
        if source == "ambiguous":
            _set_step("find_contact", "FAIL", "ambiguous")
            finish_operation(operation_id, "failed", evidence)
            return outcome_failure("Aynı isimde birden fazla Telegram kişisi bulundu. Lütfen kullanıcı adını belirt.", evidence, result="Kişi doğrulanamadı.")
        _set_step("find_contact", "FAIL", source)
        finish_operation(operation_id, "failed", evidence)
        return outcome_failure("Telegram kişisi bulunamadı.", evidence, result="Kişi bulunamadı.")
    _set_step("find_contact", "PASS", f"source={source}")

    target_username = _normalize_username(str(contact.get("username", "") or ""))
    target_phone = _phone_digits(contact.get("phone", "") or phone)
    if not target_username and not target_phone:
        _set_step("contact_verified", "UNVERIFIED", "no_username_or_phone")
        finish_operation(operation_id, "failed", evidence)
        return outcome_failure("Kişi kayıtlı ama Telegram kullanıcı adı da telefon numarası da yok. Kullanıcı adını (@...) veya numarasını söyle.", evidence, result="Kişi doğrulanamadı.")
    _set_step("contact_verified", "PASS", target_username or f"phone:{target_phone}")

    # 4) Open chat via username (preferred) or phone number
    title_before = (_telegram_desktop_windows() or [(0, "")])[0][1]
    if target_username:
        ok_chat, chat_info, chat_url = _open_chat_by_username(target_username)
    else:
        ok_chat, chat_info, chat_url = _open_chat_by_phone(target_phone)
    _set_step("open_chat", "PASS" if ok_chat else "FAIL", str(chat_info))
    evidence["chat_url"] = chat_url
    if not ok_chat:
        finish_operation(operation_id, "failed", evidence)
        return outcome_failure(f"Telegram sohbeti açılamadı: {chat_info}", evidence, result="Sohbet açılamadı.")

    # wait for UI and check which chat opened (window title = 'ChatName @ Account')
    opened_chat = _wait_for_chat_title(title_before, timeout=4.0)
    evidence["opened_chat_name"] = opened_chat
    if not target_username and not opened_chat:
        # Phone link did not open a chat -> number not on Telegram / not in contacts.
        _set_step("open_chat", "FAIL", "phone_chat_not_opened")
        finish_operation(operation_id, "failed", evidence)
        return outcome_failure("Bu numarayla Telegram'da sohbet açılamadı (numara Telegram'da yok veya rehberinde kayıtlı değil). Kullanıcı adını (@...) söyle.", evidence, result="Sohbet açılamadı.")
    time.sleep(0.4)

    # 5) Verify window and focus
    win_ok2, win_title2 = _find_telegram_window()
    _set_step("window_found_after_open", "PASS" if win_ok2 else "UNVERIFIED", win_title2 or "")
    ok_focus, focus_title = _focus_telegram_window()
    _set_step("focus_window", "PASS" if ok_focus else "BLOCKED", focus_title if ok_focus else "focus_failed")

    # 6) If not send_now, stop here (draft). If focus failed but we opened chat, return unverified draft.
    if not send_now:
        mark_contact_used("telegram", str(contact.get("name", recipient_name)), target_username)
        finish_operation(operation_id, "draft_prepared", evidence)
        if not ok_focus:
            _set_step("draft_prepared", "UNVERIFIED", "could_not_focus_window")
            return outcome_success(
                "Telegram taslak modu: sohbet açıldı ancak pencere doğrulanamadı.",
                evidence,
                verified=False,
                confidence="MEDIUM",
            )
        _set_step("draft_prepared", "PASS", "chat_opened")
        return outcome_success("Telegram taslak modu: sohbet açıldı, mesaj gönderilmedi.", evidence, verified=True, confidence="MEDIUM")

    # 7) Ensure pyautogui available
    if not HAS_PYAUTOGUI:
        _set_step("pyautogui", "BLOCKED", "pyautogui_missing")
        finish_operation(operation_id, "failed", evidence)
        return outcome_failure("pyautogui olmadığı için Telegram otomatik gönderim yapılamadı.", evidence, result="Mesaj gönderimi doğrulanamadı.", verified=False, confidence="LOW")

    # 8) Require focus for actual send operations
    # verify the foreground window title roughly matches expected chat/window
    fg_title = _get_active_window_title()
    evidence["foreground_title_before_typing"] = fg_title
    title_ok = bool(ok_focus) and _foreground_is_telegram_desktop()

    if not title_ok:
        # attempt to refocus once
        ok_focus2, focus_title2 = _focus_telegram_window()
        _set_step("focus_retry", "PASS" if ok_focus2 else "FAIL", focus_title2 if ok_focus2 else "focus_retry_failed")
        if ok_focus2:
            fg_title = _get_active_window_title()
            evidence["foreground_title_after_refocus"] = fg_title
            title_ok = _foreground_is_telegram_desktop()

    if not title_ok:
        _set_step("message_box_ready", "BLOCKED", "foreground_not_telegram")

        # Attempt WebDriver fallback before failing
        try:
            from actions.telegram_webdriver import TelegramWebDriverAdapter
        except Exception:
            adapter = None
        else:
            adapter = TelegramWebDriverAdapter(headless=False)

        if adapter:
            try:
                ok, info = adapter.open_telegram_web()
                evidence.setdefault("fallback", {})
                evidence["fallback"]["open_web"] = {"ok": bool(ok), "info": info}
                if not ok:
                    adapter.stop()
                else:
                    auth_ok, auth_info = adapter.is_authenticated()
                    evidence["fallback"]["authenticated"] = {"ok": bool(auth_ok), "info": auth_info}
                    if auth_ok:
                        ok_chat, chat_info = adapter.open_chat_by_username(target_username)
                        evidence["fallback"]["open_chat"] = {"ok": bool(ok_chat), "info": chat_info}
                        if ok_chat:
                            ok_send, send_info, send_meta = adapter.send_message_and_verify(clean_message)
                            evidence["fallback"]["send"] = {"ok": bool(ok_send), "info": send_info, "meta": send_meta}
                            adapter.stop()
                            if ok_send:
                                finish_operation(operation_id, "sent_verified", evidence)
                                mark_contact_used("telegram", str(contact.get("name", recipient_name)), target_username)
                                return outcome_success("Telegram mesajı WebDriver üzerinden gönderildi ve doğrulandı.", evidence, verified=True, confidence="HIGH")
                            finish_operation(operation_id, "sent_unverified", evidence)
                            return outcome_failure("SEND_UNVERIFIED: web send attempted but DOM verification failed: %s" % send_info, evidence, result="Mesaj gönderildi fakat doğrulanamadı.", verified=False, confidence="LOW")
                    adapter.stop()
            except Exception:
                try:
                    adapter.stop()
                except Exception:
                    pass

        # Fallback either unavailable or failed — return blocked/failure
        finish_operation(operation_id, "failed", evidence)
        return outcome_failure("Telegram penceresi güvenilir şekilde odaklanamadı; gönderim yapılmadı.", evidence, result="Mesaj gönderilemedi.", verified=False, confidence="LOW")

    # 9) Type message
    ok_typed, typed_info = _paste_text(clean_message)
    if not ok_typed:
        _set_step("typed", "FAIL", typed_info)
        finish_operation(operation_id, "failed", evidence)
        return outcome_failure(f"Mesaj yazılamadı: {typed_info}", evidence, result="Mesaj yazılamadı.", verified=False, confidence="LOW")
    _set_step("typed", "PASS", typed_info)
    time.sleep(0.25)
    # Safety: never press Enter if focus moved away from Telegram while typing.
    if not _foreground_is_telegram_desktop():
        _set_step("enter_pressed", "BLOCKED", "focus_lost_before_enter")
        finish_operation(operation_id, "failed", evidence)
        return outcome_failure("Mesaj yazıldı ama Telegram odağı kaybolduğu için Enter'a basılmadı; gönderilmedi.", evidence, result="Mesaj gönderilmedi.", verified=True, confidence="HIGH")

    # 9) Press enter/send
    try:
        pyautogui.press("enter")
        _set_step("enter_pressed", "PASS", None)
    except Exception as exc:
        _set_step("enter_pressed", "FAIL", str(exc))
        finish_operation(operation_id, "failed", evidence)
        return outcome_failure(f"Enter gönderimi başarısız: {exc}", evidence, result="Mesaj gönderilemedi.", verified=False, confidence="LOW")

    # 10) Post-send verification
    evidence["send_action"] = {"typed": True, "enter_pressed": True}
    time.sleep(0.6)
    chat_name = _chat_name_from_title(_get_active_window_title())
    evidence["opened_chat_name"] = chat_name
    box_empty = _input_box_is_empty(clean_message)
    evidence["input_box_empty_after_enter"] = box_empty
    if box_empty is True:
        _set_step("post_send_verify", "PASS", "input_box_empty")
        finish_operation(operation_id, "sent_verified", evidence)
        mark_contact_used("telegram", str(contact.get("name", recipient_name)), target_username)
        who = f" ({chat_name} sohbetine)" if chat_name else ""
        return outcome_success(f"Telegram mesajı gönderildi{who}. Mesaj kutusu boşaldı.", evidence, verified=True, confidence="HIGH")
    if box_empty is False:
        _set_step("post_send_verify", "FAIL", "message_still_in_box")
        finish_operation(operation_id, "failed", evidence)
        return outcome_failure("Mesaj yazıldı ama hâlâ mesaj kutusunda duruyor; gönderilmedi.", evidence, result="Mesaj gönderilmedi.", verified=True, confidence="HIGH")
    img = None
    try:
        if HAS_PYAUTOGUI:
            import pygetwindow as gw
            for win in gw.getAllWindows():
                if win_title2 and (win.title or "") and win_title2.lower() in (win.title or "").lower():
                    try:
                        img = pyautogui.screenshot(region=(win.left, win.top, win.width, win.height))
                    except Exception:
                        img = pyautogui.screenshot()
                    break
            if img is None:
                img = pyautogui.screenshot()
    except Exception:
        img = None

    verified = False
    if img is not None and HAS_PYTESSERACT:
        try:
            text = pytesseract.image_to_string(img)
            norm = " ".join(clean_message.split())
            if norm and norm in " ".join(str(text or "").split()):
                verified = True
        except Exception:
            verified = False

    if verified:
        _set_step("post_send_verify", "PASS", "ocr_matched")
        finish_operation(operation_id, "sent_verified", evidence)
        mark_contact_used("telegram", str(contact.get("name", recipient_name)), target_username)
        return outcome_success("Telegram mesajı gönderildi ve doğrulandı.", evidence, verified=True, confidence="HIGH")

    _set_step("post_send_verify", "UNVERIFIED", "ocr_no_match_or_not_available")
    finish_operation(operation_id, "sent_unverified", evidence)
    mark_contact_used("telegram", str(contact.get("name", recipient_name)), target_username)
    # IMPORTANT: Enter was already pressed in Telegram Desktop, so the message was most likely
    # sent. Do NOT fall back to WebDriver here — that would send the same message twice.
    return outcome_success(
        "Telegram'da mesaj yazılıp Enter'a basıldı, ancak gönderildiği ekrandan doğrulanamadı. Lütfen Telegram'da kontrol et.",
        evidence,
        verified=False,
        confidence="MEDIUM",
    )
