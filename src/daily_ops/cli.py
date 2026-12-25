"""Commands: auth, seed, doctor, run."""

import argparse
import json
import sys
from dataclasses import replace
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import anthropic

from daily_ops.config import ConfigError, config_dir, load_secrets, load_settings, load_world
from daily_ops.delivery import Delivery
from daily_ops.google_auth import AGENT_SCOPES, AGENT_TOKEN, load_credentials, sign_in
from daily_ops.google_mcp import GoogleError, GoogleMCP
from daily_ops.memory import LocalMemory
from daily_ops.messages import counts, failure_lines
from daily_ops.records import LocalRecords, RunRecord, result_to_dict
from daily_ops.report import render
from daily_ops.run import morning_run, plan_all
from daily_ops.sources import GoogleSources


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="daily-ops")
    commands = parser.add_subparsers(dest="command", required=True)

    auth = commands.add_parser("auth", help="sign in to Google once")
    auth.add_argument("who", choices=["agent", "seeder"])

    seed = commands.add_parser("seed", help="fill the test account with the sample world")
    seed.add_argument("--reset", action="store_true", help="replace an existing sample world")

    doctor = commands.add_parser("doctor", help="check every connection")
    doctor.add_argument(
        "--write-test",
        action="store_true",
        help="also write and clear one Log cell, email the test account and message Telegram",
    )

    run = commands.add_parser("run", help="plan the morning for every client and deliver it")
    run.add_argument("--dry-run", action="store_true", help="print the plan, deliver nothing")
    run.add_argument("--client", help="with --dry-run: one client id, like rooftop-roofing")
    run.add_argument("--model", choices=sorted(load_settings()["models"]))
    run.add_argument(
        "--offline", action="store_true", help="with --dry-run: sample data, scripted model"
    )
    run.add_argument("--save", type=Path, help="with --dry-run: also save the result as JSON")
    run.add_argument(
        "--resend",
        choices=["email", "telegram"],
        help="send this message again today, after checking that it did not arrive",
    )
    return parser


def run_command(args: argparse.Namespace) -> int:
    settings = load_settings()
    today = datetime.now(ZoneInfo(settings["timezone"])).date()
    model = args.model or settings["model"]["default"]
    if args.dry_run:
        if args.resend:
            raise ConfigError("--resend sends a message, so it can't be used with --dry-run")
        return dry_run(args, settings, today, model)
    if args.client or args.offline or args.save:
        raise ConfigError("--client, --offline and --save only work with --dry-run")

    google, spreadsheet_id = connect_google(), load_world()["spreadsheet_id"]
    record, problems = morning_run(
        connect_claude(settings),
        GoogleSources(google, spreadsheet_id, settings),
        Delivery(google, spreadsheet_id, load_secrets()),
        LocalRecords(config_dir() / "runs"),
        memories(),
        today,
        settings,
        model,
        args.resend,
    )
    print(f"Run for {today}: {record.status}. {counts(record)}, ${record.cost_usd:.4f}")
    for line in [*failure_lines(record, {}), *problems]:
        print(line)
    return 0 if record.status == "succeeded" else 1


def dry_run(args: argparse.Namespace, settings: dict, today: date, model: str) -> int:
    if args.offline:
        # Imported here so that normal runs never load the seeder.
        from seeder.offline import OfflineSources, scripted_claude
        from seeder.scenario import build_scenario

        sources = OfflineSources(build_scenario(today), today)
    else:
        sources = GoogleSources(connect_google(), load_world()["spreadsheet_id"], settings)

    tracker = sources.read_tracker()
    if args.client:
        chosen = [client for client in tracker.clients if client.id == args.client]
        if not chosen:
            raise ConfigError(f"No client {args.client!r}. Try: {[c.id for c in tracker.clients]}")
        tracker = replace(tracker, clients=chosen)
    clients = tracker.clients
    claude = scripted_claude([c.id for c in clients]) if args.offline else connect_claude(settings)

    record = RunRecord(today, warnings=tracker.warnings)
    plan_all(
        claude,
        sources,
        tracker,
        today,
        settings,
        model,
        record,
        None if args.offline else memories(),
    )
    print(f"DRY RUN for {today}. Nothing was delivered or saved.\n")
    for client in clients:
        result = record.results[client.id]
        if args.offline:
            result.model = "scripted answers (not Claude)"
        print(render(result, client.name) + "\n")
    for warning in record.warnings:
        print(f"Warning: {warning}")
    if args.save:
        data = [result_to_dict(result) for result in record.results.values()]
        args.save.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps({"date": str(today), "results": data}, indent=2, ensure_ascii=False)
        args.save.write_text(text + "\n", encoding="utf-8")
    return 1 if record.failed_clients() else 0


def memories() -> LocalMemory:
    return LocalMemory(config_dir() / "memory")


def connect_google() -> GoogleMCP:
    return GoogleMCP(load_credentials(AGENT_TOKEN, AGENT_SCOPES, "agent"))


def connect_claude(settings: dict) -> anthropic.Anthropic:
    return anthropic.Anthropic(
        api_key=load_secrets()["ANTHROPIC_API_KEY"],
        timeout=settings["model"]["timeout_seconds"],
        max_retries=settings["model"]["max_retries"],
    )


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "run":
            return run_command(args)
        if args.command == "doctor":
            from daily_ops.doctor import CHECKS, WRITE_CHECKS, run_doctor

            return 0 if run_doctor(CHECKS | WRITE_CHECKS if args.write_test else CHECKS) else 1
        if args.command == "auth" and args.who == "agent":
            print(f"Saved {sign_in(AGENT_TOKEN, AGENT_SCOPES)}")
            return 0

        from seeder.google_writer import SEEDER_SCOPES, SEEDER_TOKEN, seed

        if args.command == "auth":
            print(f"Saved {sign_in(SEEDER_TOKEN, SEEDER_SCOPES)}")
            return 0
        timezone = load_settings()["timezone"]
        seed(datetime.now(ZoneInfo(timezone)).date(), timezone, args.reset)
        return 0
    except (ConfigError, GoogleError, ValueError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
