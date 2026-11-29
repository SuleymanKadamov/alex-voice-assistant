from __future__ import annotations

import shutil
import tempfile
from pathlib import Path
from typing import Optional

from core.tool_outcome import outcome_success, outcome_failure
from memory.operation_guard import begin_operation, finish_operation


BASE_DIR = Path(__file__).resolve().parent.parent


def _resolve_safe_path(path_str: str) -> Path:
    if not path_str:
        raise ValueError("empty path")
    p = Path(path_str)
    if not p.is_absolute():
        p = BASE_DIR.joinpath(p)
    p = p.resolve()
    # İzin verilen kökler: ALEX'in kendi klasörü + Masaüstü/ALEX_Projeler
    try:
        from agents.workspace import is_allowed
        if is_allowed(p):
            return p
    except Exception:
        pass
    base = BASE_DIR.resolve()
    try:
        p.relative_to(base)
    except Exception:
        raise ValueError("path outside project workspace is not allowed")
    return p


def _atomic_write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(content or "")
    try:
        tmp.replace(path)
    except PermissionError:
        # fallback
        with open(path, "w", encoding="utf-8") as f:
            f.write(content or "")
        try:
            if tmp.exists():
                tmp.unlink()
        except Exception:
            pass


def create_file(path: str, content: str, *, allow_overwrite: bool = False) -> dict:
    """Create a file safely inside the workspace.

    Returns a tool_outcome dict.
    """
    try:
        p = _resolve_safe_path(path)
    except ValueError as e:
        return outcome_failure(str(e), {"path": path}, result="Güvenlik: geçersiz yol.")

    # begin_operation(platform, recipient, message, mode)
    op_id, dup = begin_operation("local_agent", str(p), "", "create")
    if dup is not None:
        finish_operation(op_id, "duplicate", evidence={"duplicate": dup})
        return outcome_failure("Duplicate operation recently executed.", {"path": str(p)}, result="Aynı işlem yakın zamanda yapıldı.")

    evidence = {"path": str(p)}
    try:
        if p.exists() and not allow_overwrite:
            return outcome_failure("Dosya zaten var. overwrite izni yok.", evidence, result="Varolan dosya üzerine yazılmadı.")

        # backup existing
        if p.exists():
            bak = p.with_suffix(p.suffix + ".bak")
            shutil.copy2(p, bak)
            evidence["backup"] = str(bak)

        _atomic_write(p, content or "")
        finish_operation(op_id, "created", evidence={"path": str(p)})
        return outcome_success(f"Dosya oluşturuldu: {p}", {"path": str(p)}, verified=True)
    except Exception as e:
        finish_operation(op_id, "failed", evidence={"path": str(p), "error": str(e)})
        return outcome_failure(f"Dosya oluşturulamadı: {e}", evidence, result="Yazma hatası")


def read_file(path: str) -> dict:
    try:
        p = _resolve_safe_path(path)
    except ValueError as e:
        return outcome_failure(str(e), {"path": path})

    if not p.exists():
        return outcome_failure("Dosya bulunamadı.", {"path": str(p)})

    try:
        text = p.read_text(encoding="utf-8")
        return outcome_success("Dosya okundu.", {"path": str(p), "size": len(text)}, verified=True, confidence="HIGH",)
    except Exception as e:
        return outcome_failure(f"Dosya okunamadı: {e}", {"path": str(p)})


def update_file(path: str, content: str) -> dict:
    try:
        p = _resolve_safe_path(path)
    except ValueError as e:
        return outcome_failure(str(e), {"path": path})

    if not p.exists():
        return outcome_failure("Dosya bulunamadı.", {"path": str(p)})

    # begin_operation(platform, recipient, message, mode)
    op_id, dup = begin_operation("local_agent", str(p), "", "update")
    if dup is not None:
        finish_operation(op_id, "duplicate", evidence={"duplicate": dup})
        return outcome_failure("Duplicate operation recently executed.", {"path": str(p)})

    try:
        bak = p.with_suffix(p.suffix + ".bak")
        shutil.copy2(p, bak)
        _atomic_write(p, content or "")
        finish_operation(op_id, "updated", evidence={"path": str(p), "backup": str(bak)})
        return outcome_success(f"Dosya güncellendi: {p}", {"path": str(p)}, verified=True)
    except Exception as e:
        finish_operation(op_id, "failed", evidence={"path": str(p), "error": str(e)})
        return outcome_failure(f"Dosya güncellenemedi: {e}", {"path": str(p)})


def apply_patch(path: str, patch_text: str, *, mode: str, dry_run: bool = False, max_change_pct: float = 0.3) -> dict:
    """Apply a patch to `path`.

    Supports two modes:
      - unified_diff: apply a unified diff (preferred)
      - full_replace: replace entire file contents

    This function performs a dry-run validation when possible and returns
    structured results. For backward compatibility, if `patch_text` does not
    look like a diff we treat it as full file content replacement.
    """
    # Backwards-compatible simple behavior: if patch_text looks like a unified diff
    # (contains '@@') treat as unified_diff, else full_replace.
    if patch_text is None:
        return outcome_failure("No patch provided.", {"path": path})

    # Require explicit mode for safety
    if mode not in {"unified_diff", "full_replace"}:
        return outcome_failure("SCHEMA_INVALID: unknown or missing mode", {"path": path})

    # Heuristic: unified diff contains @@ hunks
    is_diff = "@@" in patch_text

    try:
        p = _resolve_safe_path(path)
    except ValueError as e:
        return outcome_failure(str(e), {"path": path})

    if not p.exists():
        return outcome_failure("Target not found.", {"path": str(p)})

    if mode == "full_replace":
        if dry_run:
            return outcome_success("DRY_RUN_PASS_full_replace", {"path": str(p)})
        return update_file(path, patch_text)

    # mode == unified_diff
    if not is_diff:
        return outcome_failure("PATCH_PARSE_FAILED: not a unified diff", {"path": str(p)})

    # Parse unified diff
    try:
        parsed = _parse_unified_diff(patch_text)
    except Exception as e:
        return outcome_failure(f"PATCH_PARSE_FAILED: {e}", {"path": str(p)})

    # Dry-run: attempt to apply hunks in memory
    orig_text = p.read_text(encoding="utf-8")
    try:
        new_text, changed_lines = _apply_hunks_in_memory(orig_text, parsed)
    except PatchContextMismatch as pcm:
        return outcome_failure("CONTEXT_MISMATCH", {"path": str(p), "detail": str(pcm)})
    except PatchHunkMismatch as phm:
        return outcome_failure("HUNK_MISMATCH", {"path": str(p), "detail": str(phm)})
    except Exception as e:
        return outcome_failure(f"PATCH_PARSE_FAILED: {e}", {"path": str(p)})

    # scope check
    total_lines = len(orig_text.splitlines()) or 1
    pct = (changed_lines / total_lines)
    if total_lines > 100 and pct > 0.30:
        return outcome_failure("PATCH_SCOPE_TOO_LARGE", {"path": str(p), "changed_lines": changed_lines, "total_lines": total_lines, "pct": pct})

    # All dry-run checks passed — if dry_run requested, report success
    if dry_run:
        return outcome_success("DRY_RUN_PASS", {"path": str(p), "changed_lines": changed_lines})

    try:
        bak = p.with_suffix(p.suffix + ".bak")
        shutil.copy2(p, bak)
        _atomic_write(p, new_text)
        return outcome_success("Patch applied", {"path": str(p), "backup": str(bak), "changed_lines": changed_lines}, verified=True)
    except Exception as e:
        # attempt restore from backup
        try:
            if bak.exists():
                shutil.copy2(bak, p)
        except Exception:
            pass
        return outcome_failure(f"APPLY_FAILED: {e}", {"path": str(p)})


class PatchContextMismatch(Exception):
    pass


class PatchHunkMismatch(Exception):
    pass


def _parse_unified_diff(diff_text: str) -> list:
    """Parse a simple unified diff into hunks.

    Returns list of hunks, each is dict with keys: old_start, old_len, new_start, new_len, lines (list of tuples (type, text))
    where type is one of ' ', '+', '-'.
    """
    lines = diff_text.splitlines()
    hunks = []
    i = 0
    # skip headers
    while i < len(lines) and not lines[i].startswith('@@'):
        i += 1

    while i < len(lines):
        hdr = lines[i]
        if not hdr.startswith('@@'):
            i += 1
            continue
        # header example: @@ -1,4 +1,4 @@
        import re
        m = re.match(r"@@\s+-(\d+)(?:,(\d+))?\s+\+(\d+)(?:,(\d+))?\s+@@", hdr)
        if not m:
            raise ValueError(f"Invalid hunk header: {hdr}")
        old_start = int(m.group(1))
        old_len = int(m.group(2) or '1')
        new_start = int(m.group(3))
        new_len = int(m.group(4) or '1')
        i += 1
        hlines = []
        while i < len(lines) and not lines[i].startswith('@@'):
            line = lines[i]
            if line.startswith('+') or line.startswith('-') or line.startswith(' '):
                hlines.append((line[0], line[1:]))
            else:
                # ignore index lines like --- a/file
                pass
            i += 1
        hunks.append({"old_start": old_start, "old_len": old_len, "new_start": new_start, "new_len": new_len, "lines": hlines})
    return hunks


def _apply_hunks_in_memory(orig_text: str, hunks: list) -> tuple[str, int]:
    orig_lines = orig_text.splitlines()
    new_lines = orig_lines[:]  # will build new lines
    offset = 0
    total_changed = 0
    for h in hunks:
        old_start = h["old_start"] - 1  # convert to 0-based
        old_len = h["old_len"]
        lines = h["lines"]

        # Reconstruct expected old segment from hunk (context + removals)
        expected = []
        for t, txt in lines:
            if t == ' ' or t == '-':
                expected.append(txt)

        # Extract current segment
        cur_segment = orig_lines[old_start: old_start + len(expected)]
        if cur_segment != expected:
            # context mismatch
            raise PatchContextMismatch(f"Expected segment does not match at {old_start+1}")

        # Build replacement segment
        replacement = []
        for t, txt in lines:
            if t == ' ' or t == '+':
                replacement.append(txt)

        # Apply replacement in new_lines: compute indices relative to current new_lines
        new_index = old_start
        # remove old_len elements from new_lines starting at new_index matching expected
        # First verify that slice matches expected in new_lines as well
        if new_lines[new_index:new_index + len(expected)] != expected:
            raise PatchHunkMismatch(f"Hunk mismatch at {old_start+1}")

        # perform replacement
        new_lines[new_index:new_index + len(expected)] = replacement
        total_changed += sum(1 for t, _ in lines if t in ('+', '-'))

    new_text = "\n".join(new_lines) + ("\n" if orig_text.endswith("\n") else "")
    return new_text, total_changed


def restore_backup(path: str) -> dict:
    """Restore a .bak backup for the given path if present."""
    try:
        p = _resolve_safe_path(path)
    except ValueError as e:
        return outcome_failure(str(e), {"path": path})

    bak = p.with_suffix(p.suffix + ".bak")
    if not bak.exists():
        return outcome_failure("Backup not found.", {"path": str(p), "backup": str(bak)})

    try:
        shutil.copy2(bak, p)
        return outcome_success("Backup restored.", {"path": str(p), "backup": str(bak)}, verified=True)
    except Exception as e:
        return outcome_failure(f"Backup restore failed: {e}", {"path": str(p), "backup": str(bak)})
