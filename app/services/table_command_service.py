"""
app.services.table_command_service — 表格命令服务层

职责：
- 从 store 读取 table
- 组装 transaction
- 调用 engine 执行
- 保存新版本
- 返回标准化结果

不包含：LLM 调用、HTTP 处理
"""

from __future__ import annotations

from typing import Any

from app.table_engine import (
    TableDocument,
    Transaction,
    apply_tx,
    ApplyResult,
)
from app.state import table_store
from app.expr import evaluate_table


class TableCommandResult:
    """
    表格命令执行结果。

    Attributes:
        ok: 是否成功
        type: 结果类型 ("table" | "conflict" | "clarify" | "error")
        table: 更新后的表格（成功时）
        applied_ops: 已执行的操作列表
        message: 描述信息
        candidates: 候选列表（澄清时）
        current_version: 当前版本
    """

    def __init__(
        self,
        ok: bool,
        type: str = "table",
        table: dict[str, Any] | None = None,
        applied_ops: list[dict[str, Any]] | None = None,
        message: str = "",
        candidates: list[dict[str, Any]] | None = None,
        current_version: int | None = None,
    ):
        self.ok = ok
        self.type = type
        self.table = table
        self.applied_ops = applied_ops or []
        self.message = message
        self.candidates = candidates or []
        self.current_version = current_version

    def to_api_response(self) -> dict[str, Any]:
        """转换为 API 响应格式"""
        if self.ok:
            return {
                "ok": True,
                "type": "table",
                "table": self.table,
                "appliedOps": self.applied_ops,
                "content": self.message,
            }
        else:
            return {
                "ok": False,
                "type": self.type,
                "content": self.message,
                "candidates": self.candidates,
                "appliedOps": self.applied_ops,
                "currentVersion": self.current_version,
            }


def execute_table_transaction(
    table_id: str,
    ops: list[dict[str, Any]],
    base_version: int | None = None,
) -> TableCommandResult:
    """
    执行表格事务。

    Args:
        table_id: 表格 ID
        ops: 操作列表
        base_version: 基础版本（可选，用于乐观锁）

    Returns:
        TableCommandResult: 执行结果
    """
    # 1. 读取表格
    table = table_store.get_table(table_id)
    if table is None:
        return TableCommandResult(
            ok=False,
            type="error",
            message=f"表格不存在: {table_id}",
        )

    current_version = table.get("version", 1)

    # 2. 如果没有 ops，直接返回当前表格
    if not ops:
        evaluated_table = evaluate_table(table)
        return TableCommandResult(
            ok=True,
            type="table",
            table=evaluated_table,
            applied_ops=[],
            message="没有需要执行的修改",
        )

    # 3. 组装事务
    # 如果未提供 base_version，使用当前版本
    tx_base_version = base_version if base_version is not None else current_version

    tx = Transaction.from_dict({
        "base_revision": tx_base_version,
        "ops": ops,
    })

    # 4. 调用引擎执行
    result = apply_tx(table, tx)

    # 5. 处理结果
    if not result.ok:
        error = result.error or {}
        error_type = error.get("type", "error")

        return TableCommandResult(
            ok=False,
            type=error_type,
            message=error.get("message", "操作失败"),
            candidates=error.get("candidates", []),
            applied_ops=[op.to_dict() for op in result.applied_ops],
            current_version=current_version,
        )

    # 6. 保存新版本（传入 applied_ops 以写入历史）
    updated_table = result.document.to_dict() if result.document else table
    table_store.save_table(
        table_id,
        updated_table,
        applied_ops=[op.to_dict() for op in result.applied_ops],
    )

    # 7. 计算公式并返回
    evaluated_table = evaluate_table(updated_table)

    # 生成描述信息
    meta = evaluated_table.get("meta", {})
    table_name = meta.get("name", "") if isinstance(meta, dict) else ""
    op_desc = _describe_ops(result.applied_ops)
    message = f"已修改表格「{table_name}」：{op_desc}" if table_name else f"已修改表格：{op_desc}"

    return TableCommandResult(
        ok=True,
        type="table",
        table=evaluated_table,
        applied_ops=[op.to_dict() for op in result.applied_ops],
        message=message,
    )


def get_table_with_evaluation(table_id: str) -> dict[str, Any] | None:
    """
    获取表格并计算公式。

    Args:
        table_id: 表格 ID

    Returns:
        计算后的表格字典，不存在返回 None
    """
    table = table_store.get_table(table_id)
    if table is None:
        return None
    return evaluate_table(table)


def _describe_ops(applied_ops: list[Any]) -> str:
    """根据已执行的 ops 生成简短中文描述"""
    if not applied_ops:
        return "无变更"

    descriptions = []
    for op in applied_ops:
        op_dict = op.to_dict() if hasattr(op, "to_dict") else op
        op_type = op_dict.get("op", "")

        if op_type == "rename_column":
            descriptions.append(f"将「{op_dict.get('oldName', '')}」重命名为「{op_dict.get('name', '')}」")
        elif op_type == "add_column":
            col = op_dict.get("column", {})
            descriptions.append(f"新增列「{col.get('title', col.get('key', ''))}」")
        elif op_type == "delete_column":
            descriptions.append(f"删除列（key={op_dict.get('deletedKey', '')}）")
        elif op_type == "move_column":
            descriptions.append("调整列顺序")
        elif op_type == "set_column_type":
            descriptions.append(f"修改列类型为 {op_dict.get('type', '')}")
        elif op_type == "update_column":
            descriptions.append("更新列属性")
        elif op_type == "add_row":
            descriptions.append("新增行")
        elif op_type == "delete_row":
            descriptions.append("删除行")
        elif op_type == "update_meta":
            descriptions.append("更新表格信息")
        elif op_type == "update_cell":
            descriptions.append(f"更新单元格（{op_dict.get('column_key', '')}）")
        elif op_type == "move_row":
            descriptions.append("移动行位置")
        elif op_type == "bulk_delete_row":
            count = op_dict.get("deletedCount", "")
            descriptions.append(f"批量删除 {count} 行")
        else:
            descriptions.append(op_type)

    return "、".join(descriptions)
