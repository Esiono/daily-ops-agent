"""Settings from settings.toml, and secrets from ~/.config/daily-ops-agent/."""

import json
import os
import tomllib
from pathlib import Path

SECRET_KEYS = ("ANTHROPIC_API_KEY", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "SUMMARY_EMAIL_TO")


class ConfigError(Exception):
    """Something a person has to fix. The message says what to do."""


def load_settings() -> dict:
    return tomllib.loads((Path(__file__).parent / "settings.toml").read_text(encoding="utf-8"))


def config_dir() -> Path:
    """The folder with local secrets. DAILY_OPS_CONFIG_DIR lets tests use another one."""
    override = os.environ.get("DAILY_OPS_CONFIG_DIR")
    return Path(override) if override else Path.home() / ".config" / "daily-ops-agent"


def load_secrets() -> dict[str, str]:
    """Read secrets.env: KEY=value lines. Quotes around the value are allowed."""
    path = config_dir() / "secrets.env"
    if not path.exists():
        raise ConfigError(f"{path} does not exist. Create it with these keys: {SECRET_KEYS}")
    secrets = {}
    # utf-8-sig and strip() also accept a file saved by a Windows editor.
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        secrets[key.strip()] = value.strip().strip("\"'")
    missing = [key for key in SECRET_KEYS if not secrets.get(key)]
    if missing:
        raise ConfigError(f"{path} has no value for: {', '.join(missing)}")
    return secrets


def world_path() -> Path:
    return config_dir() / "world.json"


def load_world() -> dict:
    """The ids of the seeded Sheet and folder. The seeder writes this file."""
    if not world_path().exists():
        raise ConfigError(f"{world_path()} does not exist. Run: uv run daily-ops seed")
    return json.loads(world_path().read_text(encoding="utf-8"))


def write_private(path: Path, text: str) -> None:
    """Write a file only this user can read, from the moment it exists."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.fchmod(descriptor, 0o600)  # in case the file already existed with wider permissions
    with os.fdopen(descriptor, "w", encoding="utf-8") as file:
        file.write(text)
