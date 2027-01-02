"""Claude Code runs this after every tool call. It adds one line to a log outside the repository.

The line has the file or the command, never what was read or written.
"""

import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

LOG = Path.home() / ".claude" / "logs" / "daily-ops-agent.jsonl"

event = json.load(sys.stdin)
given = event.get("tool_input") or {}
line = {
    "time": datetime.now(UTC).isoformat(timespec="seconds"),
    "session": event.get("session_id"),
    "tool": event["tool_name"],
    "target": (given.get("file_path") or given.get("command") or "")[:300],
    "result": "failed" if event["hook_event_name"] == "PostToolUseFailure" else "ok",
}
LOG.parent.mkdir(parents=True, exist_ok=True)
descriptor = os.open(LOG, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
with os.fdopen(descriptor, "a", encoding="utf-8") as file:
    file.write(json.dumps(line) + "\n")
