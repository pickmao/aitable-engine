from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app
from app.saas.email_delivery import (
    InMemoryVerificationEmailSender,
    get_verification_email_sender,
    reset_verification_email_sender,
)
from app.saas.store import InMemorySaaSStore, reset_saas_store
from app.services.collaboration_store_v2 import (
    InMemoryCollaborationStoreV2,
    SqliteCollaborationStoreV2,
    reset_collaboration_store_v2,
)
from app.services.table_store_provider_v2 import get_table_store_v2, reset_table_store_v2
from app.services.workspace_service_v2 import (
    InMemoryWorkspaceRegistryStoreV2,
    reset_workspace_store_v2,
)
from app.table_engine_v2 import InMemoryTableStoreV2


def _configure(monkeypatch) -> None:
    monkeypatch.setenv("AITABLE_ENV", "development")
    monkeypatch.setenv("AITABLE_DEPLOYMENT_MODE", "saas")
    monkeypatch.setenv("SAAS_AUTH_ENABLED", "true")
    monkeypatch.setenv("SAAS_REGISTRATION_ENABLED", "true")
    monkeypatch.setenv("TABLE_V2_AUTH_MODE", "required")
    monkeypatch.setenv("TABLE_V2_DIRECT_WRITE_MODE", "disabled")
    monkeypatch.setenv("TABLE_V2_JWT_SECRET", "collaboration-test-secret-that-is-long-enough")
    reset_saas_store(InMemorySaaSStore())
    reset_verification_email_sender(InMemoryVerificationEmailSender())
    reset_workspace_store_v2(InMemoryWorkspaceRegistryStoreV2())
    reset_collaboration_store_v2(InMemoryCollaborationStoreV2())
    reset_table_store_v2(InMemoryTableStoreV2())


def _register(client: TestClient, email: str, name: str) -> dict:
    response = client.post(
        "/api/auth/register",
        json={"email": email, "password": "correct-horse-123", "displayName": name},
    )
    assert response.status_code == 200, response.text
    sender = get_verification_email_sender()
    assert isinstance(sender, InMemoryVerificationEmailSender)
    token = sender.last_message()["token"]
    verified = client.post("/api/auth/verify-email", json={"token": token})
    assert verified.status_code == 200, verified.text
    return verified.json()["data"]


def _headers(account: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {account['accessToken']}"}


def _table() -> dict:
    return {
        "meta": {"version": "tablespec.v2", "name": "Shared table"},
        "columns": [{"id": "col_name", "key": "name", "title": "Name", "type": "text"}],
        "columnOrder": ["col_name"],
        "rows": [{"id": "row_1", "cells": {"name": "Before"}}],
        "summaries": [],
        "version": 1,
    }


def _invite_and_accept(
    client: TestClient,
    owner: dict,
    target: dict,
    *,
    role: str,
) -> None:
    invited = client.post(
        f"/api/v2/workspaces/{owner['workspaceId']}/invites",
        headers=_headers(owner),
        json={"email": target["user"]["email"], "role": role},
    )
    assert invited.status_code == 200, invited.text
    accepted = client.post(
        "/api/v2/workspace-invites/accept",
        headers=_headers(target),
        json={"token": invited.json()["data"]["token"]},
    )
    assert accepted.status_code == 200, accepted.text


def test_shared_workspace_membership_roles_and_listing(monkeypatch):
    _configure(monkeypatch)
    client = TestClient(app)
    owner = _register(client, "owner@example.com", "Owner")
    editor = _register(client, "editor@example.com", "Editor")
    viewer = _register(client, "viewer@example.com", "Viewer")

    created = client.post(
        "/api/v2/table/bootstrap",
        headers=_headers(owner),
        json={"tableId": "tbl_shared", "workspaceId": owner["workspaceId"], "table": _table()},
    )
    assert created.status_code == 200, created.text
    _invite_and_accept(client, owner, editor, role="editor")
    _invite_and_accept(client, owner, viewer, role="viewer")

    listed = client.get("/api/v2/workspaces", headers=_headers(editor))
    tables = client.get(
        f"/api/v2/tables?workspaceId={owner['workspaceId']}",
        headers=_headers(editor),
    )
    members = client.get(
        f"/api/v2/workspaces/{owner['workspaceId']}/members",
        headers=_headers(viewer),
    )
    viewer_lease = client.post(
        "/api/v2/table/tbl_shared/edit-lease/acquire",
        headers=_headers(viewer),
        json={"force": False},
    )

    assert owner["workspaceId"] in {item["workspaceId"] for item in listed.json()["data"]["workspaces"]}
    assert [item["tableId"] for item in tables.json()["data"]["tables"]] == ["tbl_shared"]
    assert members.json()["data"]["actorRole"] == "viewer"
    assert {item["role"] for item in members.json()["data"]["members"]} == {"owner", "editor", "viewer"}
    assert viewer_lease.status_code == 403


def test_edit_lease_poll_uses_metadata_without_loading_table_history(monkeypatch):
    _configure(monkeypatch)
    client = TestClient(app)
    owner = _register(client, "poll-owner@example.com", "Poll Owner")
    created = client.post(
        "/api/v2/table/bootstrap",
        headers=_headers(owner),
        json={
            "tableId": "tbl_poll_metadata",
            "workspaceId": owner["workspaceId"],
            "table": _table(),
        },
    )
    assert created.status_code == 200, created.text

    def fail_full_state_read(*_args, **_kwargs):
        raise AssertionError("edit lease polling must not load full table history")

    monkeypatch.setattr(get_table_store_v2(), "get_state", fail_full_state_read)
    lease = client.get(
        "/api/v2/table/tbl_poll_metadata/edit-lease",
        headers=_headers(owner),
    )

    assert lease.status_code == 200, lease.text
    assert lease.json()["data"]["tableId"] == "tbl_poll_metadata"


def test_single_writer_lease_takeover_and_commit_fencing(monkeypatch):
    _configure(monkeypatch)
    client = TestClient(app)
    owner = _register(client, "owner@example.com", "Owner")
    editor = _register(client, "editor@example.com", "Editor")
    client.post(
        "/api/v2/table/bootstrap",
        headers=_headers(owner),
        json={"tableId": "tbl_shared", "workspaceId": owner["workspaceId"], "table": _table()},
    )
    _invite_and_accept(client, owner, editor, role="editor")

    editor_acquired = client.post(
        "/api/v2/table/tbl_shared/edit-lease/acquire",
        headers=_headers(editor),
        json={"force": False},
    )
    editor_lease = editor_acquired.json()["data"]["lease"]
    blocked_owner = client.post(
        "/api/v2/table/tbl_shared/edit-lease/acquire",
        headers=_headers(owner),
        json={"force": False},
    )
    owner_takeover = client.post(
        "/api/v2/table/tbl_shared/edit-lease/acquire",
        headers=_headers(owner),
        json={"force": True},
    )
    owner_lease = owner_takeover.json()["data"]["lease"]

    assert editor_acquired.status_code == 200
    assert blocked_owner.status_code == 409
    assert owner_takeover.status_code == 200
    assert owner_lease["fencingToken"] > editor_lease["fencingToken"]

    stale_create = client.post(
        "/api/v2/table/tbl_shared/change-sets",
        headers=_headers(editor),
        json={
            "ops": [{"op": "update_cell", "target": {"by": "id", "value": "row_1"}, "column_key": "name", "value": "Stale"}],
            "approvalMode": "manual",
            "meta": {"editLease": {"leaseId": editor_lease["leaseId"], "fencingToken": editor_lease["fencingToken"]}},
        },
    )
    stale_id = stale_create.json()["data"]["changeSet"]["changeSetId"]
    stale_commit = client.post(
        f"/api/v2/change-sets/{stale_id}/review",
        headers=_headers(editor),
        json={"action": "approve", "commitAfterApproval": True},
    )
    assert stale_commit.json()["data"]["error"]["type"] == "edit_lease_lost"

    valid_create = client.post(
        "/api/v2/table/tbl_shared/change-sets",
        headers=_headers(owner),
        json={
            "ops": [{"op": "update_cell", "target": {"by": "id", "value": "row_1"}, "column_key": "name", "value": "Committed"}],
            "approvalMode": "manual",
            "meta": {"editLease": {"leaseId": owner_lease["leaseId"], "fencingToken": owner_lease["fencingToken"]}},
        },
    )
    valid_id = valid_create.json()["data"]["changeSet"]["changeSetId"]
    valid_commit = client.post(
        f"/api/v2/change-sets/{valid_id}/review",
        headers=_headers(owner),
        json={"action": "approve", "commitAfterApproval": True},
    )
    assert valid_commit.status_code == 200, valid_commit.text
    assert valid_commit.json()["data"]["changeSet"]["status"] == "committed"
    assert valid_commit.json()["data"]["table"]["rows"][0]["cells"]["name"] == "Committed"
    history = client.get("/api/v2/table/tbl_shared/history", headers=_headers(owner)).json()["data"]["history"]
    assert history[-1]["actorUserId"] == owner["user"]["userId"]
    assert history[-1]["changeSetId"] == valid_id
    assert history[-1]["appliedVersion"] == 2


def test_commit_guard_blocks_takeover_until_transaction_finishes():
    store = InMemoryCollaborationStoreV2()
    editor_lease = store.acquire_lease("tbl_guard", "editor", 90)

    assert store.begin_lease_commit(
        "tbl_guard",
        "editor",
        editor_lease["leaseId"],
        editor_lease["fencingToken"],
        120,
    )
    blocked_takeover = store.acquire_lease("tbl_guard", "owner", 90, force=True)
    assert blocked_takeover["holderUserId"] == "editor"
    assert blocked_takeover["status"] == "committing"

    assert store.finish_lease_commit(
        "tbl_guard",
        "editor",
        editor_lease["leaseId"],
        editor_lease["fencingToken"],
        90,
    )
    owner_lease = store.acquire_lease("tbl_guard", "owner", 90, force=True)
    assert owner_lease["holderUserId"] == "owner"
    assert owner_lease["fencingToken"] > editor_lease["fencingToken"]


def test_expired_lease_rejects_old_fencing_token():
    store = InMemoryCollaborationStoreV2()
    old_lease = store.acquire_lease("tbl_expired", "editor_a", 90)
    store.leases["tbl_expired"]["expiresAt"] = "2000-01-01T00:00:00+00:00"

    new_lease = store.acquire_lease("tbl_expired", "editor_b", 90)

    assert new_lease["holderUserId"] == "editor_b"
    assert new_lease["fencingToken"] > old_lease["fencingToken"]
    assert store.renew_lease(
        "tbl_expired",
        "editor_a",
        old_lease["leaseId"],
        old_lease["fencingToken"],
        90,
    ) is None


def test_sqlite_collaboration_state_survives_store_restart(tmp_path):
    db_path = tmp_path / "collaboration.sqlite3"
    first = SqliteCollaborationStoreV2(db_path)
    first.ensure_owner_member("ws_persist", "owner")
    lease = first.acquire_lease("tbl_persist", "owner", 90)

    reopened = SqliteCollaborationStoreV2(db_path)

    assert reopened.get_member("ws_persist", "owner")["role"] == "owner"
    assert reopened.get_lease("tbl_persist")["leaseId"] == lease["leaseId"]
    assert reopened.begin_lease_commit(
        "tbl_persist",
        "owner",
        lease["leaseId"],
        lease["fencingToken"],
        120,
    )
    assert reopened.finish_lease_commit(
        "tbl_persist",
        "owner",
        lease["leaseId"],
        lease["fencingToken"],
        90,
    )
