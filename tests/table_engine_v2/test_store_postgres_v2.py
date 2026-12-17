"""
tests.table_engine_v2.test_store_postgres_v2
"""

from __future__ import annotations

import json
import os
import uuid
from pathlib import Path

import pytest

from app.table_engine_v2 import PostgresTableStoreV2, Transaction


FIXTURES_DIR = Path(__file__).parent.parent / "fixtures" / "ops_cases"


def load_sample_table() -> dict:
    with open(FIXTURES_DIR / "sample_table.json", "r", encoding="utf-8") as file:
        return json.load(file)


def get_test_dsn() -> str:
    dsn = os.getenv("TABLE_V2_TEST_POSTGRES_DSN", "").strip()
    if not dsn:
        pytest.skip("TABLE_V2_TEST_POSTGRES_DSN is not set")
    return dsn


def test_postgres_store_persists_table_history_and_replay():
    dsn = get_test_dsn()
    table_id = f"pg_persist_{uuid.uuid4().hex[:8]}"

    store = PostgresTableStoreV2(dsn=dsn)
    store.save_initial_table(
        table_id,
        load_sample_table(),
        owner_key="guest_pg",
        source={
            "workspaceId": "ws_guest_pg",
            "acl": {"owner": "guest_pg", "viewers": [], "editors": []},
        },
    )
    result = store.apply_transaction(
        table_id,
        Transaction.from_dict({
            "id": "tx_pg_persist_1",
            "base_version": 1,
            "ops": [{
                "op": "update_cell",
                "target": {"by": "id", "value": "row_001"},
                "column_key": "income",
                "value": 23456,
            }],
        }),
    )

    assert result.ok is True

    transferred = store.transfer_ownership(
        current_owner_key="guest_pg",
        new_owner_key="user_pg",
        current_workspace_id="ws_guest_pg",
        new_workspace_id="ws_default_user_pg",
    )
    assert transferred == [table_id]

    reopened = PostgresTableStoreV2(dsn=dsn)
    reopened_table = reopened.get_table(table_id)
    reopened_history = reopened.get_history(table_id)
    reopened_state = reopened.get_state(table_id)
    replayed_table = reopened.replay_table(table_id)

    assert reopened_table is not None
    assert reopened_table["rows"][0]["cells"]["income"] == 23456
    assert len(reopened_history) == 1
    assert reopened_history[0]["id"] == "tx_pg_persist_1"
    assert reopened_state["ownerKey"] == "user_pg"
    assert reopened_state["source"]["workspaceId"] == "ws_default_user_pg"
    assert reopened_state["source"]["acl"]["owner"] == "user_pg"
    assert replayed_table == reopened_table

    undo = reopened.undo_last(table_id, tx_id="tx_pg_persist_1:undo")
    assert undo.ok is True

    after_undo = reopened.get_table(table_id)
    assert after_undo is not None
    assert after_undo["rows"][0]["cells"]["income"] == 10000
    assert len(reopened.get_history(table_id)) == 2
