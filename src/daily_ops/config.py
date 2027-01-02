"""Settings from settings.toml, and secrets from ~/.config/daily-ops-agent/ or AWS.

On AWS the same files are SSM parameters: secrets.env becomes /daily-ops-agent/secrets.env.
DAILY_OPS_STORE=aws chooses AWS. The Lambda functions set it, and a person can set it to work on
the deployed agent from their own computer.
"""

import json
import os
import tomllib
from pathlib import Path

import boto3

SECRET_KEYS = ("ANTHROPIC_API_KEY", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "SUMMARY_EMAIL_TO")
SSM_PREFIX = "/daily-ops-agent/"
WORLD = "world.json"


class ConfigError(Exception):
    """Something a person has to fix. The message says what to do."""


def load_settings() -> dict:
    return tomllib.loads((Path(__file__).parent / "settings.toml").read_text(encoding="utf-8"))


def config_dir() -> Path:
    """The folder with local secrets. DAILY_OPS_CONFIG_DIR lets tests use another one."""
    override = os.environ.get("DAILY_OPS_CONFIG_DIR")
    return Path(override) if override else Path.home() / ".config" / "daily-ops-agent"


def on_aws() -> bool:
    return os.environ.get("DAILY_OPS_STORE") == "aws"


def location(name: str) -> str:
    """Where a private file lives, for error messages."""
    return f"SSM parameter {SSM_PREFIX}{name}" if on_aws() else str(config_dir() / name)


def read_private(name: str) -> str | None:
    """The text of one private file, or None if it doesn't exist."""
    if on_aws():
        return read_parameter(name)
    path = config_dir() / name
    # utf-8-sig also accepts a file saved by a Windows editor.
    return path.read_text(encoding="utf-8-sig") if path.exists() else None


def read_parameter(name: str) -> str | None:
    ssm = boto3.client("ssm")
    try:
        answer = ssm.get_parameter(Name=SSM_PREFIX + name, WithDecryption=True)
    except ssm.exceptions.ParameterNotFound:
        return None
    return answer["Parameter"]["Value"]


def write_parameter(name: str, text: str) -> None:
    boto3.client("ssm").put_parameter(
        Name=SSM_PREFIX + name, Value=text, Type="SecureString", Overwrite=True
    )


def load_secrets() -> dict[str, str]:
    """Read secrets.env: KEY=value lines. Quotes around the value are allowed."""
    text, where = read_private("secrets.env"), location("secrets.env")
    if text is None:
        raise ConfigError(f"{where} does not exist. Create it with these keys: {SECRET_KEYS}")
    secrets = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        secrets[key.strip()] = value.strip().strip("\"'")
    missing = [key for key in SECRET_KEYS if not secrets.get(key)]
    if missing:
        raise ConfigError(f"{where} has no value for: {', '.join(missing)}")
    return secrets


def load_world() -> dict:
    """The ids of the seeded Sheet and folder. The seeder writes this file."""
    text = read_private(WORLD)
    if text is None:
        raise ConfigError(f"{location(WORLD)} does not exist. Run: uv run daily-ops seed")
    return json.loads(text)


def save_world(world: dict) -> None:
    text = json.dumps(world, separators=(",", ":"))  # compact: a parameter holds 4 KB
    if on_aws():
        write_parameter(WORLD, text)
    else:
        write_private(config_dir() / WORLD, text)


def write_private(path: Path, text: str) -> None:
    """Write a file only this user can read, from the moment it exists."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.fchmod(descriptor, 0o600)  # in case the file already existed with wider permissions
    with os.fdopen(descriptor, "w", encoding="utf-8") as file:
        file.write(text)
