from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from app import mcp_server
from app.capabilities.results import TableCommandResultV2
from app.headless import visible_tool_names
from app.services import preview_store_v2, table_command_service_v2
from app.table_engine_v2.store_sqlite import SqliteTableStoreV2


EXPECTED_SAFE_TOOLS = {
    "get_mcp_runtime",
    "list_workspaces",
    "list_tables",
    "describe_table",
    "query_table_rows",
    "aggregate_table_rows",
    "get_table_version",
    "get_table_summary",
    "get_table_window",
    "open_table_view",
    "render_table",
    "get_table_history",
    "replay_table",
    "build_context_pack",
    "create_change_set",
    "create_undo_change_set",
    "cancel_change_set",
    "list_change_sets",
    "get_change_set",
}

EXPECTED_OPERATOR_TOOLS = EXPECTED_SAFE_TOOLS | {
    "resolve_workspace_context",
    "delete_workspace",
    "switch_workspace_table",
    "create_table",
    "bootstrap_table",
    "switch_table",
    "delete_table",
    "get_table",
    "get_table_history",
    "replay_table",
    "preview_table_transaction",
    "apply_table_transaction",
    "undo_table_transaction",
    "export_table_xlsx",
    "review_change_set",
    "commit_change_set",
    "create_collection_form_draft",
    "list_collection_forms",
    "get_collection_form",
    "update_collection_form_draft",
    "publish_collection_form",
    "close_collection_form",
}


def test_mcp_default_catalog_is_safe_and_headless():
    tools = asyncio.run(mcp_server.mcp.list_tools())
    assert {tool.name for tool in tools} == EXPECTED_SAFE_TOOLS
    by_name = {tool.name: tool for tool in tools}
    assert by_name["list_tables"].annotations.read_only_hint is True
    assert by_name["create_change_set"].annotations.destructive_hint is False
    assert "apply_table_transaction" not in by_name
    assert "get_table" not in by_name
    assert by_name["get_table_history"].annotations.read_only_hint is True
    assert by_name["cancel_change_set"].annotations.destructive_hint is False
    assert by_name["render_table"].annotations.read_only_hint is True
    assert by_name["open_table_view"].annotations.read_only_hint is True
    assert by_name["render_table"].meta["ui"]["resourceUri"] == mcp_server.TABLE_UI_RESOURCE_URI

    change_set_schema = by_name["create_change_set"].input_schema["properties"]
    assert "idempotency_key" in change_set_schema
    assert "approval_mode" not in change_set_schema
    assert "change_set_id" not in change_set_schema
    assert "tx_id" not in change_set_schema
    assert "context_pack_id" in change_set_schema


def test_open_table_view_returns_token_free_native_url(monkeypatch):
    tables = SimpleNamespace(
        get_table_version=lambda _table_id: TableCommandResultV2(
            ok=True,
            type="table_version",
            table_id="tbl_1",
            current_version=7,
            workspace_id="ws_1",
            conversation_id="conv_1",
        )
    )
    changes = SimpleNamespace(get=lambda change_set_id: TableCommandResultV2(
        ok=True, type="change_set", table_id="tbl_other" if change_set_id == "cs_other" else "tbl_1",
    ))
    monkeypatch.setattr(mcp_server, "_gateway", lambda: SimpleNamespace(tables=tables, change_sets=changes))
    monkeypatch.setenv("AITABLE_NATIVE_APP_URL", "http://127.0.0.1:5174")
    result = asyncio.run(mcp_server.mcp.call_tool("open_table_view", {"table_id": "tbl_1"}))
    payload = result.structured_content
    assert payload["ok"] is True
    assert payload["data"]["currentVersion"] == 7
    assert "tableId=tbl_1" in payload["data"]["nativeViewUrl"]
    assert "token" not in payload["data"]["nativeViewUrl"].lower()
    review = mcp_server.open_table_view("tbl_1", change_set_id="cs_1")
    assert review["ok"] and "changeSetId=cs_1" in review["data"]["nativeViewUrl"]
    assert not mcp_server.open_table_view("tbl_1", change_set_id="cs_other")["ok"]
    monkeypatch.setenv("AITABLE_MCP_SCOPES", "table:read")
    denied = mcp_server.open_table_view("tbl_1", change_set_id="cs_1")
    assert not denied["ok"] and denied["error"]["type"] == "permission_denied"


def test_mcp_create_table_retry_preserves_workspace_and_edits(monkeypatch, tmp_path):
    store = SqliteTableStoreV2(tmp_path / "tables.sqlite3")
    monkeypatch.setattr(table_command_service_v2, "get_table_store_v2", lambda: store)
    monkeypatch.setattr(
        table_command_service_v2, "ensure_workspace_context_v2",
        lambda *, workspace_id, **_: {"workspaceId": workspace_id or "ws_default"},
    )
    monkeypatch.delenv("AITABLE_MCP_WORKSPACE_ID", raising=False)
    monkeypatch.setenv("AITABLE_DEPLOYMENT_MODE", "single_user")
    monkeypatch.setenv("AITABLE_MCP_SCOPES", "table:create")
    request = {
        "name": "QA tracker", "idempotency_key": "release-qa",
        "columns": [{"key": "status", "title": "Status", "type": "text"}],
        "rows": [{"status": "Open"}],
    }
    created = mcp_server.create_table(**request)
    assert created["ok"], created
    table_id = created["data"]["tableId"]
    assert store.get_table_metadata(table_id)["source"]["workspaceId"] == "ws_default"
    row_id = created["data"]["table"]["rows"][0]["id"]
    result = store.apply_transaction(table_id, {"base_version": created["data"]["currentVersion"], "ops": [{
        "op": "update_cell", "target": {"by": "id", "value": row_id},
        "column_key": "status", "value": "Fixed",
    }]})
    assert result.ok
    before_retry = store.get_state(table_id)

    retried = mcp_server.create_table(**request)

    assert retried["ok"] and retried["data"]["tableId"] == table_id
    assert store.get_state(table_id) == before_retry
    assert len(store.get_history(table_id)) == 1


def test_mcp_preview_can_be_reviewed_by_another_process(monkeypatch, tmp_path):
    path = tmp_path / "previews.sqlite3"
    monkeypatch.setattr(preview_store_v2, "_now", lambda: 100)
    mcp_store = preview_store_v2.SqlitePreviewStoreV2(path)
    api_store = preview_store_v2.SqlitePreviewStoreV2(path)
    record = {
        "previewId": "prv_1", "tableId": "tbl_1", "actorUserId": "owner", "expiresAt": 101,
        "tables": {"tbl_1": {"changes": [{"type": "cell", "before": "Open", "after": "Fixed"}]}},
    }

    mcp_store.put(record)

    assert api_store.get("prv_1") == record
    assert api_store.get_page(preview_id="prv_1", table_id="tbl_1")["changes"][0]["after"] == "Fixed"
    assert not api_store.discard("prv_1", actor_user_id="someone_else")
    monkeypatch.setattr(preview_store_v2, "_now", lambda: 102)
    assert api_store.get("prv_1") is None


def test_mcp_exposes_read_only_table_ui_resource():
    resources = asyncio.run(mcp_server.mcp.list_resources())
    resource = next(item for item in resources if str(item.uri) == mcp_server.TABLE_UI_RESOURCE_URI)
    assert resource.mime_type == mcp_server.MCP_APP_MIME_TYPE
    assert resource.meta == {"ui": {"prefersBorder": True}}

    contents = list(asyncio.run(mcp_server.mcp.read_resource(mcp_server.TABLE_UI_RESOURCE_URI)))
    assert len(contents) == 1
    assert contents[0].mime_type == mcp_server.MCP_APP_MIME_TYPE
    assert 'request("ui/initialize"' in contents[0].content
    assert 'notify("ui/notifications/initialized"' in contents[0].content
    assert 'protocolVersion: "2026-01-26"' in contents[0].content
    assert "const bridgeReady = initializeBridge();" in contents[0].content
    assert "await bridgeReady;" in contents[0].content
    assert "ui/notifications/tool-result" in contents[0].content
    assert 'request("tools/call"' in contents[0].content
    assert "innerHTML" not in contents[0].content
    assert contents[0].content.isascii()
    assert "&#27491;" in contents[0].content


def test_render_table_returns_bounded_authoritative_grid(monkeypatch):
    tables = SimpleNamespace(
        get_preview_summary=lambda _table_id: TableCommandResultV2(
            ok=True,
            type="preview",
            table_id="tbl_1",
            current_version=3,
            preview={
                "tableId": "tbl_1",
                "version": 3,
                "name": "客户表",
                "description": "只读预览",
                "rowCount": 1,
                "columnCount": 1,
            },
        ),
        get_preview_window=lambda _table_id, **_: TableCommandResultV2(
            ok=True,
            type="preview",
            table_id="tbl_1",
            current_version=3,
            preview={
                "tableId": "tbl_1",
                "version": 3,
                "range": "A1:A1",
                "window": {"startRow": 0, "endRow": 0, "startCol": 0, "endCol": 0},
                "columns": [
                    {"columnId": "col_name", "columnKey": "name", "title": "姓名", "readonly": False}
                ],
                "rows": [
                    {
                        "rowId": "row_1",
                        "index": 0,
                        "cells": [
                            {"columnId": "col_name", "columnKey": "name", "display": "张三", "readonly": False}
                        ],
                    }
                ],
            },
        ),
    )
    monkeypatch.setattr(mcp_server, "_gateway", lambda: SimpleNamespace(tables=tables))

    result = asyncio.run(
        mcp_server.mcp.call_tool(
            "render_table",
            {"table_id": "tbl_1", "end_row": 0, "end_col": 0},
        )
    )
    payload = result.structured_content

    assert payload["ok"] is True
    assert payload["tool"] == "render_table"
    assert payload["data"]["readOnly"] is True
    assert payload["data"]["name"] == "客户表"
    assert payload["data"]["range"] == "A1:A1"
    assert payload["data"]["columns"][0]["readonly"] is True
    assert payload["data"]["rows"][0]["cells"][0]["readonly"] is True
    assert payload["data"]["rows"][0]["cells"][0]["display"] == "张三"


def test_render_table_rejects_oversized_surface_before_read(monkeypatch):
    called = False

    def gateway():
        nonlocal called
        called = True
        return SimpleNamespace()

    monkeypatch.setattr(mcp_server, "_gateway", gateway)
    result = asyncio.run(
        mcp_server.mcp.call_tool(
            "render_table",
            {"table_id": "tbl_1", "start_row": 0, "end_row": 50},
        )
    )
    payload = result.structured_content

    assert called is False
    assert payload["ok"] is False
    assert payload["error"]["type"] == "render_budget_exceeded"


def test_private_operator_catalog_requires_profile_and_scopes():
    assert visible_tool_names("private_operator", {"*"}) == EXPECTED_OPERATOR_TOOLS
    assert "apply_table_transaction" not in visible_tool_names("safe", {"*"})


def test_private_operator_rejects_implicit_unscoped_mode(monkeypatch):
    monkeypatch.setenv("AITABLE_MCP_PROFILE", "private_operator")
    monkeypatch.delenv("AITABLE_MCP_SCOPES", raising=False)
    monkeypatch.delenv("AITABLE_MCP_ALLOW_LEGACY_UNSCOPED", raising=False)

    with pytest.raises(RuntimeError, match="requires explicit AITABLE_MCP_SCOPES"):
        mcp_server._validate_runtime_configuration()


def test_mcp_runtime_uses_fixed_internal_actor(monkeypatch):
    monkeypatch.setenv("AITABLE_MCP_ACTOR_USER_ID", "team-mcp-user")
    result = asyncio.run(mcp_server.mcp.call_tool("get_mcp_runtime", {}))
    payload = result.structured_content
    assert payload["ok"] is True
    assert payload["tool"] == "get_mcp_runtime"
    assert payload["requestId"] == payload["traceId"]
    assert payload["requestId"].startswith("mcp_")
    assert payload["data"]["actorUserId"] == "team-mcp-user"
    assert payload["data"]["actorType"] == "service"
    assert payload["data"]["profile"] == "safe"
    assert payload["data"]["contextEpoch"] == 0
    assert set(payload["data"]["visibleTools"]) == EXPECTED_SAFE_TOOLS
    assert payload["data"]["authentication"] == "fixed-internal-identity"
    assert payload["usage"]["bytesReturned"] > 0


def test_list_tables_serializes_capability_result_in_envelope(monkeypatch):
    tables = SimpleNamespace(
        list_tables=lambda **_: TableCommandResultV2(
            ok=True,
            type="table_list",
            content="ok",
            tables=[{"id": "tbl_1"}],
        )
    )
    monkeypatch.setattr(
        mcp_server,
        "_gateway",
        lambda: SimpleNamespace(tables=tables),
    )

    result = asyncio.run(mcp_server.mcp.call_tool("list_tables", {}))
    payload = result.structured_content
    assert payload["ok"] is True
    assert payload["tool"] == "list_tables"
    assert payload["data"]["tables"] == [{"id": "tbl_1"}]
    assert payload["data"]["count"] == 1


def test_change_set_tool_forces_manual_review_and_stable_idempotency(monkeypatch):
    captured = []

    def create(table_id, **kwargs):
        captured.append({"table_id": table_id, **kwargs})
        return TableCommandResultV2(
            ok=True,
            type="change_set",
            table_id=table_id,
            current_version=7,
            content="ready",
            extra={
                "changeSet": {
                    "changeSetId": kwargs["change_set_id"],
                    "tableId": table_id,
                    "status": "awaiting_approval",
                    "approvalState": "awaiting_confirmation",
                }
            },
        )

    monkeypatch.setattr(
        mcp_server,
        "_gateway",
        lambda: SimpleNamespace(change_sets=SimpleNamespace(create=create)),
    )
    arguments = {
        "table_id": "tbl_1",
        "ops": [{"op": "add_row"}],
        "context_pack_id": "ctx_current",
        "idempotency_key": "same-logical-proposal",
        "base_version": 7,
    }

    first = asyncio.run(mcp_server.mcp.call_tool("create_change_set", arguments))
    second = asyncio.run(mcp_server.mcp.call_tool("create_change_set", arguments))

    assert captured[0]["approval_mode"] == "manual"
    assert captured[0]["tx_id"] is None
    assert captured[0]["change_set_id"] == captured[1]["change_set_id"]
    assert captured[0]["change_set_id"].startswith("cs_mcp_")
    assert captured[0]["context_pack_id"] == "ctx_current"
    payload = first.structured_content
    assert payload["ok"] is True
    assert payload["interaction"]["requirement"] == "human_required"
    assert payload["context"] == {
        "tableId": "tbl_1",
        "version": 7,
    }


def test_safe_change_set_requires_context_pack_before_capability_call(monkeypatch):
    called = False

    def create(*_, **__):
        nonlocal called
        called = True

    monkeypatch.setattr(
        mcp_server,
        "_gateway",
        lambda: SimpleNamespace(change_sets=SimpleNamespace(create=create)),
    )
    result = asyncio.run(
        mcp_server.mcp.call_tool(
            "create_change_set",
            {"table_id": "tbl_1", "ops": [{"op": "add_row"}]},
        )
    )

    payload = result.structured_content
    assert called is False
    assert payload["ok"] is False
    assert payload["error"]["type"] == "context_pack_required"


def test_build_context_pack_uses_scoped_gateway(monkeypatch):
    captured = {}

    def build(table_id, **kwargs):
        captured.update({"tableId": table_id, **kwargs})
        return {
            "contextPackId": "ctx_1",
            "tableId": table_id,
            "baseVersion": 2,
            "schemaHash": "sha256:test",
            "contextEpoch": 0,
        }

    monkeypatch.setattr(
        mcp_server,
        "_gateway",
        lambda: SimpleNamespace(context_packs=SimpleNamespace(build=build)),
    )
    result = asyncio.run(
        mcp_server.mcp.call_tool(
            "build_context_pack",
            {
                "table_id": "tbl_1",
                "allowed_ops": ["merge_cells"],
                "max_affected_cells": 4,
                "idempotency_key": "pack-1",
            },
        )
    )

    assert result.structured_content["ok"] is True
    assert result.structured_content["data"]["contextPackId"] == "ctx_1"
    assert captured == {
        "tableId": "tbl_1",
        "allowed_ops": ["merge_cells"],
        "max_affected_rows": None,
        "max_affected_cells": 4,
        "idempotency_key": "pack-1",
    }


def test_failed_capability_result_uses_error_not_data(monkeypatch):
    tables = SimpleNamespace(
        list_tables=lambda **_: TableCommandResultV2(
            ok=False,
            type="error",
            table_id="tbl_missing",
            current_version=4,
            content="conflict",
            error={"type": "conflict", "message": "version changed"},
        )
    )
    monkeypatch.setattr(
        mcp_server,
        "_gateway",
        lambda: SimpleNamespace(tables=tables),
    )

    result = asyncio.run(mcp_server.mcp.call_tool("list_tables", {}))
    payload = result.structured_content

    assert payload["ok"] is False
    assert "data" not in payload
    assert payload["error"]["retryable"] is True
    assert payload["error"]["details"]["result"] == {
        "tableId": "tbl_missing",
        "currentVersion": 4,
    }
    assert payload["context"] == {"tableId": "tbl_missing", "version": 4}


def test_tool_domain_failure_is_model_readable(monkeypatch):
    class DomainFailure(ValueError):
        error_type = "test_failure"
        status_code = 422
        details = {"field": "tableId"}

    def fail(**_):
        raise DomainFailure("invalid table")

    monkeypatch.setattr(
        mcp_server,
        "_gateway",
        lambda: SimpleNamespace(tables=SimpleNamespace(list_tables=fail)),
    )

    result = asyncio.run(mcp_server.mcp.call_tool("list_tables", {}))
    payload = result.structured_content
    assert payload["ok"] is False
    assert payload["tool"] == "list_tables"
    assert payload["requestId"] == payload["traceId"]
    assert payload["error"] == {
        "type": "test_failure",
        "message": "invalid table",
        "retryable": False,
        "details": {"statusCode": 422, "field": "tableId"},
    }
    assert payload["usage"]["bytesReturned"] > 0
