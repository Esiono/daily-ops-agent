"""A line for every Google call the agent makes or is refused.

On AWS the line goes to CloudWatch, where the function may add lines but not change or delete
them. On a person's computer it goes to ~/.config/daily-ops-agent/audit.log. Claude's tools can't
reach either one.
"""

import json
import os
from datetime import UTC, datetime

from daily_ops.config import config_dir

# The only arguments that are logged: ids and cell ranges. Searches, recipients, subjects, email
# bodies and cell values are left out.
TARGETS = ("threadId", "fileId", "range", "ranges")


def target(arguments: dict) -> str:
    return ", ".join(f"{name}={arguments[name]}" for name in TARGETS if name in arguments)


def write(tool: str, target: str, result: str) -> None:
    time = datetime.now(UTC).isoformat(timespec="seconds")
    line = json.dumps({"time": time, "tool": tool, "target": target, "result": result})
    if "AWS_LAMBDA_FUNCTION_NAME" in os.environ:
        print(line)  # Lambda sends what it prints to CloudWatch
        return
    path = config_dir() / "audit.log"
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    with os.fdopen(descriptor, "a", encoding="utf-8") as file:
        file.write(line + "\n")
