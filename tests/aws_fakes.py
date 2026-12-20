"""moto stand-ins for the AWS services, for tests of the AWS adapters (no network, no account)."""

from __future__ import annotations

from contextlib import contextmanager

REGION = "ap-south-1"
TABLE = "fogmode-test"
BUS = "fogmode-test"
GROUP = "fogmode-trips-test"


@contextmanager
def fake_aws(monkeypatch):
    from moto import mock_aws

    for k, v in {"AWS_ACCESS_KEY_ID": "testing", "AWS_SECRET_ACCESS_KEY": "testing",
                 "AWS_SESSION_TOKEN": "testing", "AWS_DEFAULT_REGION": REGION}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    with mock_aws():
        yield


def make_table():
    """The table exactly as infra/template.yaml defines it."""
    import boto3

    from fogmode.adapters.aws import DynamoTable

    boto3.client("dynamodb").create_table(
        TableName=TABLE,
        BillingMode="PAY_PER_REQUEST",
        AttributeDefinitions=[{"AttributeName": n, "AttributeType": "S"} for n in ("pk", "sk", "gsi1pk", "gsi1sk")],
        KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}, {"AttributeName": "sk", "KeyType": "RANGE"}],
        GlobalSecondaryIndexes=[{
            "IndexName": "gsi1",
            "KeySchema": [{"AttributeName": "gsi1pk", "KeyType": "HASH"},
                          {"AttributeName": "gsi1sk", "KeyType": "RANGE"}],
            "Projection": {"ProjectionType": "ALL"},
        }],
    )
    return DynamoTable(TABLE)


def make_aws_env(monkeypatch) -> dict:
    """Create the bus and schedule group and set the environment the Lambdas get."""
    import boto3

    make_table()
    bus_arn = boto3.client("events").create_event_bus(Name=BUS)["EventBusArn"]
    boto3.client("scheduler").create_schedule_group(Name=GROUP)
    env = {
        "FOGMODE_ENV": "aws",
        "FOGMODE_TABLE": TABLE,
        "FOGMODE_BUS": BUS,
        "FOGMODE_BUS_ARN": bus_arn,
        "FOGMODE_SCHEDULE_GROUP": GROUP,
        "FOGMODE_SCHEDULER_ROLE_ARN": "arn:aws:iam::123456789012:role/fogmode-scheduler",
    }
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    return env
