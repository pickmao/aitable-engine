from __future__ import annotations

import asyncio
import json
import time
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from starlette.concurrency import run_in_threadpool
from starlette.responses import StreamingResponse

from app.auth import CurrentUser, get_current_v2_user
from app.services.table_access_v2 import require_table_read_access
from app.services.table_event_service_v2 import get_table_event_store_v2
from app.services.table_store_provider_v2 import get_table_store_v2


router = APIRouter()


def _sse(event: dict) -> str:
    payload = json.dumps(event, ensure_ascii=False, separators=(",", ":"), default=str)
    return f"id: {int(event.get('sequence') or 0)}\nevent: {event.get('type') or 'message'}\ndata: {payload}\n\n"


@router.get("/api/v2/table/{table_id}/events", summary="Stream table and ChangeSet events", response_class=StreamingResponse)
async def api_stream_table_events_v2(
    table_id: str,
    request: Request,
    after: int | None = Query(default=None, ge=0),
    current_user: CurrentUser = Depends(get_current_v2_user),
):
    state = await run_in_threadpool(get_table_store_v2().get_table_metadata, table_id)
    if state is None:
        raise HTTPException(status_code=404, detail="table not found")
    denied = require_table_read_access(state, current_user.user_id)
    if denied is not None:
        error = denied.error or {}
        raise HTTPException(status_code=int(error.get("statusCode") or 403), detail=error.get("message") or "permission denied")

    async def stream():
        store = get_table_event_store_v2()
        latest = await run_in_threadpool(store.latest_sequence, table_id)
        oldest = await run_in_threadpool(store.oldest_sequence, table_id)
        cursor = int(after or 0)
        invalid_cursor = after is None or cursor > latest or (oldest is not None and cursor < oldest - 1)
        if invalid_cursor:
            cursor = latest
        current = await run_in_threadpool(get_table_store_v2().get_table_metadata, table_id)
        source = current.get("source") if isinstance((current or {}).get("source"), dict) else {}
        yield _sse({
            "sequence": cursor, "eventId": f"sync_{uuid.uuid4().hex}", "type": "table.sync",
            "tableId": table_id, "workspaceId": source.get("workspaceId"),
            "tableVersion": int((current or {}).get("version") or 0),
            "latestSequence": latest, "resyncRequired": invalid_cursor,
        })
        last_heartbeat = time.monotonic()
        while not await request.is_disconnected():
            events = await run_in_threadpool(store.list_after, table_id, cursor, limit=100)
            if events:
                for event in events:
                    cursor = max(cursor, int(event.get("sequence") or 0))
                    yield _sse(event)
                last_heartbeat = time.monotonic()
                continue
            if time.monotonic() - last_heartbeat >= 15:
                yield ": heartbeat\n\n"
                last_heartbeat = time.monotonic()
            await asyncio.sleep(0.5)

    return StreamingResponse(stream(), media_type="text/event-stream", headers={
        "Cache-Control": "no-cache, no-transform", "Connection": "keep-alive", "X-Accel-Buffering": "no",
    })
