"""ALEX — Günaydın brifingi: saat/tarih + hava + bugünkü hatırlatmalar.

morning_brief(): tek seferlik özet (kullanıcı 'brifing ver' / 'günaydın' deyince).
set_brief_time(): her sabah otomatik brifing saatini ayarlar (ör. '08:30'); 'kapat' kapatır.
Otomatik tetikleme main.py içindeki _brief_watcher ile yapılır.
"""
from __future__ import annotations

import datetime as _dt

from app_config import get_app_config_value, save_app_config
from core.tool_outcome import outcome_failure, outcome_success

_TR_DAYS = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]
_TR_MONTHS = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran",
              "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]


def _greeting(h: int) -> str:
    if h < 11:
        return "Günaydın"
    if h < 18:
        return "İyi günler"
    return "İyi akşamlar"


def morning_brief(location: str = "") -> dict:
    now = _dt.datetime.now()
    greet = _greeting(now.hour)
    gun = _TR_DAYS[now.weekday()]
    tarih = f"{now.day} {_TR_MONTHS[now.month - 1]} {now.year}"
    saat = now.strftime("%H:%M")

    # Hava
    try:
        from actions.weather import get_weather_summary
        weather = get_weather_summary(location or "Istanbul")
    except Exception:
        weather = "Hava durumu şu an alınamadı."

    # Bugünkü hatırlatmalar
    rows = []
    try:
        from actions.reminders import get_reminders
        rem = get_reminders(query="today", limit=10)
        rows = ((rem or {}).get("evidence", {}) or {}).get("reminders", []) or []
    except Exception:
        rows = []
    if rows:
        rem_part = "Bugün için: " + "; ".join(f"{r.get('title')} ({r.get('when')})" for r in rows) + "."
    else:
        rem_part = "Bugün planlı bir hatırlatman yok."

    summary = f"{greet}! Bugün {gun}, {tarih}, saat {saat}. {weather} {rem_part}"
    return outcome_success(
        summary,
        {"time": saat, "date": tarih, "weather": weather, "reminders": rows},
        verified=True,
    )


def set_brief_time(time_str: str) -> dict:
    """Her sabah otomatik brifing saatini ayarla ('08:30') ya da kapat ('kapat'/'off')."""
    t = str(time_str or "").strip().lower()
    if t in {"kapat", "off", "iptal", "kapalı", "yok"}:
        save_app_config({"morning_brief_time": ""})
        return outcome_success("Otomatik günaydın brifingini kapattım.", {"enabled": False}, verified=True)
    # HH:MM doğrula
    t = t.replace(".", ":")
    parts = t.split(":")
    try:
        hh = int(parts[0]); mm = int(parts[1]) if len(parts) > 1 else 0
        assert 0 <= hh <= 23 and 0 <= mm <= 59
    except Exception:
        return outcome_failure("Saati 'SS:DD' şeklinde ver (ör. 08:30).", {"input": time_str})
    norm = f"{hh:02d}:{mm:02d}"
    save_app_config({"morning_brief_time": norm, "morning_brief_last": ""})
    return outcome_success(
        f"Her gün saat {norm}'da (ALEX açıksa) sana otomatik brifing vereceğim.",
        {"enabled": True, "time": norm}, verified=True,
    )
