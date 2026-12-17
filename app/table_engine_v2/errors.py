"""
app.table_engine_v2.errors — v2 原型错误定义
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


class V2EngineError(Exception):
    """v2 engine 错误基类"""

    def to_dict(self) -> dict[str, Any]:
        raise NotImplementedError


@dataclass
class VersionConflictError(V2EngineError):
    base_version: int
    current_version: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": "conflict",
            "message": (
                f"版本冲突：事务基于版本 {self.base_version}，"
                f"但当前版本为 {self.current_version}"
            ),
            "base_version": self.base_version,
            "current_version": self.current_version,
        }


@dataclass
class ResolveTargetError(V2EngineError):
    target_type: str
    by: str
    value: Any

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": "error",
            "message": f"没有找到{self.target_type}：by={self.by}, value={self.value}",
            "target_type": self.target_type,
            "by": self.by,
            "value": self.value,
        }


@dataclass
class ValidationError(V2EngineError):
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": "error",
            "message": f"文档校验失败：{self.reason}",
            "reason": self.reason,
        }


@dataclass
class OpExecutionError(V2EngineError):
    op_type: str
    op_index: int
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": "error",
            "message": f"操作执行失败 [{self.op_type}] #{self.op_index}: {self.reason}",
            "op_type": self.op_type,
            "op_index": self.op_index,
            "reason": self.reason,
        }
