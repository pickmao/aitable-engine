"""
tests.table_engine.test_target_resolver — 目标解析器单测
"""

import pytest

from app.table_engine import (
    TableDocument,
    ColumnMeta,
    RowData,
    TableMeta,
    resolve_column,
    resolve_row,
    resolve_column_optional,
    resolve_row_optional,
    ResolveTargetError,
)


@pytest.fixture
def sample_document():
    """创建测试文档"""
    return TableDocument(
        meta=TableMeta(name="测试"),
        columns=[
            ColumnMeta(id="col_1", key="name", title="姓名", type="text"),
            ColumnMeta(id="col_2", key="age", title="年龄", type="number"),
            ColumnMeta(id="col_3", key="age2", title="年龄", type="number"),  # 同名
        ],
        column_order=["col_1", "col_2", "col_3"],
        rows=[
            RowData(id="row_1", cells={"name": "张三", "age": 25}),
            RowData(id="row_2", cells={"name": "李四", "age": 30}),
        ],
    )


class TestResolveColumn:
    """resolve_column 测试"""

    def test_by_id(self, sample_document):
        """按 id 解析"""
        col = resolve_column({"by": "id", "value": "col_1"}, sample_document)
        assert col.id == "col_1"
        assert col.key == "name"

    def test_by_key(self, sample_document):
        """按 key 解析"""
        col = resolve_column({"by": "key", "value": "age"}, sample_document)
        assert col.key == "age"
        assert col.id == "col_2"

    def test_by_name_single(self, sample_document):
        """按 name 解析（唯一匹配）"""
        col = resolve_column({"by": "name", "value": "姓名"}, sample_document)
        assert col.title == "姓名"
        assert col.key == "name"

    def test_by_name_multiple(self, sample_document):
        """按 name 解析（多匹配）"""
        with pytest.raises(ResolveTargetError) as exc_info:
            resolve_column({"by": "name", "value": "年龄"}, sample_document)

        assert len(exc_info.value.candidates) == 2
        assert exc_info.value.target_type == "column"

    def test_by_name_not_found(self, sample_document):
        """按 name 解析（无匹配）"""
        with pytest.raises(ResolveTargetError) as exc_info:
            resolve_column({"by": "name", "value": "不存在"}, sample_document)

        assert exc_info.value.candidates == []

    def test_by_index(self, sample_document):
        """按 index 解析"""
        col = resolve_column({"by": "index", "value": 0}, sample_document)
        assert col.key == "name"

        col = resolve_column({"by": "index", "value": 2}, sample_document)
        assert col.key == "age2"

    def test_by_index_out_of_range(self, sample_document):
        """按 index 解析（越界）"""
        with pytest.raises(ResolveTargetError):
            resolve_column({"by": "index", "value": 10}, sample_document)

    def test_by_id_not_found(self, sample_document):
        """按 id 解析（未找到）"""
        with pytest.raises(ResolveTargetError):
            resolve_column({"by": "id", "value": "invalid_id"}, sample_document)

    def test_by_key_not_found(self, sample_document):
        """按 key 解析（未找到）"""
        with pytest.raises(ResolveTargetError):
            resolve_column({"by": "key", "value": "invalid_key"}, sample_document)

    def test_none_target(self, sample_document):
        """target 为 None"""
        with pytest.raises(ResolveTargetError):
            resolve_column(None, sample_document)


class TestResolveColumnOptional:
    """resolve_column_optional 测试"""

    def test_none_returns_none(self, sample_document):
        """target 为 None 返回 None"""
        result = resolve_column_optional(None, sample_document)
        assert result is None

    def test_valid_target_returns_column(self, sample_document):
        """有效 target 返回列"""
        result = resolve_column_optional({"by": "key", "value": "name"}, sample_document)
        assert result is not None
        assert result.key == "name"


class TestResolveRow:
    """resolve_row 测试"""

    def test_by_id(self, sample_document):
        """按 id 解析"""
        row = resolve_row({"by": "id", "value": "row_1"}, sample_document)
        assert row.id == "row_1"
        assert row.cells.get("name") == "张三"

    def test_by_index(self, sample_document):
        """按 index 解析"""
        row = resolve_row({"by": "index", "value": 0}, sample_document)
        assert row.id == "row_1"

        row = resolve_row({"by": "index", "value": 1}, sample_document)
        assert row.id == "row_2"

    def test_by_index_out_of_range(self, sample_document):
        """按 index 解析（越界）"""
        with pytest.raises(ResolveTargetError):
            resolve_row({"by": "index", "value": 10}, sample_document)

    def test_by_id_not_found(self, sample_document):
        """按 id 解析（未找到）"""
        with pytest.raises(ResolveTargetError):
            resolve_row({"by": "id", "value": "invalid_id"}, sample_document)

    def test_unsupported_by(self, sample_document):
        """不支持的 by 方式"""
        with pytest.raises(ResolveTargetError):
            resolve_row({"by": "name", "value": "张三"}, sample_document)


class TestResolveRowOptional:
    """resolve_row_optional 测试"""

    def test_none_returns_none(self, sample_document):
        """target 为 None 返回 None"""
        result = resolve_row_optional(None, sample_document)
        assert result is None

    def test_valid_target_returns_row(self, sample_document):
        """有效 target 返回行"""
        result = resolve_row_optional({"by": "id", "value": "row_1"}, sample_document)
        assert result is not None
        assert result.id == "row_1"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
