"""Logical history candidates derived only from committed append-only facts."""
from __future__ import annotations

def history_meta(entry):
    return (entry.get("original_tx") or {}).get("meta") or entry.get("meta") or {}

def history_candidates(history, *, actor_user_id, owner=False, session_id=None):
    undo, redo = [], []
    for entry in history:
        meta = history_meta(entry)
        if session_id is not None and (meta.get("history_session_id") != session_id or meta.get("user_id") != actor_user_id):
            continue
        if not owner and meta.get("user_id") != actor_user_id:
            continue
        undo_of = meta.get("undo_of_transaction_id")
        redo_of = meta.get("redo_of_transaction_id")
        if undo_of:
            if undo and undo[-1]["id"] == undo_of:
                undo.pop(); redo.append(entry)
        elif redo_of:
            if redo and redo[-1]["id"] == redo_of:
                redo.pop(); undo.append(entry)
        else:
            undo.append(entry); redo.clear()
    return undo, redo

def _overlaps(left, right, columns):
    if left == right: return True
    for a, b in [(left, right), (right, left)]:
        if a.startswith("row:") and b.startswith("cell:" + a[4:] + ":"): return True
        if a.startswith("column:") and b.startswith("cell:"):
            key = columns.get(a[7:])
            if key and b.endswith(":" + key): return True
    return False

def history_target_changed(source, history, table, *, actor_user_id, owner=False, session_id=None):
    """Reject changed targets, including another writer's edit later restored to the same value."""
    rows = {row["id"]: row for row in table.get("rows", [])}
    columns = {col["id"]: col for col in table.get("columns", [])}
    after = source.get("after") or {}
    for ref, snapshot in (after.get("cells") or {}).items():
        row_id, column_key = ref.split(":", 1)
        row = rows.get(row_id)
        exists = row is not None and column_key in row.get("cells", {})
        if exists != snapshot["exists"] or (exists and row["cells"][column_key] != snapshot.get("value")): return True
    for field, current in [("rows", rows), ("columns", columns)]:
        for key, snapshot in (after.get(field) or {}).items():
            if (key in current) != snapshot["exists"] or (key in current and current[key] != snapshot.get("value")): return True
    for field, current in [("row_order", list(rows)), ("column_order", table.get("columnOrder", list(columns))), ("merges", table.get("merges", []))]:
        snapshot = after.get(field)
        if snapshot is not None and current != snapshot.get("value"): return True
    found = False
    source_refs = (source.get("original_tx") or {}).get("write_set") or []
    column_keys = {key: col.get("key") for key, col in columns.items()}
    for entry in history:
        if entry.get("id") == source.get("id"): found = True; continue
        if not found: continue
        meta = history_meta(entry)
        same_lane = (meta.get("user_id") == actor_user_id and (session_id is None or meta.get("history_session_id") == session_id)) or (owner and session_id is None)
        if same_lane: continue
        refs = (entry.get("original_tx") or {}).get("write_set") or []
        if any(_overlaps(a, b, column_keys) for a in source_refs for b in refs): return True
    return not found
