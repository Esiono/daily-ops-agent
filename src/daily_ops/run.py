"""The morning run: every client, then delivery, then the Log."""

import time
from collections.abc import Callable
from datetime import UTC, date, datetime
from decimal import Decimal

from daily_ops.agent import ClientResult, plan_client
from daily_ops.config import ConfigError
from daily_ops.costs import RunBudget
from daily_ops.delivery import Delivery, deliver
from daily_ops.google_mcp import GoogleError
from daily_ops.memory import LocalMemory, add_correction, forget_old, remember_plan
from daily_ops.records import LocalRecords, RunRecord
from daily_ops.sources import Sources
from daily_ops.tools import ClientWorkspace
from daily_ops.tracker import Client, Tracker


def run_client(
    claude, client: Client, tracker: Tracker, sources, today, settings, budget, model, memories
) -> ClientResult:
    """Plan one client. Whatever goes wrong with it, the other clients still get theirs."""
    try:
        memory = memories.load(client.id) if memories else None
        workspace = ClientWorkspace(client, tracker, sources, today, settings, memory)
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
    memories: LocalMemory | None = None,
    save: Callable[[], None] = lambda: None,
) -> None:
    """Fill the record. Clients already planned today are kept, so a re-run doesn't pay twice."""
    budget = RunBudget(Decimal(settings["models"][model]["usd_per_run"]))  # new for each attempt
    for client in tracker.clients:
        earlier = record.results.get(client.id)
        if earlier and earlier.status == "ok":
            continue
        result = run_client(
            claude, client, tracker, sources, today, settings, budget, model, memories
        )
        if earlier:
            result.cost_usd += earlier.cost_usd  # the failed attempt was paid for too
        record.results[client.id] = result
        save()


def save_feedback(
    record: RunRecord, names: dict[str, str], memories: LocalMemory, today: date
) -> list[str]:
    """Put each Feedback cell in its client's memory. Returns the ones that match no client."""
    ids = {name: client_id for client_id, name in names.items()}
    unmatched = []
    for entry in record.feedback:
        client_id = ids.get(entry["client"])
        if client_id is None:
            unmatched.append(f"Feedback for unknown client {entry['client']!r} was not used")
            continue
        memory = memories.load(client_id)
        add_correction(memory, entry, today)
        memories.save(client_id, memory)
    return unmatched


def save_memory(record: RunRecord, memories: LocalMemory, memory_days: int) -> None:
    """Remember each accepted plan once. Clients that failed keep their old notes."""
    for client_id, result in record.results.items():
        if result.plan is None or client_id in record.remembered:
            continue
        memory = memories.load(client_id)
        remember_plan(memory, result.plan, record.day)
        forget_old(memory, record.day, memory_days)
        memories.save(client_id, memory)
        record.remembered.append(client_id)


def utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def morning_run(
    claude,
    sources: Sources,
    delivery: Delivery,
    records: LocalRecords,
    memories: LocalMemory,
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
            names = {client.id: client.name for client in tracker.clients}
            # Before planning, so what people wrote yesterday already counts this morning.
            record.warnings += save_feedback(record, names, memories, today)
            plan_all(claude, sources, tracker, today, settings, model, record, memories, save)
            problems = deliver(record, names, delivery, save)
            save_memory(record, memories, settings["memory_days"])
        except BaseException:
            record.status = "failed"
            record.finished_at = utc_now()
            save()
            raise

        record.seconds += round(time.monotonic() - started, 1)
        complete = not problems and not record.failed_clients()
        record.status = "succeeded" if complete else "partial"
        record.finished_at = utc_now()
        save()
        try:
            delivery.write_log(record)
        except GoogleError as error:
            problems.append(f"The Log row was not written: {error}")
        return record, problems
