"""
app.table_engine.schema — 数据模型定义

定义 TableDocument、Column、Row 等核心数据结构。
与现有 v2 格式兼容。
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field as dataclass_field
from typing import Any, Literal


@dataclass
class ColumnMeta:
    """列元数据"""
    id: str
    key: str
    title: str
    type: Literal["text", "number", "date", "select", "formula", "boolean"]
    format: dict[str, Any] | None = None
    required: bool | None = None
    expr: str | None = None
    result_type: str | None = None
    extra: dict[str, Any] = dataclass_field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ColumnMeta":
        known_keys = {
            "id", "key", "title", "type", "format", "required", "expr", "result_type",
        }
        return cls(
            id=data.get("id", ""),
            key=data.get("key", ""),
            title=data.get("title", ""),
            type=data.get("type", "text"),
            format=data.get("format"),
            required=data.get("required"),
            expr=data.get("expr"),
            result_type=data.get("result_type"),
            extra={key: deepcopy(value) for key, value in data.items() if key not in known_keys},
        )

    def to_dict(self) -> dict[str, Any]:
        result = deepcopy(self.extra)
        result.update({
            "id": self.id,
            "key": self.key,
            "title": self.title,
            "type": self.type,
        })
        if self.format is not None:
            result["format"] = self.format
        if self.required is not None:
            result["required"] = self.required
        if self.expr is not None:
            result["expr"] = self.expr
        if self.result_type is not None:
            result["result_type"] = self.result_type
        return result


@dataclass
class RowData:
    """行数据"""
    id: str
    cells: dict[str, Any] = dataclass_field(default_factory=dict)
    format: dict[str, Any] | None = None
    extra: dict[str, Any] = dataclass_field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "RowData":
        return cls(
            id=data.get("id", ""),
            cells=data.get("cells", {}),
            format=data.get("format"),
            extra={
                key: deepcopy(value)
                for key, value in data.items()
                if key not in {"id", "cells", "format"}
            },
        )

    def to_dict(self) -> dict[str, Any]:
        result = deepcopy(self.extra)
        result.update({
            "id": self.id,
            "cells": self.cells,
        })
        if self.format is not None:
            result["format"] = self.format
        return result


@dataclass
class SummaryDef:
    """汇总定义"""
    key: str
    title: str = ""
    type: Literal["sum", "avg", "min", "max", "count"] = "sum"
    field: str = ""
    extra: dict[str, Any] = dataclass_field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SummaryDef":
        return cls(
            key=data.get("key", ""),
            title=data.get("title", ""),
            type=data.get("type", "sum"),
            field=data.get("field", ""),
            extra={
                key: deepcopy(value)
                for key, value in data.items()
                if key not in {"key", "title", "type", "field"}
            },
        )

    def to_dict(self) -> dict[str, Any]:
        result = deepcopy(self.extra)
        result.update({
            "key": self.key,
            "title": self.title,
            "type": self.type,
            "field": self.field,
        })
        return result


@dataclass
class TableMeta:
    """表格元数据"""
    version: str = "tablespec.v2"
    name: str = ""
    description: str = ""
    locale: str = "zh-CN"
    extra: dict[str, Any] = dataclass_field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "TableMeta":
        return cls(
            version=data.get("version", "tablespec.v2"),
            name=data.get("name", ""),
            description=data.get("description", ""),
            locale=data.get("locale", "zh-CN"),
            extra={
                key: deepcopy(value)
                for key, value in data.items()
                if key not in {"version", "name", "description", "locale"}
            },
        )

    def to_dict(self) -> dict[str, Any]:
        result = deepcopy(self.extra)
        result.update({
            "version": self.version,
            "name": self.name,
            "description": self.description,
            "locale": self.locale,
        })
        return result


@dataclass
class TableDocument:
    """
    表格文档模型（与 v2 格式兼容）。

    Attributes:
        meta: 表格元数据
        columns: 列定义列表
        column_order: 列顺序（存储列 id）
        rows: 行数据列表
        summaries: 汇总定义列表
        merges: 原生合并单元格定义列表（仅展示，不删除底层单元格值）
        version: 文档版本号（乐观锁）
    """
    meta: TableMeta = dataclass_field(default_factory=TableMeta)
    columns: list[ColumnMeta] = dataclass_field(default_factory=list)
    column_order: list[str] = dataclass_field(default_factory=list)
    rows: list[RowData] = dataclass_field(default_factory=list)
    summaries: list[SummaryDef] = dataclass_field(default_factory=list)
    merges: list[dict[str, Any]] = dataclass_field(default_factory=list)
    version: int = 1
    extra: dict[str, Any] = dataclass_field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "TableDocument":
        """从字典创建 TableDocument"""
        meta_data = data.get("meta", {})
        meta = TableMeta.from_dict(meta_data) if isinstance(meta_data, dict) else TableMeta()

        columns = [ColumnMeta.from_dict(c) for c in data.get("columns", [])]
        rows = [RowData.from_dict(r) for r in data.get("rows", [])]
        summaries = [SummaryDef.from_dict(s) for s in data.get("summaries", [])]

        return cls(
            meta=meta,
            columns=columns,
            column_order=data.get("columnOrder", []),
            rows=rows,
            summaries=summaries,
            merges=deepcopy(data.get("merges", [])) if isinstance(data.get("merges", []), list) else [],
            version=data.get("version", 1),
            extra={
                key: deepcopy(value)
                for key, value in data.items()
                if key not in {"meta", "columns", "columnOrder", "rows", "summaries", "merges", "version"}
            },
        )

    def to_dict(self) -> dict[str, Any]:
        """转换为字典"""
        result = deepcopy(self.extra)
        result.update({
            "meta": self.meta.to_dict(),
            "columns": [c.to_dict() for c in self.columns],
            "columnOrder": self.column_order,
            "rows": [r.to_dict() for r in self.rows],
            "summaries": [s.to_dict() for s in self.summaries],
            "version": self.version,
        })
        if self.merges:
            result["merges"] = deepcopy(self.merges)
        else:
            result.pop("merges", None)
        return result

    def get_column_by_id(self, col_id: str) -> ColumnMeta | None:
        """根据 id 获取列"""
        for col in self.columns:
            if col.id == col_id:
                return col
        return None

    def get_column_by_key(self, key: str) -> ColumnMeta | None:
        """根据 key 获取列"""
        for col in self.columns:
            if col.key == key:
                return col
        return None

    def get_column_by_title(self, title: str) -> list[ColumnMeta]:
        """根据 title 获取列（可能返回多个）"""
        return [col for col in self.columns if col.title == title]

    def get_row_by_id(self, row_id: str) -> RowData | None:
        """根据 id 获取行"""
        for row in self.rows:
            if row.id == row_id:
                return row
        return None

    def get_ordered_columns(self) -> list[ColumnMeta]:
        """按 column_order 顺序返回列"""
        col_map = {c.id: c for c in self.columns}
        return [col_map[cid] for cid in self.column_order if cid in col_map]
