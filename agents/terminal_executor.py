from __future__ import annotations

import shutil
from pathlib import Path
from typing import Optional

from actions.shell import shell_run
from core.tool_outcome import outcome_success, outcome_failure


BASE_DIR = Path(__file__).resolve().parent.parent


def _venv_python() -> Optional[Path]:
    v = BASE_DIR / ".venv" / "Scripts" / "python.exe"
    if v.exists():
        return v
    return None


def run_command(command: str, cwd: Optional[str] = None, timeout: int = 30) -> dict:
    """Run a shell command using existing actions.shell.shell_run.

    If `cwd` is provided, prefix command with a cd /d to change directory.
    """
    if cwd:
        # Use Windows cmd style cd /d to change drive if necessary
        full = f'cd /d "{cwd}" && {command}'
    else:
        full = command
    return shell_run(full, timeout=timeout)


def run_py_compile(file_path: str, cwd: Optional[str] = None, timeout: int = 20) -> dict:
    py = _venv_python()
    target = str(file_path)
    if py:
        cmd = f'"{py}" -m py_compile "{target}"'
    else:
        cmd = f'python -m py_compile "{target}"'
    return run_command(cmd, cwd=cwd, timeout=timeout)


def run_pytest(cwd: Optional[str] = None, timeout: int = 120) -> dict:
    py = _venv_python()
    if py:
        # Use -m pytest if pytest is installed in venv
        cmd = f'"{py}" -m pytest -q'
    else:
        cmd = 'pytest -q'

    res = run_command(cmd, cwd=cwd, timeout=timeout)
    # Fallback: if pytest is not available, run unittest discovery (standard library)
    stderr = (res.get('evidence') or {}).get('stderr') or ''
    if res.get('success'):
        return res
    if 'No module named pytest' in stderr or 'ModuleNotFoundError: No module named pytest' in stderr:
        # run unittest instead
        cmd2 = 'python -m unittest discover -v'
        return run_command(cmd2, cwd=cwd, timeout=timeout)
    return res
