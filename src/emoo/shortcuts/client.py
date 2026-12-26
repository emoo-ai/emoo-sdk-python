"""emoo 个人快捷方式 API（见 specs）。

`ShortcutsAPI` 挂在 `Emoo.shortcuts`：
- `list()`：GET /shortcut — 当前用户全部快捷方式（不分页，上限 10）
- `create()`：POST /shortcut — 创建，追加到末尾
- `update()`：PUT /shortcut/{id} — 整体覆盖 title/url（都必填，排序值不变）
- `delete()`：DELETE /shortcut/{id}
- `reorder()`：POST /shortcut/order — 重排，返回重排后的全量列表

特殊语义：
1. **私人数据**：只操作当前认证用户本人，不接受 user 标识入参——
   `Emoo-User-Id` header 照常由 `Emoo._request` 注入（agent 上下文 =
   webhook 用户、页面后端 = SSO 登录用户，各管各的）。
2. **上限 10 个**：create 超过返 4113 data_limit_exceeded（data.limit=10）。
3. **reorder 全量语义**：必须传该用户全部 shortcut_id 按新序排列，
   少传/多传/重复返 4015 invalid_params（data.reason=
   shortcut_ids_must_include_all / duplicate_shortcut_ids，含 missing_ids /
   extra_ids）；用户没有快捷方式时传空数组合法。
4. `url` 仅约束长度不校验格式，自定义协议（feishu://…）合法——client
   不做 URL 格式预校验。
"""

from __future__ import annotations

from .._base import segment
from .types import Shortcut, ShortcutOpenMode

__all__ = ["ShortcutsAPI"]

_SHORTCUT_PATH = "/open-api/v1/shortcut"


class ShortcutsAPI:
    """`/open-api/v1/shortcut*` 端点（个人主页快捷方式 CRUD + 重排）。"""

    def __init__(self, request_fn) -> None:
        self._request = request_fn

    async def list(self) -> list[Shortcut]:
        """GET /shortcut — 当前用户全部快捷方式，按 order,id 升序。

        不分页（上限 10 个）。错误码：4006 workspace_not_found；
        4084 invalid_open_api_user_id。
        """
        raw = await self._request("GET", _SHORTCUT_PATH)
        return [Shortcut.model_validate(item) for item in raw]

    async def create(
        self, *, title: str, url: str, icon_url: str | None = None,
        open_mode: ShortcutOpenMode | None = None,
    ) -> Shortcut:
        """POST /shortcut — 创建快捷方式，追加到列表末尾。

        open_mode 不传时为 new_window（新窗口），传 builtin_browser 用内置浏览器打开。
        每用户上限 10 个，超过返 4113 data_limit_exceeded（data.limit=10）。
        错误码：4006 workspace_not_found；4113；HTTP 400 validation_error
        （缺失/超长——title/url 已预校验非空，长度上限 server 侧把关）；
        4084 invalid_open_api_user_id。
        """
        if not title or not title.strip():
            raise ValueError("ShortcutsAPI.create: title must be non-empty")
        if not url or not url.strip():
            raise ValueError("ShortcutsAPI.create: url must be non-empty")
        body = {"title": title, "url": url}
        if icon_url is not None:
            body["icon_url"] = icon_url
        if open_mode is not None:
            body["open_mode"] = open_mode
        raw = await self._request("POST", _SHORTCUT_PATH, json=body)
        return Shortcut.model_validate(raw)

    async def update(
        self, shortcut_id: int, *, title: str, url: str, icon_url: str | None = None,
        open_mode: ShortcutOpenMode | None = None,
    ) -> Shortcut:
        """PUT /shortcut/{id} — 整体覆盖更新标题和链接（两者都必填）。

        icon_url 不传保留原图标，传空字符串清除。open_mode 不传保留原打开方式。
        排序值不受影响。错误码：4006 workspace_not_found；
        4012 data_not_found（id 不存在或不属于当前用户）；
        HTTP 400 validation_error；4084。
        """
        if not title or not title.strip():
            raise ValueError("ShortcutsAPI.update: title must be non-empty")
        if not url or not url.strip():
            raise ValueError("ShortcutsAPI.update: url must be non-empty")
        body = {"title": title, "url": url}
        if icon_url is not None:
            body["icon_url"] = icon_url
        if open_mode is not None:
            body["open_mode"] = open_mode
        raw = await self._request("PUT", f"{_SHORTCUT_PATH}/{segment(shortcut_id)}", json=body)
        return Shortcut.model_validate(raw)

    async def delete(self, shortcut_id: int) -> None:
        """DELETE /shortcut/{id} — 删除指定快捷方式。

        错误码：4006 workspace_not_found；4012 data_not_found
        （id 不存在或不属于当前用户）；4084。
        """
        await self._request("DELETE", f"{_SHORTCUT_PATH}/{segment(shortcut_id)}")

    async def reorder(self, shortcut_ids: list[int]) -> list[Shortcut]:
        """POST /shortcut/order — 重排，返回重排后的全部快捷方式列表。

        必须传当前用户在该工作区的**全部** shortcut_id 按新序排列；
        少传/多传/重复返 4015 invalid_params（data.reason=
        shortcut_ids_must_include_all / duplicate_shortcut_ids）。
        没有快捷方式时传空数组合法。错误码另含：4006；4084；
        HTTP 400 validation_error（含非正整数）。
        """
        raw = await self._request(
            "POST", f"{_SHORTCUT_PATH}/order", json={"shortcut_ids": shortcut_ids}
        )
        return [Shortcut.model_validate(item) for item in raw]
