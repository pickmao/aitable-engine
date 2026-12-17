from __future__ import annotations

from typing import Any

from app.capabilities.results import TableCommandResultV2


def normalize_user_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    result: list[str] = []
    seen: set[str] = set()
    for item in value:
        user_id = str(item).strip()
        if not user_id or user_id in seen:
            continue
        seen.add(user_id)
        result.append(user_id)
    return result


def build_table_acl(
    owner_user_id: str,
    access_control: dict[str, Any] | None,
) -> dict[str, Any]:
    access = access_control or {}
    viewers = normalize_user_list(access.get("viewers"))
    editors = normalize_user_list(access.get("editors"))
    public_read = bool(access.get("publicRead", False))
    owner_user_id = owner_user_id.strip()
    viewers = [user_id for user_id in viewers if user_id != owner_user_id]
    editors = [user_id for user_id in editors if user_id != owner_user_id]
    return {
        "owner": owner_user_id,
        "viewers": viewers,
        "editors": editors,
        "publicRead": public_read,
    }


def resolve_table_role(state: dict[str, Any], user_id: str) -> str | None:
    source = state.get("source", {}) if isinstance(state, dict) else {}
    acl = source.get("acl", {}) if isinstance(source, dict) else {}
    owner = str(acl.get("owner") or state.get("ownerKey") or "").strip()
    user_id = user_id.strip()
    if user_id and owner and user_id == owner:
        return "owner"
    if user_id and user_id in normalize_user_list(acl.get("editors")):
        return "editor"
    if user_id and user_id in normalize_user_list(acl.get("viewers")):
        return "viewer"
    workspace_id = str(source.get("workspaceId") or "").strip()
    if workspace_id and user_id:
        from app.services.collaboration_service_v2 import resolve_workspace_role_v2

        workspace_role = resolve_workspace_role_v2(workspace_id, user_id)
        if workspace_role is not None:
            return workspace_role
    if bool(acl.get("publicRead")):
        return "viewer"
    return None


def _access_denied_result(message: str) -> TableCommandResultV2:
    return TableCommandResultV2(
        ok=False,
        type="error",
        content=message,
        error={
            "type": "permission_denied",
            "message": message,
            "statusCode": 403,
        },
    )


def require_table_read_access(
    state: dict[str, Any],
    user_id: str,
) -> TableCommandResultV2 | None:
    if resolve_table_role(state, user_id) is not None:
        return None
    return _access_denied_result("当前用户无权读取该表")


def require_table_write_access(
    state: dict[str, Any],
    user_id: str,
) -> TableCommandResultV2 | None:
    if resolve_table_role(state, user_id) in {"owner", "editor"}:
        return None
    return _access_denied_result("当前用户无权编辑该表")


def require_table_export_access(
    state: dict[str, Any],
    user_id: str,
) -> TableCommandResultV2 | None:
    if resolve_table_role(state, user_id) in {"owner", "editor"}:
        return None
    return _access_denied_result("当前用户无权导出该表")
