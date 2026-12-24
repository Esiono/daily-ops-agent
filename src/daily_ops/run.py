"""The morning run: every client, then delivery, then the Log."""

import time
from collections.abc import Callable
from datetime import date
from decimal import Decimal

from daily_ops.agent import ClientResult, plan_client
from daily_ops.config import ConfigError
from daily_ops.costs import RunBudget
from daily_ops.delivery import Delivery, deliver
from daily_ops.google_mcp import GoogleError
from daily_ops.records import LocalRecords, RunRecord
from daily_ops.sources import Sources
from daily_ops.tools import ClientWorkspace
from daily_ops.tracker import Client, Tracker


def run_client(
    claude, client: Client, tracker: Tracker, sources, today, settings, budget, model
) -> ClientResult:
    """Plan one client. Whatever goes wrong with it, the other clients still get theirs."""
    try:
        workspace = ClientWorkspace(client, tracker, sources, today, settings)
        return plan_client(claude, workspace, settings, budget, model)
    except ConfigError:
        raise  # a rejected key or sign-in would fail every client the same way
    except Exception as error:  # a bug or odd data in one client must not cost the other four
        model_id = settings["models"][model]["id"]
        return ClientResult(client.id, model_id, reason=f"{type(error).__name__}: {error}")


def plan_all(
    claude,
    sources: Sources,
    tracker: Tracker,
    today: date,
    settings: dict,
    model: str,
    record: RunRecord,
    save: Callable[[], None] = lambda: None,
) -> None:
    """Fill the record. Clients already planned today are kept, so a re-run doesn't pay twice."""
    budget = RunBudget(Decimal(settings["limits"]["usd_per_run"]))  # new for each attempt
    for client in tracker.clients:
        earlier = record.results.get(client.id)
        if earlier and earlier.status == "ok":
            continue
        result = run_client(claude, client, tracker, sources, today, settings, budget, model)
        if earlier:
            result.cost_usd += earlier.cost_usd  # the failed attempt was paid for too
        record.results[client.id] = result
        save()


def morning_run(
    claude,
    sources: Sources,
    delivery: Delivery,
    records: LocalRecords,
    today: date,
    settings: dict,
    model: str,
    resend: str | None = None,
) -> tuple[RunRecord, list[str]]:
    """Run, or finish, today's run. Returns the record and any problems."""
    with records.lock():
        record = records.load(today)
        if resend:
            record.deliveries.pop(resend, None)
        elif record.status == "succeeded":
            return record, []
        started = time.monotonic()

        def save() -> None:
            records.save(record)

        record.status = "running"
        save()
        try:
            same_day = "sheet" in record.deliveries  # today's plan was already written once
            for entry in delivery.read_feedback(same_day):
                if entry not in record.feedback:
                    record.feedback.append(entry)
            save()
            tracker = sources.read_tracker()
            if not tracker.clients:
                raise ConfigError("The Clients tab is empty, so there is nothing to run.")
            record.warnings = tracker.warnings
            plan_all(claude, sources, tracker, today, settings, model, record, save)
            names = {client.id: client.name for client in tracker.clients}
            problems = deliver(record, names, delivery, save)
        except BaseException:
            record.status = "failed"
            save()
            raise

        record.seconds += round(time.monotonic() - started, 1)
        complete = not problems and not record.failed_clients()
        record.status = "succeeded" if complete else "partial"
        save()
        try:
            delivery.write_log(record)
        except GoogleError as error:
            problems.append(f"The Log row was not written: {error}")
        return record, problems
