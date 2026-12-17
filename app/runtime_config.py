from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

from fastapi import HTTPException
from dotenv import load_dotenv

from app.auth import DEFAULT_JWT_SECRET


load_dotenv()

PRODUCTION_ENV_NAMES = {"production", "prod"}
TRUE_VALUES = {"1", "true", "yes", "on"}
PLACEHOLDER_MARKERS = (
    "change-me",
    "changeme",
    "replace-me",
    "replace_with",
    "replace-with",
    "your-secret",
    "your_api_key",
)


def _env(name: str, default: str = "") -> str:
    return (os.getenv(name) or default).strip()


def _bool_env(name: str, *, default: bool) -> bool:
    value = _env(name)
    if not value:
        return default
    return value.lower() in TRUE_VALUES


def _is_placeholder(value: str) -> bool:
    normalized = value.strip().lower()
    return any(marker in normalized for marker in PLACEHOLDER_MARKERS)


def is_production() -> bool:
    return _env("AITABLE_ENV", "development").lower() in PRODUCTION_ENV_NAMES


def get_deployment_mode() -> str:
    return _env("AITABLE_DEPLOYMENT_MODE", "single_user").lower()


def get_single_user_id() -> str:
    return _env("AITABLE_SINGLE_USER_ID")


def is_debug_api_enabled() -> bool:
    return _bool_env("TABLE_V2_DEBUG_API_ENABLED", default=not is_production() and get_deployment_mode() != "developer")


def is_legacy_api_enabled() -> bool:
    return _bool_env("TABLE_V2_LEGACY_API_ENABLED", default=not is_production() and get_deployment_mode() != "developer")


def is_agent_enabled() -> bool:
    return _bool_env("TABLE_AGENT_ENABLED", default=get_deployment_mode() != "developer")


def is_guest_agent_enabled() -> bool:
    return _bool_env("GUEST_AGENT_ENABLED", default=get_deployment_mode() != "developer")


def is_request_logging_enabled() -> bool:
    return _bool_env("AITABLE_REQUEST_LOG_ENABLED", default=is_production())


def get_cors_origins() -> list[str]:
    configured = _env("TABLE_V2_CORS_ORIGINS")
    if configured:
        return [item.strip() for item in configured.split(",") if item.strip()]
    if is_production():
        return []
    return [
        "http://localhost:14312",
        "http://127.0.0.1:14312",
        "http://localhost:15175",
        "http://127.0.0.1:15175",
        "http://localhost:5174",
        "http://127.0.0.1:5174",
        "http://localhost:4173",
        "http://127.0.0.1:4173",
    ]


def get_allowed_hosts() -> list[str]:
    configured = _env("TABLE_V2_ALLOWED_HOSTS")
    if configured:
        return [item.strip() for item in configured.split(",") if item.strip()]
    return [] if is_production() else ["*"]


def require_debug_api_enabled() -> None:
    if not is_debug_api_enabled():
        raise HTTPException(status_code=404, detail="not found")


def require_legacy_api_enabled() -> None:
    if not is_legacy_api_enabled():
        raise HTTPException(status_code=404, detail="not found")


@dataclass(frozen=True)
class RuntimeValidation:
    ok: bool
    environment: str
    deployment_mode: str
    issues: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "environment": self.environment,
            "deploymentMode": self.deployment_mode,
            "issues": list(self.issues),
        }


def validate_runtime_config() -> RuntimeValidation:
    environment = _env("AITABLE_ENV", "development").lower()
    deployment_mode = get_deployment_mode()
    issues: list[str] = []
    from app.developer.storage import get_storage_adapter, storage_adapter_configured, StorageAdapterError
    custom_storage = deployment_mode == "developer" and storage_adapter_configured()
    if storage_adapter_configured():
        try:
            adapter = get_storage_adapter()
            if is_production() and adapter is not None:
                if not adapter.durable:
                    issues.append("AITABLE_STORAGE_ADAPTER_FACTORY must provide durable storage in production")
                if not adapter.shared_lock:
                    issues.append("AITABLE_STORAGE_ADAPTER_FACTORY must provide a shared lock across engine workers in production")
        except StorageAdapterError as exc:
            issues.append(f"AITABLE_STORAGE_ADAPTER_FACTORY: {exc}")

    if deployment_mode == "developer":
        from app.developer.auth import configuration_issues
        issues.extend(configuration_issues())
        if get_single_user_id():
            issues.append("AITABLE_SINGLE_USER_ID must be empty in developer mode")
        if _bool_env("SAAS_AUTH_ENABLED", default=False):
            issues.append("SAAS_AUTH_ENABLED must be false in developer mode")
        if is_agent_enabled():
            issues.append("TABLE_AGENT_ENABLED must be false in developer mode")
        if is_guest_agent_enabled():
            issues.append("GUEST_AGENT_ENABLED must be false in developer mode")
        if is_debug_api_enabled():
            issues.append("TABLE_V2_DEBUG_API_ENABLED must be false in developer mode")
        if is_legacy_api_enabled():
            issues.append("TABLE_V2_LEGACY_API_ENABLED must be false in developer mode")
        collaboration_backend = (_env("COLLABORATION_V2_STORE_BACKEND") or _env("WORKSPACE_V2_STORE_BACKEND") or _env("TABLE_V2_STORE_BACKEND")).lower()
        if is_production() and not custom_storage and collaboration_backend != "postgres":
            issues.append("COLLABORATION_V2_STORE_BACKEND must resolve to postgres in developer mode")
        cursor_secret = _env("AITABLE_HEADLESS_CURSOR_SECRET")
        if is_production() and (len(cursor_secret) < 32 or _is_placeholder(cursor_secret)):
            issues.append("AITABLE_HEADLESS_CURSOR_SECRET must be a non-placeholder secret of at least 32 characters")

    if not is_production():
        return RuntimeValidation(
            ok=not issues,
            environment=environment,
            deployment_mode=deployment_mode,
            issues=tuple(issues),
        )

    if deployment_mode not in {"single_user", "saas", "developer"}:
        issues.append("AITABLE_DEPLOYMENT_MODE must be single_user, saas, or developer")
    if deployment_mode == "single_user" and not get_single_user_id():
        issues.append("AITABLE_SINGLE_USER_ID is required")
    if deployment_mode == "saas":
        if get_single_user_id():
            issues.append("AITABLE_SINGLE_USER_ID must be empty in saas mode")
        if not _bool_env("SAAS_AUTH_ENABLED", default=False):
            issues.append("SAAS_AUTH_ENABLED must be true in saas mode")
        resend_api_key = _env("RESEND_API_KEY")
        if not resend_api_key or _is_placeholder(resend_api_key):
            issues.append(
                "RESEND_API_KEY must be configured with a non-placeholder value in saas mode"
            )
        if not _env("EMAIL_FROM"):
            issues.append("EMAIL_FROM is required in saas mode")
        public_app_url = _env("PUBLIC_APP_URL")
        if not public_app_url.startswith(("https://", "http://")):
            issues.append("PUBLIC_APP_URL must be an absolute http(s) URL in saas mode")
        if _env("SAAS_STORE_BACKEND").lower() != "postgres":
            issues.append("SAAS_STORE_BACKEND must be postgres in saas mode")
        collaboration_backend = (
            _env("COLLABORATION_V2_STORE_BACKEND")
            or _env("WORKSPACE_V2_STORE_BACKEND")
            or _env("TABLE_V2_STORE_BACKEND")
        ).lower()
        if collaboration_backend != "postgres":
            issues.append("COLLABORATION_V2_STORE_BACKEND must resolve to postgres in saas mode")
    if _env("TABLE_V2_AUTH_MODE").lower() != "required":
        issues.append("TABLE_V2_AUTH_MODE must be required")
    if _env("TABLE_V2_DIRECT_WRITE_MODE").lower() != "disabled":
        issues.append("TABLE_V2_DIRECT_WRITE_MODE must be disabled")
    if not custom_storage:
        if _env("TABLE_V2_STORE_BACKEND").lower() != "postgres":
            issues.append("TABLE_V2_STORE_BACKEND must be postgres")
        change_set_backend = _env("CHANGE_SET_V2_STORE_BACKEND").lower()
        if change_set_backend and change_set_backend != "postgres":
            issues.append("CHANGE_SET_V2_STORE_BACKEND must be postgres when set")
        workspace_backend = _env("WORKSPACE_V2_STORE_BACKEND").lower()
        if workspace_backend and workspace_backend != "postgres":
            issues.append("WORKSPACE_V2_STORE_BACKEND must be postgres when set")
        excel_import_plan_backend = (
            _env("EXCEL_IMPORT_PLAN_STORE_BACKEND")
            or _env("TABLE_V2_STORE_BACKEND")
        ).lower()
        if excel_import_plan_backend != "postgres":
            issues.append("EXCEL_IMPORT_PLAN_STORE_BACKEND must resolve to postgres")
        excel_import_audit_backend = (
            _env("EXCEL_IMPORT_AUDIT_STORE_BACKEND")
            or _env("TABLE_V2_STORE_BACKEND")
        ).lower()
        if excel_import_audit_backend != "postgres":
            issues.append("EXCEL_IMPORT_AUDIT_STORE_BACKEND must resolve to postgres")
        product_audit_backend = (
            _env("PRODUCT_AUDIT_V2_STORE_BACKEND")
            or _env("TABLE_V2_STORE_BACKEND")
        ).lower()
        if product_audit_backend != "postgres":
            issues.append("PRODUCT_AUDIT_V2_STORE_BACKEND must resolve to postgres")
        table_event_backend = (
            _env("TABLE_EVENT_V2_STORE_BACKEND")
            or _env("TABLE_V2_STORE_BACKEND")
        ).lower()
        if table_event_backend != "postgres":
            issues.append("TABLE_EVENT_V2_STORE_BACKEND must resolve to postgres")
    if is_debug_api_enabled():
        issues.append("TABLE_V2_DEBUG_API_ENABLED must be false")
    if is_legacy_api_enabled():
        issues.append("TABLE_V2_LEGACY_API_ENABLED must be false")

    jwt_secret = _env("TABLE_V2_JWT_SECRET")
    if deployment_mode != "developer" and (
        not jwt_secret
        or jwt_secret == DEFAULT_JWT_SECRET
        or len(jwt_secret) < 32
        or _is_placeholder(jwt_secret)
    ):
        issues.append("TABLE_V2_JWT_SECRET must be a non-default secret of at least 32 characters")
    form_token_secret = _env("FORM_PUBLIC_TOKEN_SECRET")
    if deployment_mode != "developer" and (
        not form_token_secret
        or form_token_secret == jwt_secret
        or len(form_token_secret) < 32
        or _is_placeholder(form_token_secret)
    ):
        issues.append("FORM_PUBLIC_TOKEN_SECRET must be a distinct non-placeholder secret of at least 32 characters")
    if _env("TABLE_V2_JWT_ALGORITHM", "HS256") not in {"HS256", "HS384", "HS512"}:
        issues.append("TABLE_V2_JWT_ALGORITHM must be HS256, HS384, or HS512")
    try:
        jwt_ttl = int(_env("TABLE_V2_JWT_TTL_SECONDS", "86400"))
    except ValueError:
        jwt_ttl = 0
    if jwt_ttl < 300 or jwt_ttl > 604800:
        issues.append("TABLE_V2_JWT_TTL_SECONDS must be between 300 and 604800")

    cors_origins = get_cors_origins()
    if not cors_origins or "*" in cors_origins:
        issues.append("TABLE_V2_CORS_ORIGINS must list explicit production origins")
    allowed_hosts = get_allowed_hosts()
    if not allowed_hosts or "*" in allowed_hosts:
        issues.append("TABLE_V2_ALLOWED_HOSTS must list explicit production hosts")

    postgres_dsn = _env("TABLE_V2_POSTGRES_DSN")
    postgres_password = _env("TABLE_V2_POSTGRES_PASSWORD")
    has_postgres_connection = bool(
        postgres_dsn
        or (
            _env("TABLE_V2_POSTGRES_HOST")
            and _env("TABLE_V2_POSTGRES_DB")
            and _env("TABLE_V2_POSTGRES_USER")
            and postgres_password
        )
    )
    if not custom_storage and not has_postgres_connection:
        issues.append("PostgreSQL connection settings are incomplete")
    elif not custom_storage and _is_placeholder(postgres_dsn or postgres_password):
        issues.append("PostgreSQL password/DSN still contains a placeholder")

    agent_provider = (
        _env("QWEN_PROVIDER") or _env("TABLE_AGENT_PROVIDER") or "qwen"
    ).lower()
    if is_agent_enabled():
        if deployment_mode == "saas" and agent_provider == "glm_code":
            issues.append(
                "QWEN_PROVIDER must not be glm_code in saas mode; "
                "GLM Coding Plan credentials are not valid for SaaS customer traffic"
            )
        if agent_provider == "glm_code":
            agent_api_key = _env("GLM_CODE_API_KEY") or _env("TABLE_AGENT_API_KEY")
            agent_key_name = "GLM_CODE_API_KEY"
        else:
            agent_api_key = (
                _env("QWEN_KEY")
                or _env("QWEN_API_KEY")
                or _env("DASHSCOPE_API_KEY")
                or _env("TABLE_AGENT_API_KEY")
            )
            agent_key_name = "QWEN_KEY"
        if not agent_api_key or _is_placeholder(agent_api_key):
            issues.append(
                f"{agent_key_name} must be configured while TABLE_AGENT_ENABLED=true"
            )

    return RuntimeValidation(
        ok=not issues,
        environment=environment,
        deployment_mode=deployment_mode,
        issues=tuple(issues),
    )


def assert_runtime_config() -> RuntimeValidation:
    validation = validate_runtime_config()
    if not validation.ok:
        joined = "; ".join(validation.issues)
        raise RuntimeError(f"Unsafe production configuration: {joined}")
    return validation


def build_readiness_report() -> dict[str, Any]:
    validation = validate_runtime_config()
    checks: dict[str, dict[str, Any]] = {
        "configuration": {
            "ok": validation.ok,
            "issues": list(validation.issues),
        }
    }
    from app.developer.storage import check_storage_health, check_storage_schema, storage_adapter_configured
    custom_storage = validation.deployment_mode == "developer" and storage_adapter_configured()
    if custom_storage:
        try:
            check_storage_health()
            checks["customerStorage"] = {"ok": True}
        except Exception as exc:
            checks["customerStorage"] = {"ok": False, "errorType": type(exc).__name__}

    if is_production() or custom_storage:
        try:
            migration_status = check_storage_schema() if custom_storage else __import__(
                "app.postgres_migrations", fromlist=["check_postgres_migrations"],
            ).check_postgres_migrations()
            checks["schemaMigrations"] = {
                "ok": migration_status["upToDate"],
                **{key: migration_status[key] for key in ("currentVersion", "latestVersion") if key in migration_status},
            }
        except Exception as exc:  # noqa: BLE001
            checks["schemaMigrations"] = {
                "ok": False,
                "errorType": type(exc).__name__,
            }

    probes = (
        (
            "tableStore",
            lambda: __import__(
                "app.services.table_store_provider_v2",
                fromlist=["get_table_store_v2"],
            ).get_table_store_v2().get_table("__aitable_readiness__"),
        ),
        (
            "changeSetStore",
            lambda: __import__(
                "app.services.change_set_store_v2",
                fromlist=["get_change_set_store_v2"],
            ).get_change_set_store_v2().get("__aitable_readiness__"),
        ),
        (
            "workspaceStore",
            lambda: __import__(
                "app.services.workspace_service_v2",
                fromlist=["get_workspace_store_v2"],
            ).get_workspace_store_v2().get_workspace("__aitable_readiness__"),
        ),
        (
            "collectionFormStore",
            lambda: __import__(
                "app.services.collection_form_store_v2",
                fromlist=["get_collection_form_store_v2"],
            ).get_collection_form_store_v2().health(),
        ),
        (
            "excelImportPlanStore",
            lambda: __import__(
                "app.services.excel_import_plan_store_v2",
                fromlist=["health_excel_import_plan_store_v2"],
            ).health_excel_import_plan_store_v2(),
        ),
        (
            "excelImportAuditStore",
            lambda: __import__(
                "app.services.excel_import_audit_store_v2",
                fromlist=["health_excel_import_audit_store_v2"],
            ).health_excel_import_audit_store_v2(),
        ),
        (
            "productAuditStore",
            lambda: __import__(
                "app.services.product_audit_store_v2",
                fromlist=["get_product_audit_store_v2"],
            ).get_product_audit_store_v2().health(),
        ),
        (
            "tableEventStore",
            lambda: __import__(
                "app.services.table_event_service_v2",
                fromlist=["get_table_event_store_v2"],
            ).get_table_event_store_v2().health(),
        ),
    )
    for name, probe in probes:
        if custom_storage and name in {"collectionFormStore", "excelImportPlanStore", "excelImportAuditStore"}:
            # These features are unavailable in the current developer protocol.
            continue
        try:
            probe()
            checks[name] = {"ok": True}
        except Exception as exc:  # noqa: BLE001
            checks[name] = {
                "ok": False,
                "errorType": type(exc).__name__,
            }

    if validation.deployment_mode == "developer":
        try:
            __import__("app.services.collaboration_store_v2", fromlist=["get_collaboration_store_v2"]).get_collaboration_store_v2().list_workspace_ids_for_user("__aitable_readiness__")
            checks["collaborationStore"] = {"ok": True}
        except Exception as exc:
            checks["collaborationStore"] = {"ok": False, "errorType": type(exc).__name__}

    if validation.deployment_mode == "saas":
        try:
            __import__(
                "app.saas.store",
                fromlist=["get_saas_store"],
            ).get_saas_store().health()
            checks["saasStore"] = {"ok": True}
        except Exception as exc:  # noqa: BLE001
            checks["saasStore"] = {
                "ok": False,
                "errorType": type(exc).__name__,
            }

        try:
            __import__(
                "app.services.collaboration_store_v2",
                fromlist=["get_collaboration_store_v2"],
            ).get_collaboration_store_v2().list_workspace_ids_for_user(
                "__aitable_readiness__"
            )
            checks["collaborationStore"] = {"ok": True}
        except Exception as exc:  # noqa: BLE001
            checks["collaborationStore"] = {
                "ok": False,
                "errorType": type(exc).__name__,
            }

    ready = all(check.get("ok") is True for check in checks.values())
    return {
        "status": "ready" if ready else "not_ready",
        "ready": ready,
        "environment": validation.environment,
        "deploymentMode": validation.deployment_mode,
        "checks": checks,
    }
