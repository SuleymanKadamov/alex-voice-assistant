"""Control the currently playing media (pause/resume/next/previous).

How it works:
- Windows audio sessions (via pycaw) tell us which apps are producing sound.
  An "active" session (state == 1) means audio is playing right now.
- The action itself is a global media key (VK_MEDIA_PLAY_PAUSE etc.), which
  Chrome/YouTube, Spotify, Edge and most players handle.
- Verification compares active sessions before and after the key press.

Important rules:
- pause/stop: only send the key if something is actually playing; otherwise
  play/pause would START playback.
- resume/play: when paused there is NO active session, so we must not require
  one. If something is already playing we do nothing (the key would pause it).
"""
from __future__ import annotations

import ctypes
import time
from typing import Any

from core.tool_outcome import outcome_failure, outcome_success

try:
    from pycaw.pycaw import AudioUtilities  # type: ignore
    HAS_PYCAW = True
except Exception:
    HAS_PYCAW = False

user32 = ctypes.windll.user32

VK_MEDIA_NEXT_TRACK = 0xB0
VK_MEDIA_PREV_TRACK = 0xB1
VK_MEDIA_STOP = 0xB2
VK_MEDIA_PLAY_PAUSE = 0xB3

# Our own process plays SFX through pycaw sessions too; ignore it.
_IGNORED_PROCESSES = {"python.exe", "pythonw.exe", "audiodg.exe"}


def _ensure_com() -> None:
    """Tools run in worker threads (run_in_executor); COM must be initialized per thread."""
    try:
        ctypes.windll.ole32.CoInitializeEx(None, 0x2)  # COINIT_APARTMENTTHREADED
    except Exception:
        pass


def _audio_sessions() -> tuple[list[dict[str, Any]], str]:
    """Return (sessions, error). Each session: process_name, state, active."""
    if not HAS_PYCAW:
        return [], "pycaw_missing"
    _ensure_com()
    sessions: list[dict[str, Any]] = []
    try:
        for sess in AudioUtilities.GetAllSessions():
            process_name = ""
            try:
                if sess.Process:
                    process_name = str(sess.Process.name())
            except Exception:
                process_name = ""
            if not process_name or process_name.lower() in _IGNORED_PROCESSES:
                continue
            try:
                state = int(sess.State)
            except Exception:
                state = None
            sessions.append({"process_name": process_name, "state": state, "active": state == 1})
    except Exception as exc:
        return [], f"{type(exc).__name__}: {exc}"
    return sessions, ""


def _active(sessions: list[dict[str, Any]]) -> list[str]:
    return sorted({s["process_name"] for s in sessions if s.get("active")})


def _send_vk(vk_code: int) -> bool:
    try:
        user32.keybd_event(vk_code, 0, 0, 0)
        user32.keybd_event(vk_code, 0, 2, 0)
        return True
    except Exception:
        return False


def _wait_for(predicate, timeout: float = 2.5, step: float = 0.25) -> tuple[bool, list[dict[str, Any]]]:
    """Poll audio sessions until predicate(active_names) is true or timeout."""
    deadline = time.time() + timeout
    sessions: list[dict[str, Any]] = []
    while True:
        sessions, _err = _audio_sessions()
        if predicate(_active(sessions)):
            return True, sessions
        if time.time() >= deadline:
            return False, sessions
        time.sleep(step)


def control_media(action: str) -> dict:
    requested = str(action or "").strip().lower()
    aliases = {"prev": "previous", "play_pause": "toggle", "continue": "resume", "unpause": "resume"}
    requested = aliases.get(requested, requested)
    if requested not in {"play", "pause", "resume", "stop", "next", "previous", "toggle"}:
        return outcome_failure("Unknown media action", {"requested_action": requested})

    before, err = _audio_sessions()
    active_before = _active(before)
    evidence: dict[str, Any] = {
        "requested_action": requested,
        "active_before": active_before,
        "sessions_before": before,
    }
    if err:
        evidence["session_error"] = err

    # ---- pause / stop -------------------------------------------------------
    if requested in {"pause", "stop"}:
        if err and not before:
            # Cannot see sessions -> do not blindly press play/pause (could start music).
            return outcome_failure("Medya oturumları okunamadı; durdurma komutu gönderilmedi.", evidence, result="BLOCKED", verified=False)
        if not active_before:
            return outcome_failure("Şu an çalan bir medya yok.", evidence, result="NOTHING_PLAYING", verified=True)
        # Most players (YouTube in Chrome, Spotify) handle PLAY_PAUSE reliably; STOP often ignored.
        sent = _send_vk(VK_MEDIA_PLAY_PAUSE)
        evidence["key_sent"] = "PLAY_PAUSE" if sent else ""
        if not sent:
            return outcome_failure("Medya tuşu gönderilemedi.", evidence, result="FAIL", verified=False)
        ok, after = _wait_for(lambda names: len(names) < len(active_before) or not names, timeout=4.0)
        evidence["active_after"] = _active(after)
        if ok:
            return outcome_success("Medya duraklatıldı.", evidence, verified=True)
        return outcome_success(
            "Duraklatma tuşu gönderildi ama sesin kesildiği doğrulanamadı.",
            evidence, verified=False, confidence="LOW",
        )

    # ---- resume / play ------------------------------------------------------
    if requested in {"resume", "play"}:
        if active_before:
            return outcome_success("Medya zaten çalıyor.", evidence, verified=True)
        sent = _send_vk(VK_MEDIA_PLAY_PAUSE)
        evidence["key_sent"] = "PLAY_PAUSE" if sent else ""
        if not sent:
            return outcome_failure("Medya tuşu gönderilemedi.", evidence, result="FAIL", verified=False)
        ok, after = _wait_for(lambda names: len(names) > 0, timeout=3.0)
        evidence["active_after"] = _active(after)
        if ok:
            return outcome_success("Medya devam ettirildi.", evidence, verified=True)
        return outcome_success(
            "Devam tuşu gönderildi ama sesin başladığı doğrulanamadı. Duraklatılmış bir oynatıcı açık olmayabilir.",
            evidence, verified=False, confidence="LOW",
        )

    # ---- toggle / next / previous -------------------------------------------
    vk = {"toggle": VK_MEDIA_PLAY_PAUSE, "next": VK_MEDIA_NEXT_TRACK, "previous": VK_MEDIA_PREV_TRACK}[requested]
    sent = _send_vk(vk)
    evidence["key_sent"] = requested if sent else ""
    if not sent:
        return outcome_failure("Medya tuşu gönderilemedi.", evidence, result="FAIL", verified=False)
    time.sleep(0.8)
    after, _ = _audio_sessions()
    evidence["active_after"] = _active(after)
    if requested == "toggle" and bool(active_before) != bool(evidence["active_after"]):
        return outcome_success("Medya oynat/duraklat değiştirildi.", evidence, verified=True)
    # next/previous cannot be verified via audio sessions (sound keeps playing).
    return outcome_success(
        "Medya komutu gönderildi; sonuç ses oturumlarından doğrulanamıyor.",
        evidence, verified=False, confidence="MEDIUM",
    )
