"""ALEX — Çalışma/sınav koçu: sınav tarihi takibi + geri sayım.

add_exam(): bir dersin sınav tarihini kaydeder.
list_exams(): yaklaşan sınavları geri sayımla listeler ('X dersine 5 gün kaldı').
remove_exam(): bir sınavı siler.
Veriler memory/exams.json içinde durur. (Çalışma/anlatma/quiz kısmı sohbetle, ALEX'in
kendi aklıyla yapılır — prompt'taki çalışma modu kurallarına göre.)
"""
from __future__ import annotations

import datetime as _dt
import json
import threading
from pathlib import Path

from core.tool_outcome import outcome_failure, outcome_success

BASE_DIR = Path(__file__).resolve().parent.parent
_STORE = BASE_DIR / "memory" / "exams.json"
_LOCK = threading.Lock()

_TR_DAYS = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]


def _load() -> list:
    try:
        d = json.loads(_STORE.read_text(encoding="utf-8"))
        return d if isinstance(d, list) else []
    except Exception:
        return []


def _save(items: list) -> None:
    try:
        _STORE.parent.mkdir(parents=True, exist_ok=True)
        _STORE.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def _parse(date_iso: str, time_str: str = "") -> _dt.datetime | None:
    s = (date_iso or "").strip()
    if not s:
        return None
    t = (time_str or "").strip()
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            if "%H" in fmt:
                return _dt.datetime.strptime(f"{s[:10]} {t or '09:00'}", fmt)
            return _dt.datetime.strptime(s[:10], fmt)
        except Exception:
            continue
    try:
        return _dt.datetime.fromisoformat(s)
    except Exception:
        return None


def _countdown(when: _dt.datetime) -> str:
    now = _dt.datetime.now()
    days = (when.date() - now.date()).days
    gun = _TR_DAYS[when.weekday()]
    tarih = when.strftime("%d.%m.%Y")
    if days < 0:
        return f"{tarih} ({gun}) — geçti"
    if days == 0:
        return f"BUGÜN ({tarih})"
    if days == 1:
        return f"YARIN ({tarih}, {gun})"
    return f"{days} gün kaldı ({tarih}, {gun})"


def add_exam(course: str, date: str, time: str = "", note: str = "") -> dict:
    course = (course or "").strip()
    if not course:
        return outcome_failure("Hangi dersin sınavı? Ders adı gerekli.", {})
    when = _parse(date, time)
    if when is None:
        return outcome_failure("Tarihi anlayamadım. 'YYYY-AA-GG' ver (ör. 2026-12-20).", {"date": date})
    with _LOCK:
        items = [x for x in _load() if x.get("course", "").casefold() != course.casefold()]
        items.append({
            "course": course,
            "when": when.isoformat(timespec="minutes"),
            "note": (note or "").strip(),
        })
        _save(items)
    return outcome_success(
        f"{course} sınavı kaydedildi: {_countdown(when)}.",
        {"course": course, "when": when.isoformat()}, verified=True,
    )


def list_exams() -> dict:
    now = _dt.datetime.now()
    rows = []
    for x in _load():
        w = _parse(x.get("when", ""))
        if w is None:
            continue
        rows.append((w, x))
    rows = [r for r in rows if r[0].date() >= now.date()]
    rows.sort(key=lambda r: r[0])
    if not rows:
        return outcome_success("Kayıtlı yaklaşan sınav yok.", {"exams": []}, verified=True)
    parts = []
    out = []
    for w, x in rows:
        line = f"{x['course']}: {_countdown(w)}"
        if x.get("note"):
            line += f" — {x['note']}"
        parts.append(line)
        out.append({"course": x["course"], "when": x["when"], "countdown": _countdown(w)})
    return outcome_success("Yaklaşan sınavlar — " + "; ".join(parts), {"exams": out}, verified=True)


def remove_exam(course: str) -> dict:
    course = (course or "").strip()
    with _LOCK:
        items = _load()
        kept = [x for x in items if x.get("course", "").casefold() != course.casefold()]
        if len(kept) == len(items):
            return outcome_failure(f"'{course}' adlı kayıtlı sınav bulamadım.", {})
        _save(kept)
    return outcome_success(f"{course} sınavı listeden silindi.", {"course": course}, verified=True)
