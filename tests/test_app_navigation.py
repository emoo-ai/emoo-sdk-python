"""工作区应用导航的请求字段和返回模型。"""

from typing import Any, get_args

import pytest
import respx

from emoo import Emoo, EmooError, describe
from emoo.app_navigation import AppNavigation, IconColor
from tests.helpers import BASE_URL, DEFAULT_USER_ID, body_of, envelope, make_emoo

PATH = "/open-api/v1/app-navigation"


def _item(**fields: Any) -> dict[str, Any]:
    return {
        "id": 17,
        "title": "采购台账",
        "url": "https://example.test/purchase",
        "group_name": "",
        "icon": "app-window",
        "icon_color": "default",
        "open_mode": "main",
        "is_active": True,
        "visible_to_all": True,
        "user_open_ids": [],
        "ws_group_ids": [],
        **fields,
    }


def test_icon_colors_match_openapi() -> None:
    schemas = describe("createAppNavigation")["components"]["schemas"]
    color = schemas["AppNavigationFields"]["properties"]["icon_color"]
    assert get_args(IconColor) == tuple(color["enum"])
    assert color["default"] == "default"


@pytest.mark.asyncio
async def test_legacy_response_does_not_confirm_requested_color() -> None:
    async with make_emoo() as api, respx.mock(base_url=BASE_URL) as router:
        row = _item()
        del row["icon_color"]
        router.get(f"{PATH}/17").respond(200, json=envelope(row))
        router.patch(f"{PATH}/17").respond(200, json=envelope(row))
        detail = await api.app_navigation.get(17)
        assert detail.icon_color is None
        updated = await api.app_navigation.update(17, icon_color="default")
        assert updated.icon_color is None


@pytest.mark.asyncio
async def test_list_includes_disabled_entries_in_server_order() -> None:
    async with make_emoo() as api, respx.mock(base_url=BASE_URL) as router:
        rows = [_item(is_active=False), _item(id=8, title="库存", icon_color="teal")]
        router.get(PATH).respond(200, json=envelope(rows))
        items = await api.app_navigation.list()
        assert all(isinstance(item, AppNavigation) for item in items)
        assert [item.model_dump() for item in items] == rows


@pytest.mark.asyncio
@pytest.mark.parametrize("options", [
    pytest.param({}, id="required-only"),
    pytest.param({
        "group_name": "供应链", "icon": "chart-bar", "icon_color": "indigo", "open_mode": "side",
        "is_active": False, "visible_to_all": False,
        "user_open_ids": ["open_buyer"], "ws_group_ids": [9],
    }, id="restricted"),
])
async def test_create_then_get_by_returned_id(options: dict[str, Any]) -> None:
    async with make_emoo() as api, respx.mock(base_url=BASE_URL) as router:
        fields = {"title": "采购台账", "url": "https://example.test/purchase", **options}
        row = _item(**fields)
        route = router.post(PATH).respond(200, json=envelope(row))
        router.get(f"{PATH}/17").respond(200, json=envelope(row))

        created = await api.app_navigation.create(**fields)
        assert route.calls.last.request.headers["Emoo-User-Id"] == DEFAULT_USER_ID
        assert body_of(route) == fields
        assert isinstance(created, AppNavigation) and created.id == 17
        detail = await api.app_navigation.get(created.id)
        assert detail == created
        assert detail.model_dump() == row


@pytest.mark.asyncio
@pytest.mark.parametrize("changes", [
    pytest.param({"url": "https://example.test/purchase/v2"}, id="url-only"),
    pytest.param({"icon_color": "mist"}, id="color-only"),
    pytest.param({"icon_color": "default"}, id="reset-color"),
    pytest.param({"visible_to_all": True}, id="everyone"),
    pytest.param({
        "title": "采购", "group_name": "采购部", "icon": "chart-bar", "open_mode": "new_window",
        "visible_to_all": False, "user_open_ids": ["buyer"], "ws_group_ids": [9],
    }, id="restricted"),
    pytest.param({
        "is_active": False, "group_name": "", "user_open_ids": [], "ws_group_ids": [],
    }, id="explicit-false-and-empty-values"),
])
async def test_update_sends_only_supplied_fields(changes: dict[str, Any]) -> None:
    async with make_emoo() as api, respx.mock(base_url=BASE_URL) as router:
        row = _item(icon_color="amber") | changes
        route = router.patch(f"{PATH}/17").respond(200, json=envelope(row))
        updated = await api.app_navigation.update(17, **changes)
        assert body_of(route) == changes
        assert isinstance(updated, AppNavigation)
        assert updated.model_dump() == row


@pytest.mark.asyncio
@pytest.mark.parametrize("changes", [
    pytest.param({}, id="empty-patch"),
    pytest.param({"title": " "}, id="blank-title"),
    pytest.param({"url": ""}, id="blank-url"),
    pytest.param({"icon_color": "#008800"}, id="invalid-color"),
])
async def test_invalid_update_fails_before_request(changes: dict[str, Any]) -> None:
    async with make_emoo() as api, respx.mock(base_url=BASE_URL) as router:
        with pytest.raises(ValueError):
            await api.app_navigation.update(17, **changes)
        assert not router.calls


@pytest.mark.asyncio
async def test_reorder_sends_all_ids_and_returns_grouped_order() -> None:
    async with make_emoo() as api, respx.mock(base_url=BASE_URL) as router:
        rows = [
            _item(group_name="供应链", icon_color="orange"),
            _item(id=9, group_name="供应链"),
            _item(id=8, is_active=False),
        ]
        route = router.put(f"{PATH}/order").respond(200, json=envelope(rows))
        items = await api.app_navigation.reorder([17, 8, 9])
        assert body_of(route) == {"ids": [17, 8, 9]}
        assert all(isinstance(item, AppNavigation) for item in items)
        assert [item.model_dump() for item in items] == rows


@pytest.mark.asyncio
async def test_delete_returns_none() -> None:
    async with make_emoo() as api, respx.mock(base_url=BASE_URL) as router:
        route = router.delete(f"{PATH}/17").respond(200, json=envelope({"id": 17}))
        assert await api.app_navigation.delete(17) is None
        assert route.call_count == 1


@pytest.mark.asyncio
async def test_api_key_call_uses_navigation_id_and_bound_identity() -> None:
    async with Emoo(BASE_URL, api_key="emoo_fixed") as api, respx.mock(base_url=BASE_URL) as router:
        route = router.patch(f"{PATH}/17").respond(200, json=envelope(_item(is_active=False)))
        row = await api.call("updateAppNavigation", path={"item_id": 17}, body={"is_active": False})
        assert "Emoo-User-Id" not in route.calls.last.request.headers
        assert body_of(route) == {"is_active": False}
        assert row == _item(is_active=False)


@pytest.mark.asyncio
async def test_non_admin_forbidden() -> None:
    async with make_emoo() as api, respx.mock(base_url=BASE_URL) as router:
        router.get(PATH).respond(403, json={"code": 403, "message": "forbidden", "data": None})
        with pytest.raises(EmooError) as exc:
            await api.app_navigation.list()
        assert exc.value.status_code == 403
        assert exc.value.code == 403
