"""emoo 表与列管理相关 DTO（见 specs）。"""

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel

__all__ = [
    "ColumnType",
    "ColumnOption",
    "ColumnOptions",
    "ColumnDef",
    "ColumnInfo",
    "TableInfo",
    "TableListResult",
    "ReorderColumnsResult",
]


class ColumnType(str, Enum):
    """emoo base 合法列类型。"""

    STRING = "string"
    NUMBER = "number"
    BOOLEAN = "boolean"
    DATE = "date"
    TIME = "time"
    DATETIME = "datetime"
    SELECT = "select"
    USER = "user"
    GROUP = "group"
    FILE = "file"
    REFERENCE = "reference"


class ColumnOption(BaseModel):
    """select 列的单个选项。

    color 可选（契约 v1.2.1）：六位 HEX 色值字符串（如 "#FF7570"），
    用作选项 chip 的背景色；不传 = 无底色。纯展示属性，不影响提交值。
    """

    label: str
    value: str
    color: str | None = None


class ColumnOptions(BaseModel):
    """select 列的选项集合。

    swagger 字面结构是 `{"options": [{"label": ..., "value": ...}]}` ——
    外层多一层 `options` 包装，按 swagger 字面保留（不"修好"它）。
    """

    options: list[ColumnOption]


class ColumnDef(BaseModel):
    """列定义（建表或加列时使用）。reference_table_key 与 reference_table_name 互斥。"""

    column_name: str
    type: ColumnType
    title_column: bool = False
    multiple: bool = False
    reference_table_key: str | None = None
    reference_table_name: str | None = None
    options: ColumnOptions | None = None
    extra: dict[str, Any] | None = None


class ColumnInfo(BaseModel):
    """列完整信息（接口返回）。"""

    column_key: str | None = None
    column_name: str
    type: ColumnType
    table_key: str | None = None
    title_column: bool | None = None
    multiple: bool | None = None
    order: int | None = None
    reference_table_key: str | None = None
    reference_table_name: str | None = None
    options: ColumnOptions | None = None
    # 同 TableInfo.extra：emoo transparent passthrough，不约束类型。
    extra: Any = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class TableInfo(BaseModel):
    """数据表信息。`columns` 仅在 create_table / get_table 返回。"""

    table_key: str
    table_name: str
    folder_id: int | None = None
    # emoo 把 extra 当 transparent passthrough（存什么返什么），不约束类型——
    # swagger 写 `type: object` 但实际见过返回 int。Any 对齐真实行为。
    extra: Any = None
    column_count: int | None = None
    record_count: int | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    columns: list[ColumnInfo] | None = None


class ReorderColumnsResult(BaseModel):
    """全量列排序成功结果；不返回字段定义或记录数据。"""

    table_key: str


class TableListResult(BaseModel):
    """`list_tables` 分页结果。"""

    total: int
    page_size: int
    current_page: int
    total_pages: int
    results: list[TableInfo]
