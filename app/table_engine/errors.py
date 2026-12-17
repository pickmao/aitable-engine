"""
app.table_engine.errors — Engine 错误类型定义

所有错误类型包含可序列化字段，便于 API 层映射响应。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


class EngineError(Exception):
    """Engine 错误基类"""

    def __init__(self, message: str, **extra: Any):
        super().__init__(message)
        self.message = message
        self.extra = extra

    def to_dict(self) -> dict[str, Any]:
        result = {"message": self.message}
        result.update(self.extra)
        return result


@dataclass
class RevisionConflictError(EngineError):
    """
    版本冲突错误：事务 base_revision 与当前文档 revision 不一致。

    Attributes:
        base_revision: 事务中的基础版本
        current_revision: 文档当前版本
    """
    base_revision: int
    current_revision: int
    message: str = field(default="", init=False)

    def __post_init__(self):
        self.message = f"版本冲突：事务基于版本 {self.base_revision}，但当前版本为 {self.current_revision}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": "conflict",
            "message": self.message,
            "base_revision": self.base_revision,
            "current_revision": self.current_revision,
        }


@dataclass
class ResolveTargetError(EngineError):
    """
    目标解析错误：无法定位唯一的列/行。

    Attributes:
        target_type: 目标类型 ("column" | "row")
        by: 解析方式 ("id" | "key" | "name" | "index")
        value: 目标值
        candidates: 多候选列表（用于澄清）
    """
    target_type: str  # "column" | "row"
    by: str
    value: Any
    candidates: list[dict[str, Any]] = field(default_factory=list)
    message: str = field(default="", init=False)

    def __post_init__(self):
        if self.candidates:
            self.message = f"存在多个匹配的{self.target_type}，请指定具体目标"
        else:
            self.message = f"没有找到{self.target_type}：by={self.by}, value={self.value}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": "clarify",
            "message": self.message,
            "target_type": self.target_type,
            "candidates": self.candidates,
        }


@dataclass
class ValidationError(EngineError):
    """
    结构校验错误：表格结构不合法。

    Attributes:
        field: 错误字段路径
        reason: 错误原因
    """
    field: str
    reason: str
    message: str = field(default="", init=False)

    def __post_init__(self):
        self.message = f"校验失败 [{self.field}]: {self.reason}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": "error",
            "message": self.message,
            "field": self.field,
            "reason": self.reason,
        }


@dataclass
class OpExecutionError(EngineError):
    """
    操作执行错误：op 执行过程中发生错误。

    Attributes:
        op_type: 操作类型
        op_index: 操作在事务中的索引
        reason: 错误原因
    """
    op_type: str
    op_index: int
    reason: str
    message: str = field(default="", init=False)

    def __post_init__(self):
        self.message = f"操作执行失败 [{self.op_type}] #{self.op_index}: {self.reason}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": "error",
            "message": self.message,
            "op_type": self.op_type,
            "op_index": self.op_index,
            "reason": self.reason,
        }
