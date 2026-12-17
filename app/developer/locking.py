"""Serialize developer adapter state transitions across engine workers.

Postgres uses session advisory locks. Local SQLite uses OS file locks on a
separate lock file so the engine's own database transactions remain independent.
Customer storage supplies its own resource lock, shared by all engine workers.
"""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
from pathlib import Path
import threading
import time

from app.services.table_store_provider_v2 import get_table_store_v2

_locks = [threading.RLock() for _ in range(64)]


@contextmanager
def file_resource_lock(directory: Path, resource: str):
    """Local single-host lock helper; distributed adapters supply a shared lock."""
    digest = hashlib.sha256(resource.encode()).hexdigest()
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / (digest + ".lock")).open("a+b") as handle:
        handle.seek(0, 2)
        if handle.tell() == 0:
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        if __import__("os").name == "nt":
            import msvcrt
            while True:
                try:
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    time.sleep(0.05)
            try:
                yield
            finally:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


@contextmanager
def integration_lock(resource: str):
    digest = hashlib.sha256(resource.encode()).digest()
    with _locks[int.from_bytes(digest[:2], "big") % len(_locks)]:
        from app.developer.storage import get_storage_adapter, StorageAdapterError
        adapter = get_storage_adapter()
        if adapter is not None:
            manager = adapter.lock(resource)
            if not callable(getattr(manager, "__enter__", None)) or not callable(getattr(manager, "__exit__", None)):
                raise StorageAdapterError("Customer storage lock must return a context manager")
            with manager:
                yield
            return
        store = get_table_store_v2()
        if store.__class__.__name__ == "PostgresTableStoreV2":
            import psycopg2
            connection = psycopg2.connect(store.dsn) if store.dsn else psycopg2.connect(**store.connect_kwargs)
            connection.autocommit = True
            lock_id = int.from_bytes(digest[:8], "big", signed=True)
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_advisory_lock(%s)", (lock_id,))
                yield
            finally:
                connection.close()  # releases the session advisory lock
        elif hasattr(store, "db_path"):
            directory = Path(store.db_path).resolve().parent / ".developer-locks"
            with file_resource_lock(directory, resource):
                yield
        else:
            yield
