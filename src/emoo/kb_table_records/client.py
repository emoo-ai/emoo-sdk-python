"""emoo 表记录 API（见 specs）。

定位记录二选一：
- 表：`table_key` / `table_name`
- 记录：`record_key` / `record_title`（后端通过 title 列解析为 record_key）

记录字段值多态——标量直接 value；SELECT/USER/GROUP/REFERENCE/FILE 是结构化对象
（多值字段返回数组）。schema 不约束 fields 内部，调用方按字段类型解读。

emoo 对入参的外键值做存在性校验：USER 字段 open_id 无效 → 4210，REFERENCE
字段 record_key 不存在 → 4213，FILE 字段 file_key 不是本工作区已 confirm 的
文件 → 4041（超过 100 MB → 4035；已被知识库文档使用、而当前用户看不到那份
文档 → 4042）。参数校验失败（records 缺失 / 超批量、定位字段都缺、page_size
越界等）是 **HTTP 400 + body.code=400 validation_error**，经
`_handle_response` 转成 `EmooError(code=400, status_code=400)`；业务错误仍是
HTTP 200 + body.code。

`from __future__ import annotations` 让方法签名 annotation 延迟求值——本类有
名为 `list` 的方法，会让类 namespace 内 `list[...]` annotation 触发 TypeError。
"""

from __future__ import annotations

from typing import Any

from .._base import require_table_id, table_id_body
from .types import (
    BatchUpdateItem,
    DeleteRecordsResult,
    RecordInfo,
    RecordListResult,
)

__all__ = ["RecordsAPI"]

_RECORDS_PATH = "/open-api/v1/data/records"
_MAX_BATCH = 100
_MAX_LIST_ALL_PAGES = 100


class RecordsAPI:
    """`/open-api/v1/data/records*` 相关端点。"""

    def __init__(self, request_fn) -> None:
        self._request = request_fn

    async def insert(
        self,
        *,
        records: list[dict[str, Any]],
        table_key: str | None = None,
        table_name: str | None = None,
    ) -> list[RecordInfo]:
        """POST /data/records — 插入 1-100 条记录。

        每个 record 的 fields：key 是 column_key 或 column_name，value 按字段
        类型多态：USER 字段传 open_id（无效 → 4210）；FILE 字段传 file_key，
        须是当前工作区已 confirm 的文件（未登记 → 4041，超过 100 MB → 4035，
        已被知识库文档使用、而当前用户看不到那份文档 → 4042，`data.file_keys`
        带出问题 key）；REFERENCE 字段的 record_key 不存在
        → 4213 base_record_key_invalid。
        """
        require_table_id(
            table_key=table_key, table_name=table_name, fn="RecordsAPI.insert"
        )
        _require_records_count(records, fn="RecordsAPI.insert")
        body = table_id_body(table_key=table_key, table_name=table_name)
        body["records"] = records
        raw = await self._request("POST", _RECORDS_PATH, json=body)
        return [RecordInfo.model_validate(item) for item in raw]

    async def update(
        self,
        *,
        fields: dict[str, Any],
        table_key: str | None = None,
        table_name: str | None = None,
        record_key: str | None = None,
        record_title: str | None = None,
    ) -> RecordInfo:
        """PUT /data/records — 更新单条记录。

        `record_key` / `record_title` 二选一；`table_key` / `table_name` 二选一。
        传 `record_title` 时后端通过 title 列解析 record_key（表无 title 列 → 4203，
        多个 title 列 → 4204，对应多条记录 → 4143 base_record_title_not_unique）。
        fields 的外键校验同 insert（4210 / 4213 / 4041 / 4035 / 4042）。4042 只
        检查新挂上的文件，单元格里原有的文件不受影响。
        """
        require_table_id(
            table_key=table_key, table_name=table_name, fn="RecordsAPI.update"
        )
        if not record_key and not record_title:
            raise ValueError(
                "RecordsAPI.update requires record_key or record_title"
            )
        if not fields:
            raise ValueError("RecordsAPI.update: fields must not be empty")
        body = table_id_body(table_key=table_key, table_name=table_name)
        if record_key:
            body["record_key"] = record_key
        if record_title:
            body["record_title"] = record_title
        body["fields"] = fields
        raw = await self._request("PUT", _RECORDS_PATH, json=body)
        return RecordInfo.model_validate(raw)

    async def delete(
        self,
        *,
        table_key: str | None = None,
        table_name: str | None = None,
        record_keys: list[str] | None = None,
        record_titles: list[str] | None = None,
    ) -> int:
        """DELETE /data/records — 批量删除 1-100 条记录。

        `record_keys` / `record_titles` 二选一；返回实际删除条数。record_title
        对应多条记录 → 4143 base_record_title_not_unique。
        """
        require_table_id(
            table_key=table_key, table_name=table_name, fn="RecordsAPI.delete"
        )
        if not record_keys and not record_titles:
            raise ValueError(
                "RecordsAPI.delete requires record_keys or record_titles"
            )
        total = len(record_keys or []) + len(record_titles or [])
        if not 1 <= total <= _MAX_BATCH:
            raise ValueError(
                f"RecordsAPI.delete: total records must be 1-{_MAX_BATCH}, got {total}"
            )
        body = table_id_body(table_key=table_key, table_name=table_name)
        if record_keys:
            body["record_keys"] = record_keys
        if record_titles:
            body["record_titles"] = record_titles
        raw = await self._request("DELETE", _RECORDS_PATH, json=body)
        return DeleteRecordsResult.model_validate(raw).deleted_count

    async def list(
        self,
        *,
        table_key: str | None = None,
        table_name: str | None = None,
        page_size: int = 20,
        current_page: int = 1,
        filters: list[str] | None = None,
        sort: str | None = None,
    ) -> RecordListResult:
        """POST /data/records/list — 分页查询记录。

        filters 每条格式 `field:op:value`，op ∈
        {eq/neq/contains/in/not_in/gte/lte/is_empty/is_not_empty}；in/not_in 的
        value 用逗号分隔多值。sort 格式 `field:asc` 或 `field:desc`。
        page_size 限 1-100，越界由 emoo 以 HTTP 400 validation_error 拒绝。
        """
        require_table_id(
            table_key=table_key, table_name=table_name, fn="RecordsAPI.list"
        )
        body: dict[str, Any] = {
            "page_size": page_size,
            "current_page": current_page,
        }
        body.update(table_id_body(table_key=table_key, table_name=table_name))
        if filters is not None:
            body["filters"] = filters
        if sort is not None:
            body["sort"] = sort
        raw = await self._request("POST", f"{_RECORDS_PATH}/list", json=body)
        return RecordListResult.model_validate(raw)

    async def list_all(
        self,
        *,
        table_key: str | None = None,
        table_name: str | None = None,
        filters: list[str] | None = None,
        sort: str | None = None,
        page_size: int = 100,
        max_pages: int = _MAX_LIST_ALL_PAGES,
    ) -> list[RecordInfo]:
        """list 的全量版：自动翻页拉齐全部记录（外键反查 / 查重场景用）。

        默认 page_size=100（接口上限，往返最少）。翻页期间表被并发写入会移位，
        按 record_key 去重防重（并发删除仍可能漏）。超过 max_pages（默认
        100 页 = 1 万条）直接 raise 而不是静默截断——截断会让反查/查重假阴性；
        表确实更大就显式传大 max_pages。
        """
        require_table_id(
            table_key=table_key, table_name=table_name, fn="RecordsAPI.list_all"
        )
        records: list[RecordInfo] = []
        seen: set[str] = set()
        page = 1
        while True:
            result = await self.list(
                table_key=table_key,
                table_name=table_name,
                page_size=page_size,
                current_page=page,
                filters=filters,
                sort=sort,
            )
            for item in result.results:
                if item.record_key not in seen:
                    seen.add(item.record_key)
                    records.append(item)
            if not result.results or page >= result.total_pages:
                return records
            page += 1
            if page > max_pages:
                raise ValueError(
                    f"RecordsAPI.list_all: exceeded max_pages={max_pages} "
                    f"(page_size={page_size}); table is bigger than expected, "
                    "pass a higher max_pages explicitly"
                )

    async def batch_update(
        self,
        *,
        records: list[BatchUpdateItem | dict[str, Any]],
        table_key: str | None = None,
        table_name: str | None = None,
    ) -> list[RecordInfo]:
        """POST /data/records/batch-update — 批量更新 1-100 条记录。

        每个 record 按自己的 record_key/record_title 定位（二选一，客户端不
        强校验：都缺由 emoo 以 HTTP 400 validation_error 拒绝；record_title
        对应多条记录 → 4143；fields 的外键校验同 insert）。
        """
        require_table_id(
            table_key=table_key,
            table_name=table_name,
            fn="RecordsAPI.batch_update",
        )
        _require_records_count(records, fn="RecordsAPI.batch_update")
        body_records = [
            r.model_dump(exclude_unset=True)
            if isinstance(r, BatchUpdateItem)
            else r
            for r in records
        ]
        body = table_id_body(table_key=table_key, table_name=table_name)
        body["records"] = body_records
        raw = await self._request(
            "POST", f"{_RECORDS_PATH}/batch-update", json=body
        )
        return [RecordInfo.model_validate(item) for item in raw]


def _require_records_count(records: list[Any], *, fn: str) -> None:
    if not 1 <= len(records) <= _MAX_BATCH:
        raise ValueError(
            f"{fn}: records must have 1-{_MAX_BATCH} items, got {len(records)}"
        )
