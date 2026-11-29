"""
Uygulama açma — Windows için os.startfile / start komutu ile çalışır.
"""

import os
import shutil
import subprocess
import time
import ctypes

from core.tool_outcome import outcome_failure, outcome_success

try:
    import psutil
    HAS_PSUTIL = True
except Exception:
    HAS_PSUTIL = False


APP_ALIASES = {
    "edge":              "msedge",
    "microsoft edge":    "msedge",
    "chrome":            "chrome",
    "google chrome":     "chrome",
    "firefox":           "firefox",
    "terminal":          "cmd",
    "cmd":               "cmd",
    "powershell":        "powershell",
    "explorer":          "explorer",
    "dosya gezgini":     "explorer",
    "file explorer":     "explorer",
    "spotify":           "Spotify",
    "vscode":            "code",
    "vs code":           "code",
    "code":              "code",
    "visual studio code": "code",
    "visual studio":     "code",   # konuşmada genelde VS Code kastediliyor
    "vs":                "code",
    "vc":                "code",
    "vsc":               "code",
    "kod editörü":       "code",
    "discord":           "Discord",
    "slack":             "Slack",
    "whatsapp":          "WhatsApp",
    "telegram":          "Telegram",
    "zoom":              "Zoom",
    "notepad":           "notepad",
    "notlar":            "notepad",
    "not defteri":       "notepad",
    "word":              "winword",
    "excel":             "excel",
    "powerpoint":        "powerpnt",
    "calculator":        "calc",
    "hesap makinesi":    "calc",
    "task manager":      "taskmgr",
    "görev yöneticisi":  "taskmgr",
    "settings":          "ms-settings:",
    "ayarlar":           "ms-settings:",
    "paint":             "mspaint",
    "wordpad":           "wordpad",
    "snipping tool":     "SnippingTool",
    "ekran alıntısı":    "SnippingTool",
    "photos":            "ms-photos:",
    "fotoğraflar":       "ms-photos:",
    "maps":              "bingmaps:",
    "haritalar":         "bingmaps:",
    "mail":              "outlookmail:",
    "calendar":          "outlookcal:",
    "takvim":            "outlookcal:",
    "store":             "ms-windows-store:",
    "mağaza":            "ms-windows-store:",
    "music":             "mswindowsmusic:",
    "müzik":             "mswindowsmusic:",
    "notion":            "Notion",
}

URI_SCHEMES = {
    "ms-settings:", "ms-photos:", "bingmaps:", "outlookmail:",
    "outlookcal:", "ms-windows-store:", "mswindowsmusic:",
}


WINDOW_HINTS = {
    "whatsapp": ["whatsapp"],
    "telegram": ["telegram"],
    "chrome": ["chrome"],
    "msedge": ["edge"],
    "firefox": ["firefox"],
    "spotify": ["spotify"],
    "code": ["visual studio code", "vscode"],
    "notepad": ["notepad"],
    "calc": ["calculator", "hesap makinesi"],
}


def _collect_window_titles() -> list[str]:
    user32 = ctypes.windll.user32
    titles: list[str] = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def enum_proc(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buffer = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buffer, length + 1)
        title = buffer.value.strip()
        if title:
            titles.append(title)
        return True

    try:
        user32.EnumWindows(enum_proc, 0)
    except Exception:
        return []
    return titles


def _verify_process_exists(executable_hint: str) -> bool:
    if not HAS_PSUTIL:
        return False
    needle = (executable_hint or "").lower().strip().replace(".exe", "")
    if not needle:
        return False
    try:
        for process in psutil.process_iter(attrs=["name"]):
            name = str((process.info or {}).get("name") or "").lower().replace(".exe", "")
            if needle in name or name in needle:
                return True
    except Exception:
        return False
    return False


def _verify_window_for_app(executable_hint: str, app_name: str) -> tuple[bool, str]:
    titles = _collect_window_titles()
    if not titles:
        return False, "window_titles_unavailable"

    hints = list(WINDOW_HINTS.get(executable_hint.lower(), []))
    hints.append((app_name or "").lower())
    hints.append((executable_hint or "").lower())

    for title in titles:
        lower = title.lower()
        if any(hint and hint in lower for hint in hints):
            return True, title
    return False, ""


def _start_menu_shortcut(app_name: str) -> str:
    """Find an installed app by its Start Menu shortcut (works for almost any installed program)."""
    import os
    from pathlib import Path
    needle = "".join(ch for ch in app_name.casefold() if ch.isalnum())
    if len(needle) < 3:
        return ""
    roots = [
        Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "Microsoft/Windows/Start Menu/Programs",
        Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs",
    ]
    best = ("", 0)
    for root in roots:
        if not root.is_dir():
            continue
        for lnk in root.rglob("*.lnk"):
            stem = "".join(ch for ch in lnk.stem.casefold() if ch.isalnum())
            if not stem or "uninstall" in stem or "kaldır" in lnk.stem.casefold():
                continue
            if stem == needle:
                score = 100
            elif stem.startswith(needle) or needle.startswith(stem):
                score = 60
            elif needle in stem:
                score = 40
            else:
                continue
            score -= len(stem) // 10  # prefer shorter, closer names
            if score > best[1]:
                best = (str(lnk), score)
    return best[0]


def _open_app_impl(app_name: str) -> dict:
    if not app_name:
        return outcome_failure("Uygulama adı belirtilmedi.", {"stage": "validate"}, result="Uygulama açılamadı.")

    normalized = app_name.lower().strip()
    resolved = APP_ALIASES.get(normalized, app_name)
    evidence = {
        "app_name": app_name,
        "resolved": resolved,
        "launch_method": "",
        "process_verified": False,
        "window_verified": False,
        "window_title": "",
    }

    # URI scheme (ms-settings: vb.)
    if any(resolved.startswith(scheme) for scheme in URI_SCHEMES):
        try:
            os.startfile(resolved)
            evidence["launch_method"] = "uri_startfile"
            time.sleep(0.9)
            window_ok, title = _verify_window_for_app(resolved, app_name)
            evidence["window_verified"] = window_ok
            evidence["window_title"] = title
            if window_ok:
                return outcome_success(f"{app_name} açıldı.", evidence, verified=True, confidence="HIGH")
            return outcome_success(
                f"{app_name} açma komutu çalıştı ancak pencere doğrulanamadı.",
                evidence,
                verified=False,
                confidence="MEDIUM",
            )
        except Exception as e:
            evidence["launch_method"] = "uri_startfile"
            return outcome_failure(f"'{app_name}' açılamadı: {e}", evidence, result=f"{app_name} açılamadı.")

    # PATH'teki executable
    exe_path = shutil.which(resolved)
    if exe_path:
        try:
            process = subprocess.Popen([exe_path], shell=False)
            evidence["launch_method"] = "which_popen"
            evidence["pid"] = int(process.pid)
            time.sleep(1.1)
            process_ok = _verify_process_exists(os.path.splitext(os.path.basename(exe_path))[0])
            window_ok, title = _verify_window_for_app(os.path.basename(exe_path), app_name)
            evidence["process_verified"] = process_ok
            evidence["window_verified"] = window_ok
            evidence["window_title"] = title
            if process_ok or window_ok:
                return outcome_success(f"{app_name} açıldı.", evidence, verified=True, confidence="HIGH")
            return outcome_success(
                f"{app_name} açma komutu çalıştı ancak süreç/pencere doğrulanamadı.",
                evidence,
                verified=False,
                confidence="MEDIUM",
            )
        except Exception as e:
            evidence["launch_method"] = "which_popen"
            return outcome_failure(f"'{app_name}' açılamadı: {e}", evidence, result=f"{app_name} açılamadı.")

    # Başlat menüsündeki kısayol (yüklü hemen her program için)
    lnk = _start_menu_shortcut(app_name) or (_start_menu_shortcut(resolved) if resolved != app_name else "")
    if lnk:
        try:
            os.startfile(lnk)
            evidence["launch_method"] = "start_menu_shortcut"
            evidence["shortcut"] = lnk
            time.sleep(1.2)
            stem = os.path.splitext(os.path.basename(lnk))[0]
            window_ok, title = _verify_window_for_app(stem, app_name)
            evidence["window_verified"] = window_ok
            evidence["window_title"] = title
            if window_ok:
                return outcome_success(f"{app_name} açıldı.", evidence, verified=True, confidence="HIGH")
            return outcome_success(
                f"{app_name} açma komutu çalıştı ancak pencere henüz doğrulanamadı.",
                evidence, verified=False, confidence="MEDIUM",
            )
        except Exception as e:
            evidence["shortcut_error"] = str(e)

    # start komutu (Windows shell'i aracılığıyla)
    try:
        result = subprocess.run(
            f'start "" "{resolved}"',
            shell=True,
            capture_output=True,
            text=True,
            timeout=10,
        )
        if result.returncode == 0:
            evidence["launch_method"] = "cmd_start"
            evidence["return_code"] = int(result.returncode)
            time.sleep(1.2)
            process_ok = _verify_process_exists(resolved)
            window_ok, title = _verify_window_for_app(resolved, app_name)
            evidence["process_verified"] = process_ok
            evidence["window_verified"] = window_ok
            evidence["window_title"] = title
            if process_ok or window_ok:
                return outcome_success(f"{app_name} açıldı.", evidence, verified=True, confidence="HIGH")
            return outcome_success(
                f"{app_name} açma komutu çalıştı ancak süreç/pencere doğrulanamadı.",
                evidence,
                verified=False,
                confidence="MEDIUM",
            )
    except Exception:
        pass

    # os.startfile son çare
    try:
        os.startfile(resolved)
        evidence["launch_method"] = "startfile_fallback"
        time.sleep(1.0)
        process_ok = _verify_process_exists(resolved)
        window_ok, title = _verify_window_for_app(resolved, app_name)
        evidence["process_verified"] = process_ok
        evidence["window_verified"] = window_ok
        evidence["window_title"] = title
        if process_ok or window_ok:
            return outcome_success(f"{app_name} açıldı.", evidence, verified=True, confidence="HIGH")
        return outcome_success(
            f"{app_name} açma komutu çalıştı ancak süreç/pencere doğrulanamadı.",
            evidence,
            verified=False,
            confidence="MEDIUM",
        )
    except Exception as e:
        return outcome_failure(
            f"'{app_name}' bulunamadı veya açılamadı: {e}",
            evidence,
            result=f"{app_name} açılamadı.",
        )


def open_app(app_name: str) -> dict:
    """Open an app, then check with ALEX's own eyes:
    - wait up to ~6 s for the app window (slow apps used to be reported as "not verified"),
    - look for a new error box (e.g. "Windows cannot find ...") and read its text.
    """
    try:
        from actions.screen_check import find_new_error_dialogs, snapshot_windows, wait_for_app_window
    except Exception:
        return _open_app_impl(app_name)

    before = snapshot_windows()
    res = _open_app_impl(app_name)
    if not isinstance(res, dict) or not app_name:
        return res
    ev = res.setdefault("evidence", {})

    if res.get("success") and not res.get("verified"):
        hint = str(ev.get("resolved") or app_name)
        found, title = wait_for_app_window(app_name, timeout=6.0)
        if not found and hint.lower() != app_name.lower():
            found, title = wait_for_app_window(hint, timeout=1.5)
        ev["window_wait_verified"] = found
        if found:
            ev["window_title"] = title
            res.update(verified=True, confidence="HIGH", result=f"{app_name} açıldı.")

    errors = find_new_error_dialogs(before, wait=0.3)
    if errors:
        ev["error_dialogs"] = errors
        first = errors[0]
        msg = (first.get("text") or first.get("title") or "").strip()
        res.update(
            success=False, verified=True, confidence="HIGH",
            result=f"{app_name} açılmaya çalışılırken bir hata penceresi çıktı.",
            error=f"Ekranda hata penceresi: {first.get('title', '')}: {msg}"[:400],
        )
    return res
