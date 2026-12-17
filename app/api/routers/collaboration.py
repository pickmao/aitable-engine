from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.auth import CurrentUser, get_current_v2_user
from app.services.collaboration_service_v2 import (
    accept_workspace_invite_v2,
    acquire_table_edit_lease_v2,
    create_workspace_invite_v2,
    get_table_edit_lease_v2,
    list_workspace_invites_v2,
    list_workspace_members_v2,
    release_table_edit_lease_v2,
    remove_workspace_member_v2,
    renew_table_edit_lease_v2,
    update_workspace_member_v2,
)
from app.services.table_store_provider_v2 import get_table_store_v2


router = APIRouter()


class _Schema(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")


class InviteCreateRequest(_Schema):
    email: str
    role: Literal["editor", "viewer"] = "editor"


class InviteAcceptRequest(_Schema):
    token: str = Field(min_length=16)


class MemberUpdateRequest(_Schema):
    role: Literal["editor", "viewer"]


class LeaseAcquireRequest(_Schema):
    force: bool = False


class LeaseIdentityRequest(_Schema):
    lease_id: str = Field(alias="leaseId", min_length=8)
    fencing_token: int = Field(alias="fencingToken", ge=1)


def _ok(data):
    return {"code": 0, "message": "ok", "data": data}


def _table_state(table_id: str) -> dict:
    state = get_table_store_v2().get_table_metadata(table_id)
    if state is None:
        raise HTTPException(status_code=404, detail="Table does not exist.")
    return state


@router.get("/api/v2/workspaces/{workspace_id}/members")
async def api_list_workspace_members(
    workspace_id: str,
    current_user: CurrentUser = Depends(get_current_v2_user),
):
    return _ok(list_workspace_members_v2(workspace_id, current_user.user_id))


@router.post("/api/v2/workspaces/{workspace_id}/invites")
async def api_create_workspace_invite(
    workspace_id: str,
    req: InviteCreateRequest,
    current_user: CurrentUser = Depends(get_current_v2_user),
):
    return _ok(
        create_workspace_invite_v2(
            workspace_id,
            current_user.user_id,
            email=req.email,
            role=req.role,
        )
    )


@router.get("/api/v2/workspaces/{workspace_id}/invites")
async def api_list_workspace_invites(
    workspace_id: str,
    current_user: CurrentUser = Depends(get_current_v2_user),
):
    return _ok(list_workspace_invites_v2(workspace_id, current_user.user_id))


@router.post("/api/v2/workspace-invites/accept")
async def api_accept_workspace_invite(
    req: InviteAcceptRequest,
    current_user: CurrentUser = Depends(get_current_v2_user),
):
    return _ok(accept_workspace_invite_v2(req.token, current_user.user_id))


@router.patch("/api/v2/workspaces/{workspace_id}/members/{user_id}")
async def api_update_workspace_member(
    workspace_id: str,
    user_id: str,
    req: MemberUpdateRequest,
    current_user: CurrentUser = Depends(get_current_v2_user),
):
    return _ok(
        update_workspace_member_v2(
            workspace_id,
            user_id,
            current_user.user_id,
            role=req.role,
        )
    )


@router.delete("/api/v2/workspaces/{workspace_id}/members/{user_id}")
async def api_remove_workspace_member(
    workspace_id: str,
    user_id: str,
    current_user: CurrentUser = Depends(get_current_v2_user),
):
    return _ok(remove_workspace_member_v2(workspace_id, user_id, current_user.user_id))


@router.get("/api/v2/table/{table_id}/edit-lease")
async def api_get_table_edit_lease(
    table_id: str,
    current_user: CurrentUser = Depends(get_current_v2_user),
):
    return _ok(get_table_edit_lease_v2(table_id, _table_state(table_id), current_user.user_id))


@router.post("/api/v2/table/{table_id}/edit-lease/acquire")
async def api_acquire_table_edit_lease(
    table_id: str,
    req: LeaseAcquireRequest,
    current_user: CurrentUser = Depends(get_current_v2_user),
):
    return _ok(
        acquire_table_edit_lease_v2(
            table_id,
            _table_state(table_id),
            current_user.user_id,
            force=req.force,
        )
    )


@router.post("/api/v2/table/{table_id}/edit-lease/renew")
async def api_renew_table_edit_lease(
    table_id: str,
    req: LeaseIdentityRequest,
    current_user: CurrentUser = Depends(get_current_v2_user),
):
    return _ok(
        renew_table_edit_lease_v2(
            table_id,
            _table_state(table_id),
            current_user.user_id,
            lease_id=req.lease_id,
            fencing_token=req.fencing_token,
        )
    )


@router.post("/api/v2/table/{table_id}/edit-lease/release")
async def api_release_table_edit_lease(
    table_id: str,
    req: LeaseIdentityRequest,
    current_user: CurrentUser = Depends(get_current_v2_user),
):
    return _ok(
        release_table_edit_lease_v2(
            table_id,
            _table_state(table_id),
            current_user.user_id,
            lease_id=req.lease_id,
            fencing_token=req.fencing_token,
        )
    )
