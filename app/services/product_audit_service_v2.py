from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from app.services.product_audit_store_v2 import get_product_audit_store_v2


def record_product_audit_event_v2(
    *,
    action: str,
    actor_user_id: str,
    workspace_id: str | None = None,
    table_id: str | None = None,
    payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    event = {
        "eventId": f"audit_{uuid.uuid4().hex}",
        "action": action.strip(),
        "actorUserId": actor_user_id.strip(),
        "workspaceId": (workspace_id or "").strip() or None,
        "tableId": (table_id or "").strip() or None,
        "createdAt": now.isoformat(timespec="seconds").replace("+00:00", "Z"),
        "payload": payload or {},
    }
    if not event["action"] or not event["actorUserId"]:
        raise ValueError("action and actor_user_id are required")
    get_product_audit_store_v2().append_event(event)
    return event
