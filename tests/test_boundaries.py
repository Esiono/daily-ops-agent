"""Promises about what the agent can't do, checked against the code itself."""

import ast
from pathlib import Path
from types import SimpleNamespace

import anthropic
import httpx2
import pytest
import requests

from daily_ops import cli, doctor, telegram
from daily_ops.config import ConfigError
from daily_ops.tools import READ_TOOLS, SUBMIT_TOOL

AGENT = Path(cli.__file__).parent


def test_only_the_command_line_knows_the_seeder():
    for path in AGENT.glob("*.py"):
        text = path.read_text()
        assert "google_token_seeder" not in text
        if path.name == "cli.py":
            continue
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, ast.Import | ast.ImportFrom):
                names = [getattr(node, "module", None) or "", *(a.name for a in node.names)]
                assert not any(name.startswith("seeder") for name in names), path.name


def test_a_telegram_error_never_shows_the_token(monkeypatch):
    def fail(url, **_):
        raise requests.ConnectionError(f"could not open {url}")

    monkeypatch.setattr(requests, "post", fail)
    with pytest.raises(telegram.TelegramError) as error:
        telegram.call("123:secret", "getMe")
    assert "secret" not in str(error.value)
    assert error.value.__suppress_context__


def test_doctor_runs_every_check_and_reports_failure(capsys):
    def bad():
        raise ConfigError("do this to fix it")

    assert doctor.run_doctor({"First": bad, "Second": lambda: "fine"}) is False
    output = capsys.readouterr().out
    assert "FAIL  First: do this to fix it" in output
    assert "OK    Second: fine" in output


class FakeDrive:
    def call(self, server, tool, arguments):
        assert tool == "get_file_metadata"
        return {"owner": "Tester@example.com"}


def test_the_summary_can_only_go_to_the_test_account(config_folder, monkeypatch):
    monkeypatch.setattr(doctor, "google", FakeDrive)
    assert "T…@example.com" in doctor.check_recipient()
    secrets = config_folder / "secrets.env"
    secrets.write_text(secrets.read_text().replace("tester@", "someone@"))
    with pytest.raises(ConfigError, match="SUMMARY_EMAIL_TO"):
        doctor.check_email_send()


def test_doctor_sends_the_real_request_and_names_the_model_that_refuses_it(
    config_folder, monkeypatch
):
    sent = []

    def create(**request):
        sent.append(request)
        if "haiku" in request["model"]:
            where = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
            response = httpx2.Response(400, request=where)
            raise anthropic.BadRequestError("grammar too large", response=response, body=None)

    fake = SimpleNamespace(messages=SimpleNamespace(create=create))
    monkeypatch.setattr(anthropic, "Anthropic", lambda **_: fake)
    with pytest.raises(ConfigError, match="claude-haiku.*grammar too large") as error:
        doctor.check_claude()
    assert "sonnet" not in str(error.value)
    assert len(sent) == 2  # a refusal by one model doesn't hide the other
    assert all(request["tools"] == [*READ_TOOLS, SUBMIT_TOOL] for request in sent)


def test_doctor_notices_files_other_users_can_read(config_folder):
    assert "private" in doctor.check_files()
    (config_folder / "secrets.env").chmod(0o644)
    with pytest.raises(ConfigError, match="chmod 600"):
        doctor.check_files()


def test_offline_dry_run_prints_a_plan_with_sources(capsys, tmp_path):
    saved = tmp_path / "run.json"
    command = ["run", "--dry-run", "--offline", "--client", "rooftop-roofing", "--save", str(saved)]
    assert cli.main(command) == 0
    output = capsys.readouterr().out
    assert "not Claude" in output
    assert "Sources: task:T-302, email:rooftop-hours" in output
    assert '"status": "ok"' in saved.read_text()


def test_offline_dry_run_covers_every_client(capsys):
    assert cli.main(["run", "--dry-run", "--offline"]) == 0
    output = capsys.readouterr().out
    assert output.count(": ok\n") == 5
    assert "Nothing to do today." in output


@pytest.mark.parametrize("option", [["--client", "rooftop-roofing"], ["--offline"]])
def test_test_options_never_deliver(capsys, option):
    assert cli.main(["run", *option]) == 2
    assert "only work with --dry-run" in capsys.readouterr().err
