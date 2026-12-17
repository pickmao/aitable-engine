from __future__ import annotations

from typing import Any

from app.expr import evaluate_table
from app.services.preview_projection import project
from app.preview import build_preview_summary, build_preview_tx, build_preview_window
from app.capabilities.results import TableCommandResultV2
from app.services.table_access_v2 import (
    require_table_read_access,
    require_table_write_access,
    resolve_table_role,
)
from app.services.table_command_service_v2 import (
    build_transaction_v2,
    validate_source_table_versions_v2,
)
from app.services.table_store_provider_v2 import get_table_store_v2
from app.services.preview_store_v2 import register_preview_v2, get_preview_store_v2
from app.table_engine import TableDocument


def _table_name(table: dict[str, Any] | None, fallback: str) -> str:
    meta = table.get("meta", {}) if isinstance(table, dict) else {}
    if not isinstance(meta, dict):
        return fallback
    return str(meta.get("name") or fallback)


def get_preview_summary_v2(table_id: str, *, actor_user_id: str) -> TableCommandResultV2:
    store = get_table_store_v2()
    state = store.get_table_metadata(table_id)
    if state is None:
        return TableCommandResultV2(
            ok=False,
            type="error",
            content=f"table not found: {table_id}",
            error={"type": "error", "message": f"table not found: {table_id}"},
        )

    denied = require_table_read_access(state, actor_user_id)
    if denied is not None:
        return denied

    page = project(store, table_id, state["version"])
    table = page if page is not None else store.get_table(table_id)
    if table is None:
        return TableCommandResultV2(
            ok=False,
            type="error",
            content=f"table not found: {table_id}",
            error={"type": "error", "message": f"table not found: {table_id}"},
        )
    role = resolve_table_role(state, actor_user_id)
    preview = build_preview_summary(
        table_id=table_id,
        table=table,
        state=state,
        total_rows=page["rowCount"] if page is not None else None,
        can_edit=role in {"owner", "editor"},
    )
    from app.services.window_edits import enabled
    preview["windowEditsEnabled"] = enabled(store) and not (state.get("source") or {}).get("templateMapping")
    return TableCommandResultV2(
        ok=True,
        type="preview",
        table_id=table_id,
        preview=preview,
        current_version=table.get("version"),
        content="ok",
    )


def get_preview_window_v2(
    table_id: str,
    *,
    actor_user_id: str,
    start_row: int = 0,
    end_row: int = 19,
    start_col: int = 0,
    end_col: int = 7,
    include_raw: bool = False,
    include_style: bool = False,
) -> TableCommandResultV2:
    store = get_table_store_v2()
    state = store.get_table_metadata(table_id)
    if state is None:
        return TableCommandResultV2(
            ok=False,
            type="error",
            content=f"table not found: {table_id}",
            error={"type": "error", "message": f"table not found: {table_id}"},
        )

    denied = require_table_read_access(state, actor_user_id)
    if denied is not None:
        return denied

    first = max(start_row, 0)
    page = project(store, table_id, state["version"], first, max(1, end_row - first + 1))
    table = page if page is not None else store.get_table(table_id)
    if table is None:
        return TableCommandResultV2(
            ok=False,
            type="error",
            content=f"table not found: {table_id}",
            error={"type": "error", "message": f"table not found: {table_id}"},
        )
    evaluated_table = evaluate_table(table)
    role = resolve_table_role(state, actor_user_id)
    preview = build_preview_window(
        table_id=table_id,
        table=evaluated_table,
        can_edit=role in {"owner", "editor"},
        start_row=start_row,
        end_row=end_row,
        start_col=start_col,
        end_col=end_col,
        include_raw=include_raw,
        include_style=include_style,
        total_rows=page["rowCount"] if page is not None else None,
        row_offset=min(first, max(0, page["rowCount"] - 1)) if page is not None else 0,
    )
    return TableCommandResultV2(
        ok=True,
        type="preview",
        table_id=table_id,
        preview=preview,
        current_version=evaluated_table.get("version"),
        content="ok",
    )


def preview_transaction_v2(
    table_id: str,
    *,
    actor_user_id: str,
    ops: list[dict[str, Any]],
    tx_id: str | None = None,
    base_version: int | None = None,
    read_set: list[str] | None = None,
    meta: dict[str, Any] | None = None,
    window_page: dict | None = None,
) -> TableCommandResultV2:
    source_version_error = validate_source_table_versions_v2(
        actor_user_id=actor_user_id,
        meta=meta,
    )
    if source_version_error is not None:
        return source_version_error
    store = get_table_store_v2()
    state = store.get_table_metadata(table_id)
    if state is None:
        return TableCommandResultV2(
            ok=False,
            type="error",
            content=f"table not found: {table_id}",
            error={"type": "error", "message": f"table not found: {table_id}"},
        )

    denied = require_table_write_access(state, actor_user_id)
    if denied is not None:
        return denied

    table = window_page if window_page is not None else store.get_table(table_id)
    if table is None:
        return TableCommandResultV2(
            ok=False,
            type="error",
            content=f"table not found: {table_id}",
            error={"type": "error", "message": f"table not found: {table_id}"},
        )
    current_version = int(table.get("version", state.get("version", 1)))
    tx = build_transaction_v2(
        current_version=current_version,
        ops=ops,
        actor_user_id=actor_user_id,
        tx_id=tx_id,
        base_version=base_version,
        read_set=read_set,
        meta=meta,
    )

    document = TableDocument.from_dict(table)
    conflict_history = (
        store.get_history_since_version(table_id, tx.base_version)
        if tx.base_version < current_version
        else []
    )
    version_conflict = store._build_version_conflict_error(
        conflict_history,
        document,
        tx,
    )
    if version_conflict is not None:
        return TableCommandResultV2(
            ok=False,
            type=version_conflict.get("type", "conflict"),
            table_id=table_id,
            current_version=current_version,
            content=version_conflict.get("message", "preview transaction conflict"),
            error=version_conflict,
        )

    if window_page is not None:
        from app.table_engine_v2.row_slice import apply_row_edit
        result = apply_row_edit(store.engine, table, tx)
    else:
        result = store.engine.apply_transaction(document, tx)
    if not result.ok or result.document is None or result.applied_tx is None:
        error = result.error or {"type": "error", "message": "preview transaction failed"}
        return TableCommandResultV2(
            ok=False,
            type=error.get("type", "error"),
            table_id=table_id,
            current_version=current_version,
            content=error.get("message", "preview transaction failed"),
            error=error,
        )

    role = resolve_table_role(state, actor_user_id)
    current_table = table if window_page is not None else evaluate_table(table)
    result_table = result.document.to_dict()
    if window_page is None:
        result_table = evaluate_table(result_table)
    tx_preview = build_preview_tx(
        table_id=table_id,
        current_table=current_table,
        result_table=result_table,
        tx=result.applied_tx.original_tx.to_dict(),
        applied_tx=result.applied_tx.to_dict(),
        can_edit=role in {"owner", "editor"},
    )
    if window_page is not None:
        # A single-row dry run cannot represent the first page or cross-row totals.
        tx_preview["resultSummary"]["rowCount"] = window_page["rowCount"]
        tx_preview.pop("resultWindow", None)
    preview_ref = register_preview_v2(
        table_id=table_id,
        table_name=_table_name(result_table, table_id),
        preview=tx_preview,
        actor_user_id=actor_user_id,
        request_transaction={
            "id": tx.id,
            "base_version": tx.base_version,
            "ops": ops,
        },
    )
    return TableCommandResultV2(
        ok=True,
        type="preview",
        table_id=table_id,
        preview=tx_preview,
        preview_ref=preview_ref,
        applied_tx=result.applied_tx.to_dict(),
        current_version=result_table.get("version"),
        content="preview ok",
    )


def get_preview_page_v2(
    preview_id: str,
    table_id: str,
    *,
    actor_user_id: str,
    offset: int = 0,
    limit: int = 50,
) -> TableCommandResultV2:
    record = get_preview_store_v2().get(preview_id)
    if record is None:
        return TableCommandResultV2(
            ok=False,
            type="error",
            content=f"preview not found: {preview_id}",
            error={"type": "not_found", "message": f"preview not found: {preview_id}"},
        )
    if record.get("actorUserId") != actor_user_id:
        return TableCommandResultV2(
            ok=False,
            type="error",
            content="当前用户无权读取该预览",
            error={"type": "permission_denied", "message": "当前用户无权读取该预览", "statusCode": 403},
        )
    page = get_preview_store_v2().get_page(
        preview_id=preview_id,
        table_id=table_id,
        offset=offset,
        limit=limit,
    )
    if page is None:
        return TableCommandResultV2(
            ok=False,
            type="error",
            content=f"preview table not found: {table_id}",
            error={"type": "not_found", "message": f"preview table not found: {table_id}"},
        )
    return TableCommandResultV2(
        ok=True,
        type="preview",
        table_id=table_id,
        preview=page,
        preview_ref={
            "previewId": preview_id,
            "summary": record.get("summary"),
            "window": page,
            "expiresAt": record.get("expiresAt"),
        },
        content="ok",
    )


def discard_preview_v2(
    preview_id: str,
    *,
    actor_user_id: str,
) -> TableCommandResultV2:
    discarded = get_preview_store_v2().discard(
        preview_id,
        actor_user_id=actor_user_id,
    )
    if not discarded:
        return TableCommandResultV2(
            ok=False,
            type="error",
            content=f"preview not found: {preview_id}",
            error={
                "type": "not_found",
                "message": f"preview not found: {preview_id}",
                "statusCode": 404,
            },
        )
    return TableCommandResultV2(
        ok=True,
        type="preview",
        content="preview discarded",
        extra={"previewId": preview_id, "discarded": True},
    )
