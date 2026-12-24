import json
from datetime import date
from pathlib import Path

import pytest
from conftest import TODAY

from daily_ops.google_mcp import GoogleDown, GoogleError
from daily_ops.sources import GoogleSources, SourceUnavailable, file_id_from_link
from daily_ops.tracker import Client, Task

GOOGLE_TOOLS = json.loads((Path(__file__).parent / "google_mcp_tools.json").read_text())
ACME = Client("acme", "Acme", "acme.example", "talks", "work", "", "Leo Park", "")


class FakeGoogle:
    """Answers like Google and rejects argument names Google doesn't list."""

    def __init__(self, answers):
        self.answers = answers
        self.calls = []

    def call(self, server, tool, arguments):
        schema = GOOGLE_TOOLS[f"{server}.{tool}"]
        assert set(arguments) <= set(schema["arguments"]), arguments
        assert set(schema["required"]) <= set(arguments), arguments
        self.calls.append((tool, arguments))
        answer = self.answers[tool]
        answer = answer(arguments) if callable(answer) else answer
        if isinstance(answer, Exception):
            raise answer
        return answer


def message(sender, to, body="Hi", when="2027-01-12T02:30:00Z"):
    return {
        "date": when,
        "sender": sender,
        "toRecipients": [to],
        "subject": "Hello",
        "plaintextBody": body,
    }


def finished_task(link):
    return Task("T-1", "acme", "Write it", "Leo Park", "done", TODAY, TODAY, TODAY, link, "")


LINK = "https://docs.google.com/document/d/file-1/edit"


def test_only_threads_with_this_client_alone_are_kept(settings):
    threads = {
        "mine": [message("Al <al@acme.example>", "team@lanternops.example")],
        "lookalike": [message("al@acme.example.evil.example", "team@lanternops.example")],
        "two-clients": [
            message("al@acme.example", "team@lanternops.example"),
            message("team@lanternops.example", "bo@other.example"),
        ],
    }
    google = FakeGoogle(
        {
            "search_threads": {"threads": [{"id": key} for key in threads]},
            "get_thread": lambda a: {"messages": threads[a["threadId"]]},
        }
    )
    found = GoogleSources(google, "sheet", settings).email_threads(ACME, date(2027, 1, 1))
    assert [thread.id for thread in found] == ["mine"]
    # 02:30 UTC is still the evening before in Tijuana.
    assert found[0].messages[0].sent.strftime("%Y-%m-%d %H:%M") == "2027-01-11 18:30"
    query = google.calls[0][1]["query"]
    assert query == "{from:acme.example to:acme.example cc:acme.example} after:2027/01/01"


def test_every_page_of_results_is_read_and_old_transcripts_are_left_out(settings):
    pages = {
        None: {
            "files": [{"id": "a", "title": "2027-01-10 Weekly call", "createdTime": "x"}],
            "nextPageToken": "2",
        },
        "2": {
            "files": [
                {"id": "b", "title": "2026-11-01 Weekly call", "createdTime": "x"},
                {"id": "c", "title": "Kickoff", "createdTime": "2027-01-09T10:00:00Z"},
            ]
        },
    }
    google = FakeGoogle({"search_files": lambda a: pages[a.get("pageToken")]})
    found = GoogleSources(google, "sheet", settings).transcripts(ACME, date(2027, 1, 1))
    assert [item.id for item in found] == ["a", "c"]


def test_a_deliverable_outside_the_clients_folder_is_not_opened(settings):
    google = FakeGoogle({"get_file_metadata": {"parentId": "another-clients-folder"}})
    with pytest.raises(SourceUnavailable, match="deliverables folder"):
        GoogleSources(google, "sheet", settings).read_deliverable(ACME, finished_task(LINK))
    assert [tool for tool, _ in google.calls] == ["get_file_metadata"]


def test_a_missing_file_is_unavailable_but_an_outage_is_not(settings):
    missing = GoogleSources(FakeGoogle({"get_file_metadata": GoogleError("404")}), "s", settings)
    with pytest.raises(SourceUnavailable):
        missing.read_deliverable(ACME, finished_task(LINK))
    down = GoogleSources(FakeGoogle({"get_file_metadata": GoogleDown("503")}), "s", settings)
    with pytest.raises(GoogleDown):
        down.read_deliverable(ACME, finished_task(LINK))


@pytest.mark.parametrize("link", ["", "done!", "https://evil.example/document/d/abc/edit"])
def test_links_that_are_not_google_files(link):
    with pytest.raises(SourceUnavailable):
        file_id_from_link(link)


def test_link_formats_people_paste():
    assert file_id_from_link("https://docs.google.com/document/d/a-B_1/edit?usp=x") == "a-B_1"
    assert file_id_from_link("https://drive.google.com/file/d/a-B_1/view") == "a-B_1"
