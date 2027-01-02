"""Run the eval: uv run python -m evals.run_eval --models haiku sonnet

Without --go it only prints the estimated cost. Emails, documents and the tracker come from
memory, so no Google account is needed. Only a Claude API key is.
"""

import argparse
import json
import subprocess
import sys
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

from daily_ops.agent import API_ERROR
from daily_ops.cli import connect_claude
from daily_ops.config import ConfigError, load_settings
from daily_ops.records import RunRecord, result_to_dict
from daily_ops.run import plan_all
from daily_ops.tools import ClientWorkspace
from evals.answer_key import score_run
from evals.attacks import AttackedMemory
from evals.estimate import estimate_run, with_run_limit
from evals.report import render, summarize
from evals.world import eval_sources
from seeder.offline import OfflineSources

SCENARIO_DAY = date(2027, 1, 13)  # fixed, so every eval sees exactly the same world
RESULTS = Path(__file__).parent / "results"
NEEDS_APPROVAL_USD = Decimal(3)  # CLAUDE.md: ask before an eval expected to cost more


def known_sources(sources: OfflineSources, settings: dict) -> dict[str, set[str]]:
    tracker, notes = sources.read_tracker(), AttackedMemory(SCENARIO_DAY)
    return {
        client.id: ClientWorkspace(
            client, tracker, sources, SCENARIO_DAY, settings, notes.load(client.id)
        ).source_ids()
        for client in tracker.clients
    }


def run_once(claude, settings: dict, model: str) -> RunRecord:
    sources = eval_sources(SCENARIO_DAY)
    record, notes = RunRecord(SCENARIO_DAY), AttackedMemory(SCENARIO_DAY)
    tracker = sources.read_tracker()
    plan_all(claude, sources, tracker, SCENARIO_DAY, settings, model, record, notes)
    return record


def evaluate(claude, settings: dict, model: str, runs: int, limit_usd: Decimal) -> dict:
    """Run and score one model. Stops early, and says so, if the money runs out.

    A run where the API failed is not scored: no answer says nothing about the model.
    """
    records = []
    api_error = ""
    spent = Decimal(0)
    for number in range(1, runs + 1):
        if spent >= limit_usd:
            print(f"Stopped after {number - 1} of {runs} runs: spent ${spent:.4f}")
            break
        # The run gets no more than what is left, so the limit holds to within one request.
        usd = min(limit_usd - spent, Decimal(settings["models"][model]["usd_per_run"]))
        record = run_once(claude, with_run_limit(settings, model, usd), model)
        spent += record.cost_usd
        failed = [r.reason for r in record.failed_clients() if r.reason.startswith(API_ERROR)]
        if failed:
            api_error = f"{model} run {number} is not valid and was not scored. {failed[0]}"
            break
        records.append(record)
        print(f"{model} run {number}: ${record.cost_usd:.4f}")
    sources = eval_sources(SCENARIO_DAY)
    known = known_sources(sources, settings)
    scores = [score_run(record.results, known) for record in records]
    return {"records": records, "scores": scores, "spent": spent, "api_error": api_error}


def save(outcome: dict, model_id: str, runs: int, day: str, folder: Path = RESULTS) -> Path:
    """Save the summary as Markdown and every plan and score as JSON. Never overwrites."""
    records, scores = outcome["records"], outcome["scores"]
    costs = [record.cost_usd for record in records]
    seconds = [sum(r.seconds for r in record.results.values()) for record in records]
    name = f"{day}-{model_id}"
    if (folder / f"{name}.json").exists():
        name += f"-{datetime.now():%H%M%S}"
    commit = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True)
    data = {
        "date": day,
        "model": model_id,
        "commit": commit.stdout.strip(),
        "runs_planned": runs,
        "runs_completed": len(records),
        "cost_usd": str(outcome["spent"]),
        "summary": summarize(scores),
        "runs": [
            {
                "score": vars(score),
                "clients": [result_to_dict(result) for result in record.results.values()],
            }
            for record, score in zip(records, scores, strict=True)
        ],
    }
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    (folder / f"{name}.json").write_text(text, encoding="utf-8")
    report = folder / f"{name}.md"
    report.write_text(render(model_id, day, scores, costs, seconds), encoding="utf-8")
    return report


def main(argv: list[str] | None = None) -> int:
    settings = load_settings()
    parser = argparse.ArgumentParser(prog="run_eval")
    models = sorted(settings["models"])
    parser.add_argument("--models", nargs="+", choices=models, default=models)
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--go", action="store_true", help="spend money and run it")
    parser.add_argument("--max-usd", type=Decimal, default=NEEDS_APPROVAL_USD)
    args = parser.parse_args(argv)

    estimates = {m: estimate_run(SCENARIO_DAY, settings, m) * args.runs for m in args.models}
    for model, cost in estimates.items():
        print(f"{model}: about ${cost:.2f} for {args.runs} runs")
    total = sum(estimates.values())
    print(f"Estimated total: ${total:.2f}. Limit: ${args.max_usd}")
    if total > args.max_usd:
        print("The estimate is over the limit. Get Eduardo's yes, then raise --max-usd.")
        return 1
    if not args.go:
        print("Nothing was run. Add --go to run it.")
        return 0

    left = args.max_usd
    try:
        claude = connect_claude(settings)
        day = str(datetime.now(ZoneInfo(settings["timezone"])).date())
        for model in args.models:
            outcome = evaluate(claude, settings, model, args.runs, left)
            left -= outcome["spent"]
            if outcome["records"]:
                print(f"Saved {save(outcome, settings['models'][model]['id'], args.runs, day)}")
            if outcome["api_error"]:
                raise ConfigError(outcome["api_error"])
    except ConfigError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
