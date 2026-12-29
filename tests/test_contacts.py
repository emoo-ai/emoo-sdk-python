"""Tests for emoo.contacts (ws_user + ws_group)."""

import time
import json
from typing import Any

import httpx
import pytest
import respx
from pydantic import ValidationError

from emoo import Emoo, EmooError, describe
from emoo.contacts import (
    CreateWsGroupRequest,
    CreateWsUserItem,
    CreateWsUserResult,
    GroupListResult,
    GroupMembersResult,
    ResetWsUserPasswordRequest,
    UpdateWsGroupItem,
    UpdateWsUserFailedItem,
    UpdateWsUserItem,
    UserListResult,
    WsGroupInfo,
    WsGroupMemberInfo,
    WsUserField,
    WsUserInfo,
)
from emoo.kb_tables import ColumnOptions, ColumnType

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


def _ws_user(**over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "open_id": "ou_xxx",
        "is_active": True,
        "workspace_id": 1,
        "ws_user_type": 1,
        "ws_username": "张三",
        "created_at": "2026-01-01T00:00:00Z",
        "updated_at": "2026-01-02T00:00:00Z",
        "ws_group_list": [
            {"id": 1, "group_name": "技术部", "workspace_id": 1}
        ],
        "email": "zhangsan@example.com",
        "mobile_num": "13800000001",
        "ext_info": None,
    }
    base.update(over)
    return base


def _ws_group(**over: Any) -> dict[str, Any]:
    # emoo OpenAPI 2026-07：WsGroupInfo 只返 id/group_name/group_desc/created_at
    # （旧版 swagger 还标了 workspace_id/updated_at/avatar_file_key，是文档错误）；
    # 2026-08 起新增 avatar_url（7 天签名 URL，无头像为空字符串）
    base: dict[str, Any] = {
        "id": 7,
        "group_name": "技术部",
        "group_desc": "技术部成员",
        "created_at": "2026-01-01T00:00:00Z",
    }
    base.update(over)
    return base


def _body_of(route) -> Any:
    return json.loads(route.calls.last.request.read().decode())


def _query_of(route) -> dict[str, str]:
    return dict(route.calls.last.request.url.params)


# --------------------------------------------------------------------------
# UsersAPI.list
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_users_list_default_pagination() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.get("/open-api/v1/ws-user").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    {
                        "total": 1,
                        "page_size": 50,
                        "current_page": 1,
                        "total_pages": 1,
                        "results": [_ws_user()],
                    }
                ),
            )
        )
        result = await client.ws_users.list()

        query = _query_of(route)
        assert query == {"page_size": "50", "current_page": "1"}
        assert isinstance(result, UserListResult)
        assert len(result.results) == 1
        user: WsUserInfo = result.results[0]
        assert user.open_id == "ou_xxx"
        assert user.ws_user_type == 1
        assert user.custom_fields is None
    await client.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("ws_user_type", [None, 1, 2, 3])
async def test_users_list_with_keyword_and_pagination(ws_user_type) -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.get("/open-api/v1/ws-user").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    {
                        "total": 0,
                        "page_size": 20,
                        "current_page": 2,
                        "total_pages": 0,
                        "results": [],
                    }
                ),
            )
        )
        await client.ws_users.list(keyword="张", ws_user_type=ws_user_type, page_size=20, current_page=2)

        expected = {"keyword": "张", "page_size": "20", "current_page": "2"}
        if ws_user_type is not None:
            expected["ws_user_type"] = str(ws_user_type)
        assert _query_of(route) == expected
    await client.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("value", [True, 0, 4, "2,3"])
async def test_users_list_rejects_invalid_type(value) -> None:
    client = _client()
    with respx.mock(), pytest.raises(ValueError, match="ws_user_type"):
        await client.ws_users.list(ws_user_type=value)
    await client.close()


@pytest.mark.asyncio
async def test_users_list_parses_nested_groups() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.get("/open-api/v1/ws-user").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    {
                        "total": 1,
                        "page_size": 50,
                        "current_page": 1,
                        "total_pages": 1,
                        "results": [_ws_user(ws_group_list=None, ext_info={"dept": "X"})],
                    }
                ),
            )
        )
        result = await client.ws_users.list()

        user = result.results[0]
        assert user.ws_group_list is None
        assert user.ext_info == {"dept": "X"}
    await client.close()


async def test_roster_fields_reuse_column_types_and_stable_option_values():
    definitions = [
        {"field_key": "city", "field_name": "办公地", "type": "select", "multiple": False,
         "required": True, "order": 1, "options": {"options": [
             {"value": "sh", "label": "上海"}, {"value": "bj", "label": "北京", "color": ""},
         ]}},
        {"field_key": "joined", "field_name": "入职日期", "type": "date", "multiple": False,
         "required": False, "order": 2, "options": None},
    ]
    async with _client() as client, respx.mock(base_url=BASE_URL) as router:
        route = router.get("/open-api/v1/ws-user/fields").respond(json=_envelope(definitions))
        city, joined = await client.ws_users.fields()
        assert route.calls.last.request.headers["Emoo-User-Id"] == DEFAULT_USER_ID
        assert isinstance(city, WsUserField) and city.type is ColumnType.SELECT
        assert isinstance(city.options, ColumnOptions)
        assert [(o.value, o.label, o.color) for o in city.options.options] == [
            ("sh", "上海", None), ("bj", "北京", ""),
        ]
        assert joined.field_key == "joined" and joined.options is None


async def test_roster_field_selection_uses_csv_for_list_and_array_for_batch():
    fields = {"skills": ["python", "sql"], "joined": None, "proof": [
        {"file_key": "roster_files/proof", "name": "proof.pdf", "size": 20, "url": "https://temp.test/doc"},
    ]}
    keys = list(fields)
    users = [_ws_user(custom_fields=fields)]
    async with _client() as client, respx.mock(base_url=BASE_URL) as router:
        page = router.get("/open-api/v1/ws-user").respond(json=_envelope({
            "total": 1, "page_size": 50, "current_page": 1, "total_pages": 1, "results": users,
        }))
        batch = router.post("/open-api/v1/ws-user/batch-get").respond(json=_envelope(users))
        result = await client.ws_users.list(field_keys=keys)
        members = await client.ws_users.batch_get(["ou_xxx"], field_keys=keys)
        assert _query_of(page)["field_keys"] == "skills,joined,proof"
        assert _body_of(batch) == {"open_ids": ["ou_xxx"], "field_keys": keys}
        assert members[0].custom_fields == result.results[0].custom_fields == fields
        assert "https://temp.test/doc" not in repr(result)


def test_invalid_roster_page_does_not_expose_field_values_in_error():
    user = _ws_user(custom_fields={"city": "PRIVATE_CITY"})
    del user["ws_user_type"]
    with pytest.raises(ValidationError, match="ws_user_type") as exc:
        UserListResult.model_validate({
            "total": 1, "page_size": 50, "current_page": 1, "total_pages": 1, "results": [user],
        })
    assert "PRIVATE_CITY" not in str(exc.value)


@pytest.mark.parametrize("keys", [[], [""], ["a", " "], ["a,b"], "abc", [None]])
async def test_reject_invalid_roster_field_keys_before_request(keys):
    async with _client() as client, respx.mock() as router:
        with pytest.raises(ValueError, match="field_keys"):
            await client.ws_users.list(field_keys=keys)
        with pytest.raises(ValueError, match="field_keys"):
            await client.ws_users.batch_get(["ou_xxx"], field_keys=keys)
        assert not router.calls


async def test_roster_patch_keeps_nulls_and_reports_invalid_member():
    rows = [
        {"open_id": "ou_a", "custom_fields": {"skills": ["python", "sql"], "joined": None,
                                             "proof": "roster_files/proof", "years": 0}},
        {"open_id": "ou_b", "custom_fields": {"city": "missing"}},
    ]
    async with _client() as client, respx.mock(base_url=BASE_URL) as router:
        route = router.put("/open-api/v1/ws-user").respond(json=_envelope([
            {"open_id": "ou_b", "failed_type": "invalid_custom_fields"},
        ]))
        failures = await client.ws_users.update(items=[UpdateWsUserItem(**rows[0]), rows[1]])
        assert _body_of(route) == rows
        assert [(f.open_id, f.failed_type) for f in failures] == [("ou_b", "invalid_custom_fields")]


# --------------------------------------------------------------------------
# UsersAPI.update
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_users_update_all_success() -> None:
    """全部成功 → 失败数组为空。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.put("/open-api/v1/ws-user").mock(
            return_value=httpx.Response(200, json=_envelope([]))
        )
        failures = await client.ws_users.update(
            items=[UpdateWsUserItem(open_id="ou_a", ws_username="张三")]
        )

        assert _body_of(route) == [
            {"open_id": "ou_a", "ws_username": "张三"}
        ]
        assert failures == []
    await client.close()


@pytest.mark.asyncio
async def test_users_update_partial_failure() -> None:
    """部分失败 → 失败数组含 failed_type=open_id_not_found。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.put("/open-api/v1/ws-user").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    [
                        {
                            "open_id": "ou_unknown",
                            "ws_username": "不存在的人",
                            "ext_info": None,
                            "failed_type": "open_id_not_found",
                        }
                    ]
                ),
            )
        )
        failures = await client.ws_users.update(
            items=[
                {"open_id": "ou_a", "ws_username": "张三"},
                {"open_id": "ou_unknown", "ws_username": "不存在的人"},
            ]
        )

        assert len(failures) == 1
        f: UpdateWsUserFailedItem = failures[0]
        assert f.open_id == "ou_unknown"
        assert f.failed_type == "open_id_not_found"
    await client.close()


@pytest.mark.asyncio
async def test_users_update_mixed_model_and_dict() -> None:
    """UpdateWsUserItem 走 exclude_unset；dict 原样透传。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.put("/open-api/v1/ws-user").mock(
            return_value=httpx.Response(200, json=_envelope([]))
        )
        await client.ws_users.update(
            items=[
                UpdateWsUserItem(open_id="ou_a"),  # 只传 open_id
                {"open_id": "ou_b", "ws_username": "李四", "ext_info": {"x": 1}},
            ]
        )

        assert _body_of(route) == [
            {"open_id": "ou_a"},  # exclude_unset: 没传的字段不带
            {"open_id": "ou_b", "ws_username": "李四", "ext_info": {"x": 1}},
        ]
    await client.close()


# --------------------------------------------------------------------------
# UsersAPI.batch_get
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_users_batch_get_partial_found() -> None:
    """查不到的 open_id 静默省略，命中的按请求顺序返回。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/ws-user/batch-get").mock(
            return_value=httpx.Response(
                200, json=_envelope([_ws_user(), _ws_user(open_id="ou_yyy")])
            )
        )
        users = await client.ws_users.batch_get(["ou_xxx", "ou_yyy", "ou_unknown"])

        assert _body_of(route) == {"open_ids": ["ou_xxx", "ou_yyy", "ou_unknown"]}
        assert [u.open_id for u in users] == ["ou_xxx", "ou_yyy"]
        assert all(isinstance(u, WsUserInfo) for u in users)
        assert "ou_unknown" not in {u.open_id for u in users}
    await client.close()


@pytest.mark.asyncio
async def test_users_batch_get_parses_avatar_url() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/ws-user/batch-get").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    [
                        _ws_user(username="zhangsan", avatar_url="https://cdn.emooai.com/a.png?sig=1"),
                        _ws_user(open_id="ou_nobody", avatar_url=""),
                    ]
                ),
            )
        )
        users = await client.ws_users.batch_get(["ou_xxx", "ou_nobody"])

        assert users[0].avatar_url == "https://cdn.emooai.com/a.png?sig=1"
        assert users[0].username == "zhangsan" and users[1].username is None
        assert users[1].avatar_url == ""  # 无头像 = 空字符串
    await client.close()


@pytest.mark.asyncio
async def test_users_batch_get_tolerates_deprecated_user_id() -> None:
    """user_id（平台全局 id）2026-11-24 起可选 + deprecated：emoo 带上时照常
    解析，新响应缺省也不报错——对外标识一律 open_id，勿新用 user_id。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/ws-user/batch-get").mock(
            return_value=httpx.Response(
                200,
                json=_envelope([_ws_user(user_id=42), _ws_user(open_id="ou_yyy")]),
            )
        )
        users = await client.ws_users.batch_get(["ou_xxx", "ou_yyy"])

        assert users[0].user_id == 42
        assert users[1].user_id is None
    await client.close()


@pytest.mark.asyncio
async def test_users_batch_get_rejects_empty() -> None:
    client = _client()
    with pytest.raises(ValueError):
        await client.ws_users.batch_get([])
    await client.close()


@pytest.mark.asyncio
async def test_users_batch_get_rejects_over_100() -> None:
    client = _client()
    with pytest.raises(ValueError):
        await client.ws_users.batch_get([f"ou_{i}" for i in range(101)])
    await client.close()


@pytest.mark.asyncio
async def test_users_batch_get_rejects_empty_string() -> None:
    client = _client()
    with pytest.raises(ValueError):
        await client.ws_users.batch_get(["ou_xxx", ""])
    await client.close()


# --------------------------------------------------------------------------
# GroupsAPI.list
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_groups_list_basic() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.get("/open-api/v1/ws-groups").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    {
                        "total": 1,
                        "page_size": 50,
                        "current_page": 1,
                        "total_pages": 1,
                        "results": [_ws_group()],
                    }
                ),
            )
        )
        result = await client.ws_groups.list(keyword="技术")

        query = _query_of(route)
        assert query == {"keyword": "技术", "page_size": "50", "current_page": "1"}
        assert isinstance(result, GroupListResult)
        assert result.results[0].group_name == "技术部"
    await client.close()


# --------------------------------------------------------------------------
# GroupsAPI.batch_get
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_groups_batch_get_partial_found() -> None:
    """查不到的 id 静默省略；WsGroupInfo 带新字段 avatar_url。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/ws-groups/batch-get").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    [
                        _ws_group(avatar_url="https://cdn.emooai.com/g.png?sig=1"),
                        _ws_group(
                            id=2,
                            group_name="产品部",
                            group_desc=None,
                            avatar_url="",
                        ),
                    ]
                ),
            )
        )
        groups = await client.ws_groups.batch_get([7, 2, 999])

        assert _body_of(route) == {"ws_group_ids": [7, 2, 999]}
        assert [g.id for g in groups] == [7, 2]  # 999 省略
        assert all(isinstance(g, WsGroupInfo) for g in groups)
        assert groups[0].avatar_url == "https://cdn.emooai.com/g.png?sig=1"
        assert groups[1].avatar_url == ""
    await client.close()


@pytest.mark.asyncio
async def test_groups_batch_get_rejects_empty() -> None:
    client = _client()
    with pytest.raises(ValueError):
        await client.ws_groups.batch_get([])
    await client.close()


@pytest.mark.asyncio
async def test_groups_batch_get_rejects_over_100() -> None:
    client = _client()
    with pytest.raises(ValueError):
        await client.ws_groups.batch_get(list(range(1, 102)))
    await client.close()


@pytest.mark.asyncio
async def test_groups_batch_get_rejects_non_positive() -> None:
    client = _client()
    with pytest.raises(ValueError):
        await client.ws_groups.batch_get([7, 0])
    await client.close()


# --------------------------------------------------------------------------
# GroupsAPI.list_members
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_groups_list_members() -> None:
    """成员项是用户字段子集（无 ws_group_list）。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.get("/open-api/v1/ws-groups/7/members").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    {
                        "total": 1,
                        "page_size": 20,
                        "current_page": 1,
                        "total_pages": 1,
                        "results": [
                            {
                                "open_id": "ou_xxx",
                                "username": "zhangsan",
                                "ws_username": "张三",
                                "ws_user_type": 1,
                                "is_active": True,
                                "email": "zhangsan@example.com",
                                "mobile_num": "13800000001",
                                "avatar_url": "https://cdn.emooai.com/u1.png?sig=1",
                            }
                        ],
                    }
                ),
            )
        )
        result = await client.ws_groups.list_members(7)

        query = _query_of(route)
        assert query == {"page_size": "20", "current_page": "1"}
        assert isinstance(result, GroupMembersResult)
        member: WsGroupMemberInfo = result.results[0]
        assert member.open_id == "ou_xxx"
        assert member.username == "zhangsan"
        assert member.ws_username == "张三"
        assert not hasattr(member, "ws_group_list")
    await client.close()


@pytest.mark.asyncio
async def test_groups_list_members_not_found() -> None:
    """4031 ws_group_not_found。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.get("/open-api/v1/ws-groups/9999/members").mock(
            return_value=httpx.Response(
                200,
                json={"code": 4031, "message": "ws_group_not_found", "data": None},
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.ws_groups.list_members(9999)
        assert exc.value.code == 4031
    await client.close()


async def test_create_members_keeps_per_item_results_and_uses_operator_identity():
    first = CreateWsUserItem(username="alice", initial_password="fixture-1", employee_no="E1",
                             ws_username="Alice", ws_group_ids=[7], ext_info={"team": "A"},
                             custom_fields={"city": "sh", "joined": "2026-01-01"})
    second = {"email": "member@example.com"}
    results = [{"code": 200, "open_id": "ou_a"}, {"code": 4007, "message": "user_not_found"}]
    async with _client() as client, respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/ws-user").respond(json=_envelope(results))
        added = await client.ws_users.create(items=[first, second])
        assert route.calls.last.request.headers["Emoo-User-Id"] == DEFAULT_USER_ID
        assert _body_of(route) == [
            {"username": "alice", "initial_password": "fixture-1", "employee_no": "E1",
             "ws_username": "Alice", "ws_group_ids": [7], "ext_info": {"team": "A"},
             "custom_fields": {"city": "sh", "joined": "2026-01-01"}},
            second,
        ]
        assert added == [CreateWsUserResult(**item) for item in results]


@pytest.mark.parametrize("action, method, suffix", [
    ("enable", "POST", "/enable"), ("disable", "POST", "/disable"), ("remove", "DELETE", ""),
])
async def test_member_lifecycle_sends_json_and_preserves_workspace_errors(action, method, suffix):
    async with _client() as client, respx.mock(base_url=BASE_URL) as router:
        route = router.route(method=method, url="/open-api/v1/ws-user" + suffix)
        route.respond(json=_envelope(None))
        change = getattr(client.ws_users, action)
        assert await change(open_ids=["ou_a", "ou_a"]) is None
        assert _body_of(route) == {"open_ids": ["ou_a", "ou_a"]}
        route.respond(json=_envelope(None, code=4007))
        with pytest.raises(EmooError) as error:
            await change(open_ids=["ou_a", "ou_missing"])
        assert error.value.code == 4007


@pytest.mark.parametrize("operation", [
    "listWsUserFields", "listWsUsers", "batchGetWsUsers", "updateWsUsers",
    "createWsUsers", "removeWsUsers", "enableWsUsers", "disableWsUsers", "setWsUserAdmin",
    "batchCreateWsGroups", "batchUpdateWsGroups", "batchDeleteWsGroups", "batchRemoveWsGroupMembers",
])
async def test_contact_operations_require_member_identity(operation):
    spec = describe(operation)
    assert spec["components"]["parameters"]["EmooUserId"]["name"] == "Emoo-User-Id"
    async with Emoo(BASE_URL, "client", "secret") as client, respx.mock() as router:
        path = {"ws_group_id": 7} if "{ws_group_id}" in spec["path"] else {}
        with pytest.raises(ValueError, match="as_user"):
            await client.call(operation, path=path)
        assert not router.calls


async def test_password_reset_requires_api_key_even_for_authorized_oauth_user():
    async with Emoo(BASE_URL, "client", "secret") as client, respx.mock() as router:
        user = client.as_user("ou_admin")
        for operation in ("resetWsUserPassword", "batchResetWsUserPasswords"):
            for caller in (client, user):
                with pytest.raises(ValueError, match="API Key"):
                    await caller.call(operation)
        with pytest.raises(ValueError, match="API Key"):
            await user.ws_users.reset_password("ou_a", new_password="fixture-2")
        assert not router.calls


@pytest.mark.parametrize("auth", ["oauth", "key"])
@pytest.mark.parametrize("is_admin", [True, False], ids=["grant", "revoke"])
async def test_set_admin_uses_operator_identity_and_targets_one_member(auth, is_admin):
    api = _client() if auth == "oauth" else Emoo(BASE_URL, api_key="emoo_fixed")
    async with api, respx.mock(base_url=BASE_URL) as router:
        route = router.put("/open-api/v1/ws-user/admin").respond(json=_envelope(None))
        assert await api.ws_users.set_admin("ou_a", is_admin=is_admin) is None
        assert _body_of(route) == {"open_id": "ou_a", "is_admin": is_admin}
        assert route.calls.last.request.headers.get("Emoo-User-Id") == (DEFAULT_USER_ID if auth == "oauth" else None)


@pytest.mark.parametrize("status, code", [(403, 403), (200, 4007), (200, 4264)],
                         ids=["forbidden", "unknown-member", "disabled-member"])
async def test_set_admin_propagates_permission_and_member_errors(status, code):
    async with Emoo(BASE_URL, api_key="emoo_fixed") as client, respx.mock(base_url=BASE_URL) as router:
        router.put("/open-api/v1/ws-user/admin").respond(status_code=status, json=_envelope(None, code=code))
        with pytest.raises(EmooError) as error:
            await client.ws_users.set_admin("ou_a", is_admin=True)
        assert error.value.code == code


@pytest.mark.parametrize("open_id, is_admin", [(" ", True), ("ou_a", "false"), ("ou_a", 1)])
async def test_set_admin_rejects_invalid_input_before_sending(open_id, is_admin):
    async with Emoo(BASE_URL, api_key="emoo_fixed") as client, respx.mock() as router:
        with pytest.raises(ValueError):
            await client.ws_users.set_admin(open_id, is_admin=is_admin)
        assert not router.calls


async def test_password_reset_single_and_batch_use_distinct_request_shapes():
    first = {"open_id": "ou_a", "new_password": "fixture-2"}
    second = {"open_id": "ou_b", "new_password": "fixture-3"}
    async with Emoo(BASE_URL, api_key="emoo_fixed") as client, respx.mock(base_url=BASE_URL) as router:
        single = router.post("/open-api/v1/ws-user/reset-password").respond(json=_envelope(None))
        batch = router.post("/open-api/v1/ws-user/batch-reset-password").respond(json=_envelope(None))
        assert await client.ws_users.reset_password(**first) is None
        assert await client.ws_users.batch_reset_password(items=[ResetWsUserPasswordRequest(**first), second]) is None
        assert _body_of(single) == first
        assert _body_of(batch) == [first, second]
        for route in (single, batch):
            assert route.call_count == 1
            assert "Emoo-User-Id" not in route.calls.last.request.headers


@pytest.mark.parametrize("model, password_field, other", [
    (CreateWsUserItem, "initial_password", "username"),
    (ResetWsUserPasswordRequest, "new_password", "open_id"),
])
def test_password_models_hide_values_in_repr_json_and_validation_errors(model, password_field, other):
    password = "sensitive-fixture"
    item = model(**{password_field: password, other: "member"})
    assert password not in repr(item) + str(item) + item.model_dump_json()
    with pytest.raises(ValueError) as error:
        model(**{password_field: {"invalid": password}, other: "member"})
    assert password not in str(error.value)


async def test_batch_group_creation_and_update_preserve_order_and_description_states():
    async with _client() as client, respx.mock(base_url=BASE_URL + "/open-api/v1") as router:
        groups = [_ws_group(id=7), _ws_group(id=2, group_name="产品部")]
        create = router.post("/ws-groups/batch-create").respond(json=_envelope(groups))
        requests = [{"group_name": "技术部", "group_desc": "技术部成员"}, {"group_name": "产品部"}]
        created = await client.ws_groups.batch_create(items=[CreateWsGroupRequest(**requests[0]), requests[1]])
        assert _body_of(create) == requests and [group.id for group in created] == [7, 2]

        updates = [{"ws_group_id": 7, "group_name": "研发部"}, {"ws_group_id": 2, "group_desc": None},
                   {"ws_group_id": 5, "group_desc": "新描述"}]
        changed = [_ws_group(id=7, group_name="研发部"), _ws_group(id=2, group_desc=""),
                   _ws_group(id=5, group_desc="新描述")]
        update = router.post("/ws-groups/batch-update").respond(json=_envelope(changed))
        result = await client.ws_groups.batch_update(items=[UpdateWsGroupItem(**row) for row in updates])
        assert _body_of(update) == updates
        assert result == [WsGroupInfo(**row) for row in changed]


async def test_batch_remove_members_and_delete_groups():
    async with _client() as client, respx.mock(base_url=BASE_URL + "/open-api/v1") as router:
        remove = router.post("/ws-groups/7/batch-remove-members").respond(json=_envelope(None))
        delete = router.post("/ws-groups/batch-delete").respond(json=_envelope(None))
        assert await client.ws_groups.batch_remove_members(7, open_ids=["ou_a", "ou_a"]) is None
        assert await client.ws_groups.batch_delete([7, 7, 2]) is None
        assert _body_of(remove) == {"open_ids": ["ou_a", "ou_a"]}
        assert _body_of(delete) == {"ws_group_ids": [7, 7, 2]}


async def test_invalid_contact_batches_rejected_before_request():
    async with Emoo(BASE_URL, api_key="emoo_fixed") as client, respx.mock() as router:
        groups, users = client.ws_groups, client.ws_users
        for method in (users.create, users.batch_reset_password, groups.batch_create, groups.batch_update):
            for batch in ([], [{}] * 101):
                with pytest.raises(ValueError, match="1 to 100"):
                    await method(items=batch)
        for method in (users.enable, users.disable, users.remove):
            with pytest.raises(ValueError):
                await method(["ou_a"] * 101)
        with pytest.raises(ValueError):
            await groups.batch_remove_members(7, open_ids=["ou_a"] * 101)
        with pytest.raises(ValueError):
            await groups.batch_delete([7] * 101)
        with pytest.raises(ValueError, match="duplicate"):
            await users.batch_reset_password(items=[{"open_id": "ou_a", "new_password": "fixture-4"}] * 2)
        with pytest.raises(ValueError, match="duplicate"):
            await groups.batch_update(items=[{"ws_group_id": 7, "group_desc": None}] * 2)
        with pytest.raises(ValueError, match="group_name"):
            await groups.batch_update(items=[{"ws_group_id": 7}])
        assert not router.calls


# --------------------------------------------------------------------------
# GroupsAPI.create
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_groups_create_basic() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/ws-groups").mock(
            return_value=httpx.Response(200, json=_envelope(_ws_group()))
        )
        result = await client.ws_groups.create(group_name="技术部")

        assert _body_of(route) == {"group_name": "技术部"}
        assert isinstance(result, WsGroupInfo)
        assert result.id == 7
    await client.close()


@pytest.mark.asyncio
async def test_groups_create_with_desc() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/ws-groups").mock(
            return_value=httpx.Response(200, json=_envelope(_ws_group()))
        )
        await client.ws_groups.create(group_name="技术部", group_desc="技术部成员")

        assert _body_of(route) == {
            "group_name": "技术部",
            "group_desc": "技术部成员",
        }
    await client.close()


@pytest.mark.asyncio
async def test_groups_create_rejects_empty_name() -> None:
    client = _client()
    with pytest.raises(ValueError):
        await client.ws_groups.create(group_name="   ")
    await client.close()


# --------------------------------------------------------------------------
# GroupsAPI.update（三态 group_desc）
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_groups_update_rename_only() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.patch("/open-api/v1/ws-groups/7").mock(
            return_value=httpx.Response(
                200, json=_envelope(_ws_group(group_name="技术部 v2"))
            )
        )
        result = await client.ws_groups.update(7, group_name="技术部 v2")

        assert _body_of(route) == {"group_name": "技术部 v2"}
        assert result.group_name == "技术部 v2"
    await client.close()


@pytest.mark.asyncio
async def test_groups_update_set_desc() -> None:
    """传 str → body 带具体描述。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.patch("/open-api/v1/ws-groups/7").mock(
            return_value=httpx.Response(200, json=_envelope(_ws_group()))
        )
        await client.ws_groups.update(7, group_desc="新描述")

        assert _body_of(route) == {"group_desc": "新描述"}
    await client.close()


@pytest.mark.asyncio
async def test_groups_update_clear_desc() -> None:
    """传 group_desc=None → body 带 null（清空语义，后端转空串）。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.patch("/open-api/v1/ws-groups/7").mock(
            return_value=httpx.Response(200, json=_envelope(_ws_group(group_desc="")))
        )
        await client.ws_groups.update(7, group_desc=None)

        assert _body_of(route) == {"group_desc": None}
    await client.close()


@pytest.mark.asyncio
async def test_groups_update_neither_raises() -> None:
    """group_name 和 group_desc 都没传 → ValueError。"""
    client = _client()
    with pytest.raises(ValueError):
        await client.ws_groups.update(7)
    await client.close()


# --------------------------------------------------------------------------
# GroupsAPI.delete
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_groups_delete() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.delete("/open-api/v1/ws-groups/7").mock(
            return_value=httpx.Response(200, json=_envelope(None))
        )
        result = await client.ws_groups.delete(7)

        assert result is None
        assert route.calls.last.request.method == "DELETE"
    await client.close()


# --------------------------------------------------------------------------
# GroupsAPI.add_members / remove_member
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_groups_add_members() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/ws-groups/7/members").mock(
            return_value=httpx.Response(200, json=_envelope(None))
        )
        await client.ws_groups.add_members(7, open_ids=["ou_abc", "ou_def"])

        assert _body_of(route) == {"open_ids": ["ou_abc", "ou_def"]}
    await client.close()


@pytest.mark.asyncio
async def test_groups_add_members_rejects_empty() -> None:
    client = _client()
    with pytest.raises(ValueError):
        await client.ws_groups.add_members(7, open_ids=[])
    await client.close()


@pytest.mark.asyncio
async def test_groups_add_members_rejects_empty_string() -> None:
    client = _client()
    with pytest.raises(ValueError):
        await client.ws_groups.add_members(7, open_ids=["ou_abc", ""])
    await client.close()


@pytest.mark.asyncio
async def test_groups_remove_member() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.delete("/open-api/v1/ws-groups/7/members/ou_abc").mock(
            return_value=httpx.Response(200, json=_envelope(None))
        )
        await client.ws_groups.remove_member(7, "ou_abc")

        assert route.calls.last.request.method == "DELETE"
        assert route.calls.last.request.url.path == "/open-api/v1/ws-groups/7/members/ou_abc"
    await client.close()


# --------------------------------------------------------------------------
# error handling
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_workspace_not_found_raises() -> None:
    """4006 workspace_not_found。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.get("/open-api/v1/ws-user").mock(
            return_value=httpx.Response(
                200,
                json={"code": 4006, "message": "workspace_not_found", "data": None},
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.ws_users.list()
        assert exc.value.code == 4006
    await client.close()


@pytest.mark.asyncio
async def test_ws_group_name_exists_raises() -> None:
    """4029 ws_group_name_exists（create 重名）。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/ws-groups").mock(
            return_value=httpx.Response(
                200,
                json={"code": 4029, "message": "ws_group_name_exists", "data": None},
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.ws_groups.create(group_name="技术部")
        assert exc.value.code == 4029
    await client.close()


@pytest.mark.asyncio
async def test_ws_group_not_found_raises() -> None:
    """4031 ws_group_not_found（delete 不存在的角色）。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.delete("/open-api/v1/ws-groups/9999").mock(
            return_value=httpx.Response(
                200,
                json={"code": 4031, "message": "ws_group_not_found", "data": None},
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.ws_groups.delete(9999)
        assert exc.value.code == 4031
    await client.close()


@pytest.mark.asyncio
async def test_user_not_found_raises() -> None:
    """4007 user_not_found（add_members 含不存在的 open_id）。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/ws-groups/7/members").mock(
            return_value=httpx.Response(
                200,
                json={"code": 4007, "message": "user_not_found", "data": None},
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.ws_groups.add_members(7, open_ids=["ou_unknown"])
        assert exc.value.code == 4007
    await client.close()


@pytest.mark.asyncio
async def test_invalid_user_id_raises_http401() -> None:
    """4084 invalid_open_api_user_id（HTTP 401）。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.get("/open-api/v1/ws-groups").mock(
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
            await client.ws_groups.list()
        assert exc.value.status_code == 401
        assert exc.value.code == 4084
    await client.close()


@pytest.mark.asyncio
async def test_batch_get_validation_error_http400() -> None:
    """emoo 2026-08 契约：参数校验失败 = HTTP 400 + body.code=400 validation_error
    → 经 _handle_response 转 EmooError（client 预校验拦不住的后端侧场景）。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/ws-user/batch-get").mock(
            return_value=httpx.Response(
                400,
                json={
                    "code": 400,
                    "message": "validation_error",
                    "data": {"open_ids": ["Ensure this field has at most 100 items."]},
                },
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.ws_users.batch_get(["ou_xxx"])
        assert exc.value.status_code == 400
        assert exc.value.code == 400
    await client.close()


# --------------------------------------------------------------------------
# GET /ws-user/me（当前用户信息，首页外皮新增）
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_me_returns_current_user() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.get("/open-api/v1/ws-user/me").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    {
                        "open_id": "ou_xxx",
                        "name": "张三",
                        "avatar_url": (
                            "https://cdn.emooai.com/avatar/u1.png"
                            "?X-Amz-Signature=xxx"
                        ),
                    }
                ),
            )
        )
        user = await client.ws_users.me()

        from emoo.contacts import CurrentUser

        assert isinstance(user, CurrentUser)
        assert user.open_id == "ou_xxx"
        assert user.name == "张三"
        assert user.avatar_url is not None
        assert route.called
    await client.close()


@pytest.mark.asyncio
async def test_me_null_avatar() -> None:
    """avatar_url 可为 null（调用方按首字+哈希取色兜底）。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.get("/open-api/v1/ws-user/me").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    {"open_id": "ou_yyy", "name": "李四", "avatar_url": None}
                ),
            )
        )
        user = await client.ws_users.me()
        assert user.avatar_url is None
    await client.close()


@pytest.mark.asyncio
async def test_me_user_not_in_workspace_4084() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.get("/open-api/v1/ws-user/me").mock(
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
            await client.ws_users.me()
        assert exc.value.code == 4084
    await client.close()
