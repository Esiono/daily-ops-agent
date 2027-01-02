"""The complete list of what the agent can reach.

These lists are written out a second time on purpose. Adding a scope, a Google call, a writable
tab or a tool for Claude fails here until a person updates the list too. SPEC.md section 4.
"""

import json
import re
from datetime import datetime
from pathlib import Path

import pytest
import requests
from google.auth.exceptions import RefreshError
from test_google_mcp import client_with, reply

from daily_ops import audit, google_auth, google_mcp, tools
from daily_ops.config import ConfigError
from daily_ops.google_mcp import GoogleError
from daily_ops.plan import Plan

ROOT = Path(__file__).parents[1]


def test_the_google_scopes_are_the_expected_ones():
    assert google_auth.AGENT_SCOPES == [
        "https://www.googleapis.com/auth/gmail.readonly",
        "https://www.googleapis.com/auth/gmail.send.self",
        "https://www.googleapis.com/auth/drive.readonly",
        "https://www.googleapis.com/auth/spreadsheets",
    ]


def test_the_google_calls_are_the_expected_ones():
    assert google_mcp.READ_TOOLS == {
        ("gmail", "search_threads"),
        ("gmail", "get_thread"),
        ("drive", "search_files"),
        ("drive", "get_file_metadata"),
        ("drive", "read_file_content"),
        ("sheets", "get_values"),
    }
    assert google_mcp.WRITE_TOOLS == {
        ("gmail", "send_message"),
        ("sheets", "update_values"),
        ("sheets", "batch_clear_values"),
    }
    assert google_mcp.WRITABLE_TABS == ("Today!", "Log!")


def test_claudes_tools_are_the_expected_ones():
    names = [tool["name"] for tool in [*tools.READ_TOOLS, tools.SUBMIT_TOOL]]
    assert names == [
        "get_task",
        "list_sources",
        "read_email_thread",
        "read_transcript",
        "read_deliverable",
        "get_client_memory",
        "submit_plan",
    ]
    assert not any("client" in t["input_schema"]["properties"] for t in tools.READ_TOOLS)


@pytest.mark.parametrize(
    "tool",
    ["trash_thread", "delete_message", "label_thread", "update_message_labels", "forward", "reply"],
)
def test_email_can_not_be_deleted_moved_labelled_or_forwarded(tool):
    client, session, _ = client_with()
    with pytest.raises(ValueError, match="not on the list"):
        client.call("gmail", tool, {"threadId": "18c"})
    assert session.posts == []


def test_a_plan_has_no_place_for_a_recipient():
    fields = set(re.findall(r'"(\w+)": \{', json.dumps(Plan.model_json_schema())))
    assert not fields & {"to", "cc", "bcc", "recipient", "recipients", "email", "chat_id"}


# The audit log


def audited(server, tool, arguments, *replies):
    """Make one call and return what the audit log says about it."""
    client, _, _ = client_with(*replies)
    lines = []
    client.log = lambda *line: lines.append(line)
    try:
        client.call(server, tool, arguments)
    except (ValueError, GoogleError, ConfigError):
        pass
    assert len(lines) == 1
    return lines[0]


MAIL = {"to": ["a@example.com"], "subject": "Private subject", "body": "Private body"}
DONE = reply({"structuredContent": {"body": "Private body"}})
NO = reply(error={"message": "No access to Private subject"})


@pytest.mark.parametrize(
    ("call", "answer", "expected"),
    [
        (("gmail", "get_thread", {"threadId": "18c"}), DONE, ("threadId=18c", "ok")),
        (("sheets", "get_values", {"range": "Tasks!A1"}), DONE, ("range=Tasks!A1", "ok")),
        (("gmail", "send_message", MAIL), DONE, ("", "ok")),
        (("gmail", "trash_thread", {"threadId": "18c"}), None, ("threadId=18c", "refused")),
        (("sheets", "update_values", {"range": "Tasks!A1"}), None, ("range=Tasks!A1", "refused")),
        (("drive", "read_file_content", {"fileId": "f1"}), NO, ("fileId=f1", "GoogleError")),
        (("gmail", "send_message", MAIL), requests.Timeout(), ("", "GoogleDown")),
        (("gmail", "get_thread", {"threadId": "1"}), RefreshError(), ("threadId=1", "ConfigError")),
    ],
)
def test_every_google_call_is_logged_with_its_target_and_result(call, answer, expected):
    server, tool, arguments = call
    line = audited(server, tool, arguments, answer)
    assert line == (f"{server}.{tool}", *expected)


def test_the_log_never_holds_email_text_searches_or_addresses(config_folder):
    client, _, _ = client_with(DONE, DONE, NO)
    client.log = audit.write
    client.call("gmail", "send_message", MAIL)
    client.call("gmail", "search_threads", {"query": "from:private.example"})
    with pytest.raises(GoogleError):
        client.call("gmail", "get_thread", {"threadId": "18c"})
    with pytest.raises(ValueError):
        client.call("gmail", "forward", {"threadId": "18c", **MAIL})
    path = config_folder / "audit.log"
    text = path.read_text()
    assert "rivate" not in text and "@" not in text
    lines = [json.loads(line) for line in text.splitlines()]
    assert [line["result"] for line in lines] == ["ok", "ok", "GoogleError", "refused"]
    assert set(lines[0]) == {"time", "tool", "target", "result"}
    assert datetime.fromisoformat(lines[0]["time"]).tzinfo
    assert path.stat().st_mode & 0o777 == 0o600


def test_on_aws_the_log_goes_to_cloudwatch(config_folder, monkeypatch, capsys):
    monkeypatch.setenv("AWS_LAMBDA_FUNCTION_NAME", "daily-ops-run")
    audit.write("gmail.get_thread", "threadId=18c", "ok")
    assert json.loads(capsys.readouterr().out)["tool"] == "gmail.get_thread"
    assert not (config_folder / "audit.log").exists()


def test_the_log_is_on_unless_a_test_replaces_it():
    assert google_mcp.GoogleMCP(credentials=None).log is audit.write


def test_nothing_but_the_google_client_touches_the_log():
    users = {p.name for p in (ROOT / "src").rglob("*.py") if re.search(r"\baudit\b", p.read_text())}
    assert users == {"audit.py", "google_mcp.py"}
    # The deployed function can add lines to its log, never change or delete them.
    allowed = {
        a for p in (ROOT / "infra").glob("*.tf") for a in re.findall(r"logs:\w+", p.read_text())
    }
    assert allowed == {"logs:CreateLogStream", "logs:PutLogEvents"}
