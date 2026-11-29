"""ALEX — Spotify Web API ile GERÇEK çalma.

Belirli bir şarkıyı adıyla gerçekten çalmanın tek güvenilir yolu Spotify Web
API'sidir. Bunun için bir kerelik kurulum gerekir (scripts/spotify_kur.py):
  - developer.spotify.com'da bir uygulama oluşturulur (client_id + client_secret),
  - kullanıcı bir kez yetki verir, bir refresh_token alınır,
  - bunlar config/api_keys.json içine kaydedilir (git'e girmez).

Çalma (play) Spotify PREMIUM gerektirir — bu Spotify'ın kuralıdır, bizim değil.
Kurulum yoksa veya başarısız olursa çağıran taraf eski "aramayı aç" davranışına döner.

Yalnızca stdlib kullanır (requests gerekmez).
"""
from __future__ import annotations

import base64
import json
import time
import urllib.error
import urllib.parse
import urllib.request

from app_config import get_app_config_value
from core.tool_outcome import outcome_failure, outcome_success

_TOKEN = {"access_token": "", "expires_at": 0.0}

_AUTH_URL = "https://accounts.spotify.com/api/token"
_API = "https://api.spotify.com/v1"


def _creds() -> tuple[str, str, str]:
    cid = str(get_app_config_value("spotify_client_id", "") or "").strip()
    sec = str(get_app_config_value("spotify_client_secret", "") or "").strip()
    rtok = str(get_app_config_value("spotify_refresh_token", "") or "").strip()
    return cid, sec, rtok


def is_configured() -> bool:
    cid, sec, rtok = _creds()
    return bool(cid and sec and rtok)


def _http(method: str, url: str, *, headers=None, data=None, timeout: float = 12.0) -> tuple[int, str]:
    req = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read().decode("utf-8", "ignore")
            return int(getattr(r, "status", 200) or 200), body
    except urllib.error.HTTPError as e:
        try:
            return int(e.code), e.read().decode("utf-8", "ignore")
        except Exception:
            return int(e.code), ""
    except Exception as e:
        return 0, f"{type(e).__name__}: {e}"


def _access_token() -> tuple[str, str]:
    now = time.time()
    if _TOKEN["access_token"] and now < _TOKEN["expires_at"] - 30:
        return _TOKEN["access_token"], ""
    cid, sec, rtok = _creds()
    if not (cid and sec and rtok):
        return "", "not_configured"
    auth = base64.b64encode(f"{cid}:{sec}".encode()).decode()
    data = urllib.parse.urlencode(
        {"grant_type": "refresh_token", "refresh_token": rtok}
    ).encode()
    status, body = _http(
        "POST", _AUTH_URL,
        headers={"Authorization": f"Basic {auth}",
                 "Content-Type": "application/x-www-form-urlencoded"},
        data=data,
    )
    if status == 200:
        try:
            j = json.loads(body)
        except Exception:
            return "", "token_parse_error"
        _TOKEN["access_token"] = j.get("access_token", "")
        _TOKEN["expires_at"] = now + float(j.get("expires_in", 3600) or 3600)
        return _TOKEN["access_token"], ""
    return "", f"token_error:{status}:{body[:160]}"


def _devices(token: str) -> list[dict]:
    status, body = _http("GET", f"{_API}/me/player/devices",
                         headers={"Authorization": f"Bearer {token}"})
    if status == 200:
        try:
            return json.loads(body).get("devices", []) or []
        except Exception:
            return []
    return []


def _ensure_active_device(token: str) -> tuple[str | None, str]:
    """Aktif bir Spotify cihazı seç; yoksa ilk cihaza aktar. Döner: (device_id, not)."""
    devices = _devices(token)
    if not devices:
        return None, "no_device"
    active = [d for d in devices if d.get("is_active")]
    if active:
        return active[0].get("id"), "active"
    # Aktif yok ama kayıtlı cihaz var → ilkine çalmayı aktar.
    first = devices[0]
    dev_id = first.get("id")
    if dev_id:
        _http("PUT", f"{_API}/me/player",
              headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
              data=json.dumps({"device_ids": [dev_id], "play": False}).encode())
        time.sleep(0.5)
    return dev_id, "transferred"


def search_and_play(query: str) -> dict:
    """'<şarkı/sanatçı>' ara ve ilk sonucu gerçekten çal."""
    query = (query or "").strip()
    if not query:
        return outcome_failure("Çalınacak şarkı belirtilmedi.", {"query": query})

    token, err = _access_token()
    if not token:
        if err == "not_configured":
            return outcome_failure("Spotify bağlantısı kurulu değil.", {"query": query, "reason": "not_configured"})
        return outcome_failure(f"Spotify yetkisi alınamadı ({err}).", {"query": query, "reason": err})

    # 1) Ara
    q = urllib.parse.quote(query)
    status, body = _http("GET", f"{_API}/search?q={q}&type=track&limit=1",
                         headers={"Authorization": f"Bearer {token}"})
    if status != 200:
        return outcome_failure(f"Spotify araması başarısız ({status}).", {"query": query})
    try:
        items = json.loads(body).get("tracks", {}).get("items", []) or []
    except Exception:
        items = []
    if not items:
        return outcome_failure(f"'{query}' Spotify'da bulunamadı.", {"query": query})
    tr = items[0]
    uri = tr.get("uri", "")
    try:
        name = f"{tr.get('name','')} — {tr['artists'][0]['name']}"
    except Exception:
        name = tr.get("name", query)

    # 2) Cihaz seç
    device_id, dev_note = _ensure_active_device(token)
    if dev_note == "no_device":
        return outcome_failure(
            "Spotify açık bir cihaz bulunamadı. Telefonunda ya da bilgisayarında "
            "Spotify'ı aç (bir şey çalmaya başlat), sonra tekrar söyle.",
            {"query": query, "track": name, "reason": "no_device"},
        )

    # 3) Çal
    play_url = f"{_API}/me/player/play"
    if device_id:
        play_url += f"?device_id={urllib.parse.quote(device_id)}"
    status, body = _http(
        "PUT", play_url,
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        data=json.dumps({"uris": [uri]}).encode(),
    )
    if status in (200, 204):
        return outcome_success(f"Spotify'da çalıyor: {name}",
                               {"query": query, "track": name, "uri": uri, "device": device_id},
                               verified=True)
    if status == 404:
        return outcome_failure(
            "Spotify çalma cihazı aktif değil. Spotify'ı açıp bir şey çalmaya başlat, sonra tekrar dene.",
            {"query": query, "track": name, "reason": "device_not_found"},
        )
    if status == 403:
        return outcome_failure(
            "Spotify Premium gerekiyor — ücretsiz hesapta Spotify API ile otomatik çalma kapalı. "
            "İstersen YouTube'dan açayım.",
            {"query": query, "track": name, "reason": "premium_required"},
        )
    return outcome_failure(f"Spotify çalınamadı ({status}).",
                           {"query": query, "track": name, "detail": body[:160]})
