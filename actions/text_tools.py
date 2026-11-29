"""ALEX — Pano (clipboard) araçları: çeviri / düzeltme / yeniden yazma için.

Mantık: ALEX panodaki yazıyı OKUR (get_clipboard), kendi aklıyla çevirir/düzeltir,
sonra sonucu panoya GERİ KOYAR (set_clipboard). Kullanıcı Ctrl+V ile yapıştırır.
Böylece ayrı bir yapay zekâ çağrısına / ekstra kotaya gerek kalmaz.
"""
from __future__ import annotations

import subprocess

from core.tool_outcome import outcome_failure, outcome_success

_MAX = 6000  # çok uzun panoyu kırp (bağlamı şişirmesin)


def _read_clipboard() -> tuple[bool, str]:
    try:
        import pyperclip
        return True, (pyperclip.paste() or "")
    except Exception:
        pass
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command", "Get-Clipboard -Raw"],
                           capture_output=True, text=True, timeout=10)
        if r.returncode == 0:
            return True, (r.stdout or "").rstrip("\r\n")
    except Exception:
        pass
    return False, ""


def _write_clipboard(text: str) -> bool:
    try:
        import pyperclip
        pyperclip.copy(text)
        # doğrula
        try:
            return (pyperclip.paste() or "") == text
        except Exception:
            return True
    except Exception:
        pass
    try:
        # PowerShell yedeği (stdin ile — özel karakter sorunları olmasın)
        r = subprocess.run(["powershell", "-NoProfile", "-Command", "$input | Set-Clipboard"],
                           input=text, capture_output=True, text=True, timeout=10)
        return r.returncode == 0
    except Exception:
        return False


def get_clipboard() -> dict:
    """Panodaki metni okur ve ALEX'e verir (çeviri/düzeltme için)."""
    ok, text = _read_clipboard()
    if not ok:
        return outcome_failure("Panoyu okuyamadım.", {})
    text = text or ""
    if not text.strip():
        return outcome_failure("Pano boş görünüyor — önce bir yazı kopyala (Ctrl+C).", {"empty": True})
    clipped = text[:_MAX]
    return outcome_success(
        "Panodaki metni aldım.",
        {"clipboard_text": clipped, "length": len(text), "truncated": len(text) > _MAX},
        verified=True,
    )


def set_clipboard(text: str) -> dict:
    """Verilen metni panoya koyar (kullanıcı Ctrl+V ile yapıştırır)."""
    text = text if isinstance(text, str) else str(text or "")
    if not text.strip():
        return outcome_failure("Panoya koyacak metin boş.", {})
    if _write_clipboard(text):
        preview = text[:60] + ("..." if len(text) > 60 else "")
        return outcome_success(
            f"Panoya koydum, Ctrl+V ile yapıştırabilirsin. («{preview}»)",
            {"length": len(text)}, verified=True,
        )
    return outcome_failure("Panoya koyamadım.", {})
