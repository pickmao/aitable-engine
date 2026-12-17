from __future__ import annotations

import os
from threading import Lock

from dotenv import load_dotenv

from app.table_engine_v2 import (
    DEFAULT_SQLITE_DB_PATH,
    InMemoryTableStoreV2,
    PostgresTableStoreV2,
    SqliteTableStoreV2,
    TableStoreV2,
)


load_dotenv()


def build_table_store_v2() -> TableStoreV2:
    from app.developer.storage import get_custom_store

    custom_store = get_custom_store("table")
    if custom_store is not None:
        return custom_store

    backend = (os.getenv("TABLE_V2_STORE_BACKEND") or "").strip().lower()
    if not backend:
        if os.getenv("TABLE_V2_POSTGRES_DSN") or os.getenv("TABLE_V2_POSTGRES_HOST"):
            backend = "postgres"
        else:
            backend = "sqlite"

    if backend == "memory":
        return InMemoryTableStoreV2()

    if backend == "postgres":
        dsn = (os.getenv("TABLE_V2_POSTGRES_DSN") or "").strip() or None
        connect_kwargs = {
            "host": os.getenv("TABLE_V2_POSTGRES_HOST", "127.0.0.1"),
            "port": int(os.getenv("TABLE_V2_POSTGRES_PORT", "5432")),
            "dbname": os.getenv("TABLE_V2_POSTGRES_DB", "postgres"),
            "user": os.getenv("TABLE_V2_POSTGRES_USER", "postgres"),
            "password": os.getenv("TABLE_V2_POSTGRES_PASSWORD", ""),
        }
        if dsn:
            return PostgresTableStoreV2(dsn=dsn)
        return PostgresTableStoreV2(connect_kwargs=connect_kwargs)

    db_path = os.getenv("TABLE_V2_SQLITE_PATH") or str(DEFAULT_SQLITE_DB_PATH)
    return SqliteTableStoreV2(db_path=db_path)


_table_store_v2: TableStoreV2 | None = None
_table_store_v2_lock = Lock()


def get_table_store_v2() -> TableStoreV2:
    from app.developer.storage import get_custom_store

    custom_store = get_custom_store("table")
    if custom_store is not None:
        return custom_store

    global _table_store_v2
    if _table_store_v2 is None:
        with _table_store_v2_lock:
            if _table_store_v2 is None:
                _table_store_v2 = build_table_store_v2()
    return _table_store_v2


def reset_table_store_v2(store: TableStoreV2 | None = None) -> TableStoreV2:
    global _table_store_v2
    with _table_store_v2_lock:
        _table_store_v2 = store or build_table_store_v2()
        return _table_store_v2
