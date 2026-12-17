from __future__ import annotations

import base64
from typing import Any

from openpyxl.cell.cell import Cell
from openpyxl.utils.cell import coordinate_to_tuple, get_column_letter, range_boundaries


MAX_EXCEL_IMAGE_THUMBNAIL_BYTES = 256 * 1024


def comment_infos(rows: list[Any]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for row in rows:
        for cell in row:
            if not isinstance(cell, Cell):
                continue
            comment = getattr(cell, "comment", None)
            if comment is None:
                continue
            text = str(getattr(comment, "text", "") or "")
            info = {
                "cell": cell.coordinate,
                "row": cell.row,
                "col": cell.column,
                "text": text[:1000],
                "originalTextLength": len(text),
            }
            if len(text) > 1000:
                info["textTruncated"] = True
            author = str(getattr(comment, "author", "") or "")
            if author:
                info["author"] = author[:200]
            result.append(info)
    return result


def comment_summary(comments: list[dict[str, Any]]) -> dict[str, Any]:
    by_author: dict[str, int] = {}
    authored_count = 0
    empty_text_count = 0
    text_truncated_count = 0
    text_length_total = 0
    max_text_length = 0
    max_original_text_length = 0
    for comment in comments:
        author = str(comment.get("author") or "unknown")
        by_author[author] = by_author.get(author, 0) + 1
        if comment.get("author"):
            authored_count += 1
        text = str(comment.get("text") or "")
        text_length = len(text)
        text_length_total += text_length
        max_text_length = max(max_text_length, text_length)
        original_text_length = comment.get("originalTextLength")
        if not isinstance(original_text_length, int):
            original_text_length = text_length
        max_original_text_length = max(max_original_text_length, original_text_length)
        if comment.get("textTruncated"):
            text_truncated_count += 1
        if not text:
            empty_text_count += 1
    return {
        "total": len(comments),
        "authoredCount": authored_count,
        "emptyTextCount": empty_text_count,
        "textTruncatedCount": text_truncated_count,
        "textLengthTotal": text_length_total,
        "maxTextLength": max_text_length,
        "maxOriginalTextLength": max_original_text_length,
        "byAuthor": dict(sorted(by_author.items())),
    }


def image_mime_type(image_format: str) -> str:
    normalized = image_format.strip().lower()
    if normalized in {"jpg", "jpeg"}:
        return "image/jpeg"
    if normalized == "gif":
        return "image/gif"
    if normalized == "bmp":
        return "image/bmp"
    if normalized == "webp":
        return "image/webp"
    return "image/png"


def image_binary_bytes(image: Any) -> bytes | None:
    try:
        image_data = image._data()
    except Exception:
        return None
    return image_data if isinstance(image_data, bytes) else None


def image_infos(images: list[Any]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for index, image in enumerate(images, start=1):
        anchor = getattr(image, "anchor", None)
        start_row: int | None = None
        start_col: int | None = None
        end_row: int | None = None
        end_col: int | None = None
        ref: str | None = None
        if isinstance(anchor, str):
            try:
                start_row, start_col = coordinate_to_tuple(anchor)
                ref = anchor
            except ValueError:
                pass
        else:
            anchor_from = getattr(anchor, "_from", None)
            if anchor_from is not None:
                start_row = int(getattr(anchor_from, "row", 0)) + 1
                start_col = int(getattr(anchor_from, "col", 0)) + 1
            anchor_to = getattr(anchor, "to", None)
            if anchor_to is not None:
                end_row = int(getattr(anchor_to, "row", 0)) + 1
                end_col = int(getattr(anchor_to, "col", 0)) + 1
        if start_row is not None and start_col is not None:
            ref = ref or f"{get_column_letter(start_col)}{start_row}"
        info: dict[str, Any] = {
            "id": f"image_{index:03d}",
            "ref": ref,
            "startRow": start_row,
            "startCol": start_col,
            "widthPx": int(getattr(image, "width", 0) or 0),
            "heightPx": int(getattr(image, "height", 0) or 0),
        }
        if end_row is not None and end_col is not None:
            info["endRow"] = end_row
            info["endCol"] = end_col
        image_format = str(getattr(image, "format", "") or "")
        if image_format:
            info["format"] = image_format
        image_bytes = image_binary_bytes(image)
        if image_bytes is not None:
            info["binarySize"] = len(image_bytes)
            mime_type = image_mime_type(image_format)
            info["mimeType"] = mime_type
            if len(image_bytes) <= MAX_EXCEL_IMAGE_THUMBNAIL_BYTES:
                encoded_image = base64.b64encode(image_bytes).decode("ascii")
                info["thumbnailDataUrl"] = f"data:{mime_type};base64,{encoded_image}"
        image_path = str(getattr(image, "path", "") or "")
        if image_path:
            info["path"] = image_path
        result.append(info)
    return result


def image_summary(images: list[dict[str, Any]]) -> dict[str, Any]:
    by_mime_type: dict[str, int] = {}
    thumbnail_count = 0
    binary_size_total = 0
    max_binary_size = 0
    oversized_thumbnail_count = 0
    for image in images:
        mime_type = str(image.get("mimeType") or "unknown")
        by_mime_type[mime_type] = by_mime_type.get(mime_type, 0) + 1
        if image.get("thumbnailDataUrl"):
            thumbnail_count += 1
        binary_size = image.get("binarySize")
        if isinstance(binary_size, (int, float)):
            binary_size_value = int(binary_size)
            binary_size_total += binary_size_value
            max_binary_size = max(max_binary_size, binary_size_value)
            if binary_size_value > MAX_EXCEL_IMAGE_THUMBNAIL_BYTES and not image.get("thumbnailDataUrl"):
                oversized_thumbnail_count += 1
    return {
        "total": len(images),
        "thumbnailCount": thumbnail_count,
        "metadataOnlyCount": len(images) - thumbnail_count,
        "oversizedThumbnailCount": oversized_thumbnail_count,
        "binarySizeTotal": binary_size_total,
        "maxBinarySize": max_binary_size,
        "thumbnailByteLimit": MAX_EXCEL_IMAGE_THUMBNAIL_BYTES,
        "byMimeType": dict(sorted(by_mime_type.items())),
    }


def drawing_anchor_info(anchor: Any) -> dict[str, Any]:
    start_row: int | None = None
    start_col: int | None = None
    end_row: int | None = None
    end_col: int | None = None
    ref: str | None = None
    if isinstance(anchor, str):
        try:
            start_row, start_col = coordinate_to_tuple(anchor)
            ref = anchor
        except ValueError:
            pass
    else:
        anchor_from = getattr(anchor, "_from", None)
        if anchor_from is not None:
            start_row = int(getattr(anchor_from, "row", 0)) + 1
            start_col = int(getattr(anchor_from, "col", 0)) + 1
        anchor_to = getattr(anchor, "to", None)
        if anchor_to is not None:
            end_row = int(getattr(anchor_to, "row", 0)) + 1
            end_col = int(getattr(anchor_to, "col", 0)) + 1
    if start_row is not None and start_col is not None:
        ref = ref or f"{get_column_letter(start_col)}{start_row}"
    result: dict[str, Any] = {"ref": ref, "startRow": start_row, "startCol": start_col}
    if end_row is not None and end_col is not None:
        result["endRow"] = end_row
        result["endCol"] = end_col
    return result


def chart_title_text(chart: Any) -> str | None:
    title = getattr(chart, "title", None)
    if title is None:
        return None
    try:
        paragraphs = getattr(getattr(title, "tx", None), "rich", None).p
        parts: list[str] = []
        for paragraph in paragraphs or []:
            for run in getattr(paragraph, "r", []) or []:
                text = getattr(run, "t", None)
                if text:
                    parts.append(str(text))
        if parts:
            return "".join(parts)[:200]
    except AttributeError:
        pass
    text = str(title).strip()
    return text[:200] if text else None


def chart_infos(charts: list[Any]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for index, chart in enumerate(charts, start=1):
        info: dict[str, Any] = {
            "id": f"chart_{index:03d}",
            "chartType": chart.__class__.__name__,
            "seriesCount": len(getattr(chart, "series", []) or []),
        }
        info.update(drawing_anchor_info(getattr(chart, "anchor", None)))
        title = chart_title_text(chart)
        if title:
            info["title"] = title
        chart_style = getattr(chart, "style", None)
        if chart_style is not None:
            info["style"] = chart_style
        width = getattr(chart, "width", None)
        height = getattr(chart, "height", None)
        if width is not None:
            info["widthCm"] = width
        if height is not None:
            info["heightCm"] = height
        result.append(info)
    return result


def chart_summary(charts: list[dict[str, Any]]) -> dict[str, Any]:
    by_chart_type: dict[str, int] = {}
    titled_count = 0
    series_total = 0
    max_series_count = 0
    chart_without_series_count = 0
    anchored_count = 0
    for chart in charts:
        chart_type = str(chart.get("chartType") or "unknown")
        by_chart_type[chart_type] = by_chart_type.get(chart_type, 0) + 1
        if chart.get("title"):
            titled_count += 1
        series_count = chart.get("seriesCount")
        if isinstance(series_count, (int, float)):
            series_count_value = int(series_count)
            series_total += series_count_value
            max_series_count = max(max_series_count, series_count_value)
            if series_count_value == 0:
                chart_without_series_count += 1
        if chart.get("ref"):
            anchored_count += 1
    return {
        "total": len(charts),
        "anchoredCount": anchored_count,
        "titledCount": titled_count,
        "seriesTotal": series_total,
        "maxSeriesCount": max_series_count,
        "chartWithoutSeriesCount": chart_without_series_count,
        "byChartType": dict(sorted(by_chart_type.items())),
    }


def pivot_table_infos(pivots: list[Any]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for index, pivot in enumerate(pivots, start=1):
        location = getattr(pivot, "location", None)
        ref = str(getattr(location, "ref", "") or getattr(pivot, "ref", "") or "")
        info: dict[str, Any] = {
            "id": f"pivot_{index:03d}",
            "name": str(getattr(pivot, "name", "") or getattr(pivot, "displayName", "") or f"PivotTable {index}")[:200],
        }
        if ref:
            info["ref"] = ref
            try:
                min_col, min_row, max_col, max_row = range_boundaries(ref)
                info.update({
                    "startRow": min_row,
                    "endRow": max_row,
                    "startCol": min_col,
                    "endCol": max_col,
                })
            except ValueError:
                pass
        cache_id = getattr(pivot, "cacheId", None)
        if cache_id is not None:
            info["cacheId"] = cache_id
        for source_attr, target_key in (
            ("dataCaption", "dataCaption"),
            ("grandTotalCaption", "grandTotalCaption"),
            ("updatedVersion", "updatedVersion"),
            ("createdVersion", "createdVersion"),
            ("minRefreshableVersion", "minRefreshableVersion"),
        ):
            value = getattr(pivot, source_attr, None)
            if value is not None:
                info[target_key] = str(value)[:200] if isinstance(value, str) else value
        for source_attr, target_key in (
            ("pivotFields", "fieldCount"),
            ("rowFields", "rowFieldCount"),
            ("colFields", "columnFieldCount"),
            ("dataFields", "dataFieldCount"),
        ):
            count = len(getattr(pivot, source_attr, []) or [])
            if count:
                info[target_key] = count
        result.append(info)
    return result


def pivot_table_summary(pivot_tables: list[dict[str, Any]]) -> dict[str, Any]:
    cache_ids: set[Any] = set()
    totals = {"field": 0, "row": 0, "column": 0, "data": 0}
    maxima = {"field": 0, "row": 0, "column": 0, "data": 0}
    ranged_count = 0
    count_fields = (
        ("fieldCount", "field"),
        ("rowFieldCount", "row"),
        ("columnFieldCount", "column"),
        ("dataFieldCount", "data"),
    )
    for pivot_table in pivot_tables:
        if pivot_table.get("ref"):
            ranged_count += 1
        if pivot_table.get("cacheId") is not None:
            cache_ids.add(pivot_table["cacheId"])
        for field_name, key in count_fields:
            value = pivot_table.get(field_name)
            if isinstance(value, (int, float)):
                count = int(value)
                totals[key] += count
                maxima[key] = max(maxima[key], count)
    return {
        "total": len(pivot_tables),
        "rangedCount": ranged_count,
        "cacheCount": len(cache_ids),
        "fieldTotal": totals["field"],
        "rowFieldTotal": totals["row"],
        "columnFieldTotal": totals["column"],
        "dataFieldTotal": totals["data"],
        "maxFieldCount": maxima["field"],
        "maxRowFieldCount": maxima["row"],
        "maxColumnFieldCount": maxima["column"],
        "maxDataFieldCount": maxima["data"],
    }
