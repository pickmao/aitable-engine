"""
app.table_engine — 表格事务执行引擎

核心模块：
- engine: 事务执行引擎
- schema: 数据模型
- tx: 事务和操作模型
- errors: 错误类型
- target_resolver: 目标解析器
- validator: 结构校验器

使用示例：
    from app.table_engine import apply_tx, TableDocument, Transaction

    document = TableDocument.from_dict(table_dict)
    tx = Transaction.from_dict({"base_revision": 1, "ops": [...]})
    result = apply_tx(document, tx)

    if result.ok:
        updated_table = result.document.to_dict()
        applied_ops = [op.to_dict() for op in result.applied_ops]
    else:
        error = result.error
"""

from app.table_engine.engine import (
    TableEngine,
    apply_tx,
    get_engine,
)
from app.table_engine.schema import (
    TableDocument,
    ColumnMeta,
    RowData,
    SummaryDef,
    TableMeta,
)
from app.table_engine.tx import (
    Transaction,
    Op,
    Target,
    AppliedOp,
    ApplyResult,
    OpType,
)
from app.table_engine.errors import (
    EngineError,
    RevisionConflictError,
    ResolveTargetError,
    ValidationError,
    OpExecutionError,
)
from app.table_engine.target_resolver import (
    resolve_column,
    resolve_row,
    resolve_column_optional,
    resolve_row_optional,
)
from app.table_engine.validator import (
    validate_document,
    validate_document_strict,
    validate_table_dict,
)

__all__ = [
    # Engine
    "TableEngine",
    "apply_tx",
    "get_engine",
    # Schema
    "TableDocument",
    "ColumnMeta",
    "RowData",
    "SummaryDef",
    "TableMeta",
    # Transaction
    "Transaction",
    "Op",
    "Target",
    "AppliedOp",
    "ApplyResult",
    "OpType",
    # Errors
    "EngineError",
    "RevisionConflictError",
    "ResolveTargetError",
    "ValidationError",
    "OpExecutionError",
    # Resolver
    "resolve_column",
    "resolve_row",
    "resolve_column_optional",
    "resolve_row_optional",
    # Validator
    "validate_document",
    "validate_document_strict",
    "validate_table_dict",
]
