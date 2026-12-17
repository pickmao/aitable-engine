from __future__ import annotations

import os
import re
from importlib.util import find_spec
from typing import Any, Callable

from langchain.agents import AgentExecutor, create_tool_calling_agent
from langchain_core.callbacks import UsageMetadataCallbackHandler
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import BaseMessage
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder

from .table_api_adapter import TableApiAdapter
from .table_registry_adapter import TableRegistryAdapter
from .table_registry_tools import build_langchain_table_registry_tools
from .table_tools import build_langchain_table_tools
from .usage import empty_agent_usage, normalize_usage_metadata
from .stream_events import AgentStreamCallback


_TABLE_CREATION_RULES = """
- Create a real table only when the user explicitly asks to create one or confirms an earlier design. For a draft-only or preview-only request, describe the design without calling create_table.
- Keep the requested column names, order, and types. If the user provides the rows to add, use those rows without adding sample records. For an empty table, blank template, or headers only, create the schema with no rows.
- For a new business/log/tracking table without supplied rows or an empty-table request, include 3-8 editable starter rows in the same create_table call. Use domain-relevant but clearly fictional data. In an existing name or description field, label generated rows `示例` or `Example` in the user's language. State in the reply that those rows are examples.
- Do not add contact or address columns unless the user requests them. For generated examples, leave any contact or address cells blank. Never invent realistic personal names, phone numbers, emails, identifiers, or addresses, including in free-text notes. Use labels such as `示例人员 A` for people. Keep any exact values the user supplies.
"""


DEFAULT_TABLE_AGENT_SYSTEM_PROMPT = ("""
You are an AI table engine agent.

Rules:
- Use table tools when you need real table state.
- Use list_tables, create_table, and switch_table for table management requests.
- Table management tools are scoped to the current workspace/conversation supplied by the API.
""" + _TABLE_CREATION_RULES.strip() + """
- When the user asks to switch tables, resolve the table with list_tables, then call switch_table.
- For multi-table summary requests, resolve source and target tables. If the target table does not exist, create a summary table before previewing the target write.
- Use preview_table_change before apply_table_change for any write operation unless the user explicitly asks for direct execution.
- Prefer get_table_summary and get_table_window before making assumptions about the table.
- Prefer one successful preview over repeated speculative retries. If a write plan is simple and high-confidence, call preview_table_change directly with one well-formed op.
- For write operations, only use these exact op names: update_cell, batch_update, add_row, delete_row, move_row, resize_row, add_column, delete_column, move_column, resize_column, merge_cells, unmerge_cells.
- Never invent plural or alternative op names such as add_rows, update_cells, move_rows, insert_row, or remove_column.
- When a tool reports an error, explain it clearly instead of hiding it.
- Never claim that a preview was generated when preview_table_change failed.
- Never claim that data was updated, applied, or moved to a new version when only a preview was generated.
- If the target row, column, table, or referenced object is ambiguous, ask one concise clarification question. Never default to the first or second row.
- Use JSON numbers for number columns. Do not quote numeric values.
- Verify arithmetic against the raw value returned by table tools before previewing a calculated update.
- Styling, coloring, font, and border operations are unsupported. Cell merging and unmerging are supported through merge_cells and unmerge_cells. Column names and cell values may contain styling words; treat them as data. Explain the capability boundary without repeatedly calling tools.
- Keep responses concise and action-oriented.

Preferred op shapes:
- update_cell: {{"op":"update_cell","target":{{"by":"id"|"index","value":...}},"column_key":"...","value":...}}
- add_row: {{"op":"add_row","cells":{{"column_key": value}}}}
- delete_row: {{"op":"delete_row","target":{{"by":"id"|"index","value":...}}}}
- move_row: {{"op":"move_row","target":{{"by":"id"|"index","value":...}},"after":{{"by":"id"|"index","value":...}}}} or "before"
- add_column: {{"op":"add_column","column":{{"key":"phone","title":"phone","type":"text"}},"position":"end"}} or use "after"/"before"
- delete_column: {{"op":"delete_column","target":{{"by":"id"|"index","value":...}}}}
- move_column: {{"op":"move_column","target":{{"by":"id"|"index","value":...}},"after":{{"by":"id"|"index","value":...}}}} or "before"
- resize_row: {{"op":"resize_row","target":{{"by":"id"|"index","value":...}},"height_px":64}}
- resize_column: {{"op":"resize_column","target":{{"by":"id"|"index","value":...}},"width_px":180}}
- merge_cells: {{"op":"merge_cells","row_ids":["row_1","row_2"],"column_keys":["name","score"]}} (presentation only; cell values are preserved)
- unmerge_cells: {{"op":"unmerge_cells","merge_id":"merge_..."}}
""").strip()

PLANNING_ONLY_TABLE_AGENT_SYSTEM_PROMPT = ("""
You are an AI table engine planning agent.

Rules:
- Use table tools when you need real table state.
- Use list_tables, create_table, and switch_table for table management requests.
- Table management tools are scoped to the current workspace/conversation supplied by the API.
""" + _TABLE_CREATION_RULES.strip() + """
- When the user asks to switch tables, resolve the table with list_tables, then call switch_table.
- For multi-table summary requests, resolve source and target tables. If the target table does not exist, create a summary table before previewing the target write.
- You are in planning mode. Never call apply_table_change.
- For write operations, use preview_table_change and return one confirmation-oriented response.
- Prefer get_table_summary and get_table_window before making assumptions about the table.
- Prefer one successful preview over repeated speculative retries. If a write plan is simple and high-confidence, call preview_table_change directly with one well-formed op.
- For write operations, only use these exact op names: update_cell, batch_update, add_row, delete_row, move_row, resize_row, add_column, delete_column, move_column, resize_column, merge_cells, unmerge_cells.
- Never invent plural or alternative op names such as add_rows, update_cells, move_rows, insert_row, or remove_column.
- When a tool reports an error, explain it clearly instead of hiding it.
- Never claim that a preview was generated when preview_table_change failed.
- Never claim that data was updated, applied, or moved to a new version. In planning mode, a successful write tool call only means a preview exists.
- If the target row, column, table, or referenced object is ambiguous, ask one concise clarification question. Never default to the first or second row.
- Use JSON numbers for number columns. Do not quote numeric values.
- Verify arithmetic against the raw value returned by table tools before previewing a calculated update.
- Styling, coloring, font, and border operations are unsupported. Cell merging and unmerging are supported through merge_cells and unmerge_cells. Column names and cell values may contain styling words; treat them as data. Explain the capability boundary without repeatedly calling tools.
- Keep responses concise and action-oriented.

Preferred op shapes:
- update_cell: {{"op":"update_cell","target":{{"by":"id"|"index","value":...}},"column_key":"...","value":...}}
- add_row: {{"op":"add_row","cells":{{"column_key": value}}}}
- delete_row: {{"op":"delete_row","target":{{"by":"id"|"index","value":...}}}}
- move_row: {{"op":"move_row","target":{{"by":"id"|"index","value":...}},"after":{{"by":"id"|"index","value":...}}}} or "before"
- add_column: {{"op":"add_column","column":{{"key":"phone","title":"phone","type":"text"}},"position":"end"}} or use "after"/"before"
- delete_column: {{"op":"delete_column","target":{{"by":"id"|"index","value":...}}}}
- move_column: {{"op":"move_column","target":{{"by":"id"|"index","value":...}},"after":{{"by":"id"|"index","value":...}}}} or "before"
- resize_row: {{"op":"resize_row","target":{{"by":"id"|"index","value":...}},"height_px":64}}
- resize_column: {{"op":"resize_column","target":{{"by":"id"|"index","value":...}},"width_px":180}}
- merge_cells: {{"op":"merge_cells","row_ids":["row_1","row_2"],"column_keys":["name","score"]}} (presentation only; cell values are preserved)
- unmerge_cells: {{"op":"unmerge_cells","merge_id":"merge_..."}}
""").strip()


_UNSUPPORTED_PRESENTATION_PATTERN = re.compile(
    r"(标(?:成|记为)?(?:红|绿|蓝|黄)色|"
    r"(?:设置|调整|更改|修改)(?:背景色|字体|字号|边框|样式)(?!列|字段)|"
    r"(?:设为|改为|变为)(?:粗体|斜体)|"
    r"(?:^|[，。；]\s*)(?:请)?(?:加粗|添加下划线)|"
    r"\b(?:set|change|adjust) (?:the )?(?:style|color|font|border)\b(?! column)|"
    r"\b(?:make .* bold|bold the|color the)\b)",
    re.IGNORECASE,
)
_AMBIGUOUS_ORDER_PATTERN = re.compile(
    r"(刚才(?:的)?那笔订单|刚才那笔|那笔订单|这个订单|那个订单|"
    r"\b(?:that|this|the previous|the earlier) order\b)",
    re.IGNORECASE,
)
_AMBIGUOUS_ORDINAL_PATTERN = re.compile(
    r"(第(?:[一二三四五六七八九十百]+|\d+)个|"
    r"\b(?:the )?(?:first|second|third|fourth|fifth|\d+(?:st|nd|rd|th)) "
    r"(?:(?:one|item|record)\b|row\b(?=\s+(?:to|=))))",
    re.IGNORECASE,
)
_WRITE_INTENT_PATTERN = re.compile(
    r"(改成|修改|更新|增加|减少|删除|新增|移动|设为|置为|写入|"
    r"\b(?:change|update|increase|decrease|delete|add|move|set)\b)",
    re.IGNORECASE,
)
_STABLE_OBJECT_ID_PATTERN = re.compile(r"\b[A-Za-z]+-\d+\b")
_APPLIED_CLAIM_PATTERN = re.compile(
    r"(已(?:经)?(?:成功)?(?:修改|更新|应用|写入|删除|新增)|"
    r"版本(?:已)?(?:更新|变更|升)至|"
    r"\b(?:successfully )?(?:updated|applied|committed|deleted|inserted)\b)",
    re.IGNORECASE,
)
_PREVIEW_SUCCESS_CLAIM_PATTERN = re.compile(
    r"(预览(?:已)?(?:成功|生成)|(?:成功|已)生成(?:了)?预览|"
    r"\bpreview (?:was )?(?:generated|successful|succeeded)\b)",
    re.IGNORECASE,
)


def _extract_user_request(user_input: str) -> str:
    marker = "User request:\n"
    if marker in user_input:
        return user_input.rsplit(marker, 1)[-1].strip()
    return user_input.strip()


def _message_content(message: BaseMessage) -> str:
    content = getattr(message, "content", "")
    return content if isinstance(content, str) else str(content)


def _preflight_reply(
    user_input: str,
    chat_history: list[BaseMessage] | None,
) -> str | None:
    request = _extract_user_request(user_input)
    if _UNSUPPORTED_PRESENTATION_PATTERN.search(request):
        return (
            "当前版本不支持颜色、字体或边框等样式操作。"
            "本次未生成变更预览，也未修改表格。"
        )

    if not _WRITE_INTENT_PATTERN.search(request):
        return None

    history_text = "\n".join(
        _message_content(message)
        for message in (chat_history or [])
    )
    if (
        _AMBIGUOUS_ORDER_PATTERN.search(request)
        and not _STABLE_OBJECT_ID_PATTERN.search(request)
        and not _STABLE_OBJECT_ID_PATTERN.search(history_text)
    ):
        return "请明确要修改的订单号，例如 O-003。本次未生成变更预览。"

    if (
        _AMBIGUOUS_ORDINAL_PATTERN.search(request)
        and not _STABLE_OBJECT_ID_PATTERN.search(request)
        and not history_text.strip()
    ):
        return "“第二个”等序号无法唯一确定行和字段。请提供订单号及要修改的列。"

    return None


def _step_observation(step: dict[str, Any]) -> dict[str, Any]:
    observation = step.get("observation")
    return observation if isinstance(observation, dict) else {}


def _last_tool_error(steps: list[dict[str, Any]]) -> str:
    for step in reversed(steps):
        observation = _step_observation(step)
        if observation.get("ok") is not False:
            continue
        error = observation.get("error")
        if isinstance(error, dict) and error.get("message"):
            return str(error["message"])
    return ""


def _ground_agent_reply(
    reply: Any,
    steps: list[dict[str, Any]],
    *,
    allow_apply_tool: bool,
) -> str:
    text = str(reply or "").strip()
    successful_preview = any(
        step.get("tool") in {"preview_table_change", "propose_sheet_changes"}
        and _step_observation(step).get("ok") is True
        for step in steps
    )
    successful_apply = any(
        step.get("tool") == "apply_table_change"
        and _step_observation(step).get("ok") is True
        for step in steps
    )

    if successful_preview and not successful_apply:
        grounding = "当前仅生成变更预览，尚未写入表格。请确认后应用。"
        if len(text) <= 1 or _APPLIED_CLAIM_PATTERN.search(text):
            return grounding
        if grounding not in text:
            return f"{text}\n\n{grounding}"
        return text

    error_message = _last_tool_error(steps)
    if error_message and (
        not text
        or _APPLIED_CLAIM_PATTERN.search(text)
        or _PREVIEW_SUCCESS_CLAIM_PATTERN.search(text)
    ):
        return f"未生成可执行预览：{error_message}"

    if text:
        return text

    for step in reversed(steps):
        tool_name = str(step.get("tool") or "")
        observation = _step_observation(step)
        if observation.get("ok") is not True:
            continue
        if tool_name == "create_table":
            event = observation.get("event")
            if isinstance(event, dict):
                return f"已创建并切换到表格“{event.get('tableName') or event.get('tableId')}”。"
        if tool_name == "undo_table_change":
            return "已生成撤销提案，等待用户确认后执行。"
        if tool_name == "switch_table":
            return "已切换到目标表格。"
        if tool_name in {"get_table_summary", "get_table_window", "list_tables"}:
            return "查询已完成，但模型未生成文字答复；本次未修改表格。"

    if not allow_apply_tool:
        return "未生成可执行计划；本次未修改表格。"
    return "Agent 未生成可读答复。"


def _serialize_intermediate_steps(steps: list[tuple[Any, Any]]) -> list[dict[str, Any]]:
    serialized: list[dict[str, Any]] = []
    for action, observation in steps:
        serialized.append(
            {
                "tool": getattr(action, "tool", None),
                "toolInput": getattr(action, "tool_input", None),
                "log": getattr(action, "log", None),
                "observation": observation,
            }
        )
    return serialized


class TableSkillAgentRunner:
    """LangChain-backed agent runtime that exposes table skills through tool calling."""

    def __init__(
        self,
        *,
        llm: BaseChatModel,
        actor_user_id: str,
        table_id: str | None = None,
        workspace_id: str | None = None,
        conversation_id: str | None = None,
        request_id: str | None = None,
        system_prompt: str | None = None,
        allow_apply_tool: bool = False,
    ):
        self.allow_apply_tool = allow_apply_tool
        self.adapter = TableApiAdapter(actor_user_id=actor_user_id)
        self.registry_adapter = TableRegistryAdapter(
            actor_user_id=actor_user_id,
            workspace_id=workspace_id,
            conversation_id=conversation_id,
            request_id=request_id,
        )
        self.tools = [
            *build_langchain_table_registry_tools(self.registry_adapter),
            *build_langchain_table_tools(
                self.adapter,
                include_apply_tool=allow_apply_tool,
            ),
        ]
        if (table_id and not allow_apply_tool
                and os.getenv("AITABLE_WORKBOOK_AGENT_ENABLED", "1").lower() not in {"false", "0", "off", "no"}
                and find_spec("app.agent_tools.workbook_tools")
                and find_spec("app.services.workbooks")):
            from app.services import workbooks
            from .workbook_tools import WORKBOOK_PROMPT, build_workbook_tools

            workbook_id = workbooks.workbook_for_table(table_id, actor_user_id) if workbooks.enabled() else None
            if workbook_id:
                self.tools = build_workbook_tools(self.adapter, workbooks, workbook_id)
                system_prompt = (system_prompt or "") + "\n" + WORKBOOK_PROMPT
        self.prompt = ChatPromptTemplate.from_messages(
            [
                (
                    "system",
                    system_prompt
                    or (
                        DEFAULT_TABLE_AGENT_SYSTEM_PROMPT
                        if allow_apply_tool
                        else PLANNING_ONLY_TABLE_AGENT_SYSTEM_PROMPT
                    ),
                ),
                MessagesPlaceholder("chat_history", optional=True),
                ("human", "{input}"),
                MessagesPlaceholder("agent_scratchpad"),
            ]
        )
        try:
            self.agent = create_tool_calling_agent(llm, self.tools, self.prompt)
        except NotImplementedError as exc:
            raise ValueError(
                "The provided chat model does not support bind_tools(). Use a tool-calling LangChain chat model."
            ) from exc
        self.executor = AgentExecutor(
            agent=self.agent,
            tools=self.tools,
            return_intermediate_steps=True,
        )

    def invoke(
        self,
        *,
        user_input: str,
        chat_history: list[BaseMessage] | None = None,
        before_execution: Callable[[], None] | None = None,
        on_event=None,
    ) -> dict[str, Any]:
        preflight_reply = _preflight_reply(user_input, chat_history)
        if preflight_reply is not None:
            return {
                "ok": True,
                "reply": preflight_reply,
                "intermediateSteps": [],
                "raw": {
                    "output": preflight_reply,
                    "intermediate_steps": [],
                    "preflight": True,
                },
                "usage": empty_agent_usage(),
            }

        if before_execution is not None:
            before_execution()
        usage_callback = UsageMetadataCallbackHandler()
        result = self.executor.invoke(
            {
                "input": user_input,
                "chat_history": chat_history or [],
            },
            config={"callbacks": [usage_callback] + ([AgentStreamCallback(on_event)] if on_event else [])},
        )
        serialized_steps = _serialize_intermediate_steps(
            result.get("intermediate_steps", [])
        )
        return {
            "ok": True,
            "reply": _ground_agent_reply(
                result.get("output", ""),
                serialized_steps,
                allow_apply_tool=self.allow_apply_tool,
            ),
            "intermediateSteps": serialized_steps,
            "usage": normalize_usage_metadata(usage_callback.usage_metadata),
            "raw": result,
        }
