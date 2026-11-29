import asyncio
import sys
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
from main import JarvisLive, LIVE_MODEL, get_api_key

class DummyUI:
    muted = False
    def set_state(self, _): pass
    def play_success_sfx(self): pass
    def write_log(self, _): pass
    def write_debug(self, _, level="INFO"): pass
    def mark_user_activity(self, _): pass
    def set_webcam_active(self, _): pass
    def focus_panel(self, _, duration_ms=0): pass
    def update_webcam_preview(self, _): pass

async def main():
    client = genai.Client(api_key=get_api_key(), http_options={"api_version": "v1alpha"})
    live = JarvisLive(DummyUI())
    config = live._build_config()
    async with client.aio.live.connect(model=LIVE_MODEL, config=config) as session:
        await session.send_client_content(turns={"parts":[{"text":"Sesi yüzde 30 yap."}]}, turn_complete=True)
        i = 0
        async for response in session.receive():
            i += 1
            has_tool = bool(getattr(response, "tool_call", None))
            has_server = bool(getattr(response, "server_content", None))
            has_data = bool(getattr(response, "data", None))
            print("resp", i, "tool", has_tool, "server", has_server, "data", has_data)
            if has_tool:
                print("tool_call:", response.tool_call)
                break
            if has_server and getattr(response.server_content, "turn_complete", False):
                print("turn_complete reached")
                break

asyncio.run(main())
