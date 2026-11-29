"""ALEX'in "kendi gözüyle kontrol" yardımcıları.

1) wait_for_app_window  : Uygulama açılınca penceresi gelene kadar birkaç saniye bekler
                          (eskiden 1 saniye bakıp "doğrulanamadı" diyordu; VS Code,
                          Spotify gibi uygulamalar 2-5 saniyede açılıyor).
2) find_new_error_dialogs: İşlemden sonra yeni açılan hata/uyarı pencerelerini bulur ve
                          içindeki yazıyı okur ("Windows ... bulamıyor" gibi).
3) verify_screen        : Ekranın görüntüsünü alıp Gemini'ye "ekranda X görünüyor mu?"
                          diye sorar; evet/hayır ve kısa sebep döner.
"""
from __future__ import annotations

import ctypes
import time
from ctypes import wintypes
from typing import Any

from core.tool_outcome import outcome_failure, outcome_success

user32 = ctypes.windll.user32

# Standard Windows dialog box class (MessageBox, "file not found", etc.)
_DIALOG_CLASS = "#32770"
_ERROR_WORDS = (
    "hata", "error", "uyarı", "warning", "bulunamadı", "bulamıyor", "cannot find",
    "can't find", "not found", "başarısız", "failed", "yanıt vermiyor", "not responding",
    "erişim engellendi", "access is denied", "geçersiz", "invalid",
)


def _class_name(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(256)
    try:
        user32.GetClassNameW(wintypes.HWND(hwnd), buf, 256)
    except Exception:
        return ""
    return buf.value


def _window_text(hwnd: int) -> str:
    try:
        n = user32.GetWindowTextLengthW(wintypes.HWND(hwnd))
        if n <= 0:
            return ""
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(wintypes.HWND(hwnd), buf, n + 1)
        return buf.value.strip()
    except Exception:
        return ""


def _child_texts(hwnd: int, limit: int = 12) -> list[str]:
    """Texts of a dialog's child controls (the message itself lives in a Static control)."""
    texts: list[str] = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    def _cb(child, _lparam):
        if len(texts) >= limit:
            return False
        t = _window_text(child)
        if t and t not in texts and _class_name(child) in {"Static", "DirectUIHWND", "Edit"}:
            texts.append(t)
        return True

    try:
        user32.EnumChildWindows(wintypes.HWND(hwnd), _cb, 0)
    except Exception:
        pass
    return texts


def snapshot_windows() -> set[int]:
    """Handles of all visible top-level windows right now."""
    from actions.window_control import _enum_windows
    try:
        return {int(h) for h, _t in _enum_windows()}
    except Exception:
        return set()


def find_new_error_dialogs(before: set[int], wait: float = 0.0) -> list[dict[str, Any]]:
    """Windows that appeared after `before` and look like an error / warning box."""
    from actions.window_control import _enum_windows, _get_process_name, _get_window_pid
    if wait:
        time.sleep(wait)
    found: list[dict[str, Any]] = []
    try:
        current = _enum_windows()
    except Exception:
        return found
    for hwnd, title in current:
        if int(hwnd) in before:
            continue
        cls = _class_name(hwnd)
        body = _child_texts(hwnd) if cls == _DIALOG_CLASS else []
        blob = (title + " " + " ".join(body)).casefold()
        # Only boxes that actually talk about an error (a plain "Save as" dialog is not one).
        if any(w in blob for w in _ERROR_WORDS):
            found.append({
                "hwnd": int(hwnd),
                "title": title,
                "text": " ".join(body)[:400],
                "process_name": _get_process_name(_get_window_pid(hwnd)),
            })
    return found


def wait_for_app_window(app_hint: str, timeout: float = 6.0, step: float = 0.4) -> tuple[bool, str]:
    """Poll until a window of the app (matched by process name, then title) is visible."""
    from actions.window_control import _find_windows_by_hint
    deadline = time.time() + timeout
    while True:
        try:
            wins = _find_windows_by_hint(app_hint)
        except Exception:
            wins = []
        if wins:
            return True, wins[0][1]
        if time.time() >= deadline:
            return False, ""
        time.sleep(step)


def verify_screen(expectation: str) -> dict:
    """Take a screenshot of the active window and ask Gemini if `expectation` is visible."""
    expectation = str(expectation or "").strip()
    if not expectation:
        return outcome_failure("Neyin kontrol edileceği belirtilmedi.", {})
    try:
        from actions import screen_vision as sv
    except Exception as exc:
        return outcome_failure(f"Ekran analizi modülü yüklenemedi: {exc}", {})
    if not getattr(sv, "HAS_MSS", True):
        return outcome_failure("Ekran görüntüsü için 'mss' kurulu değil.", {}, result="BLOCKED")

    ok, path_or_err, title = sv._capture_active_window()
    if not ok:
        return outcome_failure(f"Ekran görüntüsü alınamadı: {path_or_err}", {})
    from pathlib import Path
    image_path = Path(path_or_err)
    question = (
        "Bu bir doğrulama sorusu. Ekran görüntüsüne bakarak SADECE şu biçimde cevap ver:\n"
        "EVET - <kısa sebep>  veya  HAYIR - <kısa sebep>\n"
        "Bir hata mesajı görüyorsan sebebe onun yazısını ekle.\n"
        f"Soru: Ekranda şu durum görünüyor mu? \"{expectation}\""
    )
    try:
        answer = sv._analyze_with_gemini(question, image_path, title, raw_prompt=True)
    except Exception as exc:
        return outcome_failure(f"Ekran analizi yapılamadı: {type(exc).__name__}", {"window_title": title})
    finally:
        try:
            image_path.unlink(missing_ok=True)
        except Exception:
            pass
    text = (answer or "").strip()
    head = text[:40].casefold()
    first = "evet" if ("evet" in head or head.startswith("yes")) else ("hayır" if ("hayır" in head or "hayir" in head or head.startswith("no")) else "")
    evidence = {"expectation": expectation, "window_title": title, "vision_answer": text[:500]}
    if first in {"evet", "yes"}:
        return outcome_success(f"Ekranda doğrulandı: {text}", evidence, verified=True, confidence="HIGH")
    if first in {"hayır", "hayir", "no"}:
        return outcome_failure(f"Ekranda görünmüyor: {text}", evidence, result="NOT_VISIBLE", verified=True)
    return outcome_success(f"Ekran analizi net değil: {text}", evidence, verified=False, confidence="LOW")
