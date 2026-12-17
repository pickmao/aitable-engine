from __future__ import annotations

import json
import os
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol

try:
    import psycopg2
    from psycopg2.extras import RealDictCursor
except ImportError:  # pragma: no cover - optional in small local environments
    psycopg2 = None
    RealDictCursor = None


class DuplicateEmailError(ValueError):
    pass


class SaaSStore(Protocol):
    def create_user(
        self,
        *,
        user_id: str,
        email: str,
        email_normalized: str,
        display_name: str,
        password_hash: str,
        status: str = "active",
        pending_guest_id: str = "",
    ) -> dict[str, Any]: ...

    def get_user_by_email(self, email_normalized: str) -> dict[str, Any] | None: ...

    def get_user_by_id(self, user_id: str) -> dict[str, Any] | None: ...

    def update_profile(self, *, user_id: str, display_name: str, updated_at: str) -> dict[str, Any] | None: ...

    def update_password(self, *, user_id: str, password_hash: str, changed_at: str) -> dict[str, Any] | None: ...

    def create_password_reset(self, *, user_id: str, token_hash: str, expires_at: str, created_at: str) -> dict[str, Any]: ...

    def get_latest_password_reset(self, user_id: str) -> dict[str, Any] | None: ...

    def invalidate_password_reset(self, *, token_hash: str, invalidated_at: str) -> None: ...

    def consume_password_reset(self, *, token_hash: str, password_hash: str, reset_at: str) -> dict[str, Any] | None: ...

    def create_session(self, *, session_id: str, user_id: str, expires_at: str, created_at: str, user_agent: str = "") -> dict[str, Any]: ...
    def get_session(self, session_id: str) -> dict[str, Any] | None: ...
    def touch_session(self, session_id: str, touched_at: str) -> None: ...
    def revoke_session(self, *, session_id: str, revoked_at: str) -> bool: ...
    def revoke_all_sessions(self, *, user_id: str, revoked_at: str, except_session_id: str = "") -> int: ...
    def list_sessions(self, user_id: str) -> list[dict[str, Any]]: ...

    def create_email_verification(
        self,
        *,
        user_id: str,
        token_hash: str,
        expires_at: str,
        created_at: str,
    ) -> dict[str, Any]: ...

    def get_latest_email_verification(self, user_id: str) -> dict[str, Any] | None: ...

    def invalidate_email_verification(
        self,
        *,
        token_hash: str,
        invalidated_at: str,
    ) -> None: ...

    def activate_user_by_email_token(
        self,
        *,
        token_hash: str,
        verified_at: str,
    ) -> dict[str, Any] | None: ...

    def create_trial_lead(self, payload: dict[str, Any]) -> dict[str, Any]: ...

    def create_guest_session(
        self,
        *,
        guest_id: str,
        workspace_id: str,
        expires_at: str,
        max_operations: int,
    ) -> dict[str, Any]: ...

    def get_guest_session(self, guest_id: str) -> dict[str, Any] | None: ...

    def consume_guest_operation(self, guest_id: str) -> dict[str, Any] | None: ...

    def claim_guest_session(
        self,
        *,
        guest_id: str,
        user_id: str,
    ) -> dict[str, Any] | None: ...

    def record_agent_usage_event(
        self,
        event: dict[str, Any],
    ) -> dict[str, Any]: ...

    def list_agent_usage_events(
        self,
        *,
        actor_user_id: str,
        workspace_id: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]: ...

    def health(self) -> None: ...


def _public_user(row: dict[str, Any]) -> dict[str, Any]:
    result = {
        "userId": row["user_id"],
        "email": row["email"],
        "displayName": row["display_name"],
        "status": row["status"],
        "emailVerifiedAt": (
            str(row["email_verified_at"])
            if row.get("email_verified_at") is not None
            else None
        ),
        "createdAt": str(row["created_at"]),
        "updatedAt": str(row["updated_at"]),
    }
    return result


def _stored_user(row: dict[str, Any]) -> dict[str, Any]:
    result = _public_user(row)
    result["emailNormalized"] = row["email_normalized"]
    result["passwordHash"] = row["password_hash"]
    result["pendingGuestId"] = str(row.get("pending_guest_id") or "")
    result["authVersion"] = int(row.get("auth_version") or 1)
    return result


def _email_verification_from_row(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "tokenHash": row["token_hash"],
        "userId": row["user_id"],
        "expiresAt": str(row["expires_at"]),
        "createdAt": str(row["created_at"]),
        "usedAt": str(row["used_at"]) if row.get("used_at") is not None else None,
    }


def _timestamp_is_expired(value: str, *, now: str) -> bool:
    def parse(candidate: str) -> datetime:
        parsed = datetime.fromisoformat(candidate.replace("Z", "+00:00"))
        return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)

    try:
        return parse(value) <= parse(now)
    except ValueError:
        return True


def _lead_from_row(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "leadId": row["lead_id"],
        "name": row["name"],
        "company": row["company"],
        "email": row["email"],
        "phone": row["phone"],
        "role": row["role"],
        "teamSize": row["team_size"],
        "contactTime": row["contact_time"],
        "scenario": row["scenario"],
        "status": row["status"],
        "consentAt": str(row["consent_at"]),
        "createdAt": str(row["created_at"]),
    }


def _guest_from_row(row: dict[str, Any]) -> dict[str, Any]:
    result = {
        "guestId": row["guest_id"],
        "workspaceId": row["workspace_id"],
        "status": row["status"],
        "expiresAt": str(row["expires_at"]),
        "maxOperations": int(row["max_operations"]),
        "operationCount": int(row["operation_count"]),
        "claimedByUserId": row.get("claimed_by_user_id"),
        "createdAt": str(row["created_at"]),
        "updatedAt": str(row["updated_at"]),
    }
    if result["status"] == "active" and _guest_is_expired(result):
        result["status"] = "expired"
    result["remainingOperations"] = max(
        0,
        result["maxOperations"] - result["operationCount"],
    )
    return result


def _guest_is_expired(session: dict[str, Any]) -> bool:
    try:
        expires_at = datetime.fromisoformat(
            str(session.get("expiresAt") or "").replace("Z", "+00:00")
        )
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        return expires_at <= datetime.now(timezone.utc)
    except ValueError:
        return True


def _usage_event_from_row(row: dict[str, Any]) -> dict[str, Any]:
    raw_models = row.get("model_usage_json") or {}
    if isinstance(raw_models, str):
        try:
            raw_models = json.loads(raw_models)
        except json.JSONDecodeError:
            raw_models = {}
    if not isinstance(raw_models, dict):
        raw_models = {}
    result = {
        "eventId": row["event_id"],
        "requestId": row["request_id"],
        "actorUserId": row["actor_user_id"],
        "tenantId": row.get("tenant_id"),
        "workspaceId": row.get("workspace_id"),
        "conversationId": row.get("conversation_id"),
        "tableId": row.get("table_id"),
        "provider": row["provider"],
        "model": row["model"],
        "inputTokens": int(row["input_tokens"]),
        "cachedInputTokens": int(row["cached_input_tokens"]),
        "outputTokens": int(row["output_tokens"]),
        "reasoningOutputTokens": int(row["reasoning_output_tokens"]),
        "totalTokens": int(row["total_tokens"]),
        "models": deepcopy(raw_models),
        "status": row["status"],
        "createdAt": str(row["created_at"]),
    }
    return result


class InMemorySaaSStore:
    def __init__(self):
        self._users_by_id: dict[str, dict[str, Any]] = {}
        self._user_ids_by_email: dict[str, str] = {}
        self._email_verifications: dict[str, dict[str, Any]] = {}
        self._password_resets: dict[str, dict[str, Any]] = {}
        self._sessions: dict[str, dict[str, Any]] = {}
        self._trial_leads: dict[str, dict[str, Any]] = {}
        self._guest_sessions: dict[str, dict[str, Any]] = {}
        self._agent_usage_events: dict[tuple[str, str], dict[str, Any]] = {}
        self._lock = threading.RLock()

    def create_user(
        self,
        *,
        user_id: str,
        email: str,
        email_normalized: str,
        display_name: str,
        password_hash: str,
        status: str = "active",
        pending_guest_id: str = "",
    ) -> dict[str, Any]:
        from datetime import datetime, timezone

        with self._lock:
            if email_normalized in self._user_ids_by_email:
                raise DuplicateEmailError("email already registered")
            now = datetime.now(timezone.utc).isoformat()
            user = {
                "userId": user_id,
                "email": email,
                "emailNormalized": email_normalized,
                "displayName": display_name,
                "passwordHash": password_hash,
                "status": status,
                "emailVerifiedAt": None,
                "pendingGuestId": pending_guest_id,
                "authVersion": 1,
                "createdAt": now,
                "updatedAt": now,
            }
            self._users_by_id[user_id] = user
            self._user_ids_by_email[email_normalized] = user_id
            return deepcopy(user)

    def get_user_by_email(self, email_normalized: str) -> dict[str, Any] | None:
        with self._lock:
            user_id = self._user_ids_by_email.get(email_normalized)
            user = self._users_by_id.get(user_id or "")
            return deepcopy(user) if user is not None else None

    def get_user_by_id(self, user_id: str) -> dict[str, Any] | None:
        with self._lock:
            user = self._users_by_id.get(user_id)
            return deepcopy(user) if user is not None else None

    def update_profile(self, *, user_id: str, display_name: str, updated_at: str) -> dict[str, Any] | None:
        with self._lock:
            user = self._users_by_id.get(user_id)
            if user is None:
                return None
            user["displayName"] = display_name
            user["updatedAt"] = updated_at
            return deepcopy(user)

    def update_password(self, *, user_id: str, password_hash: str, changed_at: str) -> dict[str, Any] | None:
        with self._lock:
            user = self._users_by_id.get(user_id)
            if user is None:
                return None
            user["passwordHash"] = password_hash
            user["authVersion"] = int(user.get("authVersion") or 1) + 1
            user["updatedAt"] = changed_at
            return deepcopy(user)

    def create_password_reset(self, *, user_id: str, token_hash: str, expires_at: str, created_at: str) -> dict[str, Any]:
        with self._lock:
            for record in self._password_resets.values():
                if record["userId"] == user_id and record.get("usedAt") is None:
                    record["usedAt"] = created_at
            record = {"tokenHash": token_hash, "userId": user_id, "expiresAt": expires_at, "createdAt": created_at, "usedAt": None}
            self._password_resets[token_hash] = record
            return deepcopy(record)

    def get_latest_password_reset(self, user_id: str) -> dict[str, Any] | None:
        with self._lock:
            records = [item for item in self._password_resets.values() if item["userId"] == user_id]
            return deepcopy(max(records, key=lambda item: item["createdAt"])) if records else None

    def invalidate_password_reset(self, *, token_hash: str, invalidated_at: str) -> None:
        with self._lock:
            record = self._password_resets.get(token_hash)
            if record is not None and record.get("usedAt") is None:
                record["usedAt"] = invalidated_at

    def consume_password_reset(self, *, token_hash: str, password_hash: str, reset_at: str) -> dict[str, Any] | None:
        with self._lock:
            record = self._password_resets.get(token_hash)
            if record is None or record.get("usedAt") is not None or _timestamp_is_expired(record["expiresAt"], now=reset_at):
                return None
            user = self._users_by_id.get(record["userId"])
            if user is None or user.get("status") != "active":
                return None
            record["usedAt"] = reset_at
            for other in self._password_resets.values():
                if other["userId"] == user["userId"] and other.get("usedAt") is None:
                    other["usedAt"] = reset_at
            user["passwordHash"] = password_hash
            user["authVersion"] = int(user.get("authVersion") or 1) + 1
            user["updatedAt"] = reset_at
            self.revoke_all_sessions(user_id=user["userId"], revoked_at=reset_at)
            return deepcopy(user)

    def create_session(self, *, session_id: str, user_id: str, expires_at: str, created_at: str, user_agent: str = "") -> dict[str, Any]:
        with self._lock:
            record = {"sessionId": session_id, "userId": user_id, "userAgent": user_agent[:512], "createdAt": created_at, "expiresAt": expires_at, "lastActiveAt": created_at, "revokedAt": None}
            self._sessions[session_id] = record
            return deepcopy(record)
    def get_session(self, session_id: str) -> dict[str, Any] | None:
        with self._lock:
            record = self._sessions.get(session_id)
            return deepcopy(record) if record else None
    def touch_session(self, session_id: str, touched_at: str) -> None:
        with self._lock:
            if session_id in self._sessions: self._sessions[session_id]["lastActiveAt"] = touched_at
    def revoke_session(self, *, session_id: str, revoked_at: str) -> bool:
        with self._lock:
            record = self._sessions.get(session_id)
            if record is None or record["revokedAt"] is not None: return False
            record["revokedAt"] = revoked_at; return True
    def revoke_all_sessions(self, *, user_id: str, revoked_at: str, except_session_id: str = "") -> int:
        with self._lock:
            matches = [item for item in self._sessions.values() if item["userId"] == user_id and item["sessionId"] != except_session_id and item["revokedAt"] is None]
            for item in matches: item["revokedAt"] = revoked_at
            return len(matches)
    def list_sessions(self, user_id: str) -> list[dict[str, Any]]:
        with self._lock:
            return [deepcopy(item) for item in self._sessions.values() if item["userId"] == user_id]

    def create_email_verification(
        self,
        *,
        user_id: str,
        token_hash: str,
        expires_at: str,
        created_at: str,
    ) -> dict[str, Any]:
        with self._lock:
            for record in self._email_verifications.values():
                if record["userId"] == user_id and record.get("usedAt") is None:
                    record["usedAt"] = created_at
            record = {
                "tokenHash": token_hash,
                "userId": user_id,
                "expiresAt": expires_at,
                "createdAt": created_at,
                "usedAt": None,
            }
            self._email_verifications[token_hash] = record
            return deepcopy(record)

    def get_latest_email_verification(self, user_id: str) -> dict[str, Any] | None:
        with self._lock:
            records = [
                record
                for record in self._email_verifications.values()
                if record["userId"] == user_id
            ]
            if not records:
                return None
            return deepcopy(max(records, key=lambda item: item["createdAt"]))

    def invalidate_email_verification(
        self,
        *,
        token_hash: str,
        invalidated_at: str,
    ) -> None:
        with self._lock:
            record = self._email_verifications.get(token_hash)
            if record is not None and record.get("usedAt") is None:
                record["usedAt"] = invalidated_at

    def activate_user_by_email_token(
        self,
        *,
        token_hash: str,
        verified_at: str,
    ) -> dict[str, Any] | None:
        with self._lock:
            record = self._email_verifications.get(token_hash)
            if (
                record is None
                or record.get("usedAt") is not None
                or _timestamp_is_expired(record["expiresAt"], now=verified_at)
            ):
                return None
            user = self._users_by_id.get(record["userId"])
            if user is None or user.get("status") != "pending_verification":
                return None
            guest_id = str(user.get("pendingGuestId") or "")
            record["usedAt"] = verified_at
            user["status"] = "active"
            user["emailVerifiedAt"] = verified_at
            user["pendingGuestId"] = ""
            user["updatedAt"] = verified_at
            return {"user": deepcopy(user), "guestId": guest_id}

    def create_trial_lead(self, payload: dict[str, Any]) -> dict[str, Any]:
        from datetime import datetime, timezone

        with self._lock:
            lead_id = payload.get("leadId") or f"lead_{uuid.uuid4().hex}"
            now = datetime.now(timezone.utc).isoformat()
            lead = {
                **deepcopy(payload),
                "leadId": lead_id,
                "status": "new",
                "createdAt": now,
                "consentAt": payload.get("consentAt") or now,
            }
            self._trial_leads[lead_id] = lead
            return deepcopy(lead)

    def create_guest_session(
        self,
        *,
        guest_id: str,
        workspace_id: str,
        expires_at: str,
        max_operations: int,
    ) -> dict[str, Any]:
        with self._lock:
            now = datetime.now(timezone.utc).isoformat()
            session = {
                "guestId": guest_id,
                "workspaceId": workspace_id,
                "status": "active",
                "expiresAt": expires_at,
                "maxOperations": max_operations,
                "operationCount": 0,
                "remainingOperations": max_operations,
                "claimedByUserId": None,
                "createdAt": now,
                "updatedAt": now,
            }
            self._guest_sessions[guest_id] = session
            return deepcopy(session)

    def get_guest_session(self, guest_id: str) -> dict[str, Any] | None:
        with self._lock:
            session = self._guest_sessions.get(guest_id)
            if session is None:
                return None
            result = deepcopy(session)
            if result["status"] == "active" and _guest_is_expired(result):
                result["status"] = "expired"
            result["remainingOperations"] = max(
                0,
                result["maxOperations"] - result["operationCount"],
            )
            return result

    def consume_guest_operation(self, guest_id: str) -> dict[str, Any] | None:
        with self._lock:
            session = self.get_guest_session(guest_id)
            if (
                session is None
                or session["status"] != "active"
                or session["remainingOperations"] <= 0
            ):
                return None
            stored = self._guest_sessions[guest_id]
            stored["operationCount"] += 1
            stored["remainingOperations"] = max(
                0,
                stored["maxOperations"] - stored["operationCount"],
            )
            stored["updatedAt"] = datetime.now(timezone.utc).isoformat()
            return deepcopy(stored)

    def claim_guest_session(
        self,
        *,
        guest_id: str,
        user_id: str,
    ) -> dict[str, Any] | None:
        with self._lock:
            session = self.get_guest_session(guest_id)
            if session is None or session["status"] != "active":
                return None
            stored = self._guest_sessions[guest_id]
            stored["status"] = "claimed"
            stored["claimedByUserId"] = user_id
            stored["updatedAt"] = datetime.now(timezone.utc).isoformat()
            return deepcopy(stored)

    def record_agent_usage_event(self, event: dict[str, Any]) -> dict[str, Any]:
        key = (str(event["actorUserId"]), str(event["requestId"]))
        with self._lock:
            existing = self._agent_usage_events.get(key)
            if existing is not None:
                return deepcopy(existing)
            stored = deepcopy(event)
            self._agent_usage_events[key] = stored
            return deepcopy(stored)

    def list_agent_usage_events(
        self,
        *,
        actor_user_id: str,
        workspace_id: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        with self._lock:
            events = [
                deepcopy(event)
                for event in self._agent_usage_events.values()
                if event.get("actorUserId") == actor_user_id
                and (
                    workspace_id is None
                    or event.get("workspaceId") == workspace_id
                )
            ]
        events.sort(
            key=lambda event: (str(event.get("createdAt") or ""), event["eventId"]),
            reverse=True,
        )
        return events[: max(1, min(int(limit), 200))]

    def health(self) -> None:
        return None


class SqliteSaaSStore:
    def __init__(self, db_path: str):
        self.db_path = db_path
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS saas_users (
                    user_id TEXT PRIMARY KEY,
                    email TEXT NOT NULL,
                    email_normalized TEXT NOT NULL UNIQUE,
                    display_name TEXT NOT NULL,
                    password_hash TEXT NOT NULL,
                    auth_version INTEGER NOT NULL DEFAULT 1,
                    status TEXT NOT NULL DEFAULT 'active',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS saas_trial_leads (
                    lead_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    company TEXT NOT NULL,
                    email TEXT NOT NULL DEFAULT '',
                    phone TEXT NOT NULL DEFAULT '',
                    role TEXT NOT NULL,
                    team_size TEXT NOT NULL,
                    contact_time TEXT NOT NULL,
                    scenario TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'new',
                    consent_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE INDEX IF NOT EXISTS idx_saas_trial_leads_created_at
                ON saas_trial_leads(created_at DESC);
                CREATE TABLE IF NOT EXISTS saas_guest_sessions (
                    guest_id TEXT PRIMARY KEY,
                    workspace_id TEXT NOT NULL UNIQUE,
                    status TEXT NOT NULL DEFAULT 'active',
                    expires_at TEXT NOT NULL,
                    max_operations INTEGER NOT NULL,
                    operation_count INTEGER NOT NULL DEFAULT 0,
                    claimed_by_user_id TEXT,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE INDEX IF NOT EXISTS idx_saas_guest_sessions_expires_at
                ON saas_guest_sessions(status, expires_at);
                CREATE TABLE IF NOT EXISTS saas_email_verifications (
                    token_hash TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    used_at TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_saas_email_verifications_user_created
                ON saas_email_verifications(user_id, created_at DESC);
                CREATE TABLE IF NOT EXISTS saas_password_resets (
                    token_hash TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    used_at TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_saas_password_resets_user_created
                ON saas_password_resets(user_id, created_at DESC);
                CREATE TABLE IF NOT EXISTS saas_sessions (
                    session_id TEXT PRIMARY KEY, user_id TEXT NOT NULL, user_agent TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL, expires_at TEXT NOT NULL, last_active_at TEXT NOT NULL, revoked_at TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_saas_sessions_user_active ON saas_sessions(user_id, created_at DESC);
                CREATE TABLE IF NOT EXISTS saas_agent_usage_events (
                    event_id TEXT PRIMARY KEY,
                    request_id TEXT NOT NULL,
                    actor_user_id TEXT NOT NULL,
                    tenant_id TEXT,
                    workspace_id TEXT,
                    conversation_id TEXT,
                    table_id TEXT,
                    provider TEXT NOT NULL,
                    model TEXT NOT NULL,
                    input_tokens INTEGER NOT NULL DEFAULT 0,
                    cached_input_tokens INTEGER NOT NULL DEFAULT 0,
                    output_tokens INTEGER NOT NULL DEFAULT 0,
                    reasoning_output_tokens INTEGER NOT NULL DEFAULT 0,
                    total_tokens INTEGER NOT NULL DEFAULT 0,
                    model_usage_json TEXT NOT NULL DEFAULT '{}',
                    status TEXT NOT NULL DEFAULT 'settled',
                    created_at TEXT NOT NULL,
                    UNIQUE(actor_user_id, request_id)
                );
                CREATE INDEX IF NOT EXISTS idx_saas_agent_usage_actor_created
                ON saas_agent_usage_events(actor_user_id, created_at DESC);
                CREATE INDEX IF NOT EXISTS idx_saas_agent_usage_workspace_created
                ON saas_agent_usage_events(workspace_id, created_at DESC);
                """
            )
            columns = {row[1] for row in conn.execute("PRAGMA table_info(saas_users)")}
            if "auth_version" not in columns:
                conn.execute("ALTER TABLE saas_users ADD COLUMN auth_version INTEGER NOT NULL DEFAULT 1")
            user_columns = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(saas_users)").fetchall()
            }
            if "email_verified_at" not in user_columns:
                conn.execute("ALTER TABLE saas_users ADD COLUMN email_verified_at TEXT")
            if "pending_guest_id" not in user_columns:
                conn.execute(
                    "ALTER TABLE saas_users ADD COLUMN pending_guest_id TEXT NOT NULL DEFAULT ''"
                )

    def create_user(
        self,
        *,
        user_id: str,
        email: str,
        email_normalized: str,
        display_name: str,
        password_hash: str,
        status: str = "active",
        pending_guest_id: str = "",
    ) -> dict[str, Any]:
        try:
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT INTO saas_users (
                        user_id, email, email_normalized, display_name, password_hash,
                        status, pending_guest_id
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        user_id,
                        email,
                        email_normalized,
                        display_name,
                        password_hash,
                        status,
                        pending_guest_id,
                    ),
                )
                row = conn.execute(
                    "SELECT * FROM saas_users WHERE user_id = ?",
                    (user_id,),
                ).fetchone()
        except sqlite3.IntegrityError as exc:
            raise DuplicateEmailError("email already registered") from exc
        return _stored_user(dict(row))

    def get_user_by_email(self, email_normalized: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM saas_users WHERE email_normalized = ?",
                (email_normalized,),
            ).fetchone()
        return _stored_user(dict(row)) if row is not None else None

    def get_user_by_id(self, user_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM saas_users WHERE user_id = ?",
                (user_id,),
            ).fetchone()
        return _stored_user(dict(row)) if row is not None else None

    def update_profile(self, *, user_id: str, display_name: str, updated_at: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE saas_users SET display_name = ?, updated_at = ? WHERE user_id = ?",
                (display_name, updated_at, user_id),
            )
            row = conn.execute("SELECT * FROM saas_users WHERE user_id = ?", (user_id,)).fetchone()
        return _stored_user(dict(row)) if row is not None else None

    def update_password(self, *, user_id: str, password_hash: str, changed_at: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            conn.execute("UPDATE saas_users SET password_hash = ?, auth_version = auth_version + 1, updated_at = ? WHERE user_id = ?", (password_hash, changed_at, user_id))
            row = conn.execute("SELECT * FROM saas_users WHERE user_id = ?", (user_id,)).fetchone()
        return _stored_user(dict(row)) if row is not None else None

    def create_password_reset(self, *, user_id: str, token_hash: str, expires_at: str, created_at: str) -> dict[str, Any]:
        with self._connect() as conn:
            conn.execute("UPDATE saas_password_resets SET used_at = ? WHERE user_id = ? AND used_at IS NULL", (created_at, user_id))
            conn.execute("INSERT INTO saas_password_resets (token_hash, user_id, expires_at, created_at) VALUES (?, ?, ?, ?)", (token_hash, user_id, expires_at, created_at))
        return {"tokenHash": token_hash, "userId": user_id, "expiresAt": expires_at, "createdAt": created_at, "usedAt": None}

    def get_latest_password_reset(self, user_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM saas_password_resets WHERE user_id = ? ORDER BY created_at DESC LIMIT 1", (user_id,)).fetchone()
        return {"tokenHash": row["token_hash"], "userId": row["user_id"], "expiresAt": str(row["expires_at"]), "createdAt": str(row["created_at"]), "usedAt": str(row["used_at"]) if row["used_at"] is not None else None} if row is not None else None

    def invalidate_password_reset(self, *, token_hash: str, invalidated_at: str) -> None:
        with self._connect() as conn:
            conn.execute("UPDATE saas_password_resets SET used_at = ? WHERE token_hash = ? AND used_at IS NULL", (invalidated_at, token_hash))

    def consume_password_reset(self, *, token_hash: str, password_hash: str, reset_at: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM saas_password_resets WHERE token_hash = ? AND used_at IS NULL", (token_hash,)).fetchone()
            if row is None or _timestamp_is_expired(str(row["expires_at"]), now=reset_at):
                return None
            user = conn.execute("SELECT * FROM saas_users WHERE user_id = ? AND status = 'active'", (row["user_id"],)).fetchone()
            if user is None:
                return None
            conn.execute("UPDATE saas_password_resets SET used_at = ? WHERE user_id = ? AND used_at IS NULL", (reset_at, row["user_id"]))
            conn.execute("UPDATE saas_sessions SET revoked_at = ? WHERE user_id = ? AND revoked_at IS NULL", (reset_at, row["user_id"]))
            conn.execute("UPDATE saas_users SET password_hash = ?, auth_version = auth_version + 1, updated_at = ? WHERE user_id = ?", (password_hash, reset_at, row["user_id"]))
            changed = conn.execute("SELECT * FROM saas_users WHERE user_id = ?", (row["user_id"],)).fetchone()
        return _stored_user(dict(changed))

    def create_session(self, *, session_id: str, user_id: str, expires_at: str, created_at: str, user_agent: str = "") -> dict[str, Any]:
        with self._connect() as conn:
            conn.execute("INSERT INTO saas_sessions (session_id, user_id, user_agent, created_at, expires_at, last_active_at) VALUES (?, ?, ?, ?, ?, ?)", (session_id, user_id, user_agent[:512], created_at, expires_at, created_at))
        return {"sessionId": session_id, "userId": user_id, "userAgent": user_agent[:512], "createdAt": created_at, "expiresAt": expires_at, "lastActiveAt": created_at, "revokedAt": None}
    def get_session(self, session_id: str) -> dict[str, Any] | None:
        with self._connect() as conn: row = conn.execute("SELECT * FROM saas_sessions WHERE session_id = ?", (session_id,)).fetchone()
        return {"sessionId": row["session_id"], "userId": row["user_id"], "userAgent": row["user_agent"], "createdAt": str(row["created_at"]), "expiresAt": str(row["expires_at"]), "lastActiveAt": str(row["last_active_at"]), "revokedAt": str(row["revoked_at"]) if row["revoked_at"] is not None else None} if row else None
    def touch_session(self, session_id: str, touched_at: str) -> None:
        with self._connect() as conn: conn.execute("UPDATE saas_sessions SET last_active_at = ? WHERE session_id = ? AND revoked_at IS NULL", (touched_at, session_id))
    def revoke_session(self, *, session_id: str, revoked_at: str) -> bool:
        with self._connect() as conn: return conn.execute("UPDATE saas_sessions SET revoked_at = ? WHERE session_id = ? AND revoked_at IS NULL", (revoked_at, session_id)).rowcount == 1
    def revoke_all_sessions(self, *, user_id: str, revoked_at: str, except_session_id: str = "") -> int:
        with self._connect() as conn: return conn.execute("UPDATE saas_sessions SET revoked_at = ? WHERE user_id = ? AND session_id != ? AND revoked_at IS NULL", (revoked_at, user_id, except_session_id)).rowcount
    def list_sessions(self, user_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn: rows = conn.execute("SELECT * FROM saas_sessions WHERE user_id = ? ORDER BY created_at DESC", (user_id,)).fetchall()
        return [{"sessionId": r["session_id"], "userId": r["user_id"], "userAgent": r["user_agent"], "createdAt": str(r["created_at"]), "expiresAt": str(r["expires_at"]), "lastActiveAt": str(r["last_active_at"]), "revokedAt": str(r["revoked_at"]) if r["revoked_at"] is not None else None} for r in rows]

    def create_email_verification(
        self,
        *,
        user_id: str,
        token_hash: str,
        expires_at: str,
        created_at: str,
    ) -> dict[str, Any]:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE saas_email_verifications
                SET used_at = ?
                WHERE user_id = ? AND used_at IS NULL
                """,
                (created_at, user_id),
            )
            conn.execute(
                """
                INSERT INTO saas_email_verifications (
                    token_hash, user_id, expires_at, created_at
                ) VALUES (?, ?, ?, ?)
                """,
                (token_hash, user_id, expires_at, created_at),
            )
            row = conn.execute(
                "SELECT * FROM saas_email_verifications WHERE token_hash = ?",
                (token_hash,),
            ).fetchone()
        return _email_verification_from_row(dict(row))

    def get_latest_email_verification(self, user_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM saas_email_verifications
                WHERE user_id = ?
                ORDER BY created_at DESC
                LIMIT 1
                """,
                (user_id,),
            ).fetchone()
        return _email_verification_from_row(dict(row)) if row is not None else None

    def invalidate_email_verification(
        self,
        *,
        token_hash: str,
        invalidated_at: str,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE saas_email_verifications
                SET used_at = ?
                WHERE token_hash = ? AND used_at IS NULL
                """,
                (invalidated_at, token_hash),
            )

    def activate_user_by_email_token(
        self,
        *,
        token_hash: str,
        verified_at: str,
    ) -> dict[str, Any] | None:
        with self._connect() as conn:
            token_row = conn.execute(
                """
                SELECT * FROM saas_email_verifications
                WHERE token_hash = ? AND used_at IS NULL
                """,
                (token_hash,),
            ).fetchone()
            if token_row is None or _timestamp_is_expired(
                str(token_row["expires_at"]), now=verified_at
            ):
                return None
            user_row = conn.execute(
                "SELECT * FROM saas_users WHERE user_id = ?",
                (token_row["user_id"],),
            ).fetchone()
            if user_row is None or user_row["status"] != "pending_verification":
                return None
            guest_id = str(user_row["pending_guest_id"] or "")
            conn.execute(
                "UPDATE saas_email_verifications SET used_at = ? WHERE token_hash = ?",
                (verified_at, token_hash),
            )
            conn.execute(
                """
                UPDATE saas_users
                SET status = 'active', email_verified_at = ?, pending_guest_id = '',
                    updated_at = ?
                WHERE user_id = ?
                """,
                (verified_at, verified_at, token_row["user_id"]),
            )
            activated = conn.execute(
                "SELECT * FROM saas_users WHERE user_id = ?",
                (token_row["user_id"],),
            ).fetchone()
        return {"user": _stored_user(dict(activated)), "guestId": guest_id}

    def create_trial_lead(self, payload: dict[str, Any]) -> dict[str, Any]:
        lead_id = payload.get("leadId") or f"lead_{uuid.uuid4().hex}"
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO saas_trial_leads (
                    lead_id, name, company, email, phone, role, team_size,
                    contact_time, scenario, consent_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    lead_id,
                    payload["name"],
                    payload["company"],
                    payload.get("email", ""),
                    payload.get("phone", ""),
                    payload["role"],
                    payload["teamSize"],
                    payload["contactTime"],
                    payload["scenario"],
                    payload["consentAt"],
                ),
            )
            row = conn.execute(
                "SELECT * FROM saas_trial_leads WHERE lead_id = ?",
                (lead_id,),
            ).fetchone()
        return _lead_from_row(dict(row))

    def create_guest_session(
        self,
        *,
        guest_id: str,
        workspace_id: str,
        expires_at: str,
        max_operations: int,
    ) -> dict[str, Any]:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO saas_guest_sessions (
                    guest_id, workspace_id, expires_at, max_operations
                ) VALUES (?, ?, ?, ?)
                """,
                (guest_id, workspace_id, expires_at, max_operations),
            )
            row = conn.execute(
                "SELECT * FROM saas_guest_sessions WHERE guest_id = ?",
                (guest_id,),
            ).fetchone()
        return _guest_from_row(dict(row))

    def get_guest_session(self, guest_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM saas_guest_sessions WHERE guest_id = ?",
                (guest_id,),
            ).fetchone()
        return _guest_from_row(dict(row)) if row is not None else None

    def consume_guest_operation(self, guest_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT * FROM saas_guest_sessions WHERE guest_id = ?",
                (guest_id,),
            ).fetchone()
            if row is None:
                return None
            session = _guest_from_row(dict(row))
            if session["status"] != "active" or session["remainingOperations"] <= 0:
                return None
            conn.execute(
                """
                UPDATE saas_guest_sessions
                SET operation_count = operation_count + 1,
                    updated_at = CURRENT_TIMESTAMP
                WHERE guest_id = ?
                """,
                (guest_id,),
            )
            updated = conn.execute(
                "SELECT * FROM saas_guest_sessions WHERE guest_id = ?",
                (guest_id,),
            ).fetchone()
        return _guest_from_row(dict(updated))

    def claim_guest_session(
        self,
        *,
        guest_id: str,
        user_id: str,
    ) -> dict[str, Any] | None:
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT * FROM saas_guest_sessions WHERE guest_id = ?",
                (guest_id,),
            ).fetchone()
            if row is None or _guest_from_row(dict(row))["status"] != "active":
                return None
            conn.execute(
                """
                UPDATE saas_guest_sessions
                SET status = 'claimed',
                    claimed_by_user_id = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE guest_id = ?
                """,
                (user_id, guest_id),
            )
            updated = conn.execute(
                "SELECT * FROM saas_guest_sessions WHERE guest_id = ?",
                (guest_id,),
            ).fetchone()
        return _guest_from_row(dict(updated))

    def record_agent_usage_event(self, event: dict[str, Any]) -> dict[str, Any]:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO saas_agent_usage_events (
                    event_id, request_id, actor_user_id, tenant_id, workspace_id,
                    conversation_id, table_id, provider, model, input_tokens,
                    cached_input_tokens, output_tokens, reasoning_output_tokens,
                    total_tokens, model_usage_json,
                    status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event["eventId"],
                    event["requestId"],
                    event["actorUserId"],
                    event.get("tenantId"),
                    event.get("workspaceId"),
                    event.get("conversationId"),
                    event.get("tableId"),
                    event["provider"],
                    event["model"],
                    event["inputTokens"],
                    event["cachedInputTokens"],
                    event["outputTokens"],
                    event["reasoningOutputTokens"],
                    event["totalTokens"],
                    json.dumps(event.get("models") or {}, ensure_ascii=False),
                    event["status"],
                    event["createdAt"],
                ),
            )
            row = conn.execute(
                """
                SELECT * FROM saas_agent_usage_events
                WHERE actor_user_id = ? AND request_id = ?
                """,
                (event["actorUserId"], event["requestId"]),
            ).fetchone()
        return _usage_event_from_row(dict(row))

    def list_agent_usage_events(
        self,
        *,
        actor_user_id: str,
        workspace_id: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        effective_limit = max(1, min(int(limit), 200))
        query = """
            SELECT * FROM saas_agent_usage_events
            WHERE actor_user_id = ?
        """
        params: list[Any] = [actor_user_id]
        if workspace_id is not None:
            query += " AND workspace_id = ?"
            params.append(workspace_id)
        query += " ORDER BY created_at DESC, event_id DESC LIMIT ?"
        params.append(effective_limit)
        with self._connect() as conn:
            rows = conn.execute(query, tuple(params)).fetchall()
        return [_usage_event_from_row(dict(row)) for row in rows]

    def health(self) -> None:
        with self._connect() as conn:
            conn.execute("SELECT 1").fetchone()


class PostgresSaaSStore:
    def __init__(
        self,
        *,
        dsn: str | None = None,
        connect_kwargs: dict[str, Any] | None = None,
    ):
        if psycopg2 is None:
            raise RuntimeError("psycopg2 is required for PostgresSaaSStore")
        self.dsn = dsn
        self.connect_kwargs = deepcopy(connect_kwargs or {})
        self._init_db()

    @contextmanager
    def _connect(self):
        conn = (
            psycopg2.connect(self.dsn)
            if self.dsn
            else psycopg2.connect(**self.connect_kwargs)
        )
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("CREATE SCHEMA IF NOT EXISTS saas")
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS saas.users (
                        user_id TEXT PRIMARY KEY,
                        email TEXT NOT NULL,
                        email_normalized TEXT NOT NULL UNIQUE,
                        display_name TEXT NOT NULL,
                        password_hash TEXT NOT NULL,
                        auth_version INTEGER NOT NULL DEFAULT 1,
                        status TEXT NOT NULL DEFAULT 'active',
                        email_verified_at TIMESTAMPTZ,
                        pending_guest_id TEXT NOT NULL DEFAULT '',
                        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                    )
                    """
                )
                cur.execute(
                    "ALTER TABLE saas.users ADD COLUMN IF NOT EXISTS email_verified_at TIMESTAMPTZ"
                )
                cur.execute(
                    "ALTER TABLE saas.users ADD COLUMN IF NOT EXISTS pending_guest_id TEXT NOT NULL DEFAULT ''"
                )
                cur.execute(
                    "ALTER TABLE saas.users ADD COLUMN IF NOT EXISTS auth_version INTEGER NOT NULL DEFAULT 1"
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS saas.email_verifications (
                        token_hash TEXT PRIMARY KEY,
                        user_id TEXT NOT NULL,
                        expires_at TIMESTAMPTZ NOT NULL,
                        created_at TIMESTAMPTZ NOT NULL,
                        used_at TIMESTAMPTZ
                    )
                    """
                )
                cur.execute(
                    """
                    CREATE INDEX IF NOT EXISTS idx_email_verifications_user_created
                    ON saas.email_verifications(user_id, created_at DESC)
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS saas.password_resets (
                        token_hash TEXT PRIMARY KEY,
                        user_id TEXT NOT NULL,
                        expires_at TIMESTAMPTZ NOT NULL,
                        created_at TIMESTAMPTZ NOT NULL,
                        used_at TIMESTAMPTZ
                    )
                    """
                )
                cur.execute(
                    """
                    CREATE INDEX IF NOT EXISTS idx_password_resets_user_created
                    ON saas.password_resets(user_id, created_at DESC)
                    """
                )
                cur.execute("""CREATE TABLE IF NOT EXISTS saas.sessions (session_id TEXT PRIMARY KEY, user_id TEXT NOT NULL, user_agent TEXT NOT NULL DEFAULT '', created_at TIMESTAMPTZ NOT NULL, expires_at TIMESTAMPTZ NOT NULL, last_active_at TIMESTAMPTZ NOT NULL, revoked_at TIMESTAMPTZ)""")
                cur.execute("CREATE INDEX IF NOT EXISTS idx_sessions_user_active ON saas.sessions(user_id, created_at DESC)")
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS saas.agent_usage_events (
                        event_id TEXT PRIMARY KEY,
                        request_id TEXT NOT NULL,
                        actor_user_id TEXT NOT NULL,
                        tenant_id TEXT,
                        workspace_id TEXT,
                        conversation_id TEXT,
                        table_id TEXT,
                        provider TEXT NOT NULL,
                        model TEXT NOT NULL,
                        input_tokens BIGINT NOT NULL DEFAULT 0,
                        cached_input_tokens BIGINT NOT NULL DEFAULT 0,
                        output_tokens BIGINT NOT NULL DEFAULT 0,
                        reasoning_output_tokens BIGINT NOT NULL DEFAULT 0,
                        total_tokens BIGINT NOT NULL DEFAULT 0,
                        model_usage_json JSONB NOT NULL DEFAULT '{}'::jsonb,
                        status TEXT NOT NULL DEFAULT 'settled',
                        created_at TIMESTAMPTZ NOT NULL,
                        UNIQUE(actor_user_id, request_id)
                    )
                    """
                )
                cur.execute(
                    """
                    CREATE INDEX IF NOT EXISTS idx_agent_usage_actor_created
                    ON saas.agent_usage_events(actor_user_id, created_at DESC)
                    """
                )
                cur.execute(
                    """
                    CREATE INDEX IF NOT EXISTS idx_agent_usage_workspace_created
                    ON saas.agent_usage_events(workspace_id, created_at DESC)
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS saas.trial_leads (
                        lead_id TEXT PRIMARY KEY,
                        name TEXT NOT NULL,
                        company TEXT NOT NULL,
                        email TEXT NOT NULL DEFAULT '',
                        phone TEXT NOT NULL DEFAULT '',
                        role TEXT NOT NULL,
                        team_size TEXT NOT NULL,
                        contact_time TEXT NOT NULL,
                        scenario TEXT NOT NULL,
                        status TEXT NOT NULL DEFAULT 'new',
                        consent_at TIMESTAMPTZ NOT NULL,
                        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                    )
                    """
                )
                cur.execute(
                    """
                    CREATE INDEX IF NOT EXISTS idx_trial_leads_created_at
                    ON saas.trial_leads(created_at DESC)
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS saas.guest_sessions (
                        guest_id TEXT PRIMARY KEY,
                        workspace_id TEXT NOT NULL UNIQUE,
                        status TEXT NOT NULL DEFAULT 'active',
                        expires_at TIMESTAMPTZ NOT NULL,
                        max_operations INTEGER NOT NULL,
                        operation_count INTEGER NOT NULL DEFAULT 0,
                        claimed_by_user_id TEXT,
                        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                    )
                    """
                )
                cur.execute(
                    """
                    CREATE INDEX IF NOT EXISTS idx_guest_sessions_expires_at
                    ON saas.guest_sessions(status, expires_at)
                    """
                )

    def create_user(
        self,
        *,
        user_id: str,
        email: str,
        email_normalized: str,
        display_name: str,
        password_hash: str,
        status: str = "active",
        pending_guest_id: str = "",
    ) -> dict[str, Any]:
        try:
            with self._connect() as conn:
                with conn.cursor(cursor_factory=RealDictCursor) as cur:
                    cur.execute(
                        """
                        INSERT INTO saas.users (
                            user_id, email, email_normalized, display_name, password_hash,
                            status, pending_guest_id
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s)
                        RETURNING *
                        """,
                        (
                            user_id,
                            email,
                            email_normalized,
                            display_name,
                            password_hash,
                            status,
                            pending_guest_id,
                        ),
                    )
                    row = cur.fetchone()
        except psycopg2.IntegrityError as exc:
            raise DuplicateEmailError("email already registered") from exc
        return _stored_user(row)

    def get_user_by_email(self, email_normalized: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    "SELECT * FROM saas.users WHERE email_normalized = %s",
                    (email_normalized,),
                )
                row = cur.fetchone()
        return _stored_user(row) if row is not None else None

    def get_user_by_id(self, user_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    "SELECT * FROM saas.users WHERE user_id = %s",
                    (user_id,),
                )
                row = cur.fetchone()
        return _stored_user(row) if row is not None else None

    def update_profile(self, *, user_id: str, display_name: str, updated_at: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    "UPDATE saas.users SET display_name = %s, updated_at = %s WHERE user_id = %s RETURNING *",
                    (display_name, updated_at, user_id),
                )
                row = cur.fetchone()
        return _stored_user(row) if row is not None else None

    def update_password(self, *, user_id: str, password_hash: str, changed_at: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute("UPDATE saas.users SET password_hash = %s, auth_version = auth_version + 1, updated_at = %s WHERE user_id = %s RETURNING *", (password_hash, changed_at, user_id))
                row = cur.fetchone()
        return _stored_user(row) if row is not None else None

    def create_password_reset(self, *, user_id: str, token_hash: str, expires_at: str, created_at: str) -> dict[str, Any]:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("UPDATE saas.password_resets SET used_at = %s WHERE user_id = %s AND used_at IS NULL", (created_at, user_id))
                cur.execute("INSERT INTO saas.password_resets (token_hash, user_id, expires_at, created_at) VALUES (%s, %s, %s, %s)", (token_hash, user_id, expires_at, created_at))
        return {"tokenHash": token_hash, "userId": user_id, "expiresAt": expires_at, "createdAt": created_at, "usedAt": None}

    def get_latest_password_reset(self, user_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute("SELECT * FROM saas.password_resets WHERE user_id = %s ORDER BY created_at DESC LIMIT 1", (user_id,))
                row = cur.fetchone()
        return {"tokenHash": row["token_hash"], "userId": row["user_id"], "expiresAt": str(row["expires_at"]), "createdAt": str(row["created_at"]), "usedAt": str(row["used_at"]) if row["used_at"] is not None else None} if row is not None else None

    def invalidate_password_reset(self, *, token_hash: str, invalidated_at: str) -> None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("UPDATE saas.password_resets SET used_at = %s WHERE token_hash = %s AND used_at IS NULL", (invalidated_at, token_hash))

    def consume_password_reset(self, *, token_hash: str, password_hash: str, reset_at: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute("SELECT * FROM saas.password_resets WHERE token_hash = %s AND used_at IS NULL FOR UPDATE", (token_hash,))
                token = cur.fetchone()
                if token is None or _timestamp_is_expired(str(token["expires_at"]), now=reset_at):
                    return None
                cur.execute("SELECT * FROM saas.users WHERE user_id = %s AND status = 'active' FOR UPDATE", (token["user_id"],))
                if cur.fetchone() is None:
                    return None
                cur.execute("UPDATE saas.password_resets SET used_at = %s WHERE user_id = %s AND used_at IS NULL", (reset_at, token["user_id"]))
                cur.execute("UPDATE saas.sessions SET revoked_at = %s WHERE user_id = %s AND revoked_at IS NULL", (reset_at, token["user_id"]))
                cur.execute("UPDATE saas.users SET password_hash = %s, auth_version = auth_version + 1, updated_at = %s WHERE user_id = %s RETURNING *", (password_hash, reset_at, token["user_id"]))
                user = cur.fetchone()
        return _stored_user(user)

    def create_session(self, *, session_id: str, user_id: str, expires_at: str, created_at: str, user_agent: str = "") -> dict[str, Any]:
        with self._connect() as conn:
            with conn.cursor() as cur: cur.execute("INSERT INTO saas.sessions (session_id, user_id, user_agent, created_at, expires_at, last_active_at) VALUES (%s, %s, %s, %s, %s, %s)", (session_id, user_id, user_agent[:512], created_at, expires_at, created_at))
        return {"sessionId": session_id, "userId": user_id, "userAgent": user_agent[:512], "createdAt": created_at, "expiresAt": expires_at, "lastActiveAt": created_at, "revokedAt": None}
    def get_session(self, session_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur: cur.execute("SELECT * FROM saas.sessions WHERE session_id = %s", (session_id,)); row = cur.fetchone()
        return {"sessionId": row["session_id"], "userId": row["user_id"], "userAgent": row["user_agent"], "createdAt": str(row["created_at"]), "expiresAt": str(row["expires_at"]), "lastActiveAt": str(row["last_active_at"]), "revokedAt": str(row["revoked_at"]) if row["revoked_at"] else None} if row else None
    def touch_session(self, session_id: str, touched_at: str) -> None:
        with self._connect() as conn:
            with conn.cursor() as cur: cur.execute("UPDATE saas.sessions SET last_active_at = %s WHERE session_id = %s AND revoked_at IS NULL", (touched_at, session_id))
    def revoke_session(self, *, session_id: str, revoked_at: str) -> bool:
        with self._connect() as conn:
            with conn.cursor() as cur: cur.execute("UPDATE saas.sessions SET revoked_at = %s WHERE session_id = %s AND revoked_at IS NULL", (revoked_at, session_id)); return cur.rowcount == 1
    def revoke_all_sessions(self, *, user_id: str, revoked_at: str, except_session_id: str = "") -> int:
        with self._connect() as conn:
            with conn.cursor() as cur: cur.execute("UPDATE saas.sessions SET revoked_at = %s WHERE user_id = %s AND session_id != %s AND revoked_at IS NULL", (revoked_at, user_id, except_session_id)); return cur.rowcount
    def list_sessions(self, user_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur: cur.execute("SELECT * FROM saas.sessions WHERE user_id = %s ORDER BY created_at DESC", (user_id,)); rows = cur.fetchall()
        return [{"sessionId": r["session_id"], "userId": r["user_id"], "userAgent": r["user_agent"], "createdAt": str(r["created_at"]), "expiresAt": str(r["expires_at"]), "lastActiveAt": str(r["last_active_at"]), "revokedAt": str(r["revoked_at"]) if r["revoked_at"] else None} for r in rows]

    def create_email_verification(
        self,
        *,
        user_id: str,
        token_hash: str,
        expires_at: str,
        created_at: str,
    ) -> dict[str, Any]:
        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    UPDATE saas.email_verifications
                    SET used_at = %s
                    WHERE user_id = %s AND used_at IS NULL
                    """,
                    (created_at, user_id),
                )
                cur.execute(
                    """
                    INSERT INTO saas.email_verifications (
                        token_hash, user_id, expires_at, created_at
                    ) VALUES (%s, %s, %s, %s)
                    RETURNING *
                    """,
                    (token_hash, user_id, expires_at, created_at),
                )
                row = cur.fetchone()
        return _email_verification_from_row(row)

    def get_latest_email_verification(self, user_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT * FROM saas.email_verifications
                    WHERE user_id = %s
                    ORDER BY created_at DESC
                    LIMIT 1
                    """,
                    (user_id,),
                )
                row = cur.fetchone()
        return _email_verification_from_row(row) if row is not None else None

    def invalidate_email_verification(
        self,
        *,
        token_hash: str,
        invalidated_at: str,
    ) -> None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE saas.email_verifications
                    SET used_at = %s
                    WHERE token_hash = %s AND used_at IS NULL
                    """,
                    (invalidated_at, token_hash),
                )

    def activate_user_by_email_token(
        self,
        *,
        token_hash: str,
        verified_at: str,
    ) -> dict[str, Any] | None:
        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT * FROM saas.email_verifications
                    WHERE token_hash = %s AND used_at IS NULL
                    FOR UPDATE
                    """,
                    (token_hash,),
                )
                token_row = cur.fetchone()
                if token_row is None or _timestamp_is_expired(
                    str(token_row["expires_at"]), now=verified_at
                ):
                    return None
                cur.execute(
                    "SELECT * FROM saas.users WHERE user_id = %s FOR UPDATE",
                    (token_row["user_id"],),
                )
                user_row = cur.fetchone()
                if user_row is None or user_row["status"] != "pending_verification":
                    return None
                guest_id = str(user_row.get("pending_guest_id") or "")
                cur.execute(
                    """
                    UPDATE saas.email_verifications
                    SET used_at = %s
                    WHERE token_hash = %s
                    """,
                    (verified_at, token_hash),
                )
                cur.execute(
                    """
                    UPDATE saas.users
                    SET status = 'active', email_verified_at = %s,
                        pending_guest_id = '', updated_at = %s
                    WHERE user_id = %s
                    RETURNING *
                    """,
                    (verified_at, verified_at, token_row["user_id"]),
                )
                activated = cur.fetchone()
        return {"user": _stored_user(activated), "guestId": guest_id}

    def create_trial_lead(self, payload: dict[str, Any]) -> dict[str, Any]:
        lead_id = payload.get("leadId") or f"lead_{uuid.uuid4().hex}"
        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    INSERT INTO saas.trial_leads (
                        lead_id, name, company, email, phone, role, team_size,
                        contact_time, scenario, consent_at
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    RETURNING *
                    """,
                    (
                        lead_id,
                        payload["name"],
                        payload["company"],
                        payload.get("email", ""),
                        payload.get("phone", ""),
                        payload["role"],
                        payload["teamSize"],
                        payload["contactTime"],
                        payload["scenario"],
                        payload["consentAt"],
                    ),
                )
                row = cur.fetchone()
        return _lead_from_row(row)

    def create_guest_session(
        self,
        *,
        guest_id: str,
        workspace_id: str,
        expires_at: str,
        max_operations: int,
    ) -> dict[str, Any]:
        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    INSERT INTO saas.guest_sessions (
                        guest_id, workspace_id, expires_at, max_operations
                    ) VALUES (%s, %s, %s, %s)
                    RETURNING *
                    """,
                    (guest_id, workspace_id, expires_at, max_operations),
                )
                row = cur.fetchone()
        return _guest_from_row(row)

    def get_guest_session(self, guest_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    "SELECT * FROM saas.guest_sessions WHERE guest_id = %s",
                    (guest_id,),
                )
                row = cur.fetchone()
        return _guest_from_row(row) if row is not None else None

    def consume_guest_operation(self, guest_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    UPDATE saas.guest_sessions
                    SET operation_count = operation_count + 1,
                        updated_at = NOW()
                    WHERE guest_id = %s
                      AND status = 'active'
                      AND expires_at > NOW()
                      AND operation_count < max_operations
                    RETURNING *
                    """,
                    (guest_id,),
                )
                row = cur.fetchone()
        return _guest_from_row(row) if row is not None else None

    def claim_guest_session(
        self,
        *,
        guest_id: str,
        user_id: str,
    ) -> dict[str, Any] | None:
        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    UPDATE saas.guest_sessions
                    SET status = 'claimed',
                        claimed_by_user_id = %s,
                        updated_at = NOW()
                    WHERE guest_id = %s
                      AND status = 'active'
                      AND expires_at > NOW()
                    RETURNING *
                    """,
                    (user_id, guest_id),
                )
                row = cur.fetchone()
        return _guest_from_row(row) if row is not None else None

    def record_agent_usage_event(self, event: dict[str, Any]) -> dict[str, Any]:
        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    INSERT INTO saas.agent_usage_events (
                        event_id, request_id, actor_user_id, tenant_id, workspace_id,
                        conversation_id, table_id, provider, model, input_tokens,
                        cached_input_tokens, output_tokens, reasoning_output_tokens,
                        total_tokens, model_usage_json,
                        status, created_at
                    ) VALUES (
                        %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                        %s, %s, %s, %s, %s::jsonb, %s, %s
                    )
                    ON CONFLICT (actor_user_id, request_id) DO NOTHING
                    RETURNING *
                    """,
                    (
                        event["eventId"],
                        event["requestId"],
                        event["actorUserId"],
                        event.get("tenantId"),
                        event.get("workspaceId"),
                        event.get("conversationId"),
                        event.get("tableId"),
                        event["provider"],
                        event["model"],
                        event["inputTokens"],
                        event["cachedInputTokens"],
                        event["outputTokens"],
                        event["reasoningOutputTokens"],
                        event["totalTokens"],
                        json.dumps(event.get("models") or {}, ensure_ascii=False),
                        event["status"],
                        event["createdAt"],
                    ),
                )
                row = cur.fetchone()
                if row is None:
                    cur.execute(
                        """
                        SELECT * FROM saas.agent_usage_events
                        WHERE actor_user_id = %s AND request_id = %s
                        """,
                        (event["actorUserId"], event["requestId"]),
                    )
                    row = cur.fetchone()
        return _usage_event_from_row(row)

    def list_agent_usage_events(
        self,
        *,
        actor_user_id: str,
        workspace_id: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        effective_limit = max(1, min(int(limit), 200))
        query = """
            SELECT * FROM saas.agent_usage_events
            WHERE actor_user_id = %s
        """
        params: list[Any] = [actor_user_id]
        if workspace_id is not None:
            query += " AND workspace_id = %s"
            params.append(workspace_id)
        query += " ORDER BY created_at DESC, event_id DESC LIMIT %s"
        params.append(effective_limit)
        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(query, tuple(params))
                rows = cur.fetchall()
        return [_usage_event_from_row(row) for row in rows]

    def health(self) -> None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")


def _default_sqlite_path() -> str:
    configured = (os.getenv("SAAS_SQLITE_PATH") or "").strip()
    if configured:
        return configured
    return str(Path(__file__).resolve().parents[2] / "data" / "saas.sqlite3")


def build_saas_store() -> SaaSStore:
    backend = (os.getenv("SAAS_STORE_BACKEND") or "").strip().lower()
    if not backend:
        backend = (
            "postgres"
            if (os.getenv("TABLE_V2_POSTGRES_DSN") or os.getenv("TABLE_V2_POSTGRES_HOST"))
            else "sqlite"
        )
    if backend == "memory":
        return InMemorySaaSStore()
    if backend == "postgres":
        dsn = (os.getenv("SAAS_POSTGRES_DSN") or "").strip()
        dsn = dsn or (os.getenv("TABLE_V2_POSTGRES_DSN") or "").strip()
        if dsn:
            return PostgresSaaSStore(dsn=dsn)
        return PostgresSaaSStore(
            connect_kwargs={
                "host": os.getenv("SAAS_POSTGRES_HOST")
                or os.getenv("TABLE_V2_POSTGRES_HOST", "127.0.0.1"),
                "port": int(
                    os.getenv("SAAS_POSTGRES_PORT")
                    or os.getenv("TABLE_V2_POSTGRES_PORT", "5432")
                ),
                "dbname": os.getenv("SAAS_POSTGRES_DB")
                or os.getenv("TABLE_V2_POSTGRES_DB", "postgres"),
                "user": os.getenv("SAAS_POSTGRES_USER")
                or os.getenv("TABLE_V2_POSTGRES_USER", "postgres"),
                "password": os.getenv("SAAS_POSTGRES_PASSWORD")
                or os.getenv("TABLE_V2_POSTGRES_PASSWORD", ""),
            }
        )
    return SqliteSaaSStore(_default_sqlite_path())


_saas_store: SaaSStore | None = None


def get_saas_store() -> SaaSStore:
    global _saas_store
    if _saas_store is None:
        _saas_store = build_saas_store()
    return _saas_store


def reset_saas_store(store: SaaSStore | None = None) -> SaaSStore:
    global _saas_store
    _saas_store = store or build_saas_store()
    return _saas_store
