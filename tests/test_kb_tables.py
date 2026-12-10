"""Tests for emoo.kb_tables (table + column management)."""

import time
import json
from typing import Any

import httpx
import pytest
import respx

from emoo import Emoo, EmooError
from emoo.kb_tables import (
    ColumnDef,
    ColumnOption,
    ColumnOptions,
    ColumnType,
    ColumnsAPI,
    TablesAPI,
)

BASE_URL = "https://emoo.test"
DEFAULT_USER_ID = "ou_test_user"


def _client() -> Emoo:
    # 预填 token，不打 token 端点（token 获取/缓存流程由 kb_folders 专项测试覆盖）
    client = Emoo(base_url=BASE_URL, client_id="cid", client_secret="csecret", user_id=DEFAULT_USER_ID)
    client._session.token = "tok_fixed"
    client._session.expires = time.monotonic() + 3600
    return client


def _envelope(data: Any, code: int = 200) -> dict[str, Any]:
    return {"code": code, "message": "success", "data": data}


def _table_info(**over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "table_key": "tb_x",
        "table_name": "员工管理",
        "folder_id": None,
        "extra": None,
        "column_count": 0,
        "record_count": 0,
        "created_at": "2026-01-01T00:00:00Z",
        "updated_at": "2026-01-01T00:00:00Z",
        "columns": None,
    }
    base.update(over)
    return base


def _column_info(**over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "column_key": "fld_x",
        "column_name": "姓名",
        "type": "string",
        "table_key": "tb_x",
        "title_column": False,
        "multiple": False,
        "order": 0,
        "reference_table_key": None,
        "reference_table_name": None,
        "options": None,
        "extra": None,
        "created_at": "2026-01-01T00:00:00Z",
        "updated_at": "2026-01-01T00:00:00Z",
    }
    base.update(over)
    return base


def _body_of(route) -> dict[str, Any]:
    return json.loads(route.calls.last.request.read().decode())


# --------------------------------------------------------------------------
# TablesAPI.create
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_create_minimal() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/data/table").mock(
            return_value=httpx.Response(200, json=_envelope(_table_info()))
        )
        await client.kb_tables.create(table_name="员工管理")

        assert _body_of(route) == {"table_name": "员工管理"}
    await client.close()


@pytest.mark.asyncio
async def test_create_with_folder_and_columns() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/data/table").mock(
            return_value=httpx.Response(200, json=_envelope(_table_info()))
        )
        await client.kb_tables.create(
            table_name="员工管理",
            folder_id=12,
            columns=[
                ColumnDef(column_name="姓名", type=ColumnType.STRING, title_column=True),
                ColumnDef(column_name="年龄", type=ColumnType.NUMBER),
            ],
        )

        body = _body_of(route)
        assert body["table_name"] == "员工管理"
        assert body["folder_id"] == 12
        assert body["columns"] == [
            {"column_name": "姓名", "type": "string", "title_column": True},
            {"column_name": "年龄", "type": "number"},
        ]
    await client.close()


# --------------------------------------------------------------------------
# TablesAPI.list
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_default_pagination() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.get("/open-api/v1/data/table").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    {
                        "total": 0,
                        "page_size": 20,
                        "current_page": 1,
                        "total_pages": 0,
                        "results": [],
                    }
                ),
            )
        )
        result = await client.kb_tables.list()

        url = route.calls.last.request.url
        assert url.params["page_size"] == "20"
        assert url.params["current_page"] == "1"
        assert "folder_id" not in url.params
        assert result.total == 0
    await client.close()


@pytest.mark.asyncio
async def test_list_with_folder_filter() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.get("/open-api/v1/data/table").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    {
                        "total": 0,
                        "page_size": 20,
                        "current_page": 1,
                        "total_pages": 0,
                        "results": [],
                    }
                ),
            )
        )
        await client.kb_tables.list(folder_id=12)

        assert route.calls.last.request.url.params["folder_id"] == "12"
    await client.close()


# --------------------------------------------------------------------------
# TablesAPI.get
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_requires_table_id() -> None:
    client = _client()
    with pytest.raises(ValueError):
        await client.kb_tables.get()
    await client.close()


@pytest.mark.asyncio
async def test_get_by_table_key() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.get("/open-api/v1/data/table/detail").mock(
            return_value=httpx.Response(200, json=_envelope(_table_info(columns=[_column_info()])))
        )
        info = await client.kb_tables.get(table_key="tb_x")

        assert route.calls.last.request.url.params["table_key"] == "tb_x"
        assert info.columns is not None
        assert len(info.columns) == 1
    await client.close()


# --------------------------------------------------------------------------
# TablesAPI.update — folder_id 三态
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_update_requires_at_least_one_field() -> None:
    client = _client()
    with pytest.raises(ValueError):
        await client.kb_tables.update(table_key="tb_x")
    await client.close()


@pytest.mark.asyncio
async def test_update_rename_only_omits_folder_id() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.put("/open-api/v1/data/table").mock(
            return_value=httpx.Response(200, json=_envelope(_table_info()))
        )
        await client.kb_tables.update(table_key="tb_x", new_table_name="花名册")

        assert _body_of(route) == {"table_key": "tb_x", "new_table_name": "花名册"}
    await client.close()


@pytest.mark.asyncio
async def test_update_move_to_folder() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.put("/open-api/v1/data/table").mock(
            return_value=httpx.Response(200, json=_envelope(_table_info(folder_id=12)))
        )
        await client.kb_tables.update(table_key="tb_x", folder_id=12)

        assert _body_of(route) == {"table_key": "tb_x", "folder_id": 12}
    await client.close()


@pytest.mark.asyncio
async def test_update_move_to_uncategorized_sends_null() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.put("/open-api/v1/data/table").mock(
            return_value=httpx.Response(200, json=_envelope(_table_info(folder_id=None)))
        )
        await client.kb_tables.update(table_key="tb_x", folder_id=None)

        assert _body_of(route) == {"table_key": "tb_x", "folder_id": None}
    await client.close()


# --------------------------------------------------------------------------
# TablesAPI.delete
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_delete_returns_true() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.delete("/open-api/v1/data/table").mock(
            return_value=httpx.Response(200, json=_envelope({"deleted": True}))
        )
        ok = await client.kb_tables.delete(table_key="tb_x")

        assert ok is True
        assert _body_of(route) == {"table_key": "tb_x"}
    await client.close()


# --------------------------------------------------------------------------
# ColumnsAPI.add
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_add_column_basic() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/data/table/columns").mock(
            return_value=httpx.Response(200, json=_envelope(_column_info()))
        )
        await client.kb_columns.add(
            table_key="tb_x", column_name="年龄", type=ColumnType.NUMBER
        )

        assert _body_of(route) == {
            "table_key": "tb_x",
            "column_name": "年龄",
            "type": "number",
        }
    await client.close()


@pytest.mark.asyncio
async def test_add_column_with_select_options() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/data/table/columns").mock(
            return_value=httpx.Response(200, json=_envelope(_column_info()))
        )
        await client.kb_columns.add(
            table_key="tb_x",
            column_name="部门",
            type=ColumnType.SELECT,
            options=ColumnOptions(
                options=[{"label": "技术部", "value": "1"}]
            ),
        )

        body = _body_of(route)
        assert body["options"] == {"options": [{"label": "技术部", "value": "1"}]}
    await client.close()


@pytest.mark.asyncio
async def test_add_column_with_select_option_color() -> None:
    """v1.2.1：带 color 的选项序列化携带色值，未配色的选项不带 color 键。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/data/table/columns").mock(
            return_value=httpx.Response(200, json=_envelope(_column_info()))
        )
        await client.kb_columns.add(
            table_key="tb_x",
            column_name="状态",
            type=ColumnType.SELECT,
            options=ColumnOptions(
                options=[
                    ColumnOption(label="已批", value="已批", color="#35BD4B"),
                    ColumnOption(label="已拒绝", value="已拒绝"),
                ]
            ),
        )

        body = _body_of(route)
        assert body["options"] == {
            "options": [
                {"label": "已批", "value": "已批", "color": "#35BD4B"},
                {"label": "已拒绝", "value": "已拒绝"},
            ]
        }
    await client.close()


@pytest.mark.asyncio
async def test_update_column_options_color_roundtrip() -> None:
    """更新列整体替换 options；接口回读的 color 原样进 ColumnInfo。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.put("/open-api/v1/data/table/columns").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    _column_info(
                        column_name="状态",
                        type="select",
                        options={
                            "options": [
                                {"label": "已批", "value": "已批", "color": "#35BD4B"},
                                {"label": "已拒绝", "value": "已拒绝"},
                            ]
                        },
                    )
                ),
            )
        )
        info = await client.kb_columns.update(
            table_key="tb_x",
            column_key="fld_x",
            options=ColumnOptions(
                options=[
                    ColumnOption(label="已批", value="已批", color="#35BD4B"),
                    ColumnOption(label="已拒绝", value="已拒绝"),
                ]
            ),
        )

        body = _body_of(route)
        assert body["options"] == {
            "options": [
                {"label": "已批", "value": "已批", "color": "#35BD4B"},
                {"label": "已拒绝", "value": "已拒绝"},
            ]
        }
        assert info.options is not None
        assert info.options.options[0].color == "#35BD4B"
        assert info.options.options[1].color is None
    await client.close()


@pytest.mark.asyncio
async def test_add_column_reference_mutex() -> None:
    client = _client()
    with pytest.raises(ValueError):
        await client.kb_columns.add(
            table_key="tb_x",
            column_name="ref",
            type=ColumnType.REFERENCE,
            reference_table_key="tb_y",
            reference_table_name="关联表",
        )
    await client.close()


@pytest.mark.asyncio
async def test_add_column_requires_table_id() -> None:
    client = _client()
    with pytest.raises(ValueError):
        await client.kb_columns.add(column_name="x", type=ColumnType.STRING)
    await client.close()


# --------------------------------------------------------------------------
# ColumnsAPI.update
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_update_column_requires_column_id() -> None:
    client = _client()
    with pytest.raises(ValueError):
        await client.kb_columns.update(table_key="tb_x", new_column_name="新名")
    await client.close()


@pytest.mark.asyncio
async def test_update_column_requires_updatable_field() -> None:
    client = _client()
    with pytest.raises(ValueError):
        await client.kb_columns.update(table_key="tb_x", column_key="fld_x")
    await client.close()


@pytest.mark.asyncio
async def test_update_column_rename() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.put("/open-api/v1/data/table/columns").mock(
            return_value=httpx.Response(200, json=_envelope(_column_info()))
        )
        await client.kb_columns.update(
            table_key="tb_x", column_key="fld_x", new_column_name="所属部门"
        )

        assert _body_of(route) == {
            "table_key": "tb_x",
            "column_key": "fld_x",
            "new_column_name": "所属部门",
        }
    await client.close()


# --------------------------------------------------------------------------
# ColumnsAPI.delete
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_delete_column() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.delete("/open-api/v1/data/table/columns").mock(
            return_value=httpx.Response(200, json=_envelope({"deleted": True}))
        )
        ok = await client.kb_columns.delete(table_key="tb_x", column_key="fld_x")

        assert ok is True
        assert _body_of(route) == {"table_key": "tb_x", "column_key": "fld_x"}
    await client.close()


# --------------------------------------------------------------------------
# error handling
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_table_name_exists_raises() -> None:
    """4134 = base_table_name_exists."""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/data/table").mock(
            return_value=httpx.Response(
                200, json={"code": 4134, "message": "base_table_name_exists", "data": None}
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.kb_tables.create(table_name="dup")
        assert exc.value.code == 4134
    await client.close()


@pytest.mark.asyncio
async def test_column_limit_exceeded_raises() -> None:
    """4139 = base_column_limit_exceeded."""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/data/table/columns").mock(
            return_value=httpx.Response(
                200, json={"code": 4139, "message": "base_column_limit_exceeded", "data": None}
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.kb_columns.add(
                table_key="tb_x", column_name="c", type=ColumnType.STRING
            )
        assert exc.value.code == 4139
    await client.close()


@pytest.mark.asyncio
async def test_http_401_raises() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.delete("/open-api/v1/data/table").mock(
            return_value=httpx.Response(
                401,
                json={"code": 4084, "message": "invalid_open_api_user_id", "data": None},
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.kb_tables.delete(table_key="tb_x")
        assert exc.value.status_code == 401
    await client.close()
