import builtins
from typing import get_args

from .._base import require_nonempty, segment
from .types import AppNavigation, IconColor, OpenMode

_PATH = "/open-api/v1/app-navigation"


def _fields(**values: object) -> dict[str, object]:
    color = values.get("icon_color")
    if color is not None and color not in get_args(IconColor):
        raise ValueError("icon_color must be a preset icon color")
    return {key: value for key, value in values.items() if value is not None}


class AppNavigationAPI:
    """供工作区管理员和拥有者管理企业应用导航。"""

    def __init__(self, request_fn) -> None:
        self._request = request_fn

    async def list(self) -> builtins.list[AppNavigation]:
        """按配置顺序返回全部入口，包括已停用的入口。"""
        raw = await self._request("GET", _PATH)
        return [AppNavigation.model_validate(item) for item in raw]

    async def get(self, item_id: int) -> AppNavigation:
        """按企业管理页面显示的 ID 查询入口。"""
        raw = await self._request("GET", f"{_PATH}/{segment(item_id)}")
        return AppNavigation.model_validate(raw)

    async def create(
        self,
        *,
        title: str,
        url: str,
        group_name: str | None = None,
        icon: str | None = None,
        icon_color: IconColor | None = None,
        open_mode: OpenMode | None = None,
        is_active: bool | None = None,
        visible_to_all: bool | None = None,
        user_open_ids: builtins.list[str] | None = None,
        ws_group_ids: builtins.list[int] | None = None,
    ) -> AppNavigation:
        """每次调用均新建入口。省略 icon_color 时使用默认灰色。保存返回的 id 供后续更新。"""
        require_nonempty(title, field="title", fn="AppNavigationAPI.create")
        require_nonempty(url, field="url", fn="AppNavigationAPI.create")
        body = _fields(
            title=title, url=url, group_name=group_name, icon=icon, icon_color=icon_color,
            open_mode=open_mode, is_active=is_active, visible_to_all=visible_to_all,
            user_open_ids=user_open_ids, ws_group_ids=ws_group_ids,
        )
        raw = await self._request("POST", _PATH, json=body)
        return AppNavigation.model_validate(raw)

    async def update(
        self,
        item_id: int,
        *,
        title: str | None = None,
        url: str | None = None,
        group_name: str | None = None,
        icon: str | None = None,
        icon_color: IconColor | None = None,
        open_mode: OpenMode | None = None,
        is_active: bool | None = None,
        visible_to_all: bool | None = None,
        user_open_ids: builtins.list[str] | None = None,
        ws_group_ids: builtins.list[int] | None = None,
    ) -> AppNavigation:
        """仅更新提交的字段。icon_color 传 default 可恢复默认灰色。成员和角色列表分别替换，全员可见会清空两者。"""
        if title is not None:
            require_nonempty(title, field="title", fn="AppNavigationAPI.update")
        if url is not None:
            require_nonempty(url, field="url", fn="AppNavigationAPI.update")
        body = _fields(
            title=title, url=url, group_name=group_name, icon=icon, icon_color=icon_color,
            open_mode=open_mode, is_active=is_active, visible_to_all=visible_to_all,
            user_open_ids=user_open_ids, ws_group_ids=ws_group_ids,
        )
        if not body:
            raise ValueError("AppNavigationAPI.update requires at least one field")
        raw = await self._request("PATCH", f"{_PATH}/{segment(item_id)}", json=body)
        return AppNavigation.model_validate(raw)

    async def delete(self, item_id: int) -> None:
        """按 ID 删除当前工作区的入口。"""
        await self._request("DELETE", f"{_PATH}/{segment(item_id)}")

    async def reorder(self, ids: builtins.list[int]) -> builtins.list[AppNavigation]:
        """传入全部入口 ID（含已停用的入口），返回服务端分组排序后的列表。"""
        raw = await self._request("PUT", f"{_PATH}/order", json={"ids": ids})
        return [AppNavigation.model_validate(item) for item in raw]
