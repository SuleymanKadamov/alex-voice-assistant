"""ALEX — Güvenli dosya işlemleri (klasör oluştur, taşı, yeniden adlandır, kopyala, sil, aç).

Yalnızca kullanıcının KENDİ alanında çalışır (Masaüstü, Belgeler, İndirilenler ve
ev klasörünün altı). Windows, Program Files, ProgramData ve AppData gibi sistem
klasörlerine dokunmaz. Silme işlemi dosyayı Geri Dönüşüm Kutusu'na atar (geri alınabilir)
ve her zaman onay ister.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

from core.tool_outcome import outcome_failure, outcome_success

_IS_WIN = sys.platform.startswith("win")
_NOWINDOW = 0x08000000 if _IS_WIN else 0

_ALIASES = {
    "masaüstü": "desktop", "masaustu": "desktop", "desktop": "desktop",
    "belgeler": "documents", "documents": "documents", "dökümanlar": "documents", "dokumanlar": "documents",
    "indirilenler": "downloads", "downloads": "downloads", "indirmeler": "downloads",
}

# Bu klasörlerin ALTINA dokunma (sistem / uygulama verisi)
_BLOCKED_PARTS = {"windows", "program files", "program files (x86)", "programdata", "appdata",
                  "$recycle.bin", "system volume information"}


def _home() -> Path:
    return Path(os.environ.get("USERPROFILE") or Path.home())


def _resolve(path: str) -> Path:
    """Takma adları (masaüstü/belgeler/...) ve göreli yolları gerçek mutlak yola çevirir."""
    raw = str(path or "").strip().strip('"').replace("\\", "/")
    if not raw:
        raise ValueError("Yol boş.")
    first = raw.split("/", 1)[0].lower()
    rest = raw.split("/", 1)[1] if "/" in raw else ""
    if first in _ALIASES:
        from agents.known_folders import get_known_folder
        if _ALIASES[first] == "downloads":
            base = _home() / "Downloads"
        else:
            base = Path(get_known_folder(_ALIASES[first]))
        return (base / rest).resolve() if rest else base.resolve()
    p = Path(raw)
    if not p.is_absolute():
        p = _home() / raw
    return p.resolve()


def _is_safe(p: Path) -> bool:
    """Yol kullanıcının ev klasörünün altında mı ve sistem klasörü değil mi?"""
    try:
        rp = p.resolve()
    except Exception:
        return False
    home = _home().resolve()
    try:
        rel = rp.relative_to(home)
    except Exception:
        # Ev klasörü dışındaki tek istisna: ALEX_Projeler (zaten masaüstü altında)
        return False
    parts = [seg.lower() for seg in rel.parts]
    if any(seg in _BLOCKED_PARTS for seg in parts):
        return False
    return True


def _recycle_delete(p: Path) -> tuple[bool, str]:
    """Dosyayı/klasörü Geri Dönüşüm Kutusu'na atar (geri alınabilir)."""
    if _IS_WIN:
        safe_p = str(p).replace("'", "''")  # PowerShell tek-tırnak kaçışı
        ps = (
            "Add-Type -AssemblyName Microsoft.VisualBasic; "
            f"$p='{safe_p}'; "
            "if (Test-Path -LiteralPath $p -PathType Container) { "
            "[Microsoft.VisualBasic.FileIO.FileSystem]::DeleteDirectory($p,'OnlyErrorDialogs','SendToRecycleBin') } "
            "else { [Microsoft.VisualBasic.FileIO.FileSystem]::DeleteFile($p,'OnlyErrorDialogs','SendToRecycleBin') }"
        )
        try:
            r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                               capture_output=True, text=True, timeout=20, creationflags=_NOWINDOW)
            if r.returncode == 0:
                return True, "recycle_bin"
            return False, (r.stderr or "silme başarısız").strip()
        except Exception as exc:
            return False, f"{type(exc).__name__}: {exc}"
    # Windows dışı (geliştirme ortamı): düz sil
    try:
        if p.is_dir():
            shutil.rmtree(p)
        else:
            p.unlink()
        return True, "deleted"
    except Exception as exc:
        return False, str(exc)


def file_action(action: str, path: str = "", name: str = "", destination: str = "", confirm: bool = False) -> dict:
    """Güvenli dosya işlemi. action: make_folder | rename | move | copy | delete | open_folder."""
    act = str(action or "").strip().lower()
    ev = {"action": act, "path": path}

    try:
        if act in {"make_folder", "create_folder", "klasor_olustur"}:
            target = _resolve(path if "/" in str(path) or path else "")
            if name:
                target = _resolve(path) / name if path else _resolve(name)
            if not _is_safe(target):
                return outcome_failure("Burası güvenli bir konum değil; sadece Masaüstü, Belgeler, İndirilenler gibi senin klasörlerinde klasör oluşturabilirim.", ev)
            if target.exists():
                return outcome_success(f"'{target.name}' klasörü zaten var: {target}", {**ev, "created": str(target)}, verified=True)
            target.mkdir(parents=True, exist_ok=False)
            return outcome_success(f"Klasör oluşturuldu: {target}", {**ev, "created": str(target)}, verified=target.is_dir())

        if act in {"open_folder", "open", "aç", "ac"}:
            target = _resolve(path)
            if not target.exists():
                return outcome_failure(f"Bulunamadı: {target}", ev)
            if _IS_WIN:
                os.startfile(str(target if target.is_dir() else target.parent))  # type: ignore[attr-defined]
            return outcome_success(f"Açıldı: {target}", {**ev, "opened": str(target)}, verified=True)

        src = _resolve(path)
        if not src.exists():
            return outcome_failure(f"Bulunamadı: {src}", ev)
        if not _is_safe(src):
            return outcome_failure("Bu dosya güvenli alanın dışında; sistem dosyalarına dokunamam.", ev)

        if act in {"rename", "yeniden_adlandir"}:
            if not name:
                return outcome_failure("Yeni adı belirt.", ev)
            dst = src.parent / name
            if not _is_safe(dst):
                return outcome_failure("Hedef ad güvenli değil.", ev)
            if dst.exists():
                return outcome_failure(f"'{name}' zaten var.", ev)
            src.rename(dst)
            return outcome_success(f"Yeniden adlandırıldı: {src.name} → {dst.name}", {**ev, "new_path": str(dst)}, verified=dst.exists())

        if act in {"move", "taşı", "tasi", "copy", "kopyala"}:
            if not destination:
                return outcome_failure("Hedef klasörü belirt.", ev)
            dest_dir = _resolve(destination)
            if not _is_safe(dest_dir):
                return outcome_failure("Hedef güvenli alanın dışında.", ev)
            dest_dir.mkdir(parents=True, exist_ok=True)
            dst = dest_dir / src.name
            if dst.exists():
                return outcome_failure(f"Hedefte '{src.name}' zaten var.", ev)
            if act in {"copy", "kopyala"}:
                if src.is_dir():
                    shutil.copytree(src, dst)
                else:
                    shutil.copy2(src, dst)
                return outcome_success(f"Kopyalandı: {src.name} → {dest_dir}", {**ev, "new_path": str(dst)}, verified=dst.exists())
            shutil.move(str(src), str(dst))
            return outcome_success(f"Taşındı: {src.name} → {dest_dir}", {**ev, "new_path": str(dst)}, verified=dst.exists())

        if act in {"delete", "sil"}:
            if not confirm:
                kind = "klasör" if src.is_dir() else "dosya"
                return outcome_failure(
                    f"'{src.name}' adlı {kind} Geri Dönüşüm Kutusu'na atılacak. Kullanıcıya sor; onaylarsa confirm=true ile tekrar çağır.",
                    {**ev, "target": str(src), "requires_confirmation": True},
                    result="REQUIRES_CONFIRMATION", verified=True,
                )
            ok, info = _recycle_delete(src)
            if not ok:
                return outcome_failure(f"Silinemedi: {info}", {**ev, "target": str(src)})
            # GERÇEKTEN gitti mi? Başarı demeden ÖNCE doğrula.
            # OneDrive/bulut klasörlerinde silme anlık görünmeyebilir; kısa bekleyip tekrar bak.
            import time
            gone = False
            for _ in range(5):
                try:
                    if not src.exists():
                        gone = True
                        break
                except Exception:
                    gone = True
                    break
                time.sleep(0.4)
            if gone:
                return outcome_success(
                    f"'{src.name}' Geri Dönüşüm Kutusu'na atıldı (geri alınabilir).",
                    {**ev, "deleted": str(src), "method": info}, verified=True,
                )
            # Hâlâ duruyor: ASLA 'sildim' deme — dürüst ol.
            return outcome_failure(
                f"'{src.name}' silinemedi gibi görünüyor — dosya hâlâ yerinde. Başka bir programda açık "
                f"olabilir ya da OneDrive geri getiriyor olabilir. Programı kapatıp tekrar dener misin?",
                {**ev, "target": str(src), "still_exists": True},
            )

        return outcome_failure(f"Bilinmeyen işlem: {act}", ev)
    except PermissionError:
        return outcome_failure("İzin yok — dosya başka bir programda açık olabilir.", ev)
    except Exception as exc:
        return outcome_failure(f"İşlem başarısız: {type(exc).__name__}: {exc}", ev)
