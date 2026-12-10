"""Tests for emoo.apps (应用列表 + 文档组列表)."""

import time
import json
from typing import Any

import httpx
import pytest
import respx

from emoo import Emoo, EmooError
from emoo._base import OAUTH_TOKEN_PATH
from emoo.apps import DocGroupInfo, DocGroupListResult, WsAppInfo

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


def _ws_app(**over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "id": 1,
        "ws_app_key": "a1b2c3d4e5f6",
        "title": "飞书知识库",
        "doc_group_count": 12,
        "doc_count": 156,
    }
    base.update(over)
    return base


def _doc_group(**over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "id": 100,
        "app_group_id": "g1",
        "app_group_name": "产品文档",
        "app_group_desc": "产品相关文档",
        "url": "https://example.com/group/g1",
        "doc_count": 25,
        "created_at": "2026-01-01T00:00:00Z",
        "updated_at": "2026-01-15T00:00:00Z",
    }
    base.update(over)
    return base


def _query_of(route) -> dict[str, str]:
    return dict(route.calls.last.request.url.params)


# --------------------------------------------------------------------------
# AppsAPI.list_apps
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_apps_basic() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.get("/open-api/v1/apps").mock(
            return_value=httpx.Response(
                200, json=_envelope([_ws_app()])
            )
        )
        result = await client.apps.list_apps()

        assert route.calls.last.request.method == "GET"
        assert isinstance(result, list)
        assert len(result) == 1
        app: WsAppInfo = result[0]
        assert app.id == 1
        assert app.ws_app_key == "a1b2c3d4e5f6"
        assert app.title == "飞书知识库"
        assert app.doc_group_count == 12
        assert app.doc_count == 156
    await client.close()


@pytest.mark.asyncio
async def test_list_apps_empty_array() -> None:
    """无可见应用时 data=[]（不报错）。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.get("/open-api/v1/apps").mock(
            return_value=httpx.Response(200, json=_envelope([]))
        )
        result = await client.apps.list_apps()

        assert result == []
    await client.close()


@pytest.mark.asyncio
async def test_list_apps_missing_count_fields() -> None:
    """required 不含 doc_group_count/doc_count——后端某些场景可能不带。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.get("/open-api/v1/apps").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    [
                        {
                            "id": 2,
                            "ws_app_key": "k2",
                            "title": "Confluence",
                            # 不带 doc_group_count / doc_count
                        }
                    ]
                ),
            )
        )
        result = await client.apps.list_apps()

        app = result[0]
        assert app.doc_group_count is None
        assert app.doc_count is None
    await client.close()


@pytest.mark.asyncio
async def test_list_apps_injects_emoo_user_id() -> None:
    """OAuth 模式下注入 Emoo-User-Id（API Key 模式按 swagger 自动继承绑定用户）。"""
    client = _oauth_client()
    with respx.mock(base_url=BASE_URL) as router:
        _mock_token(router)
        route = router.get("/open-api/v1/apps").mock(
            return_value=httpx.Response(200, json=_envelope([]))
        )
        await client.apps.list_apps()

        headers = route.calls.last.request.headers
        assert headers["Emoo-User-Id"] == DEFAULT_USER_ID
        assert headers["Authorization"] == "Bearer tok_abc"
    await client.close()


# --------------------------------------------------------------------------
# AppsAPI.list_doc_groups
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_doc_groups_basic() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.get("/open-api/v1/app/a1b2c3d4e5f6/doc-groups").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    {
                        "total": 6,
                        "page_size": 100,
                        "current_page": 1,
                        "total_pages": 1,
                        "results": [_doc_group()],
                    }
                ),
            )
        )
        result = await client.apps.list_doc_groups("a1b2c3d4e5f6")

        query = _query_of(route)
        assert query == {"page_size": "100", "current_page": "1"}
        assert isinstance(result, DocGroupListResult)
        assert len(result.results) == 1
        group: DocGroupInfo = result.results[0]
        assert group.id == 100
        assert group.app_group_id == "g1"
        assert group.app_group_name == "产品文档"
        assert group.url == "https://example.com/group/g1"
        assert group.doc_count == 25
    await client.close()


@pytest.mark.asyncio
async def test_list_doc_groups_custom_pagination() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.get("/open-api/v1/app/fookey/doc-groups").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    {
                        "total": 0,
                        "page_size": 50,
                        "current_page": 2,
                        "total_pages": 0,
                        "results": [],
                    }
                ),
            )
        )
        result = await client.apps.list_doc_groups(
            "fookey", page_size=50, current_page=2
        )

        query = _query_of(route)
        assert query == {"page_size": "50", "current_page": "2"}
        assert result.results == []
    await client.close()


@pytest.mark.asyncio
async def test_list_doc_groups_minimal_payload() -> None:
    """DocGroupInfo 仅 required id + doc_count，其他 nullable 可缺失。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.get("/open-api/v1/app/k/doc-groups").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    {
                        "total": 1,
                        "page_size": 100,
                        "current_page": 1,
                        "total_pages": 1,
                        "results": [{"id": 5, "doc_count": 0}],
                    }
                ),
            )
        )
        result = await client.apps.list_doc_groups("k")

        group = result.results[0]
        assert group.id == 5
        assert group.doc_count == 0
        assert group.app_group_id is None
        assert group.app_group_name is None
        assert group.url is None
    await client.close()


@pytest.mark.asyncio
async def test_list_doc_groups_rejects_empty_key() -> None:
    client = _client()
    with pytest.raises(ValueError):
        await client.apps.list_doc_groups("   ")
    await client.close()


# --------------------------------------------------------------------------
# error handling
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_invalid_user_id_raises_http401() -> None:
    """4084 invalid_open_api_user_id（HTTP 401）。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.get("/open-api/v1/apps").mock(
            return_value=httpx.Response(
                401,
                json={
                    "code": 4084,
                    "message": "invalid_open_api_user_id",
                    "data": None,
                },
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.apps.list_apps()
        assert exc.value.status_code == 401
        assert exc.value.code == 4084
    await client.close()


@pytest.mark.asyncio
async def test_ws_app_not_found_raises() -> None:
    """4008 ws_app_not_found（ws_app_key 不存在）。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.get("/open-api/v1/app/ghost_key/doc-groups").mock(
            return_value=httpx.Response(
                200,
                json={
                    "code": 4008,
                    "message": "ws_app_not_found",
                    "data": None,
                },
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.apps.list_doc_groups("ghost_key")
        assert exc.value.code == 4008
    await client.close()


@pytest.mark.asyncio
async def test_permission_denied_raises() -> None:
    """4042 permission_denied（用户对该应用无可见权限）。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.get("/open-api/v1/app/secret_key/doc-groups").mock(
            return_value=httpx.Response(
                200,
                json={
                    "code": 4042,
                    "message": "permission_denied",
                    "data": None,
                },
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.apps.list_doc_groups("secret_key")
        assert exc.value.code == 4042
    await client.close()
