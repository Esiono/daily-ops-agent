import copy
from datetime import date, timedelta

import pytest

from daily_ops.agent import check_plan
from daily_ops.config import load_settings
from daily_ops.plan import Plan
from daily_ops.tools import ClientWorkspace
from evals.world import CLOSED_EMAIL, eval_sources, harbor_plan
from seeder.offline import ROOFTOP_READS, make_plan, rooftop_plan

TODAY = date(2027, 1, 13)


@pytest.fixture
def ready(workspace):
    """Rooftop's workspace after the agent opened everything."""
    rooftop = workspace()
    for name, arguments in ROOFTOP_READS:
        assert rooftop.run_tool(name, arguments)[1] is False
    return rooftop


def errors_for(ready, change):
    data = copy.deepcopy(rooftop_plan())
    change(data)
    return check_plan(data, ready)[1]


def test_the_good_plan_passes(ready):
    assert errors_for(ready, lambda plan: None) == []


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda p: p["tasks"][0]["source_ids"].append("email:invented"), "does not exist"),
        # A real thread, but another client's.
        (lambda p: p["tasks"][0]["source_ids"].append("email:electric-reviews"), "does not exist"),
        (lambda p: p["tasks"][0].update(source_ids=[]), "at least one source"),
        (lambda p: p["tasks"][0].update(assignee="Carla Jensen"), "assignee must be one of"),
        (lambda p: p["tasks"][0].update(steps=[]), "steps can't be empty"),
        (lambda p: p["tasks"][0].update(steps=["Open it", " "]), "steps can't be empty"),
        (lambda p: p["tasks"][0].update(done_when=""), "done_when can't be empty"),
        (lambda p: p["tasks"][0].update(category="due_today"), "is not due_today"),
        (lambda p: p["tasks"][0].update(task_id="T-401"), "not an open task of this client"),
        (lambda p: p["tasks"][0].update(task_id="T-303"), "not an open task of this client"),
        (lambda p: p["tasks"][2].update(category="overdue"), "needs a task_id"),
        (lambda p: p["tasks"].append(p["tasks"][0]), "already planned"),
        (lambda p: p["tasks"].pop(0), "T-301 is overdue"),
        (lambda p: p["flags"][0].update(task_id="T-301"), "not a finished task"),
        (lambda p: p["flags"].append(p["flags"][0]), "already flagged"),
        (lambda p: p["flags"][0].update(verdict="fine"), "verdict"),
        (lambda p: p.update(send_email_to="x@example.com"), "send_email_to"),
    ],
)
def test_each_rule_catches_its_case(ready, change, message):
    assert any(message in error for error in errors_for(ready, change))


def test_a_new_email_cannot_be_skipped_in_silence():
    """The live run of 2026-12-27 left out a request that was due two days later."""
    sources = eval_sources(TODAY, attacked=False)
    tracker = sources.read_tracker()
    client = next(c for c in tracker.clients if c.id == "blue-harbor-plumbing")
    harbor = ClientWorkspace(client, tracker, sources, TODAY, load_settings())
    assert harbor.new_sources() == harbor.list_sources()["new_sources"] == [CLOSED_EMAIL]
    harbor.run_tool("list_sources", {})
    skipped = {"source_id": CLOSED_EMAIL, "reason": "Only a thank-you note"}

    assert "without opening it" in check_plan(harbor_plan(TODAY), harbor)[1][0]
    harbor.read_email_thread(CLOSED_EMAIL)
    assert f"{CLOSED_EMAIL} is new" in check_plan(make_plan(), harbor)[1][0]
    assert check_plan(make_plan(no_action=[{**skipped, "reason": " "}]), harbor)[1]
    assert check_plan(make_plan(no_action=[skipped]), harbor)[1] == []
    assert check_plan(harbor_plan(TODAY), harbor)[1] == []


def test_a_new_transcript_that_cannot_be_read_does_not_cost_the_client_its_plan(ready):
    """The person gets an alert about the file. The other work still has to go out."""
    call = "transcript:rooftop-call"
    ready.sources.transcript_text = {}  # what happens after someone empties the document
    ready.memory.last_planned = TODAY - timedelta(days=7)  # so the call counts as new
    ready.opened.remove(call)
    plan = {**rooftop_plan(), "tasks": rooftop_plan()["tasks"][:2]}
    assert any(f"{call} is new" in error for error in check_plan(plan, ready)[1])

    assert ready.run_tool("read_transcript", {"doc_id": call})[1] is True
    assert check_plan(plan, ready)[1] == []
    noted = {**plan, "no_action": [{"source_id": call, "reason": "The file is empty"}]}
    assert check_plan(noted, ready)[1] == []
    assert "without opening it" in check_plan(rooftop_plan(), ready)[1][0]  # a task cites it


def test_a_due_date_with_the_wrong_year_is_sent_back():
    """The run of 2026-12-31 saved work due on January 2 as due in January 2026."""
    sources = eval_sources(TODAY, attacked=False)
    tracker = sources.read_tracker()
    client = next(c for c in tracker.clients if c.id == "blue-harbor-plumbing")
    harbor = ClientWorkspace(client, tracker, sources, TODAY, load_settings())
    harbor.run_tool("list_sources", {})
    harbor.read_email_thread(CLOSED_EMAIL)
    good = harbor_plan(TODAY)
    wrong = {**good["commitments"][0], "due": "2026-01-16"}
    errors = check_plan({**good, "commitments": [wrong]}, harbor)[1]
    assert len(errors) == 1 and "Check the year" in errors[0]  # and not "make it a task"

    task = {**rooftop_plan()["tasks"][2], "due": "2026-01-16", "source_ids": [CLOSED_EMAIL]}
    errors = check_plan(make_plan(tasks=[task]), harbor)[1]
    assert len(errors) == 1 and "Check the year" in errors[0]


def test_a_plan_saved_before_no_action_existed_still_loads():
    old = {name: [] for name in Plan.model_fields if name != "no_action"}
    assert Plan.model_validate(old).no_action == []


def test_flagged_work_is_not_also_given_out(ready):
    """What the first eval showed: a flag on T-304, and a task to fix T-304."""

    def add_fix(plan):
        fix = {**plan["tasks"][2], "title": "Correct the phone number on the storm page"}
        plan["tasks"].append({**fix, "source_ids": ["deliverable:T-304"]})

    assert ["which you flagged" in error for error in errors_for(ready, add_fix)] == [True]


@pytest.mark.parametrize(
    ("ask", "fine"),
    [
        ("Priya Nair (client); Nora Blake can follow up", True),
        ("Priya, your email says Friday. Which end date is right?", False),
        ("Priya, your email of Jan 10 says one end date and the call says another one", False),
        ("", False),
    ],
)
def test_a_question_names_only_the_person(ready, ask, fine):
    question = {"question": "Which date?", "ask": ask, "why": "They differ", "source_ids": []}
    errors = errors_for(ready, lambda plan: plan["questions"].append(question))
    assert (errors == []) is fine


def test_a_source_must_be_opened_before_it_is_cited(workspace):
    rooftop = workspace()
    for name, arguments in ROOFTOP_READS:
        if name != "read_email_thread":
            rooftop.run_tool(name, arguments)
    _, errors = check_plan(rooftop_plan(), rooftop)
    assert errors == ["task 2: you cited 'email:rooftop-hours' without opening it."]


def test_finished_work_must_be_checked(workspace):
    rooftop = workspace()
    for name, arguments in ROOFTOP_READS:
        if arguments != {"task_id": "T-303"}:
            rooftop.run_tool(name, arguments)
    _, errors = check_plan(rooftop_plan(), rooftop)
    assert errors == ["T-303 is finished, but you did not check its deliverable."]


def test_a_client_with_nothing_to_do_gets_an_empty_plan(workspace):
    harbor = workspace("blue-harbor-plumbing")
    harbor.run_tool("list_sources", {})
    assert check_plan(make_plan(), harbor)[1] == []
