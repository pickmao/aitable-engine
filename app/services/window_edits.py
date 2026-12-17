"""Single-cell ChangeSets for paged readers. The row hint is never accepted as transaction metadata."""
import hashlib
import json
import os
from threading import Lock

from fastapi import HTTPException

from app.runtime_config import TRUE_VALUES, get_deployment_mode, is_production
from app.services.change_set_service_v2 import create_change_set_v2, review_change_set_v2
from app.services.change_set_store_v2 import get_change_set_store_v2
from app.services.collaboration_service_v2 import validate_change_set_edit_lease_v2
from app.services.table_access_v2 import require_table_write_access
from app.services.table_store_provider_v2 import get_table_store_v2

_locks = [Lock() for _ in range(64)]


def enabled(store):
    flag = os.getenv("AITABLE_WINDOW_EDITS_ENABLED", "").strip().lower()
    active = flag in TRUE_VALUES if flag else get_deployment_mode() == "single_user" and not is_production()
    return active and all(callable(getattr(store, key, None)) for key in ("read_row_slice", "apply_row_slice"))


def _authorize(table_id, actor):
    store = get_table_store_v2()
    if not enabled(store):
        raise HTTPException(404, "分页编辑未启用")
    state = store.get_table_metadata(table_id)
    if not state:
        raise HTTPException(404, "表格不存在")
    if require_table_write_access(state, actor):
        raise HTTPException(403, "没有该表的写入权限")
    if (state.get("source") or {}).get("templateMapping"):
        raise HTTPException(409, "请通过模板工作台编辑此表")
    return store, state


def _checked(result):
    if not result.ok:
        error = result.error or {}
        status = 409 if error.get("type") in {"change_set_id_reused", "conflict", "precondition_failed"} else 422
        raise HTTPException(error.get("statusCode") or status, result.content)
    return result.extra["changeSet"]


def propose(table_id, actor, body):
    store, state = _authorize(table_id, actor)
    index, version = body.rowIndex, body.baseVersion
    if state["version"] != version:
        raise HTTPException(409, "数据已变化，请刷新后重试")
    meta = {"source": "human", "request_id": body.requestId, "rowIndex": index}
    if body.editLease:
        meta["editLease"] = body.editLease.model_dump()
    lease_error = validate_change_set_edit_lease_v2(state, actor, meta)
    if lease_error:
        raise HTTPException(409, lease_error["message"])
    page = store.read_row_slice(table_id, index, 1)
    if (not page or page["version"] != version or index >= page["rowCount"]
            or not page["rows"] or page["rows"][0]["id"] != body.rowId):
        raise HTTPException(409, "行或版本已变化，请刷新")
    page["rowIndex"] = index
    key = json.dumps([actor, table_id, body.requestId]).encode()
    digest = hashlib.sha256(key).hexdigest()
    change_id = "window_" + digest
    operation = {"op": "update_cell", "target": {"by": "id", "value": body.rowId},
                 "column_key": body.columnKey, "value": body.value}
    with _locks[hash(change_id) % len(_locks)]:
        result = create_change_set_v2(
            table_id=table_id, actor_user_id=actor, window_page=page, ops=[operation],
            change_set_id=change_id, tx_id="window_tx_" + digest, change_type="window_edit",
            approval_mode="manual", base_version=version, preconditions={"expectedVersion": version}, meta=meta,
        )
        change = _checked(result)
    cells = [item for item in change["preview"]["changes"] if item["type"] == "cell"]
    if len(cells) != 1:
        raise HTTPException(422, "单元格值没有变化")
    return {"changeSetId": change_id, "baseVersion": version,
            "before": cells[0]["beforeRaw"], "after": cells[0]["afterRaw"]}


def confirm(table_id, actor, change_id, version):
    _authorize(table_id, actor)
    with _locks[hash(change_id) % len(_locks)]:
        change = get_change_set_store_v2().get(change_id)
        if (not change or change["tableId"] != table_id or change["createdBy"]["id"] != actor
                or "windowIndex" not in change):
            raise HTTPException(404, "没有对应的分页修改提案")
        if change["baseVersion"] != version:
            raise HTTPException(409, "提案版本不匹配")
        if change["status"] != "committed":
            if change["status"] not in {"awaiting_approval", "approved"}:
                raise HTTPException(409, "该提案不可提交，请刷新重试")
            change = _checked(review_change_set_v2(
                change_id, actor_user_id=actor, action="approve", commit_after_approval=True,
            ))
        return {"version": change["currentVersion"]}
