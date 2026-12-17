from __future__ import annotations

from typing import Any


class ExcelImportError(ValueError):
    def __init__(self, reason: str, message: str, *, detail: dict[str, Any] | None = None):
        super().__init__(message)
        self.reason = reason
        self.message = message
        self.detail = detail or {}
