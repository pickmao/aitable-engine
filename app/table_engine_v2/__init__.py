"""
app.table_engine_v2 — 下一代事务 / history 原型实现

该包用于隔离验证：
- Transaction.id / meta
- AppliedTx(before / after)
- reverse transaction
- append-only history 的最小闭环

当前实现已覆盖单元格批量更新、行列增删移动、顺序恢复等 v2 操作。
"""

from app.table_engine.schema import (
    ColumnMeta,
    RowData,
    SummaryDef,
    TableDocument,
    TableMeta,
)
from app.table_engine_v2.engine import TableEngineV2, apply_transaction
from app.table_engine_v2.errors import (
    OpExecutionError,
    ResolveTargetError,
    ValidationError,
    VersionConflictError,
)
from app.table_engine_v2.store import (
    DEFAULT_SQLITE_DB_PATH,
    InMemoryTableStoreV2,
    PostgresTableStoreV2,
    SqliteTableStoreV2,
    TableStoreV2,
)
from app.table_engine_v2.tx import (
    AppliedTx,
    Diff,
    EngineResult,
    Op,
    SnapshotValue,
    Target,
    Transaction,
    TxMeta,
)

__all__ = [
    "AppliedTx",
    "ColumnMeta",
    "Diff",
    "EngineResult",
    "DEFAULT_SQLITE_DB_PATH",
    "InMemoryTableStoreV2",
    "Op",
    "OpExecutionError",
    "PostgresTableStoreV2",
    "ResolveTargetError",
    "RowData",
    "SnapshotValue",
    "SqliteTableStoreV2",
    "SummaryDef",
    "TableDocument",
    "TableEngineV2",
    "TableMeta",
    "TableStoreV2",
    "Target",
    "Transaction",
    "TxMeta",
    "ValidationError",
    "VersionConflictError",
    "apply_transaction",
]
