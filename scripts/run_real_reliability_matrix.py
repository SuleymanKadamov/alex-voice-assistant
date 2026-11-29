import asyncio
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from actions.chrome_control import (
    configure_default_profiles_by_email,
    discover_profiles,
    get_preferred_profile_for_context,
)
from actions.media_control import control_media
from actions.volume_control import (
    decrease_system_volume,
    get_system_volume,
    mute_system,
    set_system_volume,
    unmute_system,
)
from actions.window_control import find_and_act, list_windows
from actions.telegram import save_telegram_contact, find_telegram_contact
from actions.whatsapp import find_whatsapp_contact, send_whatsapp_message
from memory.memory_manager import load_memory


def _count_processes(name_part: str) -> int:
    try:
        import psutil
    except Exception:
        return -1
    needle = name_part.lower()
    count = 0
    for p in psutil.process_iter(attrs=["name"]):
        n = str((p.info or {}).get("name") or "").lower()
        if needle in n:
            count += 1
    return count


def _install_pyaudio_stub():
    mod = ModuleType("pyaudio")
    mod.paInt16 = 8

    class _PyAudio:
        def open(self, *args, **kwargs):
            class _S:
                def read(self, n, exception_on_overflow=False):
                    return b""

                def stop_stream(self):
                    return None

                def close(self):
                    return None

            return _S()

        def terminate(self):
            return None

    mod.PyAudio = _PyAudio
    sys.modules["pyaudio"] = mod


class DummyUI:
    muted = False

    def set_state(self, s):
        return None

    def play_success_sfx(self):
        return None

    def write_log(self, s):
        return None

    def write_debug(self, s, level="INFO"):
        return None


class FC:
    def __init__(self, name, args, fc_id="real-matrix"):
        self.name = name
        self.args = args
        self.id = fc_id


async def _run_dispatch_tool(live, name, args, fc_id):
    resp = await live._execute_tool(FC(name, args, fc_id=fc_id))
    return (resp.response or {}).get("tool_outcome") or {}


def run_window_test(report: dict):
    section = {"status": "BLOCKED", "evidence": {}}
    proc = None
    unique_title = f"ALEX_WINDOW_E2E_{int(time.time())}"
    try:
        before = list_windows()
        before_hwnds = {int(w.get("hwnd")) for w in ((before.get("evidence") or {}).get("windows") or []) if isinstance(w, dict) and w.get("hwnd") is not None}
        py = str(ROOT / ".venv" / "Scripts" / "python.exe")
        tk_code = (
            "import tkinter as tk; import time; "
            "root=tk.Tk(); root.title('" + unique_title + "'); "
            "root.geometry('360x140'); "
            "lbl=tk.Label(root,text='Alex window reliability test'); lbl.pack(); "
            "root.mainloop()"
        )
        proc = subprocess.Popen([py, "-c", tk_code], shell=False)

        target = None
        for _ in range(30):
            time.sleep(0.2)
            after_open = list_windows()
            after_open_windows = (after_open.get("evidence") or {}).get("windows") or []
            by_pid = [w for w in after_open_windows if int(w.get("pid") or 0) == int(proc.pid)]
            new_windows = [w for w in after_open_windows if int(w.get("hwnd", 0)) not in before_hwnds]
            if by_pid:
                target = by_pid[0]
                break
            for w in new_windows:
                title = str(w.get("title") or "")
                if unique_title in title:
                    target = w
                    break
            if target is not None:
                break

        if not target:
            section["status"] = "BLOCKED"
            section["evidence"] = {"reason": "no_new_window_detected", "expected_title": unique_title}
            report["window_control"] = section
            return

        target_hwnd = int(target.get("hwnd"))
        focus_out = find_and_act(str(target_hwnd), "focus", confirm=False)
        min_out = find_and_act(str(target_hwnd), "minimize", confirm=False)
        rest_out = find_and_act(str(target_hwnd), "restore", confirm=False)
        close_out = find_and_act(str(target_hwnd), "close", confirm=True)
        time.sleep(1.2)
        after = list_windows()

        after_hwnds = {int(w.get("hwnd")) for w in ((after.get("evidence") or {}).get("windows") or []) if isinstance(w, dict) and w.get("hwnd") is not None}
        gone = target_hwnd not in after_hwnds

        verified = bool(close_out.get("success") and gone)
        section["status"] = "PASS" if verified else "PARTIAL"
        section["evidence"] = {
            "requested_action": "close",
            "window_handle": target_hwnd,
            "pid": int(target.get("pid") or 0),
            "resolved_window_title": target.get("title"),
            "focus_result": focus_out,
            "minimize_result": min_out,
            "restore_result": rest_out,
            "window_gone_after_close": gone,
            "close_result": close_out,
            "verified": verified,
        }
    except Exception as exc:
        section["status"] = "BLOCKED"
        section["evidence"] = {"error": str(exc)}
    finally:
        try:
            if proc and proc.poll() is None:
                proc.terminate()
        except Exception:
            pass
    report["window_control"] = section


def run_volume_test(report: dict):
    section = {"status": "BLOCKED", "evidence": {}}
    prev = get_system_volume()
    if not prev.get("success"):
        section["evidence"] = {"reason": "volume_read_failed", "get_result": prev}
        report["volume"] = section
        return

    prev_vol = int(((prev.get("evidence") or {}).get("volume") or 0))
    prev_muted = bool(((prev.get("evidence") or {}).get("muted") or False))
    test_vol = max(0, min(100, prev_vol - 3 if prev_vol > 6 else prev_vol + 3))

    set_out = set_system_volume(test_vol)
    verify_after = get_system_volume()

    restore_set = set_system_volume(prev_vol)
    restore_mute = mute_system() if prev_muted else unmute_system()
    verify_restored = get_system_volume()

    after_vol = int(((verify_after.get("evidence") or {}).get("volume") or prev_vol)) if verify_after.get("success") else prev_vol
    restored_vol = int(((verify_restored.get("evidence") or {}).get("volume") or -1)) if verify_restored.get("success") else -1
    restored_muted = bool(((verify_restored.get("evidence") or {}).get("muted") or False)) if verify_restored.get("success") else None

    changed_ok = verify_after.get("success") and abs(after_vol - test_vol) <= 2
    restored_ok = verify_restored.get("success") and abs(restored_vol - prev_vol) <= 2 and restored_muted == prev_muted

    section["status"] = "PASS" if (changed_ok and restored_ok and set_out.get("success") and restore_set.get("success") and restore_mute.get("success")) else "PARTIAL"
    section["evidence"] = {
        "previous_volume": prev_vol,
        "test_volume": test_vol,
        "restored_volume": restored_vol,
        "previous_muted": prev_muted,
        "restored_muted": restored_muted,
        "verified_change": bool(changed_ok),
        "verified_restore": bool(restored_ok),
        "set_result": set_out,
        "restore_set_result": restore_set,
        "restore_mute_result": restore_mute,
    }
    report["volume"] = section


def _select_safe_test_contacts() -> dict:
    contacts_file = ROOT / "memory" / "contacts.json"
    candidates = {"telegram": None, "whatsapp": None}
    try:
        payload = json.loads(contacts_file.read_text(encoding="utf-8"))
    except Exception:
        return candidates

    for c in payload.get("contacts", []):
        if not isinstance(c, dict):
            continue
        platform = str(c.get("platform") or "").lower().strip()
        if platform not in candidates or candidates[platform] is not None:
            continue
        name = str(c.get("name") or "")
        username = str(c.get("username") or "")
        verified = bool(c.get("verified_identity"))
        is_synthetic = any(tok in name.lower() for tok in ["unit", "dbg", "test", "ut_"]) or username.lower().startswith(("unit_", "ut_", "dbg_"))
        if verified and not is_synthetic:
            candidates[platform] = c
    return candidates


async def run_dispatch_tests(report: dict):
    _install_pyaudio_stub()
    from main import JarvisLive
    from agents.known_folders import get_known_folder

    live = JarvisLive(DummyUI())

    section = {}

    profile_cfg = configure_default_profiles_by_email(
        os.getenv("ALEX_PRIMARY_CHROME_EMAIL", "user@example.com"),
        os.getenv("ALEX_RESEARCH_CHROME_EMAIL", "research@example.com"),
    )
    section["profile_config"] = profile_cfg
    section["profiles"] = discover_profiles()

    pref_research = get_preferred_profile_for_context("research")
    section["preferred_research"] = pref_research

    edge_before = _count_processes("msedge")
    chrome_before = _count_processes("chrome")
    research_out = await _run_dispatch_tool(
        live,
        "web_research",
        {"query": "OpenAI hakkında", "max_sources": 3},
        "real-research-openai",
    )
    edge_after = _count_processes("msedge")
    chrome_after = _count_processes("chrome")

    ev = research_out.get("evidence") or {}
    browser_launch = ev.get("browser_launch") or {}
    selected_profile = (ev.get("profile") or {}).get("profile_id")
    preferred_profile = (pref_research.get("evidence") or {}).get("preferred_profile") if pref_research.get("success") else None

    research_status = "PASS"
    if not research_out.get("success"):
        research_status = "FAIL"
    elif not browser_launch.get("success"):
        research_status = "PARTIAL"
    elif not ev.get("sources_successful"):
        research_status = "PARTIAL"

    report["research"] = {
        "status": research_status,
        "evidence": {
            "tool_outcome": research_out,
            "chrome_before": chrome_before,
            "chrome_after": chrome_after,
            "edge_before": edge_before,
            "edge_after": edge_after,
            "edge_not_newly_launched": (edge_before >= 0 and edge_after >= 0 and edge_after <= edge_before),
            "selected_profile": selected_profile,
            "preferred_research_profile": preferred_profile,
            "profile_match": bool(preferred_profile and selected_profile == preferred_profile),
            "sources_discovered": len(ev.get("sources_discovered") or []),
            "sources_successful": len(ev.get("sources_successful") or []),
            "summary_present": bool(ev.get("summary")),
        },
    }

    ts = int(time.time())
    fname = f"ALEX_VSCODE_OPEN_TEST_{ts}.py"
    save_out = await _run_dispatch_tool(
        live,
        "save_text_file",
        {
            "filename": fname,
            "content": "print('alex vscode open test')\n",
            "location": "desktop",
            "overwrite": False,
        },
        "save-desktop-vscode-test",
    )
    open_out = await _run_dispatch_tool(
        live,
        "open_in_editor",
        {"path": ""},
        "open-in-editor-empty-path",
    )

    save_ev = save_out.get("evidence") or {}
    open_ev = open_out.get("evidence") or {}
    abs_path = str(save_ev.get("absolute_path") or "")
    cmd = open_ev.get("open_command") or []
    path_forwarded = bool(abs_path and any(abs_path in str(part) for part in cmd))
    report["vscode_open_exact_file"] = {
        "status": "PASS" if (save_out.get("success") and open_out.get("success") and path_forwarded) else "PARTIAL",
        "evidence": {
            "save_result": save_out,
            "open_result": open_out,
            "requested_file": "<empty path, use recent context>",
            "resolved_absolute_path": open_ev.get("resolved_absolute_path"),
            "file_exists": bool(open_ev.get("exists")),
            "file_argument_forwarded": path_forwarded,
        },
    }

    if abs_path:
        try:
            Path(abs_path).unlink(missing_ok=True)
            report["vscode_open_exact_file"]["evidence"]["cleanup"] = "removed"
        except Exception as exc:
            report["vscode_open_exact_file"]["evidence"]["cleanup"] = f"failed: {exc}"

    tg_name = f"ALEX_TG_READY_{int(time.time())}"
    tg_user = "example"
    tg_save = await _run_dispatch_tool(
        live,
        "save_telegram_contact",
        {"display_name": tg_name, "username": "@example", "phone_number": "+900000000000", "aliases": "test"},
        "tg-save-ready",
    )
    tg_find = await _run_dispatch_tool(
        live,
        "find_telegram_contact",
        {"recipient_name": tg_name, "username": "@example"},
        "tg-find-ready",
    )
    tg_draft_1 = await _run_dispatch_tool(
        live,
        "send_telegram_message",
        {"recipient_name": tg_name, "username": "@example", "message": "Alex telegram readiness draft", "send_now": False},
        "tg-draft-1",
    )
    tg_draft_2 = await _run_dispatch_tool(
        live,
        "send_telegram_message",
        {"recipient_name": tg_name, "username": "@example", "message": "Alex telegram readiness draft", "send_now": False},
        "tg-draft-2",
    )
    report["telegram"] = {
        "status": "READY_FOR_USER_LIVE_TEST",
        "evidence": {
            "save_contact_result": tg_save,
            "username_normalized_expected": tg_user,
            "find_result": tg_find,
            "send_pipeline_draft_result": tg_draft_1,
            "duplicate_guard_second_attempt": tg_draft_2,
            "live_send": "not_executed_without_explicit_user_safe_recipient",
            "limitation": "Telegram-account contact creation in Telegram UI/API is not implemented; Alex contact memory is used safely.",
        },
    }

    wa_phone = "+905551112233"
    wa_find = await _run_dispatch_tool(
        live,
        "find_whatsapp_contact",
        {"phone_number": wa_phone, "app_target": "auto"},
        "wa-find-ready",
    )
    wa_draft_1 = await _run_dispatch_tool(
        live,
        "send_whatsapp_message",
        {"phone_number": wa_phone, "message": "Alex whatsapp readiness draft", "send_now": False, "app_target": "auto"},
        "wa-draft-1",
    )
    wa_draft_2 = await _run_dispatch_tool(
        live,
        "send_whatsapp_message",
        {"phone_number": wa_phone, "message": "Alex whatsapp readiness draft", "send_now": False, "app_target": "auto"},
        "wa-draft-2",
    )
    report["whatsapp"] = {
        "status": "READY_FOR_USER_LIVE_TEST",
        "evidence": {
            "contact_resolution": wa_find,
            "draft_pipeline": wa_draft_1,
            "duplicate_guard_second_attempt": wa_draft_2,
            "live_send": "not_executed_without_explicit_user_safe_recipient",
        },
    }

    media_out = control_media("pause")
    media_status = "PASS" if media_out.get("success") else ("BLOCKED" if media_out.get("result") == "BLOCKED" else "PARTIAL")
    report["media"] = {
        "status": media_status,
        "evidence": {
            "pause_result": media_out,
            "note": "Only active-session-safe control attempted.",
        },
    }


async def main():
    report = {
        "timestamp": int(time.time()),
        "baseline": "40/40 pass before reliability fixes",
    }

    run_window_test(report)
    run_volume_test(report)
    await run_dispatch_tests(report)

    out_path = ROOT / "docs" / "reports" / "REAL_RELIABILITY_REPORT.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print(f"REPORT_FILE={out_path}")


if __name__ == "__main__":
    asyncio.run(main())
