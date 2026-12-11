"""Configuración leída de variables de entorno inyectadas por Terraform."""
from __future__ import annotations

import json
import os
from functools import lru_cache


def env(name: str, default: str | None = None) -> str:
    value = os.environ.get(name, default)
    if value is None:
        raise RuntimeError(f"Falta variable de entorno {name}")
    return value


def env_int(name: str, default: int) -> int:
    return int(os.environ.get(name, default))


def env_bool(name: str, default: bool = False) -> bool:
    return os.environ.get(name, str(default)).lower() in {"1", "true", "yes", "on"}


@lru_cache(maxsize=16)
def secret_json(secret_arn_env: str) -> dict:
    """Lee un secreto JSON de Secrets Manager (cacheado por contenedor)."""
    import boto3  # import diferido para tests sin AWS

    arn = env(secret_arn_env)
    value = boto3.client("secretsmanager").get_secret_value(SecretId=arn)["SecretString"]
    return json.loads(value)


TABLE_TXN = lambda: env("TABLE_TXN")              # noqa: E731
TABLE_OFFER = lambda: env("TABLE_OFFER")          # noqa: E731
TABLE_CORRELATION = lambda: env("TABLE_CORRELATION")  # noqa: E731
TABLE_IDEMPOTENCY = lambda: env("TABLE_IDEMPOTENCY")  # noqa: E731
TABLE_TIMELINE = lambda: env("TABLE_TIMELINE")    # noqa: E731
TABLE_MOCK = lambda: env("TABLE_MOCK")            # noqa: E731
