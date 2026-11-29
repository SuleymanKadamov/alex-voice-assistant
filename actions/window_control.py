"""Windows window/application control helpers.

Provides listing windows, finding by title/app hint, focus/bring-to-front,
minimize, maximize/restore, and safe close (WM_CLOSE).

Non-destructive by default; ambiguous targets return candidate lists.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
from typing import List, Dict, Any, Tuple
import time
from core.tool_outcome import outcome_success, outcome_failure

try:
    import psutil
    HAS_PSUTIL = True
except Exception:
    HAS_PSUTIL = False

user32 = ctypes.windll.user32


def _enum_windows() -> List[Tuple[int, str]]:
    titles: List[Tuple[int, str]] = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    def _cb(hwnd, lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length == 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value.strip()
        if title:
            titles.append((hwnd, title))
        return True

    user32.EnumWindows(_cb, 0)
    return titles


def list_windows() -> Dict[str, Any]:
    items = []
    for hwnd, title in _enum_windows():
        pid = _get_window_pid(hwnd)
        items.append({"hwnd": int(hwnd), "title": title, "pid": pid, "process_name": _get_process_name(pid)})
    return outcome_success("Listed windows", {"windows": items}, verified=True)


# Spoken app names -> process executable (lowercase, without .exe).
# Kept small on purpose: anything not listed still matches by process name or title.
_APP_PROCESS_ALIASES = {
    "chrome": "chrome", "google chrome": "chrome", "krom": "chrome",
    "edge": "msedge", "microsoft edge": "msedge",
    "firefox": "firefox",
    "vs code": "code", "vscode": "code", "visual studio code": "code", "code": "code", "visual studio": "code", "vs": "code", "vc": "code",
    "not defteri": "notepad", "notepad": "notepad",
    "spotify": "spotify",
    "telegram": "telegram",
    "whatsapp": "whatsapp",
    "dosya gezgini": "explorer", "explorer": "explorer",
    "discord": "discord",
    "word": "winword", "excel": "excel", "powerpoint": "powerpnt",
}


def _proc_stem(name: str) -> str:
    n = (name or "").lower().strip()
    return n[:-4] if n.endswith(".exe") else n


def _find_windows_by_hint(hint: str) -> List[Tuple[int, str]]:
    """Find windows for a spoken app/window hint.

    Process-name matches win over title matches. This matters because a title
    search for "chrome" also hits e.g. a VS Code window editing chrome_control.py.
    """
    hint_l = (hint or "").lower().strip()
    if not hint_l:
        return []
    target_proc = _APP_PROCESS_ALIASES.get(hint_l, hint_l.replace(" ", ""))
    by_proc: List[Tuple[int, str]] = []
    by_title: List[Tuple[int, str]] = []
    for hwnd, title in _enum_windows():
        if title == "Program Manager":  # the desktop itself; closing it opens the shutdown dialog
            continue
        proc = _proc_stem(_get_process_name(_get_window_pid(hwnd)))
        if proc and (proc == target_proc or (len(target_proc) >= 4 and target_proc in proc)):
            by_proc.append((hwnd, title))
        elif hint_l in title.lower():
            by_title.append((hwnd, title))
    return by_proc if by_proc else by_title


def find_windows_by_process(process_stems) -> List[Tuple[int, str]]:
    """Visible top-level windows whose process name (without .exe) is in process_stems."""
    wanted = {_proc_stem(p) for p in process_stems}
    out: List[Tuple[int, str]] = []
    for hwnd, title in _enum_windows():
        if _proc_stem(_get_process_name(_get_window_pid(hwnd))) in wanted:
            out.append((hwnd, title))
    return out


def focus_window_verified(hwnd: int) -> bool:
    """Restore + bring to front, then check it really is the foreground window."""
    try:
        h = wintypes.HWND(int(hwnd))
        if user32.IsIconic(h):
            user32.ShowWindow(h, 9)  # SW_RESTORE
        # Windows blocks SetForegroundWindow from background processes unless
        # a key event happened; a harmless ALT tap lifts that restriction.
        user32.keybd_event(0x12, 0, 0, 0)
        user32.keybd_event(0x12, 0, 2, 0)
        user32.SetForegroundWindow(h)
        for _ in range(10):
            if int(user32.GetForegroundWindow() or 0) == int(hwnd):
                return True
            time.sleep(0.1)
    except Exception:
        return False
    return False


def _window_exists(hwnd: int) -> bool:
    try:
        return bool(user32.IsWindow(wintypes.HWND(int(hwnd))))
    except Exception:
        return False


def _get_window_pid(hwnd: int) -> int:
    try:
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(wintypes.HWND(int(hwnd)), ctypes.byref(pid))
        return int(pid.value)
    except Exception:
        return 0


def _get_process_name(pid: int) -> str:
    if not pid or not HAS_PSUTIL:
        return ""
    try:
        return str(psutil.Process(int(pid)).name())
    except Exception:
        return ""


def _get_window_title(hwnd: int) -> str:
    try:
        length = user32.GetWindowTextLengthW(wintypes.HWND(int(hwnd)))
        if length <= 0:
            return ""
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(wintypes.HWND(int(hwnd)), buf, length + 1)
        return (buf.value or "").strip()
    except Exception:
        return ""


def focus_window(hwnd: int) -> Dict[str, Any]:
    if focus_window_verified(hwnd):
        return outcome_success("Brought to foreground", {"hwnd": int(hwnd)}, verified=True)
    return outcome_failure("Focus requested but window is not in foreground", {"hwnd": int(hwnd)}, result="UNVERIFIED", verified=False)


def show_window(hwnd: int, cmd_show: int) -> Dict[str, Any]:
    try:
        user32.ShowWindow(wintypes.HWND(hwnd), cmd_show)
        return outcome_success("ShowWindow executed", {"hwnd": int(hwnd), "cmd": int(cmd_show)}, verified=True)
    except Exception as e:
        return outcome_failure(f"ShowWindow failed: {e}", {"hwnd": int(hwnd)})


def minimize_window(hwnd: int) -> Dict[str, Any]:
    # SW_MINIMIZE = 6
    return show_window(hwnd, 6)


def maximize_window(hwnd: int) -> Dict[str, Any]:
    # SW_MAXIMIZE = 3
    return show_window(hwnd, 3)


def restore_window(hwnd: int) -> Dict[str, Any]:
    # SW_RESTORE = 9
    return show_window(hwnd, 9)


def close_window(hwnd: int) -> Dict[str, Any]:
    try:
        WM_CLOSE = 0x0010
        h = wintypes.HWND(hwnd)
        user32.PostMessageW(h, WM_CLOSE, 0, 0)
        destroyed = False
        hidden = False
        for _ in range(30):  # up to ~3 s; browsers can be slow to close
            if not _window_exists(hwnd):
                destroyed = True
                break
            if not user32.IsWindowVisible(h):
                # Telegram / WhatsApp / Discord do not exit on close: they hide
                # the window and keep running in the system tray.
                hidden = True
                break
            time.sleep(0.1)
        evidence = {
            "hwnd": int(hwnd),
            "close_posted": True,
            "window_gone": bool(destroyed or hidden),
            "hidden_to_tray": bool(hidden),
        }
        if destroyed:
            return outcome_success("Window closed", evidence, verified=True)
        if hidden:
            return outcome_success(
                "Window closed (app may keep running in the system tray / background)",
                evidence, verified=True,
            )
        return outcome_failure("Close requested but window still present (maybe a save dialog is open)", evidence, result="CLOSE_UNVERIFIED", verified=False)
    except Exception as e:
        return outcome_failure(f"Close failed: {e}", {"hwnd": int(hwnd)})


def _act_on_hwnd(hwnd: int, action: str, confirm: bool = False) -> Dict[str, Any]:
    if not _window_exists(hwnd):
        return outcome_failure("Window handle not found", {"window_handle": int(hwnd)}, result="NO_MATCH")

    title = _get_window_title(hwnd)
    base = {
        "requested_action": action,
        "window_handle": int(hwnd),
        "resolved_window_title": title,
        "process_name": _get_process_name(_get_window_pid(hwnd)),
        "pid": _get_window_pid(hwnd),
    }

    if action == "focus":
        r = focus_window(hwnd)
    elif action == "minimize":
        r = minimize_window(hwnd)
    elif action == "maximize":
        r = maximize_window(hwnd)
    elif action == "restore":
        r = restore_window(hwnd)
    elif action == "close":
        if not confirm:
            return outcome_failure(
                "Close requires confirmation. Tell the user which window will close, ask yes/no, "
                "then call window_control again with confirm=true.",
                {**base, "requires_confirmation": True},
                result="REQUIRES_CONFIRMATION",
                verified=True,
            )
        r = close_window(hwnd)
    else:
        return outcome_failure("Unknown action", {**base, "action": action})

    ev = dict((r or {}).get("evidence") or {})
    ev.update(base)
    if isinstance(r, dict):
        r["evidence"] = ev
    return r


def find_and_act(hint: str, action: str, confirm: bool = False) -> Dict[str, Any]:
    # If hint is a numeric window handle, route directly to handle-based actions.
    try:
        maybe_hwnd = int(str(hint).strip())
    except Exception:
        maybe_hwnd = None
    if maybe_hwnd is not None:
        return _act_on_hwnd(maybe_hwnd, action, confirm=confirm)

    candidates = _find_windows_by_hint(hint)
    if not candidates:
        return outcome_failure("No matching windows", {"hint": hint}, result="NO_MATCH")

    items = []
    for h, t in candidates:
        pid = _get_window_pid(h)
        items.append({"hwnd": int(h), "title": t, "process_name": _get_process_name(pid)})
    procs = {_proc_stem(i["process_name"]) for i in items}
    same_app = len(procs) == 1 and "" not in procs

    if len(candidates) > 1 and not same_app:
        return outcome_failure(
            "Multiple different apps match; ask the user which window (give titles).",
            {"hint": hint, "candidates": items},
            result="AMBIGUOUS",
        )

    if len(candidates) > 1 and action == "close":
        # "Chrome'u kapat" = close the app, i.e. all of its windows.
        if not confirm:
            return outcome_failure(
                "Close requires confirmation. Tell the user which app/windows will close, ask yes/no, "
                "then call window_control again with confirm=true.",
                {"hint": hint, "windows": items, "requires_confirmation": True},
                result="REQUIRES_CONFIRMATION",
                verified=True,
            )
        results = [close_window(i["hwnd"]) for i in items]
        closed = [i for i, r in zip(items, results) if r.get("success")]
        still = [i for i, r in zip(items, results) if not r.get("success")]
        ev = {"hint": hint, "closed": closed, "still_open": still}
        if not still:
            return outcome_success(f"{len(closed)} window(s) closed", ev, verified=True)
        if closed:
            return outcome_failure("Some windows did not close (maybe a save dialog is open)", ev, result="PARTIAL", verified=True)
        return outcome_failure("Close requested but windows still present", ev, result="CLOSE_UNVERIFIED", verified=False)

    # Single window, or several windows of the same app for focus/min/max: use the topmost (Z-order first).
    hwnd = candidates[0][0]
    return _act_on_hwnd(hwnd, action, confirm=confirm)
