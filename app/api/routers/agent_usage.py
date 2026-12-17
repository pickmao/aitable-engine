from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from app.auth import CurrentUser, get_current_v2_user
from app.services.agent_usage_service_v2 import list_agent_usage_v2


router = APIRouter()


@router.get("/api/v2/agent/usage", summary="List the current user's Agent token usage")
async def api_list_agent_usage_v2(
    workspace_id: str | None = Query(default=None, alias="workspaceId"),
    limit: int = Query(default=100, ge=1, le=200),
    current_user: CurrentUser = Depends(get_current_v2_user),
):
    return {
        "code": 0,
        "message": "ok",
        "data": list_agent_usage_v2(
            actor_user_id=current_user.user_id,
            workspace_id=workspace_id,
            limit=limit,
        ),
    }
