from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class CapabilityContext:
    """Identity and request scope shared by every protocol adapter."""

    actor_user_id: str
    actor_type: str = "user"
    tenant_id: str | None = None
    workspace_id: str | None = None
    conversation_id: str | None = None
    scopes: frozenset[str] = field(default_factory=frozenset)
    delegated_by_user_id: str | None = None
    request_id: str | None = None
    session_id: str | None = None
    expires_at: str | None = None
    data_egress_policy: str | None = None
    context_epoch: int = 0

    def __post_init__(self) -> None:
        if not self.actor_user_id.strip():
            raise ValueError("actor_user_id cannot be empty")
        if self.actor_type not in {"user", "agent", "service", "operator"}:
            raise ValueError("actor_type must be user, agent, service, or operator")
        if self.data_egress_policy not in {None, "deny", "redact", "allow"}:
            raise ValueError("data_egress_policy must be deny, redact, or allow")
        if self.context_epoch < 0:
            raise ValueError("context_epoch must be non-negative")
