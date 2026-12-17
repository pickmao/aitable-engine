from __future__ import annotations

import os
import re
import secrets
import uuid
from hashlib import sha256
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import HTTPException

from app.auth import create_access_token, decode_access_token
from app.saas.email_delivery import EmailDeliveryError, get_verification_email_sender
from app.saas.passwords import hash_password, verify_password
from app.saas.store import DuplicateEmailError, get_saas_store
from app.services.table_store_provider_v2 import get_table_store_v2
from app.services.workspace_service_v2 import (
    ensure_workspace_context_v2,
    switch_conversation_table_v2,
)


EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class AccountError(ValueError):
    def __init__(self, message: str, *, status_code: int):
        super().__init__(message)
        self.status_code = status_code


def normalize_email(email: str) -> str:
    return email.strip().lower()


def _validate_email(email: str) -> str:
    normalized = normalize_email(email)
    if len(normalized) > 254 or not EMAIL_PATTERN.match(normalized):
        raise AccountError("请输入有效的工作邮箱", status_code=422)
    return normalized


def _validate_password(password: str) -> None:
    if len(password) < 8:
        raise AccountError("密码至少需要 8 个字符", status_code=422)
    if len(password) > 128:
        raise AccountError("密码不能超过 128 个字符", status_code=422)


def _public_user(user: dict[str, Any]) -> dict[str, Any]:
    return {
        key: user.get(key)
        for key in (
            "userId",
            "email",
            "displayName",
            "status",
            "emailVerifiedAt",
            "createdAt",
            "updatedAt",
        )
    }


def _verification_ttl_seconds() -> int:
    return max(300, int(os.getenv("EMAIL_VERIFICATION_TTL_SECONDS", "1800")))


def _verification_resend_seconds() -> int:
    return max(30, int(os.getenv("EMAIL_VERIFICATION_RESEND_SECONDS", "60")))


def _password_reset_ttl_seconds() -> int:
    return max(300, int(os.getenv("PASSWORD_RESET_TTL_SECONDS", "1800")))


def _password_reset_resend_seconds() -> int:
    return max(30, int(os.getenv("PASSWORD_RESET_RESEND_SECONDS", "60")))


def _parse_timestamp(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)


def _seconds_until_resend(user_id: str) -> int:
    latest = get_saas_store().get_latest_email_verification(user_id)
    if latest is None:
        return 0
    if latest.get("usedAt") is not None:
        return 0
    try:
        elapsed = (datetime.now(timezone.utc) - _parse_timestamp(latest["createdAt"])).total_seconds()
    except (TypeError, ValueError):
        return 0
    return max(0, int(_verification_resend_seconds() - elapsed))


def _send_email_verification(user: dict[str, Any]) -> dict[str, Any]:
    token = secrets.token_urlsafe(32)
    token_hash = sha256(token.encode("utf-8")).hexdigest()
    now = datetime.now(timezone.utc)
    ttl = _verification_ttl_seconds()
    get_saas_store().create_email_verification(
        user_id=user["userId"],
        token_hash=token_hash,
        expires_at=(now + timedelta(seconds=ttl)).isoformat(),
        created_at=now.isoformat(),
    )
    try:
        get_verification_email_sender().send_verification_email(
            email=user["email"],
            display_name=user["displayName"],
            token=token,
            expires_in_seconds=ttl,
        )
    except EmailDeliveryError as exc:
        get_saas_store().invalidate_email_verification(
            token_hash=token_hash,
            invalidated_at=datetime.now(timezone.utc).isoformat(),
        )
        raise AccountError(
            "验证邮件暂时无法发送，请稍后重新发送",
            status_code=503,
        ) from exc
    return {
        "verificationRequired": True,
        "email": user["email"],
        "expiresIn": ttl,
        "resendAvailableIn": _verification_resend_seconds(),
    }


def _auth_result(user: dict[str, Any], *, user_agent: str = "") -> dict[str, Any]:
    workspace = ensure_workspace_context_v2(actor_user_id=user["userId"])
    ttl = int(os.getenv("TABLE_V2_JWT_TTL_SECONDS", "86400"))
    now = datetime.now(timezone.utc)
    session_id = f"ses_{uuid.uuid4().hex}"
    get_saas_store().create_session(
        session_id=session_id, user_id=user["userId"], user_agent=user_agent,
        created_at=now.isoformat(), expires_at=(now + timedelta(seconds=ttl)).isoformat(),
    )
    token = create_access_token(
        user_id=user["userId"],
        roles=["owner"],
        tenant_id=workspace["workspaceId"],
        scopes=["table:*", "workspace:*", "change_set:*", "agent:use"],
        extra_claims={
            "auth_kind": "saas",
            "auth_version": user["authVersion"],
            "session_id": session_id,
            "email": user["email"],
            "display_name": user["displayName"],
        },
        expires_in_seconds=ttl,
    )
    return {
        "user": _public_user(user),
        "workspace": workspace["workspace"],
        "workspaceId": workspace["workspaceId"],
        "accessToken": token,
        "tokenType": "Bearer",
        "expiresIn": ttl,
        "sessionId": session_id,
    }


def create_guest_session() -> dict[str, Any]:
    guest_id = f"guest_{uuid.uuid4().hex}"
    workspace_id = f"ws_{guest_id}"
    ttl = max(300, int(os.getenv("GUEST_SESSION_TTL_SECONDS", "7200")))
    max_operations = max(3, int(os.getenv("GUEST_MAX_OPERATIONS", "20")))
    expires_at = datetime.now(timezone.utc) + timedelta(seconds=ttl)
    session = get_saas_store().create_guest_session(
        guest_id=guest_id,
        workspace_id=workspace_id,
        expires_at=expires_at.isoformat(),
        max_operations=max_operations,
    )
    workspace = ensure_workspace_context_v2(
        actor_user_id=guest_id,
        workspace_id=workspace_id,
    )
    token = create_access_token(
        user_id=guest_id,
        roles=["owner"],
        tenant_id=workspace_id,
        scopes=["table:*", "workspace:*", "change_set:*"],
        extra_claims={
            "auth_kind": "guest",
            "guest": True,
            "max_operations": max_operations,
        },
        expires_in_seconds=ttl,
    )
    return {
        "authKind": "guest",
        "guestId": guest_id,
        "workspaceId": workspace_id,
        "workspace": workspace["workspace"],
        "accessToken": token,
        "tokenType": "Bearer",
        "expiresIn": ttl,
        "expiresAt": session["expiresAt"],
        "maxOperations": max_operations,
        "remainingOperations": session["remainingOperations"],
    }


def get_guest_session(guest_id: str) -> dict[str, Any] | None:
    session = get_saas_store().get_guest_session(guest_id)
    if session is None or session["status"] != "active":
        return None
    return session


def _guest_identity_from_token(guest_token: str) -> tuple[str, dict[str, Any]]:
    if not guest_token:
        raise AccountError("访客体验凭证缺失", status_code=401)
    try:
        identity = decode_access_token(guest_token)
    except HTTPException as exc:
        raise AccountError("访客体验已过期，请重新体验", status_code=401) from exc
    if identity.auth_kind != "guest":
        raise AccountError("访客体验凭证无效", status_code=401)
    session = get_guest_session(identity.user_id)
    if session is None:
        raise AccountError("访客体验已过期或已经保存", status_code=401)
    if identity.tenant_id != session["workspaceId"]:
        raise AccountError("访客 Workspace 不匹配", status_code=401)
    return identity.user_id, session


def claim_guest_workspace(*, guest_token: str, user_id: str) -> dict[str, Any]:
    guest_id, session = _guest_identity_from_token(guest_token)
    return _claim_guest_workspace_from_session(
        guest_id=guest_id,
        session=session,
        user_id=user_id,
    )


def _claim_guest_workspace_from_session(
    *,
    guest_id: str,
    session: dict[str, Any],
    user_id: str,
) -> dict[str, Any]:
    target_context = ensure_workspace_context_v2(actor_user_id=user_id)
    transferred_table_ids = get_table_store_v2().transfer_ownership(
        current_owner_key=guest_id,
        new_owner_key=user_id,
        current_workspace_id=session["workspaceId"],
        new_workspace_id=target_context["workspaceId"],
    )
    if transferred_table_ids:
        target_context = switch_conversation_table_v2(
            actor_user_id=user_id,
            workspace_id=target_context["workspaceId"],
            conversation_id=target_context["conversationId"],
            table_id=transferred_table_ids[0],
        )
    claimed = get_saas_store().claim_guest_session(
        guest_id=guest_id,
        user_id=user_id,
    )
    if claimed is None:
        raise AccountError("访客体验已过期或已经保存", status_code=409)
    return {
        "claimed": True,
        "guestId": guest_id,
        "workspaceId": target_context["workspaceId"],
        "tableIds": transferred_table_ids,
        "activeTableId": target_context.get("activeTableId"),
    }


def _claim_pending_guest_workspace(
    *,
    guest_id: str,
    user_id: str,
) -> dict[str, Any] | None:
    if not guest_id:
        return None
    session = get_guest_session(guest_id)
    if session is None:
        return None
    return _claim_guest_workspace_from_session(
        guest_id=guest_id,
        session=session,
        user_id=user_id,
    )


def register_account(
    *,
    email: str,
    password: str,
    display_name: str,
    guest_token: str = "",
) -> dict[str, Any]:
    normalized_email = _validate_email(email)
    _validate_password(password)
    normalized_name = display_name.strip()
    if not normalized_name:
        raise AccountError("请输入姓名或称呼", status_code=422)
    if len(normalized_name) > 80:
        raise AccountError("姓名或称呼不能超过 80 个字符", status_code=422)

    # On an explicitly local installation email is only a login identifier.
    # Do not mark it as verified or send an activation message.
    local_signup = (
        os.getenv("AITABLE_LOCAL_SIGNUP", "").lower() == "true"
        and os.getenv("AITABLE_ENV", "development").strip().lower() == "development"
    )
    pending_guest_id = ""
    if guest_token:
        pending_guest_id, _ = _guest_identity_from_token(guest_token)
    try:
        user = get_saas_store().create_user(
            user_id=f"usr_{uuid.uuid4().hex}",
            email=normalized_email,
            email_normalized=normalized_email,
            display_name=normalized_name,
            password_hash=hash_password(password),
            status="active" if local_signup else "pending_verification",
            pending_guest_id="" if local_signup else pending_guest_id,
        )
    except DuplicateEmailError as exc:
        raise AccountError("该邮箱已经注册，请直接登录", status_code=409) from exc
    if local_signup:
        return {"user": _public_user(user), "verificationRequired": False}
    verification = _send_email_verification(user)
    return {"user": _public_user(user), **verification}


def verify_account_email(*, token: str) -> dict[str, Any]:
    normalized_token = token.strip()
    if len(normalized_token) < 32 or len(normalized_token) > 512:
        raise AccountError("验证链接无效或已过期", status_code=400)
    activated = get_saas_store().activate_user_by_email_token(
        token_hash=sha256(normalized_token.encode("utf-8")).hexdigest(),
        verified_at=datetime.now(timezone.utc).isoformat(),
    )
    if activated is None:
        raise AccountError("验证链接无效、已过期或已经使用", status_code=400)
    user = activated["user"]
    claim = _claim_pending_guest_workspace(
        guest_id=str(activated.get("guestId") or ""),
        user_id=user["userId"],
    )
    result = _auth_result(user)
    if claim is not None:
        result["guestClaim"] = claim
    return result


def resend_account_verification(*, email: str) -> dict[str, Any]:
    normalized_email = normalize_email(email)
    generic = {
        "verificationRequired": True,
        "message": "如果该邮箱对应待验证账号，我们会发送一封新邮件。",
        "resendAvailableIn": _verification_resend_seconds(),
    }
    if len(normalized_email) > 254 or not EMAIL_PATTERN.match(normalized_email):
        return generic
    user = get_saas_store().get_user_by_email(normalized_email)
    if user is None or user.get("status") != "pending_verification":
        return generic
    remaining = _seconds_until_resend(user["userId"])
    if remaining > 0:
        return {**generic, "resendAvailableIn": remaining}
    _send_email_verification(user)
    return generic


def login_account(
    *,
    email: str,
    password: str,
    guest_token: str = "",
    user_agent: str = "",
) -> dict[str, Any]:
    normalized_email = _validate_email(email)
    _validate_password(password)
    user = get_saas_store().get_user_by_email(normalized_email)
    if user is None or not verify_password(
        password,
        str(user.get("passwordHash") or ""),
    ):
        raise AccountError("邮箱或密码不正确", status_code=401)
    if user.get("status") == "pending_verification":
        raise AccountError("请先完成邮箱验证", status_code=403)
    if user.get("status") != "active":
        raise AccountError("账号当前不可用", status_code=403)
    claim = (
        claim_guest_workspace(guest_token=guest_token, user_id=user["userId"])
        if guest_token
        else None
    )
    result = _auth_result(user, user_agent=user_agent)
    if claim is not None:
        result["guestClaim"] = claim
    return result


def request_password_reset(*, email: str) -> dict[str, Any]:
    generic = {"message": "如果该邮箱对应可用账号，我们会发送密码重置邮件。"}
    normalized_email = normalize_email(email)
    if len(normalized_email) > 254 or not EMAIL_PATTERN.match(normalized_email):
        return generic
    user = get_saas_store().get_user_by_email(normalized_email)
    if user is None or user.get("status") != "active":
        return generic
    latest = get_saas_store().get_latest_password_reset(user["userId"])
    if latest is not None:
        try:
            elapsed = (datetime.now(timezone.utc) - _parse_timestamp(latest["createdAt"])).total_seconds()
            if elapsed < _password_reset_resend_seconds():
                return generic
        except (TypeError, ValueError):
            pass
    token = secrets.token_urlsafe(32)
    token_hash = sha256(token.encode("utf-8")).hexdigest()
    now = datetime.now(timezone.utc)
    ttl = _password_reset_ttl_seconds()
    get_saas_store().create_password_reset(
        user_id=user["userId"], token_hash=token_hash,
        expires_at=(now + timedelta(seconds=ttl)).isoformat(), created_at=now.isoformat(),
    )
    try:
        get_verification_email_sender().send_password_reset_email(
            email=user["email"], display_name=user["displayName"], token=token,
            expires_in_seconds=ttl,
        )
    except EmailDeliveryError:
        get_saas_store().invalidate_password_reset(token_hash=token_hash, invalidated_at=datetime.now(timezone.utc).isoformat())
        # Do not disclose whether an account exists or mail delivery failed.
    return generic


def reset_account_password(*, token: str, new_password: str) -> dict[str, Any]:
    _validate_password(new_password)
    normalized_token = token.strip()
    if not 32 <= len(normalized_token) <= 512:
        raise AccountError("重置链接无效或已过期", status_code=400)
    user = get_saas_store().consume_password_reset(
        token_hash=sha256(normalized_token.encode("utf-8")).hexdigest(),
        password_hash=hash_password(new_password), reset_at=datetime.now(timezone.utc).isoformat(),
    )
    if user is None:
        raise AccountError("重置链接无效、已过期或已经使用", status_code=400)
    return {"passwordReset": True}


def change_account_password(*, user_id: str, current_password: str, new_password: str) -> dict[str, Any]:
    _validate_password(current_password)
    _validate_password(new_password)
    user = get_saas_store().get_user_by_id(user_id)
    if user is None or not verify_password(current_password, str(user.get("passwordHash") or "")):
        raise AccountError("当前密码不正确", status_code=401)
    get_saas_store().update_password(user_id=user_id, password_hash=hash_password(new_password), changed_at=datetime.now(timezone.utc).isoformat())
    get_saas_store().revoke_all_sessions(user_id=user_id, revoked_at=datetime.now(timezone.utc).isoformat())
    return {"passwordChanged": True}


def update_account_profile(*, user_id: str, display_name: str) -> dict[str, Any]:
    normalized_name = display_name.strip()
    if not normalized_name:
        raise AccountError("请输入姓名或称呼", status_code=422)
    if len(normalized_name) > 80:
        raise AccountError("姓名或称呼不能超过 80 个字符", status_code=422)
    user = get_saas_store().update_profile(
        user_id=user_id,
        display_name=normalized_name,
        updated_at=datetime.now(timezone.utc).isoformat(),
    )
    if user is None:
        raise AccountError("账户不可用", status_code=401)
    return {"user": _public_user(user)}


def list_account_sessions(*, user_id: str) -> list[dict[str, Any]]:
    return get_saas_store().list_sessions(user_id)


def revoke_account_session(*, user_id: str, session_id: str) -> bool:
    session = get_saas_store().get_session(session_id)
    if session is None or session["userId"] != user_id:
        raise AccountError("会话不存在", status_code=404)
    return get_saas_store().revoke_session(session_id=session_id, revoked_at=datetime.now(timezone.utc).isoformat())


def revoke_all_account_sessions(*, user_id: str, except_session_id: str = "") -> int:
    return get_saas_store().revoke_all_sessions(user_id=user_id, except_session_id=except_session_id, revoked_at=datetime.now(timezone.utc).isoformat())


def get_account(user_id: str) -> dict[str, Any] | None:
    user = get_saas_store().get_user_by_id(user_id)
    return _public_user(user) if user is not None else None


def create_trial_lead(payload: dict[str, Any]) -> dict[str, Any]:
    email = normalize_email(str(payload.get("email") or ""))
    phone = str(payload.get("phone") or "").strip()
    if not email and not phone:
        raise AccountError("请至少填写工作邮箱或手机号码", status_code=422)
    if email:
        _validate_email(email)
    if payload.get("consent") is not True:
        raise AccountError("提交前请确认隐私政策与联系授权", status_code=422)
    clean_payload = {
        "name": str(payload.get("name") or "").strip(),
        "company": str(payload.get("company") or "").strip(),
        "email": email,
        "phone": phone,
        "role": str(payload.get("role") or "").strip(),
        "teamSize": str(payload.get("teamSize") or "").strip(),
        "contactTime": str(payload.get("contactTime") or "").strip(),
        "scenario": str(payload.get("scenario") or "").strip(),
        "consentAt": datetime.now(timezone.utc).isoformat(),
    }
    required = ("name", "company", "role", "teamSize", "contactTime", "scenario")
    if any(not clean_payload[key] for key in required):
        raise AccountError("请完整填写试用申请", status_code=422)
    if len(clean_payload["scenario"]) > 4000:
        raise AccountError("协作场景不能超过 4000 个字符", status_code=422)
    return get_saas_store().create_trial_lead(clean_payload)
