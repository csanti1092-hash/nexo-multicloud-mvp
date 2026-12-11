"""Persistencia del libro de pagos en Azure Table Storage (o memoria en pruebas).

Control de concurrencia optimista con ETag: una orden sólo puede capturarse una
vez aunque lleguen solicitudes concurrentes o reintentos (idempotencia por
``paymentOrderId``; SPEC §4 I-01 regla 3, SUP-02).
"""
from __future__ import annotations

import copy
import json
import os
import threading


class Conflict(Exception):
    """El registro cambió (ETag) o ya existe."""


class MemoryStore:
    def __init__(self):
        self._data: dict[tuple[str, str, str], tuple[dict, int]] = {}
        self._lock = threading.Lock()

    def get(self, table: str, pk: str, rk: str) -> tuple[dict, str] | None:
        item = self._data.get((table, pk, rk))
        return (copy.deepcopy(item[0]), str(item[1])) if item else None

    def insert(self, table: str, pk: str, rk: str, entity: dict) -> None:
        with self._lock:
            if (table, pk, rk) in self._data:
                raise Conflict("exists")
            self._data[(table, pk, rk)] = (copy.deepcopy(entity), 1)

    def update(self, table: str, pk: str, rk: str, entity: dict, etag: str) -> None:
        with self._lock:
            cur = self._data.get((table, pk, rk))
            if not cur or str(cur[1]) != etag:
                raise Conflict("etag")
            self._data[(table, pk, rk)] = (copy.deepcopy(entity), cur[1] + 1)

    def query(self, table: str, pk: str) -> list[dict]:
        return [copy.deepcopy(v[0]) for (t, p, _), v in self._data.items() if t == table and p == pk]


class TableStore:
    """azure-data-tables. Entidades se guardan como JSON en la propiedad ``doc``."""

    def __init__(self, conn: str):
        from azure.data.tables import TableServiceClient
        self._svc = TableServiceClient.from_connection_string(conn)
        self._tables = {}

    def _t(self, name: str):
        if name not in self._tables:
            self._tables[name] = self._svc.create_table_if_not_exists(name)
        return self._tables[name]

    def get(self, table, pk, rk):
        from azure.core.exceptions import ResourceNotFoundError
        try:
            e = self._t(table).get_entity(pk, rk)
        except ResourceNotFoundError:
            return None
        return json.loads(e["doc"]), e.metadata["etag"]

    def insert(self, table, pk, rk, entity):
        from azure.core.exceptions import ResourceExistsError
        try:
            self._t(table).create_entity({"PartitionKey": pk, "RowKey": rk, "doc": json.dumps(entity)})
        except ResourceExistsError as exc:
            raise Conflict("exists") from exc

    def update(self, table, pk, rk, entity, etag):
        from azure.core import MatchConditions
        from azure.core.exceptions import ResourceModifiedError
        try:
            self._t(table).update_entity({"PartitionKey": pk, "RowKey": rk, "doc": json.dumps(entity)},
                                         etag=etag, match_condition=MatchConditions.IfNotModified)
        except ResourceModifiedError as exc:
            raise Conflict("etag") from exc

    def query(self, table, pk):
        return [json.loads(e["doc"]) for e in self._t(table).query_entities(f"PartitionKey eq '{pk}'")]


def build_store():
    conn = os.environ.get("TABLES_CONNECTION_STRING")
    return TableStore(conn) if conn else MemoryStore()
