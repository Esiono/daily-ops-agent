"""Connects the parts for a real run. The command line and the Lambda functions both use this."""

from datetime import date, datetime
from zoneinfo import ZoneInfo

import anthropic
import boto3

from daily_ops.config import (
    config_dir,
    load_secrets,
    load_world,
    on_aws,
)
from daily_ops.delivery import Delivery
from daily_ops.dynamo import TABLE_NAME, DynamoMemory, DynamoRecords
from daily_ops.google_auth import AGENT_SCOPES, AGENT_TOKEN, load_credentials
from daily_ops.google_mcp import GoogleMCP
from daily_ops.memory import LocalMemory
from daily_ops.records import LocalRecords, RunRecord
from daily_ops.run import morning_run
from daily_ops.sources import GoogleSources


def local_today(settings: dict) -> date:
    """Today where the agency is. A Lambda function's own clock is in UTC."""
    return datetime.now(ZoneInfo(settings["timezone"])).date()


def record_store() -> LocalRecords | DynamoRecords:
    if on_aws():
        return DynamoRecords(boto3.resource("dynamodb").Table(TABLE_NAME))
    return LocalRecords(config_dir() / "runs")


def memory_store() -> LocalMemory | DynamoMemory:
    if on_aws():
        return DynamoMemory(boto3.resource("dynamodb").Table(TABLE_NAME))
    return LocalMemory(config_dir() / "memory")


def connect_google() -> GoogleMCP:
    return GoogleMCP(load_credentials(AGENT_TOKEN, AGENT_SCOPES, "agent"))


def connect_claude(settings: dict) -> anthropic.Anthropic:
    return anthropic.Anthropic(
        api_key=load_secrets()["ANTHROPIC_API_KEY"],
        timeout=settings["model"]["timeout_seconds"],
        max_retries=settings["model"]["max_retries"],
    )


def run_today(settings: dict, model: str, resend: str | None = None) -> tuple[RunRecord, list[str]]:
    google, spreadsheet_id = connect_google(), load_world()["spreadsheet_id"]
    return morning_run(
        connect_claude(settings),
        GoogleSources(google, spreadsheet_id, settings),
        Delivery(google, spreadsheet_id, load_secrets()),
        record_store(),
        memory_store(),
        local_today(settings),
        settings,
        model,
        resend,
    )
