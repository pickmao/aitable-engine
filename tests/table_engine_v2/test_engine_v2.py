"""
tests.table_engine_v2.test_engine_v2 — v2 history / undo 原型测试
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.table_engine import ColumnMeta, TableDocument
from app.table_engine_v2 import (
    InMemoryTableStoreV2,
    TableEngineV2,
    Transaction,
    apply_transaction,
)


FIXTURES_DIR = Path(__file__).parent.parent / "fixtures" / "ops_cases"


def load_sample_table() -> dict:
    with open(FIXTURES_DIR / "sample_table.json", "r", encoding="utf-8") as file:
        return json.load(file)


class TestTableEngineV2:
    def setup_method(self):
        self.engine = TableEngineV2()
        self.document = TableDocument.from_dict(load_sample_table())

    def add_typed_columns(self):
        self.document.columns.extend(
            [
                ColumnMeta(
                    id="col_date",
                    key="due_date",
                    title="截止日期",
                    type="date",
                ),
                ColumnMeta(
                    id="col_boolean",
                    key="approved",
                    title="已批准",
                    type="boolean",
                ),
                ColumnMeta(
                    id="col_select",
                    key="priority",
                    title="优先级",
                    type="select",
                    format={
                        "options": [
                            {"label": "高", "value": "high"},
                            {"label": "低", "value": "low"},
                        ]
                    },
                ),
            ]
        )
        self.document.column_order.extend(
            ["col_date", "col_boolean", "col_select"]
        )

    def test_apply_transaction_generates_applied_tx(self):
        tx = Transaction.from_dict({
            "id": "tx_update_income",
            "base_version": 1,
            "ops": [{
                "op": "update_cell",
                "target": {"by": "id", "value": "row_001"},
                "column_key": "income",
                "value": 12000,
            }],
            "meta": {
                "source": "human",
                "user_id": "u1",
                "request_id": "req_1",
                "timestamp": 1710000000,
            },
        })

        result = self.engine.apply_transaction(self.document, tx)

        assert result.ok is True
        assert result.document is not None
        assert result.applied_tx is not None
        assert result.document.version == 2

        updated_row = result.document.get_row_by_id("row_001")
        assert updated_row is not None
        assert updated_row.cells["income"] == 12000

        before = result.applied_tx.before.cells["row_001:income"]
        after = result.applied_tx.after.cells["row_001:income"]
        assert before.exists is True
        assert before.value == 10000
        assert after.exists is True
        assert after.value == 12000
        assert result.applied_tx.original_tx.write_set == ["cell:row_001:income"]

    def test_update_cell_normalizes_numeric_string_for_number_column(self):
        tx = Transaction.from_dict({
            "id": "tx_update_numeric_string",
            "base_version": 1,
            "ops": [{
                "op": "update_cell",
                "target": {"by": "id", "value": "row_001"},
                "column_key": "income",
                "value": "360",
            }],
        })

        result = self.engine.apply_transaction(self.document, tx)

        assert result.ok is True
        assert result.document is not None
        assert result.applied_tx is not None
        assert result.document.get_row_by_id("row_001").cells["income"] == 360
        assert isinstance(
            result.document.get_row_by_id("row_001").cells["income"],
            int,
        )
        assert result.applied_tx.original_tx.ops[0].params["value"] == 360

    def test_batch_update_and_add_row_normalize_number_values(self):
        tx = Transaction.from_dict({
            "id": "tx_normalize_multiple_number_values",
            "base_version": 1,
            "ops": [
                {
                    "op": "batch_update",
                    "updates": [
                        {
                            "target": {"by": "id", "value": "row_001"},
                            "column_key": "income",
                            "value": "410.5",
                        },
                        {
                            "target": {"by": "id", "value": "row_002"},
                            "column_key": "expense",
                            "value": "200",
                        },
                    ],
                },
                {
                    "op": "add_row",
                    "row_id": "row_numeric_string",
                    "cells": {
                        "item": "测试",
                        "income": "500",
                        "expense": "20.25",
                    },
                },
            ],
        })

        result = self.engine.apply_transaction(self.document, tx)

        assert result.ok is True
        assert result.document is not None
        assert result.applied_tx is not None
        assert result.document.get_row_by_id("row_001").cells["income"] == 410.5
        assert result.document.get_row_by_id("row_002").cells["expense"] == 200
        added_row = result.document.get_row_by_id("row_numeric_string")
        assert added_row is not None
        assert added_row.cells == {
            "item": "测试",
            "income": 500,
            "expense": 20.25,
        }
        normalized_ops = result.applied_tx.original_tx.ops
        assert normalized_ops[0].params["updates"][0]["value"] == 410.5
        assert normalized_ops[0].params["updates"][1]["value"] == 200
        assert normalized_ops[1].params["cells"]["income"] == 500
        assert normalized_ops[1].params["cells"]["expense"] == 20.25

    def test_invalid_number_value_rejects_transaction_atomically(self):
        tx = Transaction.from_dict({
            "id": "tx_invalid_number_value",
            "base_version": 1,
            "ops": [
                {
                    "op": "update_cell",
                    "target": {"by": "id", "value": "row_001"},
                    "column_key": "item",
                    "value": "已修改",
                },
                {
                    "op": "update_cell",
                    "target": {"by": "id", "value": "row_001"},
                    "column_key": "income",
                    "value": "not-a-number",
                },
            ],
        })

        result = self.engine.apply_transaction(self.document, tx)

        assert result.ok is False
        assert result.document is None
        assert result.error is not None
        assert "无法转换为 number" in result.error["reason"]
        assert self.document.get_row_by_id("row_001").cells["item"] == "工资"
        assert self.document.get_row_by_id("row_001").cells["income"] == 10000

    @pytest.mark.parametrize(
        "invalid_value",
        [
            float("nan"),
            float("inf"),
            float("-inf"),
            "NaN",
            "Infinity",
            "-Infinity",
            "1e9999",
        ],
    )
    def test_non_finite_number_values_are_rejected_atomically(self, invalid_value):
        tx = Transaction.from_dict(
            {
                "id": "tx_non_finite_number",
                "base_version": 1,
                "ops": [
                    {
                        "op": "update_cell",
                        "target": {"by": "id", "value": "row_001"},
                        "column_key": "item",
                        "value": "must-not-persist",
                    },
                    {
                        "op": "update_cell",
                        "target": {"by": "id", "value": "row_001"},
                        "column_key": "income",
                        "value": invalid_value,
                    },
                ],
            }
        )

        result = self.engine.apply_transaction(self.document, tx)

        assert result.ok is False
        assert result.document is None
        assert self.document.get_row_by_id("row_001").cells["item"] != "must-not-persist"
        assert self.document.get_row_by_id("row_001").cells["income"] == 10000

    def test_blank_and_large_finite_number_values_have_explicit_semantics(self):
        blank_tx = Transaction.from_dict(
            {
                "id": "tx_blank_number",
                "base_version": 1,
                "ops": [
                    {
                        "op": "update_cell",
                        "target": {"by": "id", "value": "row_001"},
                        "column_key": "income",
                        "value": "   ",
                    }
                ],
            }
        )
        blank_result = self.engine.apply_transaction(self.document, blank_tx)

        assert blank_result.ok is True
        assert "income" not in blank_result.document.get_row_by_id("row_001").cells

        large_tx = Transaction.from_dict(
            {
                "id": "tx_large_finite_number",
                "base_version": 2,
                "ops": [
                    {
                        "op": "update_cell",
                        "target": {"by": "id", "value": "row_001"},
                        "column_key": "income",
                        "value": "1e308",
                    }
                ],
            }
        )
        large_result = self.engine.apply_transaction(blank_result.document, large_tx)

        assert large_result.ok is True
        assert large_result.document.get_row_by_id("row_001").cells["income"] == 1e308

    def test_date_boolean_and_select_values_are_normalized(self):
        self.add_typed_columns()
        tx = Transaction.from_dict(
            {
                "id": "tx_normalize_typed_values",
                "base_version": 1,
                "ops": [
                    {
                        "op": "batch_update",
                        "updates": [
                            {
                                "target": {"by": "id", "value": "row_001"},
                                "column_key": "due_date",
                                "value": " 2026-07-26 ",
                            },
                            {
                                "target": {"by": "id", "value": "row_001"},
                                "column_key": "approved",
                                "value": "yes",
                            },
                            {
                                "target": {"by": "id", "value": "row_001"},
                                "column_key": "priority",
                                "value": "高",
                            },
                        ],
                    },
                    {
                        "op": "add_row",
                        "row_id": "row_typed_values",
                        "cells": {
                            "item": "类型测试",
                            "due_date": "2026-08-01",
                            "approved": 0,
                            "priority": "LOW",
                        },
                    },
                ],
            }
        )

        result = self.engine.apply_transaction(self.document, tx)

        assert result.ok is True
        first_row = result.document.get_row_by_id("row_001")
        assert first_row.cells["due_date"] == "2026-07-26"
        assert first_row.cells["approved"] is True
        assert first_row.cells["priority"] == "high"
        added_row = result.document.get_row_by_id("row_typed_values")
        assert added_row.cells["due_date"] == "2026-08-01"
        assert added_row.cells["approved"] is False
        assert added_row.cells["priority"] == "low"
        normalized_updates = result.applied_tx.original_tx.ops[0].params["updates"]
        assert [update["value"] for update in normalized_updates] == [
            "2026-07-26",
            True,
            "high",
        ]

    @pytest.mark.parametrize(
        ("column_key", "invalid_value", "reason"),
        [
            ("due_date", "2026-02-30", "ISO 日期"),
            ("approved", "maybe", "boolean"),
            ("priority", "urgent", "select 允许值"),
        ],
    )
    def test_invalid_typed_value_rejects_transaction_atomically(
        self,
        column_key,
        invalid_value,
        reason,
    ):
        self.add_typed_columns()
        tx = Transaction.from_dict(
            {
                "id": f"tx_invalid_{column_key}",
                "base_version": 1,
                "ops": [
                    {
                        "op": "update_cell",
                        "target": {"by": "id", "value": "row_001"},
                        "column_key": "item",
                        "value": "不应保留",
                    },
                    {
                        "op": "update_cell",
                        "target": {"by": "id", "value": "row_001"},
                        "column_key": column_key,
                        "value": invalid_value,
                    },
                ],
            }
        )

        result = self.engine.apply_transaction(self.document, tx)

        assert result.ok is False
        assert result.document is None
        assert reason in result.error["reason"]
        assert self.document.get_row_by_id("row_001").cells["item"] == "工资"

    def test_reverse_transaction_restores_original_value(self):
        tx = Transaction.from_dict({
            "id": "tx_update_expense",
            "base_version": 1,
            "ops": [{
                "op": "update_cell",
                "target": {"by": "id", "value": "row_002"},
                "column_key": "expense",
                "value": 3500,
            }],
        })

        forward = self.engine.apply_transaction(self.document, tx)
        assert forward.ok is True
        assert forward.document is not None
        assert forward.applied_tx is not None

        reverse_tx = self.engine.generate_reverse_transaction(
            forward.applied_tx,
            base_version=forward.document.version,
        )
        reverse = self.engine.apply_transaction(forward.document, reverse_tx)

        assert reverse.ok is True
        assert reverse.document is not None
        restored_row = reverse.document.get_row_by_id("row_002")
        assert restored_row is not None
        assert restored_row.cells["expense"] == 3000

    def test_reverse_transaction_can_clear_newly_created_cell(self):
        tx = Transaction.from_dict({
            "id": "tx_create_missing_cell",
            "base_version": 1,
            "ops": [{
                "op": "update_cell",
                "target": {"by": "id", "value": "row_001"},
                "column_key": "balance",
                "value": 9999,
            }],
        })

        original_row = self.document.get_row_by_id("row_001")
        assert original_row is not None
        assert "balance" not in original_row.cells

        forward = self.engine.apply_transaction(self.document, tx)
        assert forward.ok is True
        assert forward.document is not None
        assert forward.applied_tx is not None

        reverse_tx = self.engine.generate_reverse_transaction(
            forward.applied_tx,
            base_version=forward.document.version,
        )
        reverse = self.engine.apply_transaction(forward.document, reverse_tx)

        assert reverse.ok is True
        assert reverse.document is not None
        restored_row = reverse.document.get_row_by_id("row_001")
        assert restored_row is not None
        assert "balance" not in restored_row.cells

    def test_apply_history_replays_applied_transactions(self):
        tx1 = Transaction.from_dict({
            "id": "tx_1",
            "base_version": 1,
            "ops": [{
                "op": "update_cell",
                "target": {"by": "id", "value": "row_001"},
                "column_key": "income",
                "value": 12000,
            }],
        })
        result1 = self.engine.apply_transaction(self.document, tx1)
        assert result1.ok is True

        tx2 = Transaction.from_dict({
            "id": "tx_2",
            "base_version": 2,
            "ops": [{
                "op": "update_cell",
                "target": {"by": "id", "value": "row_003"},
                "column_key": "expense",
                "value": 1800,
            }],
        })
        result2 = self.engine.apply_transaction(result1.document, tx2)
        assert result2.ok is True

        replayed = self.engine.apply_history(
            TableDocument.from_dict(load_sample_table()),
            [result1.applied_tx, result2.applied_tx],
        )

        row1 = replayed.get_row_by_id("row_001")
        row3 = replayed.get_row_by_id("row_003")
        assert row1 is not None
        assert row3 is not None
        assert row1.cells["income"] == 12000
        assert row3.cells["expense"] == 1800
        assert replayed.version == 3

    def test_version_conflict(self):
        tx = Transaction.from_dict({
            "id": "tx_conflict",
            "base_version": 0,
            "ops": [{
                "op": "update_cell",
                "target": {"by": "id", "value": "row_001"},
                "column_key": "income",
                "value": 1,
            }],
        })

        result = self.engine.apply_transaction(self.document, tx)

        assert result.ok is False
        assert result.error is not None
        assert result.error["type"] == "conflict"

    def test_convenience_apply_transaction_with_dict(self):
        result = apply_transaction(
            load_sample_table(),
            {
                "id": "tx_dict",
                "base_version": 1,
                "ops": [{
                    "op": "update_cell",
                    "target": {"by": "index", "value": 0},
                    "column_key": "income",
                    "value": 12345,
                }],
            },
        )

        assert result.ok is True
        assert result.document is not None
        row = result.document.get_row_by_id("row_001")
        assert row is not None
        assert row.cells["income"] == 12345

    def test_add_row_and_reverse_transaction(self):
        tx = Transaction.from_dict({
            "id": "tx_add_row",
            "base_version": 1,
            "ops": [{
                "op": "add_row",
                "cells": {
                    "item": "奖金",
                    "income": 5000,
                    "expense": 0,
                },
            }],
        })

        forward = self.engine.apply_transaction(self.document, tx)
        assert forward.ok is True
        assert forward.document is not None
        assert forward.applied_tx is not None
        assert len(forward.document.rows) == 4
        assert forward.applied_tx.original_tx.write_set == [
            f"row:{forward.applied_tx.original_tx.ops[0].params['row_id']}"
        ]

        created_row_id = forward.applied_tx.original_tx.ops[0].params["row_id"]
        created_row = forward.document.get_row_by_id(created_row_id)
        assert created_row is not None
        assert created_row.cells["income"] == 5000

        reverse_tx = self.engine.generate_reverse_transaction(
            forward.applied_tx,
            base_version=forward.document.version,
        )
        reverse = self.engine.apply_transaction(forward.document, reverse_tx)

        assert reverse.ok is True
        assert reverse.document is not None
        assert reverse.document.get_row_by_id(created_row_id) is None
        assert len(reverse.document.rows) == 3

    def test_batch_update_and_reverse_transaction(self):
        tx = Transaction.from_dict({
            "id": "tx_batch_update",
            "base_version": 1,
            "ops": [{
                "op": "batch_update",
                "updates": [
                    {
                        "target": {"by": "id", "value": "row_001"},
                        "column_key": "income",
                        "value": 15000,
                    },
                    {
                        "target": {"by": "id", "value": "row_002"},
                        "column_key": "expense",
                        "value": 3600,
                    },
                ],
            }],
        })

        forward = self.engine.apply_transaction(self.document, tx)
        assert forward.ok is True
        assert forward.document is not None
        assert forward.applied_tx is not None
        assert forward.applied_tx.original_tx.write_set == [
            "cell:row_001:income",
            "cell:row_002:expense",
        ]

        row1 = forward.document.get_row_by_id("row_001")
        row2 = forward.document.get_row_by_id("row_002")
        assert row1 is not None
        assert row2 is not None
        assert row1.cells["income"] == 15000
        assert row2.cells["expense"] == 3600

        reverse_tx = self.engine.generate_reverse_transaction(
            forward.applied_tx,
            base_version=forward.document.version,
        )
        reverse = self.engine.apply_transaction(forward.document, reverse_tx)

        assert reverse.ok is True
        assert reverse.document is not None
        restored_row1 = reverse.document.get_row_by_id("row_001")
        restored_row2 = reverse.document.get_row_by_id("row_002")
        assert restored_row1 is not None
        assert restored_row2 is not None
        assert restored_row1.cells["income"] == 10000
        assert restored_row2.cells["expense"] == 3000

    def test_move_row_and_reverse_transaction(self):
        tx = Transaction.from_dict({
            "id": "tx_move_row",
            "base_version": 1,
            "ops": [{
                "op": "move_row",
                "target": {"by": "id", "value": "row_001"},
                "after": {"by": "id", "value": "row_003"},
            }],
        })

        forward = self.engine.apply_transaction(self.document, tx)
        assert forward.ok is True
        assert forward.document is not None
        assert forward.applied_tx is not None
        assert forward.applied_tx.original_tx.write_set == ["row_order", "row:row_001"]
        assert [row.id for row in forward.document.rows] == ["row_002", "row_003", "row_001"]
        assert forward.applied_tx.before.row_order is not None
        assert forward.applied_tx.before.row_order.value == ["row_001", "row_002", "row_003"]

        reverse_tx = self.engine.generate_reverse_transaction(
            forward.applied_tx,
            base_version=forward.document.version,
        )
        reverse = self.engine.apply_transaction(forward.document, reverse_tx)

        assert reverse.ok is True
        assert reverse.document is not None
        assert [row.id for row in reverse.document.rows] == ["row_001", "row_002", "row_003"]

    def test_move_column_and_reverse_transaction(self):
        tx = Transaction.from_dict({
            "id": "tx_move_column",
            "base_version": 1,
            "ops": [{
                "op": "move_column",
                "target": {"by": "id", "value": "col_001"},
                "after": {"by": "id", "value": "col_004"},
            }],
        })

        forward = self.engine.apply_transaction(self.document, tx)
        assert forward.ok is True
        assert forward.document is not None
        assert forward.applied_tx is not None
        assert forward.document.column_order == ["col_002", "col_003", "col_004", "col_001"]
        assert forward.applied_tx.original_tx.write_set == ["column_order", "column:col_001"]
        assert forward.applied_tx.before.column_order is not None
        assert forward.applied_tx.before.column_order.value == ["col_001", "col_002", "col_003", "col_004"]

        reverse_tx = self.engine.generate_reverse_transaction(
            forward.applied_tx,
            base_version=forward.document.version,
        )
        reverse = self.engine.apply_transaction(forward.document, reverse_tx)

        assert reverse.ok is True
        assert reverse.document is not None
        assert reverse.document.column_order == ["col_001", "col_002", "col_003", "col_004"]

    def test_delete_column_and_reverse_transaction(self):
        tx = Transaction.from_dict({
            "id": "tx_delete_column",
            "base_version": 1,
            "ops": [{
                "op": "delete_column",
                "target": {"by": "id", "value": "col_002"},
            }],
        })

        forward = self.engine.apply_transaction(self.document, tx)
        assert forward.ok is True
        assert forward.document is not None
        assert forward.applied_tx is not None
        assert forward.document.get_column_by_id("col_002") is None
        assert forward.document.column_order == ["col_001", "col_003", "col_004"]
        assert forward.applied_tx.original_tx.write_set[:2] == ["column_order", "column:col_002"]
        for row in forward.document.rows:
            assert "income" not in row.cells

        reverse_tx = self.engine.generate_reverse_transaction(
            forward.applied_tx,
            base_version=forward.document.version,
        )
        reverse = self.engine.apply_transaction(forward.document, reverse_tx)

        assert reverse.ok is True
        assert reverse.document is not None
        restored_column = reverse.document.get_column_by_id("col_002")
        assert restored_column is not None
        assert reverse.document.column_order == ["col_001", "col_002", "col_003", "col_004"]
        restored_row = reverse.document.get_row_by_id("row_001")
        assert restored_row is not None
        assert restored_row.cells["income"] == 10000


class TestTableStoreV2:
    def setup_method(self):
        self.store = InMemoryTableStoreV2()
        self.table_id = "tv2_demo"
        self.store.save_initial_table(self.table_id, load_sample_table())

    def test_apply_transaction_appends_applied_tx_history(self):
        result = self.store.apply_transaction(
            self.table_id,
            {
                "id": "tx_store_1",
                "base_version": 1,
                "ops": [{
                    "op": "update_cell",
                    "target": {"by": "id", "value": "row_001"},
                    "column_key": "income",
                    "value": 13000,
                }],
            },
        )

        assert result.ok is True
        history = self.store.get_history(self.table_id)
        assert len(history) == 1
        assert history[0]["id"] == "tx_store_1"
        assert history[0]["before"]["cells"]["row_001:income"]["value"] == 10000
        assert history[0]["original_tx"]["write_set"] == ["cell:row_001:income"]

    def test_retry_same_transaction_id_is_idempotent(self):
        tx = {
            "id": "tx_retry_after_response_loss",
            "base_version": 1,
            "ops": [
                {
                    "op": "update_cell",
                    "target": {"by": "id", "value": "row_001"},
                    "column_key": "income",
                    "value": 13500,
                }
            ],
        }

        first = self.store.apply_transaction(self.table_id, tx)
        retry = self.store.apply_transaction(self.table_id, tx)

        assert first.ok is True
        assert retry.ok is True
        assert retry.document.version == 2
        assert retry.document.get_row_by_id("row_001").cells["income"] == 13500
        assert len(self.store.get_history(self.table_id)) == 1

    def test_reusing_transaction_id_for_different_payload_is_rejected(self):
        first = self.store.apply_transaction(
            self.table_id,
            {
                "id": "tx_reused_key",
                "base_version": 1,
                "ops": [
                    {
                        "op": "update_cell",
                        "target": {"by": "id", "value": "row_001"},
                        "column_key": "income",
                        "value": 13500,
                    }
                ],
            },
        )
        reused = self.store.apply_transaction(
            self.table_id,
            {
                "id": "tx_reused_key",
                "base_version": 1,
                "ops": [
                    {
                        "op": "update_cell",
                        "target": {"by": "id", "value": "row_001"},
                        "column_key": "income",
                        "value": 99999,
                    }
                ],
            },
        )

        assert first.ok is True
        assert reused.ok is False
        assert reused.error["type"] == "idempotency_key_reused"
        assert self.store.get_table(self.table_id)["version"] == 2
        assert self.store.get_table(self.table_id)["rows"][0]["cells"]["income"] == 13500

    def test_undo_last_is_append_only(self):
        first = self.store.apply_transaction(
            self.table_id,
            {
                "id": "tx_store_add_row",
                "base_version": 1,
                "ops": [{
                    "op": "add_row",
                    "cells": {
                        "item": "补贴",
                        "income": 800,
                        "expense": 0,
                    },
                }],
            },
        )
        assert first.ok is True
        assert first.document is not None

        undo = self.store.undo_last(self.table_id, tx_id="tx_store_add_row:undo")
        assert undo.ok is True

        history = self.store.get_history(self.table_id)
        assert len(history) == 2
        assert history[0]["id"] == "tx_store_add_row"
        assert history[1]["id"] == "tx_store_add_row:undo"

        current_table = self.store.get_table(self.table_id)
        assert current_table is not None
        assert len(current_table["rows"]) == 3

    def test_stale_write_conflict_contains_detail(self):
        first = self.store.apply_transaction(
            self.table_id,
            {
                "id": "tx_base",
                "base_version": 1,
                "ops": [{
                    "op": "update_cell",
                    "target": {"by": "id", "value": "row_001"},
                    "column_key": "income",
                    "value": 20000,
                }],
            },
        )
        assert first.ok is True

        conflict = self.store.apply_transaction(
            self.table_id,
            {
                "id": "tx_conflict_detail",
                "base_version": 1,
                "ops": [{
                    "op": "update_cell",
                    "target": {"by": "id", "value": "row_001"},
                    "column_key": "income",
                    "value": 15000,
                }],
            },
        )

        assert conflict.ok is False
        assert conflict.error is not None
        assert conflict.error["type"] == "conflict"
        assert conflict.error["reason"] == "write_conflict"
        assert conflict.error["detail"]["attemptedWriteSet"] == ["cell:row_001:income"]
        assert conflict.error["detail"]["overlappingWriteSet"] == ["cell:row_001:income"]
        assert conflict.error["detail"]["conflictingTxIds"] == ["tx_base"]

    def test_read_write_conflict_contains_detail(self):
        first = self.store.apply_transaction(
            self.table_id,
            {
                "id": "tx_rw_base",
                "base_version": 1,
                "ops": [{
                    "op": "update_cell",
                    "target": {"by": "id", "value": "row_001"},
                    "column_key": "income",
                    "value": 22000,
                }],
            },
        )
        assert first.ok is True

        conflict = self.store.apply_transaction(
            self.table_id,
            {
                "id": "tx_rw_conflict",
                "base_version": 1,
                "read_set": ["cell:row_001:income"],
                "ops": [{
                    "op": "update_cell",
                    "target": {"by": "id", "value": "row_001"},
                    "column_key": "item",
                    "value": "工资调整后",
                }],
            },
        )

        assert conflict.ok is False
        assert conflict.error is not None
        assert conflict.error["type"] == "conflict"
        assert conflict.error["reason"] == "read_write_conflict"
        assert conflict.error["detail"]["attemptedReadSet"] == ["cell:row_001:income"]
        assert conflict.error["detail"]["overlappingReadSet"] == ["cell:row_001:income"]
        assert conflict.error["detail"]["overlappingWriteSet"] == []

    def test_batch_update_history_contains_multiple_write_refs(self):
        result = self.store.apply_transaction(
            self.table_id,
            {
                "id": "tx_batch_history",
                "base_version": 1,
                "ops": [{
                    "op": "batch_update",
                    "updates": [
                        {
                            "target": {"by": "id", "value": "row_001"},
                            "column_key": "income",
                            "value": 16000,
                        },
                        {
                            "target": {"by": "id", "value": "row_003"},
                            "column_key": "expense",
                            "value": 1800,
                        },
                    ],
                }],
            },
        )

        assert result.ok is True
        history = self.store.get_history(self.table_id)
        assert history[-1]["original_tx"]["write_set"] == [
            "cell:row_001:income",
            "cell:row_003:expense",
        ]

    def test_move_row_history_contains_row_order_snapshot(self):
        result = self.store.apply_transaction(
            self.table_id,
            {
                "id": "tx_move_history",
                "base_version": 1,
                "ops": [{
                    "op": "move_row",
                    "target": {"by": "id", "value": "row_001"},
                    "after": {"by": "id", "value": "row_003"},
                }],
            },
        )

        assert result.ok is True
        history = self.store.get_history(self.table_id)
        assert history[-1]["original_tx"]["write_set"] == ["row_order", "row:row_001"]
        assert history[-1]["before"]["row_order"]["value"] == ["row_001", "row_002", "row_003"]

    def test_move_column_history_contains_column_order_snapshot(self):
        result = self.store.apply_transaction(
            self.table_id,
            {
                "id": "tx_move_column_history",
                "base_version": 1,
                "ops": [{
                    "op": "move_column",
                    "target": {"by": "id", "value": "col_001"},
                    "after": {"by": "id", "value": "col_004"},
                }],
            },
        )

        assert result.ok is True
        history = self.store.get_history(self.table_id)
        assert history[-1]["original_tx"]["write_set"] == ["column_order", "column:col_001"]
        assert history[-1]["before"]["column_order"]["value"] == ["col_001", "col_002", "col_003", "col_004"]

    def test_delete_column_history_contains_column_and_cell_snapshots(self):
        result = self.store.apply_transaction(
            self.table_id,
            {
                "id": "tx_delete_column_history",
                "base_version": 1,
                "ops": [{
                    "op": "delete_column",
                    "target": {"by": "id", "value": "col_002"},
                }],
            },
        )

        assert result.ok is True
        history = self.store.get_history(self.table_id)
        latest = history[-1]
        assert latest["original_tx"]["write_set"][:2] == ["column_order", "column:col_002"]
        assert latest["before"]["columns"]["col_002"]["value"]["key"] == "income"
        assert latest["before"]["cells"]["row_001:income"]["value"] == 10000

    def test_replay_table_rebuilds_current_state(self):
        update = self.store.apply_transaction(
            self.table_id,
            {
                "id": "tx_replay_update",
                "base_version": 1,
                "ops": [{
                    "op": "batch_update",
                    "updates": [
                        {
                            "target": {"by": "id", "value": "row_001"},
                            "column_key": "income",
                            "value": 14000,
                        },
                        {
                            "target": {"by": "id", "value": "row_002"},
                            "column_key": "expense",
                            "value": 3200,
                        },
                    ],
                }],
            },
        )
        assert update.ok is True

        move = self.store.apply_transaction(
            self.table_id,
            {
                "id": "tx_replay_move",
                "base_version": 2,
                "ops": [{
                    "op": "move_row",
                    "target": {"by": "id", "value": "row_001"},
                    "after": {"by": "id", "value": "row_003"},
                }],
            },
        )
        assert move.ok is True

        replayed = self.store.replay_table(self.table_id)
        current = self.store.get_table(self.table_id)

        assert replayed is not None
        assert current is not None
        assert replayed == current
