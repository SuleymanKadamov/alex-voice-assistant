"""
Medya oynatma — Windows için YouTube, Spotify URI scheme.
Apple Music desteği Windows'ta bulunmamaktadır.
"""

from __future__ import annotations

import subprocess
import urllib.parse
import webbrowser

from actions.browser import browser_control

try:
    import pyperclip
    HAS_PYPERCLIP = True
except ImportError:
    HAS_PYPERCLIP = False


def _copy_to_clipboard(text: str) -> tuple[bool, str]:
    if HAS_PYPERCLIP:
        try:
            pyperclip.copy(text)
            return True, "ok"
        except Exception as exc:
            return False, f"Panoya kopyalanamadı: {exc}"
    # PowerShell fallback
    try:
        subprocess.run(
            ["powershell", "-Command", f"Set-Clipboard -Value '{text.replace(chr(39), chr(96))}'"],
            check=True, timeout=5,
        )
        return True, "ok"
    except Exception as exc:
        return False, f"Panoya kopyalanamadı: {exc}"


def _spotify_installed() -> bool:
    """Spotify registers the spotify: URL protocol (desktop and Store versions)."""
    try:
        import winreg
        for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_CLASSES_ROOT):
            try:
                key_path = r"Software\Classes\spotify" if root == winreg.HKEY_CURRENT_USER else "spotify"
                with winreg.OpenKey(root, key_path):
                    return True
            except OSError:
                continue
    except Exception:
        pass
    return False


def _play_youtube(query: str) -> str:
    try:
        from actions.window_control import _enum_windows
        before = {t for _h, t in _enum_windows() if "youtube" in t.lower()}
    except Exception:
        before = set()
    msg = browser_control("play_youtube", query=query)
    # Check with our own eyes: the browser title becomes "<video> - YouTube" once the page is open.
    try:
        from actions.window_control import _enum_windows
        import time
        deadline = time.time() + 8.0
        while time.time() < deadline:
            for _hwnd, title in _enum_windows():
                if "youtube" in title.lower() and title not in before:
                    return f"{msg} (Ekranda doğrulandı: {title[:80]})"
            time.sleep(0.5)
        return f"{msg} (YouTube penceresi 8 saniyede görünmedi; açılıp açılmadığını doğrulayamadım.)"
    except Exception:
        return msg


def _media_play_key() -> None:
    """Send the global Play/Pause media key so a loaded Spotify context starts."""
    try:
        import ctypes
        VK_MEDIA_PLAY_PAUSE = 0xB3
        ctypes.windll.user32.keybd_event(VK_MEDIA_PLAY_PAUSE, 0, 0, 0)
        ctypes.windll.user32.keybd_event(VK_MEDIA_PLAY_PAUSE, 0, 2, 0)
    except Exception:
        pass


def _spotify_is_playing() -> bool:
    """Spotify Desktop penceresi çalarken başlık 'Sanatçı - Şarkı' olur; duraklıyken 'Spotify Premium'/'Spotify'."""
    try:
        from actions.window_control import find_windows_by_process
        for _hwnd, title in find_windows_by_process(["spotify"]):
            t = (title or "").strip()
            if t and " - " in t and t.lower() not in {"spotify free", "spotify premium"}:
                return True
    except Exception:
        pass
    return False


def _open_spotify_search(query: str) -> bool:
    """Spotify masaüstü uygulamasında aramayı açar (elle çalmak için)."""
    encoded_query = urllib.parse.quote(query.strip())
    search_url = f"spotify:search:{encoded_query}"
    try:
        subprocess.run(["start", "", search_url], shell=True, timeout=10)
        return True
    except Exception:
        return False


def _play_spotify(query: str, autoplay: bool = True) -> str:
    import time

    # 1) EN GÜVENİLİR YOL: Spotify Web API kuruluysa şarkıyı gerçekten çal.
    try:
        from actions import spotify_api
        if spotify_api.is_configured():
            r = spotify_api.search_and_play(query)
            if isinstance(r, dict) and r.get("success"):
                return r.get("result") or f"Spotify'da çalıyor: {query}"
            # API var ama çalamadı (Premium yok / cihaz yok vb.) → dürüst mesaj,
            # ayrıca aramayı açalım ki kullanıcı elle çalabilsin.
            err = (r or {}).get("error", "") if isinstance(r, dict) else ""
            reason = ((r or {}).get("evidence", {}) or {}).get("reason", "") if isinstance(r, dict) else ""
            if reason not in {"no_device", "device_not_found"}:
                _open_spotify_search(query)
            return err or f"Spotify'da '{query}' çalınamadı."
    except Exception:
        pass  # API yolunda beklenmedik hata → aşağıdaki eski davranışa düş.

    # 2) KURULUM YOK: aramayı aç + çalmayı dürt (garanti değil, dürüstçe söyle).
    if not _open_spotify_search(query):
        return "Spotify açılamadı."
    if not autoplay:
        return f"Spotify'da '{query}' araması açıldı."
    time.sleep(2.8)
    _media_play_key()
    time.sleep(1.2)
    if _spotify_is_playing():
        return f"Spotify'da çalmaya başladı: {query}."
    return (f"Spotify'da '{query}' açıldı ama otomatik çalamadım — belirli bir şarkıyı adıyla "
            "çalmak için bir kerelik Spotify bağlantısı (Premium) kurmamız gerekiyor. "
            "Şimdilik şarkıya tıklayıp çalabilir ya da 'YouTube'dan aç' diyebilirsin.")


def play_media(query: str, provider: str = "auto", autoplay: bool = True) -> str:
    if not query or not query.strip():
        return "Çalınacak içerik belirtilmedi."

    normalized_provider = (provider or "auto").strip().lower()
    if normalized_provider in {"yt", "youtube music"}:
        normalized_provider = "youtube"
    elif normalized_provider in {"apple music", "music", "apple_music"}:
        # Apple Music Windows'ta yok, YouTube'a yönlendir
        return _play_youtube(query)

    if normalized_provider == "spotify":
        if not _spotify_installed():
            return "Spotify bu bilgisayarda kurulu görünmüyor. İstersen YouTube'dan açabilirim."
        return _play_spotify(query, autoplay=autoplay)
    if normalized_provider == "youtube":
        return _play_youtube(query)

    # auto: Spotify kuruluysa Spotify, değilse YouTube.
    # (Eskiden Spotify yokken bile "Spotify'da açıldı" diyordu.)
    if _spotify_installed():
        result = _play_spotify(query, autoplay=autoplay)
        if "açılamadı" not in result:
            return result
    return _play_youtube(query)
