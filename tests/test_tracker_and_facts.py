from datetime import date, timedelta

import pytest
from conftest import TODAY

from daily_ops.facts import client_facts, compute_facts
from daily_ops.tracker import CLIENT_COLUMNS, TASK_COLUMNS, VA_COLUMNS, Task, parse_tracker


def task(status="open", due=0, updated=0):
    def day(offset):
        return TODAY + timedelta(days=offset)

    return Task("T-1", "acme", "Do it", "Leo", status, day(-20), day(due), day(updated), "", "")


@pytest.mark.parametrize(
    ("row", "overdue", "today", "stuck"),
    [
        (task(due=-4, updated=-1), 4, False, False),
        (task(due=0, updated=-1), 0, True, False),
        (task(due=3, updated=-4), 0, False, False),
        (task(due=3, updated=-5), 0, False, True),
        (task(status="blocked", due=3), 0, False, True),
        (task(status="done", due=-4, updated=-9), 0, False, False),
    ],
)
def test_dates_become_facts(row, overdue, today, stuck):
    facts = compute_facts(row, TODAY, stuck_after_days=5)
    assert (facts.days_overdue, facts.due_today, facts.stuck) == (overdue, today, stuck)


def test_old_finished_work_is_left_out():
    rows = [task(status="done", updated=-14), task(status="done", updated=-15)]
    assert len(client_facts(rows, "acme", TODAY, 14, 5)) == 1


def test_a_mistyped_row_is_reported_and_the_rest_still_load():
    def row(task_id, client="acme", due="2027-01-13"):
        return [task_id, client, "Do it", "Leo", "Open", "2027-01-01", due, "2027-01-02"]

    tracker = parse_tracker(
        [CLIENT_COLUMNS, ["acme", "Acme", "acme.example"]],
        [VA_COLUMNS, ["Leo", "web", 6]],
        [
            TASK_COLUMNS,
            row("T-1"),
            row("T-2", due="13/01/2027"),
            row("T-3", client="nobody"),
            row("T-1"),
        ],
    )
    assert [t.id for t in tracker.tasks] == ["T-1"]
    assert tracker.tasks[0].due == date(2027, 1, 13)
    assert [w.split(" ")[1] for w in tracker.warnings] == ["T-2", "T-3", "T-1"]


def test_a_missing_column_is_named():
    with pytest.raises(ValueError, match="'due'"):
        parse_tracker([CLIENT_COLUMNS], [VA_COLUMNS], [[c for c in TASK_COLUMNS if c != "due"]])
