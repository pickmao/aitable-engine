"""Customer-hosted XLSX preview and export without legacy import stores."""
from __future__ import annotations

import base64
import binascii
from copy import deepcopy
from io import BytesIO
import json
from pathlib import Path
import posixpath
import re
from typing import Any
from urllib.parse import unquote
import xml.etree.ElementTree as ET
import zipfile

from fastapi import APIRouter, Depends, Request
from openpyxl import load_workbook
from openpyxl.utils.cell import range_boundaries
from pydantic import BaseModel, ConfigDict, Field, StrictInt

from app.developer import service
from app.developer.auth import CustomerIdentity, customer_identity
from app.developer.errors import DeveloperError
from app.developer.router import DeveloperRoute, success
from app.expr import evaluate_table
from app.services.excel_export_service_v2 import (
    EXCEL_MIME_TYPE, ExcelExportError, build_excel_workbook_v2,
)
from app.services.excel_import_contracts_v2 import ExcelImportError
from app.services.excel_import_service_v2 import build_table_from_excel_bytes
from app.services.table_store_provider_v2 import get_table_store_v2

MAX_IMPORT_BYTES = 5 * 1024 * 1024
MAX_BASE64_CHARS = 4 * ((MAX_IMPORT_BYTES + 2) // 3)
MAX_JSON_BYTES = 8 * 1024 * 1024
MAX_ZIP_BYTES = 32 * 1024 * 1024
MAX_ZIP_RATIO = 200
MAX_ZIP_ENTRIES = 512
MAX_WORKSHEETS = 32
MAX_WORKSHEET_ROWS = 10001
MAX_IMPORT_COLUMNS = 50
MAX_WORKBOOK_CELLS = 1_000_000


class PreviewWorkbook(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    contentBase64: str = Field(min_length=1, max_length=MAX_BASE64_CHARS)
    filename: str = Field(min_length=1, max_length=255)
    sheetName: str | None = Field(default=None, min_length=1, max_length=31)


class ExportWorkbook(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    snapshotVersion: StrictInt | None = Field(default=None, ge=1)


router = APIRouter(prefix="/integrations/v1", tags=["Developer Excel"], route_class=DeveloperRoute)


def _bounded_json(value: Any) -> None:
    try:
        encoded = json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
    except (ValueError, TypeError, RecursionError) as exc:
        raise DeveloperError("invalid_input", "Workbook values must be finite JSON data.") from exc
    if len(encoded) > MAX_JSON_BYTES:
        raise DeveloperError("budget_exceeded", "Workbook exceeds the 8 MiB response limit.")


def _sheet_bounds(content: bytes, *, worksheet: bool = False) -> tuple[int, int] | None:
    """Bound sparse dimensions as well as real cells before openpyxl expands them."""
    max_row = max_column = 0
    row_counter = column_counter = 0
    first_element = True
    for event, element in ET.iterparse(BytesIO(content), events=("start", "end")):
        if event == "end":
            element.clear()
            continue
        tag = element.tag.rsplit("}", 1)[-1]
        if first_element:
            worksheet = worksheet or tag == "worksheet"
            first_element = False
        if not worksheet:
            continue
        if tag in {"dimension", "mergeCell"}:
            reference = element.attrib.get("ref")
        elif tag == "c":
            reference = element.attrib.get("r")
            if not reference:
                column_counter += 1
                if row_counter < 1:
                    raise ValueError("Cell is outside a worksheet row")
                max_row = max(max_row, row_counter)
                max_column = max(max_column, column_counter)
        elif tag == "row":
            row_counter = int(element.attrib["r"]) if "r" in element.attrib else row_counter + 1
            column_counter = 0
            if row_counter < 1:
                raise ValueError("Invalid worksheet row")
            max_row = max(max_row, row_counter)
            reference = None
        else:
            reference = None
        if reference:
            start_col, start_row, end_col, end_row = range_boundaries(reference)
            if any(value is None for value in (start_col, start_row, end_col, end_row)):
                raise ValueError("Unbounded worksheet range")
            if start_col < 1 or start_row < 1 or end_col < start_col or end_row < start_row:
                raise ValueError("Invalid worksheet range")
            if tag == "c":
                if start_col != end_col or start_row != end_row:
                    raise ValueError("Invalid worksheet cell coordinate")
                column_counter = end_col
            max_column = max(max_column, end_col)
            max_row = max(max_row, end_row)
        if max_row > MAX_WORKSHEET_ROWS or max_column > MAX_IMPORT_COLUMNS:
            raise DeveloperError("budget_exceeded", "Workbook exceeds 50 columns or 10000 data rows.")
    return (max_row, max_column) if worksheet else None


def _check_xml(content: bytes) -> None:
    if b"\x00" in content:
        raise DeveloperError("invalid_input", "Workbook XML encoding is unsupported.")
    if re.search(br"<!\s*(?:DOCTYPE|ENTITY)\b", content, re.IGNORECASE):
        raise DeveloperError("invalid_input", "Workbook XML declarations are unsupported.")


def _looks_like_xml(content: bytes) -> bool:
    value = content.lstrip(b" \t\r\n")
    if value.startswith(b"\xef\xbb\xbf"):
        value = value[3:].lstrip(b" \t\r\n")
    return value.startswith((b"<", b"\x00<", b"\xff\xfe", b"\xfe\xff", b"\x00\x00\xfe\xff", b"\x00\x00\x00<"))


def _xml_parts(parts: dict[str, bytes]) -> tuple[set[str], set[str]]:
    """Identify OPC XML by content types and relationships, not ZIP suffixes."""
    _check_xml(parts["[Content_Types].xml"])
    manifest = ET.fromstring(parts["[Content_Types].xml"])
    defaults: dict[str, set[str]] = {}
    overrides: dict[str, set[str]] = {}
    for item in manifest:
        content_type = item.attrib.get("ContentType", "").lower().split(";", 1)[0]
        if item.tag.rsplit("}", 1)[-1] == "Override":
            name = item.attrib.get("PartName", "").lstrip("/")
            for candidate in {name, unquote(name)}:
                overrides.setdefault(candidate, set()).add(content_type)
        elif item.tag.rsplit("}", 1)[-1] == "Default":
            defaults.setdefault(item.attrib.get("Extension", "").lower(), set()).add(content_type)
    xml_parts: set[str] = set()
    worksheets: set[str] = set()
    relationships: set[str] = set()
    for name, content in parts.items():
        types = overrides.get(name, defaults.get(Path(name).suffix.lstrip(".").lower(), set()))
        if name.lower().endswith((".xml", ".rels")) or any(
                value.endswith("+xml") or value in {"application/xml", "text/xml"} for value in types) or _looks_like_xml(content):
            xml_parts.add(name)
        if any(value.endswith(".worksheet+xml") for value in types):
            worksheets.add(name)
        if name.lower().endswith(".rels") or any(value.endswith(".relationships+xml") for value in types):
            relationships.add(name)
    for name in relationships:
        _check_xml(parts[name])
        relationships_root = ET.fromstring(parts[name])
        folder = posixpath.dirname(name)
        if posixpath.basename(folder) == "_rels":
            folder = posixpath.dirname(folder)
        for relationship in relationships_root:
            if relationship.attrib.get("TargetMode", "").lower() == "external":
                continue
            if relationship.attrib.get("Type", "").rsplit("/", 1)[-1].lower() not in {
                    "worksheet", "chartsheet", "dialogsheet", "macrosheet", "intlmacrosheet"}:
                continue
            target = relationship.attrib.get("Target", "")
            target = posixpath.normpath(target.lstrip("/") if target.startswith("/") else posixpath.join(folder, target))
            for candidate in {target, unquote(target)}:
                if candidate in parts:
                    worksheets.add(candidate)
    return xml_parts | worksheets, worksheets


def _decode_workbook(body: PreviewWorkbook) -> bytes:
    if Path(body.filename).suffix.lower() != ".xlsx":
        raise DeveloperError("invalid_input", "Only .xlsx workbooks are supported.")
    try:
        content = base64.b64decode(body.contentBase64, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise DeveloperError("invalid_input", "contentBase64 must contain valid base64 workbook bytes.") from exc
    if not content or len(content) > MAX_IMPORT_BYTES:
        raise DeveloperError("budget_exceeded", "Workbook exceeds the 5 MiB upload limit.")
    try:
        with zipfile.ZipFile(BytesIO(content)) as archive:
            entries = archive.infolist()
            if len(entries) > MAX_ZIP_ENTRIES:
                raise DeveloperError("budget_exceeded", "Workbook has too many archive entries.")
            expanded = sum(entry.file_size for entry in entries)
            compressed = sum(entry.compress_size for entry in entries)
            if expanded > MAX_ZIP_BYTES or expanded > max(1, compressed) * MAX_ZIP_RATIO:
                raise DeveloperError("budget_exceeded", "Workbook archive expands beyond the permitted limit.")
            names = [entry.filename for entry in entries]
            if len(set(names)) != len(names) or any(entry.flag_bits & 1 for entry in entries):
                raise DeveloperError("invalid_input", "Encrypted or ambiguous workbook archives are unsupported.")
            if "[Content_Types].xml" not in names or "xl/workbook.xml" not in names:
                raise DeveloperError("invalid_input", "The uploaded archive is not an XLSX workbook.")
            if any(name.lower().endswith("vbaproject.bin") for name in names):
                raise DeveloperError("invalid_input", "Macro workbooks are unsupported.")
            parts: dict[str, bytes] = {}
            for entry in entries:
                if entry.is_dir():
                    continue
                if entry.file_size > max(1, entry.compress_size) * MAX_ZIP_RATIO:
                    raise DeveloperError("budget_exceeded", "Workbook archive compression exceeds the permitted ratio.")
                # Reading every bounded entry also validates CRCs before the
                # richer parser sees malformed or truncated XML/media.
                parts[entry.filename] = archive.read(entry)
            xml_parts, worksheets = _xml_parts(parts)
            worksheet_count = cells = 0
            for name in xml_parts:
                _check_xml(parts[name])
                bounds = _sheet_bounds(parts[name], worksheet=name in worksheets)
                if bounds is not None:
                    worksheet_count += 1
                    row_count, column_count = bounds
                    cells += row_count * column_count
            if worksheet_count > MAX_WORKSHEETS or cells > MAX_WORKBOOK_CELLS:
                raise DeveloperError("budget_exceeded", "Workbook has too many worksheets or cells.")
    except DeveloperError:
        raise
    except (zipfile.BadZipFile, ET.ParseError, RuntimeError, ValueError, LookupError, OSError, NotImplementedError) as exc:
        raise DeveloperError("invalid_input", "Workbook is invalid, damaged, or encrypted.") from exc
    return content


@router.post("/excel/preview")
def preview_workbook(body: PreviewWorkbook, request: Request,
                     identity: CustomerIdentity = Depends(customer_identity)):
    identity.authorize("table:read")
    identity.authorize("table:create")
    content = _decode_workbook(body)
    try:
        table, info = build_table_from_excel_bytes(content, filename=body.filename, sheet_name=body.sheetName)
    except ExcelImportError as exc:
        reason = "budget_exceeded" if exc.reason in {"file_too_large", "too_many_rows", "too_many_columns"} else "invalid_input"
        raise DeveloperError(reason, exc.message) from exc
    except Exception as exc:
        # Do not return parser details or arbitrary workbook content in errors.
        raise DeveloperError("invalid_input", "Workbook could not be parsed.") from exc
    service.validate_initial_table(table)
    selected = info["sheetName"]
    sheets = [{"name": name, **({"rowCount": len(table["rows"]), "columnCount": len(table["columns"])} if name == selected else {})}
        for name in info.get("sheets", [selected])]
    warnings = [str(warning.get("message") or warning.get("code") or "Workbook import warning")
        if isinstance(warning, dict) else str(warning) for warning in info.get("warnings", [])]
    data = {"sheets": sheets, "sheetName": selected, "table": table, "warnings": warnings}
    _bounded_json(data)
    return success(request, data)


def _source_position(identifier: Any, prefix: str, index: int, start: int) -> int:
    match = re.fullmatch(re.escape(prefix) + r"([1-9]\d*|0+[1-9]\d*)", str(identifier or ""))
    return start + (int(match.group(1)) - 1 if match else index)


def _merge_export(content: bytes, table: dict[str, Any]) -> bytes:
    """Restore native and imported data merges on the exporter's new header row."""
    native = table.get("merges") or []
    metadata = (table.get("view") or {}).get("excel") or (table.get("meta") or {}).get("excel") or {}
    imported = metadata.get("mergedCells") or []
    if not native and not imported:
        return content
    rows = table.get("rows", [])
    by_id = {column["id"]: column for column in table.get("columns", [])}
    columns = [by_id.pop(column_id) for column_id in table.get("columnOrder", []) if column_id in by_id]
    columns.extend(by_id.values())
    row_positions = {row["id"]: index + 2 for index, row in enumerate(rows)}
    column_positions = {column["id"]: index + 1 for index, column in enumerate(columns)}
    ranges: list[tuple[int, int, int, int]] = []

    def add_range(row_indexes: list[int], column_indexes: list[int]) -> None:
        if not row_indexes or not column_indexes:
            return
        rr, cc = sorted(set(row_indexes)), sorted(set(column_indexes))
        if rr != list(range(rr[0], rr[-1] + 1)) or cc != list(range(cc[0], cc[-1] + 1)):
            raise DeveloperError("invalid_input", "Cannot export a non-contiguous merged region.")
        rectangle = (rr[0], rr[-1], cc[0], cc[-1])
        if rectangle in ranges or (len(rr) == 1 and len(cc) == 1):
            return
        for r1, r2, c1, c2 in ranges:
            if rr[0] <= r2 and rr[-1] >= r1 and cc[0] <= c2 and cc[-1] >= c1:
                raise DeveloperError("invalid_input", "Cannot export overlapping merged regions.")
        ranges.append(rectangle)

    for merge in native:
        add_range([row_positions[row_id] for row_id in merge.get("rowIds", []) if row_id in row_positions],
            [column_positions[column_id] for column_id in merge.get("columnIds", []) if column_id in column_positions])
    data_range = metadata.get("dataRange") or {}
    for merge in imported:
        try:
            min_row, max_row = int(merge["startRow"]), int(merge["endRow"])
            min_col, max_col = int(merge["startCol"]), int(merge["endCol"])
        except (KeyError, TypeError, ValueError):
            continue
        add_range([index + 2 for index, row in enumerate(rows)
                if min_row <= _source_position(row.get("id"), "row_", index, int(data_range.get("startRow") or 1)) <= max_row],
            [index + 1 for index, column in enumerate(columns)
                if min_col <= _source_position(column.get("id"), "col_", index, int(data_range.get("startCol") or 1)) <= max_col])
    workbook = load_workbook(BytesIO(content))
    try:
        sheet = workbook.active
        for row_start, row_end, column_start, column_end in ranges:
            sheet.merge_cells(start_row=row_start, end_row=row_end, start_column=column_start, end_column=column_end)
        output = BytesIO()
        workbook.save(output)
        return output.getvalue()
    finally:
        workbook.close()


@router.post("/tables/{table_id}/export-xlsx")
def export_workbook(table_id: str, body: ExportWorkbook, request: Request,
                    identity: CustomerIdentity = Depends(customer_identity)):
    identity.authorize("table:read")
    identity.authorize("table:export")
    with service.session(identity):
        state = service.table_state(identity, table_id)
        raw = get_table_store_v2().get_table(identity.internal_table_id(table_id))
        if not isinstance(raw, dict):
            raise DeveloperError("not_found", "Table not found.", status=404)
        version = int(raw.get("version") or state.get("version") or 1)
        if body.snapshotVersion is not None and body.snapshotVersion != version:
            raise DeveloperError("precondition_failed", "Table version changed. Reload before exporting.", status=409,
                details={"currentVersion": version})
        _bounded_json(raw)
        try:
            table = evaluate_table(deepcopy(raw))
            _bounded_json(table)
            content, _rows, _columns = build_excel_workbook_v2(table)
            content = _merge_export(content, table)
        except ExcelExportError as exc:
            raise DeveloperError(exc.error_type, str(exc), status=exc.status_code, details=exc.details) from exc
        except (ValueError, TypeError, OverflowError) as exc:
            if isinstance(exc, DeveloperError):
                raise
            raise DeveloperError("invalid_input", "Table could not be exported.") from exc
        name = str((table.get("meta") or {}).get("name") or table_id)
        stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")[:100] or "table"
        if stem.lower().endswith(".xlsx"):
            stem = stem[:-5] or "table"
        data = {"filename": f"{stem}-v{version}.xlsx", "contentType": EXCEL_MIME_TYPE,
            "contentBase64": base64.b64encode(content).decode("ascii"), "snapshotVersion": version}
        _bounded_json(data)
        return success(request, data)
