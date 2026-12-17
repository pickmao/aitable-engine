"""PostgreSQL persistence for C1 collaboration state."""

from __future__ import annotations

import uuid
from contextlib import contextmanager
from copy import deepcopy
from datetime import timedelta
from typing import Any

try:
    import psycopg2
    from psycopg2.extras import RealDictCursor
except ImportError:  # pragma: no cover - optional dependency
    psycopg2 = None
    RealDictCursor = None

from app.services.collaboration_store_v2 import is_expired, to_iso, utc_now


class PostgresCollaborationStoreV2:
    def __init__(
        self,
        *,
        dsn: str | None = None,
        connect_kwargs: dict[str, Any] | None = None,
    ) -> None:
        if psycopg2 is None or RealDictCursor is None:
            raise RuntimeError("psycopg2 is required for PostgresCollaborationStoreV2")
        self.dsn = dsn
        self.connect_kwargs = deepcopy(connect_kwargs or {})
        self._init_db()

    @contextmanager
    def _connect(self):
        conn = psycopg2.connect(self.dsn) if self.dsn else psycopg2.connect(**self.connect_kwargs)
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
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS workspace_members_v2 (
                        workspace_id TEXT NOT NULL,
                        user_id TEXT NOT NULL,
                        role TEXT NOT NULL,
                        status TEXT NOT NULL,
                        invited_by TEXT NOT NULL DEFAULT '',
                        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                        PRIMARY KEY (workspace_id, user_id)
                    )
                    """
                )
                cur.execute(
                    """
                    CREATE INDEX IF NOT EXISTS idx_workspace_members_v2_user
                    ON workspace_members_v2(user_id, status)
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS workspace_invites_v2 (
                        invite_id TEXT PRIMARY KEY,
                        workspace_id TEXT NOT NULL,
                        email_normalized TEXT NOT NULL,
                        role TEXT NOT NULL,
                        token_hash TEXT NOT NULL UNIQUE,
                        status TEXT NOT NULL,
                        invited_by_user_id TEXT NOT NULL,
                        expires_at TIMESTAMPTZ NOT NULL,
                        accepted_by_user_id TEXT,
                        accepted_at TIMESTAMPTZ,
                        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                    )
                    """
                )
                cur.execute(
                    """
                    CREATE INDEX IF NOT EXISTS idx_workspace_invites_v2_workspace
                    ON workspace_invites_v2(workspace_id, status)
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS table_edit_leases_v2 (
                        table_id TEXT PRIMARY KEY,
                        lease_id TEXT NOT NULL,
                        holder_user_id TEXT NOT NULL,
                        fencing_token BIGINT NOT NULL,
                        status TEXT NOT NULL,
                        acquired_at TIMESTAMPTZ NOT NULL,
                        expires_at TIMESTAMPTZ NOT NULL,
                        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                    )
                    """
                )

    @staticmethod
    def _member(row: dict[str, Any]) -> dict[str, Any]:
        return {
            "workspaceId": row["workspace_id"],
            "userId": row["user_id"],
            "role": row["role"],
            "status": row["status"],
            "invitedBy": row["invited_by"],
            "createdAt": to_iso(row["created_at"]),
            "updatedAt": to_iso(row["updated_at"]),
        }

    @staticmethod
    def _invite(row: dict[str, Any]) -> dict[str, Any]:
        return {
            "inviteId": row["invite_id"],
            "workspaceId": row["workspace_id"],
            "emailNormalized": row["email_normalized"],
            "role": row["role"],
            "tokenHash": row["token_hash"],
            "status": row["status"],
            "invitedByUserId": row["invited_by_user_id"],
            "expiresAt": to_iso(row["expires_at"]),
            "acceptedByUserId": row["accepted_by_user_id"],
            "acceptedAt": to_iso(row["accepted_at"]) if row["accepted_at"] else None,
            "createdAt": to_iso(row["created_at"]),
            "updatedAt": to_iso(row["updated_at"]),
        }

    @staticmethod
    def _lease(row: dict[str, Any]) -> dict[str, Any]:
        return {
            "tableId": row["table_id"],
            "leaseId": row["lease_id"],
            "holderUserId": row["holder_user_id"],
            "fencingToken": int(row["fencing_token"]),
            "status": row["status"],
            "acquiredAt": to_iso(row["acquired_at"]),
            "expiresAt": to_iso(row["expires_at"]),
            "updatedAt": to_iso(row["updated_at"]),
        }

    def ensure_owner_member(self, workspace_id: str, user_id: str) -> dict[str, Any]:
        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    INSERT INTO workspace_members_v2 (workspace_id,user_id,role,status)
                    VALUES (%s,%s,'owner','active')
                    ON CONFLICT (workspace_id,user_id) DO NOTHING
                    """,
                    (workspace_id, user_id),
                )
                cur.execute(
                    "SELECT * FROM workspace_members_v2 WHERE workspace_id=%s AND user_id=%s",
                    (workspace_id, user_id),
                )
                row = cur.fetchone()
        return self._member(row)

    def get_member(self, workspace_id: str, user_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute("SELECT * FROM workspace_members_v2 WHERE workspace_id=%s AND user_id=%s", (workspace_id, user_id))
                row = cur.fetchone()
        return self._member(row) if row else None

    def list_members(self, workspace_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT * FROM workspace_members_v2
                    WHERE workspace_id=%s AND status='active'
                    ORDER BY CASE role WHEN 'owner' THEN 0 WHEN 'editor' THEN 1 ELSE 2 END,
                             created_at, user_id
                    """,
                    (workspace_id,),
                )
                rows = cur.fetchall()
        return [self._member(row) for row in rows]

    def list_workspace_ids_for_user(self, user_id: str) -> list[str]:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT workspace_id FROM workspace_members_v2 WHERE user_id=%s AND status='active' ORDER BY workspace_id", (user_id,))
                rows = cur.fetchall()
        return [row[0] for row in rows]

    def count_active_members(self, workspace_id: str) -> int:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) FROM workspace_members_v2 WHERE workspace_id=%s AND status='active'", (workspace_id,))
                row = cur.fetchone()
        return int(row[0])

    def create_invite(self, invite: dict[str, Any]) -> dict[str, Any]:
        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    INSERT INTO workspace_invites_v2 (
                        invite_id,workspace_id,email_normalized,role,token_hash,status,
                        invited_by_user_id,expires_at,created_at,updated_at
                    ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    """,
                    (invite["inviteId"], invite["workspaceId"], invite["emailNormalized"], invite["role"], invite["tokenHash"], invite["status"], invite["invitedByUserId"], invite["expiresAt"], invite["createdAt"], invite["updatedAt"]),
                )
                cur.execute("SELECT * FROM workspace_invites_v2 WHERE invite_id=%s", (invite["inviteId"],))
                row = cur.fetchone()
        return self._invite(row)

    def list_invites(self, workspace_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute("SELECT * FROM workspace_invites_v2 WHERE workspace_id=%s ORDER BY created_at DESC", (workspace_id,))
                rows = cur.fetchall()
        return [self._invite(row) for row in rows]

    def accept_invite(self, token_hash: str, user_id: str, email: str) -> dict[str, Any] | None:
        now = utc_now()
        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute("SELECT * FROM workspace_invites_v2 WHERE token_hash=%s FOR UPDATE", (token_hash,))
                row = cur.fetchone()
                if row is None or row["status"] != "pending" or row["expires_at"] <= now or row["email_normalized"] != email.strip().lower():
                    return None
                cur.execute(
                    "UPDATE workspace_invites_v2 SET status='accepted',accepted_by_user_id=%s,accepted_at=%s,updated_at=%s WHERE invite_id=%s",
                    (user_id, now, now, row["invite_id"]),
                )
                cur.execute(
                    """
                    INSERT INTO workspace_members_v2 (workspace_id,user_id,role,status,invited_by,created_at,updated_at)
                    VALUES (%s,%s,%s,'active',%s,%s,%s)
                    ON CONFLICT (workspace_id,user_id) DO UPDATE SET
                        role=EXCLUDED.role,status='active',invited_by=EXCLUDED.invited_by,updated_at=EXCLUDED.updated_at
                    """,
                    (row["workspace_id"], user_id, row["role"], row["invited_by_user_id"], now, now),
                )
                cur.execute("SELECT * FROM workspace_invites_v2 WHERE invite_id=%s", (row["invite_id"],))
                invite_row = cur.fetchone()
                cur.execute("SELECT * FROM workspace_members_v2 WHERE workspace_id=%s AND user_id=%s", (row["workspace_id"], user_id))
                member_row = cur.fetchone()
        return {"invite": self._invite(invite_row), "member": self._member(member_row)}

    def update_member_role(self, workspace_id: str, user_id: str, role: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute("UPDATE workspace_members_v2 SET role=%s,updated_at=NOW() WHERE workspace_id=%s AND user_id=%s AND status='active'", (role, workspace_id, user_id))
                cur.execute("SELECT * FROM workspace_members_v2 WHERE workspace_id=%s AND user_id=%s AND status='active'", (workspace_id, user_id))
                row = cur.fetchone()
        return self._member(row) if row else None

    def remove_member(self, workspace_id: str, user_id: str) -> bool:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("UPDATE workspace_members_v2 SET status='removed',updated_at=NOW() WHERE workspace_id=%s AND user_id=%s AND status='active'", (workspace_id, user_id))
                changed = cur.rowcount
        return changed > 0

    def delete_workspace(self, workspace_id: str) -> None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM workspace_invites_v2 WHERE workspace_id=%s", (workspace_id,))
                cur.execute("DELETE FROM workspace_members_v2 WHERE workspace_id=%s", (workspace_id,))

    def get_lease(self, table_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute("SELECT * FROM table_edit_leases_v2 WHERE table_id=%s", (table_id,))
                row = cur.fetchone()
        return self._lease(row) if row else None

    def delete_table_lease(self, table_id: str) -> None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM table_edit_leases_v2 WHERE table_id=%s", (table_id,))

    def acquire_lease(self, table_id: str, user_id: str, ttl_seconds: int, *, force: bool = False) -> dict[str, Any]:
        now = utc_now()
        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute("SELECT * FROM table_edit_leases_v2 WHERE table_id=%s FOR UPDATE", (table_id,))
                row = cur.fetchone()
                current = self._lease(row) if row else None
                active = row is not None and row["status"] in {"active", "committing"} and row["expires_at"] > now
                if active and row["holder_user_id"] == user_id:
                    return current
                if active and (not force or row["status"] == "committing"):
                    return current
                lease_id = "lease_" + uuid.uuid4().hex
                fencing_token = int(row["fencing_token"] if row else 0) + 1
                expires_at = now + timedelta(seconds=ttl_seconds)
                cur.execute(
                    """
                    INSERT INTO table_edit_leases_v2 (
                        table_id,lease_id,holder_user_id,fencing_token,status,acquired_at,expires_at,updated_at
                    ) VALUES (%s,%s,%s,%s,'active',%s,%s,%s)
                    ON CONFLICT (table_id) DO UPDATE SET
                        lease_id=EXCLUDED.lease_id,holder_user_id=EXCLUDED.holder_user_id,
                        fencing_token=EXCLUDED.fencing_token,status='active',acquired_at=EXCLUDED.acquired_at,
                        expires_at=EXCLUDED.expires_at,updated_at=EXCLUDED.updated_at
                    """,
                    (table_id, lease_id, user_id, fencing_token, now, expires_at, now),
                )
                cur.execute("SELECT * FROM table_edit_leases_v2 WHERE table_id=%s", (table_id,))
                saved = cur.fetchone()
        return self._lease(saved)

    def renew_lease(self, table_id: str, user_id: str, lease_id: str, fencing_token: int, ttl_seconds: int) -> dict[str, Any] | None:
        now = utc_now()
        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute("SELECT * FROM table_edit_leases_v2 WHERE table_id=%s FOR UPDATE", (table_id,))
                row = cur.fetchone()
                if row is None or row["status"] != "active" or row["expires_at"] <= now or row["holder_user_id"] != user_id or row["lease_id"] != lease_id or int(row["fencing_token"]) != fencing_token:
                    return None
                cur.execute("UPDATE table_edit_leases_v2 SET expires_at=%s,updated_at=%s WHERE table_id=%s", (now + timedelta(seconds=ttl_seconds), now, table_id))
                cur.execute("SELECT * FROM table_edit_leases_v2 WHERE table_id=%s", (table_id,))
                saved = cur.fetchone()
        return self._lease(saved)

    def release_lease(self, table_id: str, user_id: str, lease_id: str, fencing_token: int) -> bool:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE table_edit_leases_v2 SET status='released',updated_at=NOW()
                    WHERE table_id=%s AND holder_user_id=%s AND lease_id=%s
                      AND fencing_token=%s AND status='active'
                    """,
                    (table_id, user_id, lease_id, fencing_token),
                )
                changed = cur.rowcount
        return changed > 0

    def begin_lease_commit(self, table_id: str, user_id: str, lease_id: str, fencing_token: int, ttl_seconds: int) -> bool:
        now = utc_now()
        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute("SELECT * FROM table_edit_leases_v2 WHERE table_id=%s FOR UPDATE", (table_id,))
                row = cur.fetchone()
                if row is None or row["status"] != "active" or row["expires_at"] <= now or row["holder_user_id"] != user_id or row["lease_id"] != lease_id or int(row["fencing_token"]) != fencing_token:
                    return False
                cur.execute(
                    "UPDATE table_edit_leases_v2 SET status='committing',expires_at=%s,updated_at=%s WHERE table_id=%s AND status='active' AND fencing_token=%s",
                    (now + timedelta(seconds=ttl_seconds), now, table_id, fencing_token),
                )
                changed = cur.rowcount
        return changed > 0

    def finish_lease_commit(self, table_id: str, user_id: str, lease_id: str, fencing_token: int, ttl_seconds: int) -> bool:
        now = utc_now()
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE table_edit_leases_v2
                    SET status='active',expires_at=%s,updated_at=%s
                    WHERE table_id=%s AND holder_user_id=%s AND lease_id=%s
                      AND fencing_token=%s AND status='committing'
                    """,
                    (now + timedelta(seconds=ttl_seconds), now, table_id, user_id, lease_id, fencing_token),
                )
                changed = cur.rowcount
        return changed > 0
