"""emoo 表记录（见 specs）。

re-export DTO 和 API class；`RecordsAPI` 挂在 `Emoo.kb_table_records`。
"""

from .client import RecordsAPI
from .types import (
    BatchUpdateItem,
    DeleteRecordsResult,
    RecordInfo,
    RecordListResult,
    UserBrief,
)

__all__ = [
    "RecordsAPI",
    "UserBrief",
    "RecordInfo",
    "BatchUpdateItem",
    "DeleteRecordsResult",
    "RecordListResult",
]
