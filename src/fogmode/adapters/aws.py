"""AWS adapters for the four ports: DynamoDB, EventBridge, EventBridge Scheduler and the notifier.

They satisfy the same contracts as the local ones (tests/test_contracts.py runs both). boto3 comes with
the Lambda runtime, so the package still has no dependencies of its own; clients can be passed in (tests).

One design choice: demo journeys replay a whole night in seconds, and each step reads the state the
previous step wrote. Their events are therefore handled in-process, in order, inside the API call.
Live journeys go through EventBridge: rules invoke the risk evaluator and notifier Lambdas.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from ..events import SOURCE, TRAIN_STATUS_UPDATED, TRIP_CHECK_DUE
from ..timeutil import fmt_dt, now_ist

log = logging.getLogger("fogmode.aws")


# ---- DynamoDB --------------------------------------------------------------------------------


def _to_dynamo(value: Any) -> Any:
    """DynamoDB stores numbers as Decimal and refuses floats."""
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, float):
        return Decimal(repr(value))
    if isinstance(value, dict):
        return {k: _to_dynamo(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_to_dynamo(v) for v in value]
    return value


def _from_dynamo(value: Any) -> Any:
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() and "." not in str(value) else float(value)
    if isinstance(value, dict):
        return {k: _from_dynamo(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_from_dynamo(v) for v in value]
    return value


class DynamoTable:
    """The single table: pk/sk, plus one global secondary index `gsi1` on gsi1pk/gsi1sk.

    Reads on the table itself are strongly consistent (a demo step reads what the last step wrote).
    The index is eventually consistent, as GSIs always are; nothing depends on it being instant.
    """

    INDEX = "gsi1"

    def __init__(self, table_name: str, resource: Any = None):
        if resource is None:
            import boto3

            resource = boto3.resource("dynamodb")
        self._table = resource.Table(table_name)

    def put(self, item: dict[str, Any]) -> None:
        self._table.put_item(Item=_to_dynamo(item))

    def put_if_absent(self, item: dict[str, Any]) -> bool:
        from botocore.exceptions import ClientError

        try:
            self._table.put_item(Item=_to_dynamo(item), ConditionExpression="attribute_not_exists(pk)")
            return True
        except ClientError as e:
            if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
                return False
            raise

    def get(self, pk: str, sk: str) -> dict[str, Any] | None:
        item = self._table.get_item(Key={"pk": pk, "sk": sk}, ConsistentRead=True).get("Item")
        return _from_dynamo(item) if item else None

    def query(
        self, pk: str, sk_prefix: str = "", *, reverse: bool = False, limit: int | None = None
    ) -> list[dict[str, Any]]:
        from boto3.dynamodb.conditions import Key

        cond = Key("pk").eq(pk)
        if sk_prefix:
            cond = cond & Key("sk").begins_with(sk_prefix)
        return self._all(KeyConditionExpression=cond, ScanIndexForward=not reverse, ConsistentRead=True,
                         limit=limit)

    def query_index(
        self, gsi1pk: str, *, reverse: bool = False, limit: int | None = None
    ) -> list[dict[str, Any]]:
        from boto3.dynamodb.conditions import Key

        return self._all(IndexName=self.INDEX, KeyConditionExpression=Key("gsi1pk").eq(gsi1pk),
                         ScanIndexForward=not reverse, limit=limit)

    def delete(self, pk: str, sk: str) -> None:
        self._table.delete_item(Key={"pk": pk, "sk": sk})

    def _all(self, *, limit: int | None, **kwargs: Any) -> list[dict[str, Any]]:
        """Follow pagination (a query page stops at 1 MB) until done or `limit` items."""
        items: list[dict[str, Any]] = []
        while True:
            if limit:
                kwargs["Limit"] = limit - len(items)
            page = self._table.query(**kwargs)
            items.extend(_from_dynamo(i) for i in page.get("Items", []))
            start = page.get("LastEvaluatedKey")
            if not start or (limit and len(items) >= limit):
                return items[:limit] if limit else items
            kwargs["ExclusiveStartKey"] = start


# ---- EventBridge -----------------------------------------------------------------------------


class EventBridgeBus:
    """Live journeys: PutEvents to the `fogmode` bus. Demo journeys: the in-process bus (see module doc)."""

    def __init__(self, bus_name: str, in_process: Any, trip_mode: Callable[[str], str | None], client: Any = None):
        if client is None:
            import boto3

            client = boto3.client("events")
        self._client = client
        self._bus_name = bus_name
        self._in_process = in_process
        self._trip_mode = trip_mode
        self._modes: dict[str, str | None] = {}

    def _is_demo(self, detail_type: str, detail: dict[str, Any]) -> bool:
        if detail_type == TRAIN_STATUS_UPDATED:
            return "#SIM#" in str(detail.get("feed_key", ""))
        trip_id = detail.get("trip_id")
        if not trip_id:
            return False
        if trip_id not in self._modes:  # a journey's mode never changes
            self._modes[trip_id] = self._trip_mode(trip_id)
        return self._modes[trip_id] == "demo"

    def publish(self, detail_type: str, detail: dict[str, Any]) -> None:
        if self._is_demo(detail_type, detail):
            self._in_process.publish(detail_type, detail)
            return
        result = self._client.put_events(Entries=[{
            "Source": SOURCE,
            "DetailType": detail_type,
            "Detail": json.dumps(detail, default=str),
            "EventBusName": self._bus_name,
        }])
        if result.get("FailedEntryCount"):
            raise RuntimeError(f"EventBridge refused {detail_type}: {result['Entries']}")


# ---- EventBridge Scheduler: one schedule per live journey ----------------------------------------

CHECK_EVERY = "rate(5 minutes)"


class EventBridgeScheduler:
    """Every 5 minutes until the connection has left, put a TripCheckDue on the bus.

    The schedule carries an end date and deletes itself when done, so nothing is left behind.
    """

    def __init__(self, group: str, bus_arn: str, role_arn: str, client: Any = None):
        if client is None:
            import boto3

            client = boto3.client("scheduler")
        self._client = client
        self._group = group
        self._bus_arn = bus_arn
        self._role_arn = role_arn

    @staticmethod
    def name(trip_id: str) -> str:
        return f"trip-{trip_id}"[:64]

    def schedule_trip_checks(self, trip_id: str, until: datetime) -> None:
        if until <= now_ist():
            return
        spec = {
            "Name": self.name(trip_id),
            "GroupName": self._group,
            "ScheduleExpression": CHECK_EVERY,
            "EndDate": until.astimezone(UTC),
            "FlexibleTimeWindow": {"Mode": "OFF"},
            "ActionAfterCompletion": "DELETE",
            "Target": {
                "Arn": self._bus_arn,
                "RoleArn": self._role_arn,
                "EventBridgeParameters": {"DetailType": TRIP_CHECK_DUE, "Source": f"{SOURCE}.scheduler"},
                "Input": json.dumps({"trip_id": trip_id}),
            },
        }
        try:
            self._client.create_schedule(**spec)
        except self._client.exceptions.ConflictException:
            self._client.update_schedule(**spec)  # a switched connection moves the end date

    def cancel_trip_checks(self, trip_id: str) -> None:
        try:
            self._client.delete_schedule(Name=self.name(trip_id), GroupName=self._group)
        except self._client.exceptions.ResourceNotFoundException:
            pass


# ---- notifier ----------------------------------------------------------------------------------


class CloudNotifier:
    """Every alert lands in the journey's in-app inbox (DynamoDB).

    Email goes out through Amazon SES only when FOGMODE_EMAIL_FROM is set to a verified sender. Text
    messages are not sent: Indian SMS needs a registered sender (DLT), which a hackathon demo doesn't have.
    """

    def __init__(self, repo: Any, sender: str | None = None, client: Any = None):
        self._repo = repo
        self._sender = sender
        self._client = client
        if sender and client is None:
            import boto3

            self._client = boto3.client("sesv2")

    def subscribe(self, trip_id: str, contact: str) -> None:
        pass  # nothing to set up: the contact is read from the journey when an alert is sent

    def unsubscribe(self, trip_id: str) -> None:
        pass

    def send(self, trip_id: str, contact: str, subject: str, message: str, kind: str, sms: str = "") -> None:
        channel = "in-app"
        if self._sender and contact and "@" in contact:
            try:
                self._client.send_email(
                    FromEmailAddress=self._sender,
                    Destination={"ToAddresses": [contact]},
                    Content={"Simple": {"Subject": {"Data": subject}, "Body": {"Text": {"Data": message}}}},
                )
                channel = "email"
            except Exception:
                log.exception("SES send failed for trip %s; kept in the in-app inbox", trip_id)
        self._repo.add_inbox(trip_id, {
            "trip_id": trip_id,
            "to": contact or "(no contact: in-app only)",
            "kind": kind,
            "subject": subject,
            "message": message,
            "sms": sms,
            "sent_at": fmt_dt(now_ist()),
            "channel": channel,
        })
        log.info("NOTIFY %s via %s: %s", trip_id, channel, subject)

