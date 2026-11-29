from __future__ import annotations

import re
from typing import Dict, Any, List, Optional
from pathlib import Path


def parse_python_traceback(text: str) -> Dict[str, Any]:
    """Parse common Python traceback and pytest/unittest outputs into structured evidence."""
    evidence: Dict[str, Any] = {
        "error_type": None,
        "error_message": None,
        "file": None,
        "line": None,
        "function": None,
        "traceback_frames": [],
        "failing_test": None,
        "stdout": None,
        "stderr": None,
        "exit_code": None,
    }

    evidence["stdout"] = None
    evidence["stderr"] = text

    # Detect SyntaxError pattern: File "...", line N\n  code\n    ^\nSyntaxError: msg
    m = re.search(r'File "(?P<file>.*?)", line (?P<line>\d+)\n(?P<code>.*?)\n\s*\^\n(?P<etype>SyntaxError): (?P<emsg>.*)', text, re.S)
    if m:
        evidence.update({
            "error_type": "SyntaxError",
            "error_message": m.group("emsg").strip(),
            "file": m.group("file"),
            "line": int(m.group("line")),
            "function": None,
        })
        return evidence

    # Generic traceback parsing
    if "Traceback (most recent call last):" in text:
        tb_block = text.split("Traceback (most recent call last):", 1)[1]
        # collect frames
        frames: List[Dict[str, Any]] = []
        for line in tb_block.splitlines():
            mfr = re.match(r'\s*File "(?P<file>.*?)", line (?P<line>\d+), in (?P<func>.+)', line)
            if mfr:
                frames.append({"file": mfr.group("file"), "line": int(mfr.group("line")), "function": mfr.group("func").strip()})
        evidence["traceback_frames"] = frames
        # exception type/message at the end
        last = tb_block.strip().splitlines()[-1]
        m2 = re.match(r'(?P<etype>[A-Za-z0-9_]+): (?P<emsg>.*)', last)
        if m2:
            evidence["error_type"] = m2.group("etype")
            evidence["error_message"] = m2.group("emsg").strip()
            if frames:
                evidence["file"] = frames[-1].get("file")
                evidence["line"] = frames[-1].get("line")
                evidence["function"] = frames[-1].get("function")
        return evidence

    # ModuleNotFoundError / ImportError
    m3 = re.search(r'(?P<etype>ModuleNotFoundError|ImportError): (?P<emsg>No module named .*|.*)', text)
    if m3:
        evidence["error_type"] = m3.group("etype")
        evidence["error_message"] = m3.group("emsg").strip()
        return evidence

    # Pytest failure summary detection (simple)
    m4 = re.search(r'===+ FAILURES ===+\n(?P<details>.*)', text, re.S)
    if m4:
        details = m4.group("details")
        # find first file:line occurrence
        mfile = re.search(r'(?P<file>\S+\.py):(?P<line>\d+)', details)
        if mfile:
            evidence["file"] = mfile.group("file")
            evidence["line"] = int(mfile.group("line"))
        # attempt failing test name
        mtest = re.search(r'_{2,}\s*(?P<testname>\S+)\s*_{2,}', text)
        if mtest:
            evidence["failing_test"] = mtest.group("testname")
        evidence["error_type"] = "AssertionError"
        evidence["error_message"] = "pytest failure"
        return evidence

    # Fallback: try to extract Exception: message
    m5 = re.search(r'(?P<etype>[A-Za-z0-9_]+): (?P<emsg>.*)', text)
    if m5:
        evidence["error_type"] = m5.group("etype")
        evidence["error_message"] = m5.group("emsg").strip()

    return evidence


def extract_context(file_path: str, line: Optional[int], radius: int = 20) -> Dict[str, Any]:
    """Return snippet of file around line (safe-resolved by caller)."""
    res = {"file": file_path, "line": line, "context": ""}
    try:
        p = Path(file_path)
        if not p.exists():
            return res
        lines = p.read_text(encoding="utf-8").splitlines()
        if line is None:
            start = 0
            end = min(len(lines), radius)
        else:
            idx = max(0, int(line) - 1)
            start = max(0, idx - radius)
            end = min(len(lines), idx + radius)
        snippet = "\n".join(lines[start:end])
        res["context"] = snippet
        res["start_line"] = start + 1
        res["end_line"] = end
    except Exception:
        pass
    return res
