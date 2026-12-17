"""
app.table_engine.target_resolver — 目标解析器

将 Target 描述解析为具体的列/行对象。
支持 by=id|key|name|index 多种定位方式。
"""

from __future__ import annotations

from typing import Any

from app.table_engine.schema import TableDocument, ColumnMeta, RowData
from app.table_engine.tx import Target
from app.table_engine.errors import ResolveTargetError


def resolve_column(
    target: Target | dict[str, Any] | None,
    document: TableDocument,
) -> ColumnMeta:
    """
    根据 target 定位唯一的列。

    Args:
        target: 目标定位器，格式 { "by": "id|key|name|index", "value": ... }
        document: 表格文档

    Returns:
        匹配的 ColumnMeta

    Raises:
        ResolveTargetError: 无法定位或存在多个匹配
    """
    if target is None:
        raise ResolveTargetError(
            target_type="column",
            by="none",
            value=None,
            candidates=[],
        )

    # 支持 dict 和 Target 两种输入
    if isinstance(target, dict):
        by = target.get("by", "name")
        value = target.get("value")
    else:
        by = target.by
        value = target.value

    if by == "id":
        col = document.get_column_by_id(value)
        if col is None:
            raise ResolveTargetError(
                target_type="column",
                by="id",
                value=value,
                candidates=[],
            )
        return col

    if by == "key":
        col = document.get_column_by_key(value)
        if col is None:
            raise ResolveTargetError(
                target_type="column",
                by="key",
                value=value,
                candidates=[],
            )
        return col

    if by == "name":
        matches = document.get_column_by_title(value)
        if len(matches) == 0:
            raise ResolveTargetError(
                target_type="column",
                by="name",
                value=value,
                candidates=[],
            )
        if len(matches) == 1:
            return matches[0]
        # 多个匹配，返回候选列表
        raise ResolveTargetError(
            target_type="column",
            by="name",
            value=value,
            candidates=[
                {"id": c.id, "title": c.title, "key": c.key}
                for c in matches
            ],
        )

    if by == "index":
        ordered = document.get_ordered_columns()
        idx = int(value)
        if 0 <= idx < len(ordered):
            return ordered[idx]
        raise ResolveTargetError(
            target_type="column",
            by="index",
            value=idx,
            candidates=[],
        )

    raise ResolveTargetError(
        target_type="column",
        by=by,
        value=value,
        candidates=[],
    )


def resolve_column_optional(
    target: Target | dict[str, Any] | None,
    document: TableDocument,
) -> ColumnMeta | None:
    """
    可选的列解析，target 为 None 时返回 None。

    Args:
        target: 目标定位器
        document: 表格文档

    Returns:
        匹配的 ColumnMeta 或 None
    """
    if target is None:
        return None
    return resolve_column(target, document)


def resolve_row(
    target: Target | dict[str, Any] | None,
    document: TableDocument,
) -> RowData:
    """
    根据 target 定位唯一的行。

    Args:
        target: 目标定位器，格式 { "by": "id|index", "value": ... }
        document: 表格文档

    Returns:
        匹配的 RowData

    Raises:
        ResolveTargetError: 无法定位
    """
    if target is None:
        raise ResolveTargetError(
            target_type="row",
            by="none",
            value=None,
            candidates=[],
        )

    # 支持 dict 和 Target 两种输入
    if isinstance(target, dict):
        by = target.get("by", "index")
        value = target.get("value")
    else:
        by = target.by
        value = target.value

    if by == "id":
        row = document.get_row_by_id(value)
        if row is None:
            raise ResolveTargetError(
                target_type="row",
                by="id",
                value=value,
                candidates=[],
            )
        return row

    if by == "index":
        idx = int(value)
        if 0 <= idx < len(document.rows):
            return document.rows[idx]
        raise ResolveTargetError(
            target_type="row",
            by="index",
            value=idx,
            candidates=[],
        )

    raise ResolveTargetError(
        target_type="row",
        by=by,
        value=value,
        candidates=[],
    )


def resolve_row_optional(
    target: Target | dict[str, Any] | None,
    document: TableDocument,
) -> RowData | None:
    """
    可选的行解析，target 为 None 时返回 None。
    """
    if target is None:
        return None
    return resolve_row(target, document)
