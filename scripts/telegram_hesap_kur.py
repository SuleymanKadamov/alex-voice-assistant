"""ALEX'e GERÇEK Telegram hesabı bağlama (bir kerelik giriş).

Bu betik, ALEX'in kullanacağı (boş/yedek) Telegram hesabına BİR KEZ giriş yapar ve
oturumu güvenli şekilde kaydeder. Bundan sonra ALEX o hesabı kullanır.

ÖNCE:
  1) https://my.telegram.org adresine gir (ALEX'in kullanacağı hesabın telefon
     numarasıyla), 'API development tools' -> bir uygulama olustur.
  2) Sana bir 'api_id' (sayi) ve 'api_hash' (uzun metin) verir. Bunlari buraya gir.
  3) Betik o hesabin telefonuna bir KOD gonderir; kodu gir. (Hesapta iki adimli
     sifre varsa onu da ister.)
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app_config import save_app_config  # noqa: E402


def main() -> int:
    print(__doc__)
    try:
        from telethon.sync import TelegramClient
        from telethon.sessions import StringSession
    except Exception:
        print("Once 'telethon' kurulmali. Komut: pip install telethon")
        return 1

    api_id_raw = input("api_id (sayi): ").strip()
    api_hash = input("api_hash: ").strip()
    phone = input("ALEX'in hesabinin telefon numarasi (+90... seklinde): ").strip()
    if not api_id_raw.isdigit() or not api_hash or not phone:
        print("Eksik/yanlis bilgi. Iptal.")
        return 1
    api_id = int(api_id_raw)

    # Telethon'un kendi interaktif girisi: numarayi verince KODU (ve varsa iki
    # adimli SIFREYI) tek tek, otomatik sorar. Ikinci kez numara sormaz.
    client = TelegramClient(StringSession(), api_id, api_hash)
    try:
        print("\nTelefonuna gelen KODU birazdan soracak...\n")
        client.start(phone=phone)
        session_str = client.session.save()
        me = client.get_me()
        uname = getattr(me, "username", None) or getattr(me, "first_name", "")
    except Exception as exc:
        print(f"\nGiris yapilamadi: {type(exc).__name__}: {exc}")
        try:
            client.disconnect()
        except Exception:
            pass
        return 1
    try:
        client.disconnect()
    except Exception:
        pass

    # Yeni hesap = yeni eslesme
    save_app_config({
        "telegram_api_id": str(api_id),
        "telegram_api_hash": api_hash,
        "telegram_user_session": session_str,
        "telegram_user_owner_id": "",
    })
    print(f"\n[OK] Hesap baglandi: {uname}")
    print("Simdi ALEX'i yeniden baslat. ALEX ekranda 6 haneli bir eslestirme kodu gosterecek;")
    print("KENDI ANA Telegram hesabindan ALEX'in bu hesabina  /eslestir KOD  yaz.")
    print("Ondan sonra telefondan yazdigin her seyi ALEX yapar.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
