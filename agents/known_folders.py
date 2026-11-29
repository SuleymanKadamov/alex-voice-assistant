"""Resolve Windows known folders (Desktop, Documents) robustly.

Uses the User Shell Folders registry key on Windows to resolve redirected
folders (OneDrive, Roaming redirects). Falls back to environment variables
and Path.home() when unavailable. Cross-platform safe fallbacks are provided.
"""
from __future__ import annotations

import os
from pathlib import Path
import sys

try:
    import winreg
except Exception:
    winreg = None


def _from_registry(display_name: str) -> Path | None:
    """Read User Shell Folders registry mapping for the given name.

    display_name examples: 'Desktop', 'Personal' (Documents)
    Returns expanded absolute Path or None.
    """
    if winreg is None:
        return None
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
            val, _ = winreg.QueryValueEx(k, display_name)
            if not val:
                return None
            # values are sometimes REG_EXPAND_SZ like %USERPROFILE%\Desktop or OneDrive paths
            expanded = os.path.expandvars(val)
            return Path(expanded).expanduser().resolve()
    except Exception:
        return None


def get_known_folder(name: str) -> Path:
    """Get known folder Path for 'desktop' or 'documents'.

    On Windows uses the registry mapping (handles OneDrive redirection).
    On other platforms falls back to sensible defaults under the user's home.
    """
    nm = (name or "").strip().lower()
    if sys.platform.startswith("win"):
        if nm in ("desktop", "desktopfolder"):
            p = _from_registry("Desktop")
            if p:
                return p
            # fallback to PUBLIC or USERPROFILE
            p2 = Path(os.environ.get("OneDrive") or os.environ.get("OneDriveConsumer") or os.environ.get("USERPROFILE") or str(Path.home())) / "Desktop"
            return p2
        if nm in ("documents", "document", "personal"):
            p = _from_registry("Personal")
            if p:
                return p
            return Path(os.environ.get("USERPROFILE") or str(Path.home())) / "Documents"

    # non-Windows fallback
    home = Path.home()
    if nm in ("desktop",):
        return home / "Desktop"
    if nm in ("documents", "document", "personal"):
        return home / "Documents"
    # generic fallback
    return home
