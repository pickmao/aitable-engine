"""Process-local, bounded queue for personal data imports."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import PurePath
from threading import Lock
from uuid import uuid4
import os

from fastapi import HTTPException

from app.api.capability_context import capability_context_for_user
from app.gateway.errors import CapabilityAccessDenied
from app.gateway.policy import ScopePolicy
from app.runtime_config import TRUE_VALUES, get_deployment_mode, is_production
from app.services.collaboration_service_v2 import resolve_workspace_role_v2
from app.services.collaboration_store_v2 import get_collaboration_store_v2
from app.services.table_access_v2 import build_table_acl
from app.services.table_store_provider_v2 import get_table_store_v2
from app.services.workspace_service_v2 import get_workspace_store_v2

_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="xlsx")
_lock = Lock()
_jobs = {}
_ACTIVE = {"queued", "running"}
MAX_BYTES = 32 * 1024**2


def enabled(user, workspace):
    flag = os.getenv("AITABLE_LARGE_IMPORTS_ENABLED", "").strip().lower()
    mode = get_deployment_mode()
    active = flag in TRUE_VALUES if flag else mode == "single_user" and not is_production()
    if not active or mode == "developer" or not user.user_id or user.user_id == "anonymous":
        return False
    if user.auth_kind == "guest" or (mode == "saas" and user.auth_kind != "saas"):
        return False
    try:
        ScopePolicy().authorize(capability_context_for_user(user, workspace_id=workspace), "table:create")
    except CapabilityAccessDenied:
        return False
    context = get_workspace_store_v2().get_workspace(workspace)
    return bool(context and context.get("ownerUserId") == user.user_id
                and resolve_workspace_role_v2(workspace, user.user_id) == "owner"
                and get_collaboration_store_v2().count_active_members(workspace) == 1)


def _update(job, **fields):
    with _lock:
        _jobs[job]["result"].update(fields)


def _run(job, user, workspace, content, name):
    _update(job, status="running")
    try:
        from app.services.large_import_parser import UnsupportedData, parse_table
    except ImportError:
        _update(job, status="failed", message="大表解析服务不可用")
        return
    try:
        table = parse_table(content, name, lambda rows: _update(job, rows=rows))
    except UnsupportedData as error:
        _update(job, status="failed", message=str(error))
        return
    except Exception:
        _update(job, status="failed", message="无法读取纯数据 XLSX，请检查文件格式")
        return
    try:
        if not enabled(user, workspace):
            _update(job, status="failed", message="权限已变化，请使用普通导入")
            return
        store = get_table_store_v2()
        table_id = store.gen_table_id()
        source = {"workspaceId": workspace, "acl": build_table_acl(user.user_id, None)}
        store.create_batch([dict(table_id=table_id, owner_key=user.user_id, table=table, source=source)])
    except Exception:
        _update(job, status="failed", message="大表保存失败")
        return
    _update(job, status="completed", tableId=table_id, rows=len(table["rows"]))


def submit(user, workspace, file):
    if not enabled(user, workspace):
        raise HTTPException(403, "仅个人工作空间所有者可使用大表导入")
    path = PurePath(file.filename or "")
    if path.suffix.lower() != ".xlsx":
        raise HTTPException(422, "仅支持 XLSX 文件")
    name = path.stem.strip()[:120] or "Excel"
    job = uuid4().hex
    with _lock:
        active = [item for item in _jobs.values() if item["result"]["status"] in _ACTIVE]
        if len(active) >= 4 or any(item["actor"] == user.user_id for item in active):
            raise HTTPException(429, "导入队列已满或当前账号已有导入任务")
        while len(_jobs) >= 256:
            del _jobs[next(key for key, item in _jobs.items() if item["result"]["status"] not in _ACTIVE)]
        _jobs[job] = dict(actor=user.user_id, result=dict(status="queued", name=name, rows=0))
    try:
        content = file.file.read(MAX_BYTES + 1)
        if len(content) > MAX_BYTES:
            raise HTTPException(413, "文件超过 32 MB")
        _pool.submit(_run, job, user, workspace, content, name)
    except Exception:
        with _lock:
            del _jobs[job]
        raise
    return {"jobId": job}


def status(user, job):
    with _lock:
        item = _jobs.get(job)
        if not item or item["actor"] != user.user_id or user.auth_kind == "guest":
            raise HTTPException(404, "未找到导入任务")
        return item["result"].copy()
