"""ALEX — Spotify GERÇEK çalma kurulumu (bir kerelik).

Bu betiği BİR KEZ çalıştırırsın; ALEX bundan sonra şarkıları adıyla gerçekten çalar.
(Spotify'ın kuralı: otomatik çalma PREMIUM hesap gerektirir.)

ADIMLAR:
  1) https://developer.spotify.com/dashboard adresine gir, Spotify hesabınla giriş yap.
  2) 'Create app' de. İsim/açıklama fark etmez.
     'Redirect URI' kısmına AYNEN şunu ekle:  http://127.0.0.1:8888/callback
     'Web API'yi işaretle, kaydet.
  3) Uygulamanın 'Settings' sayfasından Client ID ve Client Secret'ı kopyala.
  4) Bu betik onları isteyecek; yapıştır. Sonra tarayıcı açılır, 'Agree' de. Bitti.
"""
from __future__ import annotations

import base64
import json
import os
import sys
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer

# Projedeki app_config'i kullanabilmek için üst klasörü yola ekle.
_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from app_config import save_app_config  # noqa: E402

REDIRECT_URI = "http://127.0.0.1:8888/callback"
SCOPES = "user-modify-playback-state user-read-playback-state"
_AUTH = "https://accounts.spotify.com/authorize"
_TOKEN = "https://accounts.spotify.com/api/token"

_code_holder = {"code": None, "error": None}


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path != "/callback":
            self.send_response(404)
            self.end_headers()
            return
        params = urllib.parse.parse_qs(parsed.query)
        _code_holder["code"] = (params.get("code") or [None])[0]
        _code_holder["error"] = (params.get("error") or [None])[0]
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        msg = ("Spotify baglandi! Bu sekmeyi kapatabilirsin."
               if _code_holder["code"] else
               f"Hata: {_code_holder['error']}")
        self.wfile.write(f"<html><body style='font-family:sans-serif;padding:40px'><h2>{msg}</h2></body></html>".encode())

    def log_message(self, *a):  # sessiz
        pass


def main() -> int:
    print(__doc__)
    client_id = input("Client ID: ").strip()
    client_secret = input("Client Secret: ").strip()
    if not client_id or not client_secret:
        print("Client ID/Secret boş olamaz. İptal.")
        return 1

    # 1) Yetkilendirme sayfasını aç
    auth_url = _AUTH + "?" + urllib.parse.urlencode({
        "client_id": client_id,
        "response_type": "code",
        "redirect_uri": REDIRECT_URI,
        "scope": SCOPES,
    })
    print("\nTarayıcı açılıyor; Spotify'da 'Agree' de...\n" + auth_url + "\n")
    try:
        webbrowser.open(auth_url)
    except Exception:
        pass

    # 2) Yerel sunucu kodu yakalasın
    try:
        httpd = HTTPServer(("127.0.0.1", 8888), _Handler)
    except OSError as e:
        print(f"8888 portu açılamadı: {e}. Başka bir program kullanıyor olabilir.")
        return 1
    print("Yetki bekleniyor... (tarayıcıda 'Agree' de)")
    while _code_holder["code"] is None and _code_holder["error"] is None:
        httpd.handle_request()
    httpd.server_close()

    if _code_holder["error"] or not _code_holder["code"]:
        print(f"Yetki alınamadı: {_code_holder['error']}")
        return 1

    # 3) code -> refresh_token
    auth_header = base64.b64encode(f"{client_id}:{client_secret}".encode()).decode()
    data = urllib.parse.urlencode({
        "grant_type": "authorization_code",
        "code": _code_holder["code"],
        "redirect_uri": REDIRECT_URI,
    }).encode()
    req = urllib.request.Request(
        _TOKEN, data=data, method="POST",
        headers={"Authorization": f"Basic {auth_header}",
                 "Content-Type": "application/x-www-form-urlencoded"},
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            tok = json.loads(r.read().decode("utf-8"))
    except Exception as e:
        print(f"Token alınamadı: {e}")
        return 1

    refresh_token = tok.get("refresh_token", "")
    if not refresh_token:
        print("refresh_token gelmedi. Tekrar dene.")
        return 1

    save_app_config({
        "spotify_client_id": client_id,
        "spotify_client_secret": client_secret,
        "spotify_refresh_token": refresh_token,
    })
    print("\n✅ Spotify bağlantısı kuruldu! Artık ALEX'e 'Spotify'da <şarkı> çal' diyebilirsin.")
    print("   (Çalma için Spotify Premium ve açık bir Spotify cihazı gerekir.)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
