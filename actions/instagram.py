"""ALEX — Instagram hesapları (iki ayrı hesap, iki ayrı tarayıcı profili).

Kullanıcının iki Instagram hesabı var:
  - "normal / kendi" hesabı  → genel hesap (@sul1w77)
  - "priv / özel / gizli"    → özel hesap

Her hesap AYRI bir tarayıcı profilinde açılır; böylece her profil kendi oturumunu
hatırlar ve ALEX'in parola girmesine HİÇ gerek kalmaz. İlk seferde her profilde
ilgili hesaba bir kez giriş yaparsın; sonrası otomatik.

'kendi/normal instagram' denince normal profil, 'priv/özel/gizli instagram'
denince özel profil açılır.
"""
from __future__ import annotations

import os
import threading

from core.tool_outcome import outcome_failure, outcome_success

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)

_ACCOUNTS = {
    "main": {
        "label": "normal hesabın (@sul1w77)",
        "handle": "sul1w77",
        "profile": os.path.join(_ROOT, ".selenium_ig_main"),
        "url": "https://www.instagram.com/",
    },
    "private": {
        "label": "özel (priv) hesabın",
        "handle": "",  # gizli — profil üzerinden açılır
        "profile": os.path.join(_ROOT, ".selenium_ig_priv"),
        "url": "https://www.instagram.com/",
    },
}

# Hangi kelime hangi hesaba gider
_ALIASES = {
    "main": "main", "normal": "main", "kendi": "main", "genel": "main",
    "public": "main", "sul1w77": "main", "birinci": "main",
    "private": "private", "priv": "private", "özel": "private", "ozel": "private",
    "gizli": "private", "ikinci": "private", "secret": "private",
}

_LOCK = threading.Lock()
_drivers: dict[str, object] = {}


def _normalize(which: str) -> str:
    w = str(which or "").strip().lower()
    return _ALIASES.get(w, "main" if not w else _ALIASES.get(w, "main"))


def _alive(drv) -> bool:
    if drv is None:
        return False
    try:
        _ = drv.current_url
        return True
    except Exception:
        return False


def _launch(profile_dir: str, url: str):
    from selenium import webdriver
    from selenium.webdriver.chrome.service import Service as ChromeService
    from webdriver_manager.chrome import ChromeDriverManager

    os.makedirs(profile_dir, exist_ok=True)
    opts = webdriver.ChromeOptions()
    opts.add_argument(f"--user-data-dir={profile_dir}")
    opts.add_argument("--profile-directory=Default")
    opts.add_argument("--start-maximized")
    opts.add_experimental_option("excludeSwitches", ["enable-automation"])
    opts.add_experimental_option("useAutomationExtension", False)
    service = ChromeService(ChromeDriverManager().install())
    drv = webdriver.Chrome(service=service, options=opts)
    drv.set_page_load_timeout(30)
    drv.get(url)
    return drv


def _is_logged_in(drv) -> bool:
    """Instagram'da giriş yapılmış mı? (profil/ana sayfa işaretleri)"""
    try:
        import time
        time.sleep(2.0)
        src = drv.page_source.lower()
        # Giriş sayfasında 'log in' / 'phone number, username' olur.
        if "password" in src and ("log in" in src or "giriş yap" in src):
            return False
        return True
    except Exception:
        return True


def open_instagram(account: str = "main") -> dict:
    """İstenen Instagram hesabını kendi profilinde açar."""
    key = _normalize(account)
    acc = _ACCOUNTS[key]
    with _LOCK:
        drv = _drivers.get(key)
        if not _alive(drv):
            try:
                drv = _launch(acc["profile"], acc["url"])
                _drivers[key] = drv
            except Exception as e:
                return outcome_failure(
                    f"Instagram ({acc['label']}) açılamadı: {type(e).__name__}. Chrome kurulu olmalı.",
                    {"account": key, "error": str(e)[:160]},
                )
        else:
            try:
                drv.get(acc["url"])
            except Exception:
                pass

        logged_in = _is_logged_in(drv)
        if not logged_in:
            return outcome_success(
                f"{acc['label'].capitalize()} için Instagram'ı açtım ama giriş yapılmamış. "
                f"Bu pencerede bir kez giriş yap; bir daha sormam.",
                {"account": key, "logged_in": False}, verified=True,
            )
        return outcome_success(
            f"Instagram {acc['label']} açıldı.",
            {"account": key, "logged_in": True}, verified=True,
        )
