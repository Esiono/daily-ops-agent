"""Promises about what the agent can't do, checked against the code itself."""

import pytest
import requests

from daily_ops import doctor, telegram
from daily_ops.config import ConfigError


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


def test_doctor_notices_files_other_users_can_read(config_folder):
    assert "private" in doctor.check_files()
    (config_folder / "secrets.env").chmod(0o644)
    with pytest.raises(ConfigError, match="chmod 600"):
        doctor.check_files()
