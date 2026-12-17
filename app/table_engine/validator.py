"""
app.table_engine.validator — 表格结构校验器

校验表格结构的完整性和一致性。
"""

from __future__ import annotations

from typing import Any

from app.table_engine.schema import TableDocument
from app.table_engine.errors import ValidationError


# 允许的列类型
ALLOWED_COLUMN_TYPES = frozenset({"text", "number", "date", "select", "formula", "boolean"})

# 限制常量
MAX_COLUMNS = 100
MAX_ROWS = 10000
MAX_MERGES = 1000
MAX_MERGED_CELLS = 10000


def validate_document(
    document: TableDocument, *, max_columns: int = MAX_COLUMNS, max_rows: int = MAX_ROWS,
) -> tuple[bool, str]:
    """
    校验表格文档结构。

    Args:
        document: 表格文档

    Returns:
        (True, "") 校验通过
        (False, error_message) 校验失败
    """
    # 检查列数限制
    if len(document.columns) > max_columns:
        return False, f"列数超过限制（最多 {max_columns} 列）"

    # 检查行数限制
    if len(document.rows) > max_rows:
        return False, f"行数超过限制（最多 {max_rows} 行）"

    # 检查列 id 和 key 唯一性
    col_ids: set[str] = set()
    col_keys: set[str] = set()

    for i, col in enumerate(document.columns):
        # 检查 id
        if not col.id:
            return False, f"columns[{i}] 缺少 id"
        if col.id in col_ids:
            return False, f"列 id 重复: {col.id}"
        col_ids.add(col.id)

        # 检查 key
        if not col.key:
            return False, f"columns[{i}] 缺少 key"
        if col.key in col_keys:
            return False, f"列 key 重复: {col.key}"
        col_keys.add(col.key)

        # 检查类型
        if col.type and col.type not in ALLOWED_COLUMN_TYPES:
            return False, f"列「{col.key}」类型不合法: {col.type}"

    # 检查 columnOrder
    if not document.column_order and document.columns:
        return False, "表格缺少 columnOrder"

    for cid in document.column_order:
        if cid not in col_ids:
            return False, f"columnOrder 中存在无效列 id: {cid}"

    if len(document.column_order) != len(set(document.column_order)):
        return False, "columnOrder 中存在重复列 id"

    for col in document.columns:
        if col.id not in document.column_order:
            return False, f"列「{col.key}」未出现在 columnOrder 中"

    # 检查行 id 唯一性
    row_ids: set[str] = set()
    for i, row in enumerate(document.rows):
        if not row.id:
            return False, f"rows[{i}] 缺少 id"
        if row.id in row_ids:
            return False, f"行 id 重复: {row.id}"
        row_ids.add(row.id)

    if len(document.merges) > MAX_MERGES:
        return False, f"合并区域超过限制（最多 {MAX_MERGES} 个）"

    row_positions = {row.id: index for index, row in enumerate(document.rows)}
    column_positions = {column_id: index for index, column_id in enumerate(document.column_order)}
    column_keys_by_id = {column.id: column.key for column in document.columns}
    merge_ids: set[str] = set()
    occupied_cells: set[tuple[str, str]] = set()
    merged_cell_count = 0

    for index, merge in enumerate(document.merges):
        if not isinstance(merge, dict):
            return False, f"merges[{index}] 必须是对象"
        merge_id = str(merge.get("id") or "")
        if not merge_id:
            return False, f"merges[{index}] 缺少 id"
        if merge_id in merge_ids:
            return False, f"合并区域 id 重复: {merge_id}"
        merge_ids.add(merge_id)

        merge_row_ids = merge.get("rowIds")
        merge_column_ids = merge.get("columnIds")
        merge_column_keys = merge.get("columnKeys")
        if not isinstance(merge_row_ids, list) or not merge_row_ids:
            return False, f"合并区域「{merge_id}」缺少 rowIds"
        if not isinstance(merge_column_ids, list) or not merge_column_ids:
            return False, f"合并区域「{merge_id}」缺少 columnIds"
        if any(not isinstance(row_id, str) or not row_id for row_id in merge_row_ids):
            return False, f"合并区域「{merge_id}」的 rowIds 必须是非空字符串"
        if any(not isinstance(column_id, str) or not column_id for column_id in merge_column_ids):
            return False, f"合并区域「{merge_id}」的 columnIds 必须是非空字符串"
        if len(merge_row_ids) != len(set(merge_row_ids)):
            return False, f"合并区域「{merge_id}」的 rowIds 重复"
        if len(merge_column_ids) != len(set(merge_column_ids)):
            return False, f"合并区域「{merge_id}」的 columnIds 重复"
        if any(row_id not in row_positions for row_id in merge_row_ids):
            return False, f"合并区域「{merge_id}」引用了不存在的行"
        if any(column_id not in column_positions for column_id in merge_column_ids):
            return False, f"合并区域「{merge_id}」引用了不存在的列"

        expected_row_ids = sorted(merge_row_ids, key=row_positions.__getitem__)
        expected_column_ids = sorted(merge_column_ids, key=column_positions.__getitem__)
        if merge_row_ids != expected_row_ids:
            return False, f"合并区域「{merge_id}」的 rowIds 未按表格顺序排列"
        if merge_column_ids != expected_column_ids:
            return False, f"合并区域「{merge_id}」的 columnIds 未按表格顺序排列"
        row_indexes = [row_positions[row_id] for row_id in merge_row_ids]
        column_indexes = [column_positions[column_id] for column_id in merge_column_ids]
        if row_indexes[-1] - row_indexes[0] + 1 != len(row_indexes):
            return False, f"合并区域「{merge_id}」的行不连续"
        if column_indexes[-1] - column_indexes[0] + 1 != len(column_indexes):
            return False, f"合并区域「{merge_id}」的列不连续"
        if len(merge_row_ids) * len(merge_column_ids) < 2:
            return False, f"合并区域「{merge_id}」至少需要两个单元格"

        expected_column_keys = [column_keys_by_id[column_id] for column_id in merge_column_ids]
        if merge_column_keys != expected_column_keys:
            return False, f"合并区域「{merge_id}」的 columnKeys 与列定义不一致"

        region_cells = {
            (row_id, column_id)
            for row_id in merge_row_ids
            for column_id in merge_column_ids
        }
        if occupied_cells & region_cells:
            return False, f"合并区域「{merge_id}」与其他合并区域重叠"
        occupied_cells.update(region_cells)
        merged_cell_count += len(region_cells)

    if merged_cell_count > MAX_MERGED_CELLS:
        return False, f"合并单元格总数超过限制（最多 {MAX_MERGED_CELLS} 个）"

    return True, ""


def validate_document_strict(document: TableDocument) -> None:
    """
    严格校验，失败时抛出 ValidationError。

    Args:
        document: 表格文档

    Raises:
        ValidationError: 校验失败
    """
    ok, msg = validate_document(document)
    if not ok:
        raise ValidationError(field="document", reason=msg)


def validate_table_dict(table: dict[str, Any]) -> tuple[bool, str]:
    """
    校验表格字典（兼容旧接口）。

    Args:
        table: 表格字典

    Returns:
        (True, "") 校验通过
        (False, error_message) 校验失败
    """
    try:
        document = TableDocument.from_dict(table)
        return validate_document(document)
    except Exception as e:
        return False, f"表格格式错误: {str(e)}"
