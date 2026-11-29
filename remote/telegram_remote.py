"""ALEX uzaktan kontrol — Telegram botu.

Akış:
  Telefon (Telegram)  ->  bot  ->  bu modül  ->  Gemini (yazılı)  ->  ALEX araçları
                                                     |
  Telefon  <-  sonuç / "Onayla - İptal" butonları  <-+

Güvenlik:
  * Bot sadece eşleşmiş TEK bir Telegram hesabını (sahibi) dinler.
    Eşleşme: ALEX açılınca ekrana 6 haneli bir kod yazar; sahibi bota
    "/eslestir KOD" yazar. Başkasından gelen mesajlar yok sayılır.
  * Riskli işlemler (mesaj gönderme, pencere kapatma, komut çalıştırma,
    dosya değiştirme, silme, webcam) sahibi butona basmadan YAPILMAZ.
  * Token sadece config/api_keys.json içinde durur (git'e girmez), loglanmaz.
"""
from __future__ import annotations

import json
import secrets
import threading
import time
import uuid
from typing import Any, Callable

import requests

from app_config import get_app_config_value, save_app_config

API = "https://api.telegram.org/bot{token}/{method}"
MAX_TOOL_ROUNDS = 6
HISTORY_LIMIT = 24
PENDING_TTL_SEC = 15 * 60

REMOTE_PROMPT_ADDON = """
[UZAKTAN MOD]
Kullanıcı şu an bilgisayarın başında değil; sana Telegram'dan YAZIYOR.
- Cevaplarını kısa, yazılı ve Türkçe ver (sesli konuşma yok).
- Araçları normal şekilde kullan. Riskli işlemler için sistem kullanıcıdan
  otomatik olarak buton ile onay alır; sen ayrıca "onaylıyor musun" diye sorma.
- Bir işlem yapıldıysa sonucu ve doğrulanıp doğrulanmadığını dürüstçe yaz.
"""

# Tool calls that must be approved by the owner with a button.
def needs_confirmation(name: str, args: dict) -> bool:
    if name in {"send_telegram_message", "send_whatsapp_message"}:
        return bool(args.get("send_now", False))
    if name == "window_control":
        return str(args.get("action", "")).lower() == "close"
    return name in {
        "shell_run", "run_code", "update_file", "delete_calendar_event",
        "delete_memory", "toggle_webcam",
    }


def describe_call(name: str, args: dict) -> str:
    a = args or {}
    if name == "send_telegram_message":
        who = a.get("recipient_name") or a.get("username") or a.get("phone_number") or "?"
        return f"Telegram'dan {who} kişisine şu mesaj gönderilecek:\n«{a.get('message', '')}»"
    if name == "send_whatsapp_message":
        who = a.get("recipient_name") or a.get("phone_number") or "?"
        return f"WhatsApp'tan {who} kişisine şu mesaj gönderilecek:\n«{a.get('message', '')}»"
    if name == "window_control":
        return f"{a.get('hint', '?')} penceresi kapatılacak."
    if name == "shell_run":
        return f"Bilgisayarda şu komut çalıştırılacak:\n{a.get('command', a)}"
    if name == "toggle_webcam":
        return "Webcam açılacak/kapatılacak."
    short = json.dumps(a, ensure_ascii=False)[:300]
    return f"{name} işlemi yapılacak:\n{short}"


class TelegramRemote:
    def __init__(
        self,
        execute_tool: Callable[[str, dict], dict],
        build_system_prompt: Callable[[], str],
        tool_declarations: list,
        log: Callable[[str], None] = print,
    ):
        self._execute_tool = execute_tool
        self._build_system_prompt = build_system_prompt
        self._tools = tool_declarations
        self._log = log
        self._token = str(get_app_config_value("telegram_bot_token", "") or "").strip()
        self._owner = str(get_app_config_value("telegram_owner_chat_id", "") or "").strip()
        self._model = str(get_app_config_value("remote_model", "gemini-2.5-flash") or "gemini-2.5-flash")
        self._pair_code = ""
        self._pair_fails = 0
        self._offset = 0
        self._history: list = []
        self._pending: dict[str, dict] = {}
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    # ---------------------------------------------------------------- basics
    @property
    def enabled(self) -> bool:
        return bool(self._token)

    def _api(self, method: str, http_timeout: float = 15, **params) -> dict:
        url = API.format(token=self._token, method=method)
        try:
            r = requests.post(url, json=params, timeout=http_timeout)
            return r.json() if r.content else {}
        except Exception as exc:
            # Never include the URL: it contains the token.
            return {"ok": False, "description": type(exc).__name__}

    def send(self, chat_id: str, text: str, buttons: list | None = None) -> bool:
        payload: dict[str, Any] = {"chat_id": chat_id, "text": text[:4000]}
        if buttons:
            payload["reply_markup"] = {"inline_keyboard": [buttons]}
        res = self._api("sendMessage", **payload)
        return bool(res.get("ok"))

    def notify_owner(self, text: str) -> dict:
        """Used by the notify_owner tool: ALEX writes to the owner on Telegram."""
        if not self.enabled:
            return {"success": False, "verified": False, "confidence": "HIGH", "result": "",
                    "error": "Telegram botu kurulmamış (token yok).", "evidence": {}, "retry_count": 0}
        if not self._owner:
            return {"success": False, "verified": False, "confidence": "HIGH", "result": "",
                    "error": "Telegram botu henüz sahibiyle eşleşmedi.", "evidence": {}, "retry_count": 0}
        ok = self.send(self._owner, f"🤖 ALEX: {text}")
        return {"success": ok, "verified": ok, "confidence": "HIGH" if ok else "LOW",
                "result": "Sahibine Telegram'dan mesaj gönderildi." if ok else "",
                "error": "" if ok else "Telegram mesajı gönderilemedi.", "evidence": {}, "retry_count": 0}

    # ----------------------------------------------------------------- start
    def start(self) -> None:
        if not self.enabled or self._thread:
            return
        me = self._api("getMe")
        if not me.get("ok"):
            self._log("ERR: Telegram bot token geçersiz veya internet yok; uzaktan kontrol kapalı.")
            return
        bot_name = (me.get("result") or {}).get("username", "")
        if not self._owner:
            self._pair_code = f"{secrets.randbelow(10**6):06d}"
            self._log(f"SYS: Uzaktan kontrol: Telegram'da @{bot_name} botuna şunu yaz →  /eslestir {self._pair_code}")
        else:
            self._log(f"SYS: Uzaktan kontrol açık (@{bot_name}).")
        self._thread = threading.Thread(target=self._poll_loop, name="telegram-remote", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    # ------------------------------------------------------------ poll loop
    def _poll_loop(self) -> None:
        # Skip messages that piled up while ALEX was off.
        old = self._api("getUpdates", http_timeout=10, offset=-1)
        for u in old.get("result", []) or []:
            self._offset = max(self._offset, int(u.get("update_id", 0)) + 1)
        while not self._stop.is_set():
            res = self._api("getUpdates", http_timeout=40, offset=self._offset, timeout=30)
            if not res.get("ok"):
                time.sleep(5)
                continue
            for upd in res.get("result", []) or []:
                self._offset = max(self._offset, int(upd.get("update_id", 0)) + 1)
                try:
                    self._handle_update(upd)
                except Exception as exc:
                    self._log(f"ERR: Uzaktan komut hatası: {type(exc).__name__}: {exc}")

    def _handle_update(self, upd: dict) -> None:
        if "callback_query" in upd:
            self._handle_button(upd["callback_query"])
            return
        msg = upd.get("message") or {}
        chat_id = str((msg.get("chat") or {}).get("id", ""))
        text = str(msg.get("text") or "").strip()
        if not chat_id or not text:
            return

        if not self._owner:
            parts = text.split()
            if len(parts) == 2 and parts[0].lower() in {"/eslestir", "/eşleştir", "/pair"} and self._pair_code \
                    and secrets.compare_digest(parts[1], self._pair_code):
                self._owner = chat_id
                save_app_config({"telegram_owner_chat_id": chat_id})
                self._pair_code = ""
                self.send(chat_id, "✅ Eşleşme tamam. Artık ALEX'e buradan yazabilirsin.")
                self._log("SYS: Telegram uzaktan kontrol sahibinle eşleşti.")
            elif parts and parts[0].lower() in {"/eslestir", "/eşleştir", "/pair"}:
                self._pair_fails += 1
                if self._pair_fails >= 5:  # brute-force protection: new code
                    self._pair_fails = 0
                    self._pair_code = f"{secrets.randbelow(10**6):06d}"
                    self._log(f"SYS: Çok fazla yanlış eşleştirme denemesi. Yeni kod: /eslestir {self._pair_code}")
            return  # ignore everyone else silently

        if chat_id != self._owner:
            return  # not the owner -> ignore

        if text.lower() in {"/start", "/yardim", "/yardım", "/help"}:
            self.send(chat_id, "Merhaba! Bana normal cümlelerle ne yapmamı istediğini yaz. "
                               "Riskli işlerde önce onayını isterim. /sifirla: konuşmayı sıfırla.")
            return
        if text.lower() in {"/sifirla", "/sıfırla", "/reset"}:
            with self._lock:
                self._history = []
            self.send(chat_id, "Konuşma sıfırlandı.")
            return

        self._api("sendChatAction", chat_id=chat_id, action="typing")
        reply = self._converse(chat_id, user_text=text)
        if reply:
            self.send(chat_id, reply)

    # ------------------------------------------------------------- buttons
    def _handle_button(self, cq: dict) -> None:
        chat_id = str(((cq.get("message") or {}).get("chat") or {}).get("id", ""))
        data = str(cq.get("data") or "")
        self._api("answerCallbackQuery", callback_query_id=cq.get("id"))
        if chat_id != self._owner or ":" not in data:
            return
        verb, pid = data.split(":", 1)
        with self._lock:
            pending = self._pending.pop(pid, None)
        if not pending or time.time() - pending["ts"] > PENDING_TTL_SEC:
            self.send(chat_id, "Bu onay isteğinin süresi dolmuş veya zaten işlendi.")
            return
        name, args = pending["name"], dict(pending["args"])
        if verb != "ok":
            self._append_tool_result(name, {"success": False, "result": "Kullanıcı iptal etti.", "error": "cancelled"})
            self.send(chat_id, "❌ İptal edildi, hiçbir şey yapılmadı.")
            return
        # Owner approved: let the tool skip its own confirmation step.
        args["confirm"] = True
        self.send(chat_id, "⏳ Onaylandı, yapıyorum...")
        result = self._run_tool(name, args)
        self._append_tool_result(name, result)
        reply = self._converse(chat_id, user_text=None)
        self.send(chat_id, reply or self._short_result(result))

    # ---------------------------------------------------------- the brain
    def _client(self):
        from google import genai
        return genai.Client(api_key=str(get_app_config_value("gemini_api_key", "") or ""))

    def _append_tool_result(self, name: str, result: Any) -> None:
        from google.genai import types
        part = types.Part.from_function_response(name=name, response={"result": result})
        with self._lock:
            self._history.append(types.Content(role="user", parts=[part]))

    def _run_tool(self, name: str, args: dict) -> Any:
        try:
            return self._execute_tool(name, args)
        except Exception as exc:
            return {"success": False, "error": f"{type(exc).__name__}: {exc}"}

    @staticmethod
    def _short_result(result: Any) -> str:
        if isinstance(result, dict):
            return str(result.get("result") or result.get("error") or "İşlem tamamlandı.")
        return str(result or "İşlem tamamlandı.")

    def _converse(self, chat_id: str, user_text: str | None) -> str:
        from google.genai import types

        with self._lock:
            if user_text:
                self._history.append(types.Content(role="user", parts=[types.Part(text=user_text)]))
            self._history = self._history[-HISTORY_LIMIT:]
            # history must not start with a function response
            while self._history and self._history[0].parts and self._history[0].parts[0].function_response:
                self._history.pop(0)

        config = types.GenerateContentConfig(
            system_instruction=self._build_system_prompt() + "\n" + REMOTE_PROMPT_ADDON,
            tools=[{"function_declarations": self._tools}],
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        )
        client = self._client()
        for _round in range(MAX_TOOL_ROUNDS):
            try:
                with self._lock:
                    contents = list(self._history)
                resp = client.models.generate_content(model=self._model, contents=contents, config=config)
            except Exception as exc:
                return f"Gemini'ye ulaşılamadı: {type(exc).__name__}"

            cand = (resp.candidates or [None])[0]
            content = getattr(cand, "content", None)
            if content is None or not content.parts:
                return "Bir cevap üretemedim."
            with self._lock:
                self._history.append(content)

            calls = [p.function_call for p in content.parts if p.function_call]
            if not calls:
                return "".join(p.text or "" for p in content.parts).strip()

            waiting = False
            for fc in calls:
                name, args = fc.name, dict(fc.args or {})
                if waiting:
                    self._append_tool_result(name, {"success": False, "result": "Önceki işlemin onayı bekleniyor; bu adım yapılmadı."})
                    continue
                if needs_confirmation(name, args):
                    pid = uuid.uuid4().hex[:10]
                    with self._lock:
                        self._pending[pid] = {"name": name, "args": args, "ts": time.time()}
                    self.send(
                        chat_id,
                        "🔐 Onay gerekiyor:\n" + describe_call(name, args),
                        buttons=[{"text": "✅ Onayla", "callback_data": f"ok:{pid}"},
                                 {"text": "❌ İptal", "callback_data": f"no:{pid}"}],
                    )
                    waiting = True
                    continue
                result = self._run_tool(name, args)
                self._append_tool_result(name, result)
            if waiting:
                return ""  # wait for the button
        return "Çok fazla adım gerekti, işlemi yarıda bıraktım."


_instance: TelegramRemote | None = None


def set_instance(inst: TelegramRemote) -> None:
    global _instance
    _instance = inst


def get_instance() -> TelegramRemote | None:
    return _instance
