"""One run record per day: what each client got, and what was already delivered.

This is what makes a second run on the same day safe. The record is a JSON file for now;
M4 stores the same data in DynamoDB.
"""

import fcntl
import json
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path

from daily_ops.agent import ClientResult
from daily_ops.config import ConfigError, write_private
from daily_ops.plan import Plan


@dataclass
class RunRecord:
    day: date
    status: str = "running"  # then "succeeded", "partial" or "failed"
    results: dict[str, ClientResult] = field(default_factory=dict)
    # Channel -> "sending", "sent" or "failed". "sending" is saved before the send, so finding it
    # later means nobody knows whether the message went out.
    deliveries: dict[str, str] = field(default_factory=dict)
    feedback: list[dict] = field(default_factory=list)  # copied from Today before overwriting it
    remembered: list[str] = field(default_factory=list)  # clients whose memory has this plan
    warnings: list[str] = field(default_factory=list)
    seconds: float = 0

    @property
    def cost_usd(self) -> Decimal:
        return sum((r.cost_usd for r in self.results.values()), Decimal(0))

    def failed_clients(self) -> list[ClientResult]:
        return [r for r in self.results.values() if r.status != "ok"]


def result_to_dict(result: ClientResult) -> dict:
    plan = result.plan.model_dump(mode="json") if result.plan else None
    return {**vars(result), "cost_usd": str(result.cost_usd), "plan": plan}


def result_from_dict(data: dict) -> ClientResult:
    plan = Plan.model_validate(data["plan"]) if data["plan"] else None
    return ClientResult(**{**data, "cost_usd": Decimal(data["cost_usd"]), "plan": plan})


class LocalRecords:
    def __init__(self, folder: Path):
        self.folder = folder

    def load(self, day: date) -> RunRecord:
        """Today's record, or a new one."""
        path = self.folder / f"{day}.json"
        if not path.exists():
            return RunRecord(day)
        data = json.loads(path.read_text(encoding="utf-8"))
        results = {key: result_from_dict(value) for key, value in data["results"].items()}
        return RunRecord(**{**data, "day": day, "results": results})

    def save(self, record: RunRecord) -> None:
        """Write a new file, then swap it in, so a crash never leaves half a record."""
        results = {key: result_to_dict(value) for key, value in record.results.items()}
        data = {**vars(record), "day": record.day.isoformat(), "results": results}
        new = self.folder / f"{record.day}.json.new"
        write_private(new, json.dumps(data, indent=2, ensure_ascii=False) + "\n")
        new.replace(self.folder / f"{record.day}.json")

    @contextmanager
    def lock(self):
        """Only one run at a time. The system releases the lock even if the run crashes."""
        write_private(self.folder / "lock", "")
        with open(self.folder / "lock") as file:
            try:
                fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ConfigError("Another run is in progress. Wait for it to finish.") from None
            yield
