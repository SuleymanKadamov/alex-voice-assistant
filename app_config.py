from __future__ import annotations

import json
import os
from pathlib import Path

try:
    from dotenv import load_dotenv, set_key
except ImportError:  # python-dotenv yoksa sadece gerçek ortam değişkenleri kullanılır
    load_dotenv = None
    set_key = None


BASE_DIR = Path(__file__).resolve().parent
CONFIG_DIR = BASE_DIR / "config"
CONFIG_PATH = CONFIG_DIR / "api_keys.json"
ENV_PATH = BASE_DIR / ".env"

if load_dotenv is not None:
    load_dotenv(ENV_PATH, override=False)


# Gizli değerler: sadece ortam değişkenlerinden / .env dosyasından okunur,
# asla config/api_keys.json içine yazılmaz. (config anahtarı -> ortam değişkeni)
SECRET_ENV_KEYS = {
    "gemini_api_key": "GEMINI_API_KEY",
    "remote_gemini_api_key": "REMOTE_GEMINI_API_KEY",
    "youtube_api_key": "YOUTUBE_API_KEY",
    "telegram_bot_token": "TELEGRAM_BOT_TOKEN",
    "telegram_owner_chat_id": "TELEGRAM_OWNER_CHAT_ID",
    "telegram_api_id": "TELEGRAM_API_ID",
    "telegram_api_hash": "TELEGRAM_API_HASH",
    "telegram_user_session": "TELEGRAM_USER_SESSION",
    "telegram_user_owner_id": "TELEGRAM_USER_OWNER_ID",
    "spotify_client_id": "SPOTIFY_CLIENT_ID",
    "spotify_client_secret": "SPOTIFY_CLIENT_SECRET",
    "spotify_refresh_token": "SPOTIFY_REFRESH_TOKEN",
}


DEFAULT_CONFIG = {
    "voice": "Charon",
    "youtube_channel_handle": "VfAQrrdqVVy0FoO_5cHEuA",
}


def load_app_config() -> dict:
    config = dict(DEFAULT_CONFIG)
    try:
        raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            config.update(raw)
    except Exception:
        pass
    # Gizli değerler her zaman ortamdan gelir (.env > eski json değeri).
    for key, env_name in SECRET_ENV_KEYS.items():
        env_value = os.getenv(env_name)
        if env_value is not None and env_value != "":
            config[key] = env_value
        else:
            config.setdefault(key, "")
    return config


def _save_secret(key: str, value) -> None:
    env_name = SECRET_ENV_KEYS[key]
    text = "" if value is None else str(value)
    os.environ[env_name] = text
    if set_key is not None:
        if not ENV_PATH.exists():
            ENV_PATH.touch()
        set_key(str(ENV_PATH), env_name, text, quote_mode="never")


def save_app_config(updates: dict) -> dict:
    try:
        stored = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        if not isinstance(stored, dict):
            stored = {}
    except Exception:
        stored = {}
    for key, value in (updates or {}).items():
        if value is None:
            continue
        if key in SECRET_ENV_KEYS:
            _save_secret(key, value)
            stored.pop(key, None)
        else:
            stored[key] = value
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(
        json.dumps(stored, indent=4, ensure_ascii=False),
        encoding="utf-8",
    )
    return load_app_config()


def get_app_config_value(key: str, default=None):
    return load_app_config().get(key, default)


def has_gemini_api_key() -> bool:
    value = str(get_app_config_value("gemini_api_key", "") or "").strip()
    return bool(value)
