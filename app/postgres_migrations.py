"""Versioned PostgreSQL schema bootstrap for production deployments."""

from __future__ import annotations

from contextlib import closing
from dataclasses import dataclass
import hashlib
import os
from typing import Any, Callable


MIGRATION_LOCK_ID = 6_928_410_472_026_083_001


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    checksum: str
    apply: Callable[[], None]


def _connect():
    import psycopg2

    dsn = (os.getenv("TABLE_V2_POSTGRES_DSN") or "").strip()
    if dsn:
        return psycopg2.connect(dsn)
    return psycopg2.connect(
        host=os.getenv("TABLE_V2_POSTGRES_HOST", "127.0.0.1"),
        port=int(os.getenv("TABLE_V2_POSTGRES_PORT", "5432")),
        dbname=os.getenv("TABLE_V2_POSTGRES_DB", "postgres"),
        user=os.getenv("TABLE_V2_POSTGRES_USER", "postgres"),
        password=os.getenv("TABLE_V2_POSTGRES_PASSWORD", ""),
    )


def _bootstrap_current_schema() -> None:
    # Each builder owns the authoritative DDL for its store. Running them here in
    # a fresh migration process makes that DDL explicit and ordered before the
    # web application starts. Their CREATE/ALTER statements are idempotent, so an
    # existing deployment can be baselined safely.
    from app.services.change_set_store_v2 import build_change_set_store_v2
    from app.services.collection_form_store_v2 import _build_store as build_form_store
    from app.services.excel_import_audit_store_v2 import (
        _build_postgres_store as build_excel_audit_store,
    )
    from app.services.excel_import_plan_store_v2 import (
        _build_postgres_store as build_excel_plan_store,
    )
    from app.services.product_audit_store_v2 import (
        _build_product_audit_store_v2 as build_product_audit_store,
    )
    from app.services.table_event_service_v2 import build_table_event_store_v2
    from app.services.table_store_provider_v2 import build_table_store_v2
    from app.services.workspace_service_v2 import (
        _build_workspace_store_v2 as build_workspace_store,
    )

    stores = (
        build_table_store_v2(),
        build_change_set_store_v2(),
        build_workspace_store(),
        build_form_store(),
        build_excel_plan_store(),
        build_excel_audit_store(),
        build_product_audit_store(),
        build_table_event_store_v2(),
    )
    if any(store is None for store in stores):  # pragma: no cover - defensive
        raise RuntimeError("a production store failed to initialize")


def _bootstrap_shared_saas_schema() -> None:
    from app.saas.store import build_saas_store
    from app.services.collaboration_store_v2 import (
        _build_store as build_collaboration_store,
    )

    stores = (
        build_saas_store(),
        build_collaboration_store(),
    )
    if any(store is None for store in stores):  # pragma: no cover - defensive
        raise RuntimeError("a shared/SaaS production store failed to initialize")


def _bootstrap_operational_audit_schema() -> None:
    with closing(_connect()) as connection:
        with connection:
            with connection.cursor() as cursor:
                cursor.execute("CREATE SCHEMA IF NOT EXISTS saas")
                cursor.execute(
                    """
                    CREATE TABLE IF NOT EXISTS saas.sqlite_migration_runs (
                        run_id TEXT PRIMARY KEY,
                        status TEXT NOT NULL,
                        source_manifest_json JSONB NOT NULL,
                        result_json JSONB,
                        started_at TIMESTAMPTZ NOT NULL,
                        completed_at TIMESTAMPTZ,
                        error_type TEXT
                    )
                    """
                )


def _checksum(label: str) -> str:
    return hashlib.sha256(label.encode("utf-8")).hexdigest()


def _bootstrap_developer_schema() -> None:
    """Create the table and collaboration stores for developer deployments."""
    _bootstrap_current_schema()
    from app.services.collaboration_store_v2 import _build_store

    _build_store()


def _bootstrap_row_chunks() -> None:
    from app.services.table_store_provider_v2 import build_table_store_v2

    # Initialize the authoritative store DDL before the first window write.
    from app.table_engine_v2 import PostgresTableStoreV2
    if not isinstance(build_table_store_v2(), PostgresTableStoreV2):
        raise RuntimeError("The production row chunk migration requires the PostgreSQL table store")


DEVELOPER_MIGRATIONS = (
    Migration(
        version=1,
        name="bootstrap_developer_postgres_schema",
        checksum=_checksum("aitable:bootstrap-developer-postgres-schema:v1"),
        apply=_bootstrap_developer_schema,
    ),
)


def _selected_migrations():
    if os.getenv("AITABLE_DEPLOYMENT_MODE", "").strip().lower() == "developer":
        return DEVELOPER_MIGRATIONS
    return MIGRATIONS


def _migration_table_name() -> str:
    # Identifiers are selected from these two constants, never request input.
    if os.getenv("AITABLE_DEPLOYMENT_MODE", "").strip().lower() == "developer":
        return "aitable_developer_schema_migrations"
    return "aitable_schema_migrations"


MIGRATIONS = (
    Migration(
        version=1,
        name="bootstrap_current_postgres_schema",
        checksum=_checksum("aitable:bootstrap-current-postgres-schema:v1"),
        apply=_bootstrap_current_schema,
    ),
    Migration(
        version=2,
        name="bootstrap_shared_saas_postgres_schema",
        checksum=_checksum("aitable:bootstrap-shared-saas-postgres-schema:v2"),
        apply=_bootstrap_shared_saas_schema,
    ),
    Migration(
        version=3,
        name="add_saas_password_reset_and_session_versioning",
        checksum=_checksum("aitable:saas-password-reset-and-session-versioning:v1"),
        apply=_bootstrap_shared_saas_schema,
    ),
    Migration(
        version=5,
        name="add_operational_migration_audit",
        checksum=_checksum("aitable:operational-migration-audit:v1"),
        apply=_bootstrap_operational_audit_schema,
    ),
    Migration(
        version=7,
        name="add_table_row_chunks",
        checksum=_checksum("aitable:table-row-chunks:v1"),
        apply=_bootstrap_row_chunks,
    ),
)


def latest_migration_version() -> int:
    migrations = _selected_migrations()
    return migrations[-1].version if migrations else 0


def _ensure_migration_table(cursor) -> None:
    cursor.execute(
        f"""
        CREATE TABLE IF NOT EXISTS {_migration_table_name()} (
            version INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            checksum TEXT NOT NULL,
            applied_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )


def _applied_migrations(cursor) -> dict[int, tuple[str, str]]:
    cursor.execute(
        f"SELECT version, name, checksum FROM {_migration_table_name()} ORDER BY version"
    )
    return {
        int(version): (str(name), str(checksum))
        for version, name, checksum in cursor.fetchall()
    }


def run_postgres_migrations() -> dict[str, Any]:
    applied_now: list[dict[str, Any]] = []
    with closing(_connect()) as connection:
        with connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_xact_lock(%s)", (MIGRATION_LOCK_ID,))
                _ensure_migration_table(cursor)
                applied = _applied_migrations(cursor)
                known_versions = {migration.version for migration in _selected_migrations()}
                unknown = sorted(set(applied) - known_versions)
                if unknown:
                    raise RuntimeError(
                        f"database schema is newer than this application: versions {unknown}"
                    )
                for migration in _selected_migrations():
                    existing = applied.get(migration.version)
                    if existing is not None:
                        if existing != (migration.name, migration.checksum):
                            raise RuntimeError(
                                f"migration {migration.version} metadata/checksum mismatch"
                            )
                        continue
                    migration.apply()
                    cursor.execute(
                        f"""
                        INSERT INTO {_migration_table_name()} (version, name, checksum)
                        VALUES (%s, %s, %s)
                        """,
                        (migration.version, migration.name, migration.checksum),
                    )
                    applied_now.append(
                        {"version": migration.version, "name": migration.name}
                    )

    return {
        "currentVersion": latest_migration_version(),
        "latestVersion": latest_migration_version(),
        "applied": applied_now,
        "upToDate": True,
    }


def check_postgres_migrations() -> dict[str, Any]:
    latest = latest_migration_version()
    current = 0
    valid = True
    with closing(_connect()) as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT to_regclass(%s)", (f"public.{_migration_table_name()}",))
            if cursor.fetchone()[0] is not None:
                applied = _applied_migrations(cursor)
                current = max(applied, default=0)
                expected = {
                    migration.version: (migration.name, migration.checksum)
                    for migration in _selected_migrations()
                }
                valid = applied == expected
    return {
        "currentVersion": current,
        "latestVersion": latest,
        "upToDate": valid and current == latest,
    }
