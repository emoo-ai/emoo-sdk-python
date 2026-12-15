"""emoo 表与列管理 API（见 specs）。

swagger 把 table 和 column 一起发布，column 是 table 的子资源
（路径 `/data/table/columns`）。这里拆两个 class：
- `TablesAPI`：表 CRUD（create / list / get / update / delete）
- `ColumnsAPI`：列 CRUD 与全量排序（add / update / delete / reorder），需指定所属 table

两者共享 `Emoo._request`；分别挂在 `Emoo.kb_tables` 和 `Emoo.kb_columns`。
"""

import builtins
from typing import Any

from .._base import UNSET, require_table_id, table_id_body
from .types import (
    ColumnDef,
    ColumnInfo,
    ColumnOptions,
    ColumnType,
    ReorderColumnsResult,
    TableInfo,
    TableListResult,
)

__all__ = ["TablesAPI", "ColumnsAPI"]


def _check_reference_mutex(
    *, reference_table_key: str | None, reference_table_name: str | None, fn: str
) -> None:
    if reference_table_key and reference_table_name:
        raise ValueError(
            f"{fn}: reference_table_key and reference_table_name are mutually exclusive"
        )


def _column_type_value(t: ColumnType | str) -> str:
    return t.value if isinstance(t, ColumnType) else t


class TablesAPI:
    """`/open-api/v1/data/table*`（不含 columns）相关端点。"""

    def __init__(self, request_fn) -> None:
        self._request = request_fn

    async def create(
        self,
        *,
        table_name: str,
        extra: dict[str, Any] | None = None,
        folder_id: int | None = None,
        columns: builtins.list[ColumnDef] | None = None,
    ) -> TableInfo:
        """POST /data/table — 建表，可同时指定初始列与所属 folder。

        返回 TableInfo（含 columns 详情）。同名表已存在 → 4134。
        """
        body: dict[str, Any] = {"table_name": table_name}
        if extra is not None:
            body["extra"] = extra
        if folder_id is not None:
            body["folder_id"] = folder_id
        if columns is not None:
            body["columns"] = [c.model_dump(exclude_unset=True) for c in columns]
        raw = await self._request("POST", "/open-api/v1/data/table", json=body)
        return TableInfo.model_validate(raw)

    async def list(
        self,
        *,
        page_size: int = 20,
        current_page: int = 1,
        folder_id: int | None = None,
    ) -> TableListResult:
        """GET /data/table — 分页列表，仅元数据 + 列数统计，不含列详情。

        传 `folder_id` 过滤某 folder 下属表。
        """
        params: dict[str, Any] = {"page_size": page_size, "current_page": current_page}
        if folder_id is not None:
            params["folder_id"] = folder_id
        raw = await self._request("GET", "/open-api/v1/data/table", params=params)
        return TableListResult.model_validate(raw)

    async def get(
        self,
        *,
        table_key: str | None = None,
        table_name: str | None = None,
    ) -> TableInfo:
        """GET /data/table/detail — 表详情，含完整列定义。table_key/table_name 二选一。"""
        require_table_id(table_key=table_key, table_name=table_name, fn="TablesAPI.get")
        params = table_id_body(table_key=table_key, table_name=table_name)
        raw = await self._request(
            "GET", "/open-api/v1/data/table/detail", params=params
        )
        return TableInfo.model_validate(raw)

    async def update(
        self,
        *,
        table_key: str | None = None,
        table_name: str | None = None,
        new_table_name: str | None = None,
        extra: dict[str, Any] | None = None,
        folder_id: int | None | type[UNSET] = UNSET,
    ) -> TableInfo:
        """PUT /data/table — 改名 / 更新 extra / 移动 folder。

        `new_table_name` / `extra` / `folder_id` 至少传一项。

        `folder_id` 三态：
        - 不传（默认 UNSET）= 保持当前 folder
        - None = 移出 folder（变未分类）
        - int = 移到指定 folder
        """
        require_table_id(
            table_key=table_key, table_name=table_name, fn="TablesAPI.update"
        )
        if new_table_name is None and extra is None and folder_id is UNSET:
            raise ValueError(
                "TablesAPI.update requires at least one of new_table_name / extra / folder_id"
            )
        body = table_id_body(table_key=table_key, table_name=table_name)
        if new_table_name is not None:
            body["new_table_name"] = new_table_name
        if extra is not None:
            body["extra"] = extra
        if folder_id is not UNSET:
            body["folder_id"] = folder_id
        raw = await self._request("PUT", "/open-api/v1/data/table", json=body)
        return TableInfo.model_validate(raw)

    async def delete(
        self,
        *,
        table_key: str | None = None,
        table_name: str | None = None,
    ) -> bool:
        """DELETE /data/table — 软删除，可从管理后台恢复。table_key/table_name 二选一。"""
        require_table_id(
            table_key=table_key, table_name=table_name, fn="TablesAPI.delete"
        )
        body = table_id_body(table_key=table_key, table_name=table_name)
        raw = await self._request("DELETE", "/open-api/v1/data/table", json=body)
        return bool(isinstance(raw, dict) and raw.get("deleted", False))


class ColumnsAPI:
    """`/open-api/v1/data/table/columns` 相关端点。

    所有方法都需指定所属 table（table_key / table_name 二选一）。
    """

    def __init__(self, request_fn) -> None:
        self._request = request_fn

    async def add(
        self,
        *,
        table_key: str | None = None,
        table_name: str | None = None,
        column_name: str,
        type: ColumnType | str,
        title_column: bool = False,
        multiple: bool = False,
        reference_table_key: str | None = None,
        reference_table_name: str | None = None,
        options: ColumnOptions | None = None,
        extra: dict[str, Any] | None = None,
    ) -> ColumnInfo:
        """POST /data/table/columns — 加列。每表最多 300 列（超 → 4139）。

        reference_table_key 与 reference_table_name 互斥（同传 → ValueError）。
        """
        require_table_id(
            table_key=table_key, table_name=table_name, fn="ColumnsAPI.add"
        )
        _check_reference_mutex(
            reference_table_key=reference_table_key,
            reference_table_name=reference_table_name,
            fn="ColumnsAPI.add",
        )
        body = table_id_body(table_key=table_key, table_name=table_name)
        body["column_name"] = column_name
        body["type"] = _column_type_value(type)
        if title_column:
            body["title_column"] = title_column
        if multiple:
            body["multiple"] = multiple
        if reference_table_key is not None:
            body["reference_table_key"] = reference_table_key
        if reference_table_name is not None:
            body["reference_table_name"] = reference_table_name
        if options is not None:
            body["options"] = options.model_dump(exclude_none=True)
        if extra is not None:
            body["extra"] = extra
        raw = await self._request(
            "POST", "/open-api/v1/data/table/columns", json=body
        )
        return ColumnInfo.model_validate(raw)

    async def update(
        self,
        *,
        table_key: str | None = None,
        table_name: str | None = None,
        column_key: str | None = None,
        column_name: str | None = None,
        new_column_name: str | None = None,
        type: ColumnType | str | None = None,
        title_column: bool | None = None,
        multiple: bool | None = None,
        reference_table_key: str | None = None,
        reference_table_name: str | None = None,
        options: ColumnOptions | None = None,
        extra: dict[str, Any] | None = None,
    ) -> ColumnInfo:
        """PUT /data/table/columns — 更新列。

        table_key/table_name 二选一定位表；column_key/column_name 二选一定位列。
        reference_table_key 与 reference_table_name 互斥。
        至少传一项可更新字段（new_column_name / type / title_column / multiple /
        reference_* / options / extra）。
        """
        require_table_id(
            table_key=table_key, table_name=table_name, fn="ColumnsAPI.update"
        )
        if not column_key and not column_name:
            raise ValueError(
                "ColumnsAPI.update requires column_key or column_name to locate the column"
            )
        _check_reference_mutex(
            reference_table_key=reference_table_key,
            reference_table_name=reference_table_name,
            fn="ColumnsAPI.update",
        )
        updatable = any(
            v is not None
            for v in (
                new_column_name,
                type,
                title_column,
                multiple,
                reference_table_key,
                reference_table_name,
                options,
                extra,
            )
        )
        if not updatable:
            raise ValueError(
                "ColumnsAPI.update requires at least one updatable field"
            )

        body = table_id_body(table_key=table_key, table_name=table_name)
        if column_key:
            body["column_key"] = column_key
        if column_name:
            body["column_name"] = column_name
        if new_column_name is not None:
            body["new_column_name"] = new_column_name
        if type is not None:
            body["type"] = _column_type_value(type)
        if title_column is not None:
            body["title_column"] = title_column
        if multiple is not None:
            body["multiple"] = multiple
        if reference_table_key is not None:
            body["reference_table_key"] = reference_table_key
        if reference_table_name is not None:
            body["reference_table_name"] = reference_table_name
        if options is not None:
            body["options"] = options.model_dump(exclude_none=True)
        if extra is not None:
            body["extra"] = extra
        raw = await self._request(
            "PUT", "/open-api/v1/data/table/columns", json=body
        )
        return ColumnInfo.model_validate(raw)

    async def reorder(
        self,
        *,
        column_keys: list[str],
        table_key: str | None = None,
        table_name: str | None = None,
    ) -> ReorderColumnsResult:
        """PUT /data/table/columns/reorder — 全量设置未删除列的展示顺序。

        table_key/table_name 至少传一项，同传时服务端以 table_key 为准。
        column_keys 必须完整且无重复；本地只校验数组形态，列归属、完整性及
        SCHEMA UPDATE 权限由服务端校验。加删列并发冲突时重新获取表详情后
        再决定提交，客户端不自动补列、去重或重试。不修改字段定义或记录数据。
        """
        require_table_id(table_key=table_key, table_name=table_name, fn="ColumnsAPI.reorder")
        if not isinstance(column_keys, list) or not column_keys:
            raise ValueError("ColumnsAPI.reorder requires a non-empty list of column_keys")
        if any(not isinstance(key, str) or not key.strip() for key in column_keys):
            raise ValueError("ColumnsAPI.reorder column_keys must contain non-empty strings")
        if len(set(column_keys)) != len(column_keys):
            raise ValueError("ColumnsAPI.reorder column_keys must not contain duplicates")
        body = table_id_body(table_key=table_key, table_name=table_name)
        body["column_keys"] = column_keys
        raw = await self._request(
            "PUT", "/open-api/v1/data/table/columns/reorder", json=body
        )
        return ReorderColumnsResult.model_validate(raw)

    async def delete(
        self,
        *,
        table_key: str | None = None,
        table_name: str | None = None,
        column_key: str | None = None,
        column_name: str | None = None,
    ) -> bool:
        """DELETE /data/table/columns — 软删除列。"""
        require_table_id(
            table_key=table_key, table_name=table_name, fn="ColumnsAPI.delete"
        )
        if not column_key and not column_name:
            raise ValueError(
                "ColumnsAPI.delete requires column_key or column_name to locate the column"
            )
        body = table_id_body(table_key=table_key, table_name=table_name)
        if column_key:
            body["column_key"] = column_key
        if column_name:
            body["column_name"] = column_name
        raw = await self._request(
            "DELETE", "/open-api/v1/data/table/columns", json=body
        )
        return bool(isinstance(raw, dict) and raw.get("deleted", False))
