"""Claude Code runs this before every Bash, Read, Edit and Write call. Exit code 2 blocks the call.

It reads the words of a command, so it stops mistakes and simple attempts. A script that opens a
private file by itself gets past it, and the sandbox in settings.json is what stops that.
"""

import json
import os
import re
import sys

PRIVATE = re.compile(
    r"(?<!\w)(secrets)?\.env(?![\w-])"
    r"|\.config/daily-ops-agent(?![\w-])"
    r"|(?<!\w)\.aws(?![\w-])"
    r"|\.tfstate"
)


def is_force_push(command: str) -> bool:
    for part in re.split(r"[;&|\n]", command):
        words = part.split()
        if "git" not in words:
            continue
        words = words[words.index("git") + 1 :]
        while words and words[0].startswith("-"):  # git -C folder push
            words = words[2:] if words[0] in ("-C", "-c") else words[1:]
        if words[:1] != ["push"]:
            continue
        for word in words[1:]:
            if word.startswith(("--force", "+")) or re.fullmatch(r"-[a-zA-Z]*f[a-zA-Z]*", word):
                return True
    return False


def problem(tool: str, tool_input: dict) -> str | None:
    """Why this call is not allowed, or None."""
    if tool != "Bash":
        path = os.path.expanduser(tool_input["file_path"])
        if PRIVATE.search(path) or PRIVATE.search(os.path.realpath(path)):
            return "this file is private (secrets, AWS sign-in or Terraform state)"
        return None
    command = tool_input["command"].replace("\\\n", " ")
    command = re.sub(r"[\"'\\]", "", command)  # .a''ws is still .aws
    command = re.sub(r"[(){}`]", " ", command)
    if PRIVATE.search(command):
        return "the command names a private file (secrets, AWS sign-in or Terraform state)"
    if is_force_push(command):
        return "a force push can erase commits"
    if "terraform" in command and "destroy" in command and "auto-approve" in command:
        return "terraform destroy needs a person to read the plan and type yes"
    return None


if __name__ == "__main__":
    try:
        event = json.load(sys.stdin)
        reason = problem(event["tool_name"], event["tool_input"])
    except Exception as error:
        reason = f"the guard itself failed ({type(error).__name__}), so nothing is allowed"
    if reason:
        print(f"Blocked by .claude/hooks/guard.py: {reason}. Ask Eduardo.", file=sys.stderr)
        sys.exit(2)
