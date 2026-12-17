"""
app.auth - minimal JWT auth helpers for v2 APIs
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from dataclasses import dataclass, field
from typing import Any

import jwt
from fastapi import Header, HTTPException, status


DEFAULT_JWT_SECRET = "table-engine-dev-secret"
DEFAULT_JWT_ALGORITHM = "HS256"


@dataclass
class CurrentUser:
    user_id: str
    roles: list[str] = field(default_factory=list)
    tenant_id: str | None = None
    scopes: list[str] = field(default_factory=list)
    auth_type: str = "bearer"
    auth_kind: str = "legacy"
    auth_version: int | None = None
    session_id: str | None = None


def get_auth_mode() -> str:
    mode = (os.getenv("TABLE_V2_AUTH_MODE") or "dev").strip().lower()
    if mode in {"off", "dev", "required"}:
        return mode
    return "dev"


def get_jwt_secret() -> str:
    return os.getenv("TABLE_V2_JWT_SECRET", DEFAULT_JWT_SECRET)


def get_jwt_algorithm() -> str:
    return os.getenv("TABLE_V2_JWT_ALGORITHM", DEFAULT_JWT_ALGORITHM)


def create_access_token(
    *,
    user_id: str,
    roles: list[str] | None = None,
    tenant_id: str | None = None,
    scopes: list[str] | None = None,
    extra_claims: dict[str, Any] | None = None,
    expires_in_seconds: int | None = None,
) -> str:
    now = datetime.now(timezone.utc)
    ttl = (
        int(os.getenv("TABLE_V2_JWT_TTL_SECONDS", "86400"))
        if expires_in_seconds is None
        else int(expires_in_seconds)
    )
    payload: dict[str, Any] = {
        "sub": user_id,
        "roles": roles or [],
        "scopes": scopes or [],
        "iat": now,
    }
    if ttl > 0:
        payload["exp"] = now + timedelta(seconds=ttl)
    if tenant_id:
        payload["tenant_id"] = tenant_id
    if extra_claims:
        payload.update(extra_claims)
    return jwt.encode(payload, get_jwt_secret(), algorithm=get_jwt_algorithm())


def decode_access_token(token: str) -> CurrentUser:
    try:
        payload = jwt.decode(
            token,
            get_jwt_secret(),
            algorithms=[get_jwt_algorithm()],
        )
    except jwt.ExpiredSignatureError as exc:
        raise _unauthorized("token expired") from exc
    except jwt.InvalidTokenError as exc:
        raise _unauthorized("invalid token") from exc
    user_id = str(payload.get("sub") or "").strip()
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="invalid token: missing sub",
        )
    raw_roles = payload.get("roles") or []
    if isinstance(raw_roles, str):
        raw_roles = raw_roles.split()
    roles = [str(role) for role in raw_roles if str(role).strip()]
    raw_scopes = payload.get("scopes") or payload.get("scope") or []
    if isinstance(raw_scopes, str):
        raw_scopes = raw_scopes.split()
    scopes = [str(scope) for scope in raw_scopes if str(scope).strip()]
    tenant_id = str(payload.get("tenant_id") or "").strip() or None
    return CurrentUser(
        user_id=user_id,
        roles=roles,
        tenant_id=tenant_id,
        scopes=scopes,
        auth_type="bearer",
        auth_kind=str(payload.get("auth_kind") or "legacy"),
        auth_version=(int(payload["auth_version"]) if payload.get("auth_version") is not None else None),
        session_id=str(payload.get("session_id") or "").strip() or None,
    )


def _unauthorized(message: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=message,
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_current_v2_user(
    authorization: str | None = Header(default=None),
    x_debug_user_id: str | None = Header(default=None, alias="X-Debug-User-Id"),
) -> CurrentUser:
    mode = get_auth_mode()
    if mode == "off":
        return CurrentUser(
            user_id=x_debug_user_id or "anonymous",
            roles=["owner"],
            auth_type="off",
        )

    if authorization:
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() != "bearer" or not token.strip():
            raise _unauthorized("invalid authorization header")
        current_user = decode_access_token(token.strip())
        single_user_id = (os.getenv("AITABLE_SINGLE_USER_ID") or "").strip()
        if single_user_id and current_user.user_id != single_user_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="this deployment is restricted to its configured single user",
            )
        deployment_mode = (
            os.getenv("AITABLE_DEPLOYMENT_MODE") or "single_user"
        ).strip().lower()
        if deployment_mode == "saas":
            from app.saas.store import get_saas_store

            store = get_saas_store()
            if current_user.auth_kind == "saas":
                account = store.get_user_by_id(current_user.user_id)
                if account is None or account.get("status") != "active":
                    raise _unauthorized("account is unavailable")
                if current_user.auth_version != account.get("authVersion"):
                    raise _unauthorized("session is no longer valid")
                if not current_user.session_id:
                    raise _unauthorized("session is no longer valid")
                session = store.get_session(current_user.session_id)
                if (
                    session is None
                    or session.get("userId") != current_user.user_id
                    or session.get("revokedAt") is not None
                    or session.get("expiresAt") <= datetime.now(timezone.utc).isoformat()
                ):
                    raise _unauthorized("session is no longer valid")
                store.touch_session(current_user.session_id, datetime.now(timezone.utc).isoformat())
            elif current_user.auth_kind == "guest":
                session = store.get_guest_session(current_user.user_id)
                if (
                    session is None
                    or session.get("status") != "active"
                    or session.get("workspaceId") != current_user.tenant_id
                ):
                    raise _unauthorized("guest session is unavailable")
            else:
                raise _unauthorized(
                    "this deployment requires a SaaS account or guest token"
                )
        return current_user

    if mode == "dev" and x_debug_user_id:
        return CurrentUser(
            user_id=x_debug_user_id.strip(),
            roles=["owner"],
            auth_type="debug",
        )

    raise _unauthorized("authentication required")
