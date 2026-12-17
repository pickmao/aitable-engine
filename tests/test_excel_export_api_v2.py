from __future__ import annotations

from io import BytesIO

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.auth import create_access_token
from app.main import app
from app.services.product_audit_store_v2 import (
    InMemoryProductAuditStoreV2,
    reset_product_audit_store_v2,
)
from app.services.table_store_provider_v2 import reset_table_store_v2
from app.table_engine_v2 import InMemoryTableStoreV2


def _configure(monkeypatch) -> tuple[InMemoryTableStoreV2, InMemoryProductAuditStoreV2]:
    monkeypatch.setenv("AITABLE_ENV", "development")
    monkeypatch.setenv("AITABLE_DEPLOYMENT_MODE", "single_user")
    monkeypatch.setenv("TABLE_V2_AUTH_MODE", "required")
    monkeypatch.setenv("TABLE_V2_JWT_SECRET", "excel-export-test-secret-that-is-long-enough")
    table_store = InMemoryTableStoreV2()
    audit_store = InMemoryProductAuditStoreV2()
    reset_table_store_v2(table_store)
    reset_product_audit_store_v2(audit_store)
    return table_store, audit_store


def _headers(user_id: str, *, scopes: list[str] | None = None, auth_kind: str = "legacy") -> dict[str, str]:
    token = create_access_token(
        user_id=user_id,
        scopes=scopes,
        extra_claims={"auth_kind": auth_kind},
    )
    return {"Authorization": f"Bearer {token}"}


def _save_shared_table(store: InMemoryTableStoreV2, *, column_count: int = 1) -> None:
    columns = [
        {"id": f"col_{index}", "key": f"value_{index}", "title": f"Value {index}", "type": "text"}
        for index in range(column_count)
    ]
    store.save_initial_table(
        "tbl_export",
        {
            "meta": {"version": "tablespec.v2", "name": "中文 财务/表"},
            "columns": columns,
            "columnOrder": [column["id"] for column in columns],
            "rows": [
                {
                    "id": "row_1",
                    "cells": {column["key"]: f"值 {index}" for index, column in enumerate(columns)},
                }
            ],
            "summaries": [],
            "version": 7,
        },
        owner_key="owner",
        source={
            "workspaceId": "ws_export",
            "acl": {
                "owner": "owner",
                "editors": ["editor", "scoped_editor", "guest_editor"],
                "viewers": ["viewer"],
                "publicRead": False,
            },
        },
    )


def test_owner_and_editor_can_download_xlsx_and_audit_is_recorded(monkeypatch):
    table_store, audit_store = _configure(monkeypatch)
    _save_shared_table(table_store)
    client = TestClient(app)

    owner_response = client.get(
        "/api/v2/table/tbl_export/export.xlsx",
        headers={**_headers("owner"), "Origin": "http://localhost:5173"},
    )
    editor_response = client.get(
        "/api/v2/table/tbl_export/export.xlsx",
        headers=_headers("editor"),
    )

    for response in (owner_response, editor_response):
        assert response.status_code == 200, response.text
        assert response.headers["content-type"].startswith(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        assert response.headers["x-aitable-source-version"] == "7"
        assert response.headers["cache-control"] == "private, no-store"
        assert "filename*=UTF-8''" in response.headers["content-disposition"]
        workbook = load_workbook(BytesIO(response.content), data_only=False)
        assert workbook.active["A2"].value == "值 0"

    assert "Content-Disposition" in owner_response.headers["access-control-expose-headers"]
    assert "X-AITable-Source-Version" in owner_response.headers["access-control-expose-headers"]

    events = audit_store.list_events(action="table.export.generated")
    assert [event["actorUserId"] for event in events] == ["editor", "owner"]
    assert events[0]["workspaceId"] == "ws_export"
    assert events[0]["tableId"] == "tbl_export"
    assert events[0]["payload"]["sourceVersion"] == 7
    assert events[0]["payload"]["fileSize"] > 0


def test_viewer_outsider_guest_and_missing_scope_are_denied(monkeypatch):
    table_store, audit_store = _configure(monkeypatch)
    _save_shared_table(table_store)
    client = TestClient(app)

    cases = [
        ("viewer", _headers("viewer"), "permission_denied"),
        ("outsider", _headers("outsider"), "permission_denied"),
        ("guest", _headers("guest_editor", auth_kind="guest"), "guest_restricted"),
        ("scope", _headers("scoped_editor", scopes=["table:read"]), "permission_denied"),
    ]
    for label, headers, expected_error_type in cases:
        response = client.get("/api/v2/table/tbl_export/export.xlsx", headers=headers)
        assert response.status_code == 403, (label, response.text)
        assert response.json()["data"]["error"]["type"] == expected_error_type

    assert audit_store.list_events() == []


def test_export_returns_structured_not_found_and_too_large_errors(monkeypatch):
    table_store, audit_store = _configure(monkeypatch)
    client = TestClient(app)

    missing = client.get(
        "/api/v2/table/missing/export.xlsx",
        headers=_headers("owner"),
    )
    assert missing.status_code == 404
    assert missing.json()["data"]["error"]["type"] == "table_not_found"

    _save_shared_table(table_store, column_count=101)
    too_large = client.get(
        "/api/v2/table/tbl_export/export.xlsx",
        headers=_headers("owner"),
    )
    assert too_large.status_code == 422
    error = too_large.json()["data"]["error"]
    assert error["type"] == "export_too_large"
    assert error["columnCount"] == 101
    assert error["maxColumns"] == 100
    assert audit_store.list_events() == []
