"""Value-only XLSX overlay. Never reserialize the original workbook with openpyxl."""
from __future__ import annotations

import hashlib
import math
import posixpath
from datetime import datetime
from io import BytesIO
from zipfile import ZipFile

from lxml import etree as xml
from openpyxl.utils import coordinate_to_tuple, get_column_letter, range_boundaries
from openpyxl.utils.datetime import CALENDAR_MAC_1904, CALENDAR_WINDOWS_1900, to_excel

_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_RID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
_BOOK = "xl/workbook.xml"
_MAX_TEMPLATE_BYTES = 256 * 1024 * 1024


def _read(archive, path):
    root = xml.fromstring(archive.read(path), xml.XMLParser(resolve_entities=False, no_network=True))
    if root.getroottree().docinfo.doctype:
        raise ValueError("不支持含 DTD 的模板")
    return root


def _sheet_path(archive, book, name):
    rid = next(s.get(_RID) for s in book.iter(_NS + "sheet") if s.get("name") == name)
    rels = _read(archive, "xl/_rels/workbook.xml.rels")
    rel = next(r for r in rels if r.get("Id") == rid)
    path = posixpath.normpath(posixpath.join("/xl", rel.get("Target"))).lstrip("/")
    if not path.startswith("xl/worksheets/") or rel.get("TargetMode") == "External":
        raise ValueError("无法定位原工作表")
    return path


def capture_mapping(content: bytes, sheet_name: str, table: dict, import_info: dict) -> dict:
    mapping = {
        "sha256": hashlib.sha256(content).hexdigest(),
        "dataRange": import_info["dataRange"],
        "rowIds": [row["id"] for row in table["rows"]],
        "columnIds": [col["id"] for col in table["columns"]],
        "formulas": {}, "merged": [], "reasons": [],
    }
    reasons = mapping["reasons"]
    with ZipFile(BytesIO(content)) as archive:
        paths = archive.namelist()
        if sum(item.file_size for item in archive.infolist()) > _MAX_TEMPLATE_BYTES:
            reasons.append("原文件解压后超过模板回写上限 256 MB")
            return mapping
        if len(paths) != len(set(paths)) or any(
            p.lower().startswith("_xmlsignatures/") or p.lower().endswith("vbaproject.bin")
            for p in paths
        ):
            reasons.append("不支持带数字签名、宏或重复部件的文件")
        try:
            path = _sheet_path(archive, _read(archive, _BOOK), sheet_name)
            sheet = _read(archive, path)
        except (KeyError, ValueError, TypeError, StopIteration, xml.XMLSyntaxError):
            reasons.append("无法定位原始单元格")
            return mapping
        if sheet.find(_NS + "sheetProtection") is not None:
            reasons.append("工作表受保护")
        if any(not row.get("r") for row in sheet.iter(_NS + "row")):
            reasons.append("原始行缺少坐标")
        mapping["merged"] = [m.get("ref") for m in sheet.iter(_NS + "mergeCell")]
        area = mapping["dataRange"]
        for cell in sheet.iter(_NS + "c"):
            if not cell.get("r"):
                if "原始单元格缺少坐标" not in reasons:
                    reasons.append("原始单元格缺少坐标")
                continue
            formula = cell.find(_NS + "f")
            if formula is not None:
                # Compatibility and Agent results must not expose formulas outside the imported range.
                y, x = coordinate_to_tuple(cell.get("r"))
                if not (area["startRow"] <= y <= area["endRow"] and area["startCol"] <= x <= area["endCol"]):
                    if formula.get("t") in {"array", "dataTable"}:
                        reasons.append("导入区域外包含数组公式或模拟运算表")
                    continue
                if formula.get("t", "normal") != "normal" or not formula.text:
                    if "共享公式、数组公式或模拟运算表" not in reasons:
                        reasons.append("共享公式、数组公式或模拟运算表")
                mapping["formulas"][cell.get("r")] = "=" + (formula.text or "")
    return mapping


def _typed(value, column_type):
    if value is None:
        return None, None
    if column_type == "date":
        dt = datetime.fromisoformat(str(value))
        if dt.tzinfo is not None:
            raise ValueError("日期不能包含时区")
        return "date", dt
    if isinstance(value, bool):
        return "b", "1" if value else "0"
    if isinstance(value, (int, float)) and math.isfinite(value):
        return "n", str(value)
    if isinstance(value, str) and len(value) <= 32767:
        xml.Element("t").text = value  # validate XML characters before reporting compatibility
        return "inlineStr", value
    raise ValueError("不支持的单元格值")


def _structure_matches(before, after, mapping):
    if (before.get("merges") or []) != (after.get("merges") or []):
        return False
    if any(before.get(k) != after.get(k) for k in ("columns", "columnOrder", "view", "summaries")):
        return False
    if [col["id"] for col in after["columns"]] != mapping["columnIds"]:
        return False
    if any([row["id"] for row in table["rows"]] != mapping["rowIds"] for table in (before, after)):
        return False
    return all(
        {k: v for k, v in a.items() if k != "cells"} == {k: v for k, v in b.items() if k != "cells"}
        for a, b in zip(before["rows"], after["rows"], strict=True)
    )


def _inspect(entries):
    reasons, sheets, updates = [], [], {}
    total = 0
    for entry in entries:
        name, mapping = entry["sheetName"], entry["mapping"]
        before, after = entry["initialTable"], entry["table"]
        reasons.extend(f"{name}：{r}" for r in mapping["reasons"])
        formulas = mapping["formulas"]
        result = dict(sheetName=name, tableId=entry["tableId"], changedCells=0,
                      formulas=formulas, formulaCount=len(formulas), formulaCells=list(formulas), changes=[])
        sheets.append(result)
        if not _structure_matches(before, after, mapping):
            reasons.append(f"{name}：行列结构、顺序或格式已变化")
            continue
        area = mapping["dataRange"]
        merged = [range_boundaries(ref) for ref in mapping["merged"]]
        edits = updates[name] = {}
        for y, (a, b) in enumerate(zip(before["rows"], after["rows"]), area["startRow"]):
            for x, col in enumerate(after["columns"], area["startCol"]):
                old, new = a["cells"].get(col["key"]), b["cells"].get(col["key"])
                if old == new and isinstance(old, bool) == isinstance(new, bool):
                    continue
                coord = f"{get_column_letter(x)}{y}"
                result["changedCells"] += 1
                total += 1
                if len(result["changes"]) < 100:
                    result["changes"].append(dict(cell=coord, before=old, after=new))
                try:
                    if coord in formulas:
                        raise ValueError("公式单元格已被修改")
                    if any(left <= x <= right and top <= y <= bottom and (x, y) != (left, top)
                           for left, top, right, bottom in merged):
                        raise ValueError("合并区域的非首单元格")
                    edits.setdefault(y, {})[x] = _typed(new, col["type"])
                except (ValueError, OverflowError) as exc:
                    if len(reasons) < 100:
                        reasons.append(f"{name}!{coord}：{exc}")
    for sheet in sheets:
        sheet["pendingRecalculation"] = bool(sheet["formulaCount"] and (total or reasons))
    return dict(compatible=not reasons, reasons=reasons, changedCells=total, sheets=sheets), updates


def inspect_changes(entries) -> dict:
    return _inspect(entries)[0]


def _write(cell, kind, value, epoch):
    if cell.find(_NS + "f") is not None:
        raise ValueError("不能覆盖公式")
    for tag in ("v", "is"):
        child = cell.find(_NS + tag)
        if child is not None:
            cell.remove(child)
    cell.attrib.pop("t", None)
    if kind is None:
        return
    if kind == "date":
        if cell.get("s"):
            kind, value = "n", str(to_excel(value, epoch))
        else:
            kind, value = "d", value.isoformat()
    cell.set("t", kind)
    if kind == "inlineStr":
        child = xml.Element(_NS + "is")
        t = xml.SubElement(child, _NS + "t")
        t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
        t.text = value
    else:
        child = xml.Element(_NS + "v")
        child.text = value
    cell.insert(0, child)


def _patch_sheet(sheet, edits, epoch):
    data = sheet.find(_NS + "sheetData")
    if data is None:
        raise ValueError("无法定位工作表数据")
    rows = {int(r.get("r")): r for r in data.iterchildren(_NS + "row") if r.get("r")}
    for y, columns in edits.items():
        row = rows.get(y)
        if row is None:
            row = xml.Element(_NS + "row", r=str(y))
            idx = next((i for i, r in enumerate(data) if int(r.get("r")) > y), len(data))
            data.insert(idx, row)
        cells = {coordinate_to_tuple(c.get("r"))[1]: c for c in row.iterchildren(_NS + "c")}
        for x, (kind, value) in columns.items():
            cell = cells.get(x)
            if cell is None:
                cell = xml.Element(_NS + "c", r=f"{get_column_letter(x)}{y}")
                row.insert(sum(i < x for i in cells), cell)
                cells[x] = cell
                row.attrib.pop("spans", None)
            _write(cell, kind, value, epoch)


def _force_recalc(book):
    calc = book.find(_NS + "calcPr")
    if calc is None:
        calc = xml.Element(_NS + "calcPr")
        preceding = {"fileVersion", "fileSharing", "workbookPr", "workbookProtection", "bookViews",
                     "sheets", "functionGroups", "externalReferences", "definedNames"}
        pos = max(i for i, e in enumerate(book) if isinstance(e.tag, str) and xml.QName(e).localname in preceding)
        book.insert(pos + 1, calc)
    calc.attrib.update({"calcMode": "auto", "fullCalcOnLoad": "1", "forceFullCalc": "1"})


def render_template(content: bytes, entries) -> bytes:
    digest = hashlib.sha256(content).hexdigest()
    if not entries or any(entry["mapping"]["sha256"] != digest for entry in entries):
        raise ValueError("请选择导入时使用的 Excel 原件")
    report, updates = _inspect(entries)
    if not report["compatible"]:
        raise ValueError("；".join(report["reasons"]))
    if not report["changedCells"]:
        return content
    output = BytesIO()
    with ZipFile(BytesIO(content)) as source, ZipFile(output, "w") as target:
        book = _read(source, _BOOK)
        _force_recalc(book)
        props = book.find(_NS + "workbookPr")
        mac = props is not None and props.get("date1904") in ("1", "true")
        epoch = CALENDAR_MAC_1904 if mac else CALENDAR_WINDOWS_1900
        changes = {_sheet_path(source, book, name): edits for name, edits in updates.items() if edits}
        target.comment = source.comment
        for item in source.infolist():
            path = item.filename
            if path == _BOOK:
                raw = xml.tostring(book, encoding="utf-8")
            elif path in changes:
                sheet = _read(source, path)
                _patch_sheet(sheet, changes[path], epoch)
                raw = xml.tostring(sheet, encoding="utf-8")
            else:
                raw = source.read(item)
            target.writestr(item, raw)
    return output.getvalue()
