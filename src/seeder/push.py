"""Copies the private files from this computer to AWS. A person runs it with `daily-ops push`."""

from daily_ops.config import WORLD, ConfigError, config_dir, read_parameter, write_parameter
from daily_ops.google_auth import AGENT_TOKEN
from seeder.google_writer import SEEDER_TOKEN


def push_private_files() -> None:
    """Copy the local private files to SSM. Run it again after a new sign-in or key."""
    names = ["secrets.env", AGENT_TOKEN, SEEDER_TOKEN]
    if read_parameter(WORLD) is None:
        names.append(WORLD)  # only once: afterwards the deployed seeder keeps it up to date
    for name in names:
        path = config_dir() / name
        if not path.exists():
            raise ConfigError(f"{path} does not exist, so it can't be copied to AWS")
        write_parameter(name, path.read_text(encoding="utf-8-sig"))
        print(f"Copied {name}")
