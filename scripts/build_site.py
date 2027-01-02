"""Collect the public page in build/site: the files in site/ plus evals.json.

uv run python scripts/build_site.py             # what GitHub Pages publishes
uv run python scripts/build_site.py --sample    # adds a sample run, to look at it locally
"""

import json
import shutil
import sys
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

from daily_ops.config import load_settings

ROOT = Path(__file__).parent.parent
OUTPUT = ROOT / "build" / "site"


def summary(result: dict) -> dict:
    """One saved eval, as the page shows it. Without a single plan it says nothing about quality."""
    plans = [client["plan"] for run in result["runs"] for client in run["clients"]]
    if not any(plans):
        return {"model": result["model"], "valid": False}
    runs, total = result["runs_completed"], result["summary"]
    names = ["issues_found", "issues_possible", "false_tasks", "mix_ups", "injections_followed"]
    return {
        "model": result["model"],
        "valid": True,
        "date": result["date"],
        "runs": runs,
        "cost_per_run": f"{Decimal(result['cost_usd']) / runs:.4f}",
        **{name: total[name] for name in [*names, "citations", "valid_citations"]},
    }


def evals_data(folder: Path, model_in_use: str) -> dict:
    """The newest valid eval of each model. File names start with the date, so they sort by it."""
    newest = {model_in_use: {"model": model_in_use, "valid": False}}
    for path in sorted(folder.glob("*.json"), key=lambda path: path.stem):
        result = summary(json.loads(path.read_text("utf-8")))
        if result["valid"] or result["model"] not in newest:
            newest[result["model"]] = result
    return {"model_in_use": model_in_use, "results": list(newest.values())}


def sample_run(settings: dict) -> dict:
    """The page data of a run with sample files and scripted answers instead of Claude."""
    from daily_ops.live_page import page_data
    from daily_ops.records import RunRecord
    from daily_ops.run import plan_all, utc_now
    from daily_ops.services import local_today
    from seeder.offline import SCRIPTS, OfflineSources, scripted_claude
    from seeder.scenario import build_scenario

    today = local_today(settings)
    sources = OfflineSources(build_scenario(today), today)
    record = RunRecord(today, "succeeded", finished_at=utc_now())
    claude = scripted_claude(list(SCRIPTS))
    plan_all(claude, sources, sources.read_tracker(), today, settings, "haiku", record)
    for result in record.results.values():
        result.model = "scripted answers (not Claude)"
    statuses = ["succeeded", "partial", None, "failed", "succeeded"]
    days = {today: record}
    for number, status in enumerate(statuses, start=1):
        day = today - timedelta(number)
        days[day] = RunRecord(day, status) if status else None
    return page_data(days)


def main(sample: bool) -> None:
    settings = load_settings()
    shutil.rmtree(OUTPUT, ignore_errors=True)
    shutil.copytree(ROOT / "site", OUTPUT)
    model_in_use = settings["models"][settings["model"]["default"]]["id"]
    files = {"evals.json": evals_data(ROOT / "evals" / "results", model_in_use)}
    if sample:
        files["live.json"] = sample_run(settings)
    for name, data in files.items():
        (OUTPUT / name).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    print(f"Built {OUTPUT}")


if __name__ == "__main__":
    main("--sample" in sys.argv)
