"""
app.table_engine.tx — 事务模型定义

定义 Transaction 和 Op 结构。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal, TYPE_CHECKING

if TYPE_CHECKING:
    from app.table_engine.schema import TableDocument


# 支持的操作类型
OpType = Literal[
    "rename_column",
    "add_column",
    "delete_column",
    "move_column",
    "set_column_type",
    "update_column",
    "add_row",
    "delete_row",
    "update_meta",
    "update_cell",
    "move_row",
    "bulk_delete_row",
]


@dataclass
class Target:
    """目标定位器"""
    by: Literal["id", "key", "name", "index"]
    value: Any

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "Target | None":
        if data is None:
            return None
        return cls(
            by=data.get("by", "name"),
            value=data.get("value"),
        )

    def to_dict(self) -> dict[str, Any]:
        return {"by": self.by, "value": self.value}


@dataclass
class Op:
    """
    单个操作指令。

    Attributes:
        op_type: 操作类型
        target: 目标定位（可选）
        params: 其他参数
    """
    op_type: OpType
    target: Target | None = None
    params: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Op":
        target_data = data.get("target")
        target = Target.from_dict(target_data) if target_data else None

        # 提取其他参数（排除 op 和 target）
        params = {k: v for k, v in data.items() if k not in ("op", "target")}

        return cls(
            op_type=data.get("op", ""),
            target=target,
            params=params,
        )

    def to_dict(self) -> dict[str, Any]:
        result = {"op": self.op_type}
        if self.target:
            result["target"] = self.target.to_dict()
        result.update(self.params)
        return result


@dataclass
class Transaction:
    """
    事务：包含基础版本和操作列表。

    Attributes:
        base_revision: 事务基础版本（用于并发冲突检查）
        ops: 操作列表
    """
    base_revision: int
    ops: list[Op] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Transaction":
        ops_data = data.get("ops", [])
        ops = [Op.from_dict(op_data) for op_data in ops_data]

        return cls(
            base_revision=data.get("base_revision", 0),
            ops=ops,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "base_revision": self.base_revision,
            "ops": [op.to_dict() for op in self.ops],
        }


@dataclass
class AppliedOp:
    """
    已执行的操作记录。

    Attributes:
        op_type: 操作类型
        target_id: 目标 id（如列 id、行 id）
        changes: 变更详情
    """
    op_type: OpType
    target_id: str | None = None
    changes: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = {"op": self.op_type}
        if self.target_id:
            result["target"] = self.target_id
        result.update(self.changes)
        return result


@dataclass
class ApplyResult:
    """
    事务执行结果。

    Attributes:
        ok: 是否成功
        document: 更新后的文档（成功时）
        applied_ops: 已执行的操作列表
        error: 错误信息（失败时）
    """
    ok: bool
    document: "TableDocument | None" = None
    applied_ops: list[AppliedOp] = field(default_factory=list)
    error: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        if self.ok:
            return {
                "ok": True,
                "table": self.document.to_dict() if self.document else None,
                "appliedOps": [op.to_dict() for op in self.applied_ops],
            }
        else:
            return {
                "ok": False,
                **(self.error or {}),
                "appliedOps": [op.to_dict() for op in self.applied_ops],
            }
