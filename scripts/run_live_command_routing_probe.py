import asyncio
import json
import sys
import time
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:
    import pyaudio  # noqa: F401
except Exception:
    mod = ModuleType("pyaudio")
    mod.paInt16 = 8
    class _PyAudio:
        def open(self, *args, **kwargs):
            class _S:
                def read(self, n, exception_on_overflow=False):
                    return b""
                def write(self, chunk):
                    return None
                def close(self):
                    return None
            return _S()
    mod.PyAudio = _PyAudio
    sys.modules["pyaudio"] = mod

from google import genai
from google.genai import types
from main import JarvisLive, LIVE_MODEL, get_api_key

COMMANDS = [
    "Sesi yüzde 30 yap.",
    "Sesi kapat.",
    "Sessizden çıkar.",
    "Şarkıyı durdur.",
    "Devam ettir.",
    "Chrome'u kapat.",
    "OpenAI hakkında araştır.",
    "Telegram için @example kullanıcısını kaydet.",
    "Telegram'da @example'a merhaba gönder.",
    "WhatsApp'tan X'e merhaba gönder.",
]


class DummyUI:
    muted = False
    def set_state(self, _):
        return None
    def play_success_sfx(self):
        return None
    def write_log(self, _):
        return None
    def write_debug(self, _, level="INFO"):
        return None
    def mark_user_activity(self, _):
        return None
    def set_webcam_active(self, _):
        return None
    def focus_panel(self, _, duration_ms=0):
        return None
    def update_webcam_preview(self, _):
        return None


async def run_one(client, command_text: str):
    row = {
        "command": command_text,
        "selected_tool": "NO_TOOL_SELECTED",
        "raw_tool_args": {},
        "normalized_args": {},
        "dispatcher_branch": "none",
        "action_called": "none",
        "result": "",
        "failed_reason": "",
        "assistant_text": "",
        "execution_skipped": False,
    }

    live = JarvisLive(DummyUI())
    config = live._build_config()

    async with client.aio.live.connect(model=LIVE_MODEL, config=config) as session:
        live.session = session
        live._loop = asyncio.get_event_loop()

        await session.send_client_content(turns={"parts": [{"text": command_text}]}, turn_complete=True)

        out_buf: list[str] = []
        turn_complete_seen = False
        async for response in session.receive():
            if response.tool_call:
                function_responses = []
                for fc in response.tool_call.function_calls:
                    row["selected_tool"] = str(fc.name)
                    row["raw_tool_args"] = dict(fc.args or {})
                    row["normalized_args"] = live._normalize_tool_args(row["selected_tool"], row["raw_tool_args"])

                    risky_send = row["selected_tool"] in {"send_telegram_message", "send_whatsapp_message"} and bool(row["normalized_args"].get("send_now", False))
                    if risky_send:
                        row["execution_skipped"] = True
                        row["failed_reason"] = "Safe-boundary: send_now=true send skipped"
                        function_responses.append(
                            types.FunctionResponse(
                                id=fc.id,
                                name=fc.name,
                                response={"result": "Skipped by routing probe for safety."},
                            )
                        )
                        continue

                    fr = await live._execute_tool(fc, user_text=command_text, invocation="live_routing_probe")
                    function_responses.append(fr)

                    payload = fr.response or {}
                    row["action_called"] = str(fc.name)
                    row["result"] = str(payload.get("result") or "")
                    outcome = payload.get("tool_outcome")
                    if isinstance(outcome, dict):
                        evidence = outcome.get("evidence") or {}
                        row["dispatcher_branch"] = str(evidence.get("requested_action") or f"{fc.name}:{row['normalized_args'].get('action', '')}")
                        if not bool(outcome.get("success", False)):
                            row["failed_reason"] = str(outcome.get("error") or outcome.get("result") or "")

                await session.send_tool_response(function_responses=function_responses)

            if response.server_content:
                sc = response.server_content
                if sc.output_transcription and sc.output_transcription.text:
                    t = str(sc.output_transcription.text).strip()
                    if t:
                        out_buf.append(t)
                if sc.turn_complete:
                    if turn_complete_seen:
                        break
                    turn_complete_seen = True
                    if row["selected_tool"] == "NO_TOOL_SELECTED":
                        await asyncio.sleep(0.8)
                    else:
                        break

        row["assistant_text"] = " ".join(out_buf).strip()

    return row


async def main():
    api_key = get_api_key()
    if not api_key:
        raise RuntimeError("Gemini API key missing")

    client = genai.Client(api_key=api_key, http_options={"api_version": "v1alpha"})
    rows = []
    for cmd in COMMANDS:
        row = await run_one(client, cmd)
        if row.get("selected_tool") == "NO_TOOL_SELECTED":
            await asyncio.sleep(0.4)
            retry = await run_one(client, cmd)
            if retry.get("selected_tool") != "NO_TOOL_SELECTED":
                retry["retried"] = True
                row = retry
        rows.append(row)

    payload = {
        "started_at": time.time(),
        "commands_total": len(rows),
        "commands": rows,
    }

    out = ROOT / "logs" / "live_command_routing_probe_report.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    print(f"Report written: {out}")


if __name__ == "__main__":
    asyncio.run(main())
