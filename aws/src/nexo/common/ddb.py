"""Acceso a DynamoDB con serialización y transacciones (estado + outbox atómico)."""
from __future__ import annotations

import time
from decimal import Decimal
from functools import lru_cache
from typing import Any


@lru_cache(maxsize=1)
def client():
    import boto3
    return boto3.client("dynamodb")


@lru_cache(maxsize=8)
def table(name: str):
    import boto3
    return boto3.resource("dynamodb").Table(name)


def _serializer():
    from boto3.dynamodb.types import TypeSerializer
    return TypeSerializer()


def _deserializer():
    from boto3.dynamodb.types import TypeDeserializer
    return TypeDeserializer()


def to_ddb(value: Any) -> Any:
    """Convierte floats a Decimal recursivamente (boto3 no acepta float)."""
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, dict):
        return {k: to_ddb(v) for k, v in value.items() if v is not None}
    if isinstance(value, list):
        return [to_ddb(v) for v in value]
    return value


def from_ddb(value: Any) -> Any:
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, dict):
        return {k: from_ddb(v) for k, v in value.items()}
    if isinstance(value, list):
        return [from_ddb(v) for v in value]
    if isinstance(value, set):
        return sorted(from_ddb(v) for v in value)
    return value


def serialize_item(item: dict) -> dict:
    s = _serializer()
    return {k: s.serialize(v) for k, v in to_ddb(item).items()}


def deserialize_item(item: dict) -> dict:
    d = _deserializer()
    return from_ddb({k: d.deserialize(v) for k, v in item.items()})


def now_iso() -> str:
    t = time.time()
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t)) + f".{int(t * 1000) % 1000:03d}Z"


def epoch() -> int:
    return int(time.time())


def is_conditional_failure(exc: Exception) -> bool:
    code = getattr(exc, "response", {}).get("Error", {}).get("Code", "")
    if code == "ConditionalCheckFailedException":
        return True
    if code == "TransactionCanceledException":
        reasons = exc.response.get("CancellationReasons", [])  # type: ignore[attr-defined]
        return any(r.get("Code") == "ConditionalCheckFailed" for r in reasons)
    return False


def cancellation_codes(exc: Exception) -> list[str]:
    return [r.get("Code", "None") for r in getattr(exc, "response", {}).get("CancellationReasons", [])]


def put_tx(table_name: str, item: dict, condition: str | None = None,
           names: dict | None = None, values: dict | None = None) -> dict:
    op: dict = {"TableName": table_name, "Item": serialize_item(item)}
    if condition:
        op["ConditionExpression"] = condition
    if names:
        op["ExpressionAttributeNames"] = names
    if values:
        op["ExpressionAttributeValues"] = serialize_item(values)
    return {"Put": op}


def update_tx(table_name: str, key: dict, update: str, condition: str | None,
              names: dict, values: dict) -> dict:
    op = {"TableName": table_name, "Key": serialize_item(key), "UpdateExpression": update,
          "ExpressionAttributeValues": serialize_item(values)}
    if names:
        op["ExpressionAttributeNames"] = names
    if condition:
        op["ConditionExpression"] = condition
    return {"Update": op}


def condition_tx(table_name: str, key: dict, condition: str, names: dict, values: dict) -> dict:
    return {"ConditionCheck": {"TableName": table_name, "Key": serialize_item(key),
                               "ConditionExpression": condition,
                               "ExpressionAttributeNames": names,
                               "ExpressionAttributeValues": serialize_item(values)}}


def transact(items: list[dict]) -> None:
    client().transact_write_items(TransactItems=items)
