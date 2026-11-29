"""Proje çalışma alanı yönetimi.

ALEX'in yaptığı projeler artık kendi dosyalarının (JARVIS V2 WINDOWS) içine
değil, Masaüstünde ayrı bir yere açılır:

    <Masaüstü>/ALEX_Projeler/<proje-adı>/

Böylece her proje kendi klasöründe durur, birbirine ve ALEX'in koduna karışmaz.
"""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path

from agents.known_folders import get_known_folder

BASE_DIR = Path(__file__).resolve().parent.parent  # JARVIS V2 WINDOWS


def projects_root() -> Path:
    try:
        root = get_known_folder("desktop") / "ALEX_Projeler"
    except Exception:
        root = BASE_DIR / "ALEX_Projeler"
    root.mkdir(parents=True, exist_ok=True)
    return root


def allowed_roots() -> list[Path]:
    """Dosya araçlarının yazmasına izin verilen kökler."""
    roots = [BASE_DIR.resolve()]
    try:
        roots.append(projects_root().resolve())
    except Exception:
        pass
    # Eski projeler BASE_DIR/agent_projects içindeydi; onlar da BASE_DIR altında, zaten kapsanıyor.
    return roots


def is_allowed(path: Path) -> bool:
    try:
        p = path.resolve()
    except Exception:
        return False
    for root in allowed_roots():
        try:
            p.relative_to(root)
            return True
        except Exception:
            continue
    return False


def slugify(name: str) -> str:
    """'Benim Hesap Makinem!' -> 'benim-hesap-makinem'."""
    text = unicodedata.normalize("NFKD", str(name or "")).encode("ascii", "ignore").decode()
    text = text.lower()
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    return text or "proje"


def unique_project_dir(name: str) -> Path:
    root = projects_root()
    slug = slugify(name)
    candidate = root / slug
    i = 2
    while candidate.exists():
        candidate = root / f"{slug}-{i}"
        i += 1
    return candidate


# ──────────────────────────────────────────────────────────────────────────
#  Proje kaydı (memory/projects.json) — "projelerim", "son projem", çalıştırma
# ──────────────────────────────────────────────────────────────────────────
import json as _json
import time as _time

_REGISTRY = BASE_DIR / "memory" / "projects.json"


def _load_registry() -> list:
    try:
        data = _json.loads(_REGISTRY.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _save_registry(items: list) -> None:
    try:
        _REGISTRY.parent.mkdir(parents=True, exist_ok=True)
        _REGISTRY.write_text(_json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def register_project(name: str, path: str, request: str = "") -> None:
    items = _load_registry()
    # Aynı yol varsa güncelle
    items = [x for x in items if x.get("path") != path]
    items.append({
        "name": str(name or "proje"),
        "path": str(path),
        "request": str(request or ""),
        "created": _time.strftime("%Y-%m-%d %H:%M"),
        "ts": _time.time(),
    })
    _save_registry(items)


def list_projects(limit: int = 20) -> dict:
    from core.tool_outcome import outcome_success
    items = sorted(_load_registry(), key=lambda x: x.get("ts", 0), reverse=True)
    items = items[: max(1, int(limit or 20))]
    if not items:
        return outcome_success("Henüz kayıtlı projen yok.", {"projects": []}, verified=True)
    rows = [{"name": x.get("name"), "path": x.get("path"), "created": x.get("created")} for x in items]
    text = "; ".join(f"{r['name']} ({r['created']})" for r in rows)
    return outcome_success(f"{len(rows)} proje: {text}", {"projects": rows}, verified=True)


def latest_project() -> dict | None:
    items = sorted(_load_registry(), key=lambda x: x.get("ts", 0), reverse=True)
    return items[0] if items else None
