import json

from .characters import default_character_names
from .wardrobe import default_character_outfits
from .config import PROJECT_ROOT


SETTINGS_PATH = PROJECT_ROOT / "pet_settings.json"
MEMOS_PATH = PROJECT_ROOT / "pet_memos.txt"

DEFAULT_SETTINGS = {
    "pet_name": "77",
    "character_id": "cat",
    "character_names": default_character_names(),
    "character_outfits": default_character_outfits(),
    "pet_scale": 1.0,
    "window_layer": "top",
    "email_config": {
        "address": "",
        "auth_code": "",
        "smtp_server": "smtp.qq.com",
        "smtp_ssl_port": 465,
        "smtp_tls_port": 587,
    },
    "schedule": {
        "work_start": "09:00",
        "weather_after_work_start": "09:30",
        "lunch_break": "12:30",
        "breakfast": "08:00",
        "lunch": "12:00",
        "dinner": "18:30",
        "sleep": "23:00",
    },
}


def load_settings():
    if not SETTINGS_PATH.exists():
        save_settings(DEFAULT_SETTINGS)
        settings = DEFAULT_SETTINGS.copy()
        settings["schedule"] = DEFAULT_SETTINGS["schedule"].copy()
        settings["character_names"] = DEFAULT_SETTINGS["character_names"].copy()
        settings["character_outfits"] = DEFAULT_SETTINGS["character_outfits"].copy()
        settings["email_config"] = DEFAULT_SETTINGS["email_config"].copy()
        settings["memos"] = []
        return settings

    try:
        loaded = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        loaded = {}

    settings = DEFAULT_SETTINGS.copy()
    settings["schedule"] = DEFAULT_SETTINGS["schedule"].copy()
    settings["character_names"] = DEFAULT_SETTINGS["character_names"].copy()
    settings["character_outfits"] = DEFAULT_SETTINGS["character_outfits"].copy()
    settings["email_config"] = DEFAULT_SETTINGS["email_config"].copy()
    settings["memos"] = []
    settings.update(
        {
            k: v
            for k, v in loaded.items()
            if k not in {"schedule", "memos", "character_names", "character_outfits", "email_config"}
        }
    )
    if isinstance(loaded.get("email_config"), dict):
        settings["email_config"].update(
            {
                key: value
                for key, value in loaded["email_config"].items()
                if key in settings["email_config"]
            }
        )
    if isinstance(loaded.get("schedule"), dict):
        settings["schedule"].update(loaded["schedule"])
    if isinstance(loaded.get("character_names"), dict):
        settings["character_names"].update(
            {
                key: value
                for key, value in loaded["character_names"].items()
                if isinstance(value, str) and value.strip()
            }
        )
    if isinstance(loaded.get("character_outfits"), dict):
        settings["character_outfits"].update(
            {
                key: value
                for key, value in loaded["character_outfits"].items()
                if isinstance(value, str) and value.strip()
            }
        )
    settings["memos"] = load_memos()
    if not settings["memos"] and isinstance(loaded.get("memos"), list):
        settings["memos"] = loaded["memos"]
        save_memos(settings["memos"])
    return settings


def save_settings(settings):
    settings = settings.copy()
    memos = settings.pop("memos", [])
    save_memos(memos)
    SETTINGS_PATH.write_text(
        json.dumps(settings, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def load_memos():
    if not MEMOS_PATH.exists():
        return []
    try:
        data = json.loads(MEMOS_PATH.read_text(encoding="utf-8") or "[]")
    except (OSError, json.JSONDecodeError):
        return []
    return data if isinstance(data, list) else []


def save_memos(memos):
    MEMOS_PATH.write_text(
        json.dumps(memos, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
