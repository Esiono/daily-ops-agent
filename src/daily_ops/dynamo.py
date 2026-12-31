"""Run records and client memory in one DynamoDB table.

The table has two keys: pk says what an item is and sk which one.

    pk = "run"     sk = "2027-01-13"        one record per day
    pk = "memory"  sk = "rooftop-roofing"   one item per client
    pk = "lock"    sk = "run"               exists only while a run is working

The content is the same JSON as the local files, kept as text in "data".
"""

import time
from contextlib import contextmanager
from datetime import date

from daily_ops.memory import Memory
from daily_ops.records import RunInProgress, RunRecord, record_from_json, record_to_json

TABLE_NAME = "daily-ops-agent"
# DynamoDB deletes an item once expires_at has passed, usually within two days. That keeps what
# the agent wrote about Google data under the 30 days Google's terms allow.
KEEP_SECONDS = 28 * 24 * 60 * 60
# Longer than a Lambda function can run (15 minutes), so a lock is only taken over when its owner
# is certainly gone.
LOCK_SECONDS = 16 * 60


def read_item(table, pk: str, sk: str) -> str | None:
    # ConsistentRead: a re-run must see what the last run saved, not a copy from a second ago.
    answer = table.get_item(Key={"pk": pk, "sk": sk}, ConsistentRead=True)
    return answer["Item"]["data"] if "Item" in answer else None


def write_item(table, pk: str, sk: str, data: str, **more: str) -> None:
    expires_at = int(time.time()) + KEEP_SECONDS
    table.put_item(Item={"pk": pk, "sk": sk, "data": data, "expires_at": expires_at, **more})


class DynamoRecords:
    def __init__(self, table):
        self.table = table

    def saved(self, day: date) -> RunRecord | None:
        data = read_item(self.table, "run", str(day))
        return record_from_json(data) if data else None

    def load(self, day: date) -> RunRecord:
        """This day's record, or a new one."""
        return self.saved(day) or RunRecord(day)

    def save(self, record: RunRecord) -> None:
        # status is repeated outside the JSON so it can be read at a glance in the AWS console.
        write_item(self.table, "run", str(record.day), record_to_json(record), status=record.status)

    def saved_status(self, day: date) -> str:
        """For the 7:30 check: how today's run ended, or "missing" if there is no record."""
        record = self.saved(day)
        return record.status if record else "missing"

    @contextmanager
    def lock(self):
        """Only one run at a time. DynamoDB checks the condition and writes in one step."""
        key, now = {"pk": "lock", "sk": "run"}, int(time.time())
        try:
            self.table.put_item(
                Item={**key, "expires_at": now + LOCK_SECONDS},
                ConditionExpression="attribute_not_exists(pk) OR expires_at < :now",
                ExpressionAttributeValues={":now": now},
            )
        except self.table.meta.client.exceptions.ConditionalCheckFailedException:
            raise RunInProgress from None
        try:
            yield
        finally:
            self.table.delete_item(Key=key)


class DynamoMemory:
    def __init__(self, table):
        self.table = table

    def load(self, client_id: str) -> Memory:
        data = read_item(self.table, "memory", client_id)
        return Memory.model_validate_json(data) if data else Memory()

    def save(self, client_id: str, memory: Memory) -> None:
        write_item(self.table, "memory", client_id, memory.model_dump_json())
