"""emoo 知识库表与列管理（见 specs）。

re-export DTO 和 API class：`TablesAPI` 挂在 `Emoo.kb_tables`，
`ColumnsAPI` 挂在 `Emoo.kb_columns`。
"""

from .client import ColumnsAPI, TablesAPI
from .types import (
    ColumnDef,
    ColumnInfo,
    ColumnOption,
    ColumnOptions,
    ColumnType,
    ReorderColumnsResult,
    TableInfo,
    TableListResult,
)

__all__ = [
    "TablesAPI",
    "ColumnsAPI",
    "ColumnType",
    "ColumnOption",
    "ColumnOptions",
    "ColumnDef",
    "ColumnInfo",
    "TableInfo",
    "TableListResult",
    "ReorderColumnsResult",
]
