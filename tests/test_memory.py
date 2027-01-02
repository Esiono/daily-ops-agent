from dataclasses import replace
from datetime import timedelta

import pytest
from conftest import TODAY

from daily_ops.agent import check_plan
from daily_ops.facts import compute_facts
from daily_ops.memory import (
    LocalMemory,
    Memory,
    add_correction,
    forget_old,
    memory_view,
    open_since,
    remember_plan,
)
from daily_ops.plan import Plan
from daily_ops.tools import ClientWorkspace
from seeder.offline import ROOFTOP_READS, OfflineSources, make_plan, rooftop_plan
from seeder.scenario import build_scenario

TOMORROW = TODAY + timedelta(days=1)
ALBUM = f"{TODAY}-3"  # the third task of the first day's plan, which the tracker doesn't have


def commitment(what="Send the storm season photo guide", due=None):
    source_ids = ["transcript:rooftop-call"]
    return {"what": what, "who": "Nora Blake", "due": due, "source_ids": source_ids}


def remembered(*plans, day=TODAY):
    memory = Memory()
    for plan in plans:
        remember_plan(memory, Plan.model_validate(plan), day)
    return memory


@pytest.fixture
def second_day(settings):
    """Rooftop one day later, with the given memory and every source opened."""

    def make(memory):
        sources = OfflineSources(build_scenario(TODAY), TODAY)
        tracker = sources.read_tracker()
        client = next(c for c in tracker.clients if c.id == "rooftop-roofing")
        workspace = ClientWorkspace(client, tracker, sources, TOMORROW, settings, memory)
        for name, arguments in ROOFTOP_READS:
            workspace.run_tool(name, arguments)
        return workspace

    return make


def test_a_plan_is_remembered_once_however_often_it_is_saved():
    once, twice = remembered(rooftop_plan()), remembered(rooftop_plan(), rooftop_plan())
    assert once == twice
    assert [item.id for item in once.items] == ["T-301", "T-302", ALBUM]
    assert [item.id for item in once.open_untracked()] == [ALBUM]


def test_after_missed_mornings_older_emails_still_have_to_be_covered(workspace, settings):
    def new_sources(last_planned):
        memory = Memory(last_planned=last_planned)
        rooftop = workspace()
        later = TODAY + timedelta(days=3)
        args = (rooftop.client, rooftop.sources.read_tracker(), rooftop.sources, later, settings)
        return ClientWorkspace(*args, memory).new_sources()

    assert remembered(rooftop_plan()).last_planned == TODAY
    assert new_sources(None) == new_sources(TODAY + timedelta(days=2)) == []
    assert "email:rooftop-hours" in new_sources(TODAY - timedelta(days=1))


def test_the_same_task_worded_differently_is_not_issued_again(second_day):
    plan = rooftop_plan()
    plan["tasks"][2]["title"] = "Create Facebook album with Alder Street photos"
    _, errors = check_plan(plan, second_day(remembered(rooftop_plan())))
    assert any(f"already given out as '{ALBUM}'" in error for error in errors)


def test_a_continued_task_keeps_its_age(second_day):
    memory = remembered(rooftop_plan())
    plan = rooftop_plan()
    plan["tasks"][2]["memory_id"] = ALBUM
    accepted, errors = check_plan(plan, second_day(memory))
    assert errors == []
    assert open_since(memory, accepted, TOMORROW) == [str(TODAY)] * 3
    remember_plan(memory, accepted, TOMORROW)
    assert len(memory.items) == 3
    assert memory.find(ALBUM).first_seen == TODAY


def test_an_open_task_can_not_be_dropped_in_silence(second_day):
    plan = rooftop_plan()
    plan["tasks"].pop()
    _, errors = check_plan(plan, second_day(remembered(rooftop_plan())))
    assert len(errors) == 1 and "must be continued or closed" in errors[0]


def test_feedback_can_close_a_task_and_it_stays_closed(second_day):
    memory = remembered(rooftop_plan())
    row = {"date": str(TODAY), "type": "task: new_request", "title": "Alder Street album"}
    for _ in range(2):
        add_correction(memory, {**row, "feedback": "Carla posted it herself"}, TOMORROW)
    (note,) = memory.corrections  # reading the cell twice saved it once

    plan = rooftop_plan()
    plan["tasks"].pop()
    source_ids = [f"memory:{note.id}"]
    plan["closed"] = [{"memory_id": ALBUM, "reason": "Carla posted it", "source_ids": source_ids}]
    accepted, errors = check_plan(plan, second_day(memory))
    assert errors == []
    remember_plan(memory, accepted, TOMORROW)
    assert memory.open_untracked() == []

    # The meeting is still in the last 14 days, so the model will read the promise again.
    _, errors = check_plan(rooftop_plan(), second_day(memory))
    assert errors == ["task 3: this was already closed (Carla posted it). Remove it."]


def test_a_task_that_reaches_the_tracker_keeps_its_age_and_closes_the_note():
    memory = remembered(rooftop_plan())
    plan = rooftop_plan()
    plan["tasks"] = [{**plan["tasks"][2], "task_id": "T-305", "memory_id": ALBUM}]
    remember_plan(memory, Plan.model_validate(plan), TOMORROW)
    assert memory.find(ALBUM).closed_because == "now in the tracker as T-305"
    assert memory.find("T-305").first_seen == TODAY


def test_a_note_that_reached_the_tracker_early_is_sent_back_with_the_way_out(second_day):
    """2027-01-01: Claude removed the task but forgot its note, and the client got no plan."""
    workspace = second_day(remembered(rooftop_plan()))
    row = replace(
        workspace.facts["T-301"].task,
        id="T-305",
        due=TOMORROW + timedelta(days=1),
        last_update=TOMORROW,
    )
    workspace.facts["T-305"] = compute_facts(row, TOMORROW, stuck_after_days=3)
    plan = rooftop_plan()
    album = plan["tasks"].pop()
    early = {**album, "task_id": "T-305", "memory_id": ALBUM, "category": "due_today"}
    errors = check_plan({**plan, "tasks": [*plan["tasks"], early]}, workspace)[1]
    assert len(errors) == 1 and f"close '{ALBUM}', citing task:T-305" in errors[0]

    plan["closed"] = [
        {"memory_id": ALBUM, "reason": "now in the tracker", "source_ids": ["task:T-305"]}
    ]
    assert check_plan(plan, workspace)[1] == []


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda p: p["tasks"][2].update(memory_id="other-clients-note"), "not an open memory item"),
        (lambda p: p["tasks"][0].update(source_ids=["memory:invented"]), "does not exist"),
        (lambda p: p["commitments"].append(commitment(due=str(TODAY))), "make it a task"),
        (lambda p: p["commitments"].append(commitment(what=" ")), "can't be empty"),
        (lambda p: p["commitments"].append(commitment(due="Friday")), "commitments.0.due"),
    ],
)
def test_memory_rules_catch_their_case(second_day, change, message):
    plan = rooftop_plan()
    change(plan)
    assert any(message in error for error in check_plan(plan, second_day(Memory()))[1])


def test_a_promise_waits_until_its_day_and_then_must_be_planned(second_day, workspace):
    plan = make_plan(commitments=[commitment(due=str(TOMORROW))])
    memory = remembered(plan, plan)
    assert [item.text for item in memory.items] == ["Nora Blake: Send the storm season photo guide"]
    promise = memory.items[0].id

    today = workspace()
    today.memory = memory
    for name, arguments in ROOFTOP_READS:
        today.run_tool(name, arguments)
    assert check_plan(rooftop_plan(), today)[1] == []  # not due yet

    _, errors = check_plan(rooftop_plan(), second_day(memory))
    assert len(errors) == 1 and promise in errors[0]


def test_old_notes_expire():
    memory = remembered(rooftop_plan())
    add_correction(memory, {"date": "", "type": "t", "title": "x", "feedback": "y"}, TODAY)
    forget_old(memory, TODAY + timedelta(days=30), 30)
    assert len(memory.items) == 3 and len(memory.corrections) == 1
    forget_old(memory, TODAY + timedelta(days=31), 30)
    assert memory.items == memory.corrections == []


def test_a_tracker_task_that_is_no_longer_late_is_closed():
    memory = remembered(rooftop_plan())
    remember_plan(memory, Plan.model_validate(make_plan()), TOMORROW)
    assert not memory.find("T-301").open
    assert memory.find(ALBUM).open  # only a plan can close this one


def test_ages_are_computed_in_code_and_files_are_private(tmp_path):
    store = LocalMemory(tmp_path / "memory")
    store.save("rooftop-roofing", remembered(rooftop_plan()))
    loaded = store.load("rooftop-roofing")
    assert memory_view(loaded, TODAY + timedelta(days=4))["open"][0]["days_open"] == 4
    assert store.load("someone-else") == Memory()
    assert (tmp_path / "memory/rooftop-roofing.json").stat().st_mode & 0o777 == 0o600
