"""Customer-owned persistence extension for the developer engine.

The engine depends on store contracts, never a customer's database driver.
Factories must instantiate their stores directly, without calling the global
store providers (which would recursively load the same factory).
"""
from __future__ import annotations

from dataclasses import dataclass
import importlib
import os
import re
import threading
from typing import Any, Callable, ContextManager, TYPE_CHECKING

if TYPE_CHECKING:
    from app.table_engine_v2.store_base import TableStoreV2
    from app.services.change_set_store_v2 import ChangeSetStoreV2
    from app.services.workspace_store_base_v2 import WorkspaceRegistryStoreV2
    from app.services.collaboration_store_v2 import CollaborationStoreV2
    from app.services.product_audit_store_v2 import ProductAuditStoreV2
    from app.services.table_event_service_v2 import TableEventStoreV2


class StorageAdapterError(RuntimeError):
    """Configuration error whose message does not expose customer credentials."""


@dataclass(frozen=True)
class StorageAdapter:
    name: str
    table: TableStoreV2
    change_set: ChangeSetStoreV2
    workspace: WorkspaceRegistryStoreV2
    collaboration: CollaborationStoreV2
    product_audit: ProductAuditStoreV2
    table_event: TableEventStoreV2
    lock: Callable[[str], ContextManager[Any]]
    health: Callable[[], None]
    migrate: Callable[[], dict[str, Any]]
    schema_status: Callable[[], dict[str, Any]]
    durable: bool = False
    shared_lock: bool = False
    contract_version: int = 1


# All stores form one bundle: a missing store must never select a native backend.
STORE_METHODS: dict[str, tuple[str, ...]] = {
    "table": (
        "gen_table_id", "save_initial_table", "get_table", "get_state",
        "delete_table", "get_table_metadata", "list_table_states",
        "list_table_metadata", "get_history", "get_history_since_version",
        "get_latest_history", "transfer_ownership", "replay_table",
        "apply_transaction", "undo_last",
    ),
    "change_set": ("save", "get", "list_for_table", "count_for_table", "delete_for_table", "reset"),
    "workspace": (
        "ensure_workspace", "get_workspace", "list_workspaces", "delete_workspace",
        "ensure_conversation", "get_conversation", "update_active_table", "clear_active_table",
    ),
    "collaboration": (
        "ensure_owner_member", "get_member", "list_members", "list_workspace_ids_for_user",
        "count_active_members", "create_invite", "list_invites", "accept_invite",
        "update_member_role", "remove_member", "delete_workspace", "get_lease",
        "delete_table_lease", "acquire_lease", "renew_lease", "release_lease",
        "begin_lease_commit", "finish_lease_commit",
    ),
    "product_audit": ("health", "append_event", "list_events"),
    "table_event": ("health", "append", "list_after", "latest_sequence", "oldest_sequence", "reset"),
}

_cache_lock = threading.RLock()
_cached_reference: str | None = None
_cached_adapter: StorageAdapter | None = None
_loading = threading.local()


def storage_adapter_configured() -> bool:
    return bool((os.getenv("AITABLE_STORAGE_ADAPTER_FACTORY") or "").strip())


def _validate(adapter: Any) -> StorageAdapter:
    if not isinstance(adapter, StorageAdapter):
        raise StorageAdapterError("Customer storage factory must return StorageAdapter")
    if type(adapter.contract_version) is not int or adapter.contract_version != 1:
        raise StorageAdapterError("Unsupported customer storage contract_version; expected 1")
    if not isinstance(adapter.name, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", adapter.name):
        raise StorageAdapterError("Customer storage name must be a short identifier")
    if type(adapter.durable) is not bool or type(adapter.shared_lock) is not bool:
        raise StorageAdapterError("Customer storage durable/shared_lock must be booleans")
    for name, methods in STORE_METHODS.items():
        store = getattr(adapter, name)
        missing = [method for method in methods if not callable(getattr(store, method, None))]
        if missing:
            raise StorageAdapterError(f"Customer storage {name} is missing methods: {', '.join(missing)}")
    # Inheriting this base supplies version/conflict/history helper semantics.
    from app.table_engine_v2.store_base import TableStoreV2
    if not isinstance(adapter.table, TableStoreV2):
        raise StorageAdapterError("Customer table store must extend TableStoreV2")
    if type(adapter.table).list_table_metadata is TableStoreV2.list_table_metadata:
        raise StorageAdapterError("Customer table store must override list_table_metadata to filter workspace before pagination")
    for hook in ("lock", "health", "migrate", "schema_status"):
        if not callable(getattr(adapter, hook)):
            raise StorageAdapterError(f"Customer storage {hook} must be callable")
    return adapter


def get_storage_adapter() -> StorageAdapter | None:
    """Load one trusted, server-installed Python factory per process."""
    global _cached_reference, _cached_adapter
    reference = (os.getenv("AITABLE_STORAGE_ADAPTER_FACTORY") or "").strip()
    if not reference:
        return None
    if (os.getenv("AITABLE_DEPLOYMENT_MODE") or "single_user").strip().lower() != "developer":
        raise StorageAdapterError("AITABLE_STORAGE_ADAPTER_FACTORY is only supported in developer mode")
    if not re.fullmatch(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*:[A-Za-z_]\w*", reference):
        raise StorageAdapterError("AITABLE_STORAGE_ADAPTER_FACTORY must be module:factory")
    with _cache_lock:
        if getattr(_loading, "active", False):
            raise StorageAdapterError("Customer factory must instantiate stores directly, not use global store providers")
        if _cached_reference == reference and _cached_adapter is not None:
            return _cached_adapter
        module_name, factory_name = reference.split(":")
        _loading.active = True
        try:
            factory = getattr(importlib.import_module(module_name), factory_name)
            if not callable(factory):
                raise StorageAdapterError("Customer storage factory must be callable")
            adapter = _validate(factory())
        except StorageAdapterError:
            raise
        except Exception:
            # Import/connection exceptions can contain a DSN or password.
            raise StorageAdapterError("Customer storage factory could not be loaded or initialized") from None
        finally:
            _loading.active = False
        _cached_reference, _cached_adapter = reference, adapter
        return adapter


def get_custom_store(name: str) -> Any | None:
    if name not in STORE_METHODS:
        raise StorageAdapterError("Unknown customer storage contract")
    adapter = get_storage_adapter()
    return getattr(adapter, name) if adapter is not None else None


def reset_storage_adapter() -> None:
    """Clear the factory cache for tests; restart workers to change deployment config."""
    global _cached_reference, _cached_adapter
    with _cache_lock:
        _cached_reference = _cached_adapter = None


def check_storage_schema(*, migrate: bool = False) -> dict[str, Any]:
    adapter = get_storage_adapter()
    if adapter is None:
        raise StorageAdapterError("No customer storage adapter is configured")
    try:
        result = (adapter.migrate if migrate else adapter.schema_status)()
    except Exception:
        raise StorageAdapterError("Customer storage schema hook failed") from None
    if not isinstance(result, dict) or type(result.get("upToDate")) is not bool:
        raise StorageAdapterError("Customer schema hook must return a dict with boolean upToDate")
    # Only expose known non-sensitive schema fields in operational reports.
    return {key: result[key] for key in ("upToDate", "currentVersion", "latestVersion") if key in result}


def check_storage_health() -> None:
    adapter = get_storage_adapter()
    if adapter is None:
        raise StorageAdapterError("No customer storage adapter is configured")
    try:
        result = adapter.health()
    except Exception:
        raise StorageAdapterError("Customer storage health hook failed") from None
    if result is not None:
        raise StorageAdapterError("Customer health hook must return None or raise on failure")
