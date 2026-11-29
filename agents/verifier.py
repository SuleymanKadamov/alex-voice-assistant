from __future__ import annotations

from pathlib import Path
from typing import Optional

from core.tool_outcome import outcome_success, outcome_failure
from .terminal_executor import run_py_compile, run_pytest


def verify_python_syntax(file_path: str) -> dict:
    try:
        r = run_py_compile(file_path)
        if r.get("success"):
            return outcome_success("py_compile succeeded", {"file": file_path}, verified=True)
        return outcome_failure("py_compile failed", {"file": file_path, "evidence": r})
    except Exception as e:
        return outcome_failure(f"Verification error: {e}", {"file": file_path})


def run_tests(cwd: Optional[str] = None) -> dict:
    try:
        r = run_pytest(cwd=cwd)
        if r.get("success"):
            return outcome_success("Tests passed", {"cwd": cwd or ""}, verified=True)
        return outcome_failure("Tests failed", {"cwd": cwd or "", "evidence": r})
    except Exception as e:
        return outcome_failure(f"Test run error: {e}", {"cwd": cwd or ""})
