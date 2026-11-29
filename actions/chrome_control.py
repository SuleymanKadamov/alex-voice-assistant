"""Chrome discovery, profile listing, and safe launch with profile support."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import List, Dict, Any
from core.tool_outcome import outcome_success, outcome_failure
from memory.memory_manager import load_memory, update_memory

try:
    import psutil
    HAS_PSUTIL = True
except Exception:
    HAS_PSUTIL = False


def _find_chrome_executable() -> str | None:
    # try common locations
    possible = [
        shutil.which("chrome"),
        shutil.which("chrome.exe"),
        os.path.join(os.environ.get("PROGRAMFILES", ""), "Google", "Chrome", "Application", "chrome.exe"),
        os.path.join(os.environ.get("PROGRAMFILES(X86)", ""), "Google", "Chrome", "Application", "chrome.exe"),
    ]
    for p in possible:
        if p and Path(p).exists():
            return str(Path(p))
    return None


def _chrome_user_data_dir() -> Path | None:
    local = os.environ.get("LOCALAPPDATA")
    if not local:
        return None
    p = Path(local) / "Google" / "Chrome" / "User Data"
    if p.exists():
        return p
    return None


def _read_local_state(user_data: Path) -> dict:
    local_state = user_data / "Local State"
    try:
        if local_state.exists():
            return json.loads(local_state.read_text(encoding="utf-8"))
    except Exception:
        pass
    return {}


def _is_chrome_running() -> bool:
    if not HAS_PSUTIL:
        return False
    try:
        for p in psutil.process_iter(attrs=["name"]):
            name = str((p.info or {}).get("name") or "").lower()
            if "chrome" in name:
                return True
    except Exception:
        return False
    return False


def _build_profile_rows(user_data: Path, local_json: dict) -> list[dict]:
    info_map = (local_json.get("profile", {}) or {}).get("info_cache", {})
    rows: list[dict] = []
    for child in user_data.iterdir():
        if not child.is_dir():
            continue
        if not child.name.startswith("Profile") and child.name != "Default":
            continue
        info = info_map.get(child.name, {}) if isinstance(info_map, dict) else {}
        display = info.get("name") or info.get("gaia") or child.name
        email = str(info.get("user_name") or "").strip() or None
        rows.append(
            {
                "profile_id": child.name,
                "directory_name": child.name,
                "display_name": display,
                "account_email": email,
                "is_running": _is_chrome_running(),
                "internal": {
                    "profile_dir": str(child),
                    "chrome_user_data_dir": str(user_data),
                },
            }
        )
    return rows


def discover_profiles_internal() -> Dict[str, Any]:
    user_data = _chrome_user_data_dir()
    exe = _find_chrome_executable()
    if not user_data:
        return outcome_failure("Chrome user data dir not found", {})

    local_json = _read_local_state(user_data)
    rows = _build_profile_rows(user_data, local_json)
    return outcome_success(
        "Profiles discovered",
        {
            "chrome_executable": exe,
            "chrome_user_data_dir": str(user_data),
            "profiles": rows,
        },
        verified=True,
    )


def discover_profiles() -> Dict[str, Any]:
    out = discover_profiles_internal()
    if not out.get("success"):
        return out
    ev = out.get("evidence") or {}
    internal_profiles = ev.get("profiles") or []
    user_profiles = []
    for row in internal_profiles:
        user_profiles.append(
            {
                "profile_id": row.get("profile_id"),
                "directory_name": row.get("directory_name"),
                "display_name": row.get("display_name"),
                "account_email": row.get("account_email"),
                "is_running": bool(row.get("is_running", False)),
            }
        )

    return outcome_success(
        "Profiles discovered",
        {
            "chrome_executable": ev.get("chrome_executable"),
            "user_data_dir": "available",
            "profiles": user_profiles,
        },
        verified=True,
    )


def open_chrome_profile(profile_dir: str | Path) -> Dict[str, Any]:
    exe = _find_chrome_executable()
    user_data = _chrome_user_data_dir()
    if not exe or not user_data:
        return outcome_failure("Chrome not found or user-data missing", {})
    try:
        # Launch Chrome with the requested profile id. Do not return filesystem paths or full command to avoid leaking private data.
        subprocess.Popen([exe, f'--profile-directory={str(profile_dir)}', f'--user-data-dir={str(user_data)}'], shell=False)
        return outcome_success("Chrome launched with profile", {"profile_id": str(profile_dir), "launched": True}, verified=True)
    except Exception as e:
        return outcome_failure(f"Launch failed: {e}", {})


def chrome_search(query: str, profile_dir: str | None = None) -> Dict[str, Any]:
    exe = _find_chrome_executable()
    user_data = _chrome_user_data_dir()
    if not exe:
        return outcome_failure("Chrome executable not found", {})
    url = f"https://www.google.com/search?q={query.replace(' ', '+')}"
    try:
        if profile_dir and user_data:
            subprocess.Popen([exe, f'--profile-directory={profile_dir}', f'--user-data-dir={str(user_data)}', url], shell=False)
            # Only return the profile id and the URL to avoid exposing local paths.
            return outcome_success("Chrome search launched", {"profile_id": profile_dir, "url": url, "launched": True}, verified=True)
        else:
            subprocess.Popen([exe, url], shell=False)
            return outcome_success("Chrome search launched", {"url": url, "launched": True}, verified=True)
    except Exception as e:
        return outcome_failure(f"Search launch failed: {e}", {})


def set_preferred_profile(profile_id: str) -> Dict[str, Any]:
    if not profile_id:
        return outcome_failure("No profile id provided", {})
    try:
        update_memory({"preferences": {"preferred_chrome_profile": {"value": profile_id}}})
        return outcome_success("Preferred Chrome profile set", {"preferred_profile": profile_id}, verified=True)
    except Exception as e:
        return outcome_failure(f"Could not set preference: {e}", {})


def get_preferred_profile() -> Dict[str, Any]:
    mem = load_memory() or {}
    prefs = mem.get("preferences") or {}
    val = prefs.get("preferred_chrome_profile")
    if isinstance(val, dict):
        val = val.get("value")
    if val:
        return outcome_success("Preferred profile retrieved", {"preferred_profile": val}, verified=True)
    return outcome_failure("No preferred profile set", {})


def set_preferred_research_profile(profile_id: str) -> Dict[str, Any]:
    if not profile_id:
        return outcome_failure("No profile id provided", {})
    try:
        update_memory({"preferences": {"preferred_research_chrome_profile": {"value": profile_id}}})
        return outcome_success("Preferred research Chrome profile set", {"preferred_research_profile": profile_id}, verified=True)
    except Exception as e:
        return outcome_failure(f"Could not set research preference: {e}", {})


def get_preferred_profile_for_context(context: str = "general") -> Dict[str, Any]:
    mem = load_memory() or {}
    prefs = mem.get("preferences") or {}

    if str(context or "").strip().lower() == "research":
        research = prefs.get("preferred_research_chrome_profile")
        if isinstance(research, dict):
            research = research.get("value")
        if research:
            return outcome_success("Preferred profile retrieved", {"preferred_profile": research, "context": "research"}, verified=True)

    primary = prefs.get("preferred_chrome_profile")
    if isinstance(primary, dict):
        primary = primary.get("value")
    if primary:
        return outcome_success("Preferred profile retrieved", {"preferred_profile": primary, "context": "general"}, verified=True)
    return outcome_failure("No preferred profile set", {"context": context})


def resolve_profile_by_email(email: str) -> Dict[str, Any]:
    target = str(email or "").strip().lower()
    if not target:
        return outcome_failure("Email is required", {})
    out = discover_profiles_internal()
    if not out.get("success"):
        return out
    profiles = (out.get("evidence") or {}).get("profiles") or []
    matches = [p for p in profiles if str(p.get("account_email") or "").strip().lower() == target]
    if len(matches) == 1:
        p = matches[0]
        return outcome_success("Profile resolved by email", {"email": email, "profile_id": p.get("profile_id"), "display_name": p.get("display_name")}, verified=True)
    if len(matches) > 1:
        return outcome_failure("Multiple profiles match this email", {"email": email, "matches": [{"profile_id": m.get("profile_id"), "display_name": m.get("display_name")} for m in matches]}, result="AMBIGUOUS", verified=True)
    return outcome_failure("No profile mapped to this email", {"email": email, "profiles": [{"profile_id": p.get("profile_id"), "display_name": p.get("display_name"), "account_email": p.get("account_email")} for p in profiles]}, result="ACCOUNT_PROFILE_NOT_FOUND", verified=True)


def configure_default_profiles_by_email(primary_email: str, research_email: str) -> Dict[str, Any]:
    primary = resolve_profile_by_email(primary_email)
    research = resolve_profile_by_email(research_email)

    evidence = {
        "primary_email": primary_email,
        "research_email": research_email,
        "primary_resolution": primary.get("evidence") or {},
        "research_resolution": research.get("evidence") or {},
    }

    if not primary.get("success") or not research.get("success"):
        return outcome_failure("One or more account emails could not be mapped to Chrome profiles.", evidence, result="ACCOUNT_PROFILE_NOT_FOUND", verified=True)

    primary_id = (primary.get("evidence") or {}).get("profile_id")
    research_id = (research.get("evidence") or {}).get("profile_id")
    try:
        update_memory(
            {
                "preferences": {
                    "preferred_browser": {"value": "chrome"},
                    "preferred_chrome_profile": {"value": primary_id},
                    "preferred_research_chrome_profile": {"value": research_id},
                    "primary_google_account_email": {"value": primary_email},
                    "research_google_account_email": {"value": research_email},
                }
            }
        )
    except Exception as exc:
        return outcome_failure(f"Could not persist profile preferences: {exc}", evidence)

    evidence["primary_profile_id"] = primary_id
    evidence["research_profile_id"] = research_id
    return outcome_success("Chrome account preferences configured", evidence, verified=True)


def clear_preferred_profile() -> Dict[str, Any]:
    try:
        # remove key from persistent memory
        # To ensure the stored value is cleared (update_memory does deep-merge),
        # set the key explicitly to None which will overwrite previous dict value.
        update = {"preferences": {"preferred_chrome_profile": None}}
        update_memory(update)
        return outcome_success("Preferred Chrome profile cleared", {"cleared": True}, verified=True)
    except Exception as e:
        return outcome_failure(f"Could not clear preference: {e}", {})
