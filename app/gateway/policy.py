from __future__ import annotations

from app.capabilities import CapabilityContext
from app.gateway.errors import CapabilityAccessDenied


class ScopePolicy:
    """Authorize explicit scoped tokens while preserving legacy unscoped auth.

    Empty scope sets are treated as legacy first-party sessions. Once Django or
    an API key supplies scopes, every mapped capability is checked strictly.
    """

    def authorize(self, context: CapabilityContext, required_scope: str) -> None:
        if not context.scopes:
            return
        if self._matches(context.scopes, required_scope):
            return
        raise CapabilityAccessDenied(required_scope=required_scope)

    @staticmethod
    def _matches(scopes: frozenset[str], required_scope: str) -> bool:
        if "*" in scopes or required_scope in scopes:
            return True
        namespace, _, _ = required_scope.partition(":")
        if f"{namespace}:*" in scopes:
            return True
        # Migration bridge: existing first-party/API tokens used table:write
        # before the headless access layer split creation, preview, and direct
        # mutation into separate capabilities. New tokens should use the fine-
        # grained scopes, but old tokens remain valid during rollout.
        legacy_aliases = {
            "table:create": "table:write",
            "table:preview": "table:write",
            "table:direct_write": "table:write",
        }
        return legacy_aliases.get(required_scope) in scopes
