from datetime import date, timedelta

import pytest
from conftest import TODAY

from daily_ops.memory import Item, Memory
from daily_ops.plan import PlannedTask
from daily_ops.priority import priority_of
from daily_ops.tools import ClientWorkspace
from seeder.offline import OfflineSources
from seeder.scenario import build_scenario


def planned(task_id=None, memory_id=None, due: date | None = None) -> PlannedTask:
    return PlannedTask(
        task_id=task_id,
        memory_id=memory_id,
        title="Do it",
        category="new_request",
        due=due,
        assignee="Leo Park",
        why_today="It matters",
        steps=["Do it"],
        done_when="Done",
        source_ids=[],
    )


@pytest.fixture
def workspace(settings):
    """Rooftop Roofing, with one promise due on each side of today."""
    sources = OfflineSources(build_scenario(TODAY), TODAY)
    tracker = sources.read_tracker()
    client = next(c for c in tracker.clients if c.id == "rooftop-roofing")
    items = [
        Item(
            id=name,
            kind="commitment",
            text="Promise",
            due=due,
            source_ids=[],
            first_seen=TODAY,
            last_seen=TODAY,
        )
        for name, due in [
            ("late", TODAY - timedelta(days=1)),
            ("today", TODAY),
            ("tomorrow", TODAY + timedelta(days=1)),
            ("undated", None),
        ]
    ]
    return ClientWorkspace(client, tracker, sources, TODAY, settings, Memory(items=items))


@pytest.mark.parametrize(
    ("task", "expected"),
    [
        (planned("T-301"), "high"),  # 4 days overdue
        (planned("T-302"), "medium"),  # blocked, not due yet
        (planned(), "medium"),  # new work without a date: it may block something today
        (planned(due=TODAY + timedelta(days=1)), "low"),
        (planned("T-301", due=TODAY + timedelta(days=1)), "high"),  # the tracker wins
        (planned(memory_id="late"), "high"),
        (planned(memory_id="today"), "medium"),
        (planned(memory_id="tomorrow"), "low"),
        (planned(memory_id="undated"), "medium"),
    ],
)
def test_priority_follows_the_dates(workspace, task, expected):
    assert priority_of(task, workspace) == expected
