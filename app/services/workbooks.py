"""Workbook catalog. Only the template operations load an Excel adapter."""
from __future__ import annotations

import hashlib
import os
from typing import Protocol

from fastapi import HTTPException

from app.capabilities.results import TableCommandResultV2
from app.services.table_access_v2 import resolve_table_role
from app.services.table_store_provider_v2 import get_table_store_v2


class WorkbookAdapter(Protocol):
    def publish_template(self, store, plan, content: bytes, actor_user_id: str, workspace_id: str) -> TableCommandResultV2: ...
    def formula_fields(self, table: dict, info: dict) -> dict[str, set[str]]: ...
    def inspect_changes(self, entries: list[dict]) -> dict: ...
    def render_template(self, content: bytes, entries: list[dict]) -> bytes: ...


_override: WorkbookAdapter | None = None


def configure_adapter(adapter: WorkbookAdapter | None) -> None:
    """At application startup, install a replacement, or None to restore the XLSX adapter."""
    global _override
    _override = adapter


def _adapter() -> WorkbookAdapter:
    _require_enabled()
    if _override is not None:
        return _override
    from app.services import workbook_xlsx
    return workbook_xlsx


def enabled(workspace_id=None):
    allowed = {item.strip() for item in os.getenv("AITABLE_WORKBOOK_WORKSPACES", "").split(",") if item.strip()}
    if workspace_id is not None and allowed and workspace_id not in allowed:
        return False
    return os.getenv("AITABLE_WORKBOOKS_ENABLED", "1").strip().lower() not in {"0", "false", "off", "no"}


def _require_enabled(workspace_id=None):
    if not enabled(workspace_id):
        raise HTTPException(404, "工作簿模块未启用")


def publish_template(plan, content, actor_user_id, workspace_id):
    _require_enabled(workspace_id)
    return _adapter().publish_template(get_table_store_v2(), plan, content, actor_user_id, workspace_id)


def formula_fields(table, info):
    return _adapter().formula_fields(table, info)


def _meta(state):
    return (state.get("source") or {}).get("workbook") or {}


def workbook_for_table(table_id, actor_user_id):
    if not enabled():
        return None
    state = get_table_store_v2().get_table_metadata(table_id)
    if state and _meta(state) and enabled(state["source"].get("workspaceId")) and resolve_table_role(state, actor_user_id):
        return _meta(state)["id"]
    return None


def _catalog(workspace_id):
    offset = 0
    while True:
        page = get_table_store_v2().list_table_metadata(workspace_id=workspace_id, limit=500, offset=offset)
        yield from page
        if len(page) < 500:
            break
        offset += len(page)


def _describe(rows):
    rows.sort(key=lambda r: _meta(r).get("index", 0))
    anchor = rows[0]
    meta = _meta(anchor)
    title = anchor.get("name") or anchor["tableId"]
    return {
        "workbookId": meta.get("id", "legacy_" + anchor["tableId"]),
        "name": meta.get("name", title), "version": meta.get("version", 1),
        "workspaceId": anchor["source"]["workspaceId"], "legacy": not meta,
        "sheets": [{"tableId": r["tableId"], "sheetName": _meta(r).get("sheetName", title),
                    "version": r["version"]} for r in rows],
    }


def list_workbooks(workspace_id, actor_user_id):
    _require_enabled(workspace_id)
    if not workspace_id:
        raise HTTPException(400, "请选择工作空间")
    groups = {}
    for row in _catalog(workspace_id):
        if row["source"].get("workspaceId") == workspace_id and resolve_table_role(row, actor_user_id):
            key = _meta(row).get("id", "legacy_" + row["tableId"])
            groups.setdefault(key, []).append(row)
    return [_describe(rows) for rows in groups.values()]


def _members(workbook_id, actor, *, action="read"):
    _require_enabled()
    store = get_table_store_v2()
    legacy = workbook_id.startswith("legacy_")
    anchor_id = workbook_id[7:] if legacy else workbook_id.partition(".")[2]
    anchor = store.get_table_metadata(anchor_id) if anchor_id else None
    if not anchor or _meta(anchor).get("id", "legacy_" + anchor_id) != workbook_id:
        raise HTTPException(404, "工作簿不存在")
    workspace = anchor["source"].get("workspaceId")
    _require_enabled(workspace)
    if not workspace:
        raise HTTPException(404, "工作簿不存在")
    rows = []
    for table_id in _meta(anchor).get("tableIds", [anchor_id]):
        state = anchor if table_id == anchor_id else store.get_table_metadata(table_id)
        if not state or state["source"].get("workspaceId") != workspace or _meta(state).get("id") != _meta(anchor).get("id"):
            if action == "read":
                continue
            raise HTTPException(409, "工作簿成员已变化，无法回写")
        role = resolve_table_role(state, actor)
        if action == "read" and not role:
            continue
        if action == "rename" and role != "owner" or action == "export" and role not in ("owner", "editor"):
            raise HTTPException(403, "缺少工作簿中全部工作表的操作权限")
        if legacy:
            state["name"] = (store.get_table(table_id) or {}).get("meta", {}).get("name")
        rows.append(state)
    if not rows:
        raise HTTPException(404, "工作簿不存在")
    return rows


def get_workbook(workbook_id, actor_user_id):
    return _describe(_members(workbook_id, actor_user_id))


def rename(workbook_id, actor, name):
    rows = _members(workbook_id, actor, action="rename")
    anchor = rows[0]
    meta = _meta(anchor)
    if not meta or not name.strip():
        raise HTTPException(422, "仅支持修改模板工作簿名称，名称不能为空")
    source = anchor["source"]
    updated = dict(source, workbook=dict(meta, name=name.strip(), version=meta["version"] + 1))
    if not get_table_store_v2().replace_source(anchor["tableId"], source, updated):
        raise HTTPException(409, "工作簿已变化，请刷新")
    anchor["source"] = updated
    return _describe(rows)


def _entries(workbook_id, actor, action):
    rows = _members(workbook_id, actor, action=action)
    if not _meta(rows[0]) or len(rows) != len(_meta(rows[0])["tableIds"]):
        raise HTTPException(403, "需要完整模板及全部工作表权限")
    entries = []
    store = get_table_store_v2()
    for row in rows:
        state = store.get_state(row["tableId"])
        if not state or state["source"] != row["source"] or state["version"] != row["version"]:
            raise HTTPException(409, "数据已变化，请刷新重试")
        entries.append(dict(tableId=row["tableId"], sheetName=_meta(row)["sheetName"],
                            mapping=state["source"]["templateMapping"], version=row["version"],
                            initialTable=state["initialTable"], table=state["table"]))
    return entries


def compatibility(workbook_id, actor_user_id):
    entries = _entries(workbook_id, actor_user_id, "read")
    report = _adapter().inspect_changes(entries)
    for sheet, entry in zip(report["sheets"], entries):
        mapping = entry["mapping"]
        sheet.update(version=entry["version"], dataRange=mapping["dataRange"],
                     rowIds=mapping["rowIds"], columnIds=mapping["columnIds"])
    return report


def export_template(workbook_id, actor, content):
    entries = _entries(workbook_id, actor, "export")
    if entries[0]["mapping"]["sha256"] != hashlib.sha256(content).hexdigest():
        raise HTTPException(409, "文件指纹不匹配，请选择导入时的原始文件")
    try:
        result = _adapter().render_template(content, entries)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    rows = _members(workbook_id, actor, action="export")
    if [(r["tableId"], r["version"]) for r in rows] != [(e["tableId"], e["version"]) for e in entries]:
        raise HTTPException(409, "导出过程中数据已变化，请重试")
    return result
