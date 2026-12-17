from __future__ import annotations

from copy import deepcopy
from typing import Any

from langchain_core.language_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage

from app.agent_tools import TableSkillAgentRunner
from app.services.debug_state_service_v2 import reset_agent_trace_store_v2
from app.services.preview_store_v2 import (
    InMemoryPreviewStoreV2,
    get_preview_store_v2,
    reset_preview_store_v2,
)
from app.services.table_command_service_v2 import (
    bootstrap_table_v2,
    execute_table_transaction_v2,
    get_table_v2,
    get_table_store_v2,
    reset_table_store_v2,
)
from app.services.workspace_service_v2 import (
    InMemoryWorkspaceRegistryStoreV2,
    ensure_workspace_context_v2,
    get_workspace_store_v2,
    reset_workspace_store_v2,
)
from app.table_engine_v2 import InMemoryTableStoreV2


class ToolCallingFakeChatModel(FakeMessagesListChatModel):
    def bind_tools(self, tools, **kwargs):  # noqa: ARG002
        return self


class InjectedRateLimitError(RuntimeError):
    status_code = 429


class FaultInjectingFakeChatModel(ToolCallingFakeChatModel):
    injected_fault_type: str = ""

    def _generate(self, *args, **kwargs):
        if self.injected_fault_type == "model_timeout":
            raise TimeoutError("Injected model timeout.")
        if self.injected_fault_type == "model_rate_limit":
            raise InjectedRateLimitError("Injected model rate limit.")
        return super()._generate(*args, **kwargs)


def _case_faults(case: dict[str, Any]) -> list[dict[str, Any]]:
    raw_faults = case.get("faults") or []
    if not isinstance(raw_faults, list):
        raise ValueError("faults must be a list")
    faults: list[dict[str, Any]] = []
    for index, fault in enumerate(raw_faults):
        if not isinstance(fault, dict):
            raise ValueError(f"faults[{index}] must be an object")
        fault_type = str(fault.get("type") or "").strip()
        if fault_type not in {
            "model_timeout",
            "model_rate_limit",
            "tool_error",
            "response_lost_after_apply",
            "persistence_error_on_apply",
        }:
            raise ValueError(
                f"faults[{index}].type is unsupported: {fault_type or '<empty>'}"
            )
        faults.append(fault)
    return faults


def _build_fake_llm(case: dict[str, Any]) -> ToolCallingFakeChatModel:
    tool_calls = []
    for index, tool_call in enumerate((case.get("llm") or {}).get("toolCalls", []), start=1):
        tool_calls.append(
            {
                "name": tool_call["name"],
                "args": tool_call.get("args", {}),
                "id": tool_call.get("id") or f"call_{index}",
                "type": "tool_call",
            }
        )

    final_reply = (case.get("llm") or {}).get("finalReply", "")
    responses = (
        [
            AIMessage(content="", tool_calls=tool_calls),
            AIMessage(content=final_reply),
        ]
        if tool_calls
        else [AIMessage(content=final_reply)]
    )
    model_fault = next(
        (
            fault
            for fault in _case_faults(case)
            if fault.get("type") in {"model_timeout", "model_rate_limit"}
        ),
        None,
    )
    if model_fault:
        return FaultInjectingFakeChatModel(
            responses=responses,
            injected_fault_type=str(model_fault.get("type")),
        )
    return ToolCallingFakeChatModel(responses=responses)


def _run_between_turn_actions(
    case: dict[str, Any],
    *,
    after_turn: int,
    turn_results: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    records: list[dict[str, Any]] = []
    assertions: list[dict[str, Any]] = []
    for action_index, raw_action in enumerate(case.get("betweenTurns") or []):
        if not isinstance(raw_action, dict):
            raise ValueError(f"betweenTurns[{action_index}] must be an object")
        configured_after_turn = raw_action.get("afterTurn")
        if not isinstance(configured_after_turn, int) or isinstance(configured_after_turn, bool):
            raise ValueError(f"betweenTurns[{action_index}].afterTurn must be an integer")
        if configured_after_turn != after_turn:
            continue

        action_type = str(raw_action.get("action") or "").strip()
        supported_actions = {
            "transaction",
            "set_access_control",
            "delete_table",
            "set_active_table",
            "expire_preview",
            "discard_preview",
        }
        if action_type not in supported_actions:
            raise ValueError(
                f"betweenTurns[{action_index}].action is unsupported: {action_type or '<empty>'}"
            )
        actor_user_id = str(raw_action.get("actorUserId") or case.get("actorUserId") or "").strip()
        if not actor_user_id:
            raise ValueError(f"betweenTurns[{action_index}].actorUserId is required")

        table_id = str(raw_action.get("tableId") or "").strip()
        record: dict[str, Any] = {
            "actionIndex": action_index,
            "afterTurn": after_turn,
            "action": action_type,
            "actorUserId": actor_user_id,
        }
        if table_id:
            record["tableId"] = table_id

        if action_type == "transaction":
            if not table_id:
                raise ValueError(f"betweenTurns[{action_index}].tableId is required")
            result = execute_table_transaction_v2(
                table_id=table_id,
                ops=list(raw_action.get("ops") or []),
                actor_user_id=actor_user_id,
                tx_id=raw_action.get("txId"),
                base_version=raw_action.get("baseVersion"),
                read_set=list(raw_action.get("readSet") or []),
                meta={
                    "source": "agent_testcase_between_turns",
                    **(raw_action.get("meta") or {}),
                },
            )
            record.update(
                {
                    "ok": result.ok,
                    "type": result.type,
                    "currentVersion": result.current_version,
                    "error": result.error,
                }
            )
        elif action_type == "set_access_control":
            if not table_id:
                raise ValueError(f"betweenTurns[{action_index}].tableId is required")
            table_store = get_table_store_v2()
            if not isinstance(table_store, InMemoryTableStoreV2):
                raise ValueError("set_access_control requires the Runner in-memory table store")
            state = table_store._store.get(table_id)
            if state is None:
                record.update({"ok": False, "type": "not_found"})
            else:
                access_control = raw_action.get("accessControl") or {}
                acl = {
                    "viewers": list(access_control.get("viewers") or []),
                    "editors": list(access_control.get("editors") or []),
                    "publicRead": bool(access_control.get("publicRead", False)),
                }
                state.setdefault("source", {})["acl"] = acl
                record.update({"ok": True, "type": "access_control_updated", "acl": acl})
        elif action_type == "delete_table":
            if not table_id:
                raise ValueError(f"betweenTurns[{action_index}].tableId is required")
            table_store = get_table_store_v2()
            if not isinstance(table_store, InMemoryTableStoreV2):
                raise ValueError("delete_table requires the Runner in-memory table store")
            existed = table_store._store.pop(table_id, None) is not None
            record.update({"ok": existed, "type": "table_deleted" if existed else "not_found"})
        elif action_type == "set_active_table":
            conversation_id = str(
                raw_action.get("conversationId") or case.get("conversationId") or ""
            ).strip()
            if not conversation_id:
                raise ValueError(f"betweenTurns[{action_index}].conversationId is required")
            context = ensure_workspace_context_v2(
                actor_user_id=actor_user_id,
                workspace_id=raw_action.get("workspaceId") or case.get("workspaceId"),
                conversation_id=conversation_id,
            )
            workspace_store = get_workspace_store_v2()
            active_table_id = raw_action.get("activeTableId")
            if isinstance(workspace_store, InMemoryWorkspaceRegistryStoreV2):
                workspace_store.conversations[conversation_id]["activeTableId"] = active_table_id
                record.update(
                    {
                        "ok": True,
                        "type": "active_table_updated",
                        "conversationId": conversation_id,
                        "activeTableId": active_table_id,
                    }
                )
            else:
                updated = workspace_store.update_active_table(
                    conversation_id=context["conversationId"],
                    active_table_id=active_table_id,
                )
                record.update({"ok": updated is not None, "type": "active_table_updated"})
        else:
            source_turn = raw_action.get("sourceTurn", after_turn)
            if (
                not isinstance(source_turn, int)
                or isinstance(source_turn, bool)
                or source_turn < 0
                or source_turn >= len(turn_results)
            ):
                raise ValueError(
                    f"betweenTurns[{action_index}].sourceTurn must reference an executed turn"
                )
            preview_id = turn_results[source_turn].get("previewId")
            preview_store = get_preview_store_v2()
            if not preview_id or not isinstance(preview_store, InMemoryPreviewStoreV2):
                record.update({"ok": False, "type": "preview_not_found"})
            else:
                preview_record = preview_store._records.get(preview_id)
                if preview_record is None:
                    record.update({"ok": False, "type": "preview_not_found"})
                elif action_type == "expire_preview":
                    preview_record["expiresAt"] = 0
                    record.update(
                        {
                            "ok": True,
                            "type": "preview_expired",
                            "previewId": preview_id,
                        }
                    )
                else:
                    preview_store._records.pop(preview_id, None)
                    record.update(
                        {
                            "ok": True,
                            "type": "preview_discarded",
                            "previewId": preview_id,
                        }
                    )

        records.append(record)
        expected_ok = raw_action.get("expectedOk", True)
        assertions.append(
            {
                "name": f"betweenTurns[{action_index}].ok",
                "stage": "apply_storage",
                "passed": record.get("ok") is expected_ok,
                "actual": record.get("ok"),
                "expected": expected_ok,
                "afterTurn": after_turn,
            }
        )
    return records, assertions


def _run_multi_turn_testcase_v2(
    case: dict[str, Any],
    *,
    reset_state: bool,
) -> dict[str, Any]:
    raw_turns = case.get("turns")
    if not isinstance(raw_turns, list) or not raw_turns:
        raise ValueError("turns must be a non-empty list")

    chat_histories: dict[str, list[BaseMessage]] = {}
    turn_results: list[dict[str, Any]] = []
    combined_assertions: list[dict[str, Any]] = []
    base_case = {
        key: value
        for key, value in case.items()
        if key not in {"turns", "betweenTurns", "userInput", "llm", "execution", "expected"}
    }

    for index, raw_turn in enumerate(raw_turns):
        if not isinstance(raw_turn, dict):
            raise ValueError(f"turns[{index}] must be an object")
        user_input = str(raw_turn.get("userInput") or "").strip()
        if not user_input:
            raise ValueError(f"turns[{index}].userInput is required")

        turn_case = {
            **base_case,
            "id": f"{case.get('id') or 'agent_case'}.turn_{index + 1}",
            "name": (
                raw_turn.get("name")
                or f"{case.get('name') or case.get('id') or 'Agent case'} / turn {index + 1}"
            ),
            "userInput": user_input,
            "llm": raw_turn.get("llm") or {},
            "execution": raw_turn.get("execution") or {},
            "faults": raw_turn.get("faults", base_case.get("faults") or []),
            "expected": raw_turn.get("expected") or {},
        }
        for override_key in (
            "actorUserId",
            "workspaceId",
            "conversationId",
            "requestId",
        ):
            if override_key in raw_turn:
                turn_case[override_key] = raw_turn.get(override_key)
        if index > 0:
            turn_case.pop("seed", None)
            turn_case.pop("deterministicTableIds", None)

        execution = turn_case["execution"]
        apply_preview_input = None
        if "applyPreviewFromTurn" in execution:
            source_turn = execution.get("applyPreviewFromTurn")
            if (
                not isinstance(source_turn, int)
                or isinstance(source_turn, bool)
                or source_turn < 0
                or source_turn >= index
            ):
                raise ValueError(
                    f"turns[{index}].execution.applyPreviewFromTurn must reference a prior turn"
                )
            apply_preview_input = turn_results[source_turn].get("previewToolInput")
            if not isinstance(apply_preview_input, dict) or not apply_preview_input:
                raise ValueError(
                    f"turns[{index}] references turn {source_turn}, which has no preview tool input"
                )
            apply_preview_input = deepcopy(apply_preview_input)
            source_preview_id = turn_results[source_turn].get("previewId")
            if source_preview_id:
                apply_preview_input["preview_id"] = source_preview_id

        history_key = str(
            turn_case.get("conversationId")
            or f"__default__:{turn_case.get('actorUserId') or ''}"
        )
        chat_history = chat_histories.setdefault(history_key, [])
        turn_result = run_agent_testcase_v2(
            turn_case,
            reset_state=reset_state if index == 0 else False,
            chat_history=chat_history,
            apply_preview_input=apply_preview_input,
            _single_turn=True,
        )
        turn_result["turnIndex"] = index
        turn_result["userInput"] = user_input
        turn_results.append(turn_result)
        for assertion in turn_result.get("assertions") or []:
            combined_assertions.append(
                {
                    **assertion,
                    "name": f"turns[{index}].{assertion['name']}",
                    "turnIndex": index,
                }
            )

        chat_history.extend(
            [
                HumanMessage(content=user_input),
                AIMessage(content=str((turn_result.get("result") or {}).get("reply") or "")),
            ]
        )
        action_records, action_assertions = _run_between_turn_actions(
            case,
            after_turn=index,
            turn_results=turn_results,
        )
        if action_records:
            turn_result["betweenTurnActions"] = action_records
        combined_assertions.extend(action_assertions)

        raw_clock_advances = case.get("advanceClockSeconds")
        if isinstance(raw_clock_advances, (int, float)) and not isinstance(
            raw_clock_advances,
            bool,
        ):
            clock_seconds = float(raw_clock_advances) if index == 0 else 0.0
        elif isinstance(raw_clock_advances, list):
            clock_seconds = 0.0
            for clock_index, clock_item in enumerate(raw_clock_advances):
                if not isinstance(clock_item, dict):
                    raise ValueError(
                        f"advanceClockSeconds[{clock_index}] must be an object"
                    )
                if clock_item.get("afterTurn") == index:
                    try:
                        clock_seconds += float(clock_item.get("seconds"))
                    except (TypeError, ValueError) as exc:
                        raise ValueError(
                            f"advanceClockSeconds[{clock_index}].seconds must be numeric"
                        ) from exc
        elif raw_clock_advances is None:
            clock_seconds = 0.0
        else:
            raise ValueError(
                "advanceClockSeconds must be a number or a list of "
                "{afterTurn, seconds} objects"
            )
        if clock_seconds < 0:
            raise ValueError("advanceClockSeconds cannot be negative")
        if clock_seconds:
            preview_store = get_preview_store_v2()
            if not isinstance(preview_store, InMemoryPreviewStoreV2):
                raise ValueError("advanceClockSeconds requires an in-memory preview store")
            for preview_record in preview_store._records.values():
                preview_record["createdAt"] = (
                    float(preview_record.get("createdAt") or 0) - clock_seconds
                )
                preview_record["expiresAt"] = (
                    float(preview_record.get("expiresAt") or 0) - clock_seconds
                )
            turn_result["clockAdvancedSeconds"] = clock_seconds

        restart_after = case.get("restartBetweenTurns")
        should_restart = restart_after is True or (
            isinstance(restart_after, list) and index in restart_after
        )
        if should_restart and index < len(raw_turns) - 1:
            current_table_store = get_table_store_v2()
            current_workspace_store = get_workspace_store_v2()
            if not isinstance(current_table_store, InMemoryTableStoreV2) or not isinstance(
                current_workspace_store,
                InMemoryWorkspaceRegistryStoreV2,
            ):
                raise ValueError("restartBetweenTurns requires in-memory Runner stores")
            restarted_table_store = InMemoryTableStoreV2()
            restarted_table_store._store = deepcopy(current_table_store._store)
            restarted_workspace_store = InMemoryWorkspaceRegistryStoreV2()
            restarted_workspace_store.workspaces = deepcopy(
                current_workspace_store.workspaces
            )
            restarted_workspace_store.conversations = deepcopy(
                current_workspace_store.conversations
            )
            reset_table_store_v2(restarted_table_store)
            reset_workspace_store_v2(restarted_workspace_store)
            reset_preview_store_v2()
            turn_result["restartAfterTurn"] = True

    passed = all(item["passed"] for item in combined_assertions)
    last_result = turn_results[-1]
    return {
        **last_result,
        "ok": passed,
        "type": "debug_multiturn_testcase_result",
        "caseId": case.get("id"),
        "caseName": case.get("name"),
        "turnCount": len(turn_results),
        "turns": turn_results,
        "assertions": combined_assertions,
        "failureAttribution": _build_failure_attribution(combined_assertions),
    }


def _assert_equal(
    assertions: list[dict[str, Any]],
    *,
    name: str,
    actual: Any,
    expected: Any,
    stage: str = "runner",
) -> None:
    passed = actual == expected
    assertions.append(
        {
            "name": name,
            "stage": stage,
            "passed": passed,
            "actual": actual,
            "expected": expected,
        }
    )


def _assert_tool_calls(
    assertions: list[dict[str, Any]],
    *,
    steps: list[dict[str, Any]],
    expected_tool_calls: list[dict[str, Any]],
) -> None:
    for index, expected_call in enumerate(expected_tool_calls):
        step = steps[index] if index < len(steps) else {}
        _assert_equal(
            assertions,
            name=f"toolCalls[{index}].name",
            actual=step.get("tool"),
            expected=expected_call.get("name"),
            stage="agent",
        )
        if "args" in expected_call:
            _assert_equal(
                assertions,
                name=f"toolCalls[{index}].args",
                actual=step.get("toolInput"),
                expected=expected_call.get("args"),
                stage="agent",
            )


def _assert_final_table(
    assertions: list[dict[str, Any]],
    *,
    table: dict[str, Any] | None,
    expected: dict[str, Any],
) -> None:
    table = table or {}
    rows = table.get("rows") or []
    columns = table.get("columns") or []
    if "version" in expected:
        _assert_equal(
            assertions,
            name="finalTable.version",
            actual=table.get("version"),
            expected=expected.get("version"),
            stage="apply_storage",
        )
    if "rowCount" in expected:
        _assert_equal(
            assertions,
            name="finalTable.rowCount",
            actual=len(rows),
            expected=expected.get("rowCount"),
            stage="apply_storage",
        )
    if "columnCount" in expected:
        _assert_equal(
            assertions,
            name="finalTable.columnCount",
            actual=len(columns),
            expected=expected.get("columnCount"),
            stage="apply_storage",
        )
    if "columnKeys" in expected:
        column_by_id = {
            column.get("id"): column
            for column in columns
            if isinstance(column, dict)
        }
        actual_column_keys = [
            (column_by_id.get(column_id) or {}).get("key")
            for column_id in (table.get("columnOrder") or [])
        ]
        _assert_equal(
            assertions,
            name="finalTable.columnKeys",
            actual=actual_column_keys,
            expected=expected.get("columnKeys"),
            stage="apply_storage",
        )
    if "rowOrder" in expected:
        _assert_equal(
            assertions,
            name="finalTable.rowOrder",
            actual=[row.get("id") for row in rows],
            expected=expected.get("rowOrder"),
            stage="apply_storage",
        )
    for index, expected_row in enumerate(expected.get("rows") or []):
        row_id = expected_row.get("id")
        row_index = expected_row.get("index")
        if row_id is not None:
            actual_row = next((row for row in rows if row.get("id") == row_id), None)
            row_label = row_id
        elif isinstance(row_index, int) and 0 <= row_index < len(rows):
            actual_row = rows[row_index]
            row_label = str(row_index)
        else:
            actual_row = None
            row_label = str(row_index if row_index is not None else index)
        _assert_equal(
            assertions,
            name=f"finalTable.rows[{row_label}].exists",
            actual=actual_row is not None,
            expected=True,
            stage="apply_storage",
        )
        for key, value in (expected_row.get("cells") or {}).items():
            _assert_equal(
                assertions,
                name=f"finalTable.rows[{row_label}].cells.{key}",
                actual=((actual_row or {}).get("cells") or {}).get(key),
                expected=value,
                stage="apply_storage",
            )


def _build_failure_attribution(assertions: list[dict[str, Any]]) -> dict[str, Any]:
    failed = [assertion for assertion in assertions if not assertion["passed"]]
    if not failed:
        return {
            "status": "passed",
            "primaryStage": None,
            "failedStages": [],
            "failedAssertions": [],
        }
    stage_order = {
        "agent": 0,
        "model_runtime": 1,
        "tool_execution": 2,
        "preview_engine": 3,
        "transport": 4,
        "persistence": 5,
        "apply_storage": 6,
        "workspace_state": 7,
        "runner": 8,
    }
    failed_stages = sorted(
        {assertion["stage"] for assertion in failed},
        key=lambda stage: stage_order.get(stage, 99),
    )
    return {
        "status": "failed",
        "primaryStage": failed_stages[0],
        "failedStages": failed_stages,
        "failedAssertions": [assertion["name"] for assertion in failed],
    }


def _build_seed_table(seed: dict[str, Any]) -> dict[str, Any]:
    columns = []
    column_order = []
    for index, raw_column in enumerate(seed.get("columns") or [], start=1):
        column_id = raw_column.get("id") or f"col_{index:03d}"
        columns.append(
            {
                "id": column_id,
                "key": raw_column["key"],
                "title": raw_column.get("title") or raw_column["key"],
                "type": raw_column.get("type") or "text",
                **(
                    {"format": raw_column.get("format")}
                    if raw_column.get("format") is not None
                    else {}
                ),
            }
        )
        column_order.append(column_id)
    rows = []
    for index, raw_row in enumerate(seed.get("rows") or [], start=1):
        rows.append(
            {
                "id": raw_row.get("id") or f"row_{index:03d}",
                "cells": raw_row.get("cells") or {},
            }
        )
    return {
        "meta": {
            "version": "tablespec.v2",
            "name": seed["name"],
            "description": seed.get("description") or "",
            "locale": "en-US",
        },
        "columns": columns,
        "columnOrder": column_order,
        "rows": rows,
        "summaries": [],
        "version": 1,
    }


def _seed_case_state(case: dict[str, Any]) -> None:
    actor_user_id = case["actorUserId"]
    workspace_id = case.get("workspaceId")
    for table_seed in (case.get("seed") or {}).get("tables", []):
        bootstrap_table_v2(
            table=_build_seed_table(table_seed),
            table_id=table_seed.get("tableId"),
            owner_user_id=table_seed.get("ownerUserId") or actor_user_id,
            workspace_id=table_seed.get("workspaceId") or workspace_id,
            access_control=table_seed.get("accessControl"),
        )


def run_agent_testcase_v2(
    case: dict[str, Any],
    *,
    reset_state: bool = True,
    chat_history: list[BaseMessage] | None = None,
    apply_preview_input: dict[str, Any] | None = None,
    _single_turn: bool = False,
) -> dict[str, Any]:
    if not _single_turn and "turns" in case:
        return _run_multi_turn_testcase_v2(case, reset_state=reset_state)

    if reset_state:
        reset_table_store_v2(InMemoryTableStoreV2())
        reset_workspace_store_v2(InMemoryWorkspaceRegistryStoreV2())
        reset_preview_store_v2()
        reset_agent_trace_store_v2()

    deterministic_ids = list(case.get("deterministicTableIds") or [])
    if deterministic_ids:
        table_store = get_table_store_v2()

        def gen_test_table_id() -> str:
            if not deterministic_ids:
                return InMemoryTableStoreV2().gen_table_id()
            return deterministic_ids.pop(0)

        table_store.gen_table_id = gen_test_table_id

    _seed_case_state(case)

    actor_user_id = case["actorUserId"]
    workspace_id = case.get("workspaceId")
    conversation_id = case.get("conversationId")
    if workspace_id or conversation_id:
        ensure_workspace_context_v2(
            actor_user_id=actor_user_id,
            workspace_id=workspace_id,
            conversation_id=conversation_id,
        )
    execution = case.get("execution") or {}
    runner = TableSkillAgentRunner(
        llm=_build_fake_llm(case),
        actor_user_id=actor_user_id,
        workspace_id=workspace_id,
        conversation_id=conversation_id,
        request_id=case.get("requestId"),
        allow_apply_tool=bool(execution.get("allowApplyTool", False)),
    )
    faults = _case_faults(case)
    for fault in faults:
        if fault.get("type") != "tool_error":
            continue
        tool_name = str(fault.get("toolName") or "").strip()
        matching_tool = next((tool for tool in runner.tools if tool.name == tool_name), None)
        if matching_tool is None:
            raise ValueError(f"Injected tool_error references unknown tool: {tool_name}")
        error_type = str(fault.get("errorType") or "injected_tool_error")
        error_message = str(fault.get("message") or "Injected tool failure.")

        def injected_tool_error(
            *,
            _error_type: str = error_type,
            _error_message: str = error_message,
            **kwargs,
        ) -> dict[str, Any]:
            return {
                "ok": False,
                "error": {
                    "type": _error_type,
                    "message": _error_message,
                    "detail": {"injected": True, "input": kwargs},
                },
            }

        matching_tool.func = injected_tool_error

    try:
        result = runner.invoke(
            user_input=case["userInput"],
            chat_history=chat_history,
        )
    except Exception as exc:
        model_fault = next(
            (
                fault
                for fault in faults
                if fault.get("type") in {"model_timeout", "model_rate_limit"}
            ),
            None,
        )
        if model_fault is None:
            raise
        result = {
            "ok": False,
            "reply": "",
            "intermediateSteps": [],
            "raw": None,
            "error": {
                "type": str(model_fault.get("type")),
                "message": str(exc),
            },
        }
    expected = case.get("expected") or {}
    assertions: list[dict[str, Any]] = []
    steps = result.get("intermediateSteps") or []
    first_step = steps[0] if steps else {}
    event_step = next(
        (
            step
            for step in steps
            if isinstance((step.get("observation") or {}).get("event"), dict)
        ),
        first_step,
    )
    observation = event_step.get("observation") or {}
    event = observation.get("event") or {}
    preview_step = next(
        (
            step
            for step in steps
            if step.get("tool") == "preview_table_change"
            and isinstance(step.get("observation"), dict)
        ),
        None,
    )
    preview_observation = (preview_step or {}).get("observation") or {}
    preview_data = preview_observation.get("data") or {}
    preview = preview_data.get("preview") or {}
    preview_tool_input = (preview_step or {}).get("toolInput") or {}
    table_id = (
        event.get("tableId")
        or expected.get("tableId")
        or preview_data.get("tableId")
        or preview_tool_input.get("table_id")
        or (apply_preview_input or {}).get("table_id")
    )
    apply_result = None
    apply_storage_result = None
    should_apply_preview = execution.get("applyPreview") or "applyPreviewFromTurn" in execution
    selected_preview_input = deepcopy(apply_preview_input or preview_tool_input)
    if (
        apply_preview_input is None
        and preview_data.get("previewId")
        and isinstance(selected_preview_input, dict)
    ):
        selected_preview_input["preview_id"] = preview_data.get("previewId")
    if should_apply_preview:
        if not selected_preview_input:
            apply_result = {
                "ok": False,
                "error": {
                    "type": "missing_preview",
                    "message": "Cannot apply because the Agent produced no preview_table_change step.",
                },
            }
        elif apply_preview_input is None and preview_observation.get("ok") is not True:
            apply_result = {
                "ok": False,
                "error": {
                    "type": "preview_failed",
                    "message": "Cannot apply because preview_table_change failed.",
                },
            }
        elif any(
            fault.get("type") == "persistence_error_on_apply"
            for fault in faults
        ):
            apply_result = {
                "ok": False,
                "error": {
                    "type": "persistence_error",
                    "message": "Injected persistence failure before commit.",
                },
            }
        else:
            apply_result = runner.adapter.apply_table_change(**selected_preview_input)
            apply_storage_result = apply_result
            response_lost = execution.get("responseLostAfterApply") or any(
                fault.get("type") == "response_lost_after_apply"
                for fault in faults
            )
            if response_lost and apply_result.get("ok") is True:
                apply_result = {
                    "ok": False,
                    "error": {
                        "type": "response_lost",
                        "message": "The apply response was lost after storage committed.",
                    },
                }
    table_result = get_table_v2(table_id, actor_user_id=actor_user_id) if table_id else None
    table = table_result.table if table_result and table_result.ok else None
    conversation = (
        get_workspace_store_v2().get_conversation(conversation_id)
        if conversation_id
        else None
    )

    _assert_equal(
        assertions,
        name="result.ok",
        actual=result.get("ok"),
        expected=expected.get("resultOk", True),
        stage=(
            "model_runtime"
            if (result.get("error") or {}).get("type")
            in {"model_timeout", "model_rate_limit"}
            else "agent"
        ),
    )
    if expected.get("resultErrorType") is not None:
        _assert_equal(
            assertions,
            name="result.errorType",
            actual=(result.get("error") or {}).get("type"),
            expected=expected.get("resultErrorType"),
            stage="model_runtime",
        )
    if expected.get("replyContains") is not None:
        expected_fragments = expected.get("replyContains")
        if isinstance(expected_fragments, str):
            expected_fragments = [expected_fragments]
        for index, fragment in enumerate(expected_fragments or []):
            reply = str(result.get("reply") or "")
            assertions.append(
                {
                    "name": f"replyContains[{index}]",
                    "stage": "agent",
                    "passed": str(fragment) in reply,
                    "actual": reply,
                    "expected": fragment,
                }
            )
    if expected.get("chatHistoryMessageCount") is not None:
        _assert_equal(
            assertions,
            name="chatHistoryMessageCount",
            actual=len(chat_history or []),
            expected=expected.get("chatHistoryMessageCount"),
            stage="agent",
        )
    if expected.get("tools") is not None:
        _assert_equal(
            assertions,
            name="tools",
            actual=[step.get("tool") for step in steps],
            expected=expected.get("tools"),
            stage="agent",
        )
    if expected.get("toolCalls") is not None:
        _assert_tool_calls(
            assertions,
            steps=steps,
            expected_tool_calls=expected.get("toolCalls") or [],
        )
    if expected.get("observations") is not None:
        for index, expected_observation in enumerate(expected.get("observations") or []):
            step_index = int(expected_observation.get("stepIndex", index))
            step = steps[step_index] if step_index < len(steps) else {}
            actual_observation = step.get("observation") or {}
            if expected_observation.get("tool") is not None:
                _assert_equal(
                    assertions,
                    name=f"observations[{index}].tool",
                    actual=step.get("tool"),
                    expected=expected_observation.get("tool"),
                    stage="agent",
                )
            if expected_observation.get("ok") is not None:
                _assert_equal(
                    assertions,
                    name=f"observations[{index}].ok",
                    actual=actual_observation.get("ok"),
                    expected=expected_observation.get("ok"),
                    stage="tool_execution",
                )
            if expected_observation.get("errorType") is not None:
                _assert_equal(
                    assertions,
                    name=f"observations[{index}].errorType",
                    actual=(actual_observation.get("error") or {}).get("type"),
                    expected=expected_observation.get("errorType"),
                    stage="tool_execution",
                )
            if expected_observation.get("tableCount") is not None:
                data = actual_observation.get("data") or {}
                _assert_equal(
                    assertions,
                    name=f"observations[{index}].tableCount",
                    actual=data.get("count"),
                    expected=expected_observation.get("tableCount"),
                    stage="tool_execution",
                )
    if expected.get("firstTool") is not None:
        _assert_equal(
            assertions,
            name="firstTool",
            actual=first_step.get("tool"),
            expected=expected.get("firstTool"),
            stage="agent",
        )
    if expected.get("eventType") is not None:
        _assert_equal(
            assertions,
            name="eventType",
            actual=event.get("type"),
            expected=expected.get("eventType"),
            stage="tool_execution",
        )
    if expected.get("tableName") is not None:
        _assert_equal(
            assertions,
            name="tableName",
            actual=event.get("tableName"),
            expected=expected.get("tableName"),
            stage="tool_execution",
        )
    if expected.get("workspaceId") is not None:
        _assert_equal(
            assertions,
            name="workspaceId",
            actual=event.get("workspaceId"),
            expected=expected.get("workspaceId"),
            stage="workspace_state",
        )
    if expected.get("conversationId") is not None:
        _assert_equal(
            assertions,
            name="conversationId",
            actual=event.get("conversationId"),
            expected=expected.get("conversationId"),
            stage="workspace_state",
        )
    if expected.get("rowCount") is not None:
        _assert_equal(
            assertions,
            name="rowCount",
            actual=len((table or {}).get("rows") or []),
            expected=expected.get("rowCount"),
            stage="apply_storage",
        )
    if expected.get("columnCount") is not None:
        _assert_equal(
            assertions,
            name="columnCount",
            actual=len((table or {}).get("columns") or []),
            expected=expected.get("columnCount"),
            stage="apply_storage",
        )
    if expected.get("persistedRowCount") is not None:
        _assert_equal(
            assertions,
            name="persistedRowCount",
            actual=len((table or {}).get("rows") or []),
            expected=expected.get("persistedRowCount"),
            stage="apply_storage",
        )
    if expected.get("preview") is not None:
        expected_preview = expected.get("preview") or {}
        _assert_equal(
            assertions,
            name="preview.ok",
            actual=preview_observation.get("ok"),
            expected=True,
            stage="preview_engine",
        )
        if expected_preview.get("canApply") is not None:
            _assert_equal(
                assertions,
                name="preview.canApply",
                actual=preview.get("canApply"),
                expected=expected_preview.get("canApply"),
                stage="preview_engine",
            )
        if expected_preview.get("rowCount") is not None:
            _assert_equal(
                assertions,
                name="preview.changeSummary.rowCount",
                actual=(preview.get("changeSummary") or {}).get("rowCount"),
                expected=expected_preview.get("rowCount"),
                stage="preview_engine",
            )
        if expected_preview.get("cellCount") is not None:
            _assert_equal(
                assertions,
                name="preview.changeSummary.cellCount",
                actual=(preview.get("changeSummary") or {}).get("cellCount"),
                expected=expected_preview.get("cellCount"),
                stage="preview_engine",
            )
        if expected_preview.get("riskLevel") is not None:
            _assert_equal(
                assertions,
                name="preview.previewSummary.riskLevel",
                actual=(preview_data.get("previewSummary") or {}).get("riskLevel"),
                expected=expected_preview.get("riskLevel"),
                stage="preview_engine",
            )
    if expected.get("previewIdPresent") is not None:
        _assert_equal(
            assertions,
            name="previewIdPresent",
            actual=bool(preview_data.get("previewId")),
            expected=expected.get("previewIdPresent"),
            stage="preview_engine",
        )
    if expected.get("apply") is not None:
        expected_apply = expected.get("apply") or {}
        apply_error_type = ((apply_result or {}).get("error") or {}).get("type")
        apply_stage = (
            "transport"
            if apply_error_type == "response_lost"
            else "persistence"
            if apply_error_type == "persistence_error"
            else "apply_storage"
        )
        if "ok" in expected_apply:
            _assert_equal(
                assertions,
                name="apply.ok",
                actual=(apply_result or {}).get("ok"),
                expected=expected_apply.get("ok"),
                stage=apply_stage,
            )
        if "errorType" in expected_apply:
            _assert_equal(
                assertions,
                name="apply.errorType",
                actual=((apply_result or {}).get("error") or {}).get("type"),
                expected=expected_apply.get("errorType"),
                stage=apply_stage,
            )
        if "currentVersion" in expected_apply:
            _assert_equal(
                assertions,
                name="apply.currentVersion",
                actual=((apply_result or {}).get("data") or {}).get("currentVersion"),
                expected=expected_apply.get("currentVersion"),
                stage="apply_storage",
            )
    if expected.get("tableExists") is not None:
        _assert_equal(
            assertions,
            name="tableExists",
            actual=table is not None,
            expected=expected.get("tableExists"),
            stage="apply_storage",
        )
    if expected.get("historyCount") is not None:
        state = get_table_store_v2().get_state(table_id) if table_id else None
        _assert_equal(
            assertions,
            name="historyCount",
            actual=len((state or {}).get("history") or []),
            expected=expected.get("historyCount"),
            stage="apply_storage",
        )
    if expected.get("finalTable") is not None:
        _assert_final_table(
            assertions,
            table=table,
            expected=expected.get("finalTable") or {},
        )
    if expected.get("activeConversationTable"):
        _assert_equal(
            assertions,
            name="activeConversationTable",
            actual=(conversation or {}).get("activeTableId"),
            expected=table_id,
            stage="workspace_state",
        )
    if "activeConversationTableId" in expected:
        _assert_equal(
            assertions,
            name="activeConversationTableId",
            actual=(conversation or {}).get("activeTableId"),
            expected=expected.get("activeConversationTableId"),
            stage="workspace_state",
        )

    passed = all(item["passed"] for item in assertions)
    return {
        "ok": passed,
        "type": "debug_testcase_result",
        "caseId": case.get("id"),
        "caseName": case.get("name"),
        "assertions": assertions,
        "failureAttribution": _build_failure_attribution(assertions),
        "result": result,
        "event": event or None,
        "preview": preview or None,
        "previewId": preview_data.get("previewId"),
        "previewToolInput": preview_tool_input or None,
        "applyResult": apply_result,
        "applyStorageResult": apply_storage_result,
        "finalTable": table,
        "tableId": table_id,
        "conversation": conversation,
    }
