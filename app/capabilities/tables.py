from __future__ import annotations

from typing import Any

from app.capabilities.context import CapabilityContext
from app.capabilities.results import TableCommandResultV2
from app.services.table_command_service_v2 import (
    bootstrap_table_v2,
    delete_table_v2,
    execute_table_transaction_v2,
    get_history_v2,
    get_table_v2,
    get_table_version_v2,
    list_tables_v2,
    replay_table_v2,
    switch_table_v2,
    undo_last_transaction_v2,
)
from app.services.table_preview_service_v2 import (
    get_preview_summary_v2,
    get_preview_window_v2,
    preview_transaction_v2,
)
from app.services.excel_export_service_v2 import export_table_xlsx_v2
from app.services.table_headless_service_v2 import (
    aggregate_table_rows_v2,
    describe_table_v2,
    query_table_rows_v2,
)


class TableCapabilities:
    """Stable application boundary for table reads, previews, and writes.

    The current implementation delegates to the existing v2 services. Keeping
    that delegation here lets protocol adapters converge on one interface while
    service internals are separated incrementally.
    """

    def __init__(self, context: CapabilityContext):
        self.context = context

    @property
    def actor_user_id(self) -> str:
        return self.context.actor_user_id

    def list_tables(
        self,
        *,
        query: str | None = None,
        limit: int = 20,
        offset: int = 0,
        workspace_id: str | None = None,
    ):
        return list_tables_v2(
            actor_user_id=self.actor_user_id,
            query=query,
            limit=limit,
            offset=offset,
            workspace_id=workspace_id or self.context.workspace_id,
        )

    def bootstrap(
        self,
        *,
        table: dict[str, Any] | None = None,
        source_table_id: str | None = None,
        table_id: str | None = None,
        access_control: dict[str, Any] | None = None,
        workspace_id: str | None = None,
        source_metadata: dict[str, Any] | None = None,
        overwrite: bool = True,
    ) -> TableCommandResultV2:
        return bootstrap_table_v2(
            table=table,
            source_table_id=source_table_id,
            table_id=table_id,
            owner_user_id=self.actor_user_id,
            access_control=access_control,
            workspace_id=workspace_id or self.context.workspace_id,
            source_metadata=source_metadata,
            overwrite=overwrite,
        )

    def switch_table(
        self,
        table_id: str,
        *,
        workspace_id: str | None = None,
        conversation_id: str | None = None,
    ) -> TableCommandResultV2:
        return switch_table_v2(
            table_id,
            actor_user_id=self.actor_user_id,
            workspace_id=workspace_id or self.context.workspace_id,
            conversation_id=conversation_id or self.context.conversation_id,
        )

    def delete_table(
        self,
        table_id: str,
        *,
        confirmation_name: str,
        workspace_id: str | None = None,
        conversation_id: str | None = None,
    ) -> TableCommandResultV2:
        return delete_table_v2(
            table_id,
            actor_user_id=self.actor_user_id,
            confirmation_name=confirmation_name,
            workspace_id=workspace_id or self.context.workspace_id,
            conversation_id=conversation_id or self.context.conversation_id,
        )

    def get_table(self, table_id: str) -> TableCommandResultV2:
        return get_table_v2(table_id, actor_user_id=self.actor_user_id)

    def get_table_version(self, table_id: str) -> TableCommandResultV2:
        return get_table_version_v2(table_id, actor_user_id=self.actor_user_id)

    def describe_table(self, table_id: str) -> dict[str, Any]:
        return describe_table_v2(table_id, actor_user_id=self.actor_user_id)

    def query_rows(
        self,
        table_id: str,
        *,
        columns: list[str],
        filter_spec: dict[str, Any] | None = None,
        order_by: list[dict[str, Any]] | None = None,
        page_size: int = 50,
        cursor: str | None = None,
        snapshot_version: int | None = None,
    ) -> dict[str, Any]:
        return query_table_rows_v2(
            table_id,
            actor_user_id=self.actor_user_id,
            tenant_id=self.context.tenant_id,
            workspace_id=self.context.workspace_id,
            columns=columns,
            filter_spec=filter_spec,
            order_by=order_by,
            page_size=page_size,
            cursor=cursor,
            snapshot_version=snapshot_version,
        )

    def aggregate_rows(
        self,
        table_id: str,
        *,
        aggregates: list[dict[str, Any]],
        group_by: list[str] | None = None,
        filter_spec: dict[str, Any] | None = None,
        snapshot_version: int | None = None,
    ) -> dict[str, Any]:
        return aggregate_table_rows_v2(
            table_id,
            actor_user_id=self.actor_user_id,
            workspace_id=self.context.workspace_id,
            aggregates=aggregates,
            group_by=group_by,
            filter_spec=filter_spec,
            snapshot_version=snapshot_version,
        )

    def get_history(self, table_id: str) -> TableCommandResultV2:
        return get_history_v2(table_id, actor_user_id=self.actor_user_id)

    def export_xlsx(self, table_id: str):
        return export_table_xlsx_v2(
            table_id,
            actor_user_id=self.actor_user_id,
        )

    def replay(self, table_id: str) -> TableCommandResultV2:
        return replay_table_v2(table_id, actor_user_id=self.actor_user_id)

    def get_preview_summary(self, table_id: str) -> TableCommandResultV2:
        return get_preview_summary_v2(table_id, actor_user_id=self.actor_user_id)

    def get_preview_window(
        self,
        table_id: str,
        *,
        start_row: int = 0,
        end_row: int = 19,
        start_col: int = 0,
        end_col: int = 7,
        include_raw: bool = False,
        include_style: bool = False,
    ) -> TableCommandResultV2:
        return get_preview_window_v2(
            table_id,
            actor_user_id=self.actor_user_id,
            start_row=start_row,
            end_row=end_row,
            start_col=start_col,
            end_col=end_col,
            include_raw=include_raw,
            include_style=include_style,
        )

    def preview_transaction(
        self,
        table_id: str,
        *,
        ops: list[dict[str, Any]],
        tx_id: str | None = None,
        base_version: int | None = None,
        read_set: list[str] | None = None,
        meta: dict[str, Any] | None = None,
    ) -> TableCommandResultV2:
        return preview_transaction_v2(
            table_id,
            actor_user_id=self.actor_user_id,
            ops=ops,
            tx_id=tx_id,
            base_version=base_version,
            read_set=read_set,
            meta=meta,
        )

    def apply_transaction(
        self,
        table_id: str,
        *,
        ops: list[dict[str, Any]],
        tx_id: str | None = None,
        base_version: int | None = None,
        read_set: list[str] | None = None,
        meta: dict[str, Any] | None = None,
        preview_id: str | None = None,
    ) -> TableCommandResultV2:
        kwargs: dict[str, Any] = {
            "table_id": table_id,
            "ops": ops,
            "actor_user_id": self.actor_user_id,
            "tx_id": tx_id,
            "base_version": base_version,
            "read_set": read_set,
            "meta": meta,
        }
        if preview_id is not None:
            kwargs["preview_id"] = preview_id
        return execute_table_transaction_v2(
            **kwargs,
        )

    def undo(self, table_id: str, *, tx_id: str | None = None) -> TableCommandResultV2:
        return undo_last_transaction_v2(
            table_id=table_id,
            actor_user_id=self.actor_user_id,
            tx_id=tx_id,
        )
