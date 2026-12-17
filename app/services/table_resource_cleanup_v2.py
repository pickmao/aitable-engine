"""Delete non-table-engine records that belong exclusively to a table."""

from __future__ import annotations

from typing import Any


def cleanup_table_resources_v2(table_id: str) -> dict[str, Any]:
    from app.services.change_set_store_v2 import get_change_set_store_v2
    from app.services.collection_form_store_v2 import get_collection_form_store_v2
    from app.services.preview_store_v2 import get_preview_store_v2

    return {
        "collectionForms": get_collection_form_store_v2().delete_for_table(table_id),
        "changeSets": get_change_set_store_v2().delete_for_table(table_id),
        "previews": get_preview_store_v2().discard_for_table(table_id),
    }
