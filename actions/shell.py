"""
Terminal komutu çalıştırma — Windows cmd/PowerShell
"""

import subprocess

from core.tool_outcome import outcome_failure, outcome_success


BLOCKED = [
    "format c:",
    "format d:",
    "del /f /s /q c:\\",
    "rmdir /s /q c:\\",
    "rd /s /q c:\\",
    "shutdown",
    "net user administrator",
    "reg delete hklm",
    "bcdedit",
    "diskpart",
]

CONFIRM_REQUIRED = [
    "del ",
    "erase ",
    "remove-item",
    "rm ",
    "rmdir ",
    "rd ",
]


def shell_run(command: str, timeout: int = 30, allow_dangerous: bool = False) -> dict:
    evidence = {
        "command": command or "",
        "exit_code": None,
        "stdout": "",
        "stderr": "",
        "timeout": int(timeout),
    }

    if not command:
        return outcome_failure("Komut belirtilmedi.", evidence, result="Komut çalıştırılamadı.")

    cmd_lower = command.lower().strip()

    for blocked in BLOCKED:
        if blocked in cmd_lower:
            evidence["blocked_pattern"] = blocked
            return outcome_failure(
                f"Güvenlik: Bu komut engellendi → {blocked}",
                evidence,
                result="Komut güvenlik nedeniyle çalıştırılmadı.",
                verified=True,
                confidence="HIGH",
            )

    for pattern in CONFIRM_REQUIRED:
        if pattern in f"{cmd_lower} ":
            if not allow_dangerous:
                evidence["requires_confirmation"] = True
                evidence["blocked_pattern"] = pattern.strip()
                return outcome_failure(
                    "Bu komut dosya/klasör silme riski taşıyor. Devam etmek için açık onay ve allow_dangerous=true gerekli.",
                    evidence,
                    result="Komut güvenlik nedeniyle çalıştırılmadı.",
                    verified=True,
                    confidence="HIGH",
                )

    try:
        result = subprocess.run(
            command,
            shell=True,
            capture_output=True,
            text=True,
            timeout=timeout,
            encoding="utf-8",
            errors="replace",
        )
        stdout = str(result.stdout or "")
        stderr = str(result.stderr or "")
        evidence["exit_code"] = int(result.returncode)
        evidence["stdout"] = stdout
        evidence["stderr"] = stderr

        output = (stdout + stderr).strip()
        if len(output) > 1200:
            output = output[:1200] + "\n... (çıktı kısaltıldı)"

        if result.returncode == 0:
            return outcome_success(
                output or "Komut başarıyla çalıştı (çıktı yok).",
                evidence,
                verified=True,
                confidence="HIGH",
            )

        return outcome_failure(
            f"Komut başarısız oldu (exit_code={result.returncode}).",
            evidence,
            result=output or "Komut başarısız oldu.",
            verified=True,
            confidence="MEDIUM",
        )
    except subprocess.TimeoutExpired:
        evidence["timed_out"] = True
        return outcome_failure(
            f"Komut zaman aşımına uğradı ({timeout}s).",
            evidence,
            result="Komut zaman aşımına uğradı.",
            verified=True,
            confidence="HIGH",
        )
    except Exception as e:
        evidence["exception"] = str(e)
        return outcome_failure(f"Hata: {e}", evidence, result="Komut çalıştırılamadı.")
