import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import requests
from google.auth.exceptions import RefreshError

from daily_ops.config import ConfigError
from daily_ops.google_mcp import (
    READ_TOOLS,
    WRITE_TOOLS,
    GoogleDown,
    GoogleError,
    GoogleMCP,
)

GOOGLE_TOOLS = json.loads((Path(__file__).parent / "google_mcp_tools.json").read_text())


def reply(result=None, status=200, error=None):
    body = {"jsonrpc": "2.0", "id": 1, **({"error": error} if error else {"result": result})}
    return SimpleNamespace(status_code=status, json=lambda: body)


class FakeSession:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.posts = []

    def post(self, url, headers, json, timeout):
        self.posts.append((url, headers, json))
        answer = self.replies.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def client_with(*replies):
    waits = []
    client = GoogleMCP(credentials=None, sleep=waits.append, log=lambda *_: None)
    client.session = FakeSession(*replies)
    return client, client.session, waits


def test_a_call_goes_to_the_right_server_and_returns_the_structured_result():
    client, session, _ = client_with(reply({"structuredContent": {"values": [["a"]]}}))
    assert client.call("sheets", "get_values", {"range": "A1"}) == {"values": [["a"]]}
    url, headers, body = session.posts[0]
    assert url == "https://sheetsmcp.googleapis.com/mcp/v1self"
    # Google answers "Header mismatch" when these two disagree with the body.
    assert headers["Mcp-Name"] == body["params"]["name"] == "get_values"
    assert headers["Mcp-Method"] == body["method"] == "tools/call"


def test_reads_retry_with_backoff():
    ok = reply({"structuredContent": {}})
    client, session, waits = client_with(reply(status=429), requests.ConnectionError(), ok)
    assert client.call("gmail", "search_threads", {}) == {}
    assert waits == [2, 4]


def test_an_outage_is_reported_after_four_attempts():
    client, session, _ = client_with(*[reply(status=503)] * 4)
    with pytest.raises(GoogleDown, match="HTTP 503"):
        client.call("gmail", "search_threads", {})
    assert len(session.posts) == 4


def test_writes_are_never_repeated():
    """A send that timed out may have gone out. Trying again could send it twice."""
    client, session, _ = client_with(requests.Timeout())
    with pytest.raises(GoogleDown):
        client.call("gmail", "send_message", {})
    assert len(session.posts) == 1


def test_a_rejected_sign_in_does_not_retry_and_says_how_to_fix_it():
    denied = reply({"isError": True, "content": [{"text": "invalid credentials"}]}, status=401)
    for answer in (denied, RefreshError("revoked")):
        client, session, _ = client_with(answer)
        with pytest.raises(ConfigError, match="daily-ops auth agent"):
            client.call("gmail", "search_threads", {})
        assert len(session.posts) == 1


def test_both_error_shapes_become_google_errors():
    refused = reply({"isError": True, "content": [{"text": "not found"}]})
    needs_approval = reply(error={"code": -32021, "message": "needs approval"})
    client, _, _ = client_with(refused, needs_approval)
    with pytest.raises(GoogleError, match="not found"):
        client.call("drive", "read_file_content", {"fileId": "x"})
    with pytest.raises(GoogleError, match="needs approval"):
        client.call("drive", "read_file_content", {"fileId": "x"})


def test_calls_outside_the_list_never_reach_google():
    client, session, _ = client_with()
    with pytest.raises(ValueError):
        client.call("drive", "trash_file", {"fileId": "x"})
    assert session.posts == []


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        ("update_values", {"range": "Tasks!A1", "values": [["x"]]}),
        ("update_values", {"range": "A1", "values": [["x"]]}),  # no tab means the first one
        ("batch_clear_values", {"ranges": ["Log!Z1", "Clients!A1:Z9"]}),
    ],
)
def test_the_persons_tabs_are_never_written(tool, arguments):
    client, session, _ = client_with()
    with pytest.raises(ValueError, match="only write to Today and Log"):
        client.call("sheets", tool, arguments)
    assert session.posts == []


def test_google_offers_every_call_on_the_endpoint_we_use():
    for server, tool in READ_TOOLS | WRITE_TOOLS:
        endpoint = "v1" if tool == "send_message" else "v1self"
        assert GOOGLE_TOOLS[f"{server}.{tool}"]["endpoint"] == endpoint
