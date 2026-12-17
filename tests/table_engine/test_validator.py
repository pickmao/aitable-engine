"""
tests.table_engine.test_validator — 校验器单测
"""

import pytest

from app.table_engine import (
    TableDocument,
    ColumnMeta,
    RowData,
    TableMeta,
    validate_document,
    validate_document_strict,
    ValidationError,
)


class TestValidateDocument:
    """validate_document 测试"""

    def test_valid_document(self):
        """合法文档"""
        doc = TableDocument(
            meta=TableMeta(name="测试"),
            columns=[
                ColumnMeta(id="col_1", key="a", title="A", type="text"),
                ColumnMeta(id="col_2", key="b", title="B", type="number"),
            ],
            column_order=["col_1", "col_2"],
            rows=[RowData(id="row_1", cells={"a": "x", "b": 1})],
        )

        ok, err = validate_document(doc)
        assert ok is True
        assert err == ""

    def test_row_format_roundtrips_through_document_dict(self):
        doc = TableDocument.from_dict(
            {
                "columns": [{"id": "col_1", "key": "name", "title": "Name", "type": "text"}],
                "columnOrder": ["col_1"],
                "rows": [
                    {
                        "id": "row_1",
                        "cells": {"name": "Alice"},
                        "format": {"excelRowHeight": 30, "heightPx": 40},
                    }
                ],
            }
        )

        assert doc.to_dict()["rows"][0]["format"] == {"excelRowHeight": 30, "heightPx": 40}

    def test_missing_column_id(self):
        """缺少列 id"""
        doc = TableDocument(
            columns=[ColumnMeta(id="", key="a", title="A", type="text")],
            column_order=["col_1"],
        )

        ok, err = validate_document(doc)
        assert ok is False
        assert "缺少 id" in err

    def test_duplicate_column_key(self):
        """重复列 key"""
        doc = TableDocument(
            columns=[
                ColumnMeta(id="col_1", key="a", title="A", type="text"),
                ColumnMeta(id="col_2", key="a", title="B", type="number"),  # 重复 key
            ],
            column_order=["col_1", "col_2"],
        )

        ok, err = validate_document(doc)
        assert ok is False
        assert "key 重复" in err

    def test_invalid_column_order(self):
        """无效的 columnOrder"""
        doc = TableDocument(
            columns=[ColumnMeta(id="col_1", key="a", title="A", type="text")],
            column_order=["col_1", "invalid_id"],  # 包含无效 id
        )

        ok, err = validate_document(doc)
        assert ok is False
        assert "无效列 id" in err

    def test_column_not_in_order(self):
        """列未在 columnOrder 中"""
        doc = TableDocument(
            columns=[
                ColumnMeta(id="col_1", key="a", title="A", type="text"),
                ColumnMeta(id="col_2", key="b", title="B", type="number"),
            ],
            column_order=["col_1"],  # col_2 未在 order 中
        )

        ok, err = validate_document(doc)
        assert ok is False
        assert "未出现在 columnOrder" in err

    def test_invalid_column_type(self):
        """非法列类型"""
        doc = TableDocument(
            columns=[ColumnMeta(id="col_1", key="a", title="A", type="invalid")],
            column_order=["col_1"],
        )

        ok, err = validate_document(doc)
        assert ok is False
        assert "类型不合法" in err

    def test_missing_row_id(self):
        """缺少行 id"""
        doc = TableDocument(
            columns=[ColumnMeta(id="col_1", key="a", title="A", type="text")],
            column_order=["col_1"],
            rows=[RowData(id="", cells={})],
        )

        ok, err = validate_document(doc)
        assert ok is False
        assert "缺少 id" in err

    def test_duplicate_row_id(self):
        """重复行 id"""
        doc = TableDocument(
            columns=[ColumnMeta(id="col_1", key="a", title="A", type="text")],
            column_order=["col_1"],
            rows=[
                RowData(id="row_1", cells={}),
                RowData(id="row_1", cells={}),  # 重复 id
            ],
        )

        ok, err = validate_document(doc)
        assert ok is False
        assert "id 重复" in err

    def test_max_columns(self):
        """超过最大列数"""
        columns = [
            ColumnMeta(id=f"col_{i}", key=f"col_{i}", title=f"Col {i}", type="text")
            for i in range(101)
        ]
        doc = TableDocument(
            columns=columns,
            column_order=[c.id for c in columns],
        )

        ok, err = validate_document(doc)
        assert ok is False
        assert "列数超过限制" in err

    def test_max_rows(self):
        """超过最大行数"""
        rows = [RowData(id=f"row_{i}", cells={}) for i in range(10001)]
        doc = TableDocument(
            columns=[ColumnMeta(id="col_1", key="a", title="A", type="text")],
            column_order=["col_1"],
            rows=rows,
        )

        ok, err = validate_document(doc)
        assert ok is False
        assert "行数超过限制" in err


class TestValidateDocumentStrict:
    """validate_document_strict 测试"""

    def test_valid_raises_no_error(self):
        """合法文档不抛异常"""
        doc = TableDocument(
            columns=[ColumnMeta(id="col_1", key="a", title="A", type="text")],
            column_order=["col_1"],
        )

        validate_document_strict(doc)  # 不应抛出异常

    def test_invalid_raises_validation_error(self):
        """非法文档抛出 ValidationError"""
        doc = TableDocument(
            columns=[ColumnMeta(id="", key="a", title="A", type="text")],  # 缺少 id
            column_order=["col_1"],
        )

        with pytest.raises(ValidationError):
            validate_document_strict(doc)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
