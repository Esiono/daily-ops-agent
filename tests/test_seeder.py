import base64
import json
import re
from email import message_from_bytes, policy

import httplib2
import pytest
from conftest import TODAY
from googleapiclient.discovery import build

from daily_ops.config import ConfigError
from daily_ops.tracker import parse_tracker
from seeder.google_writer import SeedWriter, seed
from seeder.offline import OfflineSources
from seeder.scenario import build_scenario


class FakeGoogleHttp:
    """Records requests. The real Google library builds them, so wrong parameters fail here."""

    def __init__(self):
        self.requests = []

    def request(self, uri, method="GET", body=None, headers=None, **_):
        self.requests.append((method, uri, body))
        number = len(self.requests)
        answer = {"id": f"id-{number}", "threadId": f"thread-{number}"}
        if method == "POST" and "/messages?" in uri:  # Gmail keeps the thread it was given
            answer["threadId"] = json.loads(body).get("threadId", answer["threadId"])
        if "/messages?" in uri and method == "GET":
            trashed = any("/trash" in url for _, url, _ in self.requests)
            answer = {} if trashed else {"messages": [{"id": "old-1"}, {"id": "old-2"}]}
        elif "/files?" in uri and method == "GET":
            answer = {"files": [{"id": "old-folder"}]}
        elif uri.partition("?")[0].endswith("/spreadsheets"):
            answer = {"spreadsheetId": "sheet"}
        return httplib2.Response({"status": "200"}), json.dumps(answer).encode()

    def tab(self, name):
        """The last rows written to one tab."""
        found = [b for m, u, b in self.requests if m == "PUT" and f"/values/{name}%21A1?" in u]
        return json.loads(found[-1])["values"] if found else None

    def emails(self):
        bodies = [json.loads(b) for m, u, b in self.requests if m == "POST" and "/messages?" in u]
        return [
            (b, message_from_bytes(base64.urlsafe_b64decode(b["raw"]), policy=policy.default))
            for b in bodies
        ]


@pytest.fixture
def seeded():
    http = FakeGoogleHttp()
    services = [
        build(name, version, http=http, static_discovery=True)
        for name, version in [("gmail", "v1"), ("drive", "v3"), ("sheets", "v4")]
    ]
    writer = SeedWriter(*services, TODAY, "America/Tijuana")
    world = writer.create_world()
    writer.write(build_scenario(TODAY), world)
    return http, writer, world


def test_the_agent_can_read_back_the_tracker_the_seeder_writes(seeded):
    http, _, _ = seeded
    tracker = parse_tracker(http.tab("Clients"), http.tab("VAs"), http.tab("Tasks"))
    assert tracker.warnings == []
    assert (len(tracker.clients), len(tracker.vas), len(tracker.tasks)) == (5, 2, 12)
    assert all(c.transcript_folder and c.deliverables_folder for c in tracker.clients)


def test_emails_are_inserted_never_sent(seeded):
    http, _, world = seeded
    emails = http.emails()
    assert len(emails) == sum(len(t.messages) for t in build_scenario(TODAY).threads)
    assert not any("/messages/send" in uri for _, uri, _ in http.requests)
    for body, message in emails:
        assert world["label_id"] in body["labelIds"]
        for address in (message["From"], message["To"]):
            assert re.search(r"@[\w.]+\.example>?$", address)


def test_replies_join_the_first_emails_thread(seeded):
    http, _, _ = seeded
    first, second, third = http.emails()[:3]  # Cedar Valley's thread has three emails
    assert "threadId" not in first[0]
    assert second[0]["threadId"] == third[0]["threadId"]
    assert second[1]["In-Reply-To"] == first[1]["Message-ID"]
    assert first[1]["Date"].datetime.isoformat() == "2027-01-07T09:10:00-08:00"


def test_reset_trashes_old_samples_and_keeps_the_log(seeded):
    http, writer, world = seeded
    http.requests.clear()
    writer.clear_world(world)
    writer.write(build_scenario(TODAY), world)
    trashed = [uri for method, uri, _ in http.requests if "/trash" in uri or method == "PATCH"]
    assert len(trashed) == 3  # one folder and two emails
    assert http.tab("Log") is None
    assert http.tab("Tasks") is not None


def test_seeding_twice_needs_an_explicit_reset(config_folder):
    with pytest.raises(ConfigError, match="--reset"):
        seed(TODAY, "America/Tijuana", reset=False)


def test_every_planted_case_is_there():
    """The scenario's facts must match its own table, or the evals would measure nothing."""
    tracker = OfflineSources(build_scenario(TODAY), TODAY).read_tracker()
    tasks = {task.id: task for task in tracker.tasks}
    texts = {d.key: d.text for d in build_scenario(TODAY).deliverables}
    assert tasks["T-301"].due < TODAY  # 1 overdue
    assert tasks["T-302"].status == "blocked"  # 2 waiting for an answer that arrived
    assert texts["rooftop-posts"].count("Book a free inspection.") == 3  # 5 correct
    assert "0142" in tasks["T-304"].request and "0124" in texts["rooftop-landing"]  # 6 wrong
    assert "Pine Hill" in tasks["T-402"].request  # 7 partial
    assert "Pine Hill" not in texts["landscaping-cities"]
    harbor = [t for t in tasks.values() if t.client_id == "blue-harbor-plumbing"]
    assert all(t.due > TODAY for t in harbor)  # 11 nothing to do
