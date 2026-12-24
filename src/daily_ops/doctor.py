"""Check every connection.

Plain doctor changes nothing. It sends each Claude model one short request, for less than a cent.
With --write-test it also tries each delivery path once,
on the test account and the configured Telegram chat only.
"""

import stat
from collections.abc import Callable

import anthropic

from daily_ops import telegram
from daily_ops.agent import request_options
from daily_ops.config import ConfigError, config_dir, load_secrets, load_settings, load_world
from daily_ops.google_auth import AGENT_SCOPES, AGENT_TOKEN, load_credentials
from daily_ops.google_mcp import GoogleError, GoogleMCP
from daily_ops.sources import GoogleSources


def mask(email: str) -> str:
    """a…@gmail.com, so a screen recording never shows the address."""
    name, _, domain = email.partition("@")
    return f"{name[:1]}…@{domain}"


def check_files() -> str:
    folder = config_dir()
    if not folder.exists():
        raise ConfigError(f"{folder} does not exist. Create it: mkdir -m 700 -p {folder}")
    too_open = [p.name for p in folder.iterdir() if stat.S_IMODE(p.stat().st_mode) & 0o077]
    if too_open:
        raise ConfigError(f"Other users can read {too_open}. Run: chmod 600 {folder}/*")
    load_secrets()
    return "secrets.env is complete and private"


def check_claude() -> str:
    settings = load_settings()
    client = anthropic.Anthropic(api_key=load_secrets()["ANTHROPIC_API_KEY"], timeout=20)
    refused = []
    for model in settings["models"]:
        # The real prompt and tools, because a model can exist and still refuse our format.
        options = {**request_options(settings, model), "max_tokens": 16}
        try:
            client.messages.create(**options, messages=[{"role": "user", "content": "Test"}])
        except (anthropic.BadRequestError, anthropic.NotFoundError) as error:
            refused.append(f"{options['model']}: {error}")
    if refused:
        raise ConfigError("Claude refused our request. " + "; ".join(refused))
    return "key and request format accepted by: " + ", ".join(settings["models"])


def google() -> GoogleMCP:
    return GoogleMCP(load_credentials(AGENT_TOKEN, AGENT_SCOPES, "agent"))


def check_gmail() -> str:
    google().call("gmail", "search_threads", {"pageSize": 1})
    return "mailbox can be searched"


def check_drive() -> str:
    world = load_world()
    arguments = {"query": f"parentId = '{world['root_folder_id']}'", "excludeContentSnippets": True}
    folders = google().call("drive", "search_files", arguments).get("files", [])
    if not folders:
        raise ConfigError("The seeded folder is empty. Run: uv run daily-ops seed --reset")
    return f"seeded folder opened; {len(folders)} client folders"


def check_sheets() -> str:
    google_client, spreadsheet_id = google(), load_world()["spreadsheet_id"]
    settings = load_settings()
    tracker = GoogleSources(google_client, spreadsheet_id, settings).read_tracker()
    return f"tracker opened; {len(tracker.clients)} clients and {len(tracker.tasks)} tasks"


def check_recipient() -> str:
    """The summary may only go to the test account, which is the account that owns the Sheet."""
    arguments = {"fileId": load_world()["spreadsheet_id"], "excludeContentSnippets": True}
    owner = google().call("drive", "get_file_metadata", arguments)["owner"]
    if load_secrets()["SUMMARY_EMAIL_TO"].lower() != owner.lower():
        raise ConfigError("SUMMARY_EMAIL_TO in secrets.env is not the test account's own address")
    return f"the summary goes to the test account, {mask(owner)}"


def check_telegram() -> str:
    secrets = load_secrets()
    bot = telegram.call(secrets["TELEGRAM_BOT_TOKEN"], "getMe")
    # getChat only works after the person has pressed Start in the bot's chat.
    telegram.call(
        secrets["TELEGRAM_BOT_TOKEN"], "getChat", {"chat_id": secrets["TELEGRAM_CHAT_ID"]}
    )
    return f"bot @{bot['username']} can reach the configured chat"


CHECKS: dict[str, Callable[[], str]] = {
    "Local files": check_files,
    "Claude": check_claude,
    "Gmail": check_gmail,
    "Drive": check_drive,
    "Sheets": check_sheets,
    "Summary email": check_recipient,
    "Telegram": check_telegram,
}


# Only with --write-test. They prove the three delivery paths on the test account itself.


def check_sheet_write() -> str:
    spreadsheet_id, cell = load_world()["spreadsheet_id"], "Log!Z1"
    client = google()
    client.call(
        "sheets",
        "update_values",
        {"spreadsheetId": spreadsheet_id, "range": cell, "values": [["doctor"]]},
    )
    where = {"spreadsheetId": spreadsheet_id, "range": cell}
    if client.call("sheets", "get_values", where).get("values") != [["doctor"]]:
        raise GoogleError(f"{cell} did not hold what was written")
    arguments = {"spreadsheetId": spreadsheet_id, "ranges": [cell]}
    client.call("sheets", "batch_clear_values", arguments)
    return f"wrote, read back and cleared {cell}"


def check_email_send() -> str:
    check_recipient()  # raises if the address is not the test account
    arguments = {
        "to": [load_secrets()["SUMMARY_EMAIL_TO"]],
        "subject": "Daily Ops Agent: connection test",
        "body": "Sent by: daily-ops doctor --write-test",
    }
    google().call("gmail", "send_message", arguments)
    return "sent one email to the test account"


def check_telegram_send() -> str:
    secrets = load_secrets()
    message = {"chat_id": secrets["TELEGRAM_CHAT_ID"], "text": "Daily Ops Agent: connection test"}
    telegram.call(secrets["TELEGRAM_BOT_TOKEN"], "sendMessage", message)
    return "sent one message to the configured chat"


WRITE_CHECKS: dict[str, Callable[[], str]] = {
    "Sheet write": check_sheet_write,
    "Email send": check_email_send,
    "Telegram send": check_telegram_send,
}

EXPECTED_ERRORS = (
    ConfigError,
    GoogleError,
    telegram.TelegramError,
    anthropic.APIError,
    OSError,
    ValueError,  # a Sheet tab with a missing column
)


def run_doctor(checks: dict[str, Callable[[], str]] = CHECKS) -> bool:
    """Run every check, even after one fails, so one run shows everything to fix."""
    all_ok = True
    for name, check in checks.items():
        try:
            print(f"OK    {name}: {check()}")
        except EXPECTED_ERRORS as error:
            all_ok = False
            print(f"FAIL  {name}: {error}")
    print("\nEvery connection works." if all_ok else "\nFix the lines marked FAIL and run again.")
    return all_ok
