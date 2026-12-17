"""Protocol-independent application capabilities.

REST routes, hosted agents, MCP adapters, and future SDK adapters should enter
the table domain through this package instead of calling storage or engine
implementations directly.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from app.capabilities.change_sets import ChangeSetCapabilities
    from app.capabilities.collection_forms import CollectionFormCapabilities
    from app.capabilities.context import CapabilityContext
    from app.capabilities.context_packs import ContextPackCapabilities
    from app.capabilities.tables import TableCapabilities
    from app.capabilities.workspaces import WorkspaceCapabilities

__all__ = [
    "CapabilityContext",
    "ChangeSetCapabilities",
    "CollectionFormCapabilities",
    "ContextPackCapabilities",
    "TableCapabilities",
    "WorkspaceCapabilities",
]


def __getattr__(name: str) -> Any:
    """Load public capabilities lazily to keep result types cycle-free."""

    if name == "CapabilityContext":
        from app.capabilities.context import CapabilityContext

        return CapabilityContext
    if name == "ChangeSetCapabilities":
        from app.capabilities.change_sets import ChangeSetCapabilities

        return ChangeSetCapabilities
    if name == "CollectionFormCapabilities":
        from app.capabilities.collection_forms import CollectionFormCapabilities

        return CollectionFormCapabilities
    if name == "ContextPackCapabilities":
        from app.capabilities.context_packs import ContextPackCapabilities

        return ContextPackCapabilities
    if name == "TableCapabilities":
        from app.capabilities.tables import TableCapabilities

        return TableCapabilities
    if name == "WorkspaceCapabilities":
        from app.capabilities.workspaces import WorkspaceCapabilities

        return WorkspaceCapabilities
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
