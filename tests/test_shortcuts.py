"""Tests for emoo.shortcuts (个人快捷方式 CRUD + 重排)."""

from typing import Any

import httpx
import pytest
import respx

from emoo import Emoo, EmooError
from emoo._base import OAUTH_TOKEN_PATH
from emoo.shortcuts import Shortcut
from tests.helpers import (
    BASE_URL,
    DEFAULT_USER_ID,
    body_of,
    envelope,
    make_emoo,
)


def _oauth_client() -> Emoo:
    return Emoo(base_url=BASE_URL, client_id="cid", client_secret="csecret", user_id=DEFAULT_USER_ID)


def _mock_token(router) -> None:
    router.get(OAUTH_TOKEN_PATH).mock(
        return_value=httpx.Response(
            200,
            json=envelope({"access_token": "tok_abc", "expires_in": 7200}),
        )
    )


def _shortcut(**over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "id": 11,
        "title": "Apifox 调试",
        "url": "http://open.emooai.com",
        "order": 3,
    }
    base.update(over)
    return base


# --------------------------------------------------------------------------
# ShortcutsAPI.list
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_basic() -> None:
    client = make_emoo()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.get("/open-api/v1/shortcut").mock(
            return_value=httpx.Response(
                200, json=envelope([_shortcut(), _shortcut(id=12, order=4)])
            )
        )
        result = await client.shortcuts.list()

        assert route.calls.last.request.method == "GET"
        assert len(result) == 2
        item: Shortcut = result[0]
        assert item.id == 11
        assert item.title == "Apifox 调试"
        assert item.url == "http://open.emooai.com"
        assert item.order == 3
    await client.close()


@pytest.mark.asyncio
async def test_list_empty() -> None:
    """无快捷方式时 data=[]（不报错）。"""
    client = make_emoo()
    with respx.mock(base_url=BASE_URL) as router:
        router.get("/open-api/v1/shortcut").mock(
            return_value=httpx.Response(200, json=envelope([]))
        )
        result = await client.shortcuts.list()

        assert result == []
    await client.close()


@pytest.mark.asyncio
async def test_list_injects_emoo_user_id() -> None:
    """私人数据接口：user 由 Emoo-User-Id header 决定，照常注入。"""
    client = _oauth_client()
    with respx.mock(base_url=BASE_URL) as router:
        _mock_token(router)
        route = router.get("/open-api/v1/shortcut").mock(
            return_value=httpx.Response(200, json=envelope([]))
        )
        await client.shortcuts.list()

        headers = route.calls.last.request.headers
        assert headers["Emoo-User-Id"] == DEFAULT_USER_ID
        assert headers["Authorization"] == "Bearer tok_abc"
    await client.close()


# --------------------------------------------------------------------------
# ShortcutsAPI.create
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_create_basic() -> None:
    client = make_emoo()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/shortcut").mock(
            return_value=httpx.Response(200, json=envelope(_shortcut()))
        )
        result = await client.shortcuts.create(
            title="Apifox 调试", url="http://open.emooai.com"
        )

        assert body_of(route) == {"title": "Apifox 调试", "url": "http://open.emooai.com"}
        assert isinstance(result, Shortcut)
        assert result.id == 11
    await client.close()


@pytest.mark.asyncio
async def test_create_custom_protocol_url() -> None:
    """url 不校验格式——自定义协议（feishu://）原样透传。"""
    client = make_emoo()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/shortcut").mock(
            return_value=httpx.Response(
                200, json=envelope(_shortcut(title="飞书", url="feishu://docs/home"))
            )
        )
        result = await client.shortcuts.create(title="飞书", url="feishu://docs/home")

        assert body_of(route) == {"title": "飞书", "url": "feishu://docs/home"}
        assert result.url == "feishu://docs/home"
    await client.close()


@pytest.mark.asyncio
async def test_open_mode_is_sent_only_when_given() -> None:
    """open_mode 传了才上送；不传时更新保留原打开方式，旧平台不返回时为 None。"""
    client = make_emoo()
    base = {"title": "Apifox 调试", "url": "http://open.emooai.com"}
    with respx.mock(base_url=BASE_URL) as router:
        create = router.post("/open-api/v1/shortcut").mock(
            return_value=httpx.Response(200, json=envelope(_shortcut(open_mode="builtin_browser")))
        )
        update = router.put("/open-api/v1/shortcut/11").mock(
            return_value=httpx.Response(200, json=envelope(_shortcut()))
        )
        created = await client.shortcuts.create(**base, open_mode="builtin_browser")
        assert body_of(create) == {**base, "open_mode": "builtin_browser"}
        assert created.open_mode == "builtin_browser"

        await client.shortcuts.update(11, **base, open_mode="new_window")
        assert body_of(update) == {**base, "open_mode": "new_window"}
        updated = await client.shortcuts.update(11, **base)
        assert body_of(update) == base
        assert updated.open_mode is None
    await client.close()


@pytest.mark.asyncio
async def test_create_limit_exceeded() -> None:
    """4113 data_limit_exceeded（已达 10 个上限，data.limit=10）。"""
    client = make_emoo()
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/shortcut").mock(
            return_value=httpx.Response(
                200,
                json={
                    "code": 4113,
                    "message": "data_limit_exceeded",
                    "data": {"limit": 10},
                },
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.shortcuts.create(title="x", url="http://x")
        assert exc.value.code == 4113
    await client.close()


@pytest.mark.asyncio
async def test_create_rejects_empty_title() -> None:
    client = make_emoo()
    with pytest.raises(ValueError):
        await client.shortcuts.create(title="  ", url="http://x")
    await client.close()


# --------------------------------------------------------------------------
# ShortcutsAPI.update
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_update_full_overwrite() -> None:
    """PUT 整体覆盖：title 和 url 都必填、都上送。"""
    client = make_emoo()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.put("/open-api/v1/shortcut/11").mock(
            return_value=httpx.Response(
                200,
                json=envelope(
                    _shortcut(title="OpenAPI 文档", url="https://open.emooai.com")
                ),
            )
        )
        result = await client.shortcuts.update(
            11, title="OpenAPI 文档", url="https://open.emooai.com"
        )

        assert body_of(route) == {
            "title": "OpenAPI 文档",
            "url": "https://open.emooai.com",
        }
        assert result.title == "OpenAPI 文档"
    await client.close()


@pytest.mark.asyncio
async def test_update_not_found() -> None:
    """4012 data_not_found（id 不存在或不属于当前用户）。"""
    client = make_emoo()
    with respx.mock(base_url=BASE_URL) as router:
        router.put("/open-api/v1/shortcut/999").mock(
            return_value=httpx.Response(
                200,
                json={"code": 4012, "message": "data_not_found", "data": None},
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.shortcuts.update(999, title="x", url="http://x")
        assert exc.value.code == 4012
    await client.close()


# --------------------------------------------------------------------------
# ShortcutsAPI.delete
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_delete() -> None:
    client = make_emoo()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.delete("/open-api/v1/shortcut/11").mock(
            return_value=httpx.Response(
                200, json=envelope({"shortcut_id": 11})
            )
        )
        await client.shortcuts.delete(11)

        assert route.calls.last.request.method == "DELETE"
    await client.close()


@pytest.mark.asyncio
async def test_delete_not_found() -> None:
    client = make_emoo()
    with respx.mock(base_url=BASE_URL) as router:
        router.delete("/open-api/v1/shortcut/999").mock(
            return_value=httpx.Response(
                200,
                json={"code": 4012, "message": "data_not_found", "data": None},
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.shortcuts.delete(999)
        assert exc.value.code == 4012
    await client.close()


# --------------------------------------------------------------------------
# ShortcutsAPI.reorder
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_reorder_returns_full_list() -> None:
    """重排成功返回重排后的全部快捷方式列表。"""
    client = make_emoo()
    reordered = [_shortcut(id=3, order=1), _shortcut(id=1, order=2), _shortcut(id=2, order=3)]
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/shortcut/order").mock(
            return_value=httpx.Response(200, json=envelope(reordered))
        )
        result = await client.shortcuts.reorder([3, 1, 2])

        assert body_of(route) == {"shortcut_ids": [3, 1, 2]}
        assert [item.id for item in result] == [3, 1, 2]
    await client.close()


@pytest.mark.asyncio
async def test_reorder_empty_array_allowed() -> None:
    """用户没有快捷方式时传空数组合法。"""
    client = make_emoo()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/shortcut/order").mock(
            return_value=httpx.Response(200, json=envelope([]))
        )
        result = await client.shortcuts.reorder([])

        assert body_of(route) == {"shortcut_ids": []}
        assert result == []
    await client.close()


@pytest.mark.asyncio
async def test_reorder_partial_set_rejected() -> None:
    """4015 invalid_params：少传/多传/重复都会被拒（data.reason 区分）。"""
    client = make_emoo()
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/shortcut/order").mock(
            return_value=httpx.Response(
                200,
                json={
                    "code": 4015,
                    "message": "invalid_params",
                    "data": {
                        "reason": "shortcut_ids_must_include_all",
                        "missing_ids": [2],
                    },
                },
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.shortcuts.reorder([1, 3])
        assert exc.value.code == 4015
    await client.close()


# --------------------------------------------------------------------------
# error handling
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_invalid_user_id_raises_http401() -> None:
    """4084 invalid_open_api_user_id（HTTP 401）。"""
    client = make_emoo()
    with respx.mock(base_url=BASE_URL) as router:
        router.get("/open-api/v1/shortcut").mock(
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
            await client.shortcuts.list()
        assert exc.value.status_code == 401
        assert exc.value.code == 4084
    await client.close()


@pytest.mark.asyncio
async def test_drf_validation_error_http400() -> None:
    """DRF 字段校验失败（HTTP 400 + code=400 validation_error）。"""
    client = make_emoo()
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/shortcut").mock(
            return_value=httpx.Response(
                400,
                json={
                    "code": 400,
                    "message": "validation_error",
                    "data": None,
                },
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.shortcuts.create(title="x" * 201, url="http://x")
        assert exc.value.status_code == 400
        assert exc.value.code == 400
    await client.close()
