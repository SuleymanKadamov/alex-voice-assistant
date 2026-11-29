"""ALEX uzaktan kontrol — GERÇEK Telegram HESABI ile (bot değil).

Kullanıcının boş/yedek Telegram hesabı ALEX'in kimliği olur. Telefondan bu hesaba
yazdığında (ana hesabından) evdeki ALEX komutu yapar ve cevap yazar. ALEX ayrıca
bu hesaptan sahibine/haber verir.

  Telefon (ana hesap)  ->  ALEX'in hesabı (Telethon)  ->  Gemini + ALEX araçları
  Telefon  <-  sonuç / "onaylıyor musun? evet/hayır"  <-+

Güvenlik:
  * Sadece EŞLEŞMİŞ tek bir hesabı (sahibi) dinler. Eşleşme: ALEX açılınca 6 haneli
    kod yazar; sahibi ALEX'in hesabına "/eslestir KOD" yazar.
  * Riskli işlemler (mesaj gönderme, komut, dosya değiştirme/silme, pencere kapatma,
    webcam) sahibi "evet" yazmadan YAPILMAZ (kullanıcı hesabı buton gönderemez,
    bu yüzden onay yazı ile alınır).
  * api_id/api_hash ve oturum yalnızca config/api_keys.json içinde durur, loglanmaz.

NOT: Telegram, otomatik kullanılan gerçek hesapları kötüye kullanımda kısıtlayabilir.
Bu yüzden yedek hesap kullanılır ve kişilere mesaj onaya bağlıdır.
"""
from __future__ import annotations

import asyncio
import queue
import secrets
import threading
import time
import uuid
from typing import Any, Callable

from app_config import get_app_config_value, save_app_config

# Botla ortak beyin parçaları (kopya değil, tek kaynak):
from remote.telegram_remote import (
    HISTORY_LIMIT, MAX_TOOL_ROUNDS, PENDING_TTL_SEC, REMOTE_PROMPT_ADDON,
    describe_call, needs_confirmation,
)

_YES = {"evet", "e", "onay", "onayla", "tamam", "ok", "olur", "yes", "y"}
_NO = {"hayır", "hayir", "h", "iptal", "yok", "no", "n", "vazgeç", "vazgec"}


class TelegramUserRemote:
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

        self._api_id = str(get_app_config_value("telegram_api_id", "") or "").strip()
        self._api_hash = str(get_app_config_value("telegram_api_hash", "") or "").strip()
        self._session = str(get_app_config_value("telegram_user_session", "") or "").strip()
        self._owner = str(get_app_config_value("telegram_user_owner_id", "") or "").strip()
        self._model = str(get_app_config_value("remote_model", "gemini-2.5-flash") or "gemini-2.5-flash")

        self._pair_code = ""
        self._pair_fails = 0
        self._reply_voice = False   # gelen mesaj sesliyse cevabı da sesli ver
        self._history: list = []
        self._pending: dict[str, dict] = {}   # bekleyen onaylar
        self._await_confirm: str | None = None  # şu an onay beklenen pending id
        self._lock = threading.Lock()

        self._client = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._inbox: "queue.Queue[tuple[str,str]]" = queue.Queue()
        self._stop = threading.Event()
        self._net_thread: threading.Thread | None = None
        self._worker: threading.Thread | None = None

    @property
    def enabled(self) -> bool:
        return bool(self._api_id and self._api_hash and self._session)

    # ------------------------------------------------------------- transport
    def _send(self, chat_id: str, text: str) -> bool:
        """Sahibine/sohbete mesaj gönder (Telethon lodunda, thread-güvenli)."""
        if self._client is None or self._loop is None:
            return False
        try:
            fut = asyncio.run_coroutine_threadsafe(
                self._client.send_message(int(chat_id), text[:4000]), self._loop)
            fut.result(timeout=25)
            return True
        except Exception as exc:
            self._log(f"ERR: Telegram gönderilemedi: {type(exc).__name__}")
            return False

    # --------------------------------------------------------- sesli cevap
    def _ffmpeg_exe(self):
        import shutil
        exe = shutil.which("ffmpeg")
        if exe:
            return exe
        try:
            import imageio_ffmpeg
            return imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:
            return None

    def _gemini_tts_ogg(self, text: str):
        """ALEX'in KENDİ sesiyle (Charon) seslendir: Gemini TTS -> PCM -> ogg/opus.
        Masaüstündeki sesle AYNI. ffmpeg şart (PCM'i ogg'a çevirmek için)."""
        import os
        import subprocess
        import tempfile
        ff = self._ffmpeg_exe()
        if not ff:
            return None
        try:
            from google.genai import types
        except Exception:
            return None
        voice = str(get_app_config_value("voice", "Charon") or "Charon")
        client = self._gc()
        pcm = None
        for m in ("gemini-2.5-flash-preview-tts", "gemini-2.5-pro-preview-tts"):
            try:
                resp = client.models.generate_content(
                    model=m,
                    contents=text[:1500],
                    config=types.GenerateContentConfig(
                        response_modalities=["AUDIO"],
                        speech_config=types.SpeechConfig(
                            voice_config=types.VoiceConfig(
                                prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice)
                            )
                        ),
                    ),
                )
                part = resp.candidates[0].content.parts[0]
                pcm = getattr(getattr(part, "inline_data", None), "data", None)
                if pcm:
                    break
            except Exception:
                continue
        if not pcm:
            return None
        try:
            raw = tempfile.mktemp(suffix=".pcm")
            with open(raw, "wb") as f:
                f.write(pcm)
            ogg = tempfile.mktemp(suffix=".ogg")
            # Gemini TTS çıktısı: 24kHz, 16-bit, mono, little-endian PCM
            r = subprocess.run(
                [ff, "-y", "-f", "s16le", "-ar", "24000", "-ac", "1", "-i", raw,
                 "-c:a", "libopus", "-b:a", "48k", ogg],
                capture_output=True, timeout=30)
            try:
                os.remove(raw)
            except Exception:
                pass
            if r.returncode == 0 and os.path.exists(ogg):
                return ogg
        except Exception:
            pass
        return None

    def _tts_file(self, text: str):
        """Metni sese çevir. (dosya_yolu, voice_note_mu) döner; olmazsa (None, False)."""
        import os
        import subprocess
        import tempfile
        # 1) ÖNCE ALEX'in kendi sesi (Charon). Olmazsa gTTS'e düş.
        ogg = self._gemini_tts_ogg(text)
        if ogg:
            return ogg, True
        try:
            from gtts import gTTS
        except Exception:
            return None, False
        try:
            mp3 = tempfile.mktemp(suffix=".mp3")
            gTTS(text=text[:1500], lang="tr").save(mp3)
        except Exception:
            return None, False
        ff = self._ffmpeg_exe()
        if ff:
            try:
                ogg = tempfile.mktemp(suffix=".ogg")
                r = subprocess.run([ff, "-y", "-i", mp3, "-filter:a", "atempo=1.15",
                                    "-c:a", "libopus", "-b:a", "48k", ogg],
                                   capture_output=True, timeout=30)
                if r.returncode == 0 and os.path.exists(ogg):
                    try:
                        os.remove(mp3)
                    except Exception:
                        pass
                    return ogg, True
            except Exception:
                pass
        return mp3, False  # ffmpeg yok → mp3'ü normal ses dosyası olarak gönder

    def _send_voice(self, chat_id: str, text: str) -> bool:
        import os
        path, is_voice = self._tts_file(text)
        if not path:
            return False
        try:
            fut = asyncio.run_coroutine_threadsafe(
                self._client.send_file(int(chat_id), path, voice_note=is_voice), self._loop)
            fut.result(timeout=45)
            return True
        except Exception as exc:
            self._log(f"ERR: Sesli cevap gönderilemedi: {type(exc).__name__}")
            return False
        finally:
            try:
                os.remove(path)
            except Exception:
                pass

    def _reply(self, chat_id: str, text: str) -> bool:
        """ALEX'in ASIL cevabı. Gelen sesliyse sesli, değilse yazılı gönderir."""
        if text and self._reply_voice and self._send_voice(chat_id, text):
            return True
        return self._send(chat_id, text)

    def notify_owner(self, text: str) -> dict:
        if not self.enabled:
            return {"success": False, "verified": False, "confidence": "HIGH", "result": "",
                    "error": "Telegram hesabı kurulmamış.", "evidence": {}, "retry_count": 0}
        if not self._owner:
            return {"success": False, "verified": False, "confidence": "HIGH", "result": "",
                    "error": "Telegram hesabı henüz sahibiyle eşleşmedi.", "evidence": {}, "retry_count": 0}
        ok = self._send(self._owner, f"🤖 ALEX: {text}")
        return {"success": ok, "verified": ok, "confidence": "HIGH" if ok else "LOW",
                "result": "Sahibine Telegram'dan yazıldı." if ok else "",
                "error": "" if ok else "Telegram mesajı gönderilemedi.", "evidence": {}, "retry_count": 0}

    # ----------------------------------------------------------------- start
    def start(self) -> None:
        if not self.enabled or self._net_thread:
            return
        try:
            import telethon  # noqa: F401
        except Exception:
            self._log("ERR: 'telethon' kurulu değil; telefon bağlantısı kapalı. (pip install telethon)")
            return
        self._net_thread = threading.Thread(target=self._run_client, name="tg-user-net", daemon=True)
        self._net_thread.start()
        self._worker = threading.Thread(target=self._worker_loop, name="tg-user-worker", daemon=True)
        self._worker.start()

    def stop(self) -> None:
        self._stop.set()

    def _run_client(self) -> None:
        from telethon import TelegramClient, events
        from telethon.sessions import StringSession

        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._loop = loop
        client = TelegramClient(StringSession(self._session), int(self._api_id), self._api_hash)
        self._client = client

        async def _boot():
            await client.connect()
            if not await client.is_user_authorized():
                self._log("ERR: Telegram hesabı yetkisi geçersiz; TELEGRAM_HESAP_KUR.bat ile tekrar giriş yap.")
                return False
            me = await client.get_me()
            uname = getattr(me, "username", None) or getattr(me, "first_name", "")
            if not self._owner:
                self._pair_code = f"{secrets.randbelow(10**6):06d}"
                self._log(f"SYS: Telefon bağlantısı: ALEX'in hesabına ({uname}) ana hesabından şunu yaz →  /eslestir {self._pair_code}")
            else:
                self._log(f"SYS: Telefon bağlantısı açık (ALEX hesabı: {uname}).")
            return True

        @client.on(events.NewMessage(incoming=True))
        async def _on_msg(event):
            try:
                sender_id = str(event.sender_id or "")
                if not sender_id:
                    return
                msg = event.message
                is_voice = bool(msg and (getattr(msg, "voice", None) or getattr(msg, "audio", None)))
                if is_voice:
                    data = None
                    try:
                        data = await msg.download_media(file=bytes)
                    except Exception:
                        data = None
                    if data:
                        self._inbox.put({"sender": sender_id, "audio": data})
                        return
                text = (event.raw_text or "").strip()
                if text:
                    self._inbox.put({"sender": sender_id, "text": text})
            except Exception:
                pass

        try:
            ok = loop.run_until_complete(_boot())
            if not ok:
                return
            loop.run_until_complete(self._idle())
        except Exception as exc:
            self._log(f"ERR: Telegram hesabı bağlantısı: {type(exc).__name__}: {exc}")

    async def _idle(self):
        while not self._stop.is_set():
            await asyncio.sleep(1)

    # ------------------------------------------------------------- worker
    def _worker_loop(self) -> None:
        while not self._stop.is_set():
            try:
                item = self._inbox.get(timeout=1)
            except queue.Empty:
                continue
            try:
                sender_id = item.get("sender", "")
                if item.get("audio") is not None:
                    text = self._transcribe(item["audio"])
                    if not text:
                        self._send(sender_id, "Sesli mesajı anlayamadım, yazar mısın?")
                        continue
                    self._reply_voice = True   # sesli geldi → sesli cevap ver
                else:
                    text = item.get("text", "")
                    self._reply_voice = False  # yazılı geldi → yazılı cevap
                if sender_id and text:
                    self._handle(sender_id, text)
            except Exception as exc:
                self._log(f"ERR: Uzaktan komut hatası: {type(exc).__name__}: {exc}")

    def _handle(self, sender_id: str, text: str) -> None:
        # Eşleşme aşaması
        if not self._owner:
            parts = text.split()
            if len(parts) == 2 and parts[0].lower() in {"/eslestir", "/eşleştir", "/pair"} \
                    and self._pair_code and secrets.compare_digest(parts[1], self._pair_code):
                self._owner = sender_id
                save_app_config({"telegram_user_owner_id": sender_id})
                self._pair_code = ""
                self._send(sender_id, "✅ Eşleşme tamam. Artık ALEX'e buradan yazabilirsin.")
                self._log("SYS: Telefon bağlantısı sahibiyle eşleşti.")
            elif parts and parts[0].lower() in {"/eslestir", "/eşleştir", "/pair"}:
                self._pair_fails += 1
                if self._pair_fails >= 5:
                    self._pair_fails = 0
                    self._pair_code = f"{secrets.randbelow(10**6):06d}"
                    self._log(f"SYS: Çok fazla yanlış eşleştirme. Yeni kod: /eslestir {self._pair_code}")
            return

        if sender_id != self._owner:
            return  # sadece sahibi

        low = text.lower()
        if low in {"/start", "/yardim", "/yardım", "/help"}:
            self._send(sender_id, "Merhaba! Ne yapmamı istediğini normal cümlelerle yaz. "
                                  "Riskli işlerde 'evet/hayır' ile onay isterim. /sifirla: konuşmayı sıfırla.")
            return
        if low in {"/sifirla", "/sıfırla", "/reset"}:
            with self._lock:
                self._history = []
                self._await_confirm = None
                self._pending.clear()
            self._send(sender_id, "Konuşma sıfırlandı.")
            return

        # Bekleyen bir onay varsa: evet/hayır olarak değerlendir
        with self._lock:
            awaiting = self._await_confirm
        if awaiting:
            if low in _YES:
                self._resolve_confirm(sender_id, approve=True)
                return
            if low in _NO:
                self._resolve_confirm(sender_id, approve=False)
                return
            # başka bir şey yazdıysa: onayı iptal sayma, hatırlat
            self._send(sender_id, "Önce bekleyen işlem için 'evet' ya da 'hayır' yaz.")
            return

        reply = self._converse(sender_id, user_text=text)
        if reply:
            self._reply(sender_id, reply)

    def _resolve_confirm(self, chat_id: str, approve: bool) -> None:
        with self._lock:
            pid = self._await_confirm
            self._await_confirm = None
            pending = self._pending.pop(pid, None) if pid else None
        if not pending or time.time() - pending["ts"] > PENDING_TTL_SEC:
            self._send(chat_id, "Onay isteğinin süresi dolmuş.")
            return
        name, args = pending["name"], dict(pending["args"])
        if not approve:
            self._append_tool_result(name, {"success": False, "result": "Kullanıcı iptal etti.", "error": "cancelled"})
            self._send(chat_id, "❌ İptal edildi, hiçbir şey yapılmadı.")
            reply = self._converse(chat_id, user_text=None)
            if reply:
                self._reply(chat_id, reply)
            return
        args["confirm"] = True
        self._send(chat_id, "⏳ Onaylandı, yapıyorum...")
        result = self._run_tool(name, args)
        self._append_tool_result(name, result)
        reply = self._converse(chat_id, user_text=None)
        self._reply(chat_id, reply or self._short_result(result))

    # ---------------------------------------------------------- the brain
    def _gc(self):
        from google import genai
        # API sürümünü v1beta'ya sabitle: 'gemini-2.x-flash' modelleri generateContent
        # için burada mevcut. (Varsayılan bazen v1'e düşüp 404 veriyordu.)
        # Telefon beyni için AYRI anahtar varsa onu kullan (masaüstüyle kotayı
        # paylaşmasın); yoksa normal anahtara düş.
        key = (str(get_app_config_value("remote_gemini_api_key", "") or "").strip()
               or str(get_app_config_value("gemini_api_key", "") or ""))
        return genai.Client(
            api_key=key,
            http_options={"api_version": "v1beta", "timeout": 30000},
        )

    def _transcribe(self, audio_bytes: bytes, mime: str = "audio/ogg") -> str:
        """Telegram sesli mesajını (ogg/opus) Gemini ile metne çevir."""
        from google.genai import types
        client = self._gc()
        for m in self._model_candidates():
            try:
                resp = client.models.generate_content(
                    model=m,
                    contents=[
                        types.Part.from_bytes(data=audio_bytes, mime_type=mime),
                        types.Part(text="Bu ses kaydını birebir metne çevir. Sadece söyleneni yaz, "
                                        "yorum ekleme. Kayıt Türkçe olabilir."),
                    ],
                )
                txt = (getattr(resp, "text", "") or "").strip()
                if txt:
                    self._model = m
                    return txt
            except Exception:
                continue
        return ""

    def _model_candidates(self) -> list[str]:
        # Çalışan model adını bul: önce ayardaki, sonra bilinen yedekler.
        cands = [self._model, "gemini-2.5-flash", "gemini-2.0-flash",
                 "gemini-flash-latest"]
        seen, out = set(), []
        for m in cands:
            m = (m or "").strip()
            if m and m not in seen:
                seen.add(m)
                out.append(m)
        return out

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
            while self._history and self._history[0].parts and self._history[0].parts[0].function_response:
                self._history.pop(0)

        config = types.GenerateContentConfig(
            system_instruction=self._build_system_prompt() + "\n" + REMOTE_PROMPT_ADDON,
            tools=[{"function_declarations": self._tools}],
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        )
        client = self._gc()
        for _round in range(MAX_TOOL_ROUNDS):
            with self._lock:
                contents = list(self._history)
            resp, first_err = None, None
            for m in self._model_candidates():
                try:
                    resp = client.models.generate_content(model=m, contents=contents, config=config)
                    self._model = m           # işe yarayan modeli hatırla
                    break
                except Exception as exc:
                    if first_err is None:
                        first_err = (m, exc)   # ASIL (ilk) hatayı sakla
                    continue
            if resp is None:
                m0, e0 = first_err if first_err else ("?", None)
                es = str(e0 or "")
                low = es.lower()
                if "resource_exhausted" in low or "429" in es or "quota" in low or "rate" in low:
                    return ("Günlük Gemini kullanım sınırına takıldım (kota doldu). Biraz bekleyip "
                            "tekrar dene; ya da daha yüksek kotalı bir API anahtarı bağlayalım.")
                detail = f"{m0} -> {type(e0).__name__}: {es[:160]}" if e0 else "bilinmeyen"
                return f"Gemini hatası: {detail}"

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
                        self._await_confirm = pid
                    self._send(chat_id, "🔐 Onay gerekiyor:\n" + describe_call(name, args)
                               + "\n\nOnaylıyor musun? 'evet' / 'hayır' yaz.")
                    waiting = True
                    continue
                result = self._run_tool(name, args)
                self._append_tool_result(name, result)
            if waiting:
                return ""  # 'evet'/'hayır' bekleniyor
        return "Çok fazla adım gerekti, işlemi yarıda bıraktım."


_instance: "TelegramUserRemote | None" = None


def set_instance(inst: "TelegramUserRemote") -> None:
    global _instance
    _instance = inst


def get_instance() -> "TelegramUserRemote | None":
    return _instance
