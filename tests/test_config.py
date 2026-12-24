import json

import pytest

from daily_ops import google_auth
from daily_ops.config import ConfigError, config_dir, load_secrets, write_private


def test_secrets_file_accepts_quotes_comments_and_windows_line_endings(config_folder):
    (config_folder / "secrets.env").write_bytes(
        b"\xef\xbb\xbfANTHROPIC_API_KEY='a=b'\r\n# note\r\nTELEGRAM_BOT_TOKEN=t\r\n"
        b'TELEGRAM_CHAT_ID="42"\r\nSUMMARY_EMAIL_TO=x@example.com\r\n'
    )
    secrets = load_secrets()
    assert secrets["ANTHROPIC_API_KEY"] == "a=b"
    assert secrets["TELEGRAM_CHAT_ID"] == "42"


def test_missing_secret_is_named_without_showing_the_others(config_folder):
    (config_folder / "secrets.env").write_text("ANTHROPIC_API_KEY=do-not-print\n")
    with pytest.raises(ConfigError, match="TELEGRAM_BOT_TOKEN") as error:
        load_secrets()
    assert "do-not-print" not in str(error.value)


def test_private_files_are_readable_only_by_the_owner(config_folder):
    path = config_dir() / "token.json"
    path.write_text("old")
    path.chmod(0o644)
    write_private(path, "new")
    assert path.read_text() == "new"
    assert path.stat().st_mode & 0o777 == 0o600


def test_agent_refuses_a_token_with_other_permissions(config_folder):
    token = {"scopes": [*google_auth.AGENT_SCOPES, "https://mail.google.com/"]}
    (config_folder / google_auth.AGENT_TOKEN).write_text(json.dumps(token))
    with pytest.raises(ConfigError, match="different permissions"):
        google_auth.load_credentials(google_auth.AGENT_TOKEN, google_auth.AGENT_SCOPES, "agent")


def test_agent_can_only_send_mail_to_its_own_account():
    sending = [s for s in google_auth.AGENT_SCOPES if "send" in s or "modify" in s]
    assert sending == ["https://www.googleapis.com/auth/gmail.send.self"]
