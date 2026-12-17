from __future__ import annotations

import hashlib
import hmac
import math
import os
import re
import secrets
import time
import uuid
from copy import deepcopy
from datetime import date, datetime, timezone
from typing import Any

from app.auth import DEFAULT_JWT_SECRET
from app.services.collection_form_store_v2 import get_collection_form_store_v2
from app.services.product_audit_service_v2 import record_product_audit_event_v2
from app.services.table_access_v2 import resolve_table_role
from app.services.table_store_provider_v2 import get_table_store_v2
from app.table_engine_v2 import Transaction


SUPPORTED_TYPES = {"text", "number", "date", "select", "boolean"}
MAX_FIELDS = 100
MAX_TITLE = 160
MAX_DESCRIPTION = 4000
MAX_FIELD_TEXT = 1000
MAX_VALUE_TEXT = 5000
IDEMPOTENCY_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{7,127}$")


class CollectionFormError(Exception):
    def __init__(self, code: str, message: str, *, status_code: int = 400, detail: dict[str, Any] | None = None):
        super().__init__(message)
        self.code = code
        self.status_code = status_code
        self.detail = detail or {}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime | None = None) -> str:
    return (value or _now()).isoformat(timespec="seconds").replace("+00:00", "Z")


def _secret() -> bytes:
    configured = (os.getenv("FORM_PUBLIC_TOKEN_SECRET") or "").strip()
    if configured:
        return configured.encode("utf-8")
    if (os.getenv("AITABLE_ENV") or "development").strip().lower() in {"production", "prod"}:
        raise RuntimeError("FORM_PUBLIC_TOKEN_SECRET must be configured in production")
    return (os.getenv("TABLE_V2_JWT_SECRET") or DEFAULT_JWT_SECRET).encode("utf-8")


def _digest(purpose: str, value: str) -> str:
    return hmac.new(_secret(), f"{purpose}:{value}".encode("utf-8"), hashlib.sha256).hexdigest()


def _token_for_id(token_id: str) -> str:
    signature = _digest("public_form", token_id)[:40]
    return f"frm_{token_id}.{signature}"


def _new_token() -> tuple[str, str, str]:
    token_id = secrets.token_urlsafe(24)
    token = _token_for_id(token_id)
    return token_id, token, hashlib.sha256(token.encode("utf-8")).hexdigest()


def _parse_token(token: str) -> str | None:
    if not token.startswith("frm_") or "." not in token:
        return None
    raw = token[4:]
    token_id, signature = raw.rsplit(".", 1)
    if not token_id or not hmac.compare_digest(signature, _digest("public_form", token_id)[:40]):
        return None
    return token_id


def _table_context(table_id: str) -> tuple[dict[str, Any], dict[str, Any], str]:
    store = get_table_store_v2()
    state = store.get_table_metadata(table_id)
    if state is None:
        raise CollectionFormError("table_not_found", "表格不存在", status_code=404)
    table = store.get_table(table_id)
    if table is None:
        raise CollectionFormError("table_not_found", "表格不存在", status_code=404)
    source = state.get("source") if isinstance(state.get("source"), dict) else {}
    return state, table, str(source.get("workspaceId") or "")


def _require_role(table_id: str, actor_user_id: str, allowed: set[str]) -> tuple[dict[str, Any], dict[str, Any], str, str]:
    state, table, workspace_id = _table_context(table_id)
    role = resolve_table_role(state, actor_user_id)
    if role not in allowed:
        raise CollectionFormError("permission_denied", "当前用户无权执行此表单操作", status_code=403)
    return state, table, workspace_id, str(role)


def _columns(table: dict[str, Any]) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    raw = table.get("columns") if isinstance(table.get("columns"), list) else []
    by_id = {str(item.get("id") or ""): item for item in raw if isinstance(item, dict) and item.get("id")}
    order = table.get("columnOrder") if isinstance(table.get("columnOrder"), list) else []
    ordered = [by_id[value] for value in order if value in by_id]
    ordered.extend(item for item in raw if isinstance(item, dict) and item not in ordered)
    return by_id, ordered


def _public_options(column: dict[str, Any]) -> list[dict[str, str]]:
    fmt = column.get("format") if isinstance(column.get("format"), dict) else {}
    raw = fmt.get("options", fmt.get("choices", []))
    if not isinstance(raw, list):
        return []
    result: list[dict[str, str]] = []
    for item in raw[:200]:
        if isinstance(item, dict):
            value = item.get("value", item.get("id", item.get("label")))
            label = item.get("label", value)
        else:
            value = label = item
        if value is None:
            continue
        result.append({"value": str(value)[:MAX_FIELD_TEXT], "label": str(label)[:MAX_FIELD_TEXT]})
    return result


def _normalize_draft(payload: dict[str, Any], table: dict[str, Any], *, existing: dict[str, Any] | None = None) -> dict[str, Any]:
    title = str(payload.get("title") or "").strip()
    if not title or len(title) > MAX_TITLE:
        raise CollectionFormError("invalid_form", f"标题必填且不能超过 {MAX_TITLE} 个字符", status_code=422)
    description = str(payload.get("description") or "").strip()
    success_message = str(payload.get("successMessage") or "提交成功").strip() or "提交成功"
    if len(description) > MAX_DESCRIPTION or len(success_message) > MAX_FIELD_TEXT:
        raise CollectionFormError("invalid_form", "表单说明或成功文案过长", status_code=422)

    identity_mode = str(payload.get("identityMode") or "anonymous")
    repeat_policy = str(payload.get("repeatPolicy") or "allow")
    if identity_mode not in {"anonymous", "declared_identity"} or repeat_policy not in {"allow", "employee_id_once"}:
        raise CollectionFormError("invalid_form", "身份或重复提交规则无效", status_code=422)

    by_id, ordered = _columns(table)
    raw_fields = payload.get("fields")
    if raw_fields is None:
        raw_fields = [
            {"columnId": item["id"], "required": bool(item.get("required"))}
            for item in ordered
            if item.get("type") in SUPPORTED_TYPES
            and not bool((item.get("format") or {}).get("hidden"))
        ]
    if not isinstance(raw_fields, list) or not raw_fields or len(raw_fields) > MAX_FIELDS:
        raise CollectionFormError("invalid_form", f"请选择 1 到 {MAX_FIELDS} 个字段", status_code=422)

    prior_ids = {str(item.get("columnId")): str(item.get("fieldId")) for item in (existing or {}).get("fields", [])}
    fields: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw in raw_fields:
        if not isinstance(raw, dict):
            raise CollectionFormError("invalid_form", "字段配置无效", status_code=422)
        column_id = str(raw.get("columnId") or "")
        if not column_id or column_id in seen or column_id not in by_id:
            raise CollectionFormError("invalid_form", "字段包含重复或不存在的列", status_code=422)
        seen.add(column_id)
        column = by_id[column_id]
        column_type = str(column.get("type") or "text")
        if column_type not in SUPPORTED_TYPES:
            raise CollectionFormError("unsupported_column", "公式列或不支持的列不能发布", status_code=422, detail={"columnId": column_id})
        label = str(raw.get("label") or column.get("title") or column.get("key") or column_id).strip()
        field_description = str(raw.get("description") or "").strip()
        if not label or len(label) > MAX_FIELD_TEXT or len(field_description) > MAX_FIELD_TEXT:
            raise CollectionFormError("invalid_form", "字段标题或说明无效", status_code=422)
        field = {
            "fieldId": prior_ids.get(column_id) or f"field_{secrets.token_urlsafe(9)}",
            "columnId": column_id,
            "label": label,
            "description": field_description,
            "required": bool(raw.get("required")),
            "columnType": column_type,
        }
        if column_type == "select":
            field["options"] = _public_options(column)
        fields.append(field)

    identity = payload.get("identity") if isinstance(payload.get("identity"), dict) else {}
    normalized_identity: dict[str, str] = {}
    for key in ("nameColumnId", "employeeIdColumnId"):
        column_id = str(identity.get(key) or "")
        if not column_id:
            continue
        column = by_id.get(column_id)
        if column is None or column_id not in seen or column.get("type") != "text":
            raise CollectionFormError("invalid_identity_mapping", "姓名、工号必须映射到已选择的文本列", status_code=422)
        normalized_identity[key] = column_id
    if identity_mode == "anonymous" and normalized_identity:
        raise CollectionFormError("invalid_identity_mapping", "匿名模式不能配置声明身份字段", status_code=422)
    if repeat_policy == "employee_id_once" and (identity_mode != "declared_identity" or not normalized_identity.get("employeeIdColumnId")):
        raise CollectionFormError("invalid_repeat_policy", "每个工号一次需要启用声明身份并配置工号列", status_code=422)
    return {
        "title": title,
        "description": description,
        "successMessage": success_message,
        "identityMode": identity_mode,
        "repeatPolicy": repeat_policy,
        "identity": normalized_identity,
        "fields": fields,
    }


def _current_publication(form: dict[str, Any]) -> dict[str, Any] | None:
    version_no = int(form.get("publishedVersion") or 0)
    if not version_no:
        return None
    version = get_collection_form_store_v2().get_version(form["formId"], version_no)
    if version is None:
        return None
    return {
        "version": version_no,
        "status": version.get("status"),
        "token": _token_for_id(version["tokenId"]) if version.get("status") == "active" else None,
        "publishedAt": version.get("publishedAt"),
    }


def _admin_form(form: dict[str, Any]) -> dict[str, Any]:
    value = deepcopy(form)
    value["submissionCount"] = get_collection_form_store_v2().count_accepted_submissions(form["formId"])
    value["publication"] = _current_publication(form)
    return value


def create_form_draft_v2(payload: dict[str, Any], *, actor_user_id: str) -> dict[str, Any]:
    table_id = str(payload.get("tableId") or "").strip()
    _, table, workspace_id, _ = _require_role(table_id, actor_user_id, {"owner", "editor"})
    draft = _normalize_draft(payload, table)
    now = _iso()
    form = {
        "formId": f"form_{uuid.uuid4().hex}",
        "workspaceId": workspace_id,
        "tableId": table_id,
        **draft,
        "status": "draft",
        "draftRevision": 1,
        "publishedVersion": 0,
        "createdBy": actor_user_id,
        "createdAt": now,
        "updatedAt": now,
    }
    get_collection_form_store_v2().create_form(form)
    record_product_audit_event_v2(action="form.draft.created", actor_user_id=actor_user_id, workspace_id=workspace_id, table_id=table_id, payload={"formId": form["formId"]})
    return _admin_form(form)


def list_forms_v2(table_id: str, *, actor_user_id: str) -> list[dict[str, Any]]:
    _require_role(table_id, actor_user_id, {"owner", "editor"})
    return [_admin_form(item) for item in get_collection_form_store_v2().list_forms(table_id)]


def _managed_form(form_id: str, actor_user_id: str, roles: set[str]) -> tuple[dict[str, Any], dict[str, Any], str, str]:
    form = get_collection_form_store_v2().get_form(form_id)
    if form is None:
        raise CollectionFormError("form_not_found", "表单不存在", status_code=404)
    _, table, workspace_id, role = _require_role(form["tableId"], actor_user_id, roles)
    return form, table, workspace_id, role


def get_form_v2(form_id: str, *, actor_user_id: str) -> dict[str, Any]:
    form, _, _, _ = _managed_form(form_id, actor_user_id, {"owner", "editor"})
    return _admin_form(form)


def update_form_draft_v2(form_id: str, payload: dict[str, Any], *, actor_user_id: str) -> dict[str, Any]:
    form, table, workspace_id, _ = _managed_form(form_id, actor_user_id, {"owner", "editor"})
    merged = {**form, **payload}
    draft = _normalize_draft(merged, table, existing=form)
    updated = {**form, **draft, "draftRevision": int(form.get("draftRevision") or 0) + 1, "updatedAt": _iso()}
    get_collection_form_store_v2().save_form(updated)
    record_product_audit_event_v2(action="form.draft.updated", actor_user_id=actor_user_id, workspace_id=workspace_id, table_id=form["tableId"], payload={"formId": form_id, "draftRevision": updated["draftRevision"]})
    return _admin_form(updated)


def _validate_publish_schema(form: dict[str, Any], table: dict[str, Any]) -> None:
    by_id, _ = _columns(table)
    for field in form["fields"]:
        column = by_id.get(field["columnId"])
        if column is None or column.get("type") != field["columnType"] or column.get("type") not in SUPPORTED_TYPES:
            raise CollectionFormError("form_schema_stale", "表格字段已删除或类型已改变，请更新草稿后再发布", status_code=409)


def publish_form_v2(form_id: str, *, actor_user_id: str) -> dict[str, Any]:
    form, table, workspace_id, _ = _managed_form(form_id, actor_user_id, {"owner"})
    _validate_publish_schema(form, table)
    version_no = int(form.get("publishedVersion") or 0) + 1
    token_id, _, token_hash = _new_token()
    now = _iso()
    version = {
        "formId": form_id,
        "version": version_no,
        "tokenId": token_id,
        "tokenHash": token_hash,
        "status": "active",
        "publishedAt": now,
        "schema": {
            key: deepcopy(form[key])
            for key in ("title", "description", "successMessage", "identityMode", "repeatPolicy", "identity", "fields")
        },
    }
    updated = {**form, "status": "published", "publishedVersion": version_no, "updatedAt": now}
    get_collection_form_store_v2().publish(updated, version)
    record_product_audit_event_v2(action="form.published", actor_user_id=actor_user_id, workspace_id=workspace_id, table_id=form["tableId"], payload={"formId": form_id, "formVersion": version_no})
    return _admin_form(updated)


def close_form_v2(form_id: str, *, actor_user_id: str) -> dict[str, Any]:
    form, _, workspace_id, _ = _managed_form(form_id, actor_user_id, {"owner"})
    updated = {**form, "status": "closed", "updatedAt": _iso()}
    get_collection_form_store_v2().close(updated)
    record_product_audit_event_v2(action="form.closed", actor_user_id=actor_user_id, workspace_id=workspace_id, table_id=form["tableId"], payload={"formId": form_id, "formVersion": int(form.get("publishedVersion") or 0)})
    return _admin_form(updated)


def _lookup_public_version(token: str, *, require_active: bool) -> dict[str, Any]:
    token_id = _parse_token(token)
    if token_id is None:
        raise CollectionFormError("form_not_found", "表单链接无效", status_code=404)
    version = get_collection_form_store_v2().get_version_by_token_id(token_id)
    if version is None or not hmac.compare_digest(str(version.get("tokenHash") or ""), hashlib.sha256(token.encode("utf-8")).hexdigest()):
        raise CollectionFormError("form_not_found", "表单链接无效", status_code=404)
    if require_active and version.get("status") != "active":
        raise CollectionFormError("form_gone", "此表单链接已失效或已关闭", status_code=410)
    return version


def _resolve_public_version(token: str) -> dict[str, Any]:
    return _lookup_public_version(token, require_active=True)


def _public_schema(version: dict[str, Any]) -> dict[str, Any]:
    schema = version["schema"]
    fields = []
    for field in schema["fields"]:
        public = {key: deepcopy(field.get(key)) for key in ("fieldId", "label", "description", "required", "columnType")}
        public["controlType"] = field["columnType"]
        if field["columnType"] == "select":
            public["options"] = deepcopy(field.get("options") or [])
        fields.append(public)
    return {
        "title": schema["title"],
        "description": schema["description"],
        "successMessage": schema["successMessage"],
        "version": version["version"],
        "fields": fields,
        "identityMode": schema["identityMode"],
        "repeatPolicy": schema["repeatPolicy"],
    }


def get_public_form_v2(token: str) -> dict[str, Any]:
    return _public_schema(_resolve_public_version(token))


def _normalize_submission_values(version: dict[str, Any], raw_values: Any) -> tuple[dict[str, Any], str | None]:
    if not isinstance(raw_values, dict):
        raise CollectionFormError("invalid_submission", "values 必须是对象", status_code=422)
    fields = {field["fieldId"]: field for field in version["schema"]["fields"]}
    extras = sorted(set(raw_values) - set(fields))
    if extras:
        raise CollectionFormError("unknown_fields", "提交包含表单未授权的字段", status_code=422)
    normalized: dict[str, Any] = {}
    employee_column = version["schema"].get("identity", {}).get("employeeIdColumnId")
    employee_value: str | None = None
    for field_id, field in fields.items():
        value = raw_values.get(field_id)
        empty = value is None or (isinstance(value, str) and not value.strip())
        if empty:
            if field.get("required"):
                raise CollectionFormError("required_field_missing", f"{field['label']} 为必填项", status_code=422, detail={"fieldId": field_id})
            continue
        column_type = field["columnType"]
        if column_type == "text":
            if not isinstance(value, str) or len(value) > MAX_VALUE_TEXT:
                raise CollectionFormError("invalid_field_value", f"{field['label']} 必须是有效文本", status_code=422)
            value = value.strip()
        elif column_type == "number":
            if isinstance(value, bool):
                raise CollectionFormError("invalid_field_value", f"{field['label']} 必须是数字", status_code=422)
            try:
                value = float(value) if isinstance(value, str) and any(ch in value.lower() for ch in (".", "e")) else int(value)
            except (TypeError, ValueError):
                raise CollectionFormError("invalid_field_value", f"{field['label']} 必须是数字", status_code=422) from None
            if isinstance(value, float) and not math.isfinite(value):
                raise CollectionFormError("invalid_field_value", f"{field['label']} 必须是有限数字", status_code=422)
        elif column_type == "date":
            if not isinstance(value, str):
                raise CollectionFormError("invalid_field_value", f"{field['label']} 必须是日期", status_code=422)
            try:
                value = date.fromisoformat(value.strip()).isoformat()
            except ValueError:
                raise CollectionFormError("invalid_field_value", f"{field['label']} 必须是 YYYY-MM-DD 日期", status_code=422) from None
        elif column_type == "boolean":
            if not isinstance(value, bool):
                raise CollectionFormError("invalid_field_value", f"{field['label']} 必须是布尔值", status_code=422)
        elif column_type == "select":
            allowed = {option["value"] for option in field.get("options", [])}
            if not isinstance(value, str) or (allowed and value not in allowed):
                raise CollectionFormError("invalid_field_value", f"{field['label']} 不是允许的选项", status_code=422)
        normalized[field["columnId"]] = value
        if field["columnId"] == employee_column:
            employee_value = str(value)
    if version["schema"]["repeatPolicy"] == "employee_id_once" and not (employee_value or "").strip():
        raise CollectionFormError("required_field_missing", "工号为必填项", status_code=422)
    return normalized, employee_value


def _audit_rejection(version: dict[str, Any], code: str) -> None:
    form = get_collection_form_store_v2().get_form(version["formId"])
    if form:
        record_product_audit_event_v2(action="form.submission.rejected", actor_user_id="public_form", workspace_id=form.get("workspaceId"), table_id=form.get("tableId"), payload={"formId": version["formId"], "formVersion": version["version"], "reason": code})


def _submission_response(submission: dict[str, Any], version: dict[str, Any], *, replay: bool) -> dict[str, Any]:
    return {
        "submissionId": submission["submissionId"],
        "submittedAt": submission.get("submittedAt"),
        "successMessage": version["schema"]["successMessage"],
        "idempotentReplay": replay,
    }


def _rate_limit_value(name: str, default: int) -> int:
    try:
        return max(1, int(os.getenv(name, str(default))))
    except ValueError:
        return default


def _consume_submission_rate(version: dict[str, Any], *, client_address: str, user_agent: str) -> tuple[str, int, int]:
    fingerprint_hash = _digest("client_fingerprint", f"{client_address}|{user_agent[:512]}")
    token_limit = _rate_limit_value("FORM_PUBLIC_TOKEN_RATE_PER_MINUTE", 60)
    fingerprint_limit = _rate_limit_value("FORM_PUBLIC_FINGERPRINT_RATE_PER_MINUTE", 10)
    allowed = get_collection_form_store_v2().check_rate_limit(
        token_id=version["tokenId"],
        fingerprint_hash=fingerprint_hash,
        now_epoch=int(time.time()),
        token_limit=token_limit,
        fingerprint_limit=fingerprint_limit,
    )
    if not allowed:
        _audit_rejection(version, "rate_limited")
        raise CollectionFormError("rate_limited", "提交过于频繁，请稍后再试", status_code=429)
    return fingerprint_hash, token_limit, fingerprint_limit


def submit_public_form_v2(token: str, payload: dict[str, Any], *, client_address: str, user_agent: str) -> dict[str, Any]:
    version = _lookup_public_version(token, require_active=False)
    idempotency_key = str(payload.get("idempotencyKey") or "").strip()
    if not IDEMPOTENCY_RE.fullmatch(idempotency_key):
        if version.get("status") == "active":
            _consume_submission_rate(version, client_address=client_address, user_agent=user_agent)
        _audit_rejection(version, "invalid_idempotency_key")
        raise CollectionFormError("invalid_idempotency_key", "幂等键无效", status_code=422)
    existing = get_collection_form_store_v2().get_submission(version["formId"], idempotency_key)
    if existing and existing.get("status") == "accepted":
        return _submission_response(existing, version, replay=True)
    if version.get("status") != "active":
        raise CollectionFormError("form_gone", "此表单链接已失效或已关闭", status_code=410)
    fingerprint_hash, token_limit, fingerprint_limit = _consume_submission_rate(
        version,
        client_address=client_address,
        user_agent=user_agent,
    )
    try:
        values_by_column, employee_value = _normalize_submission_values(version, payload.get("values"))
    except CollectionFormError as exc:
        _audit_rejection(version, exc.code)
        raise
    form = get_collection_form_store_v2().get_form(version["formId"])
    if form is None:
        raise CollectionFormError("form_gone", "此表单已不存在", status_code=410)
    _, table, _ = _table_context(form["tableId"])
    by_id, _ = _columns(table)
    cells: dict[str, Any] = {}
    for field in version["schema"]["fields"]:
        current = by_id.get(field["columnId"])
        if current is None or current.get("type") != field["columnType"]:
            _audit_rejection(version, "form_schema_stale")
            raise CollectionFormError("form_schema_stale", "表单字段已变更，请联系管理员重新发布", status_code=409)
        if field["columnId"] in values_by_column:
            cells[str(current.get("key") or "")] = values_by_column[field["columnId"]]

    employee_hash = None
    if version["schema"]["repeatPolicy"] == "employee_id_once":
        employee_hash = _digest("employee_id", f"{version['formId']}:{(employee_value or '').strip().casefold()}")
    submission_id = f"sub_{uuid.uuid4().hex}"
    now = _iso()
    submission = {
        "submissionId": submission_id,
        "formId": version["formId"],
        "formVersion": version["version"],
        "idempotencyKey": idempotency_key,
        "status": "pending",
        "createdAt": now,
        "submittedAt": None,
        "channel": "wechat" if "micromessenger" in user_agent.casefold() else "browser",
    }
    begun = get_collection_form_store_v2().begin_submission(
        version=version,
        submission=submission,
        employee_id_hash=employee_hash,
        fingerprint_hash=fingerprint_hash,
        now_epoch=int(time.time()),
        token_limit=token_limit,
        fingerprint_limit=fingerprint_limit,
        rate_already_counted=True,
    )
    outcome = begun["outcome"]
    if outcome == "existing":
        existing = begun["submission"]
        if existing.get("status") == "accepted":
            return _submission_response(existing, version, replay=True)
        submission = existing
    elif outcome == "duplicate_employee":
        _audit_rejection(version, "employee_already_submitted")
        raise CollectionFormError("employee_already_submitted", "该工号已经提交过此表单", status_code=409)
    elif outcome == "rate_limited":
        _audit_rejection(version, "rate_limited")
        raise CollectionFormError("rate_limited", "提交过于频繁，请稍后再试", status_code=429)
    elif outcome == "gone":
        raise CollectionFormError("form_gone", "此表单链接已失效或已关闭", status_code=410)

    row_id = "row_form_" + hashlib.sha256(submission["submissionId"].encode()).hexdigest()[:24]
    tx_id = "tx_form_" + hashlib.sha256(submission["submissionId"].encode()).hexdigest()[:24]
    store = get_table_store_v2()
    last_error: dict[str, Any] = {}
    for _ in range(8):
        current = store.get_table(form["tableId"])
        if current is None:
            last_error = {"type": "error", "message": "table missing"}
            break
        tx = Transaction.from_dict({
            "id": tx_id,
            "base_version": int(current.get("version") or 1),
            "ops": [{"op": "add_row", "row_id": row_id, "cells": cells}],
            "meta": {
                "source": "form_submission",
                "form_id": version["formId"],
                "form_version": version["version"],
                "submission_id": submission["submissionId"],
                "actor_type": "public_form",
            },
        })
        result = store.apply_transaction(form["tableId"], tx)
        if result.ok:
            accepted = {**submission, "status": "accepted", "submittedAt": _iso()}
            get_collection_form_store_v2().finish_submission(accepted)
            record_product_audit_event_v2(action="form.submission.accepted", actor_user_id="public_form", workspace_id=form.get("workspaceId"), table_id=form["tableId"], payload={"formId": version["formId"], "formVersion": version["version"], "submissionId": submission["submissionId"], "channel": submission["channel"]})
            return _submission_response(accepted, version, replay=outcome == "existing")
        last_error = result.error or {}
        if last_error.get("type") != "conflict":
            break
    rejected = {**submission, "status": "rejected", "rejectedAt": _iso(), "reason": "append_failed"}
    get_collection_form_store_v2().finish_submission(rejected)
    _audit_rejection(version, "append_failed")
    raise CollectionFormError("submission_failed", "提交未能写入，请使用原页面重试", status_code=503, detail={"reason": last_error.get("reason")})
