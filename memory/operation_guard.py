from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent.parent
OPS_FILE = BASE_DIR / "memory" / "operation_state.json"


def _load() -> dict:
    try:
        if OPS_FILE.exists():
            payload = json.loads(OPS_FILE.read_text(encoding="utf-8"))
            if isinstance(payload, dict):
                rows = payload.get("operations")
                if isinstance(rows, list):
                    return {"operations": rows}
    except Exception:
        pass
    return {"operations": []}


def _write(payload: dict):
    OPS_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = OPS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    try:
        tmp.replace(OPS_FILE)
    except PermissionError:
        # On some Windows/OneDrive setups os.replace may fail due to file locks/permissions.
        # Fall back to overwriting the target file directly.
        try:
            OPS_FILE.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
            try:
                if tmp.exists():
                    tmp.unlink()
            except Exception:
                pass
        except Exception:
            # If even direct write fails, attempt best-effort cleanup and re-raise
            try:
                if tmp.exists():
                    tmp.unlink()
            except Exception:
                pass
            raise


def _sig(platform: str, recipient: str, message: str, mode: str) -> str:
    raw = "|".join(
        [
            (platform or "").strip().lower(),
            (recipient or "").strip().casefold(),
            (message or "").strip(),
            (mode or "").strip().lower(),
        ]
    )
    return hashlib.sha256(raw.encode("utf-8", errors="ignore")).hexdigest()


def begin_operation(platform: str, recipient: str, message: str, mode: str) -> tuple[str, dict | None]:
    payload = _load()
    ops = payload["operations"]
    now = int(time.time())
    signature = _sig(platform, recipient, message, mode)
    horizon = 15 * 60

    duplicate = None
    for row in reversed(ops):
        if str(row.get("signature", "")) != signature:
            continue
        age = now - int(row.get("timestamp", 0) or 0)
        if age > horizon:
            continue
        status = str(row.get("status", ""))
        if status in {"started", "sent_unverified", "sent_verified", "draft_prepared"}:
            duplicate = row
            break

    operation_id = hashlib.sha256(f"{signature}|{now}".encode("utf-8", errors="ignore")).hexdigest()[:16]
    if duplicate:
        return operation_id, duplicate

    row = {
        "operation_id": operation_id,
        "signature": signature,
        "platform": platform,
        "recipient": recipient,
        "mode": mode,
        "timestamp": now,
        "status": "started",
        "evidence": {},
    }
    ops.append(row)
    if len(ops) > 250:
        payload["operations"] = ops[-250:]
    _write(payload)
    return operation_id, None


def finish_operation(operation_id: str, status: str, evidence: dict | None = None):
    payload = _load()
    ops = payload["operations"]
    now = int(time.time())
    changed = False
    for row in reversed(ops):
        if str(row.get("operation_id", "")) != operation_id:
            continue
        row["status"] = status
        row["finished_at"] = now
        row["evidence"] = evidence or {}
        changed = True
        break
    if changed:
        _write(payload)
