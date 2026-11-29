#!/usr/bin/env python3
"""
ALEX Windows — Gercek zamanli sesli yardimci cekirdegi
Windows ortamina uyarlanmis calisma akisi
macOS surumunden tam ozellik paritesiyle portlanmistir.
"""

import asyncio
import datetime
import threading
import traceback
import os
import time
import re
import json
from pathlib import Path

import pyaudio  # type: ignore[reportMissingModuleSource]
from google import genai  # type: ignore[reportMissingImports]
from google.genai import types  # type: ignore[reportMissingImports]

from app_config import get_app_config_value, save_app_config
from ui import JarvisUI
from memory.memory_manager import load_memory, update_memory, delete_memory, format_memory_for_prompt
from actions.open_app import open_app
from actions.sys_info  import sys_info
from actions.calendar import get_calendar_events, add_calendar_event, delete_calendar_event
from actions.reminders import get_reminders, add_reminder, complete_reminder, pop_due_reminders
from actions.browser   import browser_control
from actions.shell     import shell_run
from actions.whatsapp  import send_whatsapp_message, save_whatsapp_contact, find_whatsapp_contact
from actions.telegram  import send_telegram_message, save_telegram_contact, find_telegram_contact
from actions.media     import play_media
from actions.ai_bridge  import ask_ai
from actions.instagram  import open_instagram
from actions.text_tools import get_clipboard, set_clipboard
from actions.briefing   import morning_brief, set_brief_time
from actions.study      import add_exam, list_exams, remove_exam
from actions.currency   import convert_currency
from actions.media_control import control_media
from actions.weather   import get_weather_summary
from actions.screen_vision import analyze_screen
from actions.youtube_stats import get_youtube_channel_report
from actions.desktop import save_text_to_location
from core.tool_outcome import is_tool_outcome, outcome_user_text
from actions.window_control import list_windows, find_and_act
from actions.volume_control import get_system_volume, set_system_volume, mute_system, unmute_system, increase_system_volume, decrease_system_volume, toggle_mute_system
from actions.chrome_control import discover_profiles, discover_profiles_internal, open_chrome_profile, chrome_search, set_preferred_profile, get_preferred_profile, set_preferred_research_profile, get_preferred_profile_for_context, configure_default_profiles_by_email, clear_preferred_profile
from actions.research import web_research

try:
    from wakeup_listener import WakeGestureListener
except Exception:  # pyaudio yoksa veya mikrofon erisimi yoksa uygulama yine acilsin
    WakeGestureListener = None

# ── Paths ───────────────────────────────────────────────────────────────────
BASE_DIR        = Path(__file__).resolve().parent
PROMPT_PATH     = BASE_DIR / "core" / "prompt.txt"


# ── WebcamStreamer ──────────────────────────────────────────────────────────
class WebcamStreamer:
    """
    Webcam'dan sürekli kare çeker ve en güncel JPEG'i bellekte tutar.
    Queue yerine tek bir 'latest frame' yaklaşımı — eski kare birikimi olmaz.
    """

    JPEG_QUALITY = 72
    MAX_DIM      = 640
    WARMUP       = 6

    def __init__(self):
        self._latest: bytes | None = None
        self._lock   = threading.Lock()
        self._active = False
        self._thread: threading.Thread | None = None

    @property
    def is_active(self) -> bool:
        return self._active

    def get_latest_frame(self) -> bytes | None:
        """Thread-safe, her zaman en güncel kareyi döner."""
        with self._lock:
            return self._latest

    def start(self) -> str:
        with self._lock:
            if self._active:
                return "already_active"
            self._active = True
            self._latest = None
        t = threading.Thread(target=self._run, daemon=True)
        self._thread = t
        t.start()
        return "ok"

    def stop(self):
        with self._lock:
            self._active = False
            self._latest = None

    def _run(self):
        try:
            import cv2
        except ImportError:
            print("[Webcam] opencv-python yüklü değil.")
            with self._lock:
                self._active = False
            return

        cap = cv2.VideoCapture(0)
        if not cap.isOpened():
            print("[Webcam] Kamera açılamadı.")
            with self._lock:
                self._active = False
            return

        # Isınma — sensörün otomatik pozlaması oturuncaya kadar bekle
        for _ in range(self.WARMUP):
            cap.read()

        enc_params = [cv2.IMWRITE_JPEG_QUALITY, self.JPEG_QUALITY]

        try:
            while True:
                with self._lock:
                    if not self._active:
                        break

                ret, frame = cap.read()
                if not ret:
                    break

                h, w = frame.shape[:2]
                if max(h, w) > self.MAX_DIM:
                    s = self.MAX_DIM / max(h, w)
                    frame = cv2.resize(frame, (int(w * s), int(h * s)))

                frame = cv2.flip(frame, 1)  # yatay ayna — hem UI hem AI tutarlı
                ok, buf = cv2.imencode(".jpg", frame, enc_params)
                if ok:
                    with self._lock:
                        self._latest = buf.tobytes()

                # ~33 FPS yakala → 24 FPS UI her zaman taze kare bulur
                time.sleep(0.03)
        finally:
            cap.release()
            with self._lock:
                self._active = False
                self._latest = None
            print("[Webcam] Kamera serbest bırakıldı.")


CONTROL_TOKEN_RE = re.compile(r"<ctrl\d+>", re.IGNORECASE)

# ── Model ───────────────────────────────────────────────────────────────────
LIVE_MODEL = "models/gemini-2.5-flash-native-audio-latest"

# ── Audio ───────────────────────────────────────────────────────────────────
FORMAT           = pyaudio.paInt16
CHANNELS         = 1
SEND_SAMPLE_RATE = 16000
RECV_SAMPLE_RATE = 24000
CHUNK_SIZE       = 1024
pya              = pyaudio.PyAudio()

# ── Tool tanımları — paylaşılan modülden ────────────────────────────────────
from tool_defs import TOOL_DECLARATIONS
# Optional agent helpers (import safely)
try:
    from agents.file_tools import create_file as agent_create_file, read_file as agent_read_file, update_file as agent_update_file, apply_patch as agent_apply_patch
    from agents.terminal_executor import run_command as agent_run_command
    from agents.vscode_helper import open_in_editor as agent_open_in_editor
    from agents.coding_agent import CodingAgent
except Exception:
    agent_create_file = agent_read_file = agent_update_file = agent_apply_patch = None
    agent_run_command = None
    agent_open_in_editor = None
    CodingAgent = None
try:
    from agents.run_project import run_project as agent_run_project
except Exception:
    agent_run_project = None


def get_api_key() -> str:
    return str(get_app_config_value("gemini_api_key", "") or "")


def load_system_prompt() -> str:
    try:
        return PROMPT_PATH.read_text(encoding="utf-8")
    except Exception:
        return (
            "Sen ALEX'sin — Windows'ta çalışan kişisel AI asistanı. "
            "Türkçe konuş. Kısa ve net yanıtlar ver. "
            "Araçları kullanarak görevleri tamamla, asla taklit etme."
        )


class JarvisLive:
    def __init__(self, ui: JarvisUI):
        self.ui             = ui
        self.session        = None
        self.audio_in_queue = None
        self.out_queue      = None
        self._loop          = None
        self._is_speaking   = False
        self._speaking_lock = threading.Lock()
        self._speaking_idle_ticks = 0        # konuşuyor işaretli ama ses gelmiyorsa say
        self._session_resume_handle = None   # uzun oturum: GoAway sonrası sorunsuz devam
        self._music_proc    = None
        self._webcam_streamer = WebcamStreamer()
        self._last_user_text = ""
        self._pending_operation: dict | None = None
        self._last_pending_result = ""
        self._pending_timeout_sec = 180
        self._routing_log_path = BASE_DIR / "logs" / "live_tool_routing.jsonl"
        self._no_tool_retry_counts: dict[str, int] = {}

        self.ui.on_text_command  = self._on_text_command
        self.ui.on_pause_toggle  = self._on_pause_toggle
        self.ui.on_effects_state_change = self._on_effects_state_change
        self.ui.on_webcam_toggle = self._on_webcam_toggle_ui
        self._paused             = False

    @staticmethod
    def _is_sensitive_key(key: str) -> bool:
        marker = str(key or "").strip().lower()
        if not marker:
            return False
        return any(token in marker for token in ("password", "token", "cookie", "credential", "secret", "api_key", "authorization", "auth"))

    def _scrub_for_log(self, payload):
        if isinstance(payload, dict):
            cleaned = {}
            for key, value in payload.items():
                if self._is_sensitive_key(str(key)):
                    cleaned[key] = "[REDACTED]"
                else:
                    cleaned[key] = self._scrub_for_log(value)
            return cleaned
        if isinstance(payload, list):
            return [self._scrub_for_log(item) for item in payload]
        if isinstance(payload, str):
            text = payload.strip()
            if len(text) > 1200:
                return text[:1200] + "…"
            return text
        return payload

    def _write_routing_trace(self, entry: dict):
        try:
            self._routing_log_path.parent.mkdir(parents=True, exist_ok=True)
            record = {
                "timestamp": datetime.datetime.now().isoformat(timespec="seconds"),
                **self._scrub_for_log(entry),
            }
            with self._routing_log_path.open("a", encoding="utf-8") as fp:
                fp.write(json.dumps(record, ensure_ascii=False) + "\n")
        except Exception:
            pass

    @staticmethod
    def _norm_action(value: str, aliases: dict[str, str], default: str = "") -> str:
        raw = str(value or "").strip().lower()
        if not raw:
            return default
        return aliases.get(raw, raw)

    def _normalize_tool_args(self, tool_name: str, raw_args: dict) -> dict:
        args = dict(raw_args or {})

        if tool_name == "system_volume":
            if "value" not in args and "percentage" in args:
                args["value"] = args.get("percentage")
            if "value" not in args and "percent" in args:
                args["value"] = args.get("percent")
            action_raw = args.get("action", "")
            if not action_raw:
                if bool(args.get("mute", False)):
                    action_raw = "mute"
                elif bool(args.get("unmute", False)):
                    action_raw = "unmute"
                elif "value" in args:
                    action_raw = "set"
            args["action"] = self._norm_action(
                str(action_raw),
                {
                    "set_volume": "set",
                    "volume_set": "set",
                    "change": "set",
                    "increase_volume": "increase",
                    "volume_up": "increase",
                    "up": "increase",
                    "decrease_volume": "decrease",
                    "volume_down": "decrease",
                    "down": "decrease",
                    "toggle_mute": "toggle",
                },
                default="get",
            )

        elif tool_name == "media_control":
            action_raw = args.get("action", "")
            if not action_raw and "command" in args:
                action_raw = args.get("command", "")
            args["action"] = self._norm_action(
                str(action_raw),
                {
                    "continue": "resume",
                    "devam": "resume",
                    "start": "play",
                    "duraklat": "pause",
                    "play_pause": "toggle",
                    "pause_play": "toggle",
                },
                default="toggle",
            )

        elif tool_name == "window_control":
            if "hint" not in args:
                args["hint"] = args.get("query") or args.get("target") or args.get("window") or args.get("window_title") or args.get("app_name")
            action_raw = args.get("action", "")
            args["action"] = self._norm_action(
                str(action_raw),
                {
                    "activate": "focus",
                    "bring_to_front": "focus",
                    "close_window": "close",
                },
                default="focus",
            )

        elif tool_name == "web_research":
            if "query" not in args:
                args["query"] = args.get("topic") or args.get("search_query") or args.get("prompt") or ""

        elif tool_name in {"send_telegram_message", "find_telegram_contact"}:
            if "recipient_name" not in args:
                args["recipient_name"] = args.get("recipient") or args.get("target") or args.get("contact") or args.get("name") or ""
            if "username" not in args:
                guessed = str(args.get("recipient_name", "") or "").strip()
                args["username"] = args.get("handle") or (guessed if guessed.startswith("@") else "")

        elif tool_name == "save_telegram_contact":
            if "display_name" not in args:
                args["display_name"] = args.get("name") or args.get("recipient") or args.get("contact") or ""
            if "phone_number" not in args and "phone" in args:
                args["phone_number"] = args.get("phone")
            if not str(args.get("display_name", "") or "").strip():
                guessed_username = str(args.get("username") or args.get("handle") or "").strip()
                if guessed_username:
                    args["display_name"] = guessed_username.lstrip("@")

        elif tool_name in {"send_whatsapp_message", "find_whatsapp_contact"}:
            if "recipient_name" not in args:
                args["recipient_name"] = args.get("recipient") or args.get("target") or args.get("contact") or args.get("name") or ""
            if "phone_number" not in args:
                args["phone_number"] = args.get("phone") or args.get("number") or ""

        elif tool_name == "save_whatsapp_contact":
            if "display_name" not in args:
                args["display_name"] = args.get("name") or args.get("recipient") or args.get("contact") or ""
            if "phone_number" not in args:
                args["phone_number"] = args.get("phone") or args.get("number") or ""

        return args

    @staticmethod
    def _spoken_words(text: str) -> list:
        """'Ale x onaylıyorum. <noise>' -> ['onaylıyorum'] (drops noise tags, the wake word, 1-letter bits)."""
        t = re.sub(r"<[^>]*>", " ", str(text or "")).lower()
        t = re.sub(r"[^\wçğıöşü\s]", " ", t)
        words = [w for w in t.split() if w not in {"alex", "aleks", "ale", "x"}]
        return words

    _YES = ("evet", "tamam", "onaylıyorum", "onayla", "onay", "gönder", "gonder", "olur", "aynen", "kapat", "yap", "okey")
    _NO = ("hayır", "hayir", "iptal", "vazgeç", "vazgec", "gönderme", "yapma", "kapatma", "dur")

    @classmethod
    def _is_confirmation_text(cls, text: str) -> bool:
        words = cls._spoken_words(text)
        # only short answers count ("evet", "evet gönder", "onaylıyorum") — not "tamam şimdi spotify aç"
        if not words or len(words) > 4:
            return False
        joined = "".join(words)
        if any(n in joined for n in cls._NO):
            return False
        return any(joined.startswith(y) or joined == y or y in words for y in cls._YES) or joined in {"ok"}

    @classmethod
    def _is_cancel_text(cls, text: str) -> bool:
        words = cls._spoken_words(text)
        if not words or len(words) > 4:
            return False
        joined = "".join(words)
        return any(n in joined for n in cls._NO)

    def _set_pending_operation(self, tool_name: str, args: dict, reason: str):
        self._pending_operation = {
            "pending_tool": tool_name,
            "pending_args": dict(args or {}),
            "pending_reason": reason,
            "created_at": time.time(),
        }

    def _clear_pending_operation(self):
        self._pending_operation = None

    def _get_pending_operation(self) -> dict | None:
        pending = self._pending_operation
        if not pending:
            return None
        created_at = float(pending.get("created_at", 0) or 0)
        if created_at <= 0:
            return None
        if (time.time() - created_at) > self._pending_timeout_sec:
            self._pending_operation = None
            return None
        return pending

    async def _execute_pending_operation(self, user_text: str):
        pending = self._get_pending_operation()
        if not pending:
            self.ui.write_log("ALEX: Bekleyen bir işlem yok.")
            return

        tool_name = str(pending.get("pending_tool") or "").strip()
        args = dict(pending.get("pending_args") or {})
        self._clear_pending_operation()

        class _PendingFC:
            def __init__(self, name: str, fc_args: dict):
                self.name = name
                self.args = fc_args
                self.id = f"pending-{int(time.time() * 1000)}"

        fc = _PendingFC(tool_name, args)
        fr = await self._execute_tool(fc, user_text=user_text, invocation="pending_replay")
        user_result = str((fr.response or {}).get("result") or "").strip()
        self._last_pending_result = user_result
        if user_result:
            self.ui.write_log(f"ALEX: {user_result}")

    async def _voice_confirm_pending(self, user_text: str):
        pending = self._get_pending_operation()
        if not pending:
            return
        tool_name = str(pending.get("pending_tool") or "")
        before_log = f"ALEX: Onayın alındı, {tool_name} işlemini yapıyorum..."
        self.ui.write_log(before_log)
        await self._execute_pending_operation(user_text)
        # Ask the model to speak the result (it must NOT call the tool again).
        try:
            last = self._last_pending_result or ""
            text = ("[SİSTEM] Kullanıcı sesli olarak onayladı ve işlem sistem tarafından yapıldı. "
                    f"Sonuç: {last[:400]}. Kullanıcıya bunu tek cümleyle söyle. Aynı aracı TEKRAR ÇAĞIRMA.")
            if self.session is not None:
                await self.session.send_client_content(turns={"parts": [{"text": text}]}, turn_complete=True)
        except Exception as exc:
            print(f"[ALEX] Onay sonucu söylenemedi: {exc}")

    def _on_pause_toggle(self, paused: bool):
        self._paused = paused
        if paused:
            self._stop_music()

    def _on_effects_state_change(self, enabled: bool):
        if not enabled:
            self._stop_music()

    def _on_webcam_toggle_ui(self, activate: bool):
        if activate:
            status = self._webcam_streamer.start()
            self.ui.set_webcam_active(status == "ok" or status == "already_active")
        else:
            self._webcam_streamer.stop()
            self.ui.set_webcam_active(False)

    def _focus_ui_section_for_tool(self, tool_name: str, args: dict):
        if tool_name == "sys_info":
            query = str(args.get("query", "")).strip().lower()
            if query in {"time", "saat", "zaman", "date", "tarih"}:
                self.ui.focus_panel("time", duration_ms=5200)
            else:
                self.ui.focus_panel("system", duration_ms=5200)
        elif tool_name == "get_weather":
            self.ui.focus_panel("weather", duration_ms=5600)

    def _on_text_command(self, text: str):
        if self._paused:
            return
        clean_text = str(text or "").strip()
        self._last_user_text = clean_text

        pending = self._get_pending_operation()
        if pending:
            if self._is_cancel_text(clean_text):
                self._clear_pending_operation()
                self.ui.write_log(f"Siz: {clean_text}")
                self.ui.write_log("ALEX: Tamam, bekleyen işlem iptal edildi.")
                self._write_routing_trace(
                    {
                        "USER_TEXT": clean_text,
                        "SELECTED_TOOL": "PENDING_OPERATION",
                        "RAW_TOOL_ARGS": pending.get("pending_args"),
                        "NORMALIZED_ARGS": pending.get("pending_args"),
                        "DISPATCH_BRANCH": "pending_cancel",
                        "ACTION_RESULT": "cancelled",
                        "FINAL_TOOL_OUTCOME": {"success": True, "result": "PENDING_CANCELLED"},
                    }
                )
                return

            if self._is_confirmation_text(clean_text):
                if not self._loop or not self.session:
                    self.ui.write_log("ERR: ALEX bağlantısı henüz hazır değil.")
                    return
                self.ui.write_log(f"Siz: {clean_text}")
                asyncio.run_coroutine_threadsafe(
                    self._execute_pending_operation(clean_text),
                    self._loop,
                )
                return

        self.ui.write_log(f"Siz: {clean_text}")
        if not self._loop or not self.session:
            self.ui.write_log("ERR: ALEX bağlantısı henüz hazır değil.")
            return
        asyncio.run_coroutine_threadsafe(
            self.session.send_client_content(
                turns={"parts": [{"text": clean_text}]},
                turn_complete=True
            ),
            self._loop
        )

    async def _interrupt_audio(self):
        try:
            if self.audio_in_queue:
                while not self.audio_in_queue.empty():
                    try:
                        self.audio_in_queue.get_nowait()
                    except Exception:
                        break
            if self.session:
                await self.session.send_realtime_input(audio_stream_end=True)
            self.set_speaking(False)
        except Exception:
            pass

    def _stop_music(self):
        proc = self._music_proc
        if proc and proc.poll() is None:
            try:
                proc.terminate()
            except Exception:
                pass
        self._music_proc = None

    def set_speaking(self, value: bool):
        with self._speaking_lock:
            self._is_speaking = value
        if value:
            self.ui.set_state("SPEAKING")
        else:
            self.ui.set_state("LISTENING")

    def speak_error(self, tool_name: str, error: str):
        short = str(error)[:120]
        self.ui.write_log(f"ERR: {tool_name} — {short}")
        self.ui.write_debug(f"{tool_name}: {short}", level="ERROR")
        self.ui.set_state("ERROR")

    @staticmethod
    def _result_looks_like_error(result) -> bool:
        if is_tool_outcome(result):
            success = bool(result.get("success", False))
            verified = bool(result.get("verified", False))
            return (not success) or (not verified)
        text = str(result or "").strip().lower()
        if not text:
            return False
        error_markers = (
            "hata",
            "error",
            "alinamadi",
            "alınamadı",
            "bulunamadi",
            "bulunamadı",
            "acilamadi",
            "açılamadı",
            "tamamlanamadi",
            "tamamlanamadı",
            "gecersiz",
            "geçersiz",
            "izin gerekiyor",
            "izin gerekli",
            "baglanti",
            "bağlantı",
            "gerekli.",
        )
        return any(marker in text for marker in error_markers)

    @staticmethod
    def _should_play_success_sfx(tool_name: str, args: dict, result) -> bool:
        if is_tool_outcome(result):
            if not bool(result.get("success", False)):
                return False
            return bool(result.get("verified", False))

        action_tools = {
            "open_app",
            "add_calendar_event",
            "add_reminder",
            "delete_calendar_event",
            "remove_calendar_event",
        }
        if tool_name in action_tools:
            return True

        if tool_name == "send_whatsapp_message":
            text = str(result or "").lower()
            if bool(args.get("send_now", False)):
                return "gönderildi" in text or "gonderildi" in text
            return False

        return False

    @staticmethod
    def _clean_transcript_text(text: str) -> tuple[str, bool]:
        raw = str(text or "")
        had_noise = False
        if CONTROL_TOKEN_RE.search(raw):
            had_noise = True
            raw = CONTROL_TOKEN_RE.sub(" ", raw)
        cleaned = []
        for ch in raw:
            if ch in "\n\r\t" or ord(ch) >= 32:
                cleaned.append(ch)
            else:
                had_noise = True
        normalized = " ".join("".join(cleaned).split())
        return normalized.strip(), had_noise

    def _system_text(self) -> str:
        import datetime
        memory  = load_memory()
        mem_str = format_memory_for_prompt(memory)
        sys_p   = load_system_prompt()
        now     = datetime.datetime.now()
        time_ctx = f"[ŞU ANKİ ZAMAN]\n{now.strftime('%A, %d %B %Y — %H:%M')}\n\n"

        parts = [time_ctx]
        if mem_str:
            parts.append(mem_str + "\n\n")
        parts.append(sys_p)
        return "\n".join(parts)

    def execute_tool_sync(self, name: str, args: dict):
        """Run one ALEX tool from another thread (used by the Telegram remote)."""
        class _FC:
            pass
        fc = _FC()
        fc.name = name
        fc.args = dict(args or {})
        fc.id = f"remote-{int(time.time() * 1000)}"
        fr = asyncio.run(self._execute_tool(fc, user_text=f"[Telegram uzaktan] {name}", invocation="remote_telegram"))
        resp = fr.response or {}
        return resp.get("tool_outcome") or resp.get("result")

    def _build_config(self) -> types.LiveConnectConfig:
        parts = [self._system_text()]

        cfg_kwargs = dict(
            response_modalities=["AUDIO"],
            output_audio_transcription={},
            input_audio_transcription={},
            system_instruction="\n".join(parts),
            tools=[{"function_declarations": TOOL_DECLARATIONS}],
            speech_config=types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(
                        voice_name=str(get_app_config_value("voice", "Charon") or "Charon")
                    )
                )
            ),
        )

        # UZUN OTURUM SAĞLAMLIĞI — "bir süre sonra duyuyor ama konuşmuyor" sorununa karşı.
        # Gemini Live oturumları varsayılan olarak birkaç dakikada bir zaman aşımına uğrar;
        # bağlam penceresi sıkıştırma oturumu süresiz tutar, oturum devamlılığı ise
        # GoAway/kopma sonrası aynı konuşmayı sorunsuz sürdürür. SDK sürümü desteklemezse
        # (eski google-genai) sessizce bu alanlar olmadan devam et — başlatma asla kırılmasın.
        try:
            cfg_kwargs["context_window_compression"] = types.ContextWindowCompressionConfig(
                sliding_window=types.SlidingWindow()
            )
        except Exception:
            pass
        try:
            if self._session_resume_handle:
                cfg_kwargs["session_resumption"] = types.SessionResumptionConfig(
                    handle=self._session_resume_handle
                )
            else:
                cfg_kwargs["session_resumption"] = types.SessionResumptionConfig()
        except Exception:
            pass

        try:
            return types.LiveConnectConfig(**cfg_kwargs)
        except TypeError:
            # Eski SDK bu alanları tanımıyor → onlarsız kur.
            cfg_kwargs.pop("context_window_compression", None)
            cfg_kwargs.pop("session_resumption", None)
            return types.LiveConnectConfig(**cfg_kwargs)

    async def _execute_tool(self, fc, *, user_text: str = "", invocation: str = "gemini_tool_call") -> types.FunctionResponse:
        name = fc.name
        raw_args = dict(fc.args or {})
        args = self._normalize_tool_args(name, raw_args)
        print(f"[ALEX] 🔧 {name} {args}")
        self.ui.set_state("THINKING")

        loop   = asyncio.get_event_loop()
        result = "Tamam."
        had_exception = False
        dispatch_branch = name
        pending_now = self._pending_operation
        if pending_now and bool(args.get("confirm", False)) and pending_now.get("pending_tool") == name:
            self._clear_pending_operation()

        try:
            if name in {"send_telegram_message", "send_whatsapp_message"} and bool(args.get("send_now", False)) \
                    and not bool(args.get("confirm", False)):
                # Mesajlar kullanıcı onayı olmadan GÖNDERİLMEZ.
                platform = "Telegram" if name == "send_telegram_message" else "WhatsApp"
                suffix = "'dan" if platform == "Telegram" else "'tan"
                who = args.get("recipient_name") or args.get("username") or args.get("phone_number") or "?"
                dispatch_branch = f"{name}:needs_confirmation"
                result = {
                    "success": False, "verified": True, "confidence": "HIGH",
                    "result": "REQUIRES_CONFIRMATION",
                    "error": (f"Göndermeden önce kullanıcıya sor: '{platform}{suffix} {who} kişisine "
                              f"\"{args.get('message', '')}\" mesajını gönderiyorum, onaylıyor musun?' "
                              "Kullanıcı evet derse aynı aracı confirm=true ile tekrar çağır."),
                    "evidence": {"platform": platform, "recipient": who, "message": args.get("message", ""),
                                 "requires_confirmation": True},
                    "retry_count": 0,
                }

            elif name == "notify_owner":
                from remote.telegram_remote import get_instance
                remote = get_instance()
                text = str(args.get("message", "") or "").strip()
                if remote is None:
                    result = {"success": False, "verified": False, "confidence": "HIGH", "result": "",
                              "error": "Telegram uzaktan kontrol botu kurulu değil.", "evidence": {}, "retry_count": 0}
                elif not text:
                    result = {"success": False, "verified": False, "confidence": "HIGH", "result": "",
                              "error": "Mesaj boş.", "evidence": {}, "retry_count": 0}
                else:
                    result = await loop.run_in_executor(None, lambda: remote.notify_owner(text))

            elif name == "save_memory":
                cat = args.get("category", "notes")
                key = args.get("key", "")
                val = args.get("value", "")
                if key and val:
                    update_memory({cat: {key: {"value": val}}})
                    print(f"[Memory] 💾 {cat}/{key} = {val}")
                result = "ok"

            elif name == "delete_memory":
                result = delete_memory(
                    args.get("category", ""),
                    args.get("key", ""),
                    args.get("match_text", ""),
                )

            elif name == "save_text_file":
                r = await loop.run_in_executor(
                    None,
                    lambda: save_text_to_location(
                        args.get("filename", ""),
                        args.get("content", ""),
                        args.get("location", "desktop"),
                        bool(args.get("overwrite", False)),
                    ),
                )
                if isinstance(r, dict) and r.get("success"):
                    abs_path = ((r.get("evidence") or {}).get("absolute_path") or "").strip()
                    if abs_path:
                        update_memory({"preferences": {"last_saved_file": {"value": abs_path}}})
                result = r or "Dosya kaydetme işlemi tamamlandı."

            elif name == "list_saved_contacts":
                from memory.contact_memory import list_contacts
                plat = str(args.get("platform", "") or "").strip().lower()
                if plat in {"all", "hepsi", "tumu", "tümü"}:
                    plat = ""
                items = await loop.run_in_executor(None, lambda: list_contacts(plat))
                result = {
                    "success": True, "verified": True, "confidence": "HIGH",
                    "result": f"{len(items)} kayıtlı kişi" if items else "Kayıtlı kişi yok.",
                    "error": "", "evidence": {"platform": plat or "all", "contacts": items}, "retry_count": 0,
                }

            elif name == "list_windows":
                r = await loop.run_in_executor(None, lambda: list_windows())
                result = r or "Listed windows."

            elif name == "window_control":
                action = args.get("action", "focus")
                hint = args.get("hint")
                hwnd = args.get("hwnd")
                # Kullanıcı uygulamayı adıyla kapat dedi: ayrıca sesli onay istemiyoruz.
                # (İki adımlı sesli onay Gemini'nin ses modelinde sık sık takılıyordu;
                # uygulamalar kaydedilmemiş iş varsa zaten kendi "kaydet?" penceresini açar.)
                confirm = True
                dispatch_branch = f"window_control:{action}"
                if hwnd:
                    r = await loop.run_in_executor(None, lambda: find_and_act(str(hwnd), action, confirm=confirm))
                else:
                    r = await loop.run_in_executor(None, lambda: find_and_act(hint or "", action, confirm=confirm))
                result = r or "Window control executed."

            elif name == "system_volume":
                act = args.get("action", "get")
                dispatch_branch = f"system_volume:{act}"
                if act == "get":
                    r = await loop.run_in_executor(None, lambda: get_system_volume())
                elif act == "set":
                    r = await loop.run_in_executor(None, lambda: set_system_volume(int(args.get("value", 0))))
                elif act in {"increase", "up"}:
                    r = await loop.run_in_executor(None, lambda: increase_system_volume(int(args.get("value", 5) or 5)))
                elif act in {"decrease", "down"}:
                    r = await loop.run_in_executor(None, lambda: decrease_system_volume(int(args.get("value", 5) or 5)))
                elif act == "mute":
                    r = await loop.run_in_executor(None, lambda: mute_system())
                elif act == "unmute":
                    r = await loop.run_in_executor(None, lambda: unmute_system())
                elif act in {"toggle", "toggle_mute"}:
                    r = await loop.run_in_executor(None, lambda: toggle_mute_system())
                else:
                    r = {"success": False, "result": "Unknown volume action"}
                result = r or "Volume action executed."

            elif name == "chrome_profiles":
                dispatch_branch = "chrome_profiles"
                r = await loop.run_in_executor(None, lambda: discover_profiles())
                result = r or "Chrome profiles discovered."

            elif name == "open_chrome_profile":
                dispatch_branch = "open_chrome_profile"
                profile_dir = args.get("profile_dir")
                r = await loop.run_in_executor(None, lambda: open_chrome_profile(profile_dir))
                result = r or "Chrome open command executed."

            elif name == "chrome_search":
                dispatch_branch = "chrome_search"
                query = args.get("query", "")
                profile_dir = args.get("profile_dir")
                r = await loop.run_in_executor(None, lambda: chrome_search(query, profile_dir))
                result = r or "Chrome search executed."

            elif name == "web_research":
                dispatch_branch = "web_research"
                # ARTIK CHROME AÇMAZ. Doğrudan internetten metin çekip ALEX'e verir;
                # ALEX de bunu kendi cümleleriyle özetleyip kullanıcıya söyler.
                query = args.get("query", "")
                max_sources = int(args.get("max_sources", 3) or 3)
                result = await loop.run_in_executor(None, lambda: web_research(query, max_sources))

            elif name == "set_preferred_chrome_profile":
                dispatch_branch = "set_preferred_chrome_profile"
                pid = args.get("profile_id")
                r = await loop.run_in_executor(None, lambda: set_preferred_profile(pid))
                result = r or "Preferred profile set."

            elif name == "set_research_chrome_profile":
                dispatch_branch = "set_research_chrome_profile"
                pid = args.get("profile_id")
                r = await loop.run_in_executor(None, lambda: set_preferred_research_profile(pid))
                result = r or "Preferred research profile set."

            elif name == "configure_chrome_account_preferences":
                dispatch_branch = "configure_chrome_account_preferences"
                primary_email = args.get("primary_email", "")
                research_email = args.get("research_email", "")
                r = await loop.run_in_executor(None, lambda: configure_default_profiles_by_email(primary_email, research_email))
                result = r or "Chrome account preferences configured."

            elif name == "get_preferred_chrome_profile":
                dispatch_branch = "get_preferred_chrome_profile"
                r = await loop.run_in_executor(None, lambda: get_preferred_profile())
                result = r or "Preferred profile retrieval attempted."

            elif name == "clear_preferred_chrome_profile":
                dispatch_branch = "clear_preferred_chrome_profile"
                r = await loop.run_in_executor(None, lambda: clear_preferred_profile())
                result = r or "Preferred profile cleared."

            elif name == "open_app":
                dispatch_branch = "open_app"
                r = await loop.run_in_executor(
                    None, lambda: open_app(args.get("app_name", "")))
                result = r or f"{args.get('app_name')} açıldı."

            elif name == "sys_info":
                dispatch_branch = "sys_info"
                self._focus_ui_section_for_tool(name, args)
                r = await loop.run_in_executor(
                    None, lambda: sys_info(args.get("query", "all")))
                result = r or "Bilgi alındı."

            elif name == "get_weather":
                dispatch_branch = "get_weather"
                self._focus_ui_section_for_tool(name, args)
                r = await loop.run_in_executor(
                    None, lambda: get_weather_summary(args.get("location") or None))
                result = r or "Hava durumu bilgisi alindi."

            elif name == "get_calendar_events":
                dispatch_branch = "get_calendar_events"
                r = await loop.run_in_executor(
                    None,
                    lambda: get_calendar_events(
                        args.get("query", "today"),
                        int(args.get("limit", 6) or 6),
                    ),
                )
                result = r or "Takvim bilgisi alindi."

            elif name == "add_calendar_event":
                dispatch_branch = "add_calendar_event"
                r = await loop.run_in_executor(
                    None,
                    lambda: add_calendar_event(
                        args.get("title", ""),
                        args.get("start_iso", ""),
                        args.get("end_iso", ""),
                        args.get("notes", ""),
                        args.get("location", ""),
                        args.get("calendar_name", ""),
                        bool(args.get("all_day", False)),
                    ),
                )
                result = r or "Takvim etkinligi eklendi."

            elif name == "delete_calendar_event":
                dispatch_branch = "delete_calendar_event"
                r = await loop.run_in_executor(
                    None,
                    lambda: delete_calendar_event(
                        args.get("title", ""),
                        args.get("start_iso", ""),
                        args.get("calendar_name", ""),
                        bool(args.get("delete_all_matches", False)),
                    ),
                )
                result = r or "Takvim etkinligi silindi."

            elif name == "get_reminders":
                dispatch_branch = "get_reminders"
                r = await loop.run_in_executor(
                    None,
                    lambda: get_reminders(
                        args.get("query", "upcoming"),
                        int(args.get("limit", 8) or 8),
                        args.get("list_name", ""),
                    ),
                )
                result = r or "Animsatici bilgisi alindi."

            elif name == "verify_screen":
                dispatch_branch = "verify_screen"
                from actions.screen_check import verify_screen
                result = await loop.run_in_executor(None, lambda: verify_screen(str(args.get("expectation", "") or "")))

            elif name == "cancel_reminder":
                dispatch_branch = "cancel_reminder"
                r = await loop.run_in_executor(None, lambda: complete_reminder(str(args.get("title", "") or "")))
                result = r

            elif name == "add_reminder":
                dispatch_branch = "add_reminder"
                r = await loop.run_in_executor(
                    None,
                    lambda: add_reminder(
                        args.get("title", ""),
                        args.get("due_iso", ""),
                        args.get("notes", ""),
                        args.get("list_name", ""),
                        args.get("priority", ""),
                        bool(args.get("all_day", False)),
                        args.get("in_minutes", 0) or 0,
                    ),
                )
                result = r or "Animsatici eklendi."

            elif name == "browser_control":
                dispatch_branch = f"browser_control:{args.get('action')}"
                r = await loop.run_in_executor(
                    None, lambda: browser_control(
                        args.get("action"),
                        args.get("url"),
                        args.get("query")
                    ))
                result = r or "Tamam."

            elif name == "shell_run":
                dispatch_branch = "shell_run"
                # Sesli onay sonrası pending-replay 'confirm=true' gönderir; onu da
                # allow_dangerous say ki onaylanan riskli komut gerçekten çalışsın.
                _allow = bool(args.get("allow_dangerous", False)) or bool(args.get("confirm", False))
                r = await loop.run_in_executor(
                    None, lambda: shell_run(args.get("command", ""), allow_dangerous=_allow))
                result = r or "Komut çalıştırıldı."

            elif name == "toggle_webcam":
                action = str(args.get("action", "start")).strip().lower()
                dispatch_branch = f"toggle_webcam:{action}"
                if action == "start":
                    status = self._webcam_streamer.start()
                    if status == "ok":
                        self.ui.set_webcam_active(True)
                        result = (
                            "Webcam akışı başlatıldı. "
                            "Artık kameranı görüyorum — dilediğin zaman soru sorabilirsin."
                        )
                    elif status == "already_active":
                        result = "Webcam zaten açık, görüntü alıyorum."
                    else:
                        result = "Webcam başlatılamadı: opencv-python yüklü değil."
                else:
                    self._webcam_streamer.stop()
                    self.ui.set_webcam_active(False)
                    result = "Webcam akışı durduruldu."

            elif name == "play_media":
                dispatch_branch = "play_media"
                r = await loop.run_in_executor(
                    None,
                    lambda: play_media(
                        args.get("query", ""),
                        args.get("provider", "auto"),
                        bool(args.get("autoplay", True)),
                    ),
                )
                result = r or "Medya oynatma başlatıldı."

            elif name == "ask_ai":
                dispatch_branch = f"ask_ai:{args.get('assistant', '')}"
                r = await loop.run_in_executor(
                    None,
                    lambda: ask_ai(
                        args.get("assistant", ""),
                        args.get("message", ""),
                        bool(args.get("read_reply", True)),
                        args.get("conversation", ""),
                    ),
                )
                result = r or "Mesaj gönderildi."

            elif name == "open_instagram":
                dispatch_branch = f"open_instagram:{args.get('account', 'main')}"
                r = await loop.run_in_executor(
                    None,
                    lambda: open_instagram(args.get("account", "main")),
                )
                result = r or "Instagram açıldı."

            elif name == "get_clipboard":
                dispatch_branch = "get_clipboard"
                result = await loop.run_in_executor(None, get_clipboard)

            elif name == "set_clipboard":
                dispatch_branch = "set_clipboard"
                result = await loop.run_in_executor(None, lambda: set_clipboard(args.get("text", "")))

            elif name == "run_project":
                dispatch_branch = "run_project"
                if agent_run_project is None:
                    result = "Proje çalıştırma aracı kullanılabilir değil."
                else:
                    result = await loop.run_in_executor(
                        None, lambda: agent_run_project(args.get("path", ""), args.get("command", "")))

            elif name == "morning_brief":
                dispatch_branch = "morning_brief"
                result = await loop.run_in_executor(None, lambda: morning_brief(args.get("location", "")))

            elif name == "set_brief_time":
                dispatch_branch = "set_brief_time"
                result = await loop.run_in_executor(None, lambda: set_brief_time(args.get("time", "")))

            elif name == "add_exam":
                dispatch_branch = "add_exam"
                result = await loop.run_in_executor(
                    None, lambda: add_exam(args.get("course", ""), args.get("date", ""),
                                           args.get("time", ""), args.get("note", "")))

            elif name == "list_exams":
                dispatch_branch = "list_exams"
                result = await loop.run_in_executor(None, list_exams)

            elif name == "remove_exam":
                dispatch_branch = "remove_exam"
                result = await loop.run_in_executor(None, lambda: remove_exam(args.get("course", "")))

            elif name == "convert_currency":
                dispatch_branch = "convert_currency"
                result = await loop.run_in_executor(
                    None, lambda: convert_currency(args.get("amount", 1),
                                                   args.get("from_currency", ""),
                                                   args.get("to_currency", "")))

            elif name == "media_control":
                dispatch_branch = f"media_control:{args.get('action', '')}"
                r = await loop.run_in_executor(
                    None,
                    lambda: control_media(args.get("action", "")),
                )
                result = r or "Medya kontrol işlemi tamamlandı."

            elif name == "get_youtube_channel_report":
                dispatch_branch = "get_youtube_channel_report"
                r = await loop.run_in_executor(
                    None,
                    lambda: get_youtube_channel_report(
                        args.get("query", "overview"),
                        args.get("handle", ""),
                        int(args.get("video_limit", 6) or 6),
                    ),
                )
                result = r or "YouTube kanal raporu alindi."

            elif name == "analyze_screen":
                dispatch_branch = "analyze_screen"
                r = await loop.run_in_executor(
                    None,
                    lambda: analyze_screen(
                        args.get("query", "Ekranda ne var?"),
                        args.get("target", "active_window"),
                    ),
                )
                result = r or "Ekran analizi tamamlandi."

            elif name == "send_whatsapp_message":
                dispatch_branch = f"send_whatsapp_message:send_now={bool(args.get('send_now', False))}"
                r = await loop.run_in_executor(
                    None,
                    lambda: send_whatsapp_message(
                        args.get("message", ""),
                        args.get("phone_number", ""),
                        args.get("recipient_name", ""),
                        bool(args.get("send_now", False)),
                        args.get("app_target", "auto"),
                    ),
                )
                result = r or "WhatsApp işlemi tamamlandı."

            elif name == "find_whatsapp_contact":
                dispatch_branch = "find_whatsapp_contact"
                r = await loop.run_in_executor(
                    None,
                    lambda: find_whatsapp_contact(
                        args.get("recipient_name", ""),
                        args.get("phone_number", ""),
                        args.get("app_target", "auto"),
                    ),
                )
                result = r or "WhatsApp kişi arama işlemi tamamlandı."

            elif name == "save_whatsapp_contact":
                dispatch_branch = "save_whatsapp_contact"
                r = await loop.run_in_executor(
                    None,
                    lambda: save_whatsapp_contact(
                        args.get("display_name", ""),
                        args.get("phone_number", ""),
                        args.get("aliases", ""),
                    ),
                )
                result = r or "WhatsApp kişisi kaydedildi."

            elif name == "save_telegram_contact":
                dispatch_branch = "save_telegram_contact"
                r = await loop.run_in_executor(
                    None,
                    lambda: save_telegram_contact(
                        args.get("display_name", ""),
                        args.get("username", ""),
                            args.get("phone_number", "") or args.get("phone", ""),
                        args.get("aliases", ""),
                    ),
                )
                result = r or "Telegram kişisi kaydedildi."

            elif name == "find_telegram_contact":
                dispatch_branch = "find_telegram_contact"
                r = await loop.run_in_executor(
                    None,
                    lambda: find_telegram_contact(
                        args.get("recipient_name", ""),
                        args.get("username", ""),
                    ),
                )
                result = r or "Telegram kişi arama işlemi tamamlandı."

            elif name == "send_telegram_message":
                dispatch_branch = f"send_telegram_message:send_now={bool(args.get('send_now', False))}"
                r = await loop.run_in_executor(
                    None,
                    lambda: send_telegram_message(
                        args.get("message", ""),
                        args.get("recipient_name", ""),
                        args.get("username", ""),
                        bool(args.get("send_now", False)),
                        str(args.get("phone_number", "") or args.get("phone", "") or ""),
                    ),
                )
                result = r or "Telegram mesaj işlemi tamamlandı."

            # --- Coding agent / file tools (minimal, safe dispatch) ---
            elif name == "list_projects":
                dispatch_branch = "list_projects"
                def _list_proj():
                    from agents.workspace import list_projects
                    return list_projects(20)
                items = await loop.run_in_executor(None, _list_proj)
                if items:
                    names = "; ".join(f"{p['name']} ({p['created']})" for p in items[:8])
                    txt = f"{len(items)} proje var: {names}"
                else:
                    txt = "Henüz kayıtlı proje yok."
                result = {"success": True, "verified": True, "confidence": "HIGH", "result": txt,
                          "error": "", "evidence": {"projects": items}, "retry_count": 0}

            elif name == "file_action":
                dispatch_branch = "file_action"
                from actions.file_ops import file_action
                result = await loop.run_in_executor(None, lambda: file_action(
                    str(args.get("action", "") or ""), str(args.get("path", "") or ""),
                    str(args.get("name", "") or ""), str(args.get("destination", "") or ""),
                    bool(args.get("confirm", False))))

            elif name == "find_files":
                dispatch_branch = "find_files"
                from actions.system_tools import find_files
                result = await loop.run_in_executor(None, lambda: find_files(str(args.get("query", "") or ""), str(args.get("location", "") or ""), int(args.get("limit", 20) or 20)))

            elif name == "system_map":
                dispatch_branch = "system_map"
                from actions.system_tools import system_map
                result = await loop.run_in_executor(None, lambda: system_map(str(args.get("scope", "summary") or "summary"), bool(args.get("refresh", False))))

            elif name == "alex_health":
                dispatch_branch = "alex_health"
                from actions.system_tools import alex_health
                result = await loop.run_in_executor(None, alex_health)

            elif name == "threat_scan":
                dispatch_branch = "threat_scan"
                from actions.security_tools import threat_scan
                result = await loop.run_in_executor(None, lambda: threat_scan(int(args.get("hours", 24) or 24)))

            elif name == "collect_attack_evidence":
                dispatch_branch = "collect_attack_evidence"
                from actions.security_tools import collect_attack_evidence
                result = await loop.run_in_executor(
                    None, lambda: collect_attack_evidence(int(args.get("hours", 48) or 48)))

            elif name == "security_respond":
                dispatch_branch = f"security_respond:{args.get('action', '')}"
                from actions.security_tools import security_respond
                result = await loop.run_in_executor(
                    None, lambda: security_respond(
                        args.get("action", ""), args.get("target", ""),
                        bool(args.get("confirm", False))))

            elif name == "security_check":
                dispatch_branch = "security_check"
                from actions.system_tools import security_check
                result = await loop.run_in_executor(None, security_check)

            elif name == "resource_report":
                dispatch_branch = "resource_report"
                from actions.system_tools import resource_report
                result = await loop.run_in_executor(None, resource_report)

            elif name == "clean_temp":
                dispatch_branch = "clean_temp"
                from actions.system_tools import clean_temp
                result = await loop.run_in_executor(None, lambda: clean_temp(confirm=bool(args.get("confirm", False))))

            elif name == "new_project":
                dispatch_branch = "new_project"
                def _mk_project():
                    from agents.workspace import register_project, unique_project_dir
                    name_ = str(args.get("name", "") or "proje").strip() or "proje"
                    pd = unique_project_dir(name_)
                    pd.mkdir(parents=True, exist_ok=True)
                    update_memory({"preferences": {"current_project_dir": {"value": str(pd)}}})
                    register_project(name_, str(pd), str(args.get("request", "") or ""))
                    return pd, name_
                try:
                    pd, pname = await loop.run_in_executor(None, _mk_project)
                    result = {
                        "success": True, "verified": True, "confidence": "HIGH",
                        "result": f"'{pname}' projesi için klasör hazır: {pd}. Dosyaları bu klasörün içine oluştur, sonra open_in_editor ile bu klasörü aç.",
                        "error": "", "retry_count": 0,
                        "evidence": {"project_dir": str(pd), "project_name": pname},
                    }
                except Exception as exc:
                    result = {"success": False, "verified": False, "confidence": "LOW", "result": "",
                              "error": f"Proje klasörü oluşturulamadı: {exc}", "evidence": {}, "retry_count": 0}

            elif name == "create_file":
                dispatch_branch = "create_file"
                if agent_create_file is None:
                    result = "create_file aracı kullanılabilir değil."
                else:
                    r = await loop.run_in_executor(
                        None,
                        lambda: agent_create_file(
                            args.get("path", ""),
                            args.get("content", ""),
                            allow_overwrite=bool(args.get("allow_overwrite", False)),
                        ),
                    )
                    result = r or "create_file tamamlandı."

            elif name == "read_file":
                dispatch_branch = "read_file"
                if agent_read_file is None:
                    result = "read_file aracı kullanılabilir değil."
                else:
                    r = await loop.run_in_executor(
                        None, lambda: agent_read_file(args.get("path", ""))
                    )
                    result = r or "read_file tamamlandı."

            elif name == "update_file":
                dispatch_branch = "update_file"
                if agent_update_file is None:
                    result = "update_file aracı kullanılabilir değil."
                else:
                    r = await loop.run_in_executor(
                        None,
                        lambda: agent_update_file(args.get("path", ""), args.get("content", "")),
                    )
                    result = r or "update_file tamamlandı."

            elif name == "run_code":
                dispatch_branch = "run_code"
                if agent_run_command is None:
                    result = "run_code aracı kullanılabilir değil."
                else:
                    cmd = args.get("command", "")
                    cwd = args.get("cwd")
                    timeout = int(args.get("timeout", 30) or 30)
                    r = await loop.run_in_executor(None, lambda: agent_run_command(cmd, cwd=cwd, timeout=timeout))
                    result = r or "run_code tamamlandı."

            elif name == "run_tests":
                dispatch_branch = "run_tests"
                if agent_run_command is None:
                    result = "run_tests aracı kullanılabilir değil."
                else:
                    cwd = args.get("cwd")
                    timeout = int(args.get("timeout", 120) or 120)
                    # run pytest via terminal executor
                    r = await loop.run_in_executor(None, lambda: agent_run_command('pytest -q', cwd=cwd, timeout=timeout))
                    result = r or "run_tests tamamlandı."

            elif name == "open_in_editor":
                dispatch_branch = "open_in_editor"
                if agent_open_in_editor is None:
                    result = "open_in_editor aracı kullanılabilir değil."
                else:
                    r = await loop.run_in_executor(None, lambda: agent_open_in_editor(args.get("path", ""), int(args.get("line", 1) or 1)))
                    result = r or "open_in_editor tamamlandı."

            else:
                result = f"Bilinmeyen araç: {name}"

        except Exception as e:
            result = f"Hata: {e}"
            had_exception = True
            traceback.print_exc()
            self.speak_error(name, e)

        tool_failed = self._result_looks_like_error(result)
        if tool_failed:
            if not had_exception:
                self.ui.set_state("ERROR")
        elif self._should_play_success_sfx(name, args, result):
            self.ui.play_success_sfx()

        if not tool_failed and not self.ui.muted:
            self.ui.set_state("LISTENING")

        user_result = result
        if is_tool_outcome(result):
            user_result = outcome_user_text(result)

        requires_confirmation = False
        if is_tool_outcome(result):
            ev = (result.get("evidence") or {})
            requires_confirmation = bool(ev.get("requires_confirmation", False)) or str(result.get("result", "")).strip().upper() == "REQUIRES_CONFIRMATION"

        if requires_confirmation:
            pending_args = dict(args)
            pending_args["confirm"] = True
            self._set_pending_operation(name, pending_args, "requires_confirmation")
        elif name in {"send_telegram_message", "send_whatsapp_message"} and is_tool_outcome(result):
            if bool(result.get("success", False)) and not bool(args.get("send_now", False)):
                pending_args = dict(args)
                pending_args["send_now"] = True
                self._set_pending_operation(name, pending_args, "draft_ready_waiting_send_confirmation")

        self._write_routing_trace(
            {
                "USER_TEXT": user_text or self._last_user_text,
                "SELECTED_TOOL": name,
                "RAW_TOOL_ARGS": raw_args,
                "NORMALIZED_ARGS": args,
                "DISPATCH_BRANCH": dispatch_branch,
                "ACTION_RESULT": user_result,
                "FINAL_TOOL_OUTCOME": result if is_tool_outcome(result) else {"result": str(result or "")},
                "INVOCATION": invocation,
            }
        )

        print(f"[ALEX] 📤 {name} → {str(user_result)[:80]}")
        return types.FunctionResponse(
            id=fc.id, name=name,
            response={"result": user_result, "tool_outcome": result if is_tool_outcome(result) else None}
        )

    async def _send_realtime(self):
        while True:
            msg = await self.out_queue.get()
            await self.session.send_realtime_input(media=msg)

    async def _stream_webcam_frames(self):
        """
        Webcam aktifken her 1.5s'de EN GÜNCEL kareyi session'a gönderir.
        Queue'suz 'latest frame' yaklaşımı: model hep şimdiki görüntüyü görür.
        """
        _last_sent: bytes | None = None
        while True:
            if not self._webcam_streamer.is_active:
                await asyncio.sleep(0.2)
                continue

            jpeg = self._webcam_streamer.get_latest_frame()
            if jpeg is None or jpeg is _last_sent:
                await asyncio.sleep(0.2)
                continue

            _last_sent = jpeg
            try:
                await self.session.send_realtime_input(
                    media={"data": jpeg, "mime_type": "image/jpeg"}
                )
            except Exception as e:
                print(f"[Webcam] Frame gönderilemedi: {e}")

            # 1.5 saniye bekle — model her zaman taze kare alır
            await asyncio.sleep(1.5)

    async def _update_ui_webcam_preview(self):
        """UI önizlemesini ~24 FPS günceller. AI akışından bağımsız."""
        frame_interval = 1.0 / 24.0   # ~0.0417 sn → 24 FPS
        while True:
            if self._webcam_streamer.is_active:
                jpeg = self._webcam_streamer.get_latest_frame()
                if jpeg:
                    self.ui.update_webcam_preview(jpeg)
            await asyncio.sleep(frame_interval)

    async def _listen_audio(self):
        print("[ALEX] 🎤 Mikrofon başladı")
        stream = await asyncio.to_thread(
            pya.open,
            format=FORMAT, channels=CHANNELS,
            rate=SEND_SAMPLE_RATE, input=True,
            frames_per_buffer=CHUNK_SIZE,
        )
        try:
            while True:
                data = await asyncio.to_thread(
                    stream.read, CHUNK_SIZE, exception_on_overflow=False)
                with self._speaking_lock:
                    jarvis_speaking = self._is_speaking
                if not jarvis_speaking and not self.ui.muted and not self._paused:
                    await self.out_queue.put({"data": data, "mime_type": "audio/pcm"})
        except Exception as e:
            print(f"[ALEX] ❌ Mikrofon: {e}")
            raise
        finally:
            stream.close()

    async def _receive_audio(self):
        print("[ALEX] 👂 Alım başladı")
        out_buf, in_buf = [], []
        output_noise = False
        output_noise_samples = []
        turn_had_tool = False
        try:
            while True:
                async for response in self.session.receive():
                    # Oturum devamlılığı tanıtıcısını yakala (varsa) — yeniden bağlanırken kullanılır.
                    try:
                        sru = getattr(response, "session_resumption_update", None)
                        if sru is not None and getattr(sru, "resumable", False) and getattr(sru, "new_handle", None):
                            self._session_resume_handle = sru.new_handle
                    except Exception:
                        pass

                    if response.data:
                        self.audio_in_queue.put_nowait(response.data)

                    if response.server_content:
                        sc = response.server_content

                        if sc.output_transcription and sc.output_transcription.text:
                            self.set_speaking(True)
                            raw_txt = sc.output_transcription.text.strip()
                            if raw_txt:
                                txt, had_noise = self._clean_transcript_text(raw_txt)
                                if had_noise:
                                    output_noise = True
                                    if len(output_noise_samples) < 4:
                                        output_noise_samples.append(raw_txt)
                                if txt:
                                    out_buf.append(txt)

                        if sc.input_transcription and sc.input_transcription.text:
                            txt = sc.input_transcription.text.strip()
                            if txt:
                                in_buf.append(txt)
                                self.ui.mark_user_activity(True)

                        if sc.turn_complete:
                            # Sentinel: ses kuyrugundaki tum chunk'lar calindiktan
                            # sonra SPEAKING -> LISTENING gecisi yapilsin (yanki onlenir).
                            self.audio_in_queue.put_nowait(None)

                            full_in = " ".join(in_buf).strip()
                            if full_in:
                                self.ui.write_log(f"Siz: {full_in}")
                                self._last_user_text = full_in
                            in_buf = []

                            # Sesli onay: bekleyen işlem varsa ve kullanıcı "evet/onaylıyorum" dediyse
                            # işlemi KOD yapar (Gemini'nin ikinci araç çağrısına güvenmeden).
                            if full_in and not turn_had_tool and self._get_pending_operation():
                                if self._is_confirmation_text(full_in):
                                    asyncio.create_task(self._voice_confirm_pending(full_in))
                                elif self._is_cancel_text(full_in):
                                    self._clear_pending_operation()
                                    self.ui.write_log("ALEX: Tamam, bekleyen işlem iptal edildi.")

                            full_out = " ".join(out_buf).strip()
                            if full_out:
                                self.ui.write_log(f"ALEX: {full_out}")
                                if output_noise_samples:
                                    self.ui.write_debug(
                                        "Kısmen filtrelenen ses transcripti: " + " | ".join(output_noise_samples),
                                        level="WARN",
                                    )
                            elif output_noise:
                                self.ui.write_log("ERR: Gemini'nin ses cevabı bozuk geldi (ses modeli hatası). Tekrar söyleyebilirsin.")
                                if output_noise_samples:
                                    self.ui.write_debug(
                                        "Filtrelenen ham transcript: " + " | ".join(output_noise_samples),
                                        level="WARN",
                                    )
                                self.ui.set_state("ERROR")
                            out_buf = []
                            output_noise = False
                            output_noise_samples = []

                            if not turn_had_tool:
                                user_text_for_retry = (full_in or self._last_user_text or "").strip()
                                retry_key = user_text_for_retry.lower()
                                retry_count = self._no_tool_retry_counts.get(retry_key, 0) if retry_key else 0

                                self._write_routing_trace(
                                    {
                                        "USER_TEXT": user_text_for_retry,
                                        "SELECTED_TOOL": "NO_TOOL_SELECTED",
                                        "RAW_TOOL_ARGS": {},
                                        "NORMALIZED_ARGS": {},
                                        "DISPATCH_BRANCH": "none",
                                        "ACTION_RESULT": full_out,
                                        "FINAL_TOOL_OUTCOME": {"result": "NO_TOOL_SELECTED", "retry_count": retry_count},
                                        "INVOCATION": "turn_complete",
                                    }
                                )

                                # NOT: Eskiden burada araç seçilmeyen her turdan sonra Gemini'ye
                                # "bir araç seç" diye ikinci bir istek gönderiliyordu. Bu, sohbet
                                # cümlelerine iki kez cevap verilmesine ve bazı komutların
                                # (örn. YouTube açma) iki kez çalışmasına yol açıyordu. Kaldırıldı.
                            turn_had_tool = False

                    if response.tool_call:
                        fn_responses = []
                        for fc in response.tool_call.function_calls:
                            print(f"[ALEX] 📞 {fc.name}")
                            tool_user_text = " ".join(in_buf).strip() or self._last_user_text
                            fr = await self._execute_tool(fc, user_text=tool_user_text, invocation="gemini_tool_call")
                            fn_responses.append(fr)
                            turn_had_tool = True
                        await self.session.send_tool_response(
                            function_responses=fn_responses)

        except Exception as e:
            print(f"[ALEX] ❌ Alım: {e}")
            traceback.print_exc()
            raise

    async def _reminder_watcher(self):
        """Zamanı gelen hatırlatıcıları ALEX'e sesli söyletir."""
        while True:
            await asyncio.sleep(15)
            try:
                due = await asyncio.get_event_loop().run_in_executor(None, pop_due_reminders)
            except Exception as exc:
                print(f"[ALEX] Hatırlatıcı kontrolü hatası: {exc}")
                continue
            for item in due:
                title = str(item.get("title", "")).strip()
                notes = str(item.get("notes", "") or "").strip()
                self.ui.write_log(f"⏰ HATIRLATMA: {title}" + (f" — {notes}" if notes else ""))
                try:
                    from remote.telegram_remote import get_instance
                    remote = get_instance()
                    if remote is not None:
                        await asyncio.get_event_loop().run_in_executor(None, lambda t=title: remote.notify_owner(f"⏰ Hatırlatma: {t}"))
                except Exception:
                    pass
                if self.session is not None:
                    text = (f"[SİSTEM: HATIRLATMA ZAMANI] Kullanıcıya şimdi kısaca şunu hatırlat: \"{title}\""
                            + (f" (not: {notes})" if notes else "") + ". Araç çağırma, sadece söyle.")
                    try:
                        await self.session.send_client_content(turns={"parts": [{"text": text}]}, turn_complete=True)
                    except Exception as exc:
                        print(f"[ALEX] Hatırlatma söylenemedi: {exc}")

    async def _brief_watcher(self):
        """Ayarlanmışsa her gün belirlenen saatte (ALEX açıkken) otomatik günaydın
        brifingi verdirir. config'de morning_brief_time boşsa hiç çalışmaz."""
        await asyncio.sleep(60)
        while True:
            await asyncio.sleep(30)
            try:
                t = str(get_app_config_value("morning_brief_time", "") or "").strip()
                if not t or ":" not in t:
                    continue
                now = datetime.datetime.now()
                hh, mm = t.split(":")[:2]
                target = now.replace(hour=int(hh), minute=int(mm), second=0, microsecond=0)
                today = now.strftime("%Y-%m-%d")
                last = str(get_app_config_value("morning_brief_last", "") or "").strip()
                if now >= target and last != today:
                    save_app_config({"morning_brief_last": today})
                    res = await asyncio.get_event_loop().run_in_executor(None, lambda: morning_brief(""))
                    text = (res or {}).get("result", "") if isinstance(res, dict) else ""
                    if text and self.session is not None:
                        msg = (f"[SİSTEM: GÜNAYDIN BRİFİNGİ] Kullanıcıya şimdi sıcak, kısa bir dille "
                               f"şunu ilet: {text} Araç çağırma, sadece söyle.")
                        try:
                            await self.session.send_client_content(
                                turns={"parts": [{"text": msg}]}, turn_complete=True)
                        except Exception:
                            pass
                    # Telefona da haber ver (kuruluysa)
                    try:
                        from remote.telegram_remote import get_instance
                        remote = get_instance()
                        if remote is not None and text:
                            await asyncio.get_event_loop().run_in_executor(
                                None, lambda: remote.notify_owner(text))
                    except Exception:
                        pass
            except Exception as exc:
                print(f"[ALEX] Brifing bekçisi hatası: {exc}")

    async def _security_watcher(self):
        """Arka plan güvenlik bekçisi: belirli aralıklarla hafif tarama yapar ve
        YENİ, önemli bir belirti çıkarsa ALEX'e sesli uyarı verdirir. Varsayılan
        açık; config'de security_monitor_enabled=false ile kapatılabilir."""
        try:
            enabled = get_app_config_value("security_monitor_enabled", True)
            if enabled is False:
                return
            interval_min = int(get_app_config_value("security_monitor_interval_min", 5) or 5)
        except Exception:
            interval_min = 5
        interval_min = max(2, interval_min)
        # İlk taramayı biraz geciktir (açılışta gürültü olmasın, temel otursun)
        await asyncio.sleep(90)
        from actions.security_tools import security_monitor_scan
        while True:
            try:
                res = await asyncio.get_event_loop().run_in_executor(
                    None, lambda: security_monitor_scan(interval_min))
                for alert in (res or {}).get("alerts", []):
                    self.ui.write_log(f"🛡️ GÜVENLİK: {alert}")
                    try:
                        from remote.telegram_remote import get_instance
                        remote = get_instance()
                        if remote is not None:
                            await asyncio.get_event_loop().run_in_executor(
                                None, lambda a=alert: remote.notify_owner(f"🛡️ Güvenlik uyarısı: {a}"))
                    except Exception:
                        pass
                    if self.session is not None:
                        text = (f"[SİSTEM: GÜVENLİK UYARISI] Kullanıcıyı şimdi kısaca ve sakin bir dille uyar: "
                                f"\"{alert}\" Bunun bir BELİRTİ olduğunu, kesin kanıt olmadığını da ekle. "
                                "İstersen 'detaylı tarama yapayım mı, yoksa o IP'yi engelleyeyim mi' diye sor. "
                                "Araç çağırma, sadece söyle.")
                        try:
                            await self.session.send_client_content(
                                turns={"parts": [{"text": text}]}, turn_complete=True)
                        except Exception:
                            pass
            except Exception as exc:
                print(f"[ALEX] Güvenlik bekçisi hatası: {exc}")
            await asyncio.sleep(interval_min * 60)

    async def _play_audio(self):
        print("[ALEX] 🔊 Ses çalma başladı")
        stream = await asyncio.to_thread(
            pya.open,
            format=FORMAT, channels=CHANNELS,
            rate=RECV_SAMPLE_RATE, output=True,
        )
        try:
            while True:
                chunk = await self.audio_in_queue.get()
                if chunk is None:
                    # turn_complete sentinel — tum ses calindi, dinlemeye gec.
                    # stream.write veriyi ses kartinin tamponuna birakir; son kisim
                    # hala hoparlorden caliyor olabilir. Mikrofonu hemen acarsak ALEX
                    # kendi sesini duyar (yanki -> cift cevap / yarim kalan cumle).
                    if self.audio_in_queue.empty():
                        await asyncio.sleep(0.5)
                    if self.audio_in_queue.empty():
                        self.set_speaking(False)
                    continue
                self.set_speaking(True)
                await asyncio.to_thread(stream.write, chunk)
        except Exception as e:
            print(f"[ALEX] ❌ Ses: {e}")
            raise
        finally:
            self.set_speaking(False)
            stream.close()

    async def _speaking_watchdog(self):
        """Güvenlik ağı: Bir konuşma yarıda kesilirse (oturum kopması vb.) turn_complete
        sinyali hiç gelmeyebilir; bu durumda _is_speaking True takılır ve mikrofon sürekli
        susturulur → ALEX bir daha DUYMAZ. Ses kuyruğu uzun süre boşken konuşuyor işaretini
        otomatik temizle, böylece mikrofon tekrar açılır."""
        while True:
            await asyncio.sleep(2)
            try:
                with self._speaking_lock:
                    speaking = self._is_speaking
                q = self.audio_in_queue
                queue_empty = (q is None) or q.empty()
                if speaking and queue_empty:
                    self._speaking_idle_ticks += 1
                else:
                    self._speaking_idle_ticks = 0
                # ~10 sn boyunca 'konuşuyor' ama hiç ses yok → takılmış, serbest bırak.
                if self._speaking_idle_ticks >= 5:
                    self.set_speaking(False)
                    self._speaking_idle_ticks = 0
                    try:
                        self.ui.set_state("LISTENING")
                    except Exception:
                        pass
            except Exception:
                # Watchdog asla çökmemeli.
                self._speaking_idle_ticks = 0

    async def run(self):
        connect_attempts = 0
        while True:
            # Duraklatılmışsa bağlanma, bekle
            if self._paused:
                await asyncio.sleep(1)
                continue

            try:
                # Client'ı her bağlanışta yeniden oluştur ve anahtarı tazeden oku.
                # Böylece yeni girilen API anahtarı anında geçerli olur; ilk
                # deneme başarısız olsa bile otomatik tekrar (3sn) kendini onarır.
                client = genai.Client(
                    api_key=get_api_key(),
                    http_options={"api_version": "v1alpha"}
                )
                print("[ALEX] 🔌 Bağlanıyor...")
                self.ui.set_state("THINKING")
                config = self._build_config()
                live_tool_names = []
                for decl in TOOL_DECLARATIONS:
                    if isinstance(decl, dict) and decl.get("name"):
                        live_tool_names.append(str(decl.get("name")))
                required_tools = [
                    "system_volume",
                    "media_control",
                    "window_control",
                    "web_research",
                    "save_telegram_contact",
                    "send_telegram_message",
                    "send_whatsapp_message",
                    "open_in_editor",
                ]
                missing_tools = [name for name in required_tools if name not in set(live_tool_names)]
                self._write_routing_trace(
                    {
                        "USER_TEXT": "",
                        "SELECTED_TOOL": "TOOL_AVAILABILITY_CHECK",
                        "RAW_TOOL_ARGS": {},
                        "NORMALIZED_ARGS": {},
                        "DISPATCH_BRANCH": "session_init",
                        "ACTION_RESULT": "ok" if not missing_tools else "missing_tools",
                        "FINAL_TOOL_OUTCOME": {
                            "available_tools": live_tool_names,
                            "required_tools": required_tools,
                            "missing_tools": missing_tools,
                        },
                        "INVOCATION": "session_init",
                    }
                )

                async with (
                    client.aio.live.connect(model=LIVE_MODEL, config=config) as session,
                    asyncio.TaskGroup() as tg,
                ):
                    self.session        = session
                    self._loop          = asyncio.get_event_loop()
                    self.audio_in_queue = asyncio.Queue()
                    self.out_queue      = asyncio.Queue(maxsize=10)

                    print("[ALEX] ✅ Bağlandı.")
                    connect_attempts = 0          # başarılı bağlantı → sayaç sıfırla
                    self.ui.set_state("LISTENING")
                    self.ui.write_log("SYS: ALEX hazır. Dinliyorum...")

                    tg.create_task(self._send_realtime())
                    tg.create_task(self._listen_audio())
                    tg.create_task(self._receive_audio())
                    tg.create_task(self._play_audio())
                    tg.create_task(self._stream_webcam_frames())
                    tg.create_task(self._update_ui_webcam_preview())
                    tg.create_task(self._reminder_watcher())
                    tg.create_task(self._speaking_watchdog())
                    tg.create_task(self._security_watcher())
                    tg.create_task(self._brief_watcher())

            except Exception as e:
                print(f"[ALEX] ⚠️ {e}")
                traceback.print_exc()
                self.set_speaking(False)
                self._speaking_idle_ticks = 0
                # Webcam akışını durdur — yeni session'da yeniden başlayacak
                if self._webcam_streamer.is_active:
                    self._webcam_streamer.stop()
                    self.ui.set_webcam_active(False)

                connect_attempts += 1
                # Oturum devamlılık tanıtıcısı eskimiş olabilir; üst üste başarısızlıkta
                # temiz (tanıtıcısız) oturuma düş, yoksa kötü tanıtıcı bağlanmayı kilitler.
                if connect_attempts >= 2 and self._session_resume_handle:
                    self._session_resume_handle = None
                # İlk birkaç deneme sessiz: yeni girilen API anahtarı Google
                # tarafında saniyeler içinde aktifleşebilir. Kullanıcıya hemen
                # "hatalı anahtar" göstermeyip kısa aralıkla otomatik tekrar dene.
                if connect_attempts <= 3:
                    self.ui.set_state("INITIALISING")
                    print(f"[ALEX] 🔄 Bağlanmayı tekrar deniyor ({connect_attempts}/3)...")
                    await asyncio.sleep(2)
                else:
                    self.ui.write_log(
                        f"ERR: ALEX baglanamiyor — API anahtarini ve internet "
                        f"baglantisini kontrol et. ({e})"
                    )
                    self.ui.set_state("ERROR")
                    print("[ALEX] 🔄 5 saniyede yeniden bağlanıyor...")
                    await asyncio.sleep(5)


def _acquire_single_instance_lock():
    """Tek kopya kilidi: ALEX zaten açıksa ikinci kopya çalışmasın (yoksa iki ses
    aynı anda cevap verir). 127.0.0.1'de sabit bir portu tutarak çalışır; port
    doluysa başka bir ALEX zaten çalışıyor demektir."""
    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", 49237))
        s.listen(1)
        return s  # referansı canlı tut (process kapanınca serbest kalır)
    except OSError:
        try:
            s.close()
        except Exception:
            pass
        return None


def main():
    if os.environ.get("TERM_PROGRAM") == "vscode":
        print("[ALEX] VS Code icinden baslatildi.")

    # Zaten açık bir ALEX varsa ikinciyi açma (çift ses sorununu önler).
    _instance_lock = _acquire_single_instance_lock()
    if _instance_lock is None:
        print("[ALEX] Zaten çalışan bir ALEX var; ikinci kopya açılmadı.")
        try:
            import tkinter as _tk
            from tkinter import messagebox as _mb
            _r = _tk.Tk(); _r.withdraw()
            _mb.showinfo("ALEX", "ALEX zaten açık.\nİkinci bir kopya açılmadı (yoksa iki ses aynı anda konuşur).")
            _r.destroy()
        except Exception:
            pass
        return

    ui = JarvisUI()

    def runner():
        ui.wait_for_api_key()
        jarvis = JarvisLive(ui)
        # Telefon bağlantısı / uzaktan kontrol.
        # Önce GERÇEK HESAP (Telethon) — kuruluysa onu kullan; yoksa bot'a düş.
        try:
            from remote import telegram_remote as _tgr
            _log = lambda m: (print(f"[ALEX] {m}"), ui.write_log(m))
            _common = dict(
                execute_tool=jarvis.execute_tool_sync,
                build_system_prompt=jarvis._system_text,
                tool_declarations=TOOL_DECLARATIONS,
                log=_log,
            )
            started = False
            try:
                from remote.telegram_user import TelegramUserRemote
                user_remote = TelegramUserRemote(**_common)
                if user_remote.enabled:
                    _tgr.set_instance(user_remote)
                    user_remote.start()
                    started = True
            except Exception as exc:
                print(f"[ALEX] Telegram hesabı bağlantısı başlatılamadı: {exc}")
            if not started:
                bot = _tgr.TelegramRemote(**_common)
                if bot.enabled:
                    _tgr.set_instance(bot)
                    bot.start()
        except Exception as exc:
            print(f"[ALEX] Telegram uzaktan kontrol başlatılamadı: {exc}")
        try:
            asyncio.run(jarvis.run())
        except KeyboardInterrupt:
            print("\n🔴 Kapatılıyor...")

    threading.Thread(target=runner, daemon=True).start()

    # Çift alkış ile uyandırma (Windows bonus): pencereyi öne getirir. Çevresel
    # ses veya JARVIS'in kendi sesi mikrofona girince yanlış tetiklenip pencereyi
    # sürekli öne çıkarabildiği için varsayılan KAPALI. İstersen True yap.
    ENABLE_CLAP_WAKE = False
    if ENABLE_CLAP_WAKE and WakeGestureListener is not None:
        try:
            wake_listener = WakeGestureListener(on_wake=ui.wake_up)
            wake_listener.start()
        except Exception as exc:
            print(f"[Wake] Alkış dinleyici başlatılamadı: {exc}")

    ui.root.mainloop()

    # Pencere kapandığında SÜRECİ tamamen sonlandır. Yoksa arka plandaki iş
    # parçacıkları (asyncio/mikrofon/ses) pythonw.exe'yi görünmez şekilde ayakta
    # tutup, bir dahaki açılışta "iki ses" sorununa yol açabiliyor.
    try:
        print("[ALEX] Pencere kapandı, çıkılıyor.")
    finally:
        os._exit(0)


if __name__ == "__main__":
    main()
