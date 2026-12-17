from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.encoders import jsonable_encoder
import asyncio

from app.api_schemas_v2 import TableAgentChatRequest
from app.auth import CurrentUser, get_current_v2_user
from app.developer.router import router as developer_router
from app.developer.excel import router as developer_excel_router
from app.developer.errors import DeveloperError, error_payload
from app.services.agent_testcase_runner_v2 import run_agent_testcase_v2
from app.services.debug_state_service_v2 import (
    get_debug_conversation_trace_v2,
    get_debug_preview_diff_v2,
    get_debug_workspace_state_v2,
    record_agent_trace_v2,
)
from app.services.table_agent_service_v2 import (
    chat_with_table_agent_v2,
    describe_table_agent_v2,
)
from app.api.routers import (
    agent_usage,
    change_sets,
    collaboration,
    collection_forms,
    excel_imports,
    workbooks,
    large_imports,
    window_edits,
    legacy_tables,
    table_events,
    table_transactions,
    tables,
)
from app.gateway import CapabilityAccessDenied
from app.saas import router as saas_router
from app.auth import decode_access_token
from app.observability import metrics
from app.saas.store import get_saas_store
from app.services.collaboration_service_v2 import CollaborationError
from app.services.excel_export_service_v2 import ExcelExportError
from app.services.collection_form_service_v2 import CollectionFormError
from app.agent_tools.agent_model_circuit_breaker import AgentModelUnavailableError
from app.services.agent_usage_service_v2 import record_agent_usage_event_v2
from app.runtime_config import (
    assert_runtime_config,
    build_readiness_report,
    get_allowed_hosts,
    get_cors_origins,
    is_guest_agent_enabled,
    is_agent_enabled,
    is_debug_api_enabled,
    is_request_logging_enabled,
    require_debug_api_enabled,
)
from contextlib import asynccontextmanager
import json
import logging
import time
import uuid
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import PlainTextResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


@asynccontextmanager
async def lifespan(_: FastAPI):
    assert_runtime_config()
    yield

app = FastAPI(
    title="Independent AI Table Engine API",
    description="Minimal engine-first backend baseline",
    version="0.1.0",
    lifespan=lifespan,
)

def _guest_error_response(
    *,
    status_code: int,
    message: str,
    error_type: str,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={
            "code": 1,
            "message": message,
            "data": {
                "ok": False,
                "type": "error",
                "content": message,
                "error": {
                    "type": error_type,
                    "message": message,
                    "statusCode": status_code,
                },
            },
        },
    )


@app.middleware("http")
async def guest_session_policy_middleware(request: Request, call_next):
    path = request.url.path
    from app.runtime_config import get_deployment_mode
    if get_deployment_mode() == "developer" and path.startswith("/api/") and path not in {
        "/api/health", "/api/health/live", "/api/health/ready",
    }:
        request_id = getattr(request.state, "request_id", None) or uuid.uuid4().hex
        return JSONResponse(status_code=404, content=error_payload(
            DeveloperError("not_found", "Use the authenticated developer integration API.", status=404), request_id))
    authorization = request.headers.get("Authorization", "")
    if path.startswith("/api/v2/") and authorization.lower().startswith("bearer "):
        try:
            identity = decode_access_token(authorization.split(" ", 1)[1].strip())
        except HTTPException:
            identity = None
        if identity is not None and identity.auth_kind == "guest":
            if "/import/excel" in path:
                return _guest_error_response(
                    status_code=403,
                    message="访客体验暂不开放文件导入，请注册后使用",
                    error_type="guest_restricted",
                )
            if path == "/api/v2/agent/chat" and not is_guest_agent_enabled():
                return _guest_error_response(
                    status_code=403,
                    message="访客 Agent 体验当前未开放，请注册后使用",
                    error_type="guest_restricted",
                )
            consumes_operation = (
                request.method.upper() in {"POST", "PUT", "PATCH", "DELETE"}
                and (
                    path == "/api/v2/table/bootstrap"
                    or path == "/api/v2/agent/chat"
                    or path.endswith("/change-sets")
                    or path.endswith("/commit")
                    or path.endswith("/tx")
                    or path.endswith("/undo")
                )
            )
            if consumes_operation:
                session = await run_in_threadpool(
                    get_saas_store().consume_guest_operation,
                    identity.user_id,
                )
                if session is None:
                    current = await run_in_threadpool(
                        get_saas_store().get_guest_session,
                        identity.user_id,
                    )
                    if current is None or current.get("status") != "active":
                        return _guest_error_response(
                            status_code=401,
                            message="访客体验已过期，请重新体验或注册保存",
                            error_type="guest_expired",
                        )
                    return _guest_error_response(
                        status_code=429,
                        message="访客体验操作次数已用完，请注册以继续并保存成果",
                        error_type="guest_limit",
                    )
    return await call_next(request)


@app.middleware("http")
async def request_log_middleware(request: Request, call_next):
    request_id = request.headers.get("X-Request-Id") or uuid.uuid4().hex
    request.state.request_id = request_id
    started = time.perf_counter()
    status_code = 500
    try:
        response = await call_next(request)
        status_code = response.status_code
        response.headers["X-Request-Id"] = request_id
        if request.url.path.startswith("/api/public/forms/"):
            response.headers["Cache-Control"] = "no-store"
            response.headers["Pragma"] = "no-cache"
            response.headers["X-Robots-Tag"] = "noindex, nofollow"
            response.headers["X-Content-Type-Options"] = "nosniff"
        return response
    finally:
        duration_seconds = time.perf_counter() - started
        if request.url.path != "/internal/metrics":
            route = request.scope.get("route")
            route_path = getattr(route, "path", None) or "unmatched"
            metrics.observe_http(
                method=request.method,
                route=route_path,
                status_code=status_code,
                duration_seconds=duration_seconds,
            )
        if is_request_logging_enabled():
            log_path = request.url.path
            if log_path.startswith("/api/public/forms/"):
                log_path = "/api/public/forms/{token}"
                if request.url.path.endswith("/submissions"):
                    log_path += "/submissions"
            logging.getLogger("aitable.request").info(
                json.dumps(
                    {
                        "event": "http_request",
                        "requestId": request_id,
                        "method": request.method,
                        "path": log_path,
                        "statusCode": status_code,
                        "durationMs": round(duration_seconds * 1000, 2),
                    },
                    separators=(",", ":"),
                )
            )


# Keep CORS outside custom HTTP middleware so early guest-policy responses
# receive the same browser-readable headers as normal API responses.
app.add_middleware(
    TrustedHostMiddleware,
    allowed_hosts=get_allowed_hosts(),
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_cors_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition", "X-AITable-Source-Version", "X-Request-Id"],
)


@app.exception_handler(HTTPException)
@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    if request.url.path.startswith("/integrations/v1"):
        request_id = getattr(request.state, "request_id", None) or uuid.uuid4().hex
        error = DeveloperError("not_found" if exc.status_code == 404 else "method_not_allowed" if exc.status_code == 405 else "invalid_input",
            str(exc.detail), status=exc.status_code)
        return JSONResponse(status_code=exc.status_code, content=error_payload(error, request_id))
    if (
        request.url.path.startswith("/api/v2/")
        or request.url.path.startswith("/api/auth/")
    ) and exc.status_code in (401, 403):
        detail = exc.detail if isinstance(exc.detail, str) else "request failed"
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "code": 1,
                "message": detail,
                "data": {
                    "ok": False,
                    "type": "error",
                    "content": detail,
                    "error": {
                        "type": "auth" if exc.status_code == 401 else "permission_denied",
                        "message": detail,
                        "statusCode": exc.status_code,
                    },
                },
            },
        )
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


@app.exception_handler(CapabilityAccessDenied)
async def capability_access_denied_handler(request: Request, exc: CapabilityAccessDenied):
    return JSONResponse(
        status_code=403,
        content={
            "code": 1,
            "message": str(exc),
            "data": {
                "ok": False,
                "type": "permission_denied",
                "content": str(exc),
                "error": {
                    "type": "permission_denied",
                    "code": exc.code,
                    "message": str(exc),
                    "statusCode": 403,
                    "requiredScope": exc.required_scope,
                },
            },
        },
    )


@app.exception_handler(CollaborationError)
async def collaboration_error_handler(request: Request, exc: CollaborationError):
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "code": 1,
            "message": str(exc),
            "data": {
                "ok": False,
                "type": "error",
                "content": str(exc),
                "error": {
                    "type": exc.error_type,
                    "message": str(exc),
                    "statusCode": exc.status_code,
                },
            },
        },
    )


@app.exception_handler(ExcelExportError)
async def excel_export_error_handler(request: Request, exc: ExcelExportError):
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "code": 1,
            "message": str(exc),
            "data": {
                "ok": False,
                "type": "error",
                "content": str(exc),
                "error": {
                    "type": exc.error_type,
                    "message": str(exc),
                    "statusCode": exc.status_code,
                    **exc.details,
                },
            },
        },
    )


@app.exception_handler(CollectionFormError)
async def collection_form_error_handler(request: Request, exc: CollectionFormError):
    public = request.url.path.startswith("/api/public/forms/")
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "code": 1,
            "message": str(exc),
            "data": {
                "ok": False,
                "type": "error",
                "content": str(exc),
                "error": {
                    "type": exc.code,
                    "message": str(exc),
                    "statusCode": exc.status_code,
                    **exc.detail,
                },
            },
        },
        headers=(
            {
                "Cache-Control": "no-store",
                "X-Robots-Tag": "noindex, nofollow",
                "X-Content-Type-Options": "nosniff",
            }
            if public
            else None
        ),
    )


@app.get("/api/health", summary="Compatibility Health Check")
async def health():
    return {"status": "ok", "version": "0.1.0"}


@app.get("/api/health/live", summary="Liveness Check")
async def health_live():
    return {"status": "ok", "version": "0.1.0"}


@app.get("/api/health/ready", summary="Readiness Check")
async def health_ready():
    report = await run_in_threadpool(build_readiness_report)
    metrics.set_readiness(bool(report["ready"]))
    if not report["ready"]:
        return JSONResponse(status_code=503, content=report)
    return report


@app.get("/internal/metrics", include_in_schema=False)
async def internal_metrics():
    return PlainTextResponse(
        metrics.render(),
        media_type="text/plain; version=0.0.4; charset=utf-8",
    )



app.include_router(legacy_tables.router)
app.include_router(workbooks.router)
app.include_router(window_edits.router)
app.include_router(large_imports.router)
app.include_router(excel_imports.router)
app.include_router(tables.router)
app.include_router(change_sets.router)
app.include_router(collaboration.router)
app.include_router(collection_forms.router)
app.include_router(table_events.router)
app.include_router(table_transactions.router)
app.include_router(saas_router.router)
app.include_router(agent_usage.router)
app.include_router(developer_router)
app.include_router(developer_excel_router)

@app.get(
    "/api/v2/debug/workspace/{workspace_id}/state",
    summary="Get debug workspace state",
    include_in_schema=is_debug_api_enabled(),
    dependencies=[Depends(require_debug_api_enabled)],
)
async def api_debug_workspace_state_v2(
    workspace_id: str,
    conversationId: str | None = None,
    current_user: CurrentUser = Depends(get_current_v2_user),
):
    data = get_debug_workspace_state_v2(
        actor_user_id=current_user.user_id,
        workspace_id=workspace_id,
        conversation_id=conversationId,
    )
    return {"code": 0, "message": "ok", "data": data}


@app.get(
    "/api/v2/debug/conversation/{conversation_id}/trace",
    summary="Get debug conversation trace",
    include_in_schema=is_debug_api_enabled(),
    dependencies=[Depends(require_debug_api_enabled)],
)
async def api_debug_conversation_trace_v2(
    conversation_id: str,
    current_user: CurrentUser = Depends(get_current_v2_user),
):
    data = get_debug_conversation_trace_v2(
        actor_user_id=current_user.user_id,
        conversation_id=conversation_id,
    )
    return {"code": 0, "message": "ok", "data": data}


@app.get(
    "/api/v2/debug/preview/{preview_id}/diff",
    summary="Get debug preview diff",
    include_in_schema=is_debug_api_enabled(),
    dependencies=[Depends(require_debug_api_enabled)],
)
async def api_debug_preview_diff_v2(
    preview_id: str,
    tableId: str | None = None,
    offset: int = 0,
    limit: int = 50,
    current_user: CurrentUser = Depends(get_current_v2_user),
):
    data = get_debug_preview_diff_v2(
        actor_user_id=current_user.user_id,
        preview_id=preview_id,
        table_id=tableId,
        offset=offset,
        limit=limit,
    )
    if data.get("ok") is False:
        error = data.get("error") or {}
        status_code = int(error.get("statusCode", 404))
        if status_code in (401, 403):
            return JSONResponse(
                status_code=status_code,
                content={"code": 1, "message": error.get("message", "error"), "data": data},
            )
        return {"code": 1, "message": error.get("message", "error"), "data": data}
    return {"code": 0, "message": "ok", "data": data}


@app.post(
    "/api/v2/debug/testcase/run",
    summary="Run one debug Agent testcase",
    include_in_schema=is_debug_api_enabled(),
    dependencies=[Depends(require_debug_api_enabled)],
)
async def api_debug_run_testcase_v2(
    payload: dict,
    current_user: CurrentUser = Depends(get_current_v2_user),
):
    case = payload.get("case") if isinstance(payload.get("case"), dict) else payload
    if not isinstance(case, dict):
        return {
            "code": 1,
            "message": "case is required",
            "data": {"ok": False, "type": "error"},
        }
    case = dict(case)
    case.setdefault("actorUserId", current_user.user_id)
    reset_state = bool(payload.get("reset", True)) if isinstance(payload, dict) else True
    data = run_agent_testcase_v2(case, reset_state=reset_state)
    return {
        "code": 0 if data.get("ok") else 1,
        "message": "ok" if data.get("ok") else "testcase failed",
        "data": data,
    }


@app.get("/api/v2/agent/runtime", summary="Describe Hosted Table Agent Runtime")
async def api_get_table_agent_runtime_v2(
    current_user: CurrentUser = Depends(get_current_v2_user),
):
    if not is_agent_enabled():
        return JSONResponse(
            status_code=503,
            content={"code": 1, "message": "table agent is disabled", "data": None},
        )
    try:
        runtime = describe_table_agent_v2(actor_user_id=current_user.user_id)
        return {"code": 0, "message": "ok", "data": runtime}
    except AgentModelUnavailableError as exc:
        return {
            "code": 1,
            "message": str(exc),
            "data": exc.to_payload(),
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "code": 1,
            "message": str(exc),
            "data": {"ok": False, "type": "error"},
        }

@app.post("/api/v2/agent/chat", summary="Run Hosted Table Agent")
async def api_table_agent_chat_v2(
    req: TableAgentChatRequest,
    request: Request,
    current_user: CurrentUser = Depends(get_current_v2_user),
):
    if "text/event-stream" not in request.headers.get("accept", ""):
        return await _run_table_agent_chat_v2(req, request, current_user)

    async def stream():
        queue = asyncio.Queue()
        loop = asyncio.get_running_loop()
        connected = True

        def emit(event):
            if connected:
                loop.call_soon_threadsafe(queue.put_nowait, event)

        async def run():
            result = await _run_table_agent_chat_v2(req, request, current_user, on_event=emit)
            if isinstance(result, JSONResponse):
                result = json.loads(result.body)
            emit({"type": "result", "payload": result})

        # Keep settlement running if the browser disconnects after a tool has run.
        task = asyncio.create_task(run())
        _agent_stream_tasks.add(task)
        task.add_done_callback(_agent_stream_tasks.discard)
        try:
            yield "data: " + json.dumps({"type": "status", "phase": "started"}) + "\n\n"
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=10)
                except asyncio.TimeoutError:
                    yield ": heartbeat\n\n"
                    continue
                yield "data: " + json.dumps(jsonable_encoder(event), ensure_ascii=False) + "\n\n"
                if event["type"] == "result":
                    break
        finally:
            connected = False

    return StreamingResponse(stream(), media_type="text/event-stream", headers={
        "Cache-Control": "no-cache", "X-Accel-Buffering": "no",
    })


_agent_stream_tasks: set[asyncio.Task] = set()


async def _run_table_agent_chat_v2(req, request, current_user, on_event=None):
    if not is_agent_enabled():
        return JSONResponse(
            status_code=503,
            content={"code": 1, "message": "table agent is disabled", "data": None},
        )
    request_id = req.request_id or request.state.request_id
    try:
        result = await run_in_threadpool(
            chat_with_table_agent_v2,
            table_id=req.table_id,
            actor_user_id=current_user.user_id,
            workspace_id=req.workspace_id,
            conversation_id=req.conversation_id,
            request_id=request_id,
            user_input=req.input,
            chat_history=[item.model_dump() for item in (req.chat_history or [])],
            **({"on_event": on_event} if on_event else {}),
        )
        usage_event = await run_in_threadpool(
            record_agent_usage_event_v2,
            actor_user_id=current_user.user_id,
            tenant_id=current_user.tenant_id,
            workspace_id=result.get("workspaceId") or req.workspace_id,
            conversation_id=result.get("conversationId") or req.conversation_id,
            table_id=result.get("transactionTableId") or req.table_id,
            request_id=request_id,
            result=result,
        )
        if usage_event is not None:
            result["usageEventId"] = usage_event["eventId"]
        record_agent_trace_v2(
            actor_user_id=current_user.user_id,
            workspace_id=result.get("workspaceId") or req.workspace_id,
            conversation_id=result.get("conversationId") or req.conversation_id,
            table_id=req.table_id,
            user_input=req.input,
            result=result,
        )
        return {"code": 0, "message": "ok", "data": result}
    except AgentModelUnavailableError as exc:
        return {
            "code": 1,
            "message": str(exc),
            "data": exc.to_payload(),
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "code": 1,
            "message": str(exc),
            "data": {"ok": False, "type": "error"},
        }
