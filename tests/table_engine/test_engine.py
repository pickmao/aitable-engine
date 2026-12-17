"""
tests.table_engine.test_engine — 引擎单测

测试 TableEngine 的核心功能。
"""

import pytest
import json
from pathlib import Path

from app.table_engine import (
    TableEngine,
    TableDocument,
    Transaction,
    Op,
    apply_tx,
    RevisionConflictError,
    ResolveTargetError,
    OpExecutionError,
)


# 加载测试数据
FIXTURES_DIR = Path(__file__).parent.parent / "fixtures" / "ops_cases"


def load_sample_table() -> dict:
    with open(FIXTURES_DIR / "sample_table.json", "r", encoding="utf-8") as f:
        return json.load(f)


class TestTableEngine:
    """TableEngine 核心测试"""

    @pytest.fixture
    def engine(self):
        return TableEngine()

    @pytest.fixture
    def sample_document(self):
        return TableDocument.from_dict(load_sample_table())

    def test_apply_tx_success(self, engine, sample_document):
        """成功执行事务"""
        tx = Transaction.from_dict({
            "base_revision": 1,
            "ops": [
                {"op": "rename_column", "target": {"by": "name", "value": "结余"}, "name": "余额"}
            ]
        })

        result = engine.apply_tx(sample_document, tx)

        assert result.ok is True
        assert result.document is not None
        assert result.document.version == 2
        assert len(result.applied_ops) == 1

    def test_apply_tx_revision_conflict(self, engine, sample_document):
        """版本冲突"""
        tx = Transaction.from_dict({
            "base_revision": 0,  # 当前版本是 1
            "ops": [{"op": "rename_column", "target": {"by": "name", "value": "结余"}, "name": "余额"}]
        })

        result = engine.apply_tx(sample_document, tx)

        assert result.ok is False
        assert result.error is not None
        assert result.error.get("type") == "conflict"
        assert result.error.get("base_revision") == 0
        assert result.error.get("current_revision") == 1

    def test_apply_tx_partial_failure_should_not_commit(self, engine, sample_document):
        """部分失败不应提交任何修改"""
        # 先复制一份原始文档用于对比
        original_version = sample_document.version
        original_col_count = len(sample_document.columns)

        # 第一个 op 合法，第二个 op 非法（删除不存在的列）
        tx = Transaction.from_dict({
            "base_revision": 1,
            "ops": [
                {"op": "rename_column", "target": {"by": "name", "value": "结余"}, "name": "余额"},
                {"op": "delete_column", "target": {"by": "key", "value": "nonexistent"}},
            ]
        })

        result = engine.apply_tx(sample_document, tx)

        assert result.ok is False
        # 原文档不应被修改
        assert sample_document.version == original_version
        assert len(sample_document.columns) == original_col_count

    def test_apply_tx_multiple_ops(self, engine, sample_document):
        """执行多个 ops"""
        tx = Transaction.from_dict({
            "base_revision": 1,
            "ops": [
                {"op": "rename_column", "target": {"by": "name", "value": "结余"}, "name": "余额"},
                {"op": "add_column", "column": {"key": "note", "title": "备注", "type": "text"}},
                {"op": "add_row", "cells": {"item": "测试", "income": 100, "expense": 50}},
            ]
        })

        result = engine.apply_tx(sample_document, tx)

        assert result.ok is True
        assert len(result.applied_ops) == 3
        assert result.document.version == 2

        # 验证列已添加
        note_col = next((c for c in result.document.columns if c.key == "note"), None)
        assert note_col is not None

        # 验证行已添加
        assert len(result.document.rows) == 4  # 原有 3 行 + 新增 1 行

    def test_resolve_target_ambiguous(self, engine, sample_document):
        """目标解析多候选"""
        # 添加一个同名列
        from app.table_engine import ColumnMeta
        sample_document.columns.append(ColumnMeta(
            id="col_005",
            key="balance2",
            title="结余",
            type="number",
        ))
        sample_document.column_order.append("col_005")

        tx = Transaction.from_dict({
            "base_revision": 1,
            "ops": [
                {"op": "rename_column", "target": {"by": "name", "value": "结余"}, "name": "余额"}
            ]
        })

        result = engine.apply_tx(sample_document, tx)

        assert result.ok is False
        assert result.error is not None
        assert result.error.get("type") == "clarify"
        assert len(result.error.get("candidates", [])) >= 2

    def test_unsupported_op_type(self, engine, sample_document):
        """不支持的操作类型"""
        tx = Transaction.from_dict({
            "base_revision": 1,
            "ops": [{"op": "invalid_op"}]
        })

        result = engine.apply_tx(sample_document, tx)

        assert result.ok is False
        assert "不支持" in result.error.get("message", "")


class TestApplyTxConvenience:
    """便捷入口测试"""

    def test_apply_tx_with_dict_input(self):
        """支持 dict 输入"""
        table = load_sample_table()
        tx_dict = {
            "base_revision": 1,
            "ops": [{"op": "rename_column", "target": {"by": "name", "value": "结余"}, "name": "余额"}]
        }

        result = apply_tx(table, tx_dict)

        assert result.ok is True
        assert result.document is not None

    def test_apply_tx_result_to_dict(self):
        """结果可序列化为 dict"""
        table = load_sample_table()
        tx_dict = {
            "base_revision": 1,
            "ops": [{"op": "add_row", "cells": {"item": "测试"}}]
        }

        result = apply_tx(table, tx_dict)
        result_dict = result.to_dict()

        assert result_dict["ok"] is True
        assert "table" in result_dict
        assert "appliedOps" in result_dict


class TestVersionSemantics:
    """版本语义测试（P1-02 验证）"""

    @pytest.fixture
    def engine(self):
        return TableEngine()

    @pytest.fixture
    def document(self):
        return TableDocument.from_dict(load_sample_table())

    def test_version_increments_on_success(self, engine, document):
        """成功执行事务后版本号递增"""
        original_version = document.version

        tx = Transaction.from_dict({
            "base_revision": original_version,
            "ops": [{"op": "rename_column", "target": {"by": "key", "value": "balance"}, "name": "余额"}]
        })

        result = engine.apply_tx(document, tx)

        assert result.ok is True
        assert result.document.version == original_version + 1

    def test_version_unchanged_on_conflict(self, engine, document):
        """版本冲突时原文档版本不变"""
        original_version = document.version

        # 使用错误的 base_revision
        tx = Transaction.from_dict({
            "base_revision": 0,  # 当前版本是 1
            "ops": [{"op": "rename_column", "target": {"by": "key", "value": "balance"}, "name": "余额"}]
        })

        result = engine.apply_tx(document, tx)

        assert result.ok is False
        assert result.error.get("type") == "conflict"
        # 原文档版本不变
        assert document.version == original_version

    def test_version_unchanged_on_validation_error(self, engine, document):
        """校验失败时原文档版本不变"""
        original_version = document.version

        # 添加重复 key 的列（会导致校验失败）
        tx = Transaction.from_dict({
            "base_revision": original_version,
            "ops": [{"op": "add_column", "column": {"key": "balance", "title": "重复", "type": "text"}}]
        })

        result = engine.apply_tx(document, tx)

        # 执行会失败（key 重复）
        assert result.ok is False
        assert document.version == original_version

    def test_multiple_transactions_version_sequence(self, engine, document):
        """多次事务版本号顺序递增"""
        current_doc = document
        version = document.version

        for i in range(3):
            tx = Transaction.from_dict({
                "base_revision": version,
                "ops": [{"op": "add_row", "cells": {"item": f"row_{i+1}"}}]
            })
            result = engine.apply_tx(current_doc, tx)

            assert result.ok is True
            # 更新为下一个事务使用的文档
            current_doc = result.document
            version = result.document.version
            assert version == document.version + i + 1


class TestAllOps:
    """所有操作类型测试"""

    @pytest.fixture
    def engine(self):
        return TableEngine()

    @pytest.fixture
    def document(self):
        return TableDocument.from_dict(load_sample_table())

    def test_op_rename_column(self, engine, document):
        """rename_column"""
        tx = Transaction.from_dict({
            "base_revision": 1,
            "ops": [{"op": "rename_column", "target": {"by": "key", "value": "balance"}, "name": "余额"}]
        })
        result = engine.apply_tx(document, tx)
        assert result.ok is True
        col = next(c for c in result.document.columns if c.key == "balance")
        assert col.title == "余额"

    def test_op_add_column(self, engine, document):
        """add_column"""
        tx = Transaction.from_dict({
            "base_revision": 1,
            "ops": [{"op": "add_column", "column": {"key": "new_col", "title": "新列", "type": "text"}}]
        })
        result = engine.apply_tx(document, tx)
        assert result.ok is True
        assert any(c.key == "new_col" for c in result.document.columns)

    def test_op_delete_column(self, engine, document):
        """delete_column"""
        tx = Transaction.from_dict({
            "base_revision": 1,
            "ops": [{"op": "delete_column", "target": {"by": "key", "value": "balance"}}]
        })
        result = engine.apply_tx(document, tx)
        assert result.ok is True
        assert not any(c.key == "balance" for c in result.document.columns)

    def test_op_move_column(self, engine, document):
        """move_column"""
        tx = Transaction.from_dict({
            "base_revision": 1,
            "ops": [{"op": "move_column", "target": {"by": "key", "value": "balance"}, "after": {"by": "key", "value": "item"}}]
        })
        result = engine.apply_tx(document, tx)
        assert result.ok is True
        order = result.document.column_order
        item_idx = order.index(next(c.id for c in result.document.columns if c.key == "item"))
        balance_idx = order.index(next(c.id for c in result.document.columns if c.key == "balance"))
        assert balance_idx == item_idx + 1

    def test_op_set_column_type(self, engine, document):
        """set_column_type"""
        tx = Transaction.from_dict({
            "base_revision": 1,
            "ops": [{"op": "set_column_type", "target": {"by": "key", "value": "income"}, "type": "number", "format": {"decimals": 0}}]
        })
        result = engine.apply_tx(document, tx)
        assert result.ok is True
        col = next(c for c in result.document.columns if c.key == "income")
        assert col.format.get("decimals") == 0

    def test_op_update_column(self, engine, document):
        """update_column"""
        tx = Transaction.from_dict({
            "base_revision": 1,
            "ops": [{"op": "update_column", "target": {"by": "key", "value": "item"}, "required": False}]
        })
        result = engine.apply_tx(document, tx)
        assert result.ok is True
        col = next(c for c in result.document.columns if c.key == "item")
        assert col.required is False

    def test_op_add_row(self, engine, document):
        """add_row"""
        original_count = len(document.rows)
        tx = Transaction.from_dict({
            "base_revision": 1,
            "ops": [{"op": "add_row", "cells": {"item": "测试行"}}]
        })
        result = engine.apply_tx(document, tx)
        assert result.ok is True
        assert len(result.document.rows) == original_count + 1

    def test_op_delete_row(self, engine, document):
        """delete_row"""
        original_count = len(document.rows)
        tx = Transaction.from_dict({
            "base_revision": 1,
            "ops": [{"op": "delete_row", "target": {"by": "index", "value": 0}}]
        })
        result = engine.apply_tx(document, tx)
        assert result.ok is True
        assert len(result.document.rows) == original_count - 1

    def test_op_update_meta(self, engine, document):
        """update_meta"""
        tx = Transaction.from_dict({
            "base_revision": 1,
            "ops": [{"op": "update_meta", "name": "新表名", "description": "新描述"}]
        })
        result = engine.apply_tx(document, tx)
        assert result.ok is True
        assert result.document.meta.name == "新表名"
        assert result.document.meta.description == "新描述"


class TestNewOps:
    """新增 Op 测试： update_cell, move_row, bulk_delete_row"""

    @pytest.fixture
    def engine(self):
        return TableEngine()

    @pytest.fixture
    def document(self):
        return TableDocument.from_dict(load_sample_table())

    # ──────────────────── update_cell 测试 ────────────────────

    def test_update_cell_success(self, engine, document):
        """正常更新单元格"""
        # 跻加一行用于测试
        from app.table_engine import RowData
        test_row = RowData(id="row_test", cells={"item": "测试项", "income": 100})
        document.rows.append(test_row)

        tx = Transaction.from_dict({
            "base_revision": 1,
            "ops": [{
                "op": "update_cell",
                "target": {"by": "id", "value": "row_test"},
                "column_key": "income",
                "value": 8888,
            }]
        })

        result = engine.apply_tx(document, tx)

        assert result.ok is True
        assert result.document is not None
        assert result.document.version == 2
        assert len(result.applied_ops) == 1
        # 风险: 检查单元格值已更新
        updated_row = next(r for r in result.document.rows if r.id == "row_test")
        assert updated_row is not None
        assert updated_row.cells.get("income") == 8888
        # 检查 AppliedOp 包含 oldValue
        assert result.applied_ops[0].changes.get("oldValue") == 100

    def test_update_cell_clear_value(self, engine, document):
        """value=None 时清空单元格"""
        from app.table_engine import RowData
        test_row = RowData(id="row_test", cells={"item": "测试项", "income": 100})
        document.rows.append(test_row)

        tx = Transaction.from_dict({
            "base_revision": 1,
            "ops": [{
                "op": "update_cell",
                "target": {"by": "id", "value": "row_test"},
                "column_key": "income",
                "value": None,
            }]
        })

        result = engine.apply_tx(document, tx)

        assert result.ok is True
        updated_row = next(r for r in result.document.rows if r.id == "row_test")
        assert updated_row is not None
        assert "income" not in updated_row.cells

    def test_update_cell_row_not_found(self, engine, document):
        """目标行不存在"""
        tx = Transaction.from_dict({
            "base_revision": 1,
            "ops": [{
                "op": "update_cell",
                "target": {"by": "id", "value": "nonexistent_row"},
                "column_key": "income",
                "value": 100,
            }]
        })

        result = engine.apply_tx(document, tx)

        assert result.ok is False

        assert result.error is not None

    def test_update_cell_column_not_found(self, engine, document):
        """column_key 不存在"""
        tx = Transaction.from_dict({
            "base_revision": 1,
            "ops": [{
                "op": "update_cell",
                "target": {"by": "index", "value": 0},
                "column_key": "nonexistent_column",
                "value": 100,
            }]
        })

        result = engine.apply_tx(document, tx)

        assert result.ok is False

    def test_update_cell_missing_params(self, engine, document):
        """缺少 column_key 参数"""
        tx = Transaction.from_dict({
            "base_revision": 1,
            "ops": [{
                "op": "update_cell",
                "target": {"by": "index", "value": 0},
                "value": 100,
            }]
        })

        result = engine.apply_tx(document, tx)

        assert result.ok is False

    # ──────────────────── move_row 测试 ────────────────────

    def test_move_row_after(self, engine, document):
        """移到某行之后"""
        # 确保至少有 3 行
        from app.table_engine import RowData
        if len(document.rows) < 3:
            for i in range(3 - len(document.rows)):
                document.rows.append(RowData(id=f"row_{i}", cells={}))

        original_ids = [r.id for r in document.rows]

        tx = Transaction.from_dict({
            "base_revision": 1,
            "ops": [{
                "op": "move_row",
                "target": {"by": "index", "value": 0},  # 移动第一行
                "after": {"by": "index", "value": 1},  # 到第二行之后
            }]
        })

        result = engine.apply_tx(document, tx)

        assert result.ok is True
        # 验证顺序变化: 原来的第 0 行移到第 2 行位置后 变成 [1, 2, 0]
        # rows[0] 保持不变, rows[1] 保持不变, rows[2] 是原来的 rows[0]
        assert result.document.rows[0].id == original_ids[1]
        assert result.document.rows[1].id == original_ids[2]
        assert result.document.rows[2].id == original_ids[0]

    def test_move_row_before(self, engine, document):
        """移到某行之前"""
        from app.table_engine import RowData
        if len(document.rows) < 3:
            for i in range(3 - len(document.rows)):
                document.rows.append(RowData(id=f"row_{i}", cells={}))

        original_ids = [r.id for r in document.rows]

        tx = Transaction.from_dict({
            "base_revision": 1,
            "ops": [{
                "op": "move_row",
                "target": {"by": "index", "value": 2},  # 移动第三行
                "before": {"by": "index", "value": 0},  # 到第一行之前
            }]
        })

        result = engine.apply_tx(document, tx)

        assert result.ok is True
        # 验证顺序变化: 原来的第 2 行应该在第 0 行位置
        assert result.document.rows[0].id == original_ids[2]

    def test_move_row_to_end(self, engine, document):
        """after/before 均为 None, 行移到末尾"""
        from app.table_engine import RowData
        if len(document.rows) < 2:
            document.rows.append(RowData(id="row_extra", cells={}))

        original_ids = [r.id for r in document.rows]

        tx = Transaction.from_dict({
            "base_revision": 1,
            "ops": [{
                "op": "move_row",
                "target": {"by": "index", "value": 0},  # 移动第一行
            }]
        })

        result = engine.apply_tx(document, tx)

        assert result.ok is True
        # 验证第一行移到了末尾
        assert result.document.rows[-1].id == original_ids[0]

    def test_move_row_not_found(self, engine, document):
        """目标行不存在"""
        tx = Transaction.from_dict({
            "base_revision": 1,
            "ops": [{
                "op": "move_row",
                "target": {"by": "id", "value": "nonexistent_row"},
            }]
        })

        result = engine.apply_tx(document, tx)

        assert result.ok is False

    # ──────────────────── bulk_delete_row 测试 ────────────────────

    def test_bulk_delete_row_by_id(self, engine, document):
        """按 id 批量删除"""
        from app.table_engine import RowData
        # 添加测试行
        document.rows.append(RowData(id="row_del1", cells={"item": "删除1"}))
        document.rows.append(RowData(id="row_del2", cells={"item": "删除2"}))

        original_count = len(document.rows)

        tx = Transaction.from_dict({
            "base_revision": 1,
            "ops": [{
                "op": "bulk_delete_row",
                "targets": [
                    {"by": "id", "value": "row_del1"},
                    {"by": "id", "value": "row_del2"},
                ]
            }]
        })

        result = engine.apply_tx(document, tx)

        assert result.ok is True
        assert len(result.document.rows) == original_count - 2
        assert result.applied_ops[0].changes.get("deletedCount") == 2

    def test_bulk_delete_row_by_index(self, engine, document):
        """按 index 批量删除（测试 index 漂移问题）"""
        from app.table_engine import RowData
        # 确保有至少 3 行
        while len(document.rows) < 3:
            document.rows.append(RowData(id=f"row_extra_{len(document.rows)}", cells={}))

        original_count = len(document.rows)
        original_ids = [r.id for r in document.rows]

        # 删除第 0 行和第 1 行
        tx = Transaction.from_dict({
            "base_revision": 1,
            "ops": [{
                "op": "bulk_delete_row",
                "targets": [
                    {"by": "index", "value": 0},
                    {"by": "index", "value": 1},
                ]
            }]
        })

        result = engine.apply_tx(document, tx)

        assert result.ok is True
        assert len(result.document.rows) == original_count - 2
        # 验证正确删除了前两行
        assert result.document.rows[0].id == original_ids[2]

    def test_bulk_delete_row_empty_targets(self, engine, document):
        """targets 为空"""
        tx = Transaction.from_dict({
            "base_revision": 1,
            "ops": [{
                "op": "bulk_delete_row",
                "targets": []
            }]
        })

        result = engine.apply_tx(document, tx)

        assert result.ok is False

    def test_bulk_delete_row_partial_not_found(self, engine, document):
        """其中一个 target 不存在, 整体事务失败"""
        from app.table_engine import RowData
        original_count = len(document.rows)

        tx = Transaction.from_dict({
            "base_revision": 1,
            "ops": [{
                "op": "bulk_delete_row",
                "targets": [
                    {"by": "index", "value": 0},
                    {"by": "id", "value": "nonexistent_row"},
                ]
            }]
        })

        result = engine.apply_tx(document, tx)

        assert result.ok is False
        # 原文档不应被修改
        assert len(document.rows) == original_count


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
