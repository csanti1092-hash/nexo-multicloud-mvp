"""Fixtures de prueba: DynamoDB simulado con moto (sin credenciales reales)."""
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

os.environ.update({
    "AWS_DEFAULT_REGION": "us-east-1", "AWS_REGION": "us-east-1",
    "AWS_ACCESS_KEY_ID": "testing", "AWS_SECRET_ACCESS_KEY": "testing", "AWS_SESSION_TOKEN": "testing",
    "TABLE_TXN": "t-txn", "TABLE_OFFER": "t-offer", "TABLE_CORRELATION": "t-corr",
    "TABLE_IDEMPOTENCY": "t-idem", "TABLE_TIMELINE": "t-timeline", "TABLE_MOCK": "t-mock",
    "DEFAULT_TERM": "2027-I", "ENVIRONMENT": "test",
})


def _create(client, name, hash_key, range_key=None, gsi=False, hash_type="S", range_type="S"):
    attrs = [{"AttributeName": hash_key, "AttributeType": hash_type}]
    schema = [{"AttributeName": hash_key, "KeyType": "HASH"}]
    if range_key:
        attrs.append({"AttributeName": range_key, "AttributeType": range_type})
        schema.append({"AttributeName": range_key, "KeyType": "RANGE"})
    kwargs = {}
    if gsi:
        attrs += [{"AttributeName": "GSI1PK", "AttributeType": "S"}, {"AttributeName": "GSI1SK", "AttributeType": "S"}]
        kwargs["GlobalSecondaryIndexes"] = [{"IndexName": "GSI1", "KeySchema": [
            {"AttributeName": "GSI1PK", "KeyType": "HASH"}, {"AttributeName": "GSI1SK", "KeyType": "RANGE"}],
            "Projection": {"ProjectionType": "ALL"}}]
    client.create_table(TableName=name, AttributeDefinitions=attrs, KeySchema=schema,
                        BillingMode="PAY_PER_REQUEST", **kwargs)


@pytest.fixture()
def aws_tables():
    from moto import mock_aws
    with mock_aws():
        import boto3
        from nexo.common import ddb
        ddb.client.cache_clear()
        ddb.table.cache_clear()
        c = boto3.client("dynamodb")
        _create(c, "t-txn", "PK", "SK", gsi=True)
        _create(c, "t-offer", "term", "sectionId")
        _create(c, "t-corr", "PK")
        _create(c, "t-idem", "PK")
        _create(c, "t-timeline", "PK", "SK")
        _create(c, "t-mock", "PK", "SK")
        yield c
        ddb.client.cache_clear()
        ddb.table.cache_clear()
