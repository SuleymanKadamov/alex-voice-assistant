"""
Hatırlatıcılar — ALEX'in kendi yerel hatırlatıcıları.

Eskiden sadece Microsoft To-Do web sayfasını açıyordu (hiçbir şey kaydetmiyordu).
Artık hatırlatıcılar memory/reminders.json dosyasında tutulur; zamanı gelince
main.py içindeki zamanlayıcı ALEX'e sesli olarak söyletir.
"""

from __future__ import annotations

import datetime as _dt
import json
import threading
import uuid
from pathlib import Path

from core.tool_outcome import outcome_failure, outcome_success

BASE_DIR = Path(__file__).resolve().parent.parent
REMINDERS_FILE = BASE_DIR / "memory" / "reminders.json"
_LOCK = threading.Lock()


def _load() -> list[dict]:
    try:
        data = json.loads(REMINDERS_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _save(items: list[dict]) -> None:
    REMINDERS_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = REMINDERS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(items, indent=2, ensure_ascii=False), encoding="utf-8")
    try:
        tmp.replace(REMINDERS_FILE)
    except PermissionError:  # OneDrive lock
        REMINDERS_FILE.write_text(json.dumps(items, indent=2, ensure_ascii=False), encoding="utf-8")


def _parse_due(due_iso: str, all_day: bool) -> _dt.datetime | None:
    text = str(due_iso or "").strip().replace("Z", "")
    if not text:
        return None
    try:
        due = _dt.datetime.fromisoformat(text)
    except ValueError:
        try:
            due = _dt.datetime.combine(_dt.date.fromisoformat(text[:10]), _dt.time(9, 0))
        except ValueError:
            return None
    if due.tzinfo is not None:
        due = due.astimezone().replace(tzinfo=None)
    if all_day or (len(text) <= 10):
        due = due.replace(hour=9, minute=0, second=0, microsecond=0)
    return due


def _fmt(due: _dt.datetime) -> str:
    today = _dt.date.today()
    if due.date() == today:
        day = "bugün"
    elif due.date() == today + _dt.timedelta(days=1):
        day = "yarın"
    else:
        day = due.strftime("%d.%m.%Y")
    return f"{day} {due.strftime('%H:%M')}"


def add_reminder(
    title: str,
    due_iso: str = "",
    notes: str = "",
    list_name: str = "",
    priority: str = "",
    all_day: bool = False,
    in_minutes: float = 0,
) -> dict:
    title = str(title or "").strip()
    if not title:
        return outcome_failure("Hatırlatıcı başlığı boş.", {})
    try:
        minutes = float(in_minutes or 0)
    except (TypeError, ValueError):
        minutes = 0
    if minutes > 0:
        # Relative time ("2 dakika sonra") is computed HERE from the real clock;
        # the model's idea of "now" can be stale.
        due = (_dt.datetime.now() + _dt.timedelta(minutes=minutes)).replace(microsecond=0)
        due_iso = due.isoformat()
    else:
        due = _parse_due(due_iso, all_day)
    if due_iso and due is None:
        return outcome_failure(f"Tarih/saat anlaşılamadı: {due_iso}. ISO biçiminde ver (örn. 2026-11-14T18:30).", {"due_iso": due_iso})
    if due is not None and due < _dt.datetime.now() - _dt.timedelta(minutes=1):
        return outcome_failure(f"Bu zaman geçmişte kalıyor: {_fmt(due)}.", {"due": due.isoformat(timespec="minutes")})
    item = {
        "id": uuid.uuid4().hex[:8],
        "title": title,
        "due": due.isoformat(timespec="seconds") if due else "",
        "notes": str(notes or ""),
        "priority": str(priority or ""),
        "created": _dt.datetime.now().isoformat(timespec="seconds"),
        "done": False,
        "fired": False,
    }
    with _LOCK:
        items = _load()
        items.append(item)
        _save(items)
        saved = any(x.get("id") == item["id"] for x in _load())
    when = f" ({_fmt(due)})" if due else " (zamansız, sadece listede)"
    if not saved:
        return outcome_failure("Hatırlatıcı dosyaya yazılamadı.", {"reminder": item})
    return outcome_success(f"Hatırlatıcı kuruldu: {title}{when}. Zamanı gelince sesli söyleyeceğim.", {"reminder": item}, verified=True)


def get_reminders(query: str = "upcoming", limit: int = 8, list_name: str = "") -> dict:
    now = _dt.datetime.now()
    q = str(query or "upcoming").strip().lower()
    items = [x for x in _load() if not x.get("done")]

    def due_of(x):
        try:
            return _dt.datetime.fromisoformat(x["due"]) if x.get("due") else None
        except Exception:
            return None

    if q == "today":
        items = [x for x in items if due_of(x) and due_of(x).date() == now.date()]
    elif q == "overdue":
        items = [x for x in items if due_of(x) and due_of(x) < now]
    elif q in {"upcoming", "next"}:
        items = [x for x in items if not due_of(x) or due_of(x) >= now - _dt.timedelta(minutes=1)]
    items.sort(key=lambda x: due_of(x) or _dt.datetime.max)
    if q == "next":
        items = items[:1]
    items = items[: max(1, int(limit or 8))]
    rows = [{"id": x["id"], "title": x["title"], "when": _fmt(due_of(x)) if due_of(x) else "zamansız"} for x in items]
    if not rows:
        return outcome_success("Bekleyen hatırlatıcı yok.", {"reminders": []}, verified=True)
    text = "; ".join(f"{r['title']} ({r['when']})" for r in rows)
    return outcome_success(f"{len(rows)} hatırlatıcı: {text}", {"reminders": rows}, verified=True)


def complete_reminder(title_or_id: str) -> dict:
    """Mark a reminder done (used for 'X hatırlatıcısını sil/iptal et')."""
    needle = str(title_or_id or "").strip().casefold()
    with _LOCK:
        items = _load()
        hits = [x for x in items if not x.get("done") and (x.get("id") == needle or needle in str(x.get("title", "")).casefold())]
        if len(hits) != 1:
            return outcome_failure(
                "Hatırlatıcı bulunamadı." if not hits else "Birden fazla hatırlatıcı eşleşti; hangisi olduğunu belirt.",
                {"matches": [{"id": h["id"], "title": h["title"]} for h in hits]},
            )
        hits[0]["done"] = True
        _save(items)
    return outcome_success(f"Hatırlatıcı iptal edildi: {hits[0]['title']}", {"reminder": hits[0]}, verified=True)


def pop_due_reminders() -> list[dict]:
    """Return reminders whose time has come and mark them as fired (called by the scheduler)."""
    now = _dt.datetime.now()
    fired = []
    with _LOCK:
        items = _load()
        changed = False
        for x in items:
            if x.get("done") or x.get("fired") or not x.get("due"):
                continue
            try:
                due = _dt.datetime.fromisoformat(x["due"])
            except Exception:
                continue
            if due <= now:
                x["fired"] = True
                x["done"] = True
                fired.append(dict(x))
                changed = True
        if changed:
            _save(items)
    return fired
