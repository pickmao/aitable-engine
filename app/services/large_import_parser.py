"""Restricted data-only XLSX import. Validate geometry before streaming typed values."""
import math
import re
from io import BytesIO
from zipfile import ZipFile

from lxml import etree
from openpyxl import load_workbook
from openpyxl.utils import coordinate_to_tuple

from app.services.excel_import_table_shape_v2 import column_key

MAX_ROWS = 100_000
MAX_COLUMNS = 300
MAX_VALUES = 1_000_000

_PART = re.compile(
    r"(?:\[Content_Types\]\.xml|_rels/\.rels|docProps/(?:app|core|custom)\.xml|"
    r"xl/(?:workbook|styles|sharedStrings|theme/theme\d+|worksheets/sheet\d+)\.xml|"
    r"xl/_rels/workbook\.xml\.rels)"
)
_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


class UnsupportedData(ValueError):
    pass


def _check_sheet(stream):
    row = width = last_column = 0
    xml = etree.iterparse(stream, events=("end",), resolve_entities=False, no_network=True)
    for _, element in xml:
        tag = element.tag
        if tag == _NS + "f":
            raise UnsupportedData("大表导入不支持公式，请使用普通导入")
        if tag in _BLOCKED:
            raise UnsupportedData("工作表包含合并、筛选、保护或其他非纯数据内容")
        if tag == _NS + "c":
            if element.get("t") not in (None, "inlineStr", "s", "b", "n", "str"):
                raise UnsupportedData("仅支持文本、数值和布尔值")
            y, x = coordinate_to_tuple(element.attrib["r"])
            if y != row + 1 or not last_column < x <= MAX_COLUMNS or (row and x > width):
                raise UnsupportedData("单元格超出表头或 300 列范围，或位置重复")
            last_column = x
        if tag == _NS + "row":
            row += 1
            if row > MAX_ROWS + 1 or int(element.attrib["r"]) != row:
                raise UnsupportedData("数据超过 10 万行或存在缺失行")
            if element.get("hidden") in {"1", "true"}:
                raise UnsupportedData("不支持隐藏行")
            if row == 1:
                width = last_column
            last_column = 0
            element.clear()
            while element.getprevious() is not None:
                del element.getparent()[0]
        elif tag == _NS + "col" and element.get("hidden") in {"1", "true"}:
            raise UnsupportedData("不支持隐藏列")
    if row < 2 or width == 0:
        raise UnsupportedData("首行必须为列名，且至少有一行数据")
    if xml.root.getroottree().docinfo.doctype:
        raise UnsupportedData("不支持该 XML 格式")


_BLOCKED = {_NS + t for t in ("mergeCells", "sheetProtection", "autoFilter", "dataValidations",
                              "hyperlinks", "conditionalFormatting", "drawing", "tableParts", "extLst")}


def _validate(data):
    with ZipFile(BytesIO(data)) as archive:
        parts = [p for p in archive.infolist() if not p.is_dir()]
        names = {p.filename for p in parts}
        if len(names) != len(parts) or sum(p.file_size for p in parts) > 256 * 1024**2:
            raise UnsupportedData("文件包含重复部件或解压后超过 256 MB")
        if not all(_PART.fullmatch(name) for name in names):
            raise UnsupportedData("仅支持纯数据工作簿，请使用普通导入处理附件和高级功能")
        sheets = [name for name in names if name.startswith("xl/worksheets/")]
        if len(sheets) != 1:
            raise UnsupportedData("仅支持单个工作表")
        with archive.open(sheets[0]) as sheet:
            _check_sheet(sheet)
        for name in names - set(sheets):
            if name != "xl/sharedStrings.xml" and archive.getinfo(name).file_size > 8 * 1024**2:
                raise UnsupportedData("工作簿元数据过大")
            if name == "xl/sharedStrings.xml":
                continue
            root = etree.fromstring(archive.read(name), etree.XMLParser(resolve_entities=False, no_network=True))
            if root.getroottree().docinfo.doctype:
                raise UnsupportedData("不支持该 XML 格式")
            protection = root.find(_NS + "workbookProtection")
            if name == "xl/workbook.xml" and (root.find(_NS + "externalReferences") is not None
                                               or (protection is not None and protection.attrib)):
                raise UnsupportedData("不支持外部引用及受保护的工作簿")
            if name == "xl/_rels/workbook.xml.rels":
                targets = [r.get("Target") for r in root if r.get("Type", "").endswith("/worksheet")]
                if len(targets) != 1 or targets[0] not in {"/" + sheets[0], sheets[0][3:]}:
                    raise UnsupportedData("工作表引用不一致")
            if name.endswith(".rels") and any(r.get("TargetMode") == "External" for r in root):
                raise UnsupportedData("不支持外部引用")


def parse_table(content, name, progress):
    _validate(content)
    book = load_workbook(BytesIO(content), read_only=True, data_only=False, keep_links=False)
    try:
        if len(book.worksheets) != 1 or book.active is None or book.active.sheet_state != "visible":
            raise UnsupportedData("仅支持一个可见工作表")
        sheet = book.active
        sheet.reset_dimensions()
        values = sheet.iter_rows(values_only=True)
        header = next(values)
        if not header or len(header) > MAX_COLUMNS or not all(isinstance(title, str) and title.strip() for title in header):
            raise UnsupportedData("第一行必须为非空文本列名")
        if len({s.strip() for s in header}) != len(header):
            raise UnsupportedData("列名不能重复")
        used = set()
        columns = [dict(id=f"col_{i+1:03d}", title=s.strip(), key=column_key(s, i, used))
                   for i, s in enumerate(header)]
        rows = []
        filled = text_size = 0
        for i, row in enumerate(values, 1):
            if i > MAX_ROWS or len(row) > len(columns):
                raise UnsupportedData("工作表内容超出导入范围")
            cells = {}
            for col, value in zip(columns, row):
                if value is None:
                    continue
                filled += 1
                if filled > MAX_VALUES:
                    raise UnsupportedData("非空数据单元格超过 100 万")
                if isinstance(value, bool):
                    kind = "boolean"
                elif isinstance(value, (int, float)) and math.isfinite(value):
                    kind = "number"
                elif isinstance(value, str):
                    kind = "text"
                    text_size += len(value)
                    if text_size > 64 * 1024**2:
                        raise UnsupportedData("重复文本展开后过大")
                else:
                    raise UnsupportedData("仅支持文本、数值和布尔值")
                col["type"] = kind if col.get("type", kind) == kind else "text"
                cells[col["key"]] = value
            rows.append({"id": f"row_{i:03d}", "cells": cells})
            if i % 1000 == 0:
                progress(i)
        for col in columns:
            col.setdefault("type", "text")
        return dict(meta=dict(version="tablespec.v2", name=name, locale="zh-CN"),
                    columns=columns, columnOrder=[c["id"] for c in columns], rows=rows,
                    summaries=[], version=1)
    finally:
        book.close()
