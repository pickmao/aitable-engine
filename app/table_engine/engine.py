"""
app.table_engine.engine — 表格事务执行引擎

核心功能：
- apply_tx: 执行事务，返回新文档和已执行操作列表
- apply_op: 执行单个操作

所有操作都是确定性的，不依赖 HTTP/LLM。
"""

from __future__ import annotations
import uuid
from copy import deepcopy
from typing import Any
from app.table_engine.schema import TableDocument, ColumnMeta, RowData, TableMeta
from app.table_engine.tx import Transaction, Op, AppliedOp, ApplyResult
from app.table_engine.target_resolver import (
    resolve_column,
    resolve_column_optional,
    resolve_row,
    resolve_row_optional,
)
from app.table_engine.errors import (
    RevisionConflictError,
    OpExecutionError,
    EngineError,
)
from app.table_engine.validator import validate_document


def _gen_col_id() -> str:
    """生成唯一的列 id"""
    return f"col_{uuid.uuid4().hex[:8]}"


def _gen_row_id() -> str:
    """生成唯一的行 id"""
    return f"row_{uuid.uuid4().hex[:8]}"


class TableEngine:
    """
    表格事务执行引擎。

    职责：
    - 执行事务（一组 ops)
    - 版本冲突检测
    - 结构校验
    - 不依赖任何外部服务（HTTP/LLM）
    """

    def apply_tx(
        self,
        document: TableDocument,
        tx: Transaction,
    ) -> ApplyResult:
        """
        执行事务。

        Args:
            document: 当前文档
            tx: 事务（包含 base_revision 和 ops）

        Returns:
            ApplyResult: 执行结果
        """
        # 1. 版本冲突检查
        if tx.base_revision != document.version:
            return ApplyResult(
                ok=False,
                error=RevisionConflictError(
                    base_revision=tx.base_revision,
                    current_revision=document.version,
                ).to_dict(),
            )

        # 2. 深拷贝文档（避免原地修改）
        new_doc = deepcopy(document)
        applied_ops: list[AppliedOp] = []

        # 3. 依次执行 ops
        for i, op in enumerate(tx.ops):
            try:
                applied = self._apply_single_op(op, new_doc, i)
                if applied:
                    applied_ops.append(applied)
            except EngineError as e:
                return ApplyResult(
                    ok=False,
                    applied_ops=applied_ops,
                    error=e.to_dict(),
                )
            except Exception as e:
                return ApplyResult(
                    ok=False,
                    applied_ops=applied_ops,
                    error=OpExecutionError(
                        op_type=op.op_type,
                        op_index=i,
                        reason=str(e),
                    ).to_dict(),
                )

        # 4. 推进版本
        new_doc.version += 1

        # 5. 结构校验
        ok, err_msg = validate_document(new_doc)
        if not ok:
            return ApplyResult(
                ok=False,
                applied_ops=applied_ops,
                error={
                    "type": "error",
                    "message": f"修改后表格结构不合法: {err_msg}",
                },
            )

        return ApplyResult(
            ok=True,
            document=new_doc,
            applied_ops=applied_ops,
        )

    def _apply_single_op(
        self,
        op: Op,
        document: TableDocument,
        op_index: int,
    ) -> AppliedOp | None:
        """执行单个操作"""
        handler = self._OP_HANDLERS.get(op.op_type)
        if handler is None:
            raise OpExecutionError(
                op_type=op.op_type,
                op_index=op_index,
                reason=f"不支持的操作类型: {op.op_type}",
            )
        return handler(self, op, document, op_index)

    # ──────────────────── rename_column ────────────────────

    def _op_rename_column(
        self,
        op: Op,
        document: TableDocument,
        op_index: int,
    ) -> AppliedOp:
        col = resolve_column(op.target, document)
        new_name = op.params.get("name", "")
        if not new_name:
            raise OpExecutionError(op.op_type, op_index, "缺少 name 参数")
        old_name = col.title
        col.title = new_name
        return AppliedOp(
            op_type="rename_column",
            target_id=col.id,
            changes={"oldName": old_name, "name": new_name},
        )
    # ──────────────────── add_column ────────────────────
    def _op_add_column(
        self,
        op: Op,
        document: TableDocument,
        op_index: int,
    ) -> AppliedOp:
        col_spec = op.params.get("column", {})
        if not col_spec.get("key") or not col_spec.get("type"):
            raise OpExecutionError(
                op.op_type, op_index, "column 必须包含 key 和 type"
            )
        # 检查 key 是否已存在
        existing_keys = {c.key for c in document.columns}
        if col_spec["key"] in existing_keys:
            raise OpExecutionError(
                op.op_type, op_index, f"列 key「{col_spec['key']}」已存在"
            )
        # 创建新列
        new_col = ColumnMeta(
            id=_gen_col_id(),
            key=col_spec["key"],
            title=col_spec.get("title", col_spec["key"]),
            type=col_spec["type"],
            format=col_spec.get("format"),
            required=col_spec.get("required"),
            expr=col_spec.get("expr"),
            result_type=col_spec.get("result_type"),
        )
        # 确定插入位置
        insert_idx = len(document.column_order)
        after_target = op.params.get("after")
        before_target = op.params.get("before")
        if after_target:
            after_col = resolve_column_optional(after_target, document)
            if after_col and after_col.id in document.column_order:
                insert_idx = document.column_order.index(after_col.id) + 1
        elif before_target:
            before_col = resolve_column_optional(before_target, document)
            if before_col and before_col.id in document.column_order:
                insert_idx = document.column_order.index(before_col.id)
        # 添加列
        document.columns.append(new_col)
        document.column_order.insert(insert_idx, new_col.id)
        return AppliedOp(
            op_type="add_column",
            target_id=new_col.id,
            changes={
                "column": {
                    "id": new_col.id,
                    "key": new_col.key,
                    "title": new_col.title,
                }
            },
        )
    # ──────────────────── delete_column ────────────────────
    def _op_delete_column(
        self,
        op: Op,
        document: TableDocument,
        op_index: int,
    ) -> AppliedOp:
        col = resolve_column(op.target, document)
        col_id = col.id
        col_key = col.key
        # 从 columns 和 columnOrder 中移除
        document.columns = [c for c in document.columns if c.id != col_id]
        document.column_order = [cid for cid in document.column_order if cid != col_id]
        # 从所有行中移除该列数据
        for row in document.rows:
            row.cells.pop(col_key, None)
        return AppliedOp(
            op_type="delete_column",
            target_id=col_id,
            changes={"deletedKey": col_key},
        )
    # ──────────────────── move_column ────────────────────
    def _op_move_column(
        self,
        op: Op,
        document: TableDocument,
        op_index: int,
    ) -> AppliedOp:
        col = resolve_column(op.target, document)
        col_id = col.id
        # 从当前位置移除
        if col_id in document.column_order:
            document.column_order.remove(col_id)
        # 确定新位置
        after_target = op.params.get("after")
        before_target = op.params.get("before")
        if after_target:
            after_col = resolve_column_optional(after_target, document)
            if after_col and after_col.id in document.column_order:
                idx = document.column_order.index(after_col.id) + 1
                document.column_order.insert(idx, col_id)
            else:
                document.column_order.append(col_id)
        elif before_target:
            before_col = resolve_column_optional(before_target, document)
            if before_col and before_col.id in document.column_order:
                idx = document.column_order.index(before_col.id)
                document.column_order.insert(idx, col_id)
            else:
                document.column_order.insert(0, col_id)
        else:
            document.column_order.append(col_id)
        return AppliedOp(
            op_type="move_column",
            target_id=col_id,
        )
    # ──────────────────── set_column_type ────────────────────
    def _op_set_column_type(
        self,
        op: Op,
        document: TableDocument,
        op_index: int,
    ) -> AppliedOp:
        col = resolve_column(op.target, document)
        new_type = op.params.get("type", "")
        if not new_type:
            raise OpExecutionError(op.op_type, op_index, "缺少 type 参数")
        old_type = col.type
        col.type = new_type
        # 更新可选属性
        if "format" in op.params:
            col.format = op.params["format"]
        if "expr" in op.params:
            col.expr = op.params["expr"]
        if "result_type" in op.params:
            col.result_type = op.params["result_type"]
        # 非公式类型时移除公式相关属性
        if new_type != "formula":
            col.expr = None
            col.result_type = None
        return AppliedOp(
            op_type="set_column_type",
            target_id=col.id,
            changes={"oldType": old_type, "type": new_type},
        )
    # ──────────────────── update_column ────────────────────
    def _op_update_column(
        self,
        op: Op,
        document: TableDocument,
        op_index: int,
    ) -> AppliedOp:
        col = resolve_column(op.target, document)
        updated_fields = []
        for field in ("title", "key", "required", "format"):
            if field in op.params:
                setattr(col, field, op.params[field])
                updated_fields.append(field)
        return AppliedOp(
            op_type="update_column",
            target_id=col.id,
            changes={"updatedFields": updated_fields},
        )
    # ──────────────────── add_row ────────────────────
    def _op_add_row(
        self,
        op: Op,
        document: TableDocument,
        op_index: int,
    ) -> AppliedOp:
        cells = op.params.get("cells", {})
        if not isinstance(cells, dict):
            raise OpExecutionError(op.op_type, op_index, "cells 必须是字典")
        new_row = RowData(id=_gen_row_id(), cells=cells)
        document.rows.append(new_row)
        return AppliedOp(
            op_type="add_row",
            target_id=new_row.id,
            changes={"rowId": new_row.id},
        )
    # ──────────────────── delete_row ────────────────────
    def _op_delete_row(
        self,
        op: Op,
        document: TableDocument,
        op_index: int,
    ) -> AppliedOp:
        row = resolve_row(op.target, document)
        row_id = row.id
        document.rows = [r for r in document.rows if r.id != row_id]
        return AppliedOp(
            op_type="delete_row",
            target_id=row_id,
        )
    # ──────────────────── update_meta ────────────────────
    def _op_update_meta(
        self,
        op: Op,
        document: TableDocument,
        op_index: int,
    ) -> AppliedOp:
        updated = []
        if "name" in op.params:
            document.meta.name = op.params["name"]
            updated.append("name")
        if "description" in op.params:
            document.meta.description = op.params["description"]
            updated.append("description")
        return AppliedOp(
            op_type="update_meta",
            changes={"updatedFields": updated},
        )
    # ──────────────────── update_cell ────────────────────
    def _op_update_cell(
        self,
        op: Op,
        document: TableDocument,
        op_index: int,
    ) -> AppliedOp:
        """更新单元格值"""
        # 1. 找到目标行
        row = resolve_row(op.target, document)
        # 2. 获取列 key
        column_key = op.params.get("column_key", "")
        if not column_key:
            raise OpExecutionError(op.op_type, op_index, "缺少 column_key 参数")
        # 3. 校验列 key 是否存在
        column_exists = any(c.key == column_key for c in document.columns)
        if not column_exists:
            raise OpExecutionError(op.op_type, op_index, f"列 key「{column_key}」不存在")
        # 4. 获取旧值并更新
        old_value = row.cells.get(column_key)
        value = op.params.get("value")
        if value is None:
            row.cells.pop(column_key, None)
        else:
            row.cells[column_key] = value
        return AppliedOp(
            op_type="update_cell",
            target_id=row.id,
            changes={"column_key": column_key, "oldValue": old_value, "value": value},
        )
    # ──────────────────── move_row ────────────────────
    def _op_move_row(
        self,
        op: Op,
        document: TableDocument,
        op_index: int,
    ) -> AppliedOp:
        """移动行顺序"""
        # 1. 找到目标行
        row = resolve_row(op.target, document)
        # 2. 从列表中移除
        document.rows.remove(row)
        # 3. 处理 after/before 参数
        after_target = op.params.get("after")
        before_target = op.params.get("before")
        if after_target:
            # after 优先
            after_row = resolve_row_optional(after_target, document)
            if after_row:
                idx = document.rows.index(after_row) + 1
                document.rows.insert(idx, row)
            else:
                document.rows.append(row)
        elif before_target:
            before_row = resolve_row_optional(before_target, document)
            if before_row:
                idx = document.rows.index(before_row)
                document.rows.insert(idx, row)
            else:
                document.rows.insert(0, row)
        else:
            document.rows.append(row)
        return AppliedOp(
            op_type="move_row",
            target_id=row.id,
        )
    # ──────────────────── bulk_delete_row ────────────────────
    def _op_bulk_delete_row(
        self,
        op: Op,
        document: TableDocument,
        op_index: int,
    ) -> AppliedOp:
        """批量删除行"""
        # 1. 获取 targets 列表
        targets_raw = op.params.get("targets", [])
        if not targets_raw:
            raise OpExecutionError(op.op_type, op_index, "缺少 targets 参数")
        # 2. 先收集所有要删除的行 id， 再统一删除（避免 index 漂移)
        ids_to_delete = set()
        for t in targets_raw:
            row = resolve_row(t, document)  # t 是 dict， resolve_row 支持 dict 输入
            ids_to_delete.add(row.id)
        document.rows = [r for r in document.rows if r.id not in ids_to_delete]
        return AppliedOp(
            op_type="bulk_delete_row",
            changes={"deletedCount": len(ids_to_delete), "deletedIds": list(ids_to_delete)},
        )
    # 操作处理器映射
    _OP_HANDLERS = {
        "rename_column": _op_rename_column,
        "add_column": _op_add_column,
        "delete_column": _op_delete_column,
        "move_column": _op_move_column,
        "set_column_type": _op_set_column_type,
        "update_column": _op_update_column,
        "add_row": _op_add_row,
        "delete_row": _op_delete_row,
        "update_meta": _op_update_meta,
        "update_cell": _op_update_cell,
        "move_row": _op_move_row,
        "bulk_delete_row": _op_bulk_delete_row,
    }
# 全局引擎实例(单例)
_engine: TableEngine | None = None
def get_engine() -> TableEngine:
    """获取全局引擎实例"""
    global _engine
    if _engine is None:
        _engine = TableEngine()
    return _engine
def apply_tx(
    document: TableDocument | dict[str, Any],
    tx: Transaction | dict[str, Any],
) -> ApplyResult:
    """
    便捷入口: 执行事务。
    Args:
        document: 表格文档(TableDocument 或 dict)
        tx: 事务(Transaction 或 dict)
    Returns:
        ApplyResult: 执行结果
    """
    engine = get_engine()
    # 支持 dict 输入
    if isinstance(document, dict):
        document = TableDocument.from_dict(document)
    if isinstance(tx, dict):
        tx = Transaction.from_dict(tx)
    return engine.apply_tx(document, tx)
