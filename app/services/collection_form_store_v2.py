from __future__ import annotations

import json
import os
import sqlite3
from threading import Lock
import threading
from copy import deepcopy
from pathlib import Path
from typing import Any, Protocol

from app.table_engine_v2.store import DEFAULT_SQLITE_DB_PATH


class CollectionFormStoreV2(Protocol):
    def health(self) -> None: ...
    def create_form(self, form: dict[str, Any]) -> dict[str, Any]: ...
    def save_form(self, form: dict[str, Any]) -> dict[str, Any]: ...
    def get_form(self, form_id: str) -> dict[str, Any] | None: ...
    def list_forms(self, table_id: str) -> list[dict[str, Any]]: ...
    def get_version(self, form_id: str, version: int) -> dict[str, Any] | None: ...
    def get_version_by_token_id(self, token_id: str) -> dict[str, Any] | None: ...
    def publish(self, form: dict[str, Any], version: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]: ...
    def close(self, form: dict[str, Any]) -> dict[str, Any]: ...
    def count_accepted_submissions(self, form_id: str) -> int: ...
    def get_submission(self, form_id: str, idempotency_key: str) -> dict[str, Any] | None: ...
    def check_rate_limit(self, *, token_id: str, fingerprint_hash: str, now_epoch: int, token_limit: int, fingerprint_limit: int) -> bool: ...
    def begin_submission(
        self,
        *,
        version: dict[str, Any],
        submission: dict[str, Any],
        employee_id_hash: str | None,
        fingerprint_hash: str,
        now_epoch: int,
        token_limit: int,
        fingerprint_limit: int,
        rate_already_counted: bool = False,
    ) -> dict[str, Any]: ...
    def finish_submission(self, submission: dict[str, Any]) -> dict[str, Any]: ...
    def delete_for_table(self, table_id: str) -> int: ...


def _dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _load(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return deepcopy(value)
    if isinstance(value, str):
        return json.loads(value)
    return dict(value or {})


class InMemoryCollectionFormStoreV2:
    def __init__(self) -> None:
        self.forms: dict[str, dict[str, Any]] = {}
        self.versions: dict[tuple[str, int], dict[str, Any]] = {}
        self.version_by_token: dict[str, tuple[str, int]] = {}
        self.submissions: dict[tuple[str, str], dict[str, Any]] = {}
        self.employee_hashes: dict[tuple[str, str], str] = {}
        self.rate_events: list[tuple[str, str, int]] = []
        self._lock = threading.RLock()

    def health(self) -> None:
        return None

    def create_form(self, form: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            if form["formId"] in self.forms:
                raise ValueError("form already exists")
            self.forms[form["formId"]] = deepcopy(form)
            return deepcopy(form)

    def save_form(self, form: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            if form["formId"] not in self.forms:
                raise KeyError(form["formId"])
            self.forms[form["formId"]] = deepcopy(form)
            return deepcopy(form)

    def get_form(self, form_id: str) -> dict[str, Any] | None:
        with self._lock:
            value = self.forms.get(form_id)
            return deepcopy(value) if value else None

    def list_forms(self, table_id: str) -> list[dict[str, Any]]:
        with self._lock:
            values = [deepcopy(value) for value in self.forms.values() if value["tableId"] == table_id]
        return sorted(values, key=lambda value: value.get("updatedAt", ""), reverse=True)

    def get_version(self, form_id: str, version: int) -> dict[str, Any] | None:
        with self._lock:
            value = self.versions.get((form_id, int(version)))
            return deepcopy(value) if value else None

    def get_version_by_token_id(self, token_id: str) -> dict[str, Any] | None:
        with self._lock:
            key = self.version_by_token.get(token_id)
            value = self.versions.get(key) if key else None
            return deepcopy(value) if value else None

    def publish(self, form: dict[str, Any], version: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        with self._lock:
            current = self.forms.get(form["formId"])
            if current is None:
                raise KeyError(form["formId"])
            for key, value in self.versions.items():
                if key[0] == form["formId"] and value.get("status") == "active":
                    value["status"] = "revoked"
            self.versions[(form["formId"], version["version"])] = deepcopy(version)
            self.version_by_token[version["tokenId"]] = (form["formId"], version["version"])
            self.forms[form["formId"]] = deepcopy(form)
            return deepcopy(form), deepcopy(version)

    def close(self, form: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            if form["formId"] not in self.forms:
                raise KeyError(form["formId"])
            for key, value in self.versions.items():
                if key[0] == form["formId"] and value.get("status") == "active":
                    value["status"] = "closed"
            self.forms[form["formId"]] = deepcopy(form)
            return deepcopy(form)

    def count_accepted_submissions(self, form_id: str) -> int:
        with self._lock:
            return sum(1 for value in self.submissions.values() if value["formId"] == form_id and value["status"] == "accepted")

    def get_submission(self, form_id: str, idempotency_key: str) -> dict[str, Any] | None:
        with self._lock:
            value = self.submissions.get((form_id, idempotency_key))
            return deepcopy(value) if value else None

    def check_rate_limit(self, *, token_id: str, fingerprint_hash: str, now_epoch: int, token_limit: int, fingerprint_limit: int) -> bool:
        with self._lock:
            cutoff = now_epoch - 60
            self.rate_events = [event for event in self.rate_events if event[2] >= cutoff]
            if sum(1 for value, _, _ in self.rate_events if value == token_id) >= token_limit:
                return False
            if sum(1 for _, value, _ in self.rate_events if value == fingerprint_hash) >= fingerprint_limit:
                return False
            self.rate_events.append((token_id, fingerprint_hash, now_epoch))
            return True

    def begin_submission(self, *, version: dict[str, Any], submission: dict[str, Any], employee_id_hash: str | None, fingerprint_hash: str, now_epoch: int, token_limit: int, fingerprint_limit: int, rate_already_counted: bool = False) -> dict[str, Any]:
        with self._lock:
            key = (submission["formId"], submission["idempotencyKey"])
            existing = self.submissions.get(key)
            if existing is not None:
                return {"outcome": "existing", "submission": deepcopy(existing)}
            persisted = self.versions.get((version["formId"], version["version"]))
            if persisted is None or persisted.get("status") != "active" or persisted.get("tokenId") != version.get("tokenId"):
                return {"outcome": "gone"}
            if not rate_already_counted and not self.check_rate_limit(token_id=version["tokenId"], fingerprint_hash=fingerprint_hash, now_epoch=now_epoch, token_limit=token_limit, fingerprint_limit=fingerprint_limit):
                return {"outcome": "rate_limited"}
            if employee_id_hash and (submission["formId"], employee_id_hash) in self.employee_hashes:
                return {"outcome": "duplicate_employee"}
            stored = {**deepcopy(submission), "employeeIdHash": employee_id_hash}
            self.submissions[key] = stored
            if employee_id_hash:
                self.employee_hashes[(submission["formId"], employee_id_hash)] = submission["submissionId"]
            return {"outcome": "created", "submission": deepcopy(stored)}

    def finish_submission(self, submission: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            key = (submission["formId"], submission["idempotencyKey"])
            current = self.submissions.get(key)
            if current is None:
                raise KeyError(key)
            current.update(deepcopy(submission))
            return deepcopy(current)

    def delete_for_table(self, table_id: str) -> int:
        with self._lock:
            form_ids = {
                form_id
                for form_id, form in self.forms.items()
                if str(form.get("tableId") or "") == table_id
            }
            if not form_ids:
                return 0
            token_ids = {
                str(version.get("tokenId") or "")
                for (form_id, _), version in self.versions.items()
                if form_id in form_ids
            }
            for form_id in form_ids:
                self.forms.pop(form_id, None)
            self.versions = {
                key: value for key, value in self.versions.items() if key[0] not in form_ids
            }
            self.version_by_token = {
                token_id: key
                for token_id, key in self.version_by_token.items()
                if key[0] not in form_ids
            }
            self.submissions = {
                key: value for key, value in self.submissions.items() if key[0] not in form_ids
            }
            self.employee_hashes = {
                key: value for key, value in self.employee_hashes.items() if key[0] not in form_ids
            }
            self.rate_events = [event for event in self.rate_events if event[0] not in token_ids]
            return len(form_ids)


class SqliteCollectionFormStoreV2:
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
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS collection_forms_v2 (
                    form_id TEXT PRIMARY KEY, table_id TEXT NOT NULL, updated_at TEXT NOT NULL,
                    payload_json TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_collection_forms_table_v2
                    ON collection_forms_v2(table_id, updated_at DESC);
                CREATE TABLE IF NOT EXISTS collection_form_versions_v2 (
                    form_id TEXT NOT NULL, version INTEGER NOT NULL, token_id TEXT NOT NULL UNIQUE,
                    token_hash TEXT NOT NULL, status TEXT NOT NULL, payload_json TEXT NOT NULL,
                    PRIMARY KEY (form_id, version)
                );
                CREATE TABLE IF NOT EXISTS collection_form_submissions_v2 (
                    submission_id TEXT PRIMARY KEY, form_id TEXT NOT NULL, form_version INTEGER NOT NULL,
                    idempotency_key TEXT NOT NULL, employee_id_hash TEXT, status TEXT NOT NULL,
                    payload_json TEXT NOT NULL, UNIQUE(form_id, idempotency_key),
                    UNIQUE(form_id, employee_id_hash)
                );
                CREATE INDEX IF NOT EXISTS idx_collection_form_submissions_count_v2
                    ON collection_form_submissions_v2(form_id, status);
                CREATE TABLE IF NOT EXISTS collection_form_rate_events_v2 (
                    event_id INTEGER PRIMARY KEY AUTOINCREMENT, token_id TEXT NOT NULL,
                    fingerprint_hash TEXT NOT NULL, created_epoch INTEGER NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_collection_form_rate_token_v2
                    ON collection_form_rate_events_v2(token_id, created_epoch);
                CREATE INDEX IF NOT EXISTS idx_collection_form_rate_fingerprint_v2
                    ON collection_form_rate_events_v2(fingerprint_hash, created_epoch);
                """
            )

    def health(self) -> None:
        with self._connect() as conn:
            conn.execute("SELECT 1").fetchone()

    def create_form(self, form: dict[str, Any]) -> dict[str, Any]:
        with self._connect() as conn:
            conn.execute("INSERT INTO collection_forms_v2(form_id,table_id,updated_at,payload_json) VALUES(?,?,?,?)", (form["formId"], form["tableId"], form["updatedAt"], _dump(form)))
        return deepcopy(form)

    def save_form(self, form: dict[str, Any]) -> dict[str, Any]:
        with self._connect() as conn:
            cursor = conn.execute("UPDATE collection_forms_v2 SET table_id=?,updated_at=?,payload_json=? WHERE form_id=?", (form["tableId"], form["updatedAt"], _dump(form), form["formId"]))
            if cursor.rowcount != 1:
                raise KeyError(form["formId"])
        return deepcopy(form)

    def get_form(self, form_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT payload_json FROM collection_forms_v2 WHERE form_id=?", (form_id,)).fetchone()
        return _load(row["payload_json"]) if row else None

    def list_forms(self, table_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT payload_json FROM collection_forms_v2 WHERE table_id=? ORDER BY updated_at DESC", (table_id,)).fetchall()
        return [_load(row["payload_json"]) for row in rows]

    def get_version(self, form_id: str, version: int) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT payload_json,status FROM collection_form_versions_v2 WHERE form_id=? AND version=?", (form_id, int(version))).fetchone()
        if not row:
            return None
        return {**_load(row["payload_json"]), "status": row["status"]}

    def get_version_by_token_id(self, token_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT payload_json,status FROM collection_form_versions_v2 WHERE token_id=?", (token_id,)).fetchone()
        if not row:
            return None
        return {**_load(row["payload_json"]), "status": row["status"]}

    def publish(self, form: dict[str, Any], version: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if conn.execute("SELECT 1 FROM collection_forms_v2 WHERE form_id=?", (form["formId"],)).fetchone() is None:
                raise KeyError(form["formId"])
            conn.execute("UPDATE collection_form_versions_v2 SET status='revoked' WHERE form_id=? AND status='active'", (form["formId"],))
            conn.execute("INSERT INTO collection_form_versions_v2(form_id,version,token_id,token_hash,status,payload_json) VALUES(?,?,?,?,?,?)", (form["formId"], version["version"], version["tokenId"], version["tokenHash"], "active", _dump(version)))
            conn.execute("UPDATE collection_forms_v2 SET updated_at=?,payload_json=? WHERE form_id=?", (form["updatedAt"], _dump(form), form["formId"]))
        return deepcopy(form), deepcopy(version)

    def close(self, form: dict[str, Any]) -> dict[str, Any]:
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("UPDATE collection_form_versions_v2 SET status='closed' WHERE form_id=? AND status='active'", (form["formId"],))
            cursor = conn.execute("UPDATE collection_forms_v2 SET updated_at=?,payload_json=? WHERE form_id=?", (form["updatedAt"], _dump(form), form["formId"]))
            if cursor.rowcount != 1:
                raise KeyError(form["formId"])
        return deepcopy(form)

    def count_accepted_submissions(self, form_id: str) -> int:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS value FROM collection_form_submissions_v2 WHERE form_id=? AND status='accepted'", (form_id,)).fetchone()
        return int(row["value"])

    def get_submission(self, form_id: str, idempotency_key: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT payload_json,status FROM collection_form_submissions_v2 WHERE form_id=? AND idempotency_key=?", (form_id, idempotency_key)).fetchone()
        return {**_load(row["payload_json"]), "status": row["status"]} if row else None

    def check_rate_limit(self, *, token_id: str, fingerprint_hash: str, now_epoch: int, token_limit: int, fingerprint_limit: int) -> bool:
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            cutoff = now_epoch - 60
            conn.execute("DELETE FROM collection_form_rate_events_v2 WHERE created_epoch < ?", (cutoff,))
            token_count = int(conn.execute("SELECT COUNT(*) AS value FROM collection_form_rate_events_v2 WHERE token_id=? AND created_epoch>=?", (token_id, cutoff)).fetchone()["value"])
            fingerprint_count = int(conn.execute("SELECT COUNT(*) AS value FROM collection_form_rate_events_v2 WHERE fingerprint_hash=? AND created_epoch>=?", (fingerprint_hash, cutoff)).fetchone()["value"])
            if token_count >= token_limit or fingerprint_count >= fingerprint_limit:
                return False
            conn.execute("INSERT INTO collection_form_rate_events_v2(token_id,fingerprint_hash,created_epoch) VALUES(?,?,?)", (token_id, fingerprint_hash, now_epoch))
            return True

    def begin_submission(self, *, version: dict[str, Any], submission: dict[str, Any], employee_id_hash: str | None, fingerprint_hash: str, now_epoch: int, token_limit: int, fingerprint_limit: int, rate_already_counted: bool = False) -> dict[str, Any]:
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            existing = conn.execute("SELECT payload_json,status FROM collection_form_submissions_v2 WHERE form_id=? AND idempotency_key=?", (submission["formId"], submission["idempotencyKey"])).fetchone()
            if existing:
                return {"outcome": "existing", "submission": {**_load(existing["payload_json"]), "status": existing["status"]}}
            active = conn.execute("SELECT status FROM collection_form_versions_v2 WHERE form_id=? AND version=? AND token_id=?", (version["formId"], version["version"], version["tokenId"])).fetchone()
            if active is None or active["status"] != "active":
                return {"outcome": "gone"}
            if not rate_already_counted:
                cutoff = now_epoch - 60
                conn.execute("DELETE FROM collection_form_rate_events_v2 WHERE created_epoch < ?", (cutoff,))
                token_count = conn.execute("SELECT COUNT(*) AS value FROM collection_form_rate_events_v2 WHERE token_id=? AND created_epoch>=?", (version["tokenId"], cutoff)).fetchone()["value"]
                fingerprint_count = conn.execute("SELECT COUNT(*) AS value FROM collection_form_rate_events_v2 WHERE fingerprint_hash=? AND created_epoch>=?", (fingerprint_hash, cutoff)).fetchone()["value"]
                if int(token_count) >= token_limit or int(fingerprint_count) >= fingerprint_limit:
                    return {"outcome": "rate_limited"}
                conn.execute("INSERT INTO collection_form_rate_events_v2(token_id,fingerprint_hash,created_epoch) VALUES(?,?,?)", (version["tokenId"], fingerprint_hash, now_epoch))
            if employee_id_hash and conn.execute("SELECT 1 FROM collection_form_submissions_v2 WHERE form_id=? AND employee_id_hash=?", (submission["formId"], employee_id_hash)).fetchone():
                return {"outcome": "duplicate_employee"}
            stored = {**deepcopy(submission), "employeeIdHash": employee_id_hash}
            try:
                conn.execute("INSERT INTO collection_form_submissions_v2(submission_id,form_id,form_version,idempotency_key,employee_id_hash,status,payload_json) VALUES(?,?,?,?,?,?,?)", (stored["submissionId"], stored["formId"], stored["formVersion"], stored["idempotencyKey"], employee_id_hash, stored["status"], _dump(stored)))
            except sqlite3.IntegrityError:
                existing = conn.execute("SELECT payload_json,status FROM collection_form_submissions_v2 WHERE form_id=? AND idempotency_key=?", (submission["formId"], submission["idempotencyKey"])).fetchone()
                if existing:
                    return {"outcome": "existing", "submission": {**_load(existing["payload_json"]), "status": existing["status"]}}
                return {"outcome": "duplicate_employee"}
            return {"outcome": "created", "submission": stored}

    def finish_submission(self, submission: dict[str, Any]) -> dict[str, Any]:
        with self._connect() as conn:
            cursor = conn.execute("UPDATE collection_form_submissions_v2 SET status=?,payload_json=? WHERE form_id=? AND idempotency_key=?", (submission["status"], _dump(submission), submission["formId"], submission["idempotencyKey"]))
            if cursor.rowcount != 1:
                raise KeyError(submission["submissionId"])
        return deepcopy(submission)

    def delete_for_table(self, table_id: str) -> int:
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            form_rows = conn.execute(
                "SELECT form_id FROM collection_forms_v2 WHERE table_id=?",
                (table_id,),
            ).fetchall()
            form_ids = [str(row["form_id"]) for row in form_rows]
            if not form_ids:
                return 0
            placeholders = ",".join("?" for _ in form_ids)
            token_rows = conn.execute(
                f"SELECT token_id FROM collection_form_versions_v2 WHERE form_id IN ({placeholders})",
                form_ids,
            ).fetchall()
            token_ids = [str(row["token_id"]) for row in token_rows]
            if token_ids:
                token_placeholders = ",".join("?" for _ in token_ids)
                conn.execute(
                    f"DELETE FROM collection_form_rate_events_v2 WHERE token_id IN ({token_placeholders})",
                    token_ids,
                )
            conn.execute(
                f"DELETE FROM collection_form_submissions_v2 WHERE form_id IN ({placeholders})",
                form_ids,
            )
            conn.execute(
                f"DELETE FROM collection_form_versions_v2 WHERE form_id IN ({placeholders})",
                form_ids,
            )
            conn.execute("DELETE FROM collection_forms_v2 WHERE table_id=?", (table_id,))
            return len(form_ids)


class PostgresCollectionFormStoreV2(SqliteCollectionFormStoreV2):
    """PostgreSQL implementation with the same transactional contract."""

    def __init__(self, *, dsn: str | None = None, connect_kwargs: dict[str, Any] | None = None):
        self.dsn = dsn
        self.connect_kwargs = connect_kwargs or {}
        self._init_db()

    def _connect(self):
        import psycopg2
        from psycopg2.extras import DictCursor
        conn = psycopg2.connect(self.dsn, cursor_factory=DictCursor) if self.dsn else psycopg2.connect(cursor_factory=DictCursor, **self.connect_kwargs)
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            with conn.cursor() as cursor:
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS collection_forms_v2 (
                        form_id TEXT PRIMARY KEY, table_id TEXT NOT NULL, updated_at TIMESTAMPTZ NOT NULL, payload_json JSONB NOT NULL);
                    CREATE INDEX IF NOT EXISTS idx_collection_forms_table_v2 ON collection_forms_v2(table_id, updated_at DESC);
                    CREATE TABLE IF NOT EXISTS collection_form_versions_v2 (
                        form_id TEXT NOT NULL, version INTEGER NOT NULL, token_id TEXT NOT NULL UNIQUE,
                        token_hash TEXT NOT NULL, status TEXT NOT NULL, payload_json JSONB NOT NULL,
                        PRIMARY KEY(form_id, version));
                    CREATE TABLE IF NOT EXISTS collection_form_submissions_v2 (
                        submission_id TEXT PRIMARY KEY, form_id TEXT NOT NULL, form_version INTEGER NOT NULL,
                        idempotency_key TEXT NOT NULL, employee_id_hash TEXT, status TEXT NOT NULL,
                        payload_json JSONB NOT NULL, UNIQUE(form_id,idempotency_key), UNIQUE(form_id,employee_id_hash));
                    CREATE INDEX IF NOT EXISTS idx_collection_form_submissions_count_v2 ON collection_form_submissions_v2(form_id,status);
                    CREATE TABLE IF NOT EXISTS collection_form_rate_events_v2 (
                        event_id BIGSERIAL PRIMARY KEY, token_id TEXT NOT NULL, fingerprint_hash TEXT NOT NULL, created_epoch BIGINT NOT NULL);
                    CREATE INDEX IF NOT EXISTS idx_collection_form_rate_token_v2 ON collection_form_rate_events_v2(token_id,created_epoch);
                    CREATE INDEX IF NOT EXISTS idx_collection_form_rate_fingerprint_v2 ON collection_form_rate_events_v2(fingerprint_hash,created_epoch)
                """)

    def health(self) -> None:
        with self._connect() as conn, conn.cursor() as cursor:
            cursor.execute("SELECT 1")

    def create_form(self, form: dict[str, Any]) -> dict[str, Any]:
        from psycopg2.extras import Json
        with self._connect() as conn, conn.cursor() as cursor:
            cursor.execute("INSERT INTO collection_forms_v2(form_id,table_id,updated_at,payload_json) VALUES(%s,%s,%s,%s)", (form["formId"], form["tableId"], form["updatedAt"], Json(form)))
        return deepcopy(form)

    def save_form(self, form: dict[str, Any]) -> dict[str, Any]:
        from psycopg2.extras import Json
        with self._connect() as conn, conn.cursor() as cursor:
            cursor.execute("UPDATE collection_forms_v2 SET table_id=%s,updated_at=%s,payload_json=%s WHERE form_id=%s", (form["tableId"], form["updatedAt"], Json(form), form["formId"]))
            if cursor.rowcount != 1:
                raise KeyError(form["formId"])
        return deepcopy(form)

    def get_form(self, form_id: str) -> dict[str, Any] | None:
        with self._connect() as conn, conn.cursor() as cursor:
            cursor.execute("SELECT payload_json FROM collection_forms_v2 WHERE form_id=%s", (form_id,))
            row = cursor.fetchone()
        return _load(row["payload_json"]) if row else None

    def list_forms(self, table_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn, conn.cursor() as cursor:
            cursor.execute("SELECT payload_json FROM collection_forms_v2 WHERE table_id=%s ORDER BY updated_at DESC", (table_id,))
            rows = cursor.fetchall()
        return [_load(row["payload_json"]) for row in rows]

    def get_version(self, form_id: str, version: int) -> dict[str, Any] | None:
        with self._connect() as conn, conn.cursor() as cursor:
            cursor.execute("SELECT payload_json,status FROM collection_form_versions_v2 WHERE form_id=%s AND version=%s", (form_id, int(version)))
            row = cursor.fetchone()
        return {**_load(row["payload_json"]), "status": row["status"]} if row else None

    def get_version_by_token_id(self, token_id: str) -> dict[str, Any] | None:
        with self._connect() as conn, conn.cursor() as cursor:
            cursor.execute("SELECT payload_json,status FROM collection_form_versions_v2 WHERE token_id=%s", (token_id,))
            row = cursor.fetchone()
        return {**_load(row["payload_json"]), "status": row["status"]} if row else None

    def publish(self, form: dict[str, Any], version: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        from psycopg2.extras import Json
        with self._connect() as conn, conn.cursor() as cursor:
            cursor.execute("SELECT 1 FROM collection_forms_v2 WHERE form_id=%s FOR UPDATE", (form["formId"],))
            if cursor.fetchone() is None:
                raise KeyError(form["formId"])
            cursor.execute("UPDATE collection_form_versions_v2 SET status='revoked' WHERE form_id=%s AND status='active'", (form["formId"],))
            cursor.execute("INSERT INTO collection_form_versions_v2(form_id,version,token_id,token_hash,status,payload_json) VALUES(%s,%s,%s,%s,%s,%s)", (form["formId"], version["version"], version["tokenId"], version["tokenHash"], "active", Json(version)))
            cursor.execute("UPDATE collection_forms_v2 SET updated_at=%s,payload_json=%s WHERE form_id=%s", (form["updatedAt"], Json(form), form["formId"]))
        return deepcopy(form), deepcopy(version)

    def close(self, form: dict[str, Any]) -> dict[str, Any]:
        from psycopg2.extras import Json
        with self._connect() as conn, conn.cursor() as cursor:
            cursor.execute("SELECT 1 FROM collection_forms_v2 WHERE form_id=%s FOR UPDATE", (form["formId"],))
            if cursor.fetchone() is None:
                raise KeyError(form["formId"])
            cursor.execute("UPDATE collection_form_versions_v2 SET status='closed' WHERE form_id=%s AND status='active'", (form["formId"],))
            cursor.execute("UPDATE collection_forms_v2 SET updated_at=%s,payload_json=%s WHERE form_id=%s", (form["updatedAt"], Json(form), form["formId"]))
        return deepcopy(form)

    def count_accepted_submissions(self, form_id: str) -> int:
        with self._connect() as conn, conn.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) AS value FROM collection_form_submissions_v2 WHERE form_id=%s AND status='accepted'", (form_id,))
            return int(cursor.fetchone()["value"])

    def get_submission(self, form_id: str, idempotency_key: str) -> dict[str, Any] | None:
        with self._connect() as conn, conn.cursor() as cursor:
            cursor.execute("SELECT payload_json,status FROM collection_form_submissions_v2 WHERE form_id=%s AND idempotency_key=%s", (form_id, idempotency_key))
            row = cursor.fetchone()
        return {**_load(row["payload_json"]), "status": row["status"]} if row else None

    def check_rate_limit(self, *, token_id: str, fingerprint_hash: str, now_epoch: int, token_limit: int, fingerprint_limit: int) -> bool:
        with self._connect() as conn, conn.cursor() as cursor:
            cursor.execute("SELECT 1 FROM collection_form_versions_v2 WHERE token_id=%s FOR UPDATE", (token_id,))
            cutoff = now_epoch - 60
            cursor.execute("DELETE FROM collection_form_rate_events_v2 WHERE created_epoch < %s", (cutoff,))
            cursor.execute("SELECT COUNT(*) AS value FROM collection_form_rate_events_v2 WHERE token_id=%s AND created_epoch>=%s", (token_id, cutoff))
            token_count = int(cursor.fetchone()["value"])
            cursor.execute("SELECT COUNT(*) AS value FROM collection_form_rate_events_v2 WHERE fingerprint_hash=%s AND created_epoch>=%s", (fingerprint_hash, cutoff))
            fingerprint_count = int(cursor.fetchone()["value"])
            if token_count >= token_limit or fingerprint_count >= fingerprint_limit:
                return False
            cursor.execute("INSERT INTO collection_form_rate_events_v2(token_id,fingerprint_hash,created_epoch) VALUES(%s,%s,%s)", (token_id, fingerprint_hash, now_epoch))
            return True

    def begin_submission(self, *, version: dict[str, Any], submission: dict[str, Any], employee_id_hash: str | None, fingerprint_hash: str, now_epoch: int, token_limit: int, fingerprint_limit: int, rate_already_counted: bool = False) -> dict[str, Any]:
        from psycopg2.extras import Json
        with self._connect() as conn, conn.cursor() as cursor:
            cursor.execute("SELECT 1 FROM collection_forms_v2 WHERE form_id=%s FOR UPDATE", (submission["formId"],))
            cursor.execute("SELECT payload_json,status FROM collection_form_submissions_v2 WHERE form_id=%s AND idempotency_key=%s", (submission["formId"], submission["idempotencyKey"]))
            existing = cursor.fetchone()
            if existing:
                return {"outcome": "existing", "submission": {**_load(existing["payload_json"]), "status": existing["status"]}}
            cursor.execute("SELECT status FROM collection_form_versions_v2 WHERE form_id=%s AND version=%s AND token_id=%s FOR UPDATE", (version["formId"], version["version"], version["tokenId"]))
            active = cursor.fetchone()
            if active is None or active["status"] != "active":
                return {"outcome": "gone"}
            if not rate_already_counted:
                cutoff = now_epoch - 60
                cursor.execute("DELETE FROM collection_form_rate_events_v2 WHERE created_epoch < %s", (cutoff,))
                cursor.execute("SELECT COUNT(*) AS value FROM collection_form_rate_events_v2 WHERE token_id=%s AND created_epoch>=%s", (version["tokenId"], cutoff))
                token_count = int(cursor.fetchone()["value"])
                cursor.execute("SELECT COUNT(*) AS value FROM collection_form_rate_events_v2 WHERE fingerprint_hash=%s AND created_epoch>=%s", (fingerprint_hash, cutoff))
                fingerprint_count = int(cursor.fetchone()["value"])
                if token_count >= token_limit or fingerprint_count >= fingerprint_limit:
                    return {"outcome": "rate_limited"}
                cursor.execute("INSERT INTO collection_form_rate_events_v2(token_id,fingerprint_hash,created_epoch) VALUES(%s,%s,%s)", (version["tokenId"], fingerprint_hash, now_epoch))
            if employee_id_hash:
                cursor.execute("SELECT 1 FROM collection_form_submissions_v2 WHERE form_id=%s AND employee_id_hash=%s", (submission["formId"], employee_id_hash))
                if cursor.fetchone():
                    return {"outcome": "duplicate_employee"}
            stored = {**deepcopy(submission), "employeeIdHash": employee_id_hash}
            cursor.execute("INSERT INTO collection_form_submissions_v2(submission_id,form_id,form_version,idempotency_key,employee_id_hash,status,payload_json) VALUES(%s,%s,%s,%s,%s,%s,%s)", (stored["submissionId"], stored["formId"], stored["formVersion"], stored["idempotencyKey"], employee_id_hash, stored["status"], Json(stored)))
            return {"outcome": "created", "submission": stored}

    def finish_submission(self, submission: dict[str, Any]) -> dict[str, Any]:
        from psycopg2.extras import Json
        with self._connect() as conn, conn.cursor() as cursor:
            cursor.execute("UPDATE collection_form_submissions_v2 SET status=%s,payload_json=%s WHERE form_id=%s AND idempotency_key=%s", (submission["status"], Json(submission), submission["formId"], submission["idempotencyKey"]))
            if cursor.rowcount != 1:
                raise KeyError(submission["submissionId"])
        return deepcopy(submission)

    def delete_for_table(self, table_id: str) -> int:
        with self._connect() as conn, conn.cursor() as cursor:
            cursor.execute(
                "SELECT form_id FROM collection_forms_v2 WHERE table_id=%s FOR UPDATE",
                (table_id,),
            )
            form_ids = [str(row["form_id"]) for row in cursor.fetchall()]
            if not form_ids:
                return 0
            cursor.execute(
                "SELECT token_id FROM collection_form_versions_v2 WHERE form_id = ANY(%s)",
                (form_ids,),
            )
            token_ids = [str(row["token_id"]) for row in cursor.fetchall()]
            if token_ids:
                cursor.execute(
                    "DELETE FROM collection_form_rate_events_v2 WHERE token_id = ANY(%s)",
                    (token_ids,),
                )
            cursor.execute(
                "DELETE FROM collection_form_submissions_v2 WHERE form_id = ANY(%s)",
                (form_ids,),
            )
            cursor.execute(
                "DELETE FROM collection_form_versions_v2 WHERE form_id = ANY(%s)",
                (form_ids,),
            )
            cursor.execute("DELETE FROM collection_forms_v2 WHERE table_id=%s", (table_id,))
            return len(form_ids)


def _default_db_path() -> Path:
    configured = (os.getenv("FORM_V2_SQLITE_PATH") or "").strip()
    if configured:
        return Path(configured)
    table_path = Path(os.getenv("TABLE_V2_SQLITE_PATH") or str(DEFAULT_SQLITE_DB_PATH))
    return table_path.with_name("collection_forms_v2.sqlite3")


def _build_store() -> CollectionFormStoreV2:
    backend = (os.getenv("FORM_V2_STORE_BACKEND") or os.getenv("TABLE_V2_STORE_BACKEND") or "sqlite").strip().lower()
    if backend == "memory":
        return InMemoryCollectionFormStoreV2()
    if backend == "postgres":
        dsn = (os.getenv("FORM_V2_POSTGRES_DSN") or os.getenv("TABLE_V2_POSTGRES_DSN") or "").strip() or None
        kwargs = {
            "host": os.getenv("FORM_V2_POSTGRES_HOST") or os.getenv("TABLE_V2_POSTGRES_HOST", "127.0.0.1"),
            "port": int(os.getenv("FORM_V2_POSTGRES_PORT") or os.getenv("TABLE_V2_POSTGRES_PORT", "5432")),
            "dbname": os.getenv("FORM_V2_POSTGRES_DB") or os.getenv("TABLE_V2_POSTGRES_DB", "postgres"),
            "user": os.getenv("FORM_V2_POSTGRES_USER") or os.getenv("TABLE_V2_POSTGRES_USER", "postgres"),
            "password": os.getenv("FORM_V2_POSTGRES_PASSWORD") or os.getenv("TABLE_V2_POSTGRES_PASSWORD", ""),
        }
        return PostgresCollectionFormStoreV2(dsn=dsn, connect_kwargs=kwargs)
    return SqliteCollectionFormStoreV2(_default_db_path())


_collection_form_store_v2: CollectionFormStoreV2 | None = None
_collection_form_store_v2_lock = Lock()


def get_collection_form_store_v2() -> CollectionFormStoreV2:
    global _collection_form_store_v2
    if _collection_form_store_v2 is None:
        with _collection_form_store_v2_lock:
            if _collection_form_store_v2 is None:
                _collection_form_store_v2 = _build_store()
    return _collection_form_store_v2


def reset_collection_form_store_v2(store: CollectionFormStoreV2 | None = None) -> CollectionFormStoreV2:
    global _collection_form_store_v2
    with _collection_form_store_v2_lock:
        _collection_form_store_v2 = store or _build_store()
        return _collection_form_store_v2
