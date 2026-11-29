"""System volume control for Windows with safe fallbacks.

Attempts to use pycaw if available for precise get/set; otherwise falls back
to keyboard volume key simulation for set operations and best-effort read via
pycaw if available.
"""
from __future__ import annotations

import ctypes
import time
from core.tool_outcome import outcome_success, outcome_failure

try:
    from comtypes import CLSCTX_ALL  # type: ignore
    from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume  # type: ignore
    HAS_PYCAW = True
    PYCAW_IMPORT_ERROR = ""
except Exception as _imp_exc:
    HAS_PYCAW = False
    PYCAW_IMPORT_ERROR = f"{type(_imp_exc).__name__}: {_imp_exc}"

user32 = ctypes.windll.user32

_LAST_ERROR = ""


def _ensure_com() -> None:
    """Initialize COM for the current thread.

    main.py runs tools via run_in_executor (worker threads). comtypes only
    initializes COM for the thread that imported it, so pycaw calls from a
    worker thread fail with "CoInitialize has not been called" unless we
    initialize here. Calling it again on the same thread is harmless.
    """
    try:
        ctypes.windll.ole32.CoInitializeEx(None, 0x2)  # COINIT_APARTMENTTHREADED
    except Exception:
        pass


def _get_pycaw_volume():
    global _LAST_ERROR
    _ensure_com()
    try:
        speakers = AudioUtilities.GetSpeakers()
        volume = None
        # Newer pycaw exposes EndpointVolume directly.
        if hasattr(speakers, "EndpointVolume"):
            volume = speakers.EndpointVolume
        else:
            interface = speakers.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
            volume = ctypes.cast(interface, ctypes.POINTER(IAudioEndpointVolume))
        if volume is None:
            return None
        current = volume.GetMasterVolumeLevelScalar()
        muted = bool(volume.GetMute())
        _LAST_ERROR = ""
        return int(round(current * 100)), bool(muted), volume
    except Exception as exc:
        _LAST_ERROR = f"{type(exc).__name__}: {exc}"
        return None


def _endpoint_failure(extra: dict | None = None) -> dict:
    ev = dict(extra or {})
    if _LAST_ERROR:
        ev["endpoint_error"] = _LAST_ERROR
    return outcome_failure("Cannot access system volume endpoint.", ev)


def _set_scalar_and_verify(target_pct: int) -> dict:
    res = _get_pycaw_volume()
    if not res:
        return _endpoint_failure({"requested": int(target_pct)})
    prev_vol, prev_muted, volume = res
    pct = max(0, min(100, int(target_pct)))
    try:
        volume.SetMasterVolumeLevelScalar(pct / 100.0, None)
        time.sleep(0.12)
        after = _get_pycaw_volume()
        if not after:
            return outcome_failure("Volume set issued but verification read failed.", {"previous": {"volume": prev_vol, "muted": prev_muted}, "requested": pct}, result="UNVERIFIED")
        now_vol, now_muted, _ = after
        changed = (now_vol == pct) or (abs(now_vol - pct) <= 2)
        evidence = {
            "previous": {"volume": prev_vol, "muted": prev_muted},
            "requested": pct,
            "new": {"volume": now_vol, "muted": now_muted},
        }
        if changed:
            return outcome_success("Volume set", evidence, verified=True)
        return outcome_failure("Volume set verification mismatch.", evidence, result="UNVERIFIED", verified=False)
    except Exception as exc:
        return outcome_failure(f"Volume set failed: {exc}", {"requested": pct})


def get_system_volume() -> dict:
    if HAS_PYCAW:
        res = _get_pycaw_volume()
        if res:
            vol, muted, _ = res
            return outcome_success("Got volume", {"volume": vol, "muted": muted}, verified=True)
        return _endpoint_failure()
    # fallback: unknown
    return outcome_failure("Cannot read system volume without pycaw installed.", {})


def set_system_volume(percent: int) -> dict:
    pct = max(0, min(100, int(percent or 0)))
    if HAS_PYCAW:
        return _set_scalar_and_verify(pct)
    return outcome_failure("pycaw not installed; precise set operation unavailable.", {"requested": pct}, result="BLOCKED", verified=False)


def increase_system_volume(step: int = 5) -> dict:
    amount = max(1, int(step or 5))
    if not HAS_PYCAW:
        return outcome_failure("pycaw not installed; increase operation unavailable.", {"step": amount}, result="BLOCKED", verified=False)
    res = _get_pycaw_volume()
    if not res:
        return _endpoint_failure({"step": amount})
    current, muted, _ = res
    target = max(0, min(100, current + amount))
    out = _set_scalar_and_verify(target)
    ev = dict((out or {}).get("evidence") or {})
    ev.update({"action": "increase", "step": amount, "was_muted": muted})
    out["evidence"] = ev
    return out


def decrease_system_volume(step: int = 5) -> dict:
    amount = max(1, int(step or 5))
    if not HAS_PYCAW:
        return outcome_failure("pycaw not installed; decrease operation unavailable.", {"step": amount}, result="BLOCKED", verified=False)
    res = _get_pycaw_volume()
    if not res:
        return _endpoint_failure({"step": amount})
    current, muted, _ = res
    target = max(0, min(100, current - amount))
    out = _set_scalar_and_verify(target)
    ev = dict((out or {}).get("evidence") or {})
    ev.update({"action": "decrease", "step": amount, "was_muted": muted})
    out["evidence"] = ev
    return out


def mute_system() -> dict:
    if HAS_PYCAW:
        res = _get_pycaw_volume()
        if res:
            vol, muted, volume = res
            prev = {"volume": vol, "muted": muted}
            volume.SetMute(1, None)
            time.sleep(0.08)
            after = _get_pycaw_volume()
            if after:
                now_vol, now_muted, _ = after
                ev = {"previous": prev, "new": {"volume": now_vol, "muted": now_muted}}
                if now_muted:
                    return outcome_success("Muted", ev, verified=True)
                return outcome_failure("Mute verification failed", ev, result="UNVERIFIED", verified=False)
            return outcome_failure("Mute verification read failed", {"previous": prev}, result="UNVERIFIED", verified=False)
        return _endpoint_failure({"action": "mute"})
    return outcome_failure("pycaw not installed; mute operation unavailable.", {}, result="BLOCKED", verified=False)


def unmute_system() -> dict:
    if HAS_PYCAW:
        res = _get_pycaw_volume()
        if res:
            vol, muted, volume = res
            prev = {"volume": vol, "muted": muted}
            volume.SetMute(0, None)
            time.sleep(0.08)
            after = _get_pycaw_volume()
            if after:
                now_vol, now_muted, _ = after
                ev = {"previous": prev, "new": {"volume": now_vol, "muted": now_muted}}
                if not now_muted:
                    return outcome_success("Unmuted", ev, verified=True)
                return outcome_failure("Unmute verification failed", ev, result="UNVERIFIED", verified=False)
            return outcome_failure("Unmute verification read failed", {"previous": prev}, result="UNVERIFIED", verified=False)
        return _endpoint_failure({"action": "unmute"})
    return outcome_failure("pycaw not installed; unmute operation unavailable.", {}, result="BLOCKED", verified=False)


def toggle_mute_system() -> dict:
    if not HAS_PYCAW:
        return outcome_failure("pycaw not installed; toggle mute unavailable.", {}, result="BLOCKED", verified=False)
    res = _get_pycaw_volume()
    if not res:
        return _endpoint_failure({"action": "toggle"})
    prev_vol, prev_muted, volume = res
    try:
        volume.SetMute(0 if prev_muted else 1, None)
        time.sleep(0.08)
        after = _get_pycaw_volume()
        if not after:
            return outcome_failure("Toggle mute verification read failed", {"previous": {"volume": prev_vol, "muted": prev_muted}}, result="UNVERIFIED", verified=False)
        now_vol, now_muted, _ = after
        ev = {"previous": {"volume": prev_vol, "muted": prev_muted}, "new": {"volume": now_vol, "muted": now_muted}}
        if now_muted != prev_muted:
            return outcome_success("Mute toggled", ev, verified=True)
        return outcome_failure("Toggle mute verification failed", ev, result="UNVERIFIED", verified=False)
    except Exception as exc:
        return outcome_failure(f"Toggle mute failed: {exc}", {})
