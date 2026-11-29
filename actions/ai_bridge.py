"""ALEX — Başka yapay zekâlara köprü (Claude / ChatGPT / Gemini).

Kullanıcı 'Claude'a şunu sor', 'ChatGPT'ye yaz', 'Gemini'ye sor' dediğinde ALEX
ilgili sitenin sohbet kutusunu açar, mesajı yazar, gönderir ve (mümkünse) cevabı
okuyup sesli söyler.

Giriş (login) bir kerelik: ALEX kendi ayrı tarayıcı profilini kullanır
(.selenium_ai_profile). İlk seferinde o pencerede siteye bir kez giriş yaparsın;
sonraki seferlerde oturum hatırlanır.

Not: Bu siteler arayüzlerini sık değiştirir; gönderme çoğunlukla çalışır, cevabı
okuma 'elimden geleni yaparım' seviyesindedir. Okuyamazsa ALEX dürüstçe söyler.
"""
from __future__ import annotations

import os
import threading
import time
from typing import Optional

from core.tool_outcome import outcome_failure, outcome_success

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
_PROFILE_DIR = os.path.join(_ROOT, ".selenium_ai_profile")

# Desteklenen asistanlar + takma adlar
_ALIASES = {
    "claude": "claude", "clod": "claude", "klod": "claude", "anthropic": "claude",
    "chatgpt": "chatgpt", "gpt": "chatgpt", "chat gpt": "chatgpt", "openai": "chatgpt",
    "gemini": "gemini", "cemini": "gemini", "bard": "gemini", "google": "gemini",
}

_SITES = {
    "claude": {
        "label": "Claude",
        "url": "https://claude.ai/new",
        # Giriş kutusu (contenteditable ProseMirror) ve cevap blokları
        "input": ['div[contenteditable="true"]', 'div.ProseMirror'],
        "reply": ['div.font-claude-message', 'div[data-testid="assistant-message"]', 'div.prose'],
    },
    "chatgpt": {
        "label": "ChatGPT",
        "url": "https://chatgpt.com/",
        "input": ['div[contenteditable="true"]#prompt-textarea', 'div[contenteditable="true"]', 'textarea#prompt-textarea', 'textarea'],
        "reply": ['[data-message-author-role="assistant"]', 'div.markdown'],
    },
    "gemini": {
        "label": "Gemini",
        "url": "https://gemini.google.com/app",
        "input": ['div.ql-editor[contenteditable="true"]', 'rich-textarea div[contenteditable="true"]', 'div[contenteditable="true"]'],
        "reply": ['message-content', 'div.model-response-text', 'div.markdown'],
    },
}

_LOCK = threading.Lock()
_driver = None  # tekil tarayıcı; çağrılar arasında yeniden kullanılır


def _normalize(assistant: str) -> Optional[str]:
    a = str(assistant or "").strip().lower()
    return _ALIASES.get(a) or (a if a in _SITES else None)


def _driver_alive(drv) -> bool:
    if drv is None:
        return False
    try:
        _ = drv.current_url
        return True
    except Exception:
        return False


def _get_driver():
    """ALEX'in kendi AI profiliyle görünür bir Chrome başlatır / mevcut olanı döndürür."""
    global _driver
    if _driver_alive(_driver):
        return _driver, ""
    try:
        from selenium import webdriver
        from selenium.webdriver.chrome.service import Service as ChromeService
        from webdriver_manager.chrome import ChromeDriverManager
    except Exception as e:
        return None, f"selenium_yok:{e}"
    try:
        os.makedirs(_PROFILE_DIR, exist_ok=True)
        opts = webdriver.ChromeOptions()
        opts.add_argument(f"--user-data-dir={_PROFILE_DIR}")
        opts.add_argument("--profile-directory=Default")
        opts.add_argument("--start-maximized")
        opts.add_experimental_option("excludeSwitches", ["enable-automation"])
        opts.add_experimental_option("useAutomationExtension", False)
        service = ChromeService(ChromeDriverManager().install())
        drv = webdriver.Chrome(service=service, options=opts)
        drv.set_page_load_timeout(30)
        _driver = drv
        return drv, ""
    except Exception as e:
        return None, f"chrome_baslatilamadi:{e}"


def _find_input(drv, selectors):
    from selenium.webdriver.common.by import By
    for sel in selectors:
        try:
            els = drv.find_elements(By.CSS_SELECTOR, sel)
            for el in els:
                if el.is_displayed() and el.is_enabled():
                    return el
        except Exception:
            continue
    return None


def _open_conversation(drv, name: str) -> bool:
    """Kenar çubuğundaki/son sohbetlerdeki adı geçen sohbeti açar (best-effort)."""
    from selenium.webdriver.common.by import By
    target = (name or "").strip().lower()
    if not target:
        return False
    import time
    time.sleep(1.5)
    # Sohbet listesi çoğu sitede <a> linkleri; metni eşleşeni tıkla.
    candidates = []
    for sel in ('nav a', 'a[href*="/chat"]', 'a[href*="/c/"]', 'a[href*="/app/"]',
                '[role="listitem"]', 'div[role="button"]'):
        try:
            candidates.extend(drv.find_elements(By.CSS_SELECTOR, sel))
        except Exception:
            continue
    best = None
    for el in candidates:
        try:
            txt = (el.text or "").strip().lower()
            if not txt:
                continue
            if target in txt:
                best = el
                break
        except Exception:
            continue
    if best is None:
        return False
    try:
        best.click()
        time.sleep(2.0)
        return True
    except Exception:
        try:
            drv.execute_script("arguments[0].click();", best)
            time.sleep(2.0)
            return True
        except Exception:
            return False


def _latest_reply_text(drv, selectors) -> str:
    from selenium.webdriver.common.by import By
    for sel in selectors:
        try:
            els = drv.find_elements(By.CSS_SELECTOR, sel)
            if els:
                txt = (els[-1].text or "").strip()
                if txt:
                    return txt
        except Exception:
            continue
    return ""


def ask_ai(assistant: str, message: str, read_reply: bool = True, conversation: str = "") -> dict:
    """Bir AI asistanına mesaj gönder (ve mümkünse cevabı oku).

    conversation verilirse yeni sohbet yerine o addaki MEVCUT sohbeti açmayı dener
    (ör. 'Fısıltı' sohbetini aç). Bulamazsa dürüstçe söyler ve yeni sohbette devam eder.
    """
    key = _normalize(assistant)
    if not key:
        return outcome_failure(
            f"'{assistant}' tanımadığım bir asistan. Claude, ChatGPT veya Gemini diyebilirsin.",
            {"assistant": assistant},
        )
    msg = str(message or "").strip()
    if not msg:
        return outcome_failure("Gönderilecek mesaj boş.", {"assistant": key})

    site = _SITES[key]
    label = site["label"]
    want_convo = str(conversation or "").strip()

    with _LOCK:
        drv, err = _get_driver()
        if drv is None:
            return outcome_failure(
                f"{label} için tarayıcı başlatılamadı ({err}). Chrome kurulu olmalı.",
                {"assistant": key, "reason": err},
            )
        try:
            from selenium.webdriver.common.by import By  # noqa: F401
            from selenium.webdriver.common.keys import Keys

            # Siteyi aç (zaten o sitedeyse yeniden yüklemeye gerek yok)
            try:
                cur = drv.current_url or ""
            except Exception:
                cur = ""
            host = site["url"].split("/")[2]
            if host not in cur:
                drv.get(site["url"])
                time.sleep(3.0)

            # İstenirse mevcut (adı geçen) sohbeti aç
            convo_note = ""
            if want_convo:
                convo_note = "opened" if _open_conversation(drv, want_convo) else "not_found"

            # Giriş kutusunu bul (yoksa muhtemelen giriş yapılmamış)
            box = None
            for _ in range(3):
                box = _find_input(drv, site["input"])
                if box:
                    break
                time.sleep(1.5)
            if not box:
                return outcome_failure(
                    f"{label} sohbet kutusu bulunamadı — büyük ihtimalle giriş yapman gerekiyor. "
                    f"Açtığım pencerede {label}'a bir kez giriş yap, sonra tekrar söyle.",
                    {"assistant": key, "reason": "no_input_or_login"},
                )

            # Mevcut cevap sayısını (gönderimden önce) kaydet
            before_reply = _latest_reply_text(drv, site["reply"]) if read_reply else ""

            # Mesajı yaz ve gönder
            try:
                box.click()
            except Exception:
                pass
            box.send_keys(msg)
            time.sleep(0.4)
            box.send_keys(Keys.ENTER)

            if not read_reply:
                return outcome_success(
                    f"{label}'a mesajı gönderdim: \"{msg[:60]}\"",
                    {"assistant": key, "sent": True}, verified=True,
                )

            # Cevabı bekle: metin büyümeyi bırakana kadar (streaming bitişi) ~30sn
            reply = ""
            stable = 0
            deadline = time.time() + 30
            while time.time() < deadline:
                time.sleep(1.5)
                now = _latest_reply_text(drv, site["reply"])
                if now and now != before_reply:
                    if now == reply:
                        stable += 1
                        if stable >= 2:  # ~3sn değişmedi → bitti say
                            break
                    else:
                        stable = 0
                        reply = now
            convo_prefix = ""
            if want_convo and convo_note == "not_found":
                convo_prefix = f"('{want_convo}' sohbetini bulamadım, yeni sohbete yazdım.) "
            if reply and reply != before_reply:
                return outcome_success(
                    f"{convo_prefix}{label} cevapladı.",
                    {"assistant": key, "sent": True, "conversation": convo_note, "reply": reply[:2000]},
                    verified=True,
                )
            return outcome_success(
                f"{convo_prefix}{label}'a mesajı gönderdim ama cevabını okuyamadım (arayüz değişmiş olabilir). "
                f"Açtığım pencereden cevabı görebilirsin.",
                {"assistant": key, "sent": True, "conversation": convo_note, "reply": ""}, verified=True,
            )
        except Exception as e:
            # Pencere kapanmış olabilir → sürücüyü sıfırla ki sonraki çağrı yeniden açsın.
            global _driver
            try:
                if not _driver_alive(drv):
                    _driver = None
            except Exception:
                _driver = None
            return outcome_failure(
                f"{label}'a gönderirken bir sorun oldu: {type(e).__name__}. Tekrar dener misin?",
                {"assistant": key, "error": str(e)[:160]},
            )
