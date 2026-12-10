"""emoo 通讯录 API（见 specs）。

按 swagger tag 拆两个 API class：
- `UsersAPI`：GET /ws-user/me 当前用户信息（首页外皮新增）
              / GET /ws-user 列表（query params 分页）
              / PUT /ws-user 批量更新
              / POST /ws-user/batch-get 批量按 open_id 查询
- `GroupsAPI`：GET 列表 / POST 创建 / PATCH 更新 / DELETE 删除 / POST batch-get
              + GET /members 成员列表 / POST /members 批量加入
              / DELETE /members/{open_id} 移除

三个特殊语义：
1. **PUT 批量更新用户**：响应 data 是**失败条目数组**，空数组=全部成功；
   单条 open_id 不存在不会返 4xxx，而是进入失败数组（failed_type=open_id_not_found）。
2. **PATCH 更新角色 group_desc 三态**（UNSET sentinel 处理）：
   - 不传（UNSET）=保持原值
   - None=清空描述（后端序列化为空串）
   - str=新描述
3. **batch-get 静默省略**：查不到 / 不属于当前 workspace 的 id 不在返回数组里，
   不报错；调用方用「请求集合 - 返回集合」推导缺失项。单次上限 100。

emoo 2026-08 契约变更：全部端点的参数校验失败（旧版 HTTP 200 + code=4015
invalid_params）统一改为 **HTTP 400 + body.code=400 validation_error**（DRF 层
校验）——两种形态都经 `_handle_response` 转成 `EmooError`，调用方无需区分。

`from __future__ import annotations` 让方法签名 annotation 延迟求值——两个 API
类都有名为 `list` 的方法，会让类 namespace 内 `list[...]` annotation 触发 TypeError。
"""

from __future__ import annotations

from typing import Any

from .._base import segment, UNSET
from .types import (
    CurrentUser,
    GroupListResult,
    GroupMembersResult,
    UpdateWsUserFailedItem,
    UpdateWsUserItem,
    UserListResult,
    WsGroupInfo,
    WsUserInfo,
)

__all__ = ["UsersAPI", "GroupsAPI"]

_WS_USER_PATH = "/open-api/v1/ws-user"
_WS_GROUPS_PATH = "/open-api/v1/ws-groups"
_BATCH_GET_MAX = 100


def _require_open_ids(
    open_ids: list[str], *, fn: str, max_n: int | None = None
) -> None:
    """批量 open_id 预校验：非空列表、每项非空字符串、不超过 max_n（API 上限）。"""
    if not open_ids:
        raise ValueError(f"{fn}: open_ids must be non-empty")
    if max_n is not None and len(open_ids) > max_n:
        raise ValueError(f"{fn}: at most {max_n} open_ids per call")
    for oid in open_ids:
        if not isinstance(oid, str) or not oid:
            raise ValueError(f"{fn}: each open_id must be a non-empty string")


def _require_group_ids(
    ws_group_ids: list[int], *, fn: str, max_n: int | None = None
) -> None:
    """批量 ws_group_id 预校验：非空列表、每项正整数、不超过 max_n（API 上限）。"""
    if not ws_group_ids:
        raise ValueError(f"{fn}: ws_group_ids must be non-empty")
    if max_n is not None and len(ws_group_ids) > max_n:
        raise ValueError(f"{fn}: at most {max_n} ids per call")
    for gid in ws_group_ids:
        if not isinstance(gid, int) or isinstance(gid, bool) or gid < 1:
            raise ValueError(f"{fn}: each id must be a positive integer")


class UsersAPI:
    """/open-api/v1/ws-user 端点（当前用户 + 用户列表 + 批量更新）。"""

    def __init__(self, request_fn) -> None:
        self._request = request_fn

    async def me(self) -> CurrentUser:
        """GET /ws-user/me — 当前用户信息（首页外皮顶栏头像/名字来源）。

        返回 `Emoo-User-Id` 对应用户的展示字段；仅需登录态，无需通讯录
        查看权限。`avatar_url` 为 7 天签名 URL，null 时按首字+哈希取色兜底。

        错误码：4084 invalid_open_api_user_id（未携带 Emoo-User-Id 或用户
        不在当前工作区）。
        """
        raw = await self._request("GET", f"{_WS_USER_PATH}/me")
        return CurrentUser.model_validate(raw)

    async def list(
        self,
        *,
        keyword: str | None = None,
        page_size: int = 50,
        current_page: int = 1,
    ) -> UserListResult:
        """GET /ws-user — 分页返回当前 workspace 用户列表。

        需要 WS_USER VIEW 权限。`keyword` 不传时返回全量分页。

        错误码：4006 workspace_not_found；4084 invalid_open_api_user_id。
        """
        params: dict[str, Any] = {
            "page_size": page_size,
            "current_page": current_page,
        }
        if keyword is not None:
            params["keyword"] = keyword
        raw = await self._request("GET", _WS_USER_PATH, params=params)
        return UserListResult.model_validate(raw)

    async def update(
        self,
        *,
        items: list[UpdateWsUserItem | dict[str, Any]],
    ) -> list[UpdateWsUserFailedItem]:
        """PUT /ws-user — 批量更新用户。

        请求体是数组，每条 open_id 必填非空。响应 data 是失败条目数组——
        **空数组=全部成功**；不会整体回滚，调用方需检查返回值是否为空。

        UpdateWsUserItem 实例走 model_dump(exclude_unset=True)，dict 原样透传。

        错误码：4006 workspace_not_found；HTTP 400 validation_error（含空 open_id
        或 items 非数组）；4084。单条 open_id 不存在→进入返回列表（不返 4xxx）。
        """
        body = [
            item.model_dump(exclude_unset=True)
            if isinstance(item, UpdateWsUserItem)
            else item
            for item in items
        ]
        raw = await self._request("PUT", _WS_USER_PATH, json=body)
        return [UpdateWsUserFailedItem.model_validate(item) for item in raw]

    async def batch_get(self, open_ids: list[str]) -> list[WsUserInfo]:
        """POST /ws-user/batch-get — 批量按 open_id 查询用户（1-100 个）。

        返回用户完整信息（结构同列表接口，含 ws_group_list），按请求顺序；
        重复 open_id 后端自动去重。**查不到 / 不属于当前 workspace 的静默省略**，
        不报错——调用方用「请求集合 - 返回集合」推导缺失项。

        错误码：4006 workspace_not_found；4084 invalid_open_api_user_id；
        HTTP 400 validation_error（open_ids 空 / 超 100 / 含空串——client 已预校验）。
        """
        _require_open_ids(open_ids, fn="UsersAPI.batch_get", max_n=_BATCH_GET_MAX)
        raw = await self._request(
            "POST", f"{_WS_USER_PATH}/batch-get", json={"open_ids": open_ids}
        )
        return [WsUserInfo.model_validate(item) for item in raw]


class GroupsAPI:
    """`/open-api/v1/ws-groups*` 端点（角色 CRUD + 成员管理）。"""

    def __init__(self, request_fn) -> None:
        self._request = request_fn

    async def list(
        self,
        *,
        keyword: str | None = None,
        page_size: int = 50,
        current_page: int = 1,
    ) -> GroupListResult:
        """GET /ws-groups — 分页查询角色列表（keyword 按 group_name 模糊）。"""
        params: dict[str, Any] = {
            "page_size": page_size,
            "current_page": current_page,
        }
        if keyword is not None:
            params["keyword"] = keyword
        raw = await self._request("GET", _WS_GROUPS_PATH, params=params)
        return GroupListResult.model_validate(raw)

    async def batch_get(self, ws_group_ids: list[int]) -> list[WsGroupInfo]:
        """POST /ws-groups/batch-get — 批量按 id 查询角色（1-100 个）。

        返回角色信息（结构同列表接口），按请求顺序；重复 id 后端自动去重。
        **查不到 / 不属于当前 workspace 的 id 静默省略**，不报错——调用方用
        「请求集合 - 返回集合」推导缺失项。典型场景：业务库存了 ws_group_id
        （表权限 audience / Agent scope），展示时批量解析成角色名。

        错误码：4084 invalid_open_api_user_id；HTTP 400 validation_error
        （ws_group_ids 空 / 超 100 / 含非正整数——client 已预校验）。
        """
        _require_group_ids(ws_group_ids, fn="GroupsAPI.batch_get", max_n=_BATCH_GET_MAX)
        raw = await self._request(
            "POST", f"{_WS_GROUPS_PATH}/batch-get", json={"ws_group_ids": ws_group_ids}
        )
        return [WsGroupInfo.model_validate(item) for item in raw]

    async def list_members(
        self,
        ws_group_id: int,
        *,
        page_size: int = 20,
        current_page: int = 1,
    ) -> GroupMembersResult:
        """GET /ws-groups/{id}/members — 分页查询角色成员。

        成员项是用户标准字段子集（无 ws_group_list）。只有角色名时先
        `list(keyword=...)` 解析出 id（角色名可改名，id 稳定）。

        错误码：4031 ws_group_not_found；4084 invalid_open_api_user_id。
        """
        raw = await self._request(
            "GET",
            f"{_WS_GROUPS_PATH}/{segment(ws_group_id)}/members",
            params={"page_size": page_size, "current_page": current_page},
        )
        return GroupMembersResult.model_validate(raw)

    async def create(
        self,
        *,
        group_name: str,
        group_desc: str | None = None,
    ) -> WsGroupInfo:
        """POST /ws-groups — 创建角色。group_name 在 workspace 内唯一。

        错误码：HTTP 400 validation_error（group_name 空/超长）；
        4029 ws_group_name_exists；4084。
        """
        if not group_name or not group_name.strip():
            raise ValueError("GroupsAPI.create: group_name must be non-empty")
        body: dict[str, Any] = {"group_name": group_name}
        if group_desc is not None:
            body["group_desc"] = group_desc
        raw = await self._request("POST", _WS_GROUPS_PATH, json=body)
        return WsGroupInfo.model_validate(raw)

    async def update(
        self,
        ws_group_id: int,
        *,
        group_name: str | None = None,
        group_desc: Any = UNSET,
    ) -> WsGroupInfo:
        """PATCH /ws-groups/{id} — 更新角色名/描述，至少传一项。

        `group_name`：None=不改；非空字符串=改名。
        `group_desc` 三态：
        - UNSET（默认）：不传，保持原值
        - None：清空描述（后端转空串）
        - str：新描述

        错误码：HTTP 400 validation_error（两项都没传 / group_name 空/超长）；
        4029 改名冲突；4031 ws_group_not_found；4084。
        """
        if group_name is None and group_desc is UNSET:
            raise ValueError(
                "GroupsAPI.update: require at least one of group_name or group_desc"
            )
        body: dict[str, Any] = {}
        if group_name is not None:
            body["group_name"] = group_name
        if group_desc is not UNSET:
            body["group_desc"] = group_desc
        raw = await self._request(
            "PATCH", f"{_WS_GROUPS_PATH}/{segment(ws_group_id)}", json=body
        )
        return WsGroupInfo.model_validate(raw)

    async def delete(self, ws_group_id: int) -> None:
        """DELETE /ws-groups/{id} — 物理删除角色。

        引用此角色的 Agent scope 会自动失效。
        错误码：4031 ws_group_not_found；4084。
        """
        await self._request("DELETE", f"{_WS_GROUPS_PATH}/{segment(ws_group_id)}")

    async def add_members(
        self,
        ws_group_id: int,
        *,
        open_ids: list[str],
    ) -> None:
        """POST /ws-groups/{id}/members — 批量加入成员。

        open_ids 必须非空，且每个不能是空字符串。

        错误码：4007 user_not_found；HTTP 400 validation_error（open_ids 空/
        含空串）；4031 ws_group_not_found；4084。
        """
        _require_open_ids(open_ids, fn="GroupsAPI.add_members")
        await self._request(
            "POST",
            f"{_WS_GROUPS_PATH}/{segment(ws_group_id)}/members",
            json={"open_ids": open_ids},
        )

    async def remove_member(
        self,
        ws_group_id: int,
        open_id: str,
    ) -> None:
        """DELETE /ws-groups/{id}/members/{open_id} — 移除单个成员。

        错误码：4007 user_not_found；4031 ws_group_not_found；4084。
        """
        await self._request(
            "DELETE",
            f"{_WS_GROUPS_PATH}/{segment(ws_group_id)}/members/{segment(open_id)}",
        )
