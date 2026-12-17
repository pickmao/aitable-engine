from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from typing import Any

from app.saas.store import get_saas_store


def _token_count(value: Any) -> int:
    if isinstance(value, bool):
        return 0
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def _event_id(*, actor_user_id: str, request_id: str) -> str:
    digest = hashlib.sha256(
        f"{actor_user_id}\n{request_id}".encode("utf-8")
    ).hexdigest()
    return f"usage_{digest[:24]}"


def record_agent_usage_event_v2(
    *,
    actor_user_id: str,
    tenant_id: str | None,
    workspace_id: str | None,
    conversation_id: str | None,
    table_id: str,
    request_id: str,
    result: dict[str, Any],
) -> dict[str, Any] | None:
    usage = result.get("usage")
    if not isinstance(usage, dict) or _token_count(usage.get("totalTokens")) == 0:
        return None

    runtime = result.get("runtime") or {}
    config = runtime.get("config") if isinstance(runtime, dict) else {}
    config = config if isinstance(config, dict) else {}
    models = usage.get("models") if isinstance(usage.get("models"), dict) else {}
    fallback_model = next(iter(models), "unknown")
    event = {
        "eventId": _event_id(
            actor_user_id=actor_user_id,
            request_id=request_id,
        ),
        "requestId": request_id,
        "actorUserId": actor_user_id,
        "tenantId": tenant_id,
        "workspaceId": workspace_id,
        "conversationId": conversation_id,
        "tableId": table_id,
        "provider": str(config.get("provider") or "unknown"),
        "model": str(config.get("model") or fallback_model),
        "inputTokens": _token_count(usage.get("inputTokens")),
        "cachedInputTokens": _token_count(usage.get("cachedInputTokens")),
        "outputTokens": _token_count(usage.get("outputTokens")),
        "reasoningOutputTokens": _token_count(
            usage.get("reasoningOutputTokens")
        ),
        "totalTokens": _token_count(usage.get("totalTokens")),
        "models": models,
        "status": "settled",
        "createdAt": datetime.now(timezone.utc).isoformat(),
    }
    return get_saas_store().record_agent_usage_event(event)


def list_agent_usage_v2(
    *,
    actor_user_id: str,
    workspace_id: str | None = None,
    limit: int = 100,
) -> dict[str, Any]:
    effective_limit = max(1, min(int(limit), 200))
    events = get_saas_store().list_agent_usage_events(
        actor_user_id=actor_user_id,
        workspace_id=workspace_id,
        limit=effective_limit,
    )
    summary = {
        "inputTokens": sum(_token_count(event.get("inputTokens")) for event in events),
        "cachedInputTokens": sum(
            _token_count(event.get("cachedInputTokens")) for event in events
        ),
        "outputTokens": sum(
            _token_count(event.get("outputTokens")) for event in events
        ),
        "reasoningOutputTokens": sum(
            _token_count(event.get("reasoningOutputTokens")) for event in events
        ),
        "totalTokens": sum(_token_count(event.get("totalTokens")) for event in events),
    }
    return {
        "ok": True,
        "type": "agent_usage",
        "actorUserId": actor_user_id,
        "workspaceId": workspace_id,
        "eventCount": len(events),
        "limit": effective_limit,
        "summary": summary,
        "events": events,
    }
