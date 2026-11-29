"""ALEX'in bilgisayarı tanıması, güvenlik ve kaynak araçları.

Hepsi YALNIZCA bu bilgisayar hakkında bilgi toplar ve dışarı hiçbir şey göndermez.
- system_map       : Sürücüler, büyük klasörler, kurulu programlar, önemli klasörler.
- security_check   : Windows Defender, güvenlik duvarı, güncelleme, açık portlar, başlangıç
                     programları (SAVUNMA amaçlı durum kontrolü).
- resource_report  : En çok RAM kullanan uygulamalar, disk doluluğu, geçici dosya boyutu.
- clean_temp       : Geçici (temp) dosyaları siler — SADECE onayla (confirm=True).
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from core.tool_outcome import outcome_failure, outcome_success

BASE_DIR = Path(__file__).resolve().parent.parent
MAP_CACHE = BASE_DIR / "memory" / "system_map.json"

_IS_WIN = sys.platform.startswith("win")
_NOWINDOW = 0x08000000 if _IS_WIN else 0  # CREATE_NO_WINDOW


def _run(cmd: list[str] | str, timeout: int = 20, shell: bool = False) -> tuple[bool, str]:
    try:
        p = subprocess.run(
            cmd, shell=shell, capture_output=True, text=True, timeout=timeout,
            creationflags=_NOWINDOW, encoding="utf-8", errors="ignore",
        )
        out = (p.stdout or "") + (("\n" + p.stderr) if p.returncode != 0 and p.stderr else "")
        return p.returncode == 0, out.strip()
    except Exception as exc:
        return False, f"{type(exc).__name__}: {exc}"


def _ps(script: str, timeout: int = 25) -> tuple[bool, str]:
    """Run a PowerShell snippet and return its text output."""
    return _run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
        timeout=timeout,
    )


def _human(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


# ---------------------------------------------------------------- system_map
def _list_drives() -> list[dict]:
    drives = []
    if _IS_WIN:
        import string
        import ctypes
        bitmask = ctypes.windll.kernel32.GetLogicalDrives()
        for i, letter in enumerate(string.ascii_uppercase):
            if not (bitmask >> i) & 1:
                continue
            root = f"{letter}:\\"
            try:
                total, used, free = shutil.disk_usage(root)
                drives.append({
                    "drive": root, "total": _human(total), "free": _human(free),
                    "used_pct": round(used / total * 100) if total else 0,
                })
            except Exception:
                continue
    else:
        total, used, free = shutil.disk_usage("/")
        drives.append({"drive": "/", "total": _human(total), "free": _human(free),
                       "used_pct": round(used / total * 100) if total else 0})
    return drives


def _top_folders(base: Path, limit: int = 8) -> list[dict]:
    """Largest immediate subfolders of `base` (shallow, best-effort)."""
    out = []
    try:
        for child in base.iterdir():
            if not child.is_dir():
                continue
            size = 0
            try:
                for root, _dirs, files in os.walk(child):
                    for f in files:
                        try:
                            size += os.path.getsize(os.path.join(root, f))
                        except Exception:
                            pass
                    if size > 5_000_000_000:  # cap walk cost per folder
                        break
            except Exception:
                pass
            out.append({"name": child.name, "path": str(child), "size": _human(size), "_bytes": size})
    except Exception:
        return []
    out.sort(key=lambda x: x["_bytes"], reverse=True)
    for o in out:
        o.pop("_bytes", None)
    return out[:limit]


def _installed_programs(limit: int = 60) -> list[str]:
    names: set[str] = set()
    if _IS_WIN:
        try:
            import winreg
            roots = [
                (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
                (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
                (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
            ]
            for hive, path in roots:
                try:
                    with winreg.OpenKey(hive, path) as key:
                        for i in range(winreg.QueryInfoKey(key)[0]):
                            try:
                                sub = winreg.EnumKey(key, i)
                                with winreg.OpenKey(key, sub) as sk:
                                    name, _ = winreg.QueryValueEx(sk, "DisplayName")
                                    try:
                                        sysc, _ = winreg.QueryValueEx(sk, "SystemComponent")
                                        if sysc:
                                            continue
                                    except OSError:
                                        pass
                                    if name and "update" not in name.lower():
                                        names.add(str(name).strip())
                            except OSError:
                                continue
                except OSError:
                    continue
        except Exception:
            pass
    return sorted(names)[:limit]


def system_map(scope: str = "summary", refresh: bool = False) -> dict:
    """Bilgisayarın haritasını çıkarır (sürücüler, büyük klasörler, kurulu programlar)."""
    # Cache: taraması pahalı, 1 saat geçerli say.
    if not refresh and MAP_CACHE.exists():
        try:
            cached = json.loads(MAP_CACHE.read_text(encoding="utf-8"))
            if time.time() - cached.get("_ts", 0) < 3600:
                cached["_from_cache"] = True
                return outcome_success(_map_summary(cached), cached, verified=True)
        except Exception:
            pass

    data: dict = {"_ts": time.time()}
    data["drives"] = _list_drives()
    try:
        from agents.known_folders import get_known_folder
        home = Path(os.environ.get("USERPROFILE") or Path.home())
        desktop = get_known_folder("desktop")
        documents = get_known_folder("documents")
    except Exception:
        home = Path.home(); desktop = home / "Desktop"; documents = home / "Documents"
    data["known_folders"] = {"home": str(home), "desktop": str(desktop), "documents": str(documents)}
    data["desktop_items"] = _top_folders(desktop, limit=10)
    data["home_folders"] = _top_folders(home, limit=10)
    data["installed_programs"] = _installed_programs()
    data["program_count"] = len(data["installed_programs"])

    try:
        MAP_CACHE.parent.mkdir(parents=True, exist_ok=True)
        MAP_CACHE.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass
    return outcome_success(_map_summary(data), data, verified=True)


def _map_summary(data: dict) -> str:
    parts = []
    for d in data.get("drives", []):
        parts.append(f"{d['drive']} {d['free']} boş / {d['total']} (%{d['used_pct']} dolu)")
    big = data.get("desktop_items", [])[:3]
    if big:
        parts.append("Masaüstünde en büyük: " + ", ".join(f"{b['name']} ({b['size']})" for b in big))
    parts.append(f"{data.get('program_count', 0)} kurulu program biliniyor")
    return ". ".join(parts) + "."


# ---------------------------------------------------------------- security
def security_check() -> dict:
    """Bilgisayarın güvenlik durumunu (savunma) kontrol eder ve sade dille özetler."""
    if not _IS_WIN:
        return outcome_failure("Güvenlik kontrolü yalnızca Windows'ta çalışır.", {}, result="BLOCKED")

    ev: dict = {}
    findings: list[str] = []
    good: list[str] = []

    ok, out = _ps(
        "$s=Get-MpComputerStatus; "
        "'RT=' + $s.RealTimeProtectionEnabled + ';AV=' + $s.AntivirusEnabled + "
        "';SIG=' + $s.AntivirusSignatureAge + ';LASTSCAN=' + $s.QuickScanAge"
    )
    ev["defender_raw"] = out
    if ok and "RT=" in out:
        rt = "RT=True" in out
        sig_age = None
        for tok in out.split(";"):
            if tok.startswith("SIG="):
                try:
                    sig_age = int(tok.split("=")[1])
                except Exception:
                    pass
        if rt:
            good.append("Windows Defender gerçek zamanlı koruma açık")
        else:
            findings.append("Windows Defender gerçek zamanlı koruma KAPALI — açman önerilir")
        if sig_age is not None and sig_age > 3:
            findings.append(f"Virüs tanımları {sig_age} gün eski — güncellemen iyi olur")
    else:
        ev["defender_error"] = out

    ok, out = _ps(
        "(Get-NetFirewallProfile | ForEach-Object { $_.Name + '=' + $_.Enabled }) -join ';'"
    )
    ev["firewall_raw"] = out
    if ok and "=" in out:
        off = [seg.split("=")[0] for seg in out.split(";") if seg.endswith("=False")]
        if off:
            findings.append("Güvenlik duvarı şu profillerde kapalı: " + ", ".join(off))
        else:
            good.append("Güvenlik duvarı tüm profillerde açık")

    ok, out = _run(["netstat", "-ano", "-p", "TCP"], timeout=15)
    if ok:
        listening = [ln for ln in out.splitlines() if "LISTENING" in ln]
        ext = [ln for ln in listening if not ("127.0.0.1" in ln or "[::1]" in ln)]
        ev["listening_count"] = len(listening)
        ev["externally_listening"] = len(ext)
        if ext:
            findings.append(f"{len(ext)} port dışarıya açık dinliyor (çoğu normaldir ama bilmek iyi)")

    ok, out = _ps(
        "(Get-CimInstance Win32_StartupCommand | Select-Object -First 25 | "
        "ForEach-Object { $_.Name }) -join ';'"
    )
    if ok and out:
        items = [x for x in out.split(";") if x]
        ev["startup_items"] = items
        if len(items) > 12:
            findings.append(f"{len(items)} program bilgisayarla birlikte başlıyor — bu, açılışı yavaşlatır")

    ev["findings"] = findings
    ev["good"] = good
    if not findings:
        summary = "Güvenlik durumu iyi görünüyor. " + (". ".join(good[:3]) + "." if good else "")
        return outcome_success(summary, ev, verified=True)
    summary = "Dikkat edilecek noktalar: " + "; ".join(findings) + "."
    if good:
        summary += " İyi olan: " + ", ".join(good[:2]) + "."
    return outcome_success(summary, ev, verified=True, confidence="HIGH")


# ---------------------------------------------------------------- resources
def resource_report() -> dict:
    """En çok RAM kullanan uygulamalar, disk doluluğu ve geçici dosya boyutu."""
    ev: dict = {}
    lines: list[str] = []
    try:
        import psutil
        vm = psutil.virtual_memory()
        ev["ram_used_pct"] = vm.percent
        ev["ram_total"] = _human(vm.total)
        procs = {}
        for p in psutil.process_iter(["name", "memory_info"]):
            try:
                nm = p.info["name"] or "?"
                procs[nm] = procs.get(nm, 0) + (p.info["memory_info"].rss if p.info["memory_info"] else 0)
            except Exception:
                continue
        top = sorted(procs.items(), key=lambda x: x[1], reverse=True)[:6]
        ev["top_memory"] = [{"name": n, "mem": _human(b)} for n, b in top]
        lines.append(f"RAM %{vm.percent} dolu ({_human(vm.total - vm.available)} / {_human(vm.total)}).")
        lines.append("En çok RAM kullananlar: " + ", ".join(f"{n} ({_human(b)})" for n, b in top) + ".")
    except Exception as exc:
        ev["ram_error"] = str(exc)

    ev["drives"] = _list_drives()
    for d in ev["drives"]:
        if d["used_pct"] >= 90:
            lines.append(f"{d['drive']} sürücüsü %{d['used_pct']} dolu, sadece {d['free']} boş — yer açman iyi olur.")

    temp_dirs = list({tempfile.gettempdir(), os.environ.get("TEMP", ""), os.environ.get("TMP", "")})
    temp_total = 0
    for td in temp_dirs:
        if td and os.path.isdir(td):
            try:
                for root, _d, files in os.walk(td):
                    for f in files:
                        try:
                            temp_total += os.path.getsize(os.path.join(root, f))
                        except Exception:
                            pass
                    if temp_total > 20_000_000_000:
                        break
            except Exception:
                pass
    ev["temp_size"] = _human(temp_total)
    if temp_total > 500_000_000:
        lines.append(f"Geçici dosyalar {_human(temp_total)} yer kaplıyor; 'geçici dosyaları temizle' dersen silebilirim.")

    return outcome_success(" ".join(lines) or "Sistem kaynakları normal görünüyor.", ev, verified=True)


def clean_temp(confirm: bool = False) -> dict:
    """Geçici dosyaları siler. SADECE confirm=True ile çalışır."""
    if not confirm:
        return outcome_failure(
            "Geçici dosyaları silmek için onay gerekiyor. Kullanıcıya sor, onaylarsa confirm=true ile tekrar çağır.",
            {"requires_confirmation": True}, result="REQUIRES_CONFIRMATION", verified=True,
        )
    temp_dirs = list({tempfile.gettempdir(), os.environ.get("TEMP", ""), os.environ.get("TMP", "")})
    freed = 0
    removed = 0
    errors = 0
    for td in temp_dirs:
        if not td or not os.path.isdir(td):
            continue
        for entry in Path(td).iterdir():
            try:
                if entry.is_file() or entry.is_symlink():
                    sz = entry.stat().st_size
                    entry.unlink(missing_ok=True)
                    freed += sz
                    removed += 1
                elif entry.is_dir():
                    sz = sum(f.stat().st_size for f in entry.rglob("*") if f.is_file())
                    shutil.rmtree(entry, ignore_errors=True)
                    freed += sz
                    removed += 1
            except Exception:
                errors += 1  # dosya kullanımda olabilir; atla
    return outcome_success(
        f"Geçici dosyalar temizlendi: ~{_human(freed)} yer açıldı ({removed} öğe silindi" +
        (f", {errors} öğe kullanımda olduğu için atlandı" if errors else "") + ").",
        {"freed": _human(freed), "removed": removed, "skipped": errors}, verified=True,
    )


# ---------------------------------------------------------------- dosya arama
_SKIP_DIRS = {
    "node_modules", "__pycache__", ".git", ".venv", "venv", "AppData", "Application Data",
    "$Recycle.Bin", "Windows", "Program Files", "Program Files (x86)", "ProgramData",
    ".cache", "Cache", "site-packages", ".selenium_chrome_profile",
}


def find_files(query: str, location: str = "", limit: int = 20) -> dict:
    """Bilgisayarda dosya/klasör arar (ada göre). Sistem ve program klasörlerini atlar."""
    q = str(query or "").strip()
    if not q:
        return outcome_failure("Ne arayacağımı belirt.", {})
    needle = q.casefold()
    try:
        from agents.known_folders import get_known_folder
        home = Path(os.environ.get("USERPROFILE") or Path.home())
    except Exception:
        home = Path.home()

    loc = str(location or "").strip().lower()
    roots: list[Path]
    if loc in {"desktop", "masaüstü", "masaustu"}:
        roots = [get_known_folder("desktop")]
    elif loc in {"documents", "belgeler"}:
        roots = [get_known_folder("documents")]
    elif loc in {"downloads", "indirilenler"}:
        roots = [home / "Downloads"]
    elif loc and Path(location).is_dir():
        roots = [Path(location)]
    else:
        roots = []
        for name in ("desktop", "documents"):
            try:
                roots.append(get_known_folder(name))
            except Exception:
                pass
        roots += [home / "Downloads", home]

    deadline = time.time() + 12.0
    matches: list[dict] = []
    seen = set()
    for root in roots:
        if not root or not Path(root).is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(root):
            if time.time() > deadline:
                break
            depth = len(Path(dirpath).relative_to(root).parts)
            if depth > 6:
                dirnames[:] = []
                continue
            dirnames[:] = [d for d in dirnames if d not in _SKIP_DIRS and not d.startswith(".")]
            for nm in list(dirnames) + filenames:
                if needle in nm.casefold():
                    full = os.path.join(dirpath, nm)
                    if full in seen:
                        continue
                    seen.add(full)
                    try:
                        is_dir = os.path.isdir(full)
                        size = "" if is_dir else _human(os.path.getsize(full))
                    except Exception:
                        is_dir, size = False, ""
                    matches.append({
                        "name": nm, "path": full, "type": "klasör" if is_dir else "dosya",
                        "size": size,
                        "exact": nm.casefold() == needle,
                    })
            if len(matches) >= limit * 4:
                break
        if time.time() > deadline:
            break
    matches.sort(key=lambda m: (not m["exact"], len(m["name"])))
    matches = matches[:limit]
    for m in matches:
        m.pop("exact", None)
    if not matches:
        return outcome_success(f"'{q}' ile eşleşen dosya/klasör bulunamadı.", {"query": q, "matches": []}, verified=True)
    top = matches[0]
    summary = f"{len(matches)} sonuç bulundu. İlk: {top['name']} — {top['path']}"
    return outcome_success(summary, {"query": q, "matches": matches}, verified=True)


# ---------------------------------------------------------------- öz-teşhis
def alex_health() -> dict:
    """ALEX'in kendi sağlığını kontrol eder: modüller, bağımlılıklar, ayarlar, sesler."""
    import importlib
    ev: dict = {}
    problems: list[str] = []

    modules = [
        "actions.volume_control", "actions.media_control", "actions.media",
        "actions.window_control", "actions.research", "actions.chrome_control",
        "actions.telegram", "actions.whatsapp", "actions.open_app", "actions.screen_vision",
        "actions.screen_check", "actions.system_tools", "actions.security_tools",
        "agents.file_tools", "agents.workspace", "agents.vscode_helper",
        "memory.contact_memory", "memory.memory_manager",
    ]
    mod_ok, mod_bad = [], {}
    for m in modules:
        try:
            importlib.import_module(m)
            mod_ok.append(m)
        except Exception as exc:
            mod_bad[m] = f"{type(exc).__name__}: {exc}"
    ev["modules_ok"] = len(mod_ok)
    ev["modules_failed"] = mod_bad
    if mod_bad:
        problems.append(f"{len(mod_bad)} modül yüklenemiyor: " + ", ".join(mod_bad.keys()))

    deps = {
        "pyaudio": "mikrofon/ses", "pycaw": "ses seviyesi", "comtypes": "Windows ses",
        "mss": "ekran görüntüsü", "selenium": "Telegram/WhatsApp web", "requests": "araştırma",
        "google.genai": "Gemini", "psutil": "sistem bilgisi", "pyautogui": "klavye/fare",
        "numpy": "görüntü işleme",
    }
    dep_missing = {}
    for d, why in deps.items():
        try:
            importlib.import_module(d)
        except Exception:
            dep_missing[d] = why
    ev["deps_missing"] = dep_missing
    if dep_missing:
        problems.append("Eksik paketler: " + ", ".join(f"{d} ({w})" for d, w in dep_missing.items()))

    # Ayarlar
    try:
        from app_config import get_app_config_value
        key = str(get_app_config_value("gemini_api_key", "") or "").strip()
        ev["gemini_key_set"] = bool(key)
        if not key:
            problems.append("Gemini API anahtarı ayarlı değil")
        ev["telegram_remote_set"] = bool(str(get_app_config_value("telegram_bot_token", "") or "").strip())
    except Exception as exc:
        problems.append(f"Ayarlar okunamadı: {exc}")

    # Sesler
    sfx = BASE_DIR / "SFX"
    missing_sfx = [n for n in ("Start.mp3", "Done.mp3", "Error.mp3", "Think.mp3", "HUD.mp3")
                   if not (sfx / n).exists()]
    ev["missing_sfx"] = missing_sfx
    if missing_sfx:
        problems.append("Eksik ses dosyaları: " + ", ".join(missing_sfx))

    ev["problems"] = problems
    if not problems:
        return outcome_success(
            f"ALEX sağlıklı görünüyor: {len(mod_ok)} modül yüklü, bağımlılıklar tam, ayarlar yerinde.",
            ev, verified=True,
        )
    return outcome_success("Bazı eksikler var: " + "; ".join(problems) + ".", ev, verified=True, confidence="HIGH")
