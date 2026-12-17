from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class CreateTable(StrictModel):
    tableId: str | None = Field(default=None, min_length=1, max_length=200)
    workspaceId: str | None = Field(default=None, min_length=1, max_length=200)
    table: dict[str, Any]


class QueryRows(StrictModel):
    columns: list[str] = Field(min_length=1, max_length=50)
    filter: dict[str, Any] | list[dict[str, Any]] | None = None
    orderBy: list[dict[str, Any]] | None = None
    pageSize: int = Field(default=50, ge=1, le=200)
    cursor: str | None = Field(default=None, max_length=8192)
    snapshotVersion: int | None = Field(default=None, ge=1)


class AggregateRows(StrictModel):
    aggregates: list[dict[str, Any]] = Field(min_length=1, max_length=20)
    groupBy: list[str] | None = None
    filter: dict[str, Any] | list[dict[str, Any]] | None = None
    snapshotVersion: int | None = Field(default=None, ge=1)


class SetCell(StrictModel):
    kind: Literal["setCell"]
    rowId: str = Field(min_length=1, max_length=200)
    columnKey: str = Field(min_length=1, max_length=200)
    value: Any


class CreateProposal(StrictModel):
    baseVersion: int = Field(ge=1)
    changes: list[SetCell] | None = Field(default=None, min_length=1, max_length=1000)
    operations: list[dict[str, Any]] | None = Field(default=None, min_length=1, max_length=1000)
    userIntent: str | None = Field(default=None, max_length=4000)

    @model_validator(mode="after")
    def exactly_one_payload(self):
        if (self.changes is None) == (self.operations is None):
            raise ValueError("Provide exactly one of changes or operations.")
        return self


class BoundProposal(StrictModel):
    revision: int = Field(ge=1)
    contentDigest: str = Field(min_length=1, max_length=100)


class ReviewProposal(BoundProposal):
    decision: Literal["approve", "reject"]
    reason: str | None = Field(default=None, max_length=4000)


class CancelProposal(StrictModel):
    reason: str | None = Field(default=None, max_length=4000)


class UndoProposal(StrictModel):
    targetTransactionId: str | None = Field(default=None, min_length=1, max_length=200)
    transactionId: str | None = Field(default=None, min_length=1, max_length=200)
    baseVersion: int | None = Field(default=None, ge=1)
