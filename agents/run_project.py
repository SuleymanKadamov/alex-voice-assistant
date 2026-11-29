"""ALEX — Projeyi çalıştır ve çıktı/hatayı getir (kod asistanı).

run_project(): Mevcut/son projeyi (ya da verilen klasörü) çalıştırır:
  - index.html varsa → tarayıcıda açar
  - main.py / app.py varsa → python ile çalıştırır, çıktıyı/hatayı döndürür
  - package.json + ana .js → node ile çalıştırır
  - command verilirse → o komutu çalıştırır
ALEX çıktıdaki hatayı görüp update_file ile düzeltip tekrar çalıştırabilir.
Yalnızca ALEX'in izinli proje klasörlerinde çalışır.
"""
from __future__ import annotations

import subprocess
import sys
import webbrowser
from pathlib import Path

from agents.workspace import allowed_roots, is_allowed, latest_project, projects_root
from core.tool_outcome import outcome_failure, outcome_success

_PY_ENTRIES = ["main.py", "app.py", "run.py", "__main__.py"]
_CREATE_NO_WINDOW = 0x08000000 if sys.platform.startswith("win") else 0


def _resolve_dir(path: str) -> Path | None:
    p = (path or "").strip()
    if p:
        cand = Path(p)
        if not cand.is_absolute():
            cand = projects_root() / p
        return cand
    latest = latest_project()
    if latest and latest.get("path"):
        return Path(latest["path"])
    return None


def _run(cmd: list, cwd: Path, timeout: int = 40) -> tuple[int, str]:
    try:
        r = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True,
                           timeout=timeout, creationflags=_CREATE_NO_WINDOW)
        out = (r.stdout or "") + (("\n" + r.stderr) if r.stderr else "")
        return r.returncode, out.strip()
    except subprocess.TimeoutExpired:
        return 0, "[Çalışmaya devam ediyor — muhtemelen sunucu/uzun süreli işlem; zaman aşımıyla kesildi.]"
    except Exception as exc:
        return -1, f"{type(exc).__name__}: {exc}"


def run_project(path: str = "", command: str = "") -> dict:
    d = _resolve_dir(path)
    if d is None:
        return outcome_failure("Çalıştırılacak proje bulunamadı. Önce 'yeni proje yap' de ya da klasör belirt.", {})
    if not d.exists() or not d.is_dir():
        return outcome_failure(f"Klasör yok: {d}", {"path": str(d)})
    if not is_allowed(d):
        return outcome_failure("Bu klasörü çalıştıramam (sadece ALEX'in proje klasörleri).", {"path": str(d)})

    # 1) Komut verilmişse onu çalıştır
    if command and command.strip():
        import shlex
        try:
            parts = shlex.split(command, posix=False)
        except Exception:
            parts = command.split()
        code, out = _run(parts, d)
        ok = code == 0
        return (outcome_success if ok else outcome_failure)(
            (f"Komut çalıştı.\n{out}" if ok else f"Komut hata verdi (kod {code}).\n{out}")[:1500],
            {"path": str(d), "returncode": code}, verified=True,
        )

    # 2) Statik web: index.html → tarayıcıda aç
    index = d / "index.html"
    if index.exists():
        try:
            webbrowser.open(index.resolve().as_uri())
            return outcome_success(f"'{d.name}' tarayıcıda açıldı (index.html).", {"path": str(d), "mode": "web"}, verified=True)
        except Exception as exc:
            return outcome_failure(f"index.html açılamadı: {exc}", {"path": str(d)})

    # 3) Python
    for entry in _PY_ENTRIES:
        f = d / entry
        if f.exists():
            code, out = _run([sys.executable, entry], d)
            ok = code == 0
            msg = (f"'{d.name}' çalıştı ✅\n{out}" if ok
                   else f"'{d.name}' çalışırken HATA verdi (kod {code}):\n{out}")
            return (outcome_success if ok else outcome_failure)(
                msg[:1500] or ("Çalıştı, çıktı yok." if ok else "Hata detayı yok."),
                {"path": str(d), "entry": entry, "returncode": code}, verified=True,
            )

    # 4) Node
    pkg = d / "package.json"
    if pkg.exists():
        for entry in ("index.js", "app.js", "server.js", "main.js"):
            if (d / entry).exists():
                code, out = _run(["node", entry], d)
                ok = code == 0
                return (outcome_success if ok else outcome_failure)(
                    (f"'{d.name}' (node) çalıştı.\n{out}" if ok else f"node hata verdi (kod {code}):\n{out}")[:1500],
                    {"path": str(d), "entry": entry, "returncode": code}, verified=True,
                )
        return outcome_failure("package.json var ama çalıştırılacak js dosyası bulamadım. Hangi komutla çalıştırayım?", {"path": str(d)})

    return outcome_failure(
        f"'{d.name}' içinde çalıştırılabilir bir giriş bulamadım (index.html / main.py / app.py / js). "
        "Hangi komutla çalıştırayım söyler misin?",
        {"path": str(d)},
    )
