"""Persistence for workspace membership, invitations, and single-writer leases."""

from __future__ import annotations

import os
import sqlite3
from threading import Lock
import threading
import uuid
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Protocol

from app.table_engine_v2.store import DEFAULT_SQLITE_DB_PATH


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def to_iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat()


def is_expired(value: str | None, *, now: datetime | None = None) -> bool:
    if not value:
        return True
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed <= (now or utc_now())
    except ValueError:
        return True


class CollaborationStoreV2(Protocol):
    def ensure_owner_member(self, workspace_id: str, user_id: str) -> dict[str, Any]: ...
    def get_member(self, workspace_id: str, user_id: str) -> dict[str, Any] | None: ...
    def list_members(self, workspace_id: str) -> list[dict[str, Any]]: ...
    def list_workspace_ids_for_user(self, user_id: str) -> list[str]: ...
    def count_active_members(self, workspace_id: str) -> int: ...
    def create_invite(self, invite: dict[str, Any]) -> dict[str, Any]: ...
    def list_invites(self, workspace_id: str) -> list[dict[str, Any]]: ...
    def accept_invite(self, token_hash: str, user_id: str, email: str) -> dict[str, Any] | None: ...
    def update_member_role(self, workspace_id: str, user_id: str, role: str) -> dict[str, Any] | None: ...
    def remove_member(self, workspace_id: str, user_id: str) -> bool: ...
    def delete_workspace(self, workspace_id: str) -> None: ...
    def get_lease(self, table_id: str) -> dict[str, Any] | None: ...
    def delete_table_lease(self, table_id: str) -> None: ...
    def acquire_lease(self, table_id: str, user_id: str, ttl_seconds: int, *, force: bool = False) -> dict[str, Any]: ...
    def renew_lease(self, table_id: str, user_id: str, lease_id: str, fencing_token: int, ttl_seconds: int) -> dict[str, Any] | None: ...
    def release_lease(self, table_id: str, user_id: str, lease_id: str, fencing_token: int) -> bool: ...
    def begin_lease_commit(self, table_id: str, user_id: str, lease_id: str, fencing_token: int, ttl_seconds: int) -> bool: ...
    def finish_lease_commit(self, table_id: str, user_id: str, lease_id: str, fencing_token: int, ttl_seconds: int) -> bool: ...


def _member(workspace_id: str, user_id: str, role: str, *, invited_by: str = "") -> dict[str, Any]:
    now = to_iso(utc_now())
    return {
        "workspaceId": workspace_id,
        "userId": user_id,
        "role": role,
        "status": "active",
        "invitedBy": invited_by,
        "createdAt": now,
        "updatedAt": now,
    }


class InMemoryCollaborationStoreV2:
    def __init__(self) -> None:
        self.members: dict[tuple[str, str], dict[str, Any]] = {}
        self.invites: dict[str, dict[str, Any]] = {}
        self.invite_ids_by_hash: dict[str, str] = {}
        self.leases: dict[str, dict[str, Any]] = {}
        self._lock = threading.RLock()

    def ensure_owner_member(self, workspace_id: str, user_id: str) -> dict[str, Any]:
        with self._lock:
            key = (workspace_id, user_id)
            current = self.members.get(key)
            if current is None:
                current = _member(workspace_id, user_id, "owner")
                self.members[key] = current
            return deepcopy(current)

    def get_member(self, workspace_id: str, user_id: str) -> dict[str, Any] | None:
        with self._lock:
            value = self.members.get((workspace_id, user_id))
            return deepcopy(value) if value is not None else None

    def list_members(self, workspace_id: str) -> list[dict[str, Any]]:
        with self._lock:
            values = [deepcopy(v) for (wid, _), v in self.members.items() if wid == workspace_id and v["status"] == "active"]
        return sorted(values, key=lambda item: (item["role"] != "owner", item["createdAt"], item["userId"]))

    def list_workspace_ids_for_user(self, user_id: str) -> list[str]:
        with self._lock:
            return sorted({wid for (wid, uid), value in self.members.items() if uid == user_id and value["status"] == "active"})

    def count_active_members(self, workspace_id: str) -> int:
        return len(self.list_members(workspace_id))

    def create_invite(self, invite: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            current_id = self.invite_ids_by_hash.get(invite["tokenHash"])
            if current_id:
                return deepcopy(self.invites[current_id])
            self.invites[invite["inviteId"]] = deepcopy(invite)
            self.invite_ids_by_hash[invite["tokenHash"]] = invite["inviteId"]
            return deepcopy(invite)

    def list_invites(self, workspace_id: str) -> list[dict[str, Any]]:
        with self._lock:
            values = [deepcopy(v) for v in self.invites.values() if v["workspaceId"] == workspace_id]
        return sorted(values, key=lambda item: item["createdAt"], reverse=True)

    def accept_invite(self, token_hash: str, user_id: str, email: str) -> dict[str, Any] | None:
        with self._lock:
            invite_id = self.invite_ids_by_hash.get(token_hash)
            invite = self.invites.get(invite_id or "")
            if invite is None or invite["status"] != "pending" or is_expired(invite["expiresAt"]):
                return None
            if invite["emailNormalized"] != email.strip().lower():
                return None
            now = to_iso(utc_now())
            invite["status"] = "accepted"
            invite["acceptedByUserId"] = user_id
            invite["acceptedAt"] = now
            membership = _member(invite["workspaceId"], user_id, invite["role"], invited_by=invite["invitedByUserId"])
            self.members[(invite["workspaceId"], user_id)] = membership
            return {"invite": deepcopy(invite), "member": deepcopy(membership)}

    def update_member_role(self, workspace_id: str, user_id: str, role: str) -> dict[str, Any] | None:
        with self._lock:
            current = self.members.get((workspace_id, user_id))
            if current is None or current["status"] != "active":
                return None
            current["role"] = role
            current["updatedAt"] = to_iso(utc_now())
            return deepcopy(current)

    def remove_member(self, workspace_id: str, user_id: str) -> bool:
        with self._lock:
            current = self.members.get((workspace_id, user_id))
            if current is None or current["status"] != "active":
                return False
            current["status"] = "removed"
            current["updatedAt"] = to_iso(utc_now())
            return True

    def delete_workspace(self, workspace_id: str) -> None:
        with self._lock:
            self.members = {
                key: value for key, value in self.members.items() if key[0] != workspace_id
            }
            invite_ids = [
                invite_id
                for invite_id, invite in self.invites.items()
                if invite.get("workspaceId") == workspace_id
            ]
            for invite_id in invite_ids:
                invite = self.invites.pop(invite_id, None)
                if invite is not None:
                    self.invite_ids_by_hash.pop(str(invite.get("tokenHash") or ""), None)

    def get_lease(self, table_id: str) -> dict[str, Any] | None:
        with self._lock:
            value = self.leases.get(table_id)
            return deepcopy(value) if value is not None else None

    def delete_table_lease(self, table_id: str) -> None:
        with self._lock:
            self.leases.pop(table_id, None)

    def acquire_lease(self, table_id: str, user_id: str, ttl_seconds: int, *, force: bool = False) -> dict[str, Any]:
        with self._lock:
            now = utc_now()
            current = self.leases.get(table_id)
            active = current is not None and current.get("status") in {"active", "committing"} and not is_expired(current.get("expiresAt"), now=now)
            if active and current["holderUserId"] == user_id:
                return deepcopy(current)
            if active and (not force or current.get("status") == "committing"):
                return deepcopy(current)
            token = int((current or {}).get("fencingToken") or 0) + 1
            lease = {
                "tableId": table_id,
                "leaseId": "lease_" + uuid.uuid4().hex,
                "holderUserId": user_id,
                "fencingToken": token,
                "status": "active",
                "acquiredAt": to_iso(now),
                "expiresAt": to_iso(now + timedelta(seconds=ttl_seconds)),
                "updatedAt": to_iso(now),
            }
            self.leases[table_id] = lease
            return deepcopy(lease)

    def renew_lease(self, table_id: str, user_id: str, lease_id: str, fencing_token: int, ttl_seconds: int) -> dict[str, Any] | None:
        with self._lock:
            now = utc_now()
            current = self.leases.get(table_id)
            if current is None or current.get("status") != "active" or is_expired(current.get("expiresAt"), now=now):
                return None
            if current["holderUserId"] != user_id or current["leaseId"] != lease_id or current["fencingToken"] != fencing_token:
                return None
            current["expiresAt"] = to_iso(now + timedelta(seconds=ttl_seconds))
            current["updatedAt"] = to_iso(now)
            return deepcopy(current)

    def release_lease(self, table_id: str, user_id: str, lease_id: str, fencing_token: int) -> bool:
        with self._lock:
            current = self.leases.get(table_id)
            if current is None or current.get("status") != "active":
                return False
            if current["holderUserId"] != user_id or current["leaseId"] != lease_id or current["fencingToken"] != fencing_token:
                return False
            current["status"] = "released"
            current["updatedAt"] = to_iso(utc_now())
            return True

    def begin_lease_commit(self, table_id: str, user_id: str, lease_id: str, fencing_token: int, ttl_seconds: int) -> bool:
        with self._lock:
            now = utc_now()
            current = self.leases.get(table_id)
            if current is None or current.get("status") != "active" or is_expired(current.get("expiresAt"), now=now):
                return False
            if current["holderUserId"] != user_id or current["leaseId"] != lease_id or current["fencingToken"] != fencing_token:
                return False
            current["status"] = "committing"
            current["expiresAt"] = to_iso(now + timedelta(seconds=ttl_seconds))
            current["updatedAt"] = to_iso(now)
            return True

    def finish_lease_commit(self, table_id: str, user_id: str, lease_id: str, fencing_token: int, ttl_seconds: int) -> bool:
        with self._lock:
            current = self.leases.get(table_id)
            if current is None or current.get("status") != "committing":
                return False
            if current["holderUserId"] != user_id or current["leaseId"] != lease_id or current["fencingToken"] != fencing_token:
                return False
            now = utc_now()
            current["status"] = "active"
            current["expiresAt"] = to_iso(now + timedelta(seconds=ttl_seconds))
            current["updatedAt"] = to_iso(now)
            return True


class SqliteCollaborationStoreV2:
    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=30)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS workspace_members_v2 (
                    workspace_id TEXT NOT NULL, user_id TEXT NOT NULL, role TEXT NOT NULL,
                    status TEXT NOT NULL, invited_by TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                    PRIMARY KEY (workspace_id, user_id)
                );
                CREATE INDEX IF NOT EXISTS idx_workspace_members_v2_user
                    ON workspace_members_v2(user_id, status);
                CREATE TABLE IF NOT EXISTS workspace_invites_v2 (
                    invite_id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL,
                    email_normalized TEXT NOT NULL, role TEXT NOT NULL,
                    token_hash TEXT NOT NULL UNIQUE, status TEXT NOT NULL,
                    invited_by_user_id TEXT NOT NULL, expires_at TEXT NOT NULL,
                    accepted_by_user_id TEXT, accepted_at TEXT,
                    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_workspace_invites_v2_workspace
                    ON workspace_invites_v2(workspace_id, status);
                CREATE TABLE IF NOT EXISTS table_edit_leases_v2 (
                    table_id TEXT PRIMARY KEY, lease_id TEXT NOT NULL,
                    holder_user_id TEXT NOT NULL, fencing_token INTEGER NOT NULL,
                    status TEXT NOT NULL, acquired_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL, updated_at TEXT NOT NULL
                );
                """
            )

    @staticmethod
    def _member_from_row(row: sqlite3.Row) -> dict[str, Any]:
        return {"workspaceId": row["workspace_id"], "userId": row["user_id"], "role": row["role"], "status": row["status"], "invitedBy": row["invited_by"], "createdAt": row["created_at"], "updatedAt": row["updated_at"]}

    @staticmethod
    def _invite_from_row(row: sqlite3.Row) -> dict[str, Any]:
        return {"inviteId": row["invite_id"], "workspaceId": row["workspace_id"], "emailNormalized": row["email_normalized"], "role": row["role"], "tokenHash": row["token_hash"], "status": row["status"], "invitedByUserId": row["invited_by_user_id"], "expiresAt": row["expires_at"], "acceptedByUserId": row["accepted_by_user_id"], "acceptedAt": row["accepted_at"], "createdAt": row["created_at"], "updatedAt": row["updated_at"]}

    @staticmethod
    def _lease_from_row(row: sqlite3.Row) -> dict[str, Any]:
        return {"tableId": row["table_id"], "leaseId": row["lease_id"], "holderUserId": row["holder_user_id"], "fencingToken": int(row["fencing_token"]), "status": row["status"], "acquiredAt": row["acquired_at"], "expiresAt": row["expires_at"], "updatedAt": row["updated_at"]}

    def ensure_owner_member(self, workspace_id: str, user_id: str) -> dict[str, Any]:
        now = to_iso(utc_now())
        with self._connect() as conn:
            conn.execute("INSERT INTO workspace_members_v2 (workspace_id,user_id,role,status,created_at,updated_at) VALUES (?,?, 'owner','active',?,?) ON CONFLICT(workspace_id,user_id) DO NOTHING", (workspace_id, user_id, now, now))
            row = conn.execute("SELECT * FROM workspace_members_v2 WHERE workspace_id=? AND user_id=?", (workspace_id, user_id)).fetchone()
        return self._member_from_row(row)

    def get_member(self, workspace_id: str, user_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM workspace_members_v2 WHERE workspace_id=? AND user_id=?", (workspace_id, user_id)).fetchone()
        return self._member_from_row(row) if row else None

    def list_members(self, workspace_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM workspace_members_v2 WHERE workspace_id=? AND status='active' ORDER BY CASE role WHEN 'owner' THEN 0 WHEN 'editor' THEN 1 ELSE 2 END, created_at, user_id", (workspace_id,)).fetchall()
        return [self._member_from_row(row) for row in rows]

    def list_workspace_ids_for_user(self, user_id: str) -> list[str]:
        with self._connect() as conn:
            rows = conn.execute("SELECT workspace_id FROM workspace_members_v2 WHERE user_id=? AND status='active' ORDER BY workspace_id", (user_id,)).fetchall()
        return [row["workspace_id"] for row in rows]

    def count_active_members(self, workspace_id: str) -> int:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS count FROM workspace_members_v2 WHERE workspace_id=? AND status='active'", (workspace_id,)).fetchone()
        return int(row["count"])

    def create_invite(self, invite: dict[str, Any]) -> dict[str, Any]:
        with self._connect() as conn:
            conn.execute("INSERT INTO workspace_invites_v2 (invite_id,workspace_id,email_normalized,role,token_hash,status,invited_by_user_id,expires_at,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)", (invite["inviteId"], invite["workspaceId"], invite["emailNormalized"], invite["role"], invite["tokenHash"], invite["status"], invite["invitedByUserId"], invite["expiresAt"], invite["createdAt"], invite["updatedAt"]))
            row = conn.execute("SELECT * FROM workspace_invites_v2 WHERE invite_id=?", (invite["inviteId"],)).fetchone()
        return self._invite_from_row(row)

    def list_invites(self, workspace_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM workspace_invites_v2 WHERE workspace_id=? ORDER BY created_at DESC", (workspace_id,)).fetchall()
        return [self._invite_from_row(row) for row in rows]

    def accept_invite(self, token_hash: str, user_id: str, email: str) -> dict[str, Any] | None:
        now = utc_now()
        now_iso = to_iso(now)
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT * FROM workspace_invites_v2 WHERE token_hash=?", (token_hash,)).fetchone()
            if row is None or row["status"] != "pending" or is_expired(row["expires_at"], now=now) or row["email_normalized"] != email.strip().lower():
                conn.rollback()
                return None
            conn.execute("UPDATE workspace_invites_v2 SET status='accepted', accepted_by_user_id=?, accepted_at=?, updated_at=? WHERE invite_id=?", (user_id, now_iso, now_iso, row["invite_id"]))
            conn.execute("INSERT INTO workspace_members_v2 (workspace_id,user_id,role,status,invited_by,created_at,updated_at) VALUES (?,?,?,'active',?,?,?) ON CONFLICT(workspace_id,user_id) DO UPDATE SET role=excluded.role,status='active',invited_by=excluded.invited_by,updated_at=excluded.updated_at", (row["workspace_id"], user_id, row["role"], row["invited_by_user_id"], now_iso, now_iso))
            invite_row = conn.execute("SELECT * FROM workspace_invites_v2 WHERE invite_id=?", (row["invite_id"],)).fetchone()
            member_row = conn.execute("SELECT * FROM workspace_members_v2 WHERE workspace_id=? AND user_id=?", (row["workspace_id"], user_id)).fetchone()
            conn.commit()
            return {"invite": self._invite_from_row(invite_row), "member": self._member_from_row(member_row)}
        finally:
            conn.close()

    def update_member_role(self, workspace_id: str, user_id: str, role: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            conn.execute("UPDATE workspace_members_v2 SET role=?,updated_at=? WHERE workspace_id=? AND user_id=? AND status='active'", (role, to_iso(utc_now()), workspace_id, user_id))
            row = conn.execute("SELECT * FROM workspace_members_v2 WHERE workspace_id=? AND user_id=? AND status='active'", (workspace_id, user_id)).fetchone()
        return self._member_from_row(row) if row else None

    def remove_member(self, workspace_id: str, user_id: str) -> bool:
        with self._connect() as conn:
            result = conn.execute("UPDATE workspace_members_v2 SET status='removed',updated_at=? WHERE workspace_id=? AND user_id=? AND status='active'", (to_iso(utc_now()), workspace_id, user_id))
        return result.rowcount > 0

    def delete_workspace(self, workspace_id: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM workspace_invites_v2 WHERE workspace_id=?", (workspace_id,))
            conn.execute("DELETE FROM workspace_members_v2 WHERE workspace_id=?", (workspace_id,))

    def get_lease(self, table_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM table_edit_leases_v2 WHERE table_id=?", (table_id,)).fetchone()
        return self._lease_from_row(row) if row else None

    def delete_table_lease(self, table_id: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM table_edit_leases_v2 WHERE table_id=?", (table_id,))

    def acquire_lease(self, table_id: str, user_id: str, ttl_seconds: int, *, force: bool = False) -> dict[str, Any]:
        now = utc_now()
        now_iso = to_iso(now)
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT * FROM table_edit_leases_v2 WHERE table_id=?", (table_id,)).fetchone()
            current = self._lease_from_row(row) if row else None
            active = current is not None and current["status"] in {"active", "committing"} and not is_expired(current["expiresAt"], now=now)
            if active and current["holderUserId"] == user_id:
                conn.commit()
                return current
            if active and (not force or current["status"] == "committing"):
                conn.commit()
                return current
            lease_id = "lease_" + uuid.uuid4().hex
            fencing_token = int((current or {}).get("fencingToken") or 0) + 1
            expires_at = to_iso(now + timedelta(seconds=ttl_seconds))
            conn.execute("INSERT INTO table_edit_leases_v2 (table_id,lease_id,holder_user_id,fencing_token,status,acquired_at,expires_at,updated_at) VALUES (?,?,?,?, 'active',?,?,?) ON CONFLICT(table_id) DO UPDATE SET lease_id=excluded.lease_id,holder_user_id=excluded.holder_user_id,fencing_token=excluded.fencing_token,status='active',acquired_at=excluded.acquired_at,expires_at=excluded.expires_at,updated_at=excluded.updated_at", (table_id, lease_id, user_id, fencing_token, now_iso, expires_at, now_iso))
            conn.commit()
            return {"tableId": table_id, "leaseId": lease_id, "holderUserId": user_id, "fencingToken": fencing_token, "status": "active", "acquiredAt": now_iso, "expiresAt": expires_at, "updatedAt": now_iso}
        finally:
            conn.close()

    def renew_lease(self, table_id: str, user_id: str, lease_id: str, fencing_token: int, ttl_seconds: int) -> dict[str, Any] | None:
        now = utc_now()
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM table_edit_leases_v2 WHERE table_id=?", (table_id,)).fetchone()
            if row is None or row["status"] != "active" or is_expired(row["expires_at"], now=now) or row["holder_user_id"] != user_id or row["lease_id"] != lease_id or int(row["fencing_token"]) != fencing_token:
                return None
            conn.execute("UPDATE table_edit_leases_v2 SET expires_at=?,updated_at=? WHERE table_id=?", (to_iso(now + timedelta(seconds=ttl_seconds)), to_iso(now), table_id))
            updated = conn.execute("SELECT * FROM table_edit_leases_v2 WHERE table_id=?", (table_id,)).fetchone()
        return self._lease_from_row(updated)

    def release_lease(self, table_id: str, user_id: str, lease_id: str, fencing_token: int) -> bool:
        with self._connect() as conn:
            result = conn.execute("UPDATE table_edit_leases_v2 SET status='released',updated_at=? WHERE table_id=? AND holder_user_id=? AND lease_id=? AND fencing_token=? AND status='active'", (to_iso(utc_now()), table_id, user_id, lease_id, fencing_token))
        return result.rowcount > 0

    def begin_lease_commit(self, table_id: str, user_id: str, lease_id: str, fencing_token: int, ttl_seconds: int) -> bool:
        now = utc_now()
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT * FROM table_edit_leases_v2 WHERE table_id=?", (table_id,)).fetchone()
            if row is None or row["status"] != "active" or is_expired(row["expires_at"], now=now) or row["holder_user_id"] != user_id or row["lease_id"] != lease_id or int(row["fencing_token"]) != fencing_token:
                conn.rollback()
                return False
            result = conn.execute("UPDATE table_edit_leases_v2 SET status='committing',expires_at=?,updated_at=? WHERE table_id=? AND status='active' AND fencing_token=?", (to_iso(now + timedelta(seconds=ttl_seconds)), to_iso(now), table_id, fencing_token))
            conn.commit()
            return result.rowcount > 0
        finally:
            conn.close()

    def finish_lease_commit(self, table_id: str, user_id: str, lease_id: str, fencing_token: int, ttl_seconds: int) -> bool:
        now = utc_now()
        with self._connect() as conn:
            result = conn.execute("UPDATE table_edit_leases_v2 SET status='active',expires_at=?,updated_at=? WHERE table_id=? AND holder_user_id=? AND lease_id=? AND fencing_token=? AND status='committing'", (to_iso(now + timedelta(seconds=ttl_seconds)), to_iso(now), table_id, user_id, lease_id, fencing_token))
        return result.rowcount > 0


def _default_db_path() -> str:
    configured = (os.getenv("COLLABORATION_V2_SQLITE_PATH") or "").strip()
    if configured:
        return configured
    table_path = Path(os.getenv("TABLE_V2_SQLITE_PATH") or str(DEFAULT_SQLITE_DB_PATH))
    return str(table_path.with_name("collaboration_v2.sqlite3"))


def _build_store() -> CollaborationStoreV2:
    from app.developer.storage import get_custom_store

    custom_store = get_custom_store("collaboration")
    if custom_store is not None:
        return custom_store

    backend = (os.getenv("COLLABORATION_V2_STORE_BACKEND") or "").strip().lower()
    if not backend:
        backend = (os.getenv("WORKSPACE_V2_STORE_BACKEND") or os.getenv("TABLE_V2_STORE_BACKEND") or "sqlite").strip().lower()
    if backend == "memory":
        return InMemoryCollaborationStoreV2()
    if backend == "postgres":
        from app.services.collaboration_store_postgres_v2 import PostgresCollaborationStoreV2

        dsn = (os.getenv("COLLABORATION_V2_POSTGRES_DSN") or os.getenv("WORKSPACE_V2_POSTGRES_DSN") or os.getenv("TABLE_V2_POSTGRES_DSN") or "").strip()
        if dsn:
            return PostgresCollaborationStoreV2(dsn=dsn)
        return PostgresCollaborationStoreV2(
            connect_kwargs={
                "host": os.getenv("COLLABORATION_V2_POSTGRES_HOST") or os.getenv("WORKSPACE_V2_POSTGRES_HOST") or os.getenv("TABLE_V2_POSTGRES_HOST", "127.0.0.1"),
                "port": int(os.getenv("COLLABORATION_V2_POSTGRES_PORT") or os.getenv("WORKSPACE_V2_POSTGRES_PORT") or os.getenv("TABLE_V2_POSTGRES_PORT", "5432")),
                "dbname": os.getenv("COLLABORATION_V2_POSTGRES_DB") or os.getenv("WORKSPACE_V2_POSTGRES_DB") or os.getenv("TABLE_V2_POSTGRES_DB", "postgres"),
                "user": os.getenv("COLLABORATION_V2_POSTGRES_USER") or os.getenv("WORKSPACE_V2_POSTGRES_USER") or os.getenv("TABLE_V2_POSTGRES_USER", "postgres"),
                "password": os.getenv("COLLABORATION_V2_POSTGRES_PASSWORD") or os.getenv("WORKSPACE_V2_POSTGRES_PASSWORD") or os.getenv("TABLE_V2_POSTGRES_PASSWORD", ""),
            }
        )
    return SqliteCollaborationStoreV2(_default_db_path())


_store: CollaborationStoreV2 | None = None
_store_lock = Lock()


def get_collaboration_store_v2() -> CollaborationStoreV2:
    from app.developer.storage import get_custom_store

    custom_store = get_custom_store("collaboration")
    if custom_store is not None:
        return custom_store

    global _store
    if _store is None:
        with _store_lock:
            if _store is None:
                _store = _build_store()
    return _store


def reset_collaboration_store_v2(store: CollaborationStoreV2 | None = None) -> CollaborationStoreV2:
    global _store
    with _store_lock:
        _store = store or _build_store()
        return _store
