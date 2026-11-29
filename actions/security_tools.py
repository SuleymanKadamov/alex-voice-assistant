"""ALEX — Savunma Odaklı Siber Güvenlik Analizi.

Bu modül YALNIZCA bu bilgisayarı okur ve inceler. Hiçbir saldırı yapmaz,
başka bir sisteme dokunmaz, zararlı yazılım üretmez.

threat_scan(): Bilgisayardaki saldırı/tehdit BELİRTİLERİNİ toplar ve sade dille,
güven seviyesiyle ve MITRE ATT&CK ipuçlarıyla raporlar:
  - Başarısız oturum açma denemeleri (kaba kuvvet / T1110)
  - Dışarıya açık/şüpheli ağ bağlantıları
  - Yeni/bilinmeyen başlangıç programları (kalıcılık / T1547)
  - Windows Defender tehdit tespitleri
  - Yakın zamanda oluşturulan zamanlanmış görevler (T1053)

ÖNEMLİ KURAL: Bir belirti tek başına kesin kanıt değildir. Bir IP görmek
saldırganın kimliğini kanıtlamaz. Bulgular "ne gördük + güven seviyesi +
belirsizlik" olarak sunulur, kesin suçlama olarak değil.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from core.tool_outcome import outcome_failure, outcome_success
from actions.system_tools import _IS_WIN, _ps, _run

BASE_DIR = Path(__file__).resolve().parent.parent
BASELINE = BASE_DIR / "memory" / "security_baseline.json"


def _load_baseline() -> dict:
    try:
        return json.loads(BASELINE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_baseline(data: dict) -> None:
    try:
        BASELINE.parent.mkdir(parents=True, exist_ok=True)
        BASELINE.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def _finding(title, confidence, evidence, mitre="", advice=""):
    return {"title": title, "confidence": confidence, "evidence": evidence, "mitre": mitre, "advice": advice}


def threat_scan(hours: int = 24) -> dict:
    """Bu bilgisayardaki tehdit belirtilerini (savunma) tarar ve raporlar."""
    if not _IS_WIN:
        return outcome_failure("Tehdit taraması yalnızca Windows'ta çalışır.", {}, result="BLOCKED")

    findings: list[dict] = []
    ev: dict = {"scanned_hours": hours}
    baseline = _load_baseline()
    first_run = not baseline

    # 1) Başarısız oturum açma (Event ID 4625) — kaba kuvvet belirtisi
    ok, out = _ps(
        f"try {{ (Get-WinEvent -FilterHashtable @{{LogName='Security';Id=4625;"
        f"StartTime=(Get-Date).AddHours(-{hours})}} -ErrorAction Stop).Count }} catch {{ 'NA' }}"
    )
    ev["failed_logons_raw"] = out
    if ok and out.strip().isdigit():
        n = int(out.strip())
        ev["failed_logons"] = n
        if n >= 20:
            findings.append(_finding(
                f"Son {hours} saatte {n} başarısız oturum açma denemesi",
                "MEDIUM" if n < 100 else "HIGH",
                f"{n} adet 4625 olayı",
                "T1110 (Brute Force)",
                "Hesap parolasının güçlü olduğundan ve gereksiz uzak erişim (RDP) kapalı olduğundan emin ol.",
            ))

    # 2) Windows Defender tehdit tespitleri
    ok, out = _ps(
        "try { (Get-MpThreatDetection -ErrorAction Stop | "
        f"Where-Object {{ $_.InitialDetectionTime -gt (Get-Date).AddHours(-{hours*7}) }} | "
        "ForEach-Object { $_.ThreatName }) -join ';' } catch { '' }"
    )
    if ok and out.strip():
        threats = [t for t in out.split(";") if t]
        if threats:
            ev["defender_threats"] = threats
            findings.append(_finding(
                f"Windows Defender {len(threats)} tehdit tespit etmiş",
                "HIGH",
                "; ".join(threats[:5]),
                "",
                "Defender'ın karantinaya aldığını doğrula; tam tarama çalıştır.",
            ))

    # 3) Dışarıya açık (established) bağlantılar + süreç adları
    ok, out = _run(["netstat", "-ano", "-p", "TCP"], timeout=15)
    if ok:
        ext = []
        for ln in out.splitlines():
            parts = ln.split()
            if len(parts) >= 5 and parts[3] == "ESTABLISHED":
                remote = parts[2]
                if not (remote.startswith("127.") or remote.startswith("[::1]") or remote.startswith("192.168.")
                        or remote.startswith("10.") or remote.startswith("[fe80")):
                    ext.append({"remote": remote, "pid": parts[4]})
        ev["external_established"] = len(ext)
        ev["external_sample"] = ext[:10]
        # süreç adlarını çöz
        if ext:
            pids = ",".join(sorted({e["pid"] for e in ext})[:20])
            ok2, out2 = _ps(
                f"Get-Process -Id {pids} -ErrorAction SilentlyContinue | "
                "ForEach-Object { $_.Id.ToString() + '=' + $_.ProcessName } -join ';'"
            )
            pmap = {}
            for seg in (out2 or "").split(";"):
                if "=" in seg:
                    k, v = seg.split("=", 1); pmap[k] = v
            for e in ext:
                e["process"] = pmap.get(e["pid"], "?")
            ev["external_sample"] = ext[:10]
        # Bu normaldir (tarayıcı, güncelleme vs.) — sadece bilgi, düşük güven.
        if len(ext) > 25:
            findings.append(_finding(
                f"{len(ext)} dış bağlantı açık",
                "LOW",
                "Çoğu normaldir (tarayıcı, bulut, güncelleme). Bilinmeyen süreç varsa dikkat.",
                "",
                "Listeyi gözden geçir; tanımadığın bir program dışarıya bağlanıyorsa araştır.",
            ))

    # 4) Başlangıç programları — yeni eklenenleri yakala (kalıcılık)
    ok, out = _ps(
        "(Get-CimInstance Win32_StartupCommand | ForEach-Object { $_.Name + '|' + $_.Command }) -join ';;'"
    )
    if ok and out:
        current = sorted({seg.split("|")[0] for seg in out.split(";;") if seg})
        ev["startup_items"] = current
        known = set(baseline.get("startup_items", []))
        new_items = [x for x in current if x not in known] if known else []
        if new_items and not first_run:
            findings.append(_finding(
                f"{len(new_items)} yeni başlangıç programı eklenmiş",
                "MEDIUM",
                "; ".join(new_items[:6]),
                "T1547 (Boot or Logon Autostart Execution)",
                "Bu programları sen mi kurdun? Tanımadığın varsa Görev Yöneticisi > Başlangıç'tan kapat.",
            ))
        baseline["startup_items"] = current

    # 5) Yakın zamanda oluşturulan zamanlanmış görevler
    ok, out = _ps(
        "try { (Get-ScheduledTask | Where-Object { $_.Date -and "
        "([datetime]$_.Date) -gt (Get-Date).AddDays(-7) } | "
        "ForEach-Object { $_.TaskName }) -join ';' } catch { '' }"
    )
    if ok and out.strip():
        tasks = [t for t in out.split(";") if t]
        ev["recent_scheduled_tasks"] = tasks
        if tasks:
            findings.append(_finding(
                f"Son 7 günde {len(tasks)} zamanlanmış görev oluşturulmuş",
                "LOW",
                "; ".join(tasks[:6]),
                "T1053 (Scheduled Task/Job)",
                "Çoğu kurulumla gelir; tanımadığın bir görev varsa araştır.",
            ))

    baseline["last_scan"] = time.time()
    _save_baseline(baseline)

    ev["findings"] = findings
    ev["first_run"] = first_run
    if first_run:
        note = " (İlk tarama: başlangıç programları için bir temel kaydettim; yeni eklenenleri bundan sonra yakalarım.)"
    else:
        note = ""

    if not findings:
        return outcome_success(
            "Belirgin bir tehdit belirtisi görünmüyor. Temel kontroller temiz." + note,
            ev, verified=True,
        )
    high = [f for f in findings if f["confidence"] == "HIGH"]
    lead = "Dikkat: " if high else "Birkaç belirti var: "
    summary = lead + "; ".join(f"{f['title']} [{f['confidence']}]" for f in findings) + "." + note
    summary += " Bunlar belirti; kesin kanıt değil. Detayları ve önerileri sırayla anlatabilirim."
    return outcome_success(summary, ev, verified=True, confidence="HIGH")


# ──────────────────────────────────────────────────────────────────────────
#  KANIT TOPLAMA — saldırganın IP'sini polise verebilmek için
# ──────────────────────────────────────────────────────────────────────────
import re as _re
import datetime as _dt

EVIDENCE_DIR = BASE_DIR / "guvenlik_kanitlari"

_PRIVATE_IP = ("127.", "10.", "192.168.", "169.254.", "::1", "fe80")


def _is_public_ip(ip: str) -> bool:
    ip = (ip or "").strip().strip("[]")
    if not ip or ip in {"-", "::", "0.0.0.0"}:
        return False
    if ip.startswith(_PRIVATE_IP):
        return False
    # 172.16–172.31 özel aralığı
    m = _re.match(r"^172\.(\d+)\.", ip)
    if m and 16 <= int(m.group(1)) <= 31:
        return False
    return True


def collect_attack_evidence(hours: int = 48) -> dict:
    """Başarısız girişlerin KAYNAK IP'lerini ve şüpheli dış bağlantıları toplayıp
    polise verilebilecek bir kanıt dosyası yazar. Hiçbir saldırı yapmaz; sadece
    bu bilgisayarın kendi kayıtlarını okur."""
    if not _IS_WIN:
        return outcome_failure("Kanıt toplama yalnızca Windows'ta çalışır.", {}, result="BLOCKED")

    ev: dict = {"scanned_hours": hours}

    # 1) 4625 başarısız oturum açma olaylarından KAYNAK IP'leri çek (admin gerekebilir)
    ps = (
        "try {"
        f" $evts = Get-WinEvent -FilterHashtable @{{LogName='Security';Id=4625;StartTime=(Get-Date).AddHours(-{hours})}} -ErrorAction Stop;"
        " $out = foreach ($e in $evts) {"
        "   $x=[xml]$e.ToXml();"
        "   $ip=($x.Event.EventData.Data | Where-Object {$_.Name -eq 'IpAddress'}).'#text';"
        "   $u=($x.Event.EventData.Data | Where-Object {$_.Name -eq 'TargetUserName'}).'#text';"
        "   ($e.TimeCreated.ToString('yyyy-MM-dd HH:mm:ss')) + '|' + $u + '|' + $ip };"
        " $out -join \"`n\""
        "} catch { 'ERR:' + $_.Exception.Message }"
    )
    ok, out = _ps(ps)
    attempts: list[dict] = []
    needs_admin = False
    if ok and out.startswith("ERR:"):
        needs_admin = True
        ev["failed_logon_error"] = out[:160]
    elif ok and out.strip():
        for ln in out.splitlines():
            parts = ln.split("|")
            if len(parts) >= 3:
                attempts.append({"time": parts[0].strip(), "user": parts[1].strip(), "ip": parts[2].strip()})

    # IP'ye göre grupla (sadece dış/gerçek IP'ler)
    ip_counts: dict[str, dict] = {}
    for a in attempts:
        ip = a["ip"]
        if not _is_public_ip(ip):
            continue
        rec = ip_counts.setdefault(ip, {"count": 0, "first": a["time"], "last": a["time"], "users": set()})
        rec["count"] += 1
        rec["last"] = a["time"]
        if a["user"]:
            rec["users"].add(a["user"])
    ev["attacker_ips"] = [
        {"ip": k, "attempts": v["count"], "first_seen": v["first"], "last_seen": v["last"],
         "targeted_users": sorted(v["users"])[:5]}
        for k, v in sorted(ip_counts.items(), key=lambda kv: kv[1]["count"], reverse=True)
    ]
    ev["failed_logon_total"] = len(attempts)

    # 2) Şu an dışarıyla kurulu şüpheli bağlantılar (süreç adıyla)
    ext: list[dict] = []
    ok2, out2 = _run(["netstat", "-ano", "-p", "TCP"], timeout=15)
    if ok2:
        for ln in out2.splitlines():
            parts = ln.split()
            if len(parts) >= 5 and parts[3] == "ESTABLISHED":
                remote = parts[2].rsplit(":", 1)[0]
                if _is_public_ip(remote):
                    ext.append({"remote_ip": remote, "pid": parts[4]})
        if ext:
            pids = ",".join(sorted({e["pid"] for e in ext})[:25])
            ok3, out3 = _ps(
                f"Get-Process -Id {pids} -ErrorAction SilentlyContinue | "
                "ForEach-Object { $_.Id.ToString() + '=' + $_.ProcessName } | Out-String"
            )
            pmap = {}
            for seg in (out3 or "").replace("\r", "").split("\n"):
                if "=" in seg:
                    k, v = seg.split("=", 1); pmap[k.strip()] = v.strip()
            for e in ext:
                e["process"] = pmap.get(e["pid"], "?")
    ev["external_connections"] = ext[:30]

    # 3) Kanıt dosyasını yaz (polise verilebilir, okunabilir metin)
    stamp = _dt.datetime.now().strftime("%Y-%m-%d_%H-%M")
    report_path = EVIDENCE_DIR / f"saldiri_kaniti_{stamp}.txt"
    try:
        EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
        lines = []
        lines.append("GÜVENLİK KANIT RAPORU (ALEX tarafından otomatik oluşturuldu)")
        lines.append(f"Oluşturulma: {_dt.datetime.now().strftime('%Y-%m-%d %H:%M:%S')} (yerel saat)")
        lines.append(f"İncelenen süre: son {hours} saat")
        lines.append(f"Bilgisayar: {__import__('socket').gethostname()}")
        lines.append("")
        lines.append("NOT: Bu rapor BELİRTİLERİ listeler. Bir IP'nin görünmesi o kişinin")
        lines.append("saldırgan olduğunu KANITLAMAZ (saldırı ele geçirilmiş başka bir makineden")
        lines.append("gelebilir). Değerlendirmeyi yetkililere bırakın.")
        lines.append("")
        lines.append("=" * 60)
        lines.append("1) BAŞARISIZ OTURUM AÇMA DENEMELERİ — KAYNAK IP'LER")
        lines.append("=" * 60)
        if needs_admin:
            lines.append("Güvenlik günlüğü okunamadı — ALEX'i YÖNETİCİ olarak çalıştırman gerekiyor.")
        elif not ev["attacker_ips"]:
            lines.append("Dış bir IP'den başarısız giriş denemesi bulunamadı.")
        else:
            for a in ev["attacker_ips"]:
                users = ", ".join(a["targeted_users"]) or "-"
                lines.append(f"- IP: {a['ip']}  |  deneme: {a['attempts']}  |  "
                             f"ilk: {a['first_seen']}  |  son: {a['last_seen']}  |  hedef kullanıcı: {users}")
        lines.append("")
        lines.append("=" * 60)
        lines.append("2) ŞU AN DIŞARIYLA KURULU BAĞLANTILAR (süreç adıyla)")
        lines.append("=" * 60)
        if not ext:
            lines.append("Şüpheli dış bağlantı görünmüyor.")
        else:
            for e in ext[:30]:
                lines.append(f"- {e['remote_ip']}  ←  {e.get('process','?')} (PID {e['pid']})")
        report_path.write_text("\n".join(lines), encoding="utf-8")
        ev["report_file"] = str(report_path)
    except Exception as exc:
        ev["report_error"] = str(exc)[:160]

    # Sözlü özet
    if needs_admin:
        return outcome_success(
            "Kaynak IP'leri okuyabilmem için ALEX'i yönetici olarak çalıştırman gerekiyor. "
            "Yine de açık dış bağlantıları bir kanıt dosyasına kaydettim.",
            ev, verified=True,
        )
    top = ev["attacker_ips"][:3]
    if top:
        ips_say = "; ".join(f"{a['ip']} ({a['attempts']} deneme)" for a in top)
        msg = (f"En çok başarısız giriş denemesi gelen IP'ler: {ips_say}. "
               f"Hepsini '{report_path.name}' adlı kanıt dosyasına yazdım; polise verebilirsin. "
               "Unutma: IP görmek suçu kanıtlamaz, değerlendirmeyi yetkililer yapar.")
    else:
        msg = ("Dış bir IP'den başarısız giriş denemesi bulamadım. Açık dış bağlantıları yine de "
               f"'{report_path.name}' dosyasına kaydettim.")
    return outcome_success(msg, ev, verified=True)


# ──────────────────────────────────────────────────────────────────────────
#  SAVUNMA MÜDAHALESİ — yalnızca BU bilgisayarda (saldırı DEĞİL)
# ──────────────────────────────────────────────────────────────────────────
def _valid_ip(ip: str) -> bool:
    ip = (ip or "").strip()
    if _re.match(r"^\d{1,3}(\.\d{1,3}){3}$", ip):
        return all(0 <= int(p) <= 255 for p in ip.split("."))
    if ":" in ip and _re.match(r"^[0-9a-fA-F:]+$", ip):  # kaba IPv6
        return True
    return False


def security_respond(action: str, target: str = "", confirm: bool = False) -> dict:
    """Kendi bilgisayarında SAVUNMA müdahalesi. Başka sisteme ASLA dokunmaz.
    action: kill_process | block_ip | disable_task | cut_network"""
    if not _IS_WIN:
        return outcome_failure("Bu işlem yalnızca Windows'ta çalışır.", {}, result="BLOCKED")
    action = (action or "").strip().lower()
    target = (target or "").strip()

    if action in {"kill_process", "kill", "close_process"}:
        if not target:
            return outcome_failure("Hangi program/PID kapatılacak belirtilmedi.", {"action": action})
        if not confirm:
            return outcome_failure(
                f"'{target}' sürecini kapatmak üzereyim. Onaylıyor musun?",
                {"action": action, "target": target, "requires_confirmation": True},
                result="REQUIRES_CONFIRMATION", verified=True)
        if target.isdigit():
            ok, out = _run(["taskkill", "/PID", target, "/F", "/T"], timeout=15)
        else:
            name = target if target.lower().endswith(".exe") else target + ".exe"
            ok, out = _run(["taskkill", "/IM", name, "/F", "/T"], timeout=15)
        if ok and ("BAŞARI" in out.upper() or "SUCCESS" in out.upper() or "SONLANDIR" in out.upper()):
            return outcome_success(f"'{target}' kapatıldı.", {"action": action, "target": target}, verified=True)
        return outcome_failure(
            f"'{target}' kapatılamadı. Sistem süreciyse ya da yetki gerekiyorsa ALEX'i yönetici çalıştır. ({out[:120]})",
            {"action": action, "target": target})

    if action in {"block_ip", "block"}:
        if not _valid_ip(target):
            return outcome_failure(f"Geçerli bir IP adresi değil: '{target}'.", {"action": action})
        if not confirm:
            return outcome_failure(
                f"{target} adresini güvenlik duvarında (gelen+giden) engelleyeyim mi?",
                {"action": action, "target": target, "requires_confirmation": True},
                result="REQUIRES_CONFIRMATION", verified=True)
        rn = f"ALEX_block_{target}"
        ok1, o1 = _ps(f"New-NetFirewallRule -DisplayName '{rn}_in' -Direction Inbound -RemoteAddress {target} -Action Block -ErrorAction Stop; 'OK'")
        ok2, o2 = _ps(f"New-NetFirewallRule -DisplayName '{rn}_out' -Direction Outbound -RemoteAddress {target} -Action Block -ErrorAction Stop; 'OK'")
        if ok1 and ok2 and "OK" in (o1 + o2):
            return outcome_success(
                f"{target} artık güvenlik duvarında engelli (gelen ve giden). Geri açmak istersen söyle.",
                {"action": action, "target": target}, verified=True)
        return outcome_failure(
            f"{target} engellenemedi — büyük ihtimalle yönetici yetkisi gerekiyor. ALEX'i yönetici çalıştırıp tekrar dene. ({(o1 + o2)[:120]})",
            {"action": action, "target": target})

    if action in {"disable_task", "disable_startup", "disable_scheduled_task"}:
        if not target:
            return outcome_failure("Hangi görev kapatılacak belirtilmedi.", {"action": action})
        if not confirm:
            return outcome_failure(
                f"'{target}' zamanlanmış görevini devre dışı bırakayım mı?",
                {"action": action, "target": target, "requires_confirmation": True},
                result="REQUIRES_CONFIRMATION", verified=True)
        ok, out = _run(["schtasks", "/Change", "/TN", target, "/DISABLE"], timeout=15)
        if ok and ("SUCCESS" in out.upper() or "BAŞARI" in out.upper()):
            return outcome_success(f"'{target}' görevi devre dışı bırakıldı (geri açılabilir).",
                                   {"action": action, "target": target}, verified=True)
        return outcome_failure(f"Görev kapatılamadı. ({out[:120]})", {"action": action, "target": target})

    if action in {"cut_network", "disconnect", "disconnect_network"}:
        if not confirm:
            return outcome_failure(
                "İnternet bağlantısını tamamen keseyim mi? DİKKAT: bunu yaparsam BEN DE (ALEX) "
                "interneti kaybederim ve sesli yanıt veremem; tekrar bağlanman gerekir. Acil durumda "
                "saldırganı kesmek için mantıklı. Onaylıyor musun?",
                {"action": action, "requires_confirmation": True},
                result="REQUIRES_CONFIRMATION", verified=True)
        ok, out = _ps("Get-NetAdapter | Where-Object {$_.Status -eq 'Up'} | Disable-NetAdapter -Confirm:$false; 'OK'")
        if ok and "OK" in out:
            return outcome_success("İnternet bağlantısı kesildi. Tekrar açmak için ağ adaptörünü elle etkinleştir.",
                                   {"action": action}, verified=True)
        return outcome_failure(f"Bağlantı kesilemedi — yönetici yetkisi gerekiyor olabilir. ({out[:120]})",
                               {"action": action})

    return outcome_failure(
        f"Bilinmeyen savunma işlemi: '{action}'. Seçenekler: kill_process, block_ip, disable_task, cut_network.",
        {"action": action})


# ──────────────────────────────────────────────────────────────────────────
#  ARKA PLAN BEKÇİSİ — yeni belirtileri yakalar (hafif tarama)
# ──────────────────────────────────────────────────────────────────────────
MONITOR_STATE = BASE_DIR / "memory" / "security_monitor_state.json"


def _load_monitor_state() -> dict:
    try:
        return json.loads(MONITOR_STATE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_monitor_state(d: dict) -> None:
    try:
        MONITOR_STATE.parent.mkdir(parents=True, exist_ok=True)
        MONITOR_STATE.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def security_monitor_scan(interval_minutes: int = 5) -> dict:
    """Arka plan bekçisi için HAFİF tarama. Yalnızca YENİ (bir önceki kontrolden
    beri ortaya çıkan) yüksek önemli belirtileri döndürür. Gürültü yapmaz."""
    if not _IS_WIN:
        return {"alerts": []}
    state = _load_monitor_state()
    alerts: list[str] = []
    now = time.time()

    # a) Son aralıkta çok sayıda başarısız giriş (ani artış)
    mins = max(2, interval_minutes)
    ok, out = _ps(
        f"try {{ (Get-WinEvent -FilterHashtable @{{LogName='Security';Id=4625;"
        f"StartTime=(Get-Date).AddMinutes(-{mins})}} -ErrorAction Stop).Count }} catch {{ 'NA' }}"
    )
    if ok and out.strip().isdigit():
        n = int(out.strip())
        if n >= 10:
            alerts.append(f"Son {mins} dakikada {n} başarısız giriş denemesi var — biri parola deniyor olabilir.")

    # b) Yeni Defender tespiti
    ok, out = _ps(
        "try { (Get-MpThreatDetection -ErrorAction Stop | "
        "Sort-Object InitialDetectionTime | Select-Object -Last 1 | "
        "ForEach-Object { $_.InitialDetectionTime.Ticks.ToString() + '|' + $_.ThreatName }) } catch { '' }"
    )
    if ok and out.strip() and "|" in out:
        ticks, tname = out.strip().split("|", 1)
        if state.get("last_defender_ticks") != ticks:
            if state.get("last_defender_ticks") is not None:
                alerts.append(f"Windows Defender yeni bir tehdit yakaladı: {tname}.")
            state["last_defender_ticks"] = ticks

    # c) Yeni başlangıç programı
    ok, out = _ps("(Get-CimInstance Win32_StartupCommand | ForEach-Object { $_.Name }) -join ';'")
    if ok and out:
        current = sorted({x for x in out.split(";") if x})
        known = set(state.get("startup_items", []))
        if known:
            new_items = [x for x in current if x not in known]
            if new_items:
                alerts.append(f"Yeni başlangıç programı eklendi: {', '.join(new_items[:3])}. Sen mi kurdun?")
        state["startup_items"] = current

    state["last_monitor"] = now
    _save_monitor_state(state)
    return {"alerts": alerts}
