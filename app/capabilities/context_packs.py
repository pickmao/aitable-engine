from __future__ import annotations

from app.capabilities.context import CapabilityContext
from app.services.context_pack_service_v2 import build_context_pack_v2


class ContextPackCapabilities:
    """Build short-lived, policy-bound context references for Agent writes."""

    def __init__(self, context: CapabilityContext):
        self.context = context

    def build(
        self,
        table_id: str,
        *,
        allowed_ops: list[str] | None = None,
        max_affected_rows: int | None = None,
        max_affected_cells: int | None = None,
        idempotency_key: str | None = None,
    ):
        return build_context_pack_v2(
            self.context,
            table_id,
            allowed_ops=allowed_ops,
            max_affected_rows=max_affected_rows,
            max_affected_cells=max_affected_cells,
            idempotency_key=idempotency_key,
        )
