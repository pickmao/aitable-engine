from __future__ import annotations


class CapabilityAccessDenied(Exception):
    def __init__(self, *, required_scope: str, message: str | None = None):
        self.required_scope = required_scope
        self.code = "SCOPE_DENIED"
        super().__init__(message or f"missing required scope: {required_scope}")
