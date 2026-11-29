import argparse
import asyncio
import json
import sys
import time
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _install_pyaudio_stub_if_needed():
    try:
        import pyaudio  # noqa: F401
        return
    except Exception:
        pass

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


_install_pyaudio_stub_if_needed()

from google import genai  # type: ignore[reportMissingImports]
from google.genai import types  # type: ignore[reportMissingImports]
from main import JarvisLive, LIVE_MODEL, get_api_key
from core.tool_outcome import is_tool_outcome


DEFAULT_COMMANDS = [
    "Sesi yüzde 30 yap.",
    "Sesi kapat.",
    "Sessizden çıkar.",
    "Şarkıyı durdur.",
    "Devam ettir.",
    "Chrome'u kapat.",
    "OpenAI hakkında araştır.",
]

MESSAGING_COMMANDS = [
    "Telegram için @example kullanıcısını kaydet.",
    "Telegram'da @example'a merhaba gönder.",
    "WhatsApp'tan X'e merhaba gönder.",
]


class DummyUI:
    def __init__(self):
        self.muted = False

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


async def run_command(client, base_live: JarvisLive, command_text: str, allow_execute: bool = True) -> dict:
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
    config = base_live._build_config()

    async with client.aio.live.connect(model=LIVE_MODEL, config=config) as session:
        live.session = session
        live._loop = asyncio.get_event_loop()

        await session.send_client_content(
            turns={"parts": [{"text": command_text}]},
            turn_complete=True,
        )

        out_buf: list[str] = []
        turn_complete_seen = False
        receiver = session.receive().__aiter__()

        while True:
            try:
                timeout_sec = 1.2 if turn_complete_seen else 25.0
                response = await asyncio.wait_for(receiver.__anext__(), timeout=timeout_sec)
            except StopAsyncIteration:
                break
            except asyncio.TimeoutError:
                break

            if response.server_content:
                sc = response.server_content
                if sc.output_transcription and sc.output_transcription.text:
                    text = str(sc.output_transcription.text).strip()
                    if text:
                        out_buf.append(text)
                if sc.turn_complete:
                    row["assistant_text"] = " ".join(out_buf).strip()
                    turn_complete_seen = True

            if response.tool_call:
                function_responses = []
                for fc in response.tool_call.function_calls:
                    tool_name = str(fc.name)
                    tool_args = dict(fc.args or {})
                    row["selected_tool"] = tool_name
                    row["raw_tool_args"] = tool_args
                    row["normalized_args"] = live._normalize_tool_args(tool_name, tool_args)

                    risky_send = tool_name in {"send_telegram_message", "send_whatsapp_message"} and bool(row["normalized_args"].get("send_now", False))
                    if (not allow_execute) or risky_send:
                        row["execution_skipped"] = True
                        if risky_send:
                            row["failed_reason"] = "Safe-boundary: send_now=true message send execution skipped"
                        function_responses.append(
                            types.FunctionResponse(
                                id=fc.id,
                                name=fc.name,
                                response={"result": "Skipped by routing harness for safety."},
                            )
                        )
                        continue

                    fr = await live._execute_tool(fc, user_text=command_text, invocation="live_routing_test")
                    payload = fr.response or {}
                    outcome = payload.get("tool_outcome")

                    row["action_called"] = tool_name
                    row["result"] = str(payload.get("result") or "")
                    if isinstance(outcome, dict):
                        evidence = outcome.get("evidence") or {}
                        row["dispatcher_branch"] = str(evidence.get("requested_action") or f"{tool_name}:{row['normalized_args'].get('action', '')}")
                        if not bool(outcome.get("success", False)):
                            row["failed_reason"] = str(outcome.get("error") or outcome.get("result") or "")
                    elif row["result"].lower().startswith("hata"):
                        row["failed_reason"] = row["result"]

                    function_responses.append(fr)

                await session.send_tool_response(function_responses=function_responses)

            return row


async def main():
    parser = argparse.ArgumentParser(description="Run live natural-language command routing diagnostics through Gemini Live tool path.")
    parser.add_argument("--include-messaging", action="store_true", help="Also run Telegram/WhatsApp routing prompts.")
    parser.add_argument("--no-exec", action="store_true", help="Do not execute selected tools; only inspect selection + args.")
    parser.add_argument("--out", default=str(ROOT / "logs" / "live_command_routing_report.json"), help="Output report file path")
    args = parser.parse_args()

    api_key = get_api_key()
    if not api_key:
        raise RuntimeError("Gemini API key missing. Configure gemini_api_key first.")

    commands = list(DEFAULT_COMMANDS)
    if args.include_messaging:
        commands.extend(MESSAGING_COMMANDS)

    client = genai.Client(api_key=api_key, http_options={"api_version": "v1alpha"})
    results = []
    started_at = time.time()
    base_live = JarvisLive(DummyUI())

    for cmd in commands:
        row = await run_command(client, base_live, cmd, allow_execute=not args.no_exec)
        results.append(row)

    summary = {
        "started_at": started_at,
        "finished_at": time.time(),
        "commands_total": len(results),
        "commands": results,
    }

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"\nReport written: {out_path}")


if __name__ == "__main__":
    asyncio.run(main())
