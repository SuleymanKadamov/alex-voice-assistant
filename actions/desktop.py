"""Actions for Desktop operations (safe, verified)."""
from __future__ import annotations

from pathlib import Path
from core.tool_outcome import outcome_success, outcome_failure
from agents.known_folders import get_known_folder
import time


def _resolve_base_location(location: str) -> Path:
    loc = str(location or "desktop").strip().lower()
    if loc == "desktop":
        return Path(get_known_folder("desktop"))
    if loc == "documents":
        return Path(get_known_folder("documents"))
    raise ValueError("Unsupported location. Use 'desktop' or 'documents'.")


def _safe_target(base_dir: Path, filename: str) -> Path:
    name = (filename or "").strip()
    if not name:
        name = f"ALEX_NOTE_{int(time.time())}.txt"
    # Accept only a plain filename, not nested or absolute paths.
    if Path(name).name != name or ("/" in name) or ("\\" in name):
        raise ValueError("Invalid filename. Path separators are not allowed.")
    if name in {".", ".."}:
        raise ValueError("Invalid filename.")

    base_abs = base_dir.resolve()
    target = (base_abs / name).resolve()
    try:
        target.relative_to(base_abs)
    except Exception:
        raise ValueError("Filename escapes target directory.")
    return target


def save_text_to_location(filename: str, content: str, location: str = "desktop", overwrite: bool = False) -> dict:
    """Save text to real Windows known-folder location with verification.

    - location: desktop | documents
    - filename: plain filename only
    - overwrite: False by default to avoid silent overwrite
    """
    try:
        base = _resolve_base_location(location)
        base.mkdir(parents=True, exist_ok=True)
        target = _safe_target(base, filename)

        if target.exists() and not bool(overwrite):
            evidence = {
                "requested_location": str(location or ""),
                "resolved_directory": str(base.resolve()),
                "absolute_path": str(target.resolve()),
                "exists": True,
                "verified": False,
            }
            return outcome_failure("File already exists. Set overwrite=true to replace.", evidence)

        target.write_text(content or "", encoding="utf-8")

        # verify file exists and content matches
        exists = target.exists()
        content_match = False
        if exists:
            try:
                content_match = target.read_text(encoding="utf-8") == (content or "")
            except Exception:
                content_match = False

        abs_path = str(target.resolve()) if exists else str(target)
        evidence = {
            "requested_location": str(location or ""),
            "resolved_directory": str(base.resolve()),
            "absolute_path": abs_path,
            "exists": exists,
            "content_match": bool(content_match),
            "verified": bool(exists and content_match),
        }
        if exists and content_match:
            return outcome_success("File written successfully", evidence, verified=True)
        return outcome_failure("Write failed: file not found after write", evidence)
    except Exception as e:
        return outcome_failure(f"Write error: {e}", {"error": str(e), "requested_location": str(location or "")})


def save_text_to_desktop(filename: str, content: str) -> dict:
    """Backward-compatible wrapper."""
    return save_text_to_location(filename, content, location="desktop", overwrite=False)
