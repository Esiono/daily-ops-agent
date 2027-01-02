"""The rules for Claude Code while it works on this repository, in .claude/.

They protect the development session. The morning agent doesn't use them.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

FOLDER = Path(__file__).parents[1] / ".claude"
SETTINGS = json.loads((FOLDER / "settings.json").read_text())
HOME = str(Path.home())


def run_hook(script, event, **env):
    text = event if isinstance(event, str) else json.dumps(event)
    command = [sys.executable, str(FOLDER / "hooks" / script)]
    return subprocess.run(
        command, input=text, capture_output=True, text=True, env={**os.environ, **env}
    )


def guard(tool, value):
    key = "command" if tool == "Bash" else "file_path"
    return run_hook("guard.py", {"tool_name": tool, "tool_input": {key: value}})


@pytest.mark.parametrize("tool", ["Read", "Edit", "Write"])
@pytest.mark.parametrize(
    "path",
    [
        "/repo/.env",
        "/repo/.env.local",
        f"{HOME}/.config/daily-ops-agent/secrets.env",
        "~/.config/daily-ops-agent/world.json",
        f"{HOME}/.aws/credentials",
        "/repo/infra/terraform.tfstate",
        "/repo/infra/terraform.tfstate.backup",
        "/repo/docs/../../x/.aws/config",
    ],
)
def test_private_files_are_blocked(tool, path):
    answer = guard(tool, path)
    assert answer.returncode == 2 and "private" in answer.stderr


def test_a_link_to_a_private_file_is_blocked(tmp_path):
    (tmp_path / ".aws").mkdir()
    (tmp_path / "notes.txt").symlink_to(tmp_path / ".aws" / "credentials")
    assert guard("Read", str(tmp_path / "notes.txt")).returncode == 2


@pytest.mark.parametrize(
    "command",
    [
        "cat .env",
        "cat ~/.config/daily-ops-agent/secrets.env",
        "cp $HOME/.aws/credentials /tmp/x",
        "cat ~/.a''ws/credentials",
        "ls ~/.aws",
        "jq . infra/terraform.tfstate",
        "git push --force",
        "git push -f origin main",
        "git push origin main --force-with-lease",
        "git push -uf origin work",
        "git push origin +main",
        "git -C /repo push --force",
        "cd /repo && git push \\\n  --force",
        "echo $(git push -f)",
        "terraform destroy -auto-approve",
        "terraform -chdir=infra destroy --auto-approve",
        "terraform apply -destroy -auto-approve",
    ],
)
def test_dangerous_commands_are_blocked(command):
    answer = guard("Bash", command)
    assert answer.returncode == 2 and answer.stderr.startswith("Blocked")


@pytest.mark.parametrize(
    ("tool", "value"),
    [
        ("Bash", "git push -u origin claude/work"),
        ("Bash", "git commit -m 'Explain push -f' && git push"),
        ("Bash", "uv run pytest -q tests/test_evals.py"),
        ("Bash", "terraform -chdir=infra fmt -check -recursive"),
        ("Bash", "terraform destroy"),  # the ask rule stops this one
        ("Bash", "grep -rn os.environ src"),
        ("Read", "/repo/src/daily_ops/config.py"),
        ("Edit", "/repo/infra/terraform.tfvars.example"),
        ("Write", "/repo/docs/environment.md"),
    ],
)
def test_normal_work_is_allowed(tool, value):
    answer = guard(tool, value)
    assert (answer.returncode, answer.stderr) == (0, "")


@pytest.mark.parametrize(
    "event", ["", "not json", "[]", {"tool_name": "Bash"}, {"tool_name": "Read", "tool_input": {}}]
)
def test_the_guard_blocks_when_it_fails_itself(event):
    answer = run_hook("guard.py", event)
    assert answer.returncode == 2 and "guard" in answer.stderr


def test_every_finished_call_is_logged_without_file_contents(tmp_path):
    written = {"file_path": "/repo/a.py", "content": "private text"}
    events = [
        {"hook_event_name": "PostToolUse", "tool_name": "Write", "tool_input": written},
        {
            "hook_event_name": "PostToolUseFailure",
            "tool_name": "Bash",
            "tool_input": {"command": "uv run pytest"},
            "error": "private text",
        },
        {"hook_event_name": "PostToolUse", "tool_name": "WebSearch", "tool_input": {"q": "x"}},
    ]
    for event in events:
        assert run_hook("log_call.py", event, HOME=str(tmp_path)).returncode == 0
    path = tmp_path / ".claude" / "logs" / "daily-ops-agent.jsonl"
    lines = [json.loads(line) for line in path.read_text().splitlines()]
    assert [(line["tool"], line["target"], line["result"]) for line in lines] == [
        ("Write", "/repo/a.py", "ok"),
        ("Bash", "uv run pytest", "failed"),
        ("WebSearch", "", "ok"),
    ]
    assert all(line["time"] for line in lines) and "private text" not in path.read_text()
    assert path.stat().st_mode & 0o777 == 0o600


def test_the_settings_turn_everything_on():
    assert SETTINGS["permissions"]["ask"] == [
        "Bash(terraform apply:*)",
        "Bash(terraform destroy:*)",
        "Bash(terraform -chdir=*)",
    ]
    denied = set(SETTINGS["permissions"]["deny"])
    for path in [
        ".env",
        ".env.*",
        "~/.config/daily-ops-agent/**",
        "~/.aws/**",
        "*.tfstate",
        "*.tfstate.*",
        "~/code/**/*.tfstate*",  # the real state is in another worktree
    ]:
        assert f"Read({path})" in denied  # also blocks Edit and Write, by Claude Code's docs
    (before,) = SETTINGS["hooks"]["PreToolUse"]
    assert before["matcher"] == "Bash|Read|Edit|Write"
    (hook,) = before["hooks"]
    assert hook["onFailure"] == "block"  # also when Python is missing or the hook is too slow
    hooks = [hook]
    for event in ("PostToolUse", "PostToolUseFailure"):
        ((entry,),) = [SETTINGS["hooks"][event]]
        assert entry["matcher"] == "*"
        hooks += entry["hooks"]
    for hook in hooks:
        script = hook["args"][0].removeprefix("${CLAUDE_PROJECT_DIR}/.claude/")
        assert (FOLDER / script).is_file()
    sandbox = SETTINGS["sandbox"]
    assert sandbox["enabled"] and sandbox["failIfUnavailable"]
    assert sandbox["allowUnsandboxedCommands"] is False and "excludedCommands" not in sandbox
