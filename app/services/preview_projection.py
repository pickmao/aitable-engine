"""Optional store extension for summaries and bounded, row-local previews."""
import os

from app.expr.validation import _has_aggregate_function


def project(store, table_id, version, start=0, count=0):
    reader = getattr(store, "read_row_slice", None)
    if not callable(reader) or os.getenv("AITABLE_PROJECTED_READS", "1").lower() in {"0", "off", "no", "false"}:
        return None
    if count > 1000 or start > 2**31 - 1:
        return None
    result = reader(table_id, start, count)
    if result is None or result["version"] != version:
        return None
    # Aggregates need the whole column, even when only one row is visible.
    if count and any(c.get("type") == "formula" and _has_aggregate_function(c.get("expr") or "")
                     for c in result["columns"]):
        return None
    return result
