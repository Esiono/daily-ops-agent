import json
from datetime import date
from decimal import Decimal

import pytest

from daily_ops.config import load_settings
from daily_ops.costs import RunBudget
from daily_ops.tools import ClientWorkspace
from seeder.offline import OfflineSources
from seeder.scenario import build_scenario

TODAY = date(2027, 1, 13)


@pytest.fixture
def settings():
    return load_settings()


@pytest.fixture
def budget():
    return RunBudget(Decimal("1"))


@pytest.fixture
def workspace(settings):
    """Build a client's workspace from the sample world."""

    def make(client_id="rooftop-roofing"):
        sources = OfflineSources(build_scenario(TODAY), TODAY)
        tracker = sources.read_tracker()
        client = next(c for c in tracker.clients if c.id == client_id)
        return ClientWorkspace(client, tracker, sources, TODAY, settings)

    return make


@pytest.fixture
def config_folder(tmp_path, monkeypatch):
    """A complete, fake ~/.config/daily-ops-agent."""
    folder = tmp_path / "config"
    folder.mkdir(mode=0o700)
    monkeypatch.setenv("DAILY_OPS_CONFIG_DIR", str(folder))
    files = {
        "secrets.env": "ANTHROPIC_API_KEY=fake-key\nTELEGRAM_BOT_TOKEN=123:fake\n"
        "TELEGRAM_CHAT_ID=42\nSUMMARY_EMAIL_TO=tester@example.com\n",
        "world.json": json.dumps({"spreadsheet_id": "sheet", "root_folder_id": "root"}),
    }
    for name, text in files.items():
        (folder / name).write_text(text)
        (folder / name).chmod(0o600)
    return folder
