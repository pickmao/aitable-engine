from __future__ import annotations

from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage

from app.agent_tools import LangChainTableAgentAdapter


def _to_langchain_message(item: dict[str, Any]) -> BaseMessage:
    role = str(item.get("role") or "user").strip().lower()
    content = str(item.get("content") or "")
    if role == "assistant":
        return AIMessage(content=content)
    if role == "system":
        return SystemMessage(content=content)
    return HumanMessage(content=content)


def _normalize_chat_history(chat_history: list[dict[str, Any]] | None) -> list[BaseMessage]:
    if not chat_history:
        return []
    normalized: list[BaseMessage] = []
    for item in chat_history:
        if not isinstance(item, dict):
            continue
        normalized.append(_to_langchain_message(item))
    return normalized


def _augment_user_input(
    *,
    table_id: str,
    workspace_id: str | None,
    conversation_id: str | None,
    user_input: str,
) -> str:
    workspace_line = f"Current workspace_id: {workspace_id}\n" if workspace_id else ""
    conversation_line = (
        f"Current conversation_id: {conversation_id}\n" if conversation_id else ""
    )
    return (
        workspace_line
        + conversation_line
        + f"Current table_id: {table_id}\n"
        + "Use this table_id for table skills unless the user explicitly requests another table.\n\n"
        + f"User request:\n{user_input.strip()}"
    )


def _extract_events(steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for step in steps:
        observation = step.get("observation")
        if not isinstance(observation, dict):
            continue
        event = observation.get("event")
        if isinstance(event, dict):
            events.append(event)
        if isinstance(event, dict) and event.get("type") == "table_created" and event.get("shouldSwitch") is True:
            table_id = event.get("tableId")
            if table_id:
                switch_event = {
                    "type": "switch_table",
                    "tableId": table_id,
                    "tableName": event.get("tableName") or table_id,
                }
                if event.get("workspaceId"):
                    switch_event["workspaceId"] = event.get("workspaceId")
                if event.get("conversationId"):
                    switch_event["conversationId"] = event.get("conversationId")
                events.append(
                    switch_event
                )
        if step.get("tool") == "undo_table_change" and observation.get("ok") is True:
            data = observation.get("data")
            change_set = data.get("changeSet") if isinstance(data, dict) else None
            if (
                isinstance(data, dict)
                and isinstance(change_set, dict)
                and change_set.get("status") == "committed"
                and data.get("tableId")
            ):
                events.append(
                    {
                        "type": "table_updated",
                        "reason": "undo",
                        "tableId": data.get("tableId"),
                        "currentVersion": data.get("currentVersion"),
                    }
                )
    return events


def describe_table_agent_v2(*, actor_user_id: str) -> dict[str, Any]:
    adapter = LangChainTableAgentAdapter.from_env(
        actor_user_id=actor_user_id,
        allow_apply_tool=False,
    )
    return adapter.describe()


def chat_with_table_agent_v2(
    *,
    table_id: str,
    actor_user_id: str,
    workspace_id: str | None = None,
    conversation_id: str | None = None,
    request_id: str | None = None,
    user_input: str,
    chat_history: list[dict[str, Any]] | None = None,
    on_event=None,
) -> dict[str, Any]:
    adapter = LangChainTableAgentAdapter.from_env(
        actor_user_id=actor_user_id,
        table_id=table_id,
        workspace_id=workspace_id,
        conversation_id=conversation_id,
        request_id=request_id,
        allow_apply_tool=False,
    )
    result = adapter.invoke(
        user_input=_augment_user_input(
            table_id=table_id,
            workspace_id=workspace_id,
            conversation_id=conversation_id,
            user_input=user_input,
        ),
        chat_history=_normalize_chat_history(chat_history),
        **({"on_event": on_event} if on_event else {}),
    )

    steps = result.get("intermediateSteps", [])
    preview_step = next(
        (
            step
            for step in reversed(steps)
            if step.get("tool") in {"preview_table_change", "propose_sheet_changes"}
            and isinstance(step.get("observation"), dict)
            and (step.get("observation") or {}).get("ok") is True
            and isinstance(((step.get("observation") or {}).get("data") or {}).get("preview"), dict)
        ),
        None,
    )
    apply_step = next(
        (
            step
            for step in reversed(steps)
            if step.get("tool") == "apply_table_change"
        ),
        None,
    )
    selected_step = preview_step or apply_step
    transaction = None
    transaction_table_id = None

    preview = None
    if preview_step:
        observation = preview_step.get("observation") or {}
        if isinstance(observation, dict):
            data = observation.get("data") or {}
            if isinstance(data, dict):
                transaction_table_id = data.get("tableId")
                preview = data.get("preview")
                if isinstance(preview, dict):
                    transaction = preview.get("transaction")
    if transaction is None and apply_step:
        observation = apply_step.get("observation") or {}
        if isinstance(observation, dict):
            data = observation.get("data") or {}
            if isinstance(data, dict):
                transaction_table_id = transaction_table_id or data.get("tableId")
                transaction = (
                    ((data.get("appliedTx") or {}).get("original_tx"))
                    if isinstance(data.get("appliedTx"), dict)
                    else None
                )
    if transaction is None and selected_step:
        transaction = selected_step.get("toolInput")

    return {
        **result,
        "tableId": table_id,
        "workspaceId": workspace_id,
        "conversationId": conversation_id,
        "transactionTableId": transaction_table_id or table_id,
        "events": _extract_events(steps),
        "transaction": transaction,
        "preview": preview,
    }
