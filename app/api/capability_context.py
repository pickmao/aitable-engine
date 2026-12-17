from __future__ import annotations

from app.auth import CurrentUser
from app.capabilities import CapabilityContext


def capability_context_for_user(
    current_user: CurrentUser,
    *,
    workspace_id: str | None = None,
    conversation_id: str | None = None,
) -> CapabilityContext:
    """Translate protocol authentication state into application context."""

    return CapabilityContext(
        actor_user_id=current_user.user_id,
        tenant_id=current_user.tenant_id,
        workspace_id=workspace_id or current_user.tenant_id,
        conversation_id=conversation_id,
        scopes=frozenset(current_user.scopes),
    )
