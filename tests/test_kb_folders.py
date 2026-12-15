"""Tests for emoo.kb_folders (new namespace client, first swagger).

These double as the template for future swagger sub-API tests — respx mock
emoo OpenAPI, no real credentials needed.
"""

import time
import json
from typing import Any

import httpx
import pytest
import respx

from emoo import Emoo, EmooError
from emoo._base import OAUTH_TOKEN_PATH
from emoo.kb_folders import FolderItem, FolderItemType, FoldersAPI
from emoo.kb_folders.types import FolderActor

BASE_URL = "https://emoo.test"
DEFAULT_USER_ID = "ou_test_user"


def _client() -> Emoo:
    # 预填 token，不打 token 端点（token 获取/缓存流程由 kb_folders 专项测试覆盖）
    client = Emoo(base_url=BASE_URL, client_id="cid", client_secret="csecret", user_id=DEFAULT_USER_ID)
    client._session.token = "tok_fixed"
    client._session.expires = time.monotonic() + 3600
    return client


def _oauth_client() -> Emoo:
    return Emoo(
        base_url=BASE_URL, client_id="cid", client_secret="csecret", user_id=DEFAULT_USER_ID
    )


def _mock_token(router) -> None:
    router.get(OAUTH_TOKEN_PATH).mock(
        return_value=httpx.Response(
            200,
            json=_envelope({"access_token": "tok_abc", "expires_in": 7200}),
        )
    )


def _envelope(data: Any, code: int = 200) -> dict[str, Any]:
    return {"code": code, "message": "success", "data": data}


def _folder_info(**over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "id": 13,
        "ws_app_id": 1,
        "workspace_id": 1,
        "name": "客户管理",
        "parent_id": None,
        "created_by": 101,
        "created_at": "2026-07-15T10:00:00Z",
        "updated_by": 102,
        "updated_at": "2026-07-15T10:00:00Z",
        "order": 0,
    }
    base.update(over)
    return base


# --------------------------------------------------------------------------
# constructor & auth (base layer sanity)
# --------------------------------------------------------------------------


def test_constructor_requires_credentials() -> None:
    with pytest.raises(ValueError):
        Emoo(base_url=BASE_URL)


@pytest.mark.asyncio
async def test_user_id_header_set_from_client() -> None:
    """Emoo-User-Id 从 客户端 注入。"""
    client = _oauth_client()
    with respx.mock(base_url=BASE_URL) as router:
        _mock_token(router)
        route = router.get("/open-api/v1/data/folder/items").mock(
            return_value=httpx.Response(200, json=_envelope({"items": []}))
        )
        await client.kb_folders.list_items()

        assert route.calls.last.request.headers["emoo-user-id"] == DEFAULT_USER_ID
    await client.close()


# --------------------------------------------------------------------------
# create
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_create_root_folder_omits_parent_id() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/data/folder").mock(
            return_value=httpx.Response(200, json=_envelope(_folder_info(updated_by=None)))
        )
        info = await client.kb_folders.create(name="客户管理")

        body = json.loads(route.calls.last.request.read().decode())
        assert body == {"name": "客户管理"}
        assert info.id == 13
        assert info.name == "客户管理"
        assert info.created_by == 101
        assert info.updated_by is None
    await client.close()


@pytest.mark.asyncio
async def test_create_subfolder_sends_parent_id() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/data/folder").mock(
            return_value=httpx.Response(
                200, json=_envelope(_folder_info(name="VIP", parent_id=12))
            )
        )
        await client.kb_folders.create(name="VIP", parent_id=12)

        body = json.loads(route.calls.last.request.read().decode())
        assert body == {"name": "VIP", "parent_id": 12}
    await client.close()


# --------------------------------------------------------------------------
# update (PATCH semantics — parent_id three-state)
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_update_requires_name_or_parent_id() -> None:
    client = _client()
    with pytest.raises(ValueError):
        await client.kb_folders.update(folder_id=13)
    await client.close()


@pytest.mark.asyncio
async def test_update_rename_only_omits_parent_id() -> None:
    client = _client()
    actor = FolderActor(id="op_owner1", name="张三")
    with respx.mock(base_url=BASE_URL) as router:
        route = router.put("/open-api/v1/data/folder").mock(
            return_value=httpx.Response(
                200, json=_envelope(_folder_info(name="VIP 客户", created_by=actor.model_dump()))
            )
        )
        info = await client.kb_folders.update(folder_id=13, name="VIP 客户")

        body = json.loads(route.calls.last.request.read().decode())
        assert body == {"folder_id": 13, "name": "VIP 客户"}
        assert info.created_by == actor
        assert info.updated_by == 102
    await client.close()


@pytest.mark.asyncio
async def test_update_move_to_root_sends_null_parent_id() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.put("/open-api/v1/data/folder").mock(
            return_value=httpx.Response(200, json=_envelope(_folder_info(parent_id=None)))
        )
        await client.kb_folders.update(folder_id=13, parent_id=None)

        body = json.loads(route.calls.last.request.read().decode())
        assert body == {"folder_id": 13, "parent_id": None}
    await client.close()


@pytest.mark.asyncio
async def test_update_move_to_int_parent() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.put("/open-api/v1/data/folder").mock(
            return_value=httpx.Response(200, json=_envelope(_folder_info(parent_id=20)))
        )
        await client.kb_folders.update(folder_id=13, parent_id=20)

        body = json.loads(route.calls.last.request.read().decode())
        assert body == {"folder_id": 13, "parent_id": 20}
    await client.close()


# --------------------------------------------------------------------------
# delete
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_delete_returns_folder_id() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.delete("/open-api/v1/data/folder").mock(
            return_value=httpx.Response(200, json=_envelope({"folder_id": 13}))
        )
        deleted = await client.kb_folders.delete(folder_id=13)

        assert deleted == 13
        body = json.loads(route.calls.last.request.read().decode())
        assert body == {"folder_id": 13}
    await client.close()


# --------------------------------------------------------------------------
# list_items
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_items_no_folder_id_omits_query_param() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.get("/open-api/v1/data/folder/items").mock(
            return_value=httpx.Response(200, json=_envelope({"items": []}))
        )
        await client.kb_folders.list_items()

        assert "folder_id" not in route.calls.last.request.url.params
    await client.close()


@pytest.mark.asyncio
async def test_list_items_with_folder_id_sends_query_param() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.get("/open-api/v1/data/folder/items").mock(
            return_value=httpx.Response(200, json=_envelope({"items": []}))
        )
        await client.kb_folders.list_items(folder_id=13)

        assert route.calls.last.request.url.params["folder_id"] == "13"
    await client.close()


@pytest.mark.asyncio
async def test_list_items_parses_mixed_types() -> None:
    client = _client()
    items_payload = [
        {"type": "folder", "id": 21, "name": "VIP", "parent_id": 13},
        {"type": "table", "id": 100, "name": "客户表", "folder_id": 13, "table_key": "tb_x"},
        {"type": "document", "id": 200, "name": "合同", "folder_id": 13, "doc_key": "dc_y"},
    ]
    with respx.mock(base_url=BASE_URL) as router:
        router.get("/open-api/v1/data/folder/items").mock(
            return_value=httpx.Response(200, json=_envelope({"items": items_payload}))
        )
        items = await client.kb_folders.list_items(folder_id=13)

        assert len(items) == 3
        assert items[0].type is FolderItemType.FOLDER
        assert items[0].parent_id == 13
        assert items[1].type is FolderItemType.TABLE
        assert items[1].table_key == "tb_x"
        assert items[2].type is FolderItemType.DOCUMENT
        assert items[2].doc_key == "dc_y"
        assert items[2].file_size is None  # 旧版未返回该字段
    await client.close()


async def test_list_items_preserves_document_sizes() -> None:
    sizes = [None, 0, 204800]
    items = [
        {"type": "document", "id": i, "name": "报告", "file_size": size}
        for i, size in enumerate(sizes, start=1)
    ]
    async with _client() as client, respx.mock(base_url=BASE_URL) as router:
        router.get("/open-api/v1/data/folder/items").respond(200, json=_envelope({"items": items}))
        result = await client.kb_folders.list_items()
        assert [item.file_size for item in result] == sizes


# --------------------------------------------------------------------------
# error handling
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_business_error_code_raises() -> None:
    """4206 = base_folder_name_exists (same-name folder under same parent)."""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/data/folder").mock(
            return_value=httpx.Response(
                200, json={"code": 4206, "message": "base_folder_name_exists", "data": None}
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.kb_folders.create(name="dup")
        assert exc.value.code == 4206
    await client.close()


@pytest.mark.asyncio
async def test_http_401_raises() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/data/folder").mock(
            return_value=httpx.Response(
                401,
                json={"code": 4084, "message": "invalid_open_api_user_id", "data": None},
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.kb_folders.create(name="x")
        assert exc.value.status_code == 401
        assert exc.value.code == 4084
    await client.close()
