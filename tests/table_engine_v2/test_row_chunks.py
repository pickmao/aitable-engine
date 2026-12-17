import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from uuid import uuid4

import pytest

from app.table_engine_v2 import PostgresTableStoreV2, SqliteTableStoreV2, Transaction
from app.table_engine_v2.store_base import SNAPSHOT_INTERVAL


@pytest.fixture(params=["sqlite", "postgres"])
def durable(request, tmp_path):
    if request.param == "sqlite":
        def open_store():
            return SqliteTableStoreV2(tmp_path / "chunks.db")
    else:
        dsn = os.getenv("TABLE_V2_TEST_POSTGRES_DSN")
        if not dsn:
            pytest.skip("TABLE_V2_TEST_POSTGRES_DSN is not set")

        def open_store():
            return PostgresTableStoreV2(dsn=dsn)

    table_id = uuid4().hex
    sample = Path(__file__).parents[1] / "fixtures/ops_cases/sample_table.json"
    table = json.loads(sample.read_text(encoding="utf-8"))
    db = open_store()
    db.save_initial_table(table_id, table)
    try:
        yield open_store, table_id, table
    finally:
        db.delete_table(table_id)


def edit(version, amount=42, index=1):
    return Transaction.from_dict({
        "id": f"edit-{version}-{index}", "base_version": version,
        "ops": [{"op": "update_cell", "target": {"by": "id", "value": f"row_{index + 1:03d}"},
                 "column_key": "income", "value": amount}],
    })


def raw(db, tid):
    param = "?" if isinstance(db, SqliteTableStoreV2) else "%s"
    with db._connect() as conn:
        cur = conn.cursor()
        cur.execute(f"SELECT current_snapshot_json FROM tables WHERE table_id = {param}", (tid,))
        base = cur.fetchone()
        cur.execute(f"SELECT count(*) FROM table_row_chunks WHERE table_id = {param}", (tid,))
        return base[0] if base else None, cur.fetchone()[0]


def test_overlay_read_paths_and_idempotency(durable):
    reopen, tid, _ = durable
    db = reopen()
    base, _ = raw(db, tid)
    assert not db.apply_row_slice(tid, edit(1), 100).ok
    assert not db.apply_row_slice(tid, edit(1), 0).ok
    result = db.apply_row_slice(tid, edit(1), 1)
    assert result.ok and len(result.document.rows) == 1
    db = reopen()
    assert db.apply_row_slice(tid, edit(1), 1).ok
    assert not db.apply_row_slice(tid, edit(1, 99), 1).ok
    assert not db.apply_row_slice(tid, edit(1, index=0), 0).ok
    assert len(db.get_history(tid)) == 1
    assert raw(db, tid) == (base, 1)
    table = db.get_table(tid)
    assert table["rows"][1]["cells"]["income"] == 42
    assert db.get_state(tid)["table"] == table == db.replay_table(tid)
    assert next(s for s in db.list_table_states() if s["tableId"] == tid)["table"] == table
    assert next(s for s in db.list_table_metadata() if s["tableId"] == tid)["version"] == 2
    assert db.read_row_slice(tid, 1, 1)["rows"] == table["rows"][1:2]
    assert db.read_row_slice(tid, 0, 2)["rows"] == table["rows"][:2]
    assert db.read_row_slice(tid, 2, 1)["rows"] == table["rows"][2:3]
    assert db.apply_transaction(tid, edit(2, 77, 0)).ok
    assert raw(db, tid)[1] == 0
    assert db.get_table(tid)["rows"][1]["cells"]["income"] == 42
    assert db.apply_row_slice(tid, edit(3, 75), 1).ok
    assert db.undo_last(tid).ok
    assert db.get_table(tid)["rows"][1]["cells"]["income"] == 42
    assert db.get_table(tid) == db.replay_table(tid)
    assert raw(db, tid)[1] == 0


def test_periodic_compaction_and_cleanup(durable):
    reopen, tid, table = durable
    db = reopen()
    for version in range(1, SNAPSHOT_INTERVAL + 1):
        index = version % 2
        assert db.apply_row_slice(tid, edit(version, version, index), index).ok
    assert raw(db, tid)[1] == 0
    assert db.get_table(tid) == db.replay_table(tid)
    assert db.apply_row_slice(tid, edit(SNAPSHOT_INTERVAL + 1), 1).ok
    assert db.compact_row_chunks(tid)
    assert raw(db, tid)[1] == 0
    assert db.get_table(tid) == db.replay_table(tid)
    assert db.apply_row_slice(tid, edit(SNAPSHOT_INTERVAL + 2, 88), 1).ok
    db.save_initial_table(tid, table)
    assert db.get_table(tid) == table
    assert db.apply_row_slice(tid, edit(1), 1).ok
    assert db.delete_table(tid)
    assert raw(db, tid) == (None, 0)


def test_overlay_failure_rolls_back_history_and_version(durable, monkeypatch):
    reopen, tid, table = durable
    db = reopen()
    persist = db._persist_success

    def fail_after_write(*args, **kwargs):
        persist(*args, **kwargs)
        raise RuntimeError("simulated interruption")

    monkeypatch.setattr(db, "_persist_success", fail_after_write)
    with pytest.raises(RuntimeError, match="interruption"):
        db.apply_row_slice(tid, edit(1), 1)
    state = reopen().get_state(tid)
    assert state["table"] == table and state["version"] == 1 and not state["history"]
    assert raw(db, tid)[1] == 0


def test_concurrent_writes_share_a_version_lock(durable):
    reopen, tid, _ = durable
    db = reopen()
    ready = Barrier(2)

    def write(index):
        ready.wait(timeout=10)
        return db.apply_row_slice(tid, edit(1, index=index), index)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(write, (0, 1)))
    assert sum(r.ok for r in results) == 1
    assert next(r for r in results if not r.ok).error["type"] == "conflict"
    assert len(db.get_history(tid)) == 1
    assert db.get_table(tid) == db.replay_table(tid)
