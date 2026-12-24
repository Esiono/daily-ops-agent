"""Commands: auth, seed, doctor, run."""

import argparse
import json
import sys
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import anthropic

from daily_ops.agent import ClientResult, plan_client
from daily_ops.config import ConfigError, load_secrets, load_settings, load_world
from daily_ops.costs import RunBudget
from daily_ops.google_auth import AGENT_SCOPES, AGENT_TOKEN, load_credentials, sign_in
from daily_ops.google_mcp import GoogleError, GoogleMCP
from daily_ops.report import render
from daily_ops.sources import GoogleSources
from daily_ops.tools import ClientWorkspace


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

    run = commands.add_parser("run", help="plan the morning")
    run.add_argument("--dry-run", action="store_true", help="print the plan, deliver nothing")
    run.add_argument("--client", required=True, help="a client id, like rooftop-roofing")
    run.add_argument("--model", choices=sorted(load_settings()["models"]))
    run.add_argument("--offline", action="store_true", help="sample data and a scripted model")
    run.add_argument("--save", type=Path, help="also save the full result as JSON")
    return parser


def run_command(args: argparse.Namespace) -> int:
    if not args.dry_run:
        raise ConfigError("Delivery is not built yet (M2). Add --dry-run.")
    settings = load_settings()
    today = datetime.now(ZoneInfo(settings["timezone"])).date()
    model = args.model or settings["model"]["default"]

    if args.offline:
        # Imported here so that normal runs never load the seeder.
        from seeder.offline import OfflineSources, scripted_claude
        from seeder.scenario import build_scenario

        sources = OfflineSources(build_scenario(today), today)
        claude = scripted_claude(args.client)
    else:
        google = GoogleMCP(load_credentials(AGENT_TOKEN, AGENT_SCOPES, "agent"))
        sources = GoogleSources(google, load_world()["spreadsheet_id"], settings)
        claude = anthropic.Anthropic(
            api_key=load_secrets()["ANTHROPIC_API_KEY"],
            timeout=settings["model"]["timeout_seconds"],
            max_retries=settings["model"]["max_retries"],
        )

    tracker = sources.read_tracker()
    client = next((c for c in tracker.clients if c.id == args.client), None)
    if client is None:
        raise ConfigError(f"No client {args.client!r}. Try: {[c.id for c in tracker.clients]}")
    workspace = ClientWorkspace(client, tracker, sources, today, settings)
    budget = RunBudget(Decimal(settings["limits"]["usd_per_run"]))
    result = plan_client(claude, workspace, settings, budget, model)
    if args.offline:
        result.model = "scripted answers (not Claude)"
    result.warnings = tracker.warnings + result.warnings

    print(f"DRY RUN for {today}. Nothing was delivered or saved.\n")
    print(render(result, client.name))
    if args.save:
        save_result(args.save, result, today)
    return 0 if result.status == "ok" else 1


def save_result(path: Path, result: ClientResult, today: date) -> None:
    data = {
        **vars(result),
        "date": today.isoformat(),
        "cost_usd": str(result.cost_usd),
        "plan": result.plan.model_dump() if result.plan else None,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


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
