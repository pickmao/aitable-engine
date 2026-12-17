"""
app.api_schemas_v2 — v2 API 请求 / 响应 schema
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ApiSchemaBase(BaseModel):
    model_config = ConfigDict(
        populate_by_name=True,
        extra="forbid",
    )


class V2BootstrapRequest(ApiSchemaBase):
    table: dict[str, Any] | None = Field(default=None, description="完整表格 JSON")
    source_table_id: str | None = Field(
        default=None,
        alias="sourceTableId",
        description="从 v1 store 拷贝初始化的源表 id",
    )
    table_id: str | None = Field(
        default=None,
        alias="tableId",
        description="显式指定 v2 table id，不传则自动生成",
    )
    workspace_id: str | None = Field(
        default=None,
        alias="workspaceId",
        description="表所属 workspace，不传则使用当前用户默认 workspace",
    )
    access_control: dict[str, Any] | None = Field(
        default=None,
        alias="accessControl",
        description="可选访问控制，支持 viewers / editors / publicRead",
    )


class ResourceDeleteRequestV2(ApiSchemaBase):
    confirmation_name: str = Field(
        alias="confirmationName",
        min_length=1,
        description="Must exactly match the visible resource name.",
    )
    workspace_id: str | None = Field(default=None, alias="workspaceId")
    conversation_id: str | None = Field(default=None, alias="conversationId")


class DirectTxRequestV2(ApiSchemaBase):
    ops: list[dict[str, Any]] = Field(description="事务操作列表")
    id: str | None = Field(default=None, description="事务 id，不传则自动生成")
    base_version: int | None = Field(
        default=None,
        alias="baseVersion",
        description="事务基于的文档版本，不传则使用当前版本",
    )
    read_set: list[str] | None = Field(
        default=None,
        alias="readSet",
        description="可选读集合，用于读写冲突检测",
    )
    meta: dict[str, Any] | None = Field(default=None, description="事务元信息")
    preview_id: str | None = Field(
        default=None,
        alias="previewId",
        description="可选；确认 Preview 时用于校验预览仍有效且载荷一致",
    )


class ChangeSetCreateRequestV2(ApiSchemaBase):
    ops: list[dict[str, Any]] = Field(description="ChangeSet 待执行操作列表")
    user_intent: str | None = Field(default=None, alias="userIntent")
    approval_mode: Literal["manual", "auto_safe", "agent_auto", "agent_review", "agent_self_review"] = Field(
        default="manual",
        alias="approvalMode",
    )
    id: str | None = Field(default=None, description="可选 ChangeSet id")
    tx_id: str | None = Field(default=None, alias="txId")
    base_version: int | None = Field(default=None, alias="baseVersion")
    read_set: list[str] | None = Field(default=None, alias="readSet")
    preconditions: dict[str, Any] | None = None
    meta: dict[str, Any] | None = None
    preview_id: str | None = Field(default=None, alias="previewId")


class UndoChangeSetCreateRequestV2(ApiSchemaBase):
    target_transaction_id: str | None = Field(default=None, alias="targetTransactionId", max_length=200)
    approval_mode: Literal["manual", "auto_safe", "agent_auto", "agent_review", "agent_self_review"] = Field(
        default="manual",
        alias="approvalMode",
    )
    id: str | None = Field(default=None, description="可选 ChangeSet id")
    tx_id: str | None = Field(default=None, alias="txId")
    meta: dict[str, Any] | None = None


class ChangeSetApprovalRequestV2(ApiSchemaBase):
    action: Literal["approve", "reject"]
    reviewer_type: Literal["user", "agent", "policy", "system"] = Field(
        default="user",
        alias="reviewerType",
    )
    reviewer_id: str | None = Field(default=None, alias="reviewerId")
    reason: str | None = None
    commit_after_approval: bool = Field(default=False, alias="commitAfterApproval")


class ChangeSetCommitRequestV2(ApiSchemaBase):
    tx_id: str | None = Field(default=None, alias="txId")


class UndoRequestV2(ApiSchemaBase):
    id: str | None = Field(default=None, description="撤销事务 id，不传则自动生成")


class AgentChatMessageInput(ApiSchemaBase):
    role: Literal["user", "assistant", "system"]
    content: str


class TableAgentChatRequest(ApiSchemaBase):
    table_id: str = Field(alias="tableId")
    workspace_id: str | None = Field(default=None, alias="workspaceId")
    conversation_id: str | None = Field(default=None, alias="conversationId")
    request_id: str | None = Field(default=None, alias="requestId")
    input: str
    chat_history: list[AgentChatMessageInput] | None = Field(
        default=None,
        alias="chatHistory",
    )


class ApiErrorPayload(ApiSchemaBase):
    type: str
    message: str
    reason: str | None = None
    base_version: int | None = Field(default=None, alias="baseVersion")
    current_version: int | None = Field(default=None, alias="currentVersion")
    target_type: str | None = Field(default=None, alias="targetType")
    by: str | None = None
    value: Any = None
    op_type: str | None = Field(default=None, alias="opType")
    op_index: int | None = Field(default=None, alias="opIndex")
    detail: dict[str, Any] | None = None


class V2ApiData(ApiSchemaBase):
    ok: bool
    type: Literal[
        "table",
        "table_version",
        "tables",
        "workspaces",
        "table_event",
        "history",
        "preview",
        "change_set",
        "change_sets",
        "conflict",
        "error",
    ]
    content: str
    table_id: str | None = Field(default=None, alias="tableId")
    workspace_id: str | None = Field(default=None, alias="workspaceId")
    conversation_id: str | None = Field(default=None, alias="conversationId")
    table: dict[str, Any] | None = None
    workspaces: list[dict[str, Any]] | None = None
    tables: list[dict[str, Any]] | None = None
    count: int | None = None
    total: int | None = None
    offset: int | None = None
    limit: int | None = None
    has_more: bool | None = Field(default=None, alias="hasMore")
    next_offset: int | None = Field(default=None, alias="nextOffset")
    status_filter: str | None = Field(default=None, alias="statusFilter")
    history: list[dict[str, Any]] | None = None
    history_count: int | None = Field(default=None, alias="historyCount")
    preview: dict[str, Any] | None = None
    preview_ref: dict[str, Any] | None = Field(default=None, alias="previewRef")
    preview_id: str | None = Field(default=None, alias="previewId")
    preview_summary: dict[str, Any] | None = Field(default=None, alias="previewSummary")
    preview_window: dict[str, Any] | None = Field(default=None, alias="previewWindow")
    discarded: bool | None = None
    current_version: int | None = Field(default=None, alias="currentVersion")
    matches_current: bool | None = Field(default=None, alias="matchesCurrent")
    updated_at: str | None = Field(default=None, alias="updatedAt")
    applied_tx: dict[str, Any] | None = Field(default=None, alias="appliedTx")
    change_set: dict[str, Any] | None = Field(default=None, alias="changeSet")
    change_sets: list[dict[str, Any]] | None = Field(default=None, alias="changeSets")
    error: ApiErrorPayload | dict[str, Any] | None = None


class ApiEnvelopeV2(ApiSchemaBase):
    code: int
    message: str
    data: V2ApiData | None = None
