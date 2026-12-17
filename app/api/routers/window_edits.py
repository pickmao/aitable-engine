from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.api.capability_context import capability_context_for_user
from app.auth import CurrentUser, get_current_v2_user
from app.gateway.policy import ScopePolicy
from app.gateway.session import CHANGE_SET_SCOPES
from app.services import window_edits

router = APIRouter(prefix="/api/v2/table/{table_id}/window-edits", tags=["window-edits"])


class Lease(BaseModel):
    leaseId: str
    fencingToken: int


class Confirmation(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    baseVersion: int = Field(ge=0)


class Edit(Confirmation):
    rowIndex: int = Field(ge=0, le=2147483647)
    rowId: str = Field(min_length=1, max_length=512)
    columnKey: str = Field(min_length=1, max_length=512)
    value: str | int | float | bool | None
    requestId: str = Field(min_length=1, max_length=128)
    editLease: Lease | None = None


def _require(user, *actions):
    if user.auth_kind == "guest":
        raise HTTPException(403, "访客不可使用分页编辑")
    context = capability_context_for_user(user)
    for action in actions:
        ScopePolicy().authorize(context, CHANGE_SET_SCOPES[action])


@router.post("")
def propose(table_id: str, body: Edit, user: CurrentUser = Depends(get_current_v2_user)):
    _require(user, "create")
    if isinstance(body.value, str) and len(body.value) > 32767:
        raise HTTPException(422, "文本超过 32767 字符")
    return window_edits.propose(table_id, user.user_id, body)


@router.post("/{change_id}/confirm")
def confirm(table_id: str, change_id: str, body: Confirmation, user: CurrentUser = Depends(get_current_v2_user)):
    _require(user, "review", "commit")
    return window_edits.confirm(table_id, user.user_id, change_id, body.baseVersion)
