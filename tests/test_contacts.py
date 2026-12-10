"""Tests for emoo.contacts (ws_user + ws_group)."""

import time
import json
from typing import Any

import httpx
import pytest
import respx

from emoo import Emoo, EmooError
from emoo.contacts import (
    GroupListResult,
    GroupMembersResult,
    UpdateWsUserFailedItem,
    UpdateWsUserItem,
    UserListResult,
    WsGroupInfo,
    WsGroupMemberInfo,
    WsUserInfo,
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
    await client.close()


@pytest.mark.asyncio
async def test_users_list_with_keyword_and_pagination() -> None:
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
        await client.ws_users.list(keyword="张", page_size=20, current_page=2)

        query = _query_of(route)
        assert query == {"keyword": "张", "page_size": "20", "current_page": "2"}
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
                        _ws_user(
                            avatar_url="https://cdn.emooai.com/a.png?sig=1"
                        ),
                        _ws_user(open_id="ou_nobody", avatar_url=""),
                    ]
                ),
            )
        )
        users = await client.ws_users.batch_get(["ou_xxx", "ou_nobody"])

        assert users[0].avatar_url == "https://cdn.emooai.com/a.png?sig=1"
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
