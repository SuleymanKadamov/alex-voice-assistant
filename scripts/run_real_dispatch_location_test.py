import asyncio
import time
from pathlib import Path
import sys

ROOT = str(Path(__file__).resolve().parents[1])
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from main import JarvisLive
from agents.known_folders import get_known_folder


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


class FC:
    def __init__(self, name, args, fc_id="dispatch-test"):
        self.name = name
        self.args = args
        self.id = fc_id


async def run_once(location: str):
    live = JarvisLive(DummyUI())
    ts = int(time.time())
    fname = f"ALEX_REAL_{location.upper()}_TEST_{ts}.txt"
    content = f"Alex {location} test yazisi"

    fc = FC(
        "save_text_file",
        {
            "filename": fname,
            "content": content,
            "location": location,
            "overwrite": False,
        },
        fc_id=f"{location}-id",
    )

    resp = await live._execute_tool(fc)
    payload = resp.response or {}
    tool_outcome = payload.get("tool_outcome") or {}
    evidence = tool_outcome.get("evidence") or {}

    abs_path = evidence.get("absolute_path", "")
    target = Path(abs_path) if abs_path else None

    print(f"[{location}] tool selected: save_text_file")
    print(f"[{location}] requested_location: {evidence.get('requested_location')}")
    print(f"[{location}] resolved_directory: {evidence.get('resolved_directory')}")
    print(f"[{location}] absolute_path: {abs_path}")
    print(f"[{location}] exists: {evidence.get('exists')}")
    print(f"[{location}] verified: {tool_outcome.get('verified')}")

    resolved_expected = Path(get_known_folder(location)).resolve()
    if target and target.exists():
        actual_content = target.read_text(encoding="utf-8")
        print(f"[{location}] content_match: {actual_content == content}")
        print(f"[{location}] parent_matches_known_folder: {target.parent.resolve() == resolved_expected}")
        target.unlink()
        print(f"[{location}] cleanup: removed {target}")
    else:
        print(f"[{location}] cleanup: no file removed")


async def main():
    await run_once("desktop")
    await run_once("documents")


if __name__ == "__main__":
    asyncio.run(main())
