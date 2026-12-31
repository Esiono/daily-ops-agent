"""The AWS side, against moto: an in-memory imitation of DynamoDB and SSM. Nothing leaves here."""

import json
import time
from types import SimpleNamespace

import boto3
import pytest
from conftest import TODAY
from moto import mock_aws
from test_morning_run import World, claude_failing_for

from daily_ops import cli, lambda_handlers, telegram
from daily_ops.config import ConfigError, load_secrets, load_world, read_parameter, save_world
from daily_ops.dynamo import LOCK_SECONDS, TABLE_NAME, DynamoMemory, DynamoRecords
from daily_ops.google_auth import AGENT_TOKEN, load_credentials
from daily_ops.google_mcp import GoogleDown, GoogleError
from daily_ops.sources import SourceUnavailable
from seeder.google_writer import SEEDER_TOKEN
from seeder.push import push_private_files

CONTEXT = SimpleNamespace(log_group_name="/aws/lambda/daily-ops-run", log_stream_name="2027/[1]a")


@pytest.fixture
def aws(monkeypatch, config_folder):
    for name in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"):
        monkeypatch.setenv(name, "fake")
    for name in ("AWS_DEFAULT_REGION", "AWS_REGION"):
        monkeypatch.setenv(name, "us-west-2")
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    with mock_aws():
        yield


@pytest.fixture
def table(aws):
    keys = [("pk", "HASH"), ("sk", "RANGE")]
    return boto3.resource("dynamodb").create_table(
        TableName=TABLE_NAME,
        KeySchema=[{"AttributeName": name, "KeyType": kind} for name, kind in keys],
        AttributeDefinitions=[{"AttributeName": name, "AttributeType": "S"} for name, _ in keys],
        BillingMode="PAY_PER_REQUEST",
    )


@pytest.fixture
def pushed(aws, config_folder, monkeypatch):
    """The private files are in SSM, and the code runs as it does in Lambda."""
    for name in (AGENT_TOKEN, SEEDER_TOKEN):
        (config_folder / name).write_text("{}")
    push_private_files()
    monkeypatch.setenv("DAILY_OPS_STORE", "aws")
    monkeypatch.setenv("DAILY_OPS_CONFIG_DIR", "/nowhere")


@pytest.fixture
def world(table, pushed, tmp_path, settings, monkeypatch):
    """The morning run of test_morning_run.py, saved in DynamoDB and started by the handler."""
    world = World(tmp_path / "unused", settings, monkeypatch)
    world.records, world.memories = DynamoRecords(table), DynamoMemory(table)
    world.claude_to_use = None
    monkeypatch.setenv("DAILY_OPS_PAGE_BUCKET", "page")
    boto3.client("s3", region_name="us-east-1").create_bucket(Bucket="page")
    monkeypatch.setattr(lambda_handlers, "local_today", lambda _: TODAY)
    monkeypatch.setattr(
        lambda_handlers, "run_today", lambda settings, model: world.run(world.claude_to_use)
    )
    return world


def alerts(world):
    return [m["text"] for m in world.chat if m["text"].startswith("ALERT")]


# Records, memory and the lock


def test_two_runs_on_aws_give_one_delivery(world):
    first, _ = world.run()
    second, _ = world.run()
    assert second == first
    assert world.claude.requests == []
    assert len(world.google.outbox) == len(world.chat) == 1
    assert world.memories.load("rooftop-roofing").open_untracked() != []
    assert world.memories.load("someone-else").items == []


def test_what_is_stored_expires_within_30_days(world, table):
    world.run()
    items = table.scan()["Items"]
    assert {item["pk"] for item in items} == {"run", "memory"}  # the lock is gone
    days = {(int(item["expires_at"]) - time.time()) / 86400 for item in items}
    assert all(27 < number < 29 for number in days)


def test_a_lock_left_by_a_killed_run_is_taken_over_only_after_its_time(table, monkeypatch):
    records, now = DynamoRecords(table), [1000]
    monkeypatch.setattr("daily_ops.dynamo.time.time", lambda: now[0])
    left = records.lock()
    left.__enter__()  # and never released
    now[0] += LOCK_SECONDS
    with pytest.raises(ConfigError, match="in progress"), records.lock():
        pass
    now[0] += 1
    with records.lock():
        pass


# Private files


def test_private_files_come_from_ssm(pushed):
    assert load_secrets()["TELEGRAM_CHAT_ID"] == "42"
    assert load_world()["spreadsheet_id"] == "sheet"
    parameter = boto3.client("ssm").describe_parameters()["Parameters"][0]
    assert parameter["Type"] == "SecureString"


def test_pushing_again_updates_secrets_but_not_the_deployed_world(
    pushed, config_folder, monkeypatch
):
    save_world({"spreadsheet_id": "sheet", "day": 4})
    monkeypatch.setenv("DAILY_OPS_CONFIG_DIR", str(config_folder))
    (config_folder / AGENT_TOKEN).write_text('{"new": 1}')
    assert cli.main(["push"]) == 0
    assert read_parameter(AGENT_TOKEN) == '{"new": 1}'
    assert load_world()["day"] == 4


def test_a_missing_token_says_how_to_fix_it_on_aws(aws, monkeypatch):
    monkeypatch.setenv("DAILY_OPS_STORE", "aws")
    with pytest.raises(ConfigError, match="auth agent && uv run daily-ops push"):
        load_credentials(AGENT_TOKEN, [], "agent")


# The 7:00 run


def test_a_good_run_sends_no_alert(world):
    assert lambda_handlers.run_handler({}, CONTEXT) == "succeeded"
    assert alerts(world) == []


def test_a_partial_run_alerts_with_the_reason_and_the_log(world):
    world.claude_to_use = claude_failing_for("rooftop-roofing")
    assert lambda_handlers.run_handler({}, CONTEXT) == "partial"
    (alert,) = alerts(world)
    assert "- rooftop-roofing: AgentFailed" in alert
    assert (
        "log-group/$252Faws$252Flambda$252Fdaily-ops-run/log-events/2027$252F$255B1$255Da" in alert
    )


def test_an_unreadable_transcript_alerts_even_if_the_client_got_a_plan(world):
    def unreadable(transcript_id):
        raise SourceUnavailable("the file could not be opened")

    world.sources.read_transcript = unreadable
    lambda_handlers.run_handler({}, CONTEXT)
    assert "read_transcript" in alerts(world)[0]
    assert "the file could not be opened" in alerts(world)[0]


def test_a_run_that_stops_alerts_and_still_counts_as_an_error(world):
    world.sources.read_tracker = lambda: (_ for _ in ()).throw(ConfigError("Sign in again"))
    with pytest.raises(ConfigError):
        lambda_handlers.run_handler({}, CONTEXT)
    assert "The run stopped. ConfigError: Sign in again" in alerts(world)[0]
    assert world.records.saved_status(TODAY) == "failed"


def test_the_same_schedule_started_twice_is_quiet(world):
    with world.records.lock():
        assert lambda_handlers.run_handler({}, CONTEXT) == "in progress"
    assert world.chat == []


def test_when_telegram_is_down_the_error_reaches_the_email_alarm(world):
    world.telegram_error = telegram.TelegramError("Unauthorized")
    with pytest.raises(telegram.TelegramError):
        lambda_handlers.run_handler({}, CONTEXT)
    assert len(world.google.outbox) == 1  # the summary email still went out


def test_an_unclear_send_says_how_to_repeat_it_on_aws(world):
    world.google.errors["send_message"] = GoogleDown("timed out")
    lambda_handlers.run_handler({}, CONTEXT)
    assert "DAILY_OPS_STORE=aws uv run daily-ops run --resend email" in alerts(world)[0]


# The public page


def published():
    body = boto3.client("s3").get_object(Bucket="page", Key="live.json")["Body"].read()
    return json.loads(body)


def test_each_run_updates_the_page(world):
    lambda_handlers.run_handler({}, CONTEXT)
    page = published()
    assert [run["status"] for run in page["runs"]] == ["succeeded"]
    assert page["runs"][0]["finished_at"].endswith("+00:00")
    assert len(page["morning"]["tasks"]) == 6


def test_a_run_that_stops_is_on_the_page_too(world):
    world.sources.read_tracker = lambda: (_ for _ in ()).throw(ConfigError("Sign in again"))
    with pytest.raises(ConfigError):
        lambda_handlers.run_handler({}, CONTEXT)
    page = published()
    assert (page["runs"][0]["status"], page["trace"]) == ("failed", None)
    assert "Sign in again" not in json.dumps(page)


def test_a_page_problem_alerts_but_does_not_fail_or_repeat_the_run(world, monkeypatch):
    monkeypatch.setenv("DAILY_OPS_PAGE_BUCKET", "missing-bucket")
    assert lambda_handlers.run_handler({}, CONTEXT) == "succeeded"
    assert "The live page was not updated" in alerts(world)[0]
    lambda_handlers.run_handler({}, CONTEXT)
    assert len(world.google.outbox) == 1


# The 7:30 check


def test_the_check_is_quiet_after_a_good_run(world):
    world.run()
    assert lambda_handlers.check_handler({}, CONTEXT) == "succeeded"
    assert alerts(world) == []


def test_the_check_alerts_when_the_run_never_started(world):
    assert lambda_handlers.check_handler({}, CONTEXT) == "missing"
    assert "never started" in alerts(world)[0]


def test_the_check_alerts_when_the_run_was_cut_off(world):
    record = world.records.load(TODAY)
    world.records.save(record)  # what a run saves first
    assert lambda_handlers.check_handler({}, CONTEXT) == "running"
    assert "has not finished" in alerts(world)[0]


def test_the_check_alerts_on_a_partial_run(world):
    world.google.errors["send_message"] = GoogleError("refused")
    world.run()
    assert lambda_handlers.check_handler({}, CONTEXT) == "partial"
    assert "incomplete" in alerts(world)[0]
