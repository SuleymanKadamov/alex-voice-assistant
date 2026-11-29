"""Telegram uzaktan kontrol kurulumu: bot token'ini guvenli sekilde kaydeder.

Token sadece config/api_keys.json dosyasina yazilir (git'e girmez).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import requests  # noqa: E402
from app_config import save_app_config  # noqa: E402


def main() -> None:
    print("ALEX - Telegram uzaktan kontrol kurulumu")
    print("@BotFather'in verdigi token'i yapistir (sag tik = yapistir) ve Enter'a bas.")
    token = input("Token: ").strip()
    if ":" not in token or len(token) < 30:
        print("Bu bir bot token'ina benzemiyor. Iptal edildi.")
        return
    try:
        r = requests.get(f"https://api.telegram.org/bot{token}/getMe", timeout=15).json()
    except Exception as exc:
        print(f"Telegram'a baglanilamadi: {type(exc).__name__}")
        return
    if not r.get("ok"):
        print("Telegram bu token'i kabul etmedi. Token'i tekrar kontrol et.")
        return
    name = r["result"].get("username", "")
    # Yeni bot = yeni eslestirme
    save_app_config({"telegram_bot_token": token, "telegram_owner_chat_id": ""})
    print(f"Tamam! Bot kaydedildi: @{name}")
    print("Simdi ALEX'i yeniden baslat. ALEX ekranda bir eslestirme kodu gosterecek;")
    print(f"Telegram'da @{name} botuna  /eslestir KOD  yaz.")


if __name__ == "__main__":
    main()
