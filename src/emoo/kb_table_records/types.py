"""emoo 表记录相关 DTO（见 specs）。

记录字段值（`RecordInfo.fields`）按列类型多态——标量直接 value；
SELECT/USER/GROUP/REFERENCE/FILE 是结构化对象（或对象数组，若列 multiple=True）。
本 schema 不约束 fields 内部结构，调用方按字段类型解读（详见 swagger info.description）。
"""

from datetime import datetime
from typing import Any

from pydantic import BaseModel

__all__ = [
    "UserBrief",
    "RecordInfo",
    "BatchUpdateItem",
    "DeleteRecordsResult",
    "RecordListResult",
]


class UserBrief(BaseModel):
    """记录系统字段 created_by/updated_by 的用户元数据。

    `id` 是 open_id 字符串（**不是 integer**）；`name` 按
    ws_username > display_name > username 回退。
    """

    id: str
    name: str | None = None


class RecordInfo(BaseModel):
    """记录信息（响应）。"""

    id: int
    record_key: str
    fields: dict[str, Any]
    created_by: UserBrief | None = None
    created_at: datetime | None = None
    updated_by: UserBrief | None = None
    updated_at: datetime | None = None


class BatchUpdateItem(BaseModel):
    """批量更新单条：record_key / record_title 二选一定位 + fields 覆盖。"""

    record_key: str | None = None
    record_title: str | None = None
    fields: dict[str, Any]


class DeleteRecordsResult(BaseModel):
    """删除结果：实际删除条数。"""

    deleted_count: int


class RecordListResult(BaseModel):
    """list 分页结果。"""

    total: int
    page_size: int
    current_page: int
    total_pages: int
    results: list[RecordInfo]
