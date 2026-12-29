"""emoo 通讯录 API（见 specs）。

- `UsersAPI` 支持当前用户、成员查询、加入、更新、启停、移出、设置工作区管理员和私有化密码重置。
- `GroupsAPI` 支持单个和批量角色管理，以及角色成员的查询、加入和移除。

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

from pydantic import BaseModel, SecretStr

from .._base import segment, UNSET
from .types import (
    CreateWsGroupRequest,
    CreateWsUserItem,
    CreateWsUserResult,
    CurrentUser,
    GroupListResult,
    GroupMembersResult,
    ResetWsUserPasswordRequest,
    UpdateWsGroupItem,
    UpdateWsUserFailedItem,
    UpdateWsUserItem,
    UserListResult,
    WsGroupInfo,
    WsUserField,
    WsUserInfo,
)

__all__ = ["UsersAPI", "GroupsAPI"]

_WS_USER_PATH = "/open-api/v1/ws-user"
_WS_GROUPS_PATH = "/open-api/v1/ws-groups"
_BATCH_MAX = 100


def _batch_body(items: list, model: type[BaseModel]) -> list[dict[str, Any]]:
    """保留显式 null 和省略字段的区别。模型中的密码仅在构造请求体时取原值。"""
    if not isinstance(items, list) or not 1 <= len(items) <= _BATCH_MAX:
        raise ValueError(f"items must contain 1 to {_BATCH_MAX} entries")
    body = []
    for item in items:
        if isinstance(item, model):
            item = item.model_dump(exclude_unset=True)
        if not isinstance(item, dict):
            raise ValueError(f"each item must be a {model.__name__} or dict")
        body.append({k: v.get_secret_value() if isinstance(v, SecretStr) else v for k, v in item.items()})
    return body


def _require_open_ids(
    open_ids: list[str], *, fn: str, max_n: int | None = None
) -> None:
    """批量 open_id 预校验：非空列表、每项非空字符串、不超过 max_n（API 上限）。"""
    if not open_ids or isinstance(open_ids, str):
        raise ValueError(f"{fn}: open_ids must be non-empty")
    if max_n is not None and len(open_ids) > max_n:
        raise ValueError(f"{fn}: at most {max_n} open_ids per call")
    for oid in open_ids:
        if not isinstance(oid, str) or not oid.strip():
            raise ValueError(f"{fn}: each open_id must be a non-empty string")


def _require_field_keys(keys: list[str]) -> None:
    if not isinstance(keys, list) or not keys or any(
        not isinstance(key, str) or not key.strip() or "," in key for key in keys
    ):
        raise ValueError("field_keys must be a non-empty list of field keys without commas")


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
    """用当前工作区的 open_id 操作成员。重置密码会影响平台账号的所有工作区。"""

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

    async def fields(self) -> list[WsUserField]:
        """查询当前工作区的花名册自定义字段定义。需要 WS_USER EDIT 权限。"""
        raw = await self._request("GET", f"{_WS_USER_PATH}/fields")
        return [WsUserField.model_validate(item) for item in raw]

    async def list(
        self,
        *,
        keyword: str | None = None,
        ws_user_type: int | None = None,
        page_size: int = 50,
        current_page: int = 1,
        field_keys: list[str] | None = None,
    ) -> UserListResult:
        """GET /ws-user — 分页返回当前 workspace 用户列表。

        需要 WS_USER VIEW 权限。ws_user_type 可与 keyword 组合，先筛选再分页。
        1 为普通成员，2 为管理员，3 为创建人。不传时包含所有类型。
        指定 field_keys 时另需 WS_USER EDIT 权限，成员的 custom_fields 只含所选字段。

        错误码：4006 workspace_not_found；4084 invalid_open_api_user_id。
        """
        params: dict[str, Any] = {
            "page_size": page_size,
            "current_page": current_page,
        }
        if keyword is not None:
            params["keyword"] = keyword
        if ws_user_type is not None:
            if type(ws_user_type) is not int or ws_user_type not in (1, 2, 3):
                raise ValueError("ws_user_type must be 1, 2 or 3")
            params["ws_user_type"] = ws_user_type
        if field_keys is not None:
            _require_field_keys(field_keys)
            params["field_keys"] = ",".join(field_keys)
        raw = await self._request("GET", _WS_USER_PATH, params=params)
        return UserListResult.model_validate(raw)

    async def create(
        self, *, items: list[CreateWsUserItem | dict[str, Any]],
    ) -> list[CreateWsUserResult]:
        """批量加入 1 至 100 人，按输入顺序逐项检查 code 和 open_id。

        SaaS 仅可加入已有账号。私有化可用 username 和 initial_password 建号。
        传 custom_fields 时另需 WS_USER EDIT 权限，新成员须填写全部必填字段。
        重试已有成员会返回原 open_id，保留资料、密码、角色和启用状态。
        """
        raw = await self._request("POST", _WS_USER_PATH, json=_batch_body(items, CreateWsUserItem))
        return [CreateWsUserResult.model_validate(item) for item in raw]

    async def enable(self, open_ids: list[str]) -> None:
        """批量启用工作区成员。平台账号的启用状态独立管理。"""
        _require_open_ids(open_ids, fn="UsersAPI.enable", max_n=_BATCH_MAX)
        await self._request("POST", f"{_WS_USER_PATH}/enable", json={"open_ids": open_ids})

    async def disable(self, open_ids: list[str]) -> None:
        """批量禁用当前工作区成员，保留资料和角色。禁止禁用自己或拥有者。"""
        _require_open_ids(open_ids, fn="UsersAPI.disable", max_n=_BATCH_MAX)
        await self._request("POST", f"{_WS_USER_PATH}/disable", json={"open_ids": open_ids})

    async def remove(self, open_ids: list[str]) -> None:
        """批量移出当前工作区，保留平台账号。禁止移出自己或拥有者。"""
        _require_open_ids(open_ids, fn="UsersAPI.remove", max_n=_BATCH_MAX)
        await self._request("DELETE", _WS_USER_PATH, json={"open_ids": open_ids})

    async def set_admin(self, open_id: str, *, is_admin: bool) -> None:
        """当前工作区创建人授予或撤销另一名成员的管理员权限。open_id 指定目标成员。"""
        _require_open_ids([open_id], fn="UsersAPI.set_admin")
        if not isinstance(is_admin, bool):
            raise ValueError("UsersAPI.set_admin: is_admin must be a boolean")
        await self._request(
            "PUT", f"{_WS_USER_PATH}/admin", json={"open_id": open_id, "is_admin": is_admin},
        )

    async def reset_password(self, open_id: str, *, new_password: str) -> None:
        """私有化管理员用本人 API Key 重置其他成员的平台密码，使其全部会话失效。"""
        _require_open_ids([open_id], fn="UsersAPI.reset_password")
        await self._request(
            "POST", f"{_WS_USER_PATH}/reset-password",
            json={"open_id": open_id, "new_password": new_password},
        )

    async def batch_reset_password(
        self, *, items: list[ResetWsUserPasswordRequest | dict[str, Any]],
    ) -> None:
        """按成员分别指定新密码。仅限私有化管理员本人 API Key，整批成功或失败。"""
        body = _batch_body(items, ResetWsUserPasswordRequest)
        ids = [item.get("open_id") for item in body]
        _require_open_ids(ids, fn="UsersAPI.batch_reset_password")
        if len(set(ids)) != len(ids):
            raise ValueError("UsersAPI.batch_reset_password: duplicate open_id")
        await self._request("POST", f"{_WS_USER_PATH}/batch-reset-password", json=body)

    async def update(
        self,
        *,
        items: list[UpdateWsUserItem | dict[str, Any]],
    ) -> list[UpdateWsUserFailedItem]:
        """PUT /ws-user — 批量更新用户。

        请求体是数组，每条 open_id 必填非空。响应 data 是失败条目数组——
        **空数组=全部成功**；不会整体回滚，调用方需检查返回值是否为空。

        UpdateWsUserItem 实例走 model_dump(exclude_unset=True)，dict 原样透传。
        custom_fields 只更新指定的 field_key，非必填项传 None 清空。
        选择字段传选项 value，附件传已确认的花名册 file_key，多值字段传列表。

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

    async def batch_get(
        self, open_ids: list[str], *, field_keys: list[str] | None = None,
    ) -> list[WsUserInfo]:
        """POST /ws-user/batch-get — 批量按 open_id 查询用户（1-100 个）。

        按请求顺序返回用户信息。传入 field_keys 时另需 WS_USER EDIT 权限，
        custom_fields 按字段键返回，未填写的值为 None。省略时不查询自定义字段。
        重复 open_id 后端自动去重。**查不到 / 不属于当前 workspace 的静默省略**，
        不报错——调用方用「请求集合 - 返回集合」推导缺失项。

        错误码：4006 workspace_not_found；4084 invalid_open_api_user_id；
        HTTP 400 validation_error（open_ids 空 / 超 100 / 含空串——client 已预校验）。
        """
        _require_open_ids(open_ids, fn="UsersAPI.batch_get", max_n=_BATCH_MAX)
        body = {"open_ids": open_ids}
        if field_keys is not None:
            _require_field_keys(field_keys)
            body["field_keys"] = field_keys
        raw = await self._request("POST", f"{_WS_USER_PATH}/batch-get", json=body)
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
        _require_group_ids(ws_group_ids, fn="GroupsAPI.batch_get", max_n=_BATCH_MAX)
        raw = await self._request(
            "POST", f"{_WS_GROUPS_PATH}/batch-get", json={"ws_group_ids": ws_group_ids}
        )
        return [WsGroupInfo.model_validate(item) for item in raw]

    async def batch_create(
        self, *, items: list[CreateWsGroupRequest | dict[str, Any]],
    ) -> list[WsGroupInfo]:
        """按输入顺序返回新角色。当前工作区内角色名冲突时整批失败。"""
        body = _batch_body(items, CreateWsGroupRequest)
        raw = await self._request("POST", f"{_WS_GROUPS_PATH}/batch-create", json=body)
        return [WsGroupInfo.model_validate(item) for item in raw]

    async def batch_update(
        self, *, items: list[UpdateWsGroupItem | dict[str, Any]],
    ) -> list[WsGroupInfo]:
        """按请求顺序更新角色。省略 group_desc 保留描述，传 None 或空串清空。"""
        body = _batch_body(items, UpdateWsGroupItem)
        ids = [item.get("ws_group_id") for item in body]
        _require_group_ids(ids, fn="GroupsAPI.batch_update")
        if len(set(ids)) != len(ids):
            raise ValueError("GroupsAPI.batch_update: duplicate ws_group_id")
        if any("group_name" not in item and "group_desc" not in item for item in body):
            raise ValueError("GroupsAPI.batch_update: require group_name or group_desc")
        raw = await self._request("POST", f"{_WS_GROUPS_PATH}/batch-update", json=body)
        return [WsGroupInfo.model_validate(item) for item in raw]

    async def batch_delete(self, ws_group_ids: list[int]) -> None:
        """删除 1 至 100 个角色。任一角色不属于当前工作区时整批失败。"""
        _require_group_ids(ws_group_ids, fn="GroupsAPI.batch_delete", max_n=_BATCH_MAX)
        await self._request("POST", f"{_WS_GROUPS_PATH}/batch-delete", json={"ws_group_ids": ws_group_ids})

    async def batch_remove_members(self, ws_group_id: int, *, open_ids: list[str]) -> None:
        """从角色移除成员，保留工作区成员。已不在此角色的工作区成员视为成功。"""
        _require_group_ids([ws_group_id], fn="GroupsAPI.batch_remove_members")
        _require_open_ids(open_ids, fn="GroupsAPI.batch_remove_members", max_n=_BATCH_MAX)
        await self._request(
            "POST", f"{_WS_GROUPS_PATH}/{segment(ws_group_id)}/batch-remove-members",
            json={"open_ids": open_ids},
        )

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
