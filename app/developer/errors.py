from __future__ import annotations

from typing import Any


class DeveloperError(ValueError):
    def __init__(self, code: str, message: str, *, status: int = 422,
                 details: dict[str, Any] | None = None, retryable: bool = False):
        super().__init__(message)
        self.code = code
        self.status = status
        self.details = details or {}
        self.retryable = retryable


def error_payload(error: DeveloperError, request_id: str) -> dict[str, Any]:
    aliases = {"permission_denied": "FORBIDDEN", "session_revoked": "UNAUTHENTICATED",
        "invalid_tool_input": "INVALID_INPUT", "change_set_id_reused": "IDEMPOTENCY_CONFLICT",
        "proposal_changed": "PROPOSAL_CHANGED", "precondition_failed": "VERSION_CONFLICT",
        "stale_context": "VERSION_CONFLICT", "stale_cursor": "VERSION_CONFLICT", "conflict": "VERSION_CONFLICT",
        "edit_lease_held": "LEASE_CONFLICT", "edit_lease_required": "LEASE_CONFLICT", "edit_lease_lost": "LEASE_CONFLICT"}
    return {"ok": False, "error": {"code": aliases.get(error.code, error.code.upper()), "message": str(error),
        "retryable": error.retryable, "requestId": request_id,
        **({"details": error.details} if error.details else {})}}
