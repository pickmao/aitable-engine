"""
app.models.table_spec — TableSpec v2 数据结构

在 v1 基础上增加：
- columns[].id / rows[].id  — 稳定 UUID 标识
- columnOrder               — 解耦列顺序与身份
- version                   — 版本号（每次修改递增）
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


# ━━━━━━━━━━━━━━━━━━━━ 列定义 ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

class ColumnV2(BaseModel):
    id: str = ""
    key: str
    title: str = ""
    type: str = "text"
    format: dict[str, Any] | None = None
    required: bool | None = None
    expr: str | None = None
    result_type: str | None = None

    # v1 兼容
    name: str | None = None
    description: str | None = None


# ━━━━━━━━━━━━━━━━━━━━ 行定义 ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

class RowV2(BaseModel):
    id: str = ""
    cells: dict[str, Any] = Field(default_factory=dict)


# ━━━━━━━━━━━━━━━━━━━━ 聚合 ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

class SummaryV2(BaseModel):
    key: str
    title: str = ""
    type: str = "sum"
    field: str = ""


# ━━━━━━━━━━━━━━━━━━━━ 元信息 ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

class MetaV2(BaseModel):
    version: str = "tablespec.v2"
    name: str = ""
    description: str = ""
    locale: str = "zh-CN"


# ━━━━━━━━━━━━━━━━━━━━ 完整表格 ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

class TableSpecV2(BaseModel):
    """TableSpec v2 — 带稳定 ID 的完整表格结构"""
    meta: MetaV2 = Field(default_factory=MetaV2)
    columns: list[ColumnV2] = Field(default_factory=list)
    columnOrder: list[str] = Field(default_factory=list)
    rows: list[RowV2] = Field(default_factory=list)
    summaries: list[SummaryV2] = Field(default_factory=list)
    version: int = 1
