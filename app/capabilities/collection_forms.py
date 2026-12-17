from __future__ import annotations

from typing import Any

from app.capabilities.context import CapabilityContext
from app.services.collection_form_service_v2 import (
    close_form_v2,
    create_form_draft_v2,
    get_form_v2,
    list_forms_v2,
    publish_form_v2,
    update_form_draft_v2,
)


class CollectionFormCapabilities:
    def __init__(self, context: CapabilityContext):
        self.context = context

    def create_draft(self, payload: dict[str, Any]) -> dict[str, Any]:
        return create_form_draft_v2(payload, actor_user_id=self.context.actor_user_id)

    def list_for_table(self, table_id: str) -> list[dict[str, Any]]:
        return list_forms_v2(table_id, actor_user_id=self.context.actor_user_id)

    def get(self, form_id: str) -> dict[str, Any]:
        return get_form_v2(form_id, actor_user_id=self.context.actor_user_id)

    def update_draft(self, form_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        return update_form_draft_v2(form_id, payload, actor_user_id=self.context.actor_user_id)

    def publish(self, form_id: str) -> dict[str, Any]:
        return publish_form_v2(form_id, actor_user_id=self.context.actor_user_id)

    def close(self, form_id: str) -> dict[str, Any]:
        return close_form_v2(form_id, actor_user_id=self.context.actor_user_id)
