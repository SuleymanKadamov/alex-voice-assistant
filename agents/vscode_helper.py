from __future__ import annotations

import os
import subprocess
import shutil
from pathlib import Path

from core.tool_outcome import outcome_success, outcome_failure
from memory.memory_manager import load_memory


def _resolve_target_path(path: str) -> tuple[Path | None, str]:
    requested = (path or "").strip()
    if requested:
        p = Path(requested).expanduser()
        if not p.is_absolute():
            p = (Path.cwd() / p).resolve()
        return p, "explicit"

    mem = load_memory() or {}
    prefs = mem.get("preferences") or {}
    # Önce o anki proje klasörü (yeni projeler buraya açılır), sonra son kaydedilen dosya.
    cur = prefs.get("current_project_dir")
    if isinstance(cur, dict):
        cur = cur.get("value")
    if cur and Path(str(cur)).exists():
        return Path(str(cur)).expanduser().resolve(), "memory_current_project_dir"
    recent = prefs.get("last_saved_file")
    if isinstance(recent, dict):
        recent = recent.get("value")
    if recent:
        return Path(str(recent)).expanduser().resolve(), "memory_last_saved_file"
    return None, "missing_path"


def _find_vscode_executable() -> str | None:
    candidates = [
        shutil.which("code"),
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Microsoft VS Code", "Code.exe"),
        os.path.join(os.environ.get("PROGRAMFILES", ""), "Microsoft VS Code", "Code.exe"),
        os.path.join(os.environ.get("PROGRAMFILES(X86)", ""), "Microsoft VS Code", "Code.exe"),
    ]
    for cand in candidates:
        if cand and Path(cand).exists():
            return str(Path(cand))
    return None


def open_in_editor(path: str, line: int | None = None) -> dict:
    target, source = _resolve_target_path(path)
    evidence = {
        "requested_file": path or "",
        "resolved_absolute_path": str(target) if target else "",
        "resolution_source": source,
        "exists": False,
        "editor": "vscode",
        "open_command": [],
    }

    if not target:
        return outcome_failure("Dosya yolu belirtilmedi ve son kaydedilen dosya bulunamadı.", evidence, result="FILE_PATH_REQUIRED")

    evidence["exists"] = bool(target.exists())
    if not target.exists():
        return outcome_failure("Dosya bulunamadı.", evidence, result="FILE_NOT_FOUND")

    exe = _find_vscode_executable()
    if not exe:
        return outcome_failure("VS Code executable bulunamadı.", evidence, result="VSCODE_NOT_FOUND")

    cmd = [exe]
    if target.is_dir():
        # Klasörü VS Code penceresi olarak aç (proje kökü).
        cmd.append(str(target))
        evidence["open_kind"] = "folder"
    elif line and isinstance(line, int) and line > 0:
        cmd.extend(["--goto", f"{target}:{line}"])
        evidence["open_kind"] = "file_line"
    else:
        cmd.append(str(target))
        evidence["open_kind"] = "file"
    evidence["open_command"] = cmd

    try:
        proc = subprocess.Popen(cmd, shell=False)
        evidence["pid"] = int(proc.pid)
        evidence["file_argument_supplied"] = True
        what = "Klasör" if target.is_dir() else "Dosya"
        return outcome_success(f"{what} VS Code'da açıldı.", evidence, verified=True)
    except Exception as exc:
        evidence["exception"] = str(exc)
        return outcome_failure(f"VS Code dosya açma başarısız: {exc}", evidence, result="OPEN_FAILED")
