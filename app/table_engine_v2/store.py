"""Compatibility facade for the table-store implementations.

Concrete persistence backends live in dedicated modules so the in-memory,
SQLite, and PostgreSQL adapters no longer share implementation dependencies.
"""

from app.table_engine_v2.store_base import (
    DEFAULT_SQLITE_DB_PATH,
    SNAPSHOT_INTERVAL,
    TTL_SECONDS,
    TableStoreV2,
    _is_expired,
    _json_dumps,
    _json_loads,
    _now_iso,
    _to_iso,
)
from app.table_engine_v2.store_memory import InMemoryTableStoreV2
from app.table_engine_v2.store_postgres import PostgresTableStoreV2
from app.table_engine_v2.store_sqlite import SqliteTableStoreV2

__all__ = [
    "DEFAULT_SQLITE_DB_PATH",
    "InMemoryTableStoreV2",
    "PostgresTableStoreV2",
    "SNAPSHOT_INTERVAL",
    "SqliteTableStoreV2",
    "TTL_SECONDS",
    "TableStoreV2",
]
