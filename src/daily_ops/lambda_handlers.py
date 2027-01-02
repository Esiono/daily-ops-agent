"""What AWS starts: the 7:00 run and the 7:30 check.

An error that leaves a handler makes Lambda count a failure, and a CloudWatch alarm then sends an
email. That covers the case where Telegram itself is down or its token can't be read.
"""

import os
from datetime import date
from urllib.parse import quote

from daily_ops import live_page, telegram
from daily_ops.config import load_secrets, load_settings
from daily_ops.messages import counts, failure_lines
from daily_ops.records import RunInProgress, RunRecord
from daily_ops.services import local_today, record_store, run_today


def run_handler(event, context) -> str:
    settings = load_settings()
    today = local_today(settings)
    try:
        record, problems = run_today(settings, settings["model"]["default"])
    except RunInProgress as error:  # AWS can start the same schedule twice; the first one goes on
        print(error)
        return "in progress"
    except Exception as error:
        text = f"The run stopped. {type(error).__name__}: {error}"
        send_alert(today, [text, *publish_page(today)], log_link(context))
        raise
    lines = [*failure_lines(record, {}), *problems, *unread_sources(record)]
    lines += publish_page(today)
    print(f"Run for {today}: {record.status}. {counts(record)}, ${record.cost_usd:.4f}")
    for line in lines:
        print(line)
    if lines:
        send_alert(today, [f"The run ended as {record.status}.", *lines], log_link(context))
    return record.status


def publish_page(today: date) -> list[str]:
    """Update the public page, after delivery. A problem here only adds a line to the alert."""
    try:
        live_page.publish(record_store(), today)
        return []
    except Exception as error:
        return [f"The live page was not updated. {type(error).__name__}: {error}"]


def check_handler(event, context) -> str:
    """Runs on its own schedule, because a run that never started can't report itself."""
    today = local_today(load_settings())
    status = record_store().saved_status(today)
    print(f"Run for {today}: {status}")
    if status != "succeeded":
        send_alert(today, [CHECK_MESSAGES[status]], log_link(context))
    return status


CHECK_MESSAGES = {
    # A run that can't sign in to Google stops before it saves anything, so it looks the same.
    "missing": "Today's run left no record. If an earlier alert says why, start there. If not, it "
    "never started: check that its schedule is enabled in AWS.",
    "running": "Today's run has not finished. It is still working, or AWS stopped it.",
    "partial": "Today's run is incomplete. The earlier alert says what is missing.",
    "failed": "Today's run failed. The earlier alert says why.",
}


def unread_sources(record: RunRecord) -> list[str]:
    """A client can get a plan even if a source couldn't be read, but a person should know."""
    return [f"- {r.client_id}: {text}" for r in record.results.values() for text in r.warnings]


def send_alert(today: date, lines: list[str], link: str) -> None:
    secrets = load_secrets()
    body = "\n".join(lines)[:3500]  # Telegram refuses messages over 4096 characters
    text = f"ALERT Daily Ops {today}\n{body}\n\nLog: {link}"
    message = {"chat_id": secrets["TELEGRAM_CHAT_ID"], "text": text}
    telegram.call(secrets["TELEGRAM_BOT_TOKEN"], "sendMessage", message)


def log_link(context) -> str:
    """The page with this run's log. The AWS console wants names encoded twice, with $ for %."""

    def encoded(name: str) -> str:
        return quote(quote(name, safe=""), safe="").replace("%", "$")

    region = os.environ["AWS_REGION"]
    return (
        f"https://{region}.console.aws.amazon.com/cloudwatch/home?region={region}#logsV2:log-groups"
        f"/log-group/{encoded(context.log_group_name)}"
        f"/log-events/{encoded(context.log_stream_name)}"
    )
