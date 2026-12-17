"""Verify short-lived assertions signed by the customer's trusted backend.

The HS256 key is server-only. User identity, grants, and namespace always come
from this verified assertion, never a body, debug header, or legacy JWT.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
import time

import jwt
from fastapi import Header

from app.capabilities import CapabilityContext
from app.developer.errors import DeveloperError
from app.gateway import CapabilityAccessDenied, CapabilityGateway
from app.gateway.policy import ScopePolicy

SCOPES = frozenset({"table:read", "table:create", "table:export", "change_set:read",
    "change_set:write", "change_set:review", "change_set:commit"})


def env(name: str, default: str = "") -> str:
    return (os.getenv("AITABLE_DEVELOPER_JWT_" + name) or default).strip()


def configuration_issues() -> list[str]:
    issues: list[str] = []
    secret = env("SECRET")
    if len(secret) < 32 or any(marker in secret.lower() for marker in ("change-me", "replace", "your-secret")):
        issues.append("AITABLE_DEVELOPER_JWT_SECRET must be a non-placeholder secret of at least 32 characters")
    for field in ("ISSUER", "AUDIENCE"):
        if not env(field):
            issues.append(f"AITABLE_DEVELOPER_JWT_{field} is required")
    try:
        ttl = int(env("MAX_TTL_SECONDS", "900"))
        if not 30 <= ttl <= 3600:
            raise ValueError
    except ValueError:
        issues.append("AITABLE_DEVELOPER_JWT_MAX_TTL_SECONDS must be between 30 and 3600")
    try:
        if int(env("SESSION_VERSION", "1")) < 1:
            raise ValueError
    except ValueError:
        issues.append("AITABLE_DEVELOPER_JWT_SESSION_VERSION must be a positive integer")
    try:
        denied = json.loads(env("DENIED_SESSION_IDS", "[]"))
        if not isinstance(denied, list) or any(not isinstance(value, str) for value in denied):
            raise ValueError
    except (ValueError, json.JSONDecodeError):
        issues.append("AITABLE_DEVELOPER_JWT_DENIED_SESSION_IDS must be a JSON array of session IDs")
    return issues


def identifier(prefix: str, *parts: str) -> str:
    digest = hashlib.sha256(json.dumps(parts, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
    return prefix + digest


class StrictScopePolicy(ScopePolicy):
    def authorize(self, context: CapabilityContext, required_scope: str) -> None:
        if required_scope not in context.scopes:
            raise CapabilityAccessDenied(required_scope=required_scope)
        if context.actor_type == "agent" and required_scope in {"change_set:review", "change_set:commit"}:
            raise CapabilityAccessDenied(required_scope=required_scope)


@dataclass(frozen=True)
class CustomerIdentity:
    issuer: str
    subject: str
    tenant_id: str
    workspace_id: str
    table_ids: frozenset[str]
    scopes: frozenset[str]
    actor_type: str
    session_id: str
    expires_at: int
    delegated_by: str | None = None

    @property
    def actor_id(self) -> str:
        return identifier("dev_user_", self.issuer, self.tenant_id, self.subject)

    @property
    def internal_workspace_id(self) -> str:
        return identifier("dev_ws_", self.issuer, self.tenant_id, self.workspace_id)

    @property
    def workspace_owner_id(self) -> str:
        return identifier("dev_owner_", self.issuer, self.tenant_id, self.workspace_id)

    def internal_table_id(self, table_id: str) -> str:
        return identifier("dev_table_", self.issuer, self.tenant_id, self.workspace_id, table_id)

    def authorize(self, scope: str) -> None:
        StrictScopePolicy().authorize(self.context(), scope)

    def authorize_table(self, table_id: str) -> None:
        if not table_id or len(table_id) > 200 or ("*" not in self.table_ids and table_id not in self.table_ids):
            raise DeveloperError("permission_denied", "Table is outside this session's allowlist.", status=403)

    def context(self, request_id: str | None = None) -> CapabilityContext:
        return CapabilityContext(actor_user_id=self.actor_id, actor_type=self.actor_type,
            tenant_id=self.tenant_id, workspace_id=self.internal_workspace_id,
            scopes=self.scopes, session_id=self.session_id, request_id=request_id,
            delegated_by_user_id=(identifier("dev_user_", self.issuer, self.tenant_id, self.delegated_by)
                if self.delegated_by else None))

    def gateway(self, request_id: str | None = None) -> CapabilityGateway:
        return CapabilityGateway(self.context(request_id), scope_policy=StrictScopePolicy())


def _string_claim(payload: dict, key: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value.strip() or len(value) > 200:
        raise DeveloperError("unauthenticated", f"Invalid or missing {key} claim.", status=401)
    return value.strip()


def decode_customer_token(token: str) -> CustomerIdentity:
    if configuration_issues():
        raise DeveloperError("service_unavailable", "Customer authentication is not configured.", status=503)
    try:
        payload = jwt.decode(token, env("SECRET"), algorithms=["HS256"],
            issuer=env("ISSUER"), audience=env("AUDIENCE"),
            options={"require": ["iss", "aud", "sub", "iat", "exp", "jti"]})
    except jwt.InvalidTokenError as exc:
        raise DeveloperError("unauthenticated", "Invalid or expired customer session.", status=401) from exc
    for key in ("iat", "exp"):
        if not isinstance(payload.get(key), int) or isinstance(payload.get(key), bool):
            raise DeveloperError("unauthenticated", f"Invalid {key} claim.", status=401)
    if not 0 < payload["exp"] - payload["iat"] <= int(env("MAX_TTL_SECONDS", "900")):
        raise DeveloperError("unauthenticated", "Customer session exceeds the permitted lifetime.", status=401)
    if payload["iat"] > time.time():
        raise DeveloperError("unauthenticated", "Customer session was issued in the future.", status=401)
    version = payload.get("sessionVersion")
    if not isinstance(version, int) or isinstance(version, bool) or version != int(env("SESSION_VERSION", "1")):
        raise DeveloperError("session_revoked", "Customer session version is no longer valid.", status=401)
    session_id = _string_claim(payload, "jti")
    if session_id in json.loads(env("DENIED_SESSION_IDS", "[]")):
        raise DeveloperError("session_revoked", "Customer session has been revoked.", status=401)
    table_ids = payload.get("tableIds")
    scopes = payload.get("scopes")
    if not isinstance(table_ids, list) or not table_ids or len(table_ids) > 1000 or any(
            not isinstance(value, str) or not value.strip() or len(value) > 200 for value in table_ids):
        raise DeveloperError("unauthenticated", "An explicit tableIds allowlist is required.", status=401)
    if not isinstance(scopes, list) or not scopes or any(not isinstance(value, str) or value not in SCOPES for value in scopes):
        raise DeveloperError("unauthenticated", "Explicit supported scopes are required.", status=401)
    actor_type = payload.get("actorType", "user")
    if actor_type not in {"user", "agent"}:
        raise DeveloperError("unauthenticated", "actorType must be user or agent.", status=401)
    delegated_by = payload.get("delegatedBy")
    if delegated_by is not None:
        delegated_by = _string_claim(payload, "delegatedBy")
    return CustomerIdentity(issuer=env("ISSUER"), subject=_string_claim(payload, "sub"),
        tenant_id=_string_claim(payload, "tenantId"), workspace_id=_string_claim(payload, "workspaceId"),
        table_ids=frozenset(value.strip() for value in table_ids), scopes=frozenset(scopes),
        actor_type=actor_type, session_id=session_id, expires_at=payload["exp"], delegated_by=delegated_by)


def customer_identity(authorization: str | None = Header(default=None)) -> CustomerIdentity:
    if (os.getenv("AITABLE_DEPLOYMENT_MODE") or "single_user").strip().lower() != "developer":
        raise DeveloperError("not_found", "Developer integration is not enabled.", status=404)
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise DeveloperError("unauthenticated", "A customer Bearer session is required.", status=401)
    return decode_customer_token(token.strip())
