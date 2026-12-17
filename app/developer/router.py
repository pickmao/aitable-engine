from __future__ import annotations

from typing import Callable
import logging
import uuid

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from starlette.responses import JSONResponse

from app.developer.auth import CustomerIdentity, customer_identity
from app.developer.errors import DeveloperError, error_payload
from app.developer.models import AggregateRows, BoundProposal, CancelProposal, CreateProposal, CreateTable, QueryRows, ReviewProposal, UndoProposal
from app.developer import service
from app.gateway import CapabilityAccessDenied
from app.services.table_headless_service_v2 import HeadlessTableError
from app.services.collaboration_service_v2 import CollaborationError
from app.services.table_store_provider_v2 import get_table_store_v2


class DeveloperRoute(APIRoute):
    def get_route_handler(self) -> Callable:
        handler = super().get_route_handler()

        async def handled(request: Request):
            request_id = getattr(request.state, "request_id", None) or uuid.uuid4().hex
            request.state.request_id = request_id
            try:
                response = await handler(request)
            except DeveloperError as exc:
                response = JSONResponse(status_code=exc.status, content=error_payload(exc, request_id))
            except CapabilityAccessDenied as exc:
                error = DeveloperError("permission_denied", str(exc), status=403, details={"requiredScope": exc.required_scope})
                response = JSONResponse(status_code=403, content=error_payload(error, request_id))
            except (HeadlessTableError, CollaborationError) as exc:
                error = DeveloperError(exc.error_type, str(exc), status=exc.status_code, details=getattr(exc, "details", None))
                response = JSONResponse(status_code=error.status, content=error_payload(error, request_id))
            except RequestValidationError as exc:
                # Do not echo caller credentials, full table values, or arbitrary
                # rejected input back into diagnostic envelopes.
                details = {"fields": [{"path": list(item["loc"]), "message": item["msg"], "type": item["type"]} for item in exc.errors()]}
                error = DeveloperError("invalid_input", "Request body or parameters are invalid.", details=details)
                response = JSONResponse(status_code=422, content=error_payload(error, request_id))
            except HTTPException as exc:
                error = DeveloperError("not_found" if exc.status_code == 404 else "invalid_input", str(exc.detail), status=exc.status_code)
                response = JSONResponse(status_code=exc.status_code, content=error_payload(error, request_id))
            except Exception:
                logging.getLogger("aitable.developer").exception("Developer API request failed", extra={"requestId": request_id})
                error = DeveloperError("internal_error", "The request could not be completed.", status=500)
                response = JSONResponse(status_code=500, content=error_payload(error, request_id))
            response.headers["X-Request-Id"] = request_id
            response.headers["Cache-Control"] = "no-store"
            return response

        return handled


router = APIRouter(prefix="/integrations/v1", tags=["Developer integration"], route_class=DeveloperRoute)


def success(request: Request, data):
    return {"ok": True, "data": data, "requestId": request.state.request_id}


@router.get("/capabilities")
def capabilities(request: Request, identity: CustomerIdentity = Depends(customer_identity)):
    return success(request, {"protocolVersion": "1", "serviceVersion": "0.1.0",
        "features": {"query": True, "aggregate": True, "changeSets": True, "history": True,
            "undo": True, "redo": True, "snapshot": True, "formatting": True, "structure": True, "merge": True,
            "events": False, "exportXlsx": {"table:read", "table:export"}.issubset(identity.scopes),
            "importXlsx": {"table:read", "table:create"}.issubset(identity.scopes),
            "setCell": True, "nativeReact": True, "customerAgent": True},
        "limits": {"maxPageSize": 200, "maxColumns": 50, "maxChanges": 1000, "maxOperations": 1000,
            "maxAffectedCells": 10000, "maxSnapshotBytes": 8388608, "maxInitialRows": 10000},
        "authentication": {"algorithm": "HS256", "sessionRevocation": "configured-version-and-denylist"}})


@router.get("/tables")
def list_tables(request: Request, limit: int = Query(default=20, ge=1, le=100), offset: int = Query(default=0, ge=0),
                identity: CustomerIdentity = Depends(customer_identity)):
    identity.authorize("table:read")
    with service.session(identity) as gateway:
        # Apply the signed allowlist before pagination; never expose other tables
        # from the workspace in metadata or totals.
        items = []
        scan = 0
        while True:
            states = get_table_store_v2().list_table_metadata(workspace_id=identity.internal_workspace_id, limit=200, offset=scan)
            for state in states:
                table_id = str(((state.get("source") or {}).get("developerAuthority") or {}).get("tableId") or "")
                if table_id and ("*" in identity.table_ids or table_id in identity.table_ids):
                    items.append(service.descriptor(identity, gateway, table_id))
            if len(states) < 200:
                break
            scan += len(states)
        return success(request, {"items": items[offset:offset + limit], "total": len(items),
            "nextCursor": str(offset + limit) if offset + limit < len(items) else None})


@router.post("/tables", status_code=201)
def create_table(body: CreateTable, request: Request, identity: CustomerIdentity = Depends(customer_identity)):
    with service.session(identity) as gateway:
        return success(request, service.create_table(identity, gateway, body))


@router.get("/tables/{table_id}")
def get_table(table_id: str, request: Request, identity: CustomerIdentity = Depends(customer_identity)):
    with service.session(identity) as gateway:
        return success(request, service.descriptor(identity, gateway, table_id))


@router.get("/tables/{table_id}/version")
def get_version(table_id: str, request: Request, identity: CustomerIdentity = Depends(customer_identity)):
    identity.authorize("table:read")
    with service.session(identity) as gateway:
        service.table_state(identity, table_id)
        result = service.result_or_error(gateway.tables.get_table_version(identity.internal_table_id(table_id)))
        return success(request, {"tableId": table_id, "version": result.current_version})


@router.get("/tables/{table_id}/snapshot")
def get_snapshot(table_id: str, request: Request, identity: CustomerIdentity = Depends(customer_identity)):
    with service.session(identity) as gateway:
        return success(request, service.table_snapshot(identity, gateway, table_id))


@router.post("/tables/{table_id}/query")
def query_rows(table_id: str, body: QueryRows, request: Request, identity: CustomerIdentity = Depends(customer_identity)):
    with service.session(identity) as gateway:
        service.table_state(identity, table_id)
        data = gateway.tables.query_rows(identity.internal_table_id(table_id), columns=body.columns,
            filter_spec=service.normalize_filter(body.filter),
            order_by=[{"column": item.get("columnKey") or item.get("column"), "direction": item.get("direction", "asc")} for item in body.orderBy or []], page_size=body.pageSize,
            cursor=body.cursor, snapshot_version=body.snapshotVersion)
        return success(request, service.public_read(data, identity, table_id))


@router.post("/tables/{table_id}/aggregate")
def aggregate_rows(table_id: str, body: AggregateRows, request: Request, identity: CustomerIdentity = Depends(customer_identity)):
    with service.session(identity) as gateway:
        service.table_state(identity, table_id)
        aggregates = [{"function": item.get("op") or item.get("function"),
            "column": item.get("columnKey") or item.get("column"), "as": item.get("as")} for item in body.aggregates]
        data = gateway.tables.aggregate_rows(identity.internal_table_id(table_id), aggregates=aggregates,
            group_by=body.groupBy, filter_spec=service.normalize_filter(body.filter), snapshot_version=body.snapshotVersion)
        data["items"] = [{**item.get("group", {}), **item.get("values", {})} for item in data.get("groups", [])]
        return success(request, service.public_read(data, identity, table_id))


@router.post("/tables/{table_id}/change-sets", status_code=201)
def create_proposal(table_id: str, body: CreateProposal, request: Request,
                    key: str | None = Header(default=None, alias="Idempotency-Key"),
                    identity: CustomerIdentity = Depends(customer_identity)):
    key = service.idempotency_key(key)
    with service.session(identity) as gateway:
        return success(request, service.create_proposal(identity, gateway, table_id, body, key))


@router.get("/change-sets/{change_set_id}")
def get_proposal(change_set_id: str, request: Request, identity: CustomerIdentity = Depends(customer_identity)):
    identity.authorize("change_set:read")
    with service.session(identity) as gateway:
        change, table_id = service.load_proposal(identity, gateway, change_set_id)
        service.result_or_error(gateway.change_sets.get(change_set_id))
        return success(request, service.normalize_proposal(change, table_id))


@router.get("/change-sets/{change_set_id}/diff")
def get_diff(change_set_id: str, request: Request, cursor: str | None = Query(default=None),
             pageSize: int = Query(default=50, ge=1, le=200), identity: CustomerIdentity = Depends(customer_identity)):
    identity.authorize("change_set:read")
    with service.session(identity) as gateway:
        change, _ = service.load_proposal(identity, gateway, change_set_id)
        service.result_or_error(gateway.change_sets.get(change_set_id))
        try:
            offset = int(cursor or "0")
            if offset < 0:
                raise ValueError
        except ValueError as exc:
            raise DeveloperError("invalid_input", "Invalid diff cursor.") from exc
        items = service.public_diff(change)
        end = offset + pageSize
        return success(request, {"items": items[offset:end], "total": len(items), "nextCursor": str(end) if end < len(items) else None})


@router.post("/change-sets/{change_set_id}/review")
def review_proposal(change_set_id: str, body: ReviewProposal, request: Request, identity: CustomerIdentity = Depends(customer_identity)):
    identity.authorize("change_set:review")
    with service.session(identity) as gateway:
        change, table_id = service.load_proposal(identity, gateway, change_set_id)
        return success(request, service.review_proposal(identity, gateway, change, table_id, body))


@router.post("/change-sets/{change_set_id}/commit")
def commit_proposal(change_set_id: str, body: BoundProposal, request: Request,
                    key: str | None = Header(default=None, alias="Idempotency-Key"),
                    identity: CustomerIdentity = Depends(customer_identity)):
    identity.authorize("change_set:commit")
    key = service.idempotency_key(key)
    with service.session(identity) as gateway:
        change, table_id = service.load_proposal(identity, gateway, change_set_id)
        return success(request, service.commit_proposal(identity, gateway, change, table_id, body, key))


@router.post("/change-sets/{change_set_id}/cancel")
def cancel_proposal(change_set_id: str, request: Request, body: CancelProposal = CancelProposal(),
                    identity: CustomerIdentity = Depends(customer_identity)):
    identity.authorize("change_set:write")
    with service.session(identity) as gateway:
        _, table_id = service.load_proposal(identity, gateway, change_set_id)
        result = service.result_or_error(gateway.change_sets.cancel(change_set_id, reason=body.reason))
        return success(request, service.normalize_proposal(result.extra["changeSet"], table_id))


@router.post("/tables/{table_id}/undo-proposals", status_code=201)
def undo_proposal(table_id: str, request: Request, body: UndoProposal = UndoProposal(),
                  key: str | None = Header(default=None, alias="Idempotency-Key"),
                  identity: CustomerIdentity = Depends(customer_identity)):
    key = service.idempotency_key(key)
    with service.session(identity) as gateway:
        return success(request, service.undo_proposal(identity, gateway, table_id, body, key))


@router.post("/tables/{table_id}/redo-proposals", status_code=201)
def redo_proposal(table_id: str, request: Request, body: UndoProposal = UndoProposal(),
                  key: str | None = Header(default=None, alias="Idempotency-Key"),
                  identity: CustomerIdentity = Depends(customer_identity)):
    key = service.idempotency_key(key)
    with service.session(identity) as gateway:
        return success(request, service.redo_proposal(identity, gateway, table_id, body, key))


@router.get("/tables/{table_id}/history")
def history(table_id: str, request: Request, cursor: str | None = Query(default=None),
            pageSize: int = Query(default=50, ge=1, le=200), identity: CustomerIdentity = Depends(customer_identity)):
    with service.session(identity) as gateway:
        service.table_state(identity, table_id)
        result = service.result_or_error(gateway.tables.get_history(identity.internal_table_id(table_id)))
        try:
            offset = int(cursor or "0")
            if offset < 0:
                raise ValueError
        except ValueError as exc:
            raise DeveloperError("invalid_input", "Invalid history cursor.") from exc
        items = [service.normalize_history(item) for item in reversed(result.history or [])]
        end = offset + pageSize
        return success(request, {"items": items[offset:end], "total": len(items),
            "nextCursor": str(end) if end < len(items) else None, "snapshotVersion": result.current_version})
