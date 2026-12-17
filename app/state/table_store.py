"""
app.state.table_store — 表格状态存储(内存 + TableState + TTL)

...
为每张表分配 tableId(t_ + uuid8),支持 CRUD,按文档存储 TableState.
惰性 TTL 清理:读写时移除已过期的表.后续可平滑迁移至 Redis / DB.
"""
from __future__ import annotations
import uuid
from copy import deepcopy
from datetime import datetime, timezone
from typing import Any

# 默认 24 小时过期,可配置
TTL_SECONDS = 24 * 3600
# table_id -> TableState (dict)
_store: dict[str, dict[str, Any]] = {}
# 每个历史条目最大数量
MAX_HISTORY = 50


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _is_expired(state: dict[str, Any]) -> bool:
    updated = state.get("updatedAt") or state.get("createdAt") or ""
    if not updated:
        return True
    try:
        # ISO 格式带 Z
        dt = datetime.fromisoformat(updated.replace("Z", "+00:00"))
        age = (datetime.now(timezone.utc) - dt).total_seconds()
        return age > TTL_SECONDS
    except Exception:
        return True


def _cleanup_expired() -> None:
    to_del = [tid for tid, state in _store.items() if _is_expired(state)]
    for tid in to_del:
        _store.pop(tid, None)


def gen_table_id() -> str:
    return "t_" + uuid.uuid4().hex[:8]


def save_table(
    table_id: str,
    table: dict[str, Any],
    *,
    owner_key: str | None = None,
    source: dict[str, Any] | None = None,
    applied_ops: list[dict[str, Any]] | None = None,
) -> None:
    """
    保存或更新表格。

    版本语义(P1-02 修复):
    - table.version 是唯一业务版本，由 Engine 推进
    - state["version"] 是冗余镜像,从 table.version 同步
    """
    _cleanup_expired()
    now = _now_iso()
    # 从 table 中获取版本(唯一业务版本)
    table_version = table.get("version", 1)

    if table_id in _store:
        state = _store[table_id]
        state.setdefault("history", [])  # 兼容旧 state
        state["updatedAt"] = now
        state["table"] = deepcopy(table)
        state["version"] = table_version  # 从 table.version 同步,不再独立自增
        if owner_key is not None:
            state["ownerKey"] = owner_key
        if source is not None:
            state["source"] = source
        # 写入历史记录
        if applied_ops:
            history_entry = {
                "version": table_version,
                "timestamp": now,
                "ops": applied_ops,
            }
            state["history"].append(history_entry)
            # 限制历史长度,避免内存无限增长
            if len(state["history"]) > MAX_HISTORY:
                state["history"] = state["history"][-MAX_HISTORY:]
    else:
        _store[table_id] = {
            "tableId": table_id,
            "createdAt": now,
            "updatedAt": now,
            "ownerKey": owner_key or "",
            "source": source or {},
            "table": deepcopy(table),
            "version": table_version,  # 使用 table.version
            "history": [],
        }
        # 新建表格时也写入历史
        if applied_ops:
            state = _store[table_id]
            history_entry = {
                "version": table_version,
                "timestamp": now,
                "ops": applied_ops,
            }
            state["history"].append(history_entry)


def get_table(table_id: str) -> dict[str, Any] | None:
    """返回表格 JSON(仅 table 字段),不存在或已过期返回 None. """
    _cleanup_expired()
    state = _store.get(table_id)
    if state is None or _is_expired(state):
        if table_id in _store:
            _store.pop(table_id, None)
        return None
    return deepcopy(state.get("table"))


def get_table_state(table_id: str) -> dict[str, Any] | None:
    """返回完整 TableState(含 createdAt、updatedAt、version 等),供需要元数据时使用. """
    _cleanup_expired()
    state = _store.get(table_id)
    if state is None or _is_expired(state):
        if table_id in _store:
            _store.pop(table_id, None)
        return None
    return deepcopy(state)


def get_table_history(table_id: str) -> list[dict[str, Any]]:
    """返回表格的操作历史列表(按版本升序),不存在返回空列表. """
    _cleanup_expired()
    state = _store.get(table_id)
    if state is None or _is_expired(state):
        if table_id in _store:
            _store.pop(table_id, None)
        return []
    return deepcopy(state.get("history", []))


def delete_table(table_id: str) -> bool:
    _cleanup_expired()
    return _store.pop(table_id, None) is not None


def list_table_ids() -> list[str]:
    _cleanup_expired()
    return list(_store.keys())
