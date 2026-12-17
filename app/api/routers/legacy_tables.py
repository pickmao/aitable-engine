from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.expr import evaluate_table
from app.runtime_config import require_legacy_api_enabled
from app.services.table_command_service import execute_table_transaction
from app.state.table_store import delete_table, get_table, list_table_ids


class DirectTxRequest(BaseModel):
    ops: list[dict]
    baseVersion: int | None = None

router = APIRouter(dependencies=[Depends(require_legacy_api_enabled)])

@router.get("/api/table/{table_id}", summary="Get Table")
async def api_get_table(table_id: str):
    table = get_table(table_id)
    if table is None:
        return {"code": 1, "message": "表格不存在或已过期", "data": None}

    return {
        "code": 0,
        "message": "ok",
        "data": {"table": evaluate_table(table)},
    }


@router.get("/api/tables", summary="List Tables")
async def api_list_tables():
    table_ids = list_table_ids()
    return {
        "code": 0,
        "message": "ok",
        "data": {"tableIds": table_ids, "count": len(table_ids)},
    }


@router.delete("/api/table/{table_id}", summary="Delete Table")
async def api_delete_table(table_id: str):
    ok = delete_table(table_id)
    if not ok:
        return {"code": 1, "message": "表格不存在或已过期", "data": None}
    return {"code": 0, "message": "success", "data": {"tableId": table_id}}


@router.post("/api/table/{table_id}/tx", summary="Apply Transaction")
async def api_apply_table_tx(table_id: str, req: DirectTxRequest):
    if not table_id:
        return {"code": 1, "message": "table_id 不能为空", "data": None}

    if req.ops is None:
        return {"code": 1, "message": "ops 不能为空", "data": None}

    result = execute_table_transaction(
        table_id=table_id,
        ops=req.ops,
        base_version=req.baseVersion,
    )

    response = result.to_api_response()
    if result.ok:
        return {"code": 0, "message": "success", "data": response}
    if result.type == "error":
        return {"code": 1, "message": result.message, "data": response}
    return {"code": 0, "message": "success", "data": response}
