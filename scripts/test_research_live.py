"""Gercek internet ile web_research testi (ALEX'i acmadan)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from actions.research import web_research  # noqa: E402

for q in ["altın fiyatları", "yapay zeka nedir"]:
    out = web_research(q, max_sources=3)
    ev = out.get("evidence") or {}
    print("=" * 60)
    print("SORGU   :", q)
    print("SONUC   :", "BASARILI" if out.get("success") else "BASARISIZ", "|", out.get("result") or out.get("error"))
    print("ARAMA   :", ev.get("search_provider"))
    print("KAYNAK  :", [s.get("url") for s in ev.get("sources_successful", [])])
    print("OZET    :\n" + (ev.get("summary") or "")[:1500])
