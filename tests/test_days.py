"""The ten scripted days, written through the real Google library to a fake server."""

import json
from datetime import timedelta

import pytest
from conftest import TODAY
from googleapiclient.discovery import build
from test_seeder import FakeGoogleHttp

from daily_ops.config import load_world, save_world
from daily_ops.tracker import parse_tracker
from seeder import google_writer
from seeder.google_writer import SeedWriter, advance

ZONE = "America/Tijuana"


class FakeGoogle(FakeGoogleHttp):
    """Also returns what was written to a tab, and can break after a number of requests."""

    breaks_after = None

    def request(self, uri, method="GET", body=None, headers=None, **more):
        if self.breaks_after is not None:
            self.breaks_after -= 1
            if self.breaks_after < 0:
                raise ConnectionError("the network broke")
        response, answer = super().request(uri, method, body, headers, **more)
        if method == "GET" and "/values/" in uri:
            name = uri.partition("/values/")[2].partition("%21")[0]
            answer = json.dumps({"values": self.tab(name)}).encode()
        return response, answer

    def tracker(self):
        return parse_tracker(self.tab("Clients"), self.tab("VAs"), self.tab("Tasks"))

    def created_documents(self):
        return [uri for method, uri, _ in self.requests if method == "POST" and "/upload/" in uri]


@pytest.fixture
def google(config_folder, monkeypatch):
    http = FakeGoogle()

    def connect(start, timezone):
        names = [("gmail", "v1"), ("drive", "v3"), ("sheets", "v4")]
        services = [build(name, v, http=http, static_discovery=True) for name, v in names]
        return SeedWriter(*services, start, timezone)

    monkeypatch.setattr(google_writer, "connect", connect)
    save_world({"spreadsheet_id": "sheet", "root_folder_id": "root", "label_id": "label"})
    advance(TODAY, ZONE)  # a world from before the cycle existed starts at the first day
    return http


def after(days):
    return TODAY + timedelta(days=days)


def test_every_day_changes_something_and_the_tracker_stays_readable(google):
    seen = [google.tab("Tasks")]
    for number in range(1, 10):
        advance(after(number), ZONE)
        assert google.tab("Tasks") != seen[-1], f"day {number}"
        seen.append(google.tab("Tasks"))
        tracker = google.tracker()
        assert tracker.warnings == []
        assert all(task.last_update < after(number) for task in tracker.tasks)
    assert len(tracker.tasks) == 17
    assert [t.id for t in tracker.tasks if t.status != "done"] == ["T-504"]
    assert load_world()["day"] == 9


def test_the_same_day_twice_changes_nothing(google):
    advance(after(1), ZONE)
    before = len(google.requests)
    assert "already at day 1" in advance(after(1), ZONE)
    assert len(google.requests) == before


def test_missed_days_are_added_together_with_their_own_dates(google):
    google.requests = [r for r in google.requests if "/messages" not in r[1]]
    advance(after(3), ZONE)
    sent = {m["Subject"]: m["Date"].datetime.date() for _, m in google.emails()}
    assert sent == {
        "Re: Panel upgrade promo": after(0),
        "Alder Street photos": after(1),
        "Closed for staff training": after(2),
    }


def test_a_reply_joins_the_thread_from_the_first_day(google):
    thread_id = load_world()["made"]["electric-promo"]
    first = next(m for _, m in google.emails() if m["Subject"] == "Panel upgrade promo")
    advance(after(1), ZONE)
    body, reply = google.emails()[-1]
    assert body["threadId"] == thread_id
    assert reply["In-Reply-To"] == first["Message-ID"]


def test_a_day_that_stopped_halfway_is_finished_without_duplicates(google):
    documents, emails = len(google.created_documents()), len(google.emails())
    google.breaks_after = 2  # reads Clients, creates one document, then breaks
    with pytest.raises(ConnectionError):
        advance(after(1), ZONE)
    google.breaks_after = None
    advance(after(1), ZONE)
    assert len(google.created_documents()) - documents == 2
    assert len(google.emails()) - emails == 1


def test_the_tenth_day_starts_over(google):
    advance(after(9), ZONE)
    advance(after(10), ZONE)
    world = load_world()
    assert (world["start"], world["day"]) == (str(after(10)), 0)
    assert len(google.tracker().tasks) == 12
    assert google.tab("Tasks")[1][6] == str(after(10))  # T-101 is due on the new first day


def test_rows_a_person_added_or_deleted_are_respected(google):
    rows = google.tab("Tasks")
    mine = ["T-900", "rooftop-roofing", "Mine", "Leo Park", "open", *[str(TODAY)] * 3]
    kept = [row for row in rows if row[0] != "T-302"]
    writer = google_writer.connect(TODAY, ZONE)
    writer.write_tab("sheet", "Tasks", [*kept, [], mine])
    advance(after(1), ZONE)
    ids = [row[0] for row in google.tab("Tasks")]
    assert ids.count("T-900") == 1 and "T-302" not in ids
    assert len(ids) == len(kept) + 2  # the blank row moved to the end and covers the old last row


def test_the_world_fits_in_one_ssm_parameter(google):
    advance(after(9), ZONE)
    world = load_world()
    world["made"] = {key: "x" * 44 for key in world["made"]}  # the longest ids Google gives
    assert len(json.dumps(world, separators=(",", ":"))) < 4096
