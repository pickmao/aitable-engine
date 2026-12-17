from __future__ import annotations

from typing import Any

from app.capabilities.context import CapabilityContext
from app.services.change_set_service_v2 import (
    cancel_change_set_v2,
    commit_change_set_v2,
    create_change_set_v2,
    create_undo_change_set_v2,
    create_redo_change_set_v2,
    get_change_set_v2,
    list_change_sets_v2,
    review_change_set_v2,
)
from app.services.context_pack_service_v2 import (
    ContextPackError,
    validate_context_pack_for_change_set_v2,
)


class ChangeSetCapabilities:
    """Application boundary for previewed and reviewable table changes."""

    def __init__(self, context: CapabilityContext):
        self.context = context

    def create(
        self,
        table_id: str,
        *,
        ops: list[dict[str, Any]],
        user_intent: str | None = None,
        approval_mode: str | None = "manual",
        change_set_id: str | None = None,
        tx_id: str | None = None,
        base_version: int | None = None,
        read_set: list[str] | None = None,
        preconditions: dict[str, Any] | None = None,
        meta: dict[str, Any] | None = None,
        preview_id: str | None = None,
        context_pack_id: str | None = None,
    ):
        context_pack_ref = None
        if context_pack_id:
            context_pack_ref = validate_context_pack_for_change_set_v2(
                self.context,
                context_pack_id,
                table_id=table_id,
                ops=ops,
            )
            pack_base_version = int(context_pack_ref["baseVersion"])
            if base_version is not None and int(base_version) != pack_base_version:
                raise ContextPackError(
                    "context_pack_mismatch",
                    "base_version does not match the referenced Context Pack.",
                    status_code=409,
                    details={
                        "contextPackBaseVersion": pack_base_version,
                        "suppliedBaseVersion": base_version,
                    },
                )
            base_version = pack_base_version
        return create_change_set_v2(
            table_id=table_id,
            actor_user_id=self.context.actor_user_id,
            actor_type=self.context.actor_type,
            ops=ops,
            user_intent=user_intent,
            approval_mode=approval_mode,
            change_set_id=change_set_id,
            tx_id=tx_id,
            base_version=base_version,
            read_set=read_set,
            preconditions=preconditions,
            meta=meta,
            preview_id=preview_id,
            context_pack_ref=context_pack_ref,
        )

    def create_undo(
        self,
        table_id: str,
        *,
        approval_mode: str | None = "manual",
        change_set_id: str | None = None,
        tx_id: str | None = None,
        meta: dict[str, Any] | None = None,
        context_pack_id: str | None = None,
        target_transaction_id: str | None = None,
    ):
        return create_undo_change_set_v2(
            table_id=table_id,
            actor_user_id=self.context.actor_user_id,
            actor_type=self.context.actor_type,
            approval_mode=approval_mode,
            change_set_id=change_set_id,
            tx_id=tx_id,
            meta=meta,
            context_pack_id=context_pack_id,
            capability_context=self.context if context_pack_id else None,
            target_transaction_id=target_transaction_id,
        )

    def create_redo(self, table_id: str, *, approval_mode: str | None = "manual",
        change_set_id: str | None = None, tx_id: str | None = None,
        meta: dict[str, Any] | None = None, target_transaction_id: str | None = None):
        return create_redo_change_set_v2(table_id=table_id, actor_user_id=self.context.actor_user_id,
            actor_type=self.context.actor_type, approval_mode=approval_mode, change_set_id=change_set_id,
            tx_id=tx_id, meta=meta, target_transaction_id=target_transaction_id)

    def list(
        self,
        table_id: str,
        *,
        limit: int = 50,
        offset: int = 0,
        status: str | None = None,
    ):
        return list_change_sets_v2(
            table_id,
            actor_user_id=self.context.actor_user_id,
            limit=limit,
            offset=offset,
            status=status,
        )

    def get(self, change_set_id: str):
        return get_change_set_v2(change_set_id, actor_user_id=self.context.actor_user_id)

    def cancel(self, change_set_id: str, *, reason: str | None = None):
        return cancel_change_set_v2(
            change_set_id,
            actor_user_id=self.context.actor_user_id,
            actor_type=self.context.actor_type,
            reason=reason,
        )

    def review(
        self,
        change_set_id: str,
        *,
        action: str,
        reviewer_type: str | None = None,
        reviewer_id: str | None = None,
        reason: str | None = None,
        commit_after_approval: bool = False,
    ):
        return review_change_set_v2(
            change_set_id,
            actor_user_id=self.context.actor_user_id,
            action=action,
            reviewer_type=reviewer_type or self.context.actor_type,
            reviewer_id=reviewer_id,
            reason=reason,
            commit_after_approval=commit_after_approval,
        )

    def commit(self, change_set_id: str, *, tx_id: str | None = None):
        return commit_change_set_v2(
            change_set_id,
            actor_user_id=self.context.actor_user_id,
            actor_type=self.context.actor_type,
            tx_id=tx_id,
        )
