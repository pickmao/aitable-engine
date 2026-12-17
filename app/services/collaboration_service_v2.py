"""Application rules for the first, single-writer collaboration phase."""

from __future__ import annotations

import hashlib
import os
import secrets
from datetime import timedelta
from typing import Any

from app.saas.store import get_saas_store
from app.services.collaboration_store_v2 import (
    get_collaboration_store_v2,
    is_expired,
    to_iso,
    utc_now,
)


VALID_MEMBER_ROLES = {"owner", "editor", "viewer"}
INVITABLE_ROLES = {"editor", "viewer"}


class CollaborationError(ValueError):
    def __init__(self, message: str, *, error_type: str, status_code: int):
        super().__init__(message)
        self.error_type = error_type
        self.status_code = status_code


def _raise(message: str, error_type: str, status_code: int) -> None:
    raise CollaborationError(message, error_type=error_type, status_code=status_code)


def _workspace(workspace_id: str) -> dict[str, Any]:
    from app.services.workspace_service_v2 import get_workspace_store_v2

    workspace = get_workspace_store_v2().get_workspace(workspace_id)
    if workspace is None:
        _raise("Workspace does not exist.", "not_found", 404)
    return workspace


def ensure_workspace_owner_membership_v2(workspace: dict[str, Any]) -> dict[str, Any]:
    return get_collaboration_store_v2().ensure_owner_member(
        str(workspace.get("workspaceId") or ""),
        str(workspace.get("ownerUserId") or ""),
    )


def resolve_workspace_role_v2(workspace_id: str, user_id: str) -> str | None:
    from app.services.workspace_service_v2 import get_workspace_store_v2

    workspace = get_workspace_store_v2().get_workspace(workspace_id)
    if workspace is None:
        return None
    if workspace.get("ownerUserId") == user_id:
        ensure_workspace_owner_membership_v2(workspace)
    member = get_collaboration_store_v2().get_member(workspace_id, user_id)
    if member is None or member.get("status") != "active":
        return None
    role = str(member.get("role") or "")
    return role if role in VALID_MEMBER_ROLES else None


def require_workspace_role_v2(workspace_id: str, user_id: str, allowed: set[str]) -> str:
    _workspace(workspace_id)
    role = resolve_workspace_role_v2(workspace_id, user_id)
    if role not in allowed:
        _raise("You do not have permission for this workspace action.", "permission_denied", 403)
    return role


def _public_member(member: dict[str, Any]) -> dict[str, Any]:
    result = dict(member)
    account = get_saas_store().get_user_by_id(str(member.get("userId") or ""))
    result["email"] = str((account or {}).get("email") or "")
    result["displayName"] = str((account or {}).get("displayName") or "")
    return result


def list_workspace_members_v2(workspace_id: str, actor_user_id: str) -> dict[str, Any]:
    actor_role = require_workspace_role_v2(workspace_id, actor_user_id, VALID_MEMBER_ROLES)
    members = [_public_member(item) for item in get_collaboration_store_v2().list_members(workspace_id)]
    return {
        "workspaceId": workspace_id,
        "actorRole": actor_role,
        "collaborationMode": "single_writer",
        "members": members,
        "count": len(members),
    }


def create_workspace_invite_v2(
    workspace_id: str,
    actor_user_id: str,
    *,
    email: str,
    role: str,
) -> dict[str, Any]:
    require_workspace_role_v2(workspace_id, actor_user_id, {"owner"})
    normalized_email = email.strip().lower()
    if "@" not in normalized_email:
        _raise("A valid email address is required.", "validation_error", 422)
    if role not in INVITABLE_ROLES:
        _raise("Invitation role must be editor or viewer.", "validation_error", 422)
    existing_user = get_saas_store().get_user_by_email(normalized_email)
    if existing_user and resolve_workspace_role_v2(workspace_id, str(existing_user["userId"])):
        _raise("This user is already a workspace member.", "already_member", 409)

    token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    now = utc_now()
    ttl_hours = max(1, min(int(os.getenv("COLLABORATION_INVITE_TTL_HOURS", "168")), 24 * 30))
    invite = {
        "inviteId": "inv_" + secrets.token_hex(12),
        "workspaceId": workspace_id,
        "emailNormalized": normalized_email,
        "role": role,
        "tokenHash": token_hash,
        "status": "pending",
        "invitedByUserId": actor_user_id,
        "expiresAt": to_iso(now + timedelta(hours=ttl_hours)),
        "acceptedByUserId": None,
        "acceptedAt": None,
        "createdAt": to_iso(now),
        "updatedAt": to_iso(now),
    }
    saved = get_collaboration_store_v2().create_invite(invite)
    return {
        **_public_invite(saved),
        "token": token,
        "acceptPath": f"/?invite={token}",
    }


def _public_invite(invite: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in invite.items() if key != "tokenHash"}


def list_workspace_invites_v2(workspace_id: str, actor_user_id: str) -> dict[str, Any]:
    require_workspace_role_v2(workspace_id, actor_user_id, {"owner"})
    items = []
    for invite in get_collaboration_store_v2().list_invites(workspace_id):
        public = _public_invite(invite)
        if public.get("status") == "pending" and is_expired(str(public.get("expiresAt") or "")):
            public["status"] = "expired"
        items.append(public)
    return {"workspaceId": workspace_id, "invites": items, "count": len(items)}


def accept_workspace_invite_v2(token: str, actor_user_id: str) -> dict[str, Any]:
    account = get_saas_store().get_user_by_id(actor_user_id)
    if account is None or account.get("status") != "active":
        _raise("A registered account is required to accept an invitation.", "account_required", 403)
    token_hash = hashlib.sha256(token.strip().encode("utf-8")).hexdigest()
    accepted = get_collaboration_store_v2().accept_invite(
        token_hash,
        actor_user_id,
        str(account.get("emailNormalized") or account.get("email") or "").lower(),
    )
    if accepted is None:
        _raise("Invitation is invalid, expired, already used, or belongs to another email.", "invalid_invite", 409)
    return {
        "workspaceId": accepted["member"]["workspaceId"],
        "member": _public_member(accepted["member"]),
        "invite": _public_invite(accepted["invite"]),
    }


def update_workspace_member_v2(
    workspace_id: str,
    target_user_id: str,
    actor_user_id: str,
    *,
    role: str,
) -> dict[str, Any]:
    require_workspace_role_v2(workspace_id, actor_user_id, {"owner"})
    if role not in INVITABLE_ROLES:
        _raise("Member role must be editor or viewer.", "validation_error", 422)
    target = get_collaboration_store_v2().get_member(workspace_id, target_user_id)
    if target is None or target.get("status") != "active":
        _raise("Workspace member does not exist.", "not_found", 404)
    if target.get("role") == "owner":
        _raise("The workspace owner role cannot be changed in C1.", "owner_protected", 409)
    updated = get_collaboration_store_v2().update_member_role(workspace_id, target_user_id, role)
    return {"workspaceId": workspace_id, "member": _public_member(updated or target)}


def remove_workspace_member_v2(workspace_id: str, target_user_id: str, actor_user_id: str) -> dict[str, Any]:
    require_workspace_role_v2(workspace_id, actor_user_id, {"owner"})
    target = get_collaboration_store_v2().get_member(workspace_id, target_user_id)
    if target is None or target.get("status") != "active":
        _raise("Workspace member does not exist.", "not_found", 404)
    if target.get("role") == "owner":
        _raise("The workspace owner cannot be removed.", "owner_protected", 409)
    get_collaboration_store_v2().remove_member(workspace_id, target_user_id)
    return {"workspaceId": workspace_id, "removedUserId": target_user_id}


def _state_workspace_id(state: dict[str, Any]) -> str:
    source = state.get("source") if isinstance(state.get("source"), dict) else {}
    return str(source.get("workspaceId") or "").strip()


def workspace_requires_edit_lease_v2(workspace_id: str) -> bool:
    return bool(workspace_id and get_collaboration_store_v2().count_active_members(workspace_id) > 1)


def get_table_edit_lease_v2(table_id: str, state: dict[str, Any], actor_user_id: str) -> dict[str, Any]:
    workspace_id = _state_workspace_id(state)
    actor_role = require_workspace_role_v2(workspace_id, actor_user_id, VALID_MEMBER_ROLES)
    lease = get_collaboration_store_v2().get_lease(table_id)
    if lease and lease.get("status") == "active" and is_expired(str(lease.get("expiresAt") or "")):
        lease = {**lease, "status": "expired"}
    return {
        "tableId": table_id,
        "workspaceId": workspace_id,
        "required": workspace_requires_edit_lease_v2(workspace_id),
        "actorRole": actor_role,
        "lease": lease,
        "canEdit": actor_role in {"owner", "editor"},
        "heldByMe": bool(lease and lease.get("status") == "active" and lease.get("holderUserId") == actor_user_id),
    }


def acquire_table_edit_lease_v2(table_id: str, state: dict[str, Any], actor_user_id: str, *, force: bool = False) -> dict[str, Any]:
    workspace_id = _state_workspace_id(state)
    actor_role = require_workspace_role_v2(workspace_id, actor_user_id, {"owner", "editor"})
    if force and actor_role != "owner":
        _raise("Only the workspace owner can take over an active edit lease.", "permission_denied", 403)
    ttl = max(15, min(int(os.getenv("COLLABORATION_EDIT_LEASE_TTL_SECONDS", "90")), 600))
    lease = get_collaboration_store_v2().acquire_lease(table_id, actor_user_id, ttl, force=force)
    if lease.get("holderUserId") != actor_user_id:
        _raise("Another member is currently editing this table.", "edit_lease_held", 409)
    return get_table_edit_lease_v2(table_id, state, actor_user_id)


def renew_table_edit_lease_v2(table_id: str, state: dict[str, Any], actor_user_id: str, *, lease_id: str, fencing_token: int) -> dict[str, Any]:
    workspace_id = _state_workspace_id(state)
    require_workspace_role_v2(workspace_id, actor_user_id, {"owner", "editor"})
    ttl = max(15, min(int(os.getenv("COLLABORATION_EDIT_LEASE_TTL_SECONDS", "90")), 600))
    renewed = get_collaboration_store_v2().renew_lease(table_id, actor_user_id, lease_id, fencing_token, ttl)
    if renewed is None:
        _raise("The edit lease was lost or expired.", "edit_lease_lost", 409)
    return get_table_edit_lease_v2(table_id, state, actor_user_id)


def release_table_edit_lease_v2(table_id: str, state: dict[str, Any], actor_user_id: str, *, lease_id: str, fencing_token: int) -> dict[str, Any]:
    workspace_id = _state_workspace_id(state)
    require_workspace_role_v2(workspace_id, actor_user_id, {"owner", "editor"})
    released = get_collaboration_store_v2().release_lease(table_id, actor_user_id, lease_id, fencing_token)
    if not released:
        _raise("The edit lease was lost or already released.", "edit_lease_lost", 409)
    return get_table_edit_lease_v2(table_id, state, actor_user_id)


def validate_change_set_edit_lease_v2(state: dict[str, Any], actor_user_id: str, meta: dict[str, Any] | None) -> dict[str, Any] | None:
    workspace_id = _state_workspace_id(state)
    if not workspace_requires_edit_lease_v2(workspace_id):
        return None
    lease_meta = (meta or {}).get("editLease") if isinstance((meta or {}).get("editLease"), dict) else {}
    lease_id = str(lease_meta.get("leaseId") or (meta or {}).get("editLeaseId") or "")
    try:
        fencing_token = int(lease_meta.get("fencingToken") or (meta or {}).get("editLeaseFencingToken") or 0)
    except (TypeError, ValueError):
        fencing_token = 0
    lease = get_collaboration_store_v2().get_lease(str(state.get("tableId") or ""))
    if not lease_id or not fencing_token:
        return {"type": "edit_lease_required", "message": "Acquire the table edit lease before committing changes.", "statusCode": 409}
    if lease is None or lease.get("status") != "active" or is_expired(str(lease.get("expiresAt") or "")):
        return {"type": "edit_lease_lost", "message": "The table edit lease expired before commit.", "statusCode": 409}
    if lease.get("holderUserId") != actor_user_id or lease.get("leaseId") != lease_id or int(lease.get("fencingToken") or 0) != fencing_token:
        return {"type": "edit_lease_lost", "message": "The table edit lease is no longer owned by this editor.", "statusCode": 409}
    return None


def begin_change_set_edit_lease_commit_v2(state: dict[str, Any], actor_user_id: str, meta: dict[str, Any] | None) -> dict[str, Any] | None:
    error = validate_change_set_edit_lease_v2(state, actor_user_id, meta)
    if error is not None:
        return error
    workspace_id = _state_workspace_id(state)
    if not workspace_requires_edit_lease_v2(workspace_id):
        return None
    lease_meta = (meta or {}).get("editLease") if isinstance((meta or {}).get("editLease"), dict) else {}
    lease_id = str(lease_meta.get("leaseId") or (meta or {}).get("editLeaseId") or "")
    fencing_token = int(lease_meta.get("fencingToken") or (meta or {}).get("editLeaseFencingToken") or 0)
    guard_ttl = max(30, min(int(os.getenv("COLLABORATION_COMMIT_GUARD_TTL_SECONDS", "120")), 600))
    started = get_collaboration_store_v2().begin_lease_commit(
        str(state.get("tableId") or ""),
        actor_user_id,
        lease_id,
        fencing_token,
        guard_ttl,
    )
    if not started:
        return {"type": "edit_lease_lost", "message": "The table edit lease changed before commit could start.", "statusCode": 409}
    return None


def finish_change_set_edit_lease_commit_v2(state: dict[str, Any], actor_user_id: str, meta: dict[str, Any] | None) -> None:
    workspace_id = _state_workspace_id(state)
    if not workspace_requires_edit_lease_v2(workspace_id):
        return
    lease_meta = (meta or {}).get("editLease") if isinstance((meta or {}).get("editLease"), dict) else {}
    lease_id = str(lease_meta.get("leaseId") or (meta or {}).get("editLeaseId") or "")
    try:
        fencing_token = int(lease_meta.get("fencingToken") or (meta or {}).get("editLeaseFencingToken") or 0)
    except (TypeError, ValueError):
        return
    ttl = max(15, min(int(os.getenv("COLLABORATION_EDIT_LEASE_TTL_SECONDS", "90")), 600))
    get_collaboration_store_v2().finish_lease_commit(
        str(state.get("tableId") or ""),
        actor_user_id,
        lease_id,
        fencing_token,
        ttl,
    )
