from __future__ import annotations

import json
import os
import time
import unicodedata
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent.parent
CONTACTS_FILE = BASE_DIR / "memory" / "contacts.json"


def _contacts_file() -> Path:
    # Tests set ALEX_CONTACTS_FILE so they never write into the real contacts.json.
    override = os.environ.get("ALEX_CONTACTS_FILE", "").strip()
    return Path(override) if override else CONTACTS_FILE


def _normalize(text: str) -> str:
    value = (text or "").strip().casefold()
    value = unicodedata.normalize("NFKD", value)
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    value = value.replace("ı", "i")
    return " ".join(value.split())


def _load() -> dict:
    try:
        if _contacts_file().exists():
            payload = json.loads(_contacts_file().read_text(encoding="utf-8"))
            if isinstance(payload, dict):
                contacts = payload.get("contacts")
                if isinstance(contacts, list):
                    return {"contacts": contacts}
    except Exception:
        pass
    return {"contacts": []}


def _write(payload: dict):
    _contacts_file().parent.mkdir(parents=True, exist_ok=True)
    tmp = _contacts_file().with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    try:
        tmp.replace(_contacts_file())
    except PermissionError:
        # On some environments (OneDrive locks) atomic replace can fail.
        # Fallback to writing directly to the target file.
        try:
            _contacts_file().write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        except Exception:
            # If even that fails, raise to surface the issue for tests
            raise


def _identifier(platform: str, phone: str, username: str, external_id: str) -> str:
    if phone:
        return f"phone:{phone}"
    if username:
        return f"username:{_normalize(username).lstrip('@')}"
    if external_id:
        return f"id:{_normalize(external_id)}"
    return ""


def upsert_contact(
    *,
    name: str,
    platform: str,
    aliases: list[str] | None = None,
    phone: str = "",
    username: str = "",
    external_id: str = "",
    verified_identity: bool = False,
    metadata: dict | None = None,
) -> tuple[dict, bool]:
    payload = _load()
    contacts = payload["contacts"]

    norm_name = _normalize(name)
    norm_platform = _normalize(platform)
    ident = _identifier(norm_platform, phone, username, external_id)
    now = int(time.time())

    alias_values = [a.strip() for a in (aliases or []) if a and a.strip()]
    norm_aliases = {_normalize(a) for a in alias_values}
    norm_aliases.discard("")

    for contact in contacts:
        same_platform = _normalize(str(contact.get("platform", ""))) == norm_platform
        if not same_platform:
            continue
        contact_ident = _identifier(
            norm_platform,
            str(contact.get("phone", "") or ""),
            str(contact.get("username", "") or ""),
            str(contact.get("id", "") or ""),
        )
        same_name = _normalize(str(contact.get("name", ""))) == norm_name
        if (ident and contact_ident == ident) or (same_name and ident and not contact_ident):
            existing_aliases = contact.get("aliases", [])
            if not isinstance(existing_aliases, list):
                existing_aliases = []
            merged = {a for a in existing_aliases if isinstance(a, str)}
            merged.update(alias_values)
            contact.update(
                {
                    "name": name.strip(),
                    "aliases": sorted(merged),
                    "platform": platform.strip().lower(),
                    "phone": phone.strip(),
                    "username": username.strip(),
                    "id": external_id.strip(),
                    "last_used": now,
                    "verified_identity": bool(contact.get("verified_identity", False) or verified_identity),
                    "metadata": metadata or contact.get("metadata", {}),
                }
            )
            _write(payload)
            return contact, False

    new_item = {
        "name": name.strip(),
        "aliases": sorted(alias_values),
        "platform": platform.strip().lower(),
        "phone": phone.strip(),
        "username": username.strip(),
        "id": external_id.strip(),
        "last_used": now,
        "verified_identity": bool(verified_identity),
        "metadata": metadata or {},
    }
    contacts.append(new_item)
    _write(payload)
    return new_item, True


def find_contacts(platform: str, query_name: str) -> list[dict]:
    payload = _load()
    contacts = payload["contacts"]

    needle = _normalize(query_name)
    wanted_platform = _normalize(platform)
    results: list[tuple[int, dict]] = []

    for contact in contacts:
        if _normalize(str(contact.get("platform", ""))) != wanted_platform:
            continue
        score = 0
        name = _normalize(str(contact.get("name", "")))
        aliases = contact.get("aliases", [])
        alias_norm = [_normalize(str(a)) for a in aliases] if isinstance(aliases, list) else []

        values = [name] + alias_norm
        for value in values:
            if not value:
                continue
            if value == needle:
                score = max(score, 300)
            elif value.startswith(needle) or needle.startswith(value):
                score = max(score, 220)
            elif needle and needle in value:
                score = max(score, 160)

        if score > 0:
            results.append((score, contact))

    results.sort(key=lambda item: (item[0], int(item[1].get("last_used", 0))), reverse=True)
    return [item[1] for item in results]


def mark_contact_used(platform: str, name: str, identifier_hint: str = ""):
    payload = _load()
    contacts = payload["contacts"]
    wanted_platform = _normalize(platform)
    wanted_name = _normalize(name)
    hint = _normalize(identifier_hint).lstrip("@")
    now = int(time.time())
    changed = False

    for contact in contacts:
        if _normalize(str(contact.get("platform", ""))) != wanted_platform:
            continue
        if _normalize(str(contact.get("name", ""))) != wanted_name:
            continue
        if hint:
            usern = _normalize(str(contact.get("username", ""))).lstrip("@")
            phone = _normalize(str(contact.get("phone", "")))
            ident = _normalize(str(contact.get("id", "")))
            if hint not in {usern, phone, ident}:
                continue
        contact["last_used"] = now
        changed = True

    if changed:
        _write(payload)


def list_contacts(platform: str = "") -> list[dict]:
    """Saved contacts (optionally for one platform), safe fields only, newest first."""
    wanted = _normalize(platform)
    out = []
    for c in _load()["contacts"]:
        if not isinstance(c, dict) or not c.get("name"):
            continue
        if wanted and _normalize(str(c.get("platform", ""))) != wanted:
            continue
        out.append({
            "name": str(c.get("name", "")),
            "platform": str(c.get("platform", "")),
            "username": ("@" + str(c.get("username")).lstrip("@")) if c.get("username") else "",
            "phone": str(c.get("phone", "")),
            "verified": bool(c.get("verified_identity")),
        })
    out.sort(key=lambda x: x["name"].casefold())
    return out
