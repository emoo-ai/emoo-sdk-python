"""企业微信群聊的身份、请求字段和返回模型。"""

from typing import Any

import pytest
import respx

from emoo import Emoo, EmooError
from emoo.wecom import MemberSpec, Textcard
from tests.helpers import BASE_URL, DEFAULT_USER_ID, body_of, envelope, make_emoo

PATH = "/open-api/v1/wecom"
KEY = "9f2c0d1e2f3a4b5c6d7e8f9a0b1c2d3e"
SKIPPED = {"type": "open_id", "id": "ou_c", "name": "王五", "reason": "unbound"}
CREATED = {
    "group_key": KEY, "external_key": "erp:test:project:42:1", "created": True,
    "name": "华东仓改造", "member_count": 3, "skipped": [SKIPPED],
}


def service() -> Emoo:
    """不指定用户的 OAuth 应用客户端，后台任务用它调用。"""
    api = Emoo(BASE_URL, "cid", "csecret")
    api._session.token, api._session.expires = "tok_fixed", float("inf")
    return api


@pytest.mark.parametrize("client, user", [
    pytest.param(service, None, id="oauth-service"),
    pytest.param(make_emoo, DEFAULT_USER_ID, id="oauth-user"),
    pytest.param(lambda: Emoo(BASE_URL, api_key="emoo_fixed"), None, id="api-key"),
])
async def test_group_chat_calls_do_not_require_a_user(client, user) -> None:
    async with client() as api, respx.mock(base_url=BASE_URL) as router:
        route = router.get(f"{PATH}/group-chats/{KEY}").respond(200, json=envelope({
            "group_key": KEY, "external_key": "k", "name": "群", "status": "unavailable",
            "owner": None, "members": [], "created_at": "2026-12-24T04:35:28Z",
        }))
        chat = await api.wecom.get_group_chat(KEY)
        assert route.calls.last.request.headers.get("Emoo-User-Id") == user
        assert chat.status == "unavailable" and chat.owner is None and chat.created_at.year == 2026


async def test_status_explains_why_it_is_unavailable() -> None:
    async with service() as api, respx.mock(base_url=BASE_URL) as router:
        router.get(f"{PATH}/status").respond(200, json=envelope({
            "app_name": "助手", "checked_at": None,
            "directory": {"available": True, "reason": None, "message": None},
            "group_chat": {"available": False, "reason": "visible_range_not_all", "message": "可见范围不是全公司"},
        }))
        status = await api.wecom.status()
        assert status.directory.available and not status.group_chat.available
        assert status.group_chat.message == "可见范围不是全公司"


async def test_people_lookup() -> None:
    async with service() as api, respx.mock(base_url=BASE_URL) as router:
        resolve = router.post(f"{PATH}/members/resolve").respond(200, json=envelope([
            {"open_id": "ou_a", "name": "张三", "reachable": True, "reason": None},
            {"open_id": "ou_x", "name": None, "reachable": False, "reason": "not_in_workspace"},
        ]))
        router.get(f"{PATH}/departments").respond(200, json=envelope({
            "departments": [{"department_id": 1, "name": None, "parent_id": 0, "order": 100, "member_count": 2}],
            "ungrouped_count": 0, "synced_at": None,
        }))
        members = router.get(f"{PATH}/members").respond(200, json=envelope({
            "total": 1, "page_size": 20, "current_page": 1, "total_pages": 1,
            "results": [{"wecom_userid": "lisi", "name": "李四", "department_paths": [["公司"]], "open_id": None}],
        }))
        people = await api.wecom.resolve_members(["ou_a", "ou_x"])
        assert body_of(resolve) == {"open_ids": ["ou_a", "ou_x"]}
        assert [person.reachable for person in people] == [True, False]
        assert (await api.wecom.list_departments()).departments[0].name is None
        # 0 表示没归到任何部门的人，不能当成没传
        page = await api.wecom.list_members(department_id=0)
        assert dict(members.calls.last.request.url.params) == {"department_id": "0"}
        assert page.results[0].open_id is None


@pytest.mark.parametrize("members", [
    pytest.param({"open_ids": ["ou_b"], "ws_group_ids": [9]}, id="dict"),
    pytest.param(MemberSpec(open_ids=["ou_b"], ws_group_ids=[9]), id="model"),
])
async def test_create_sends_only_supplied_fields(members: Any) -> None:
    async with service() as api, respx.mock(base_url=BASE_URL) as router:
        route = router.post(f"{PATH}/group-chats").respond(200, json=envelope(CREATED))
        chat = await api.wecom.create_group_chat(
            external_key="erp:test:project:42:1", name="华东仓改造", owner_open_id="ou_a", members=members)
        assert body_of(route) == {
            "external_key": "erp:test:project:42:1", "name": "华东仓改造", "owner_open_id": "ou_a",
            "members": {"open_ids": ["ou_b"], "ws_group_ids": [9]},
        }
        assert chat.model_dump() == CREATED


async def test_removed_members_can_be_added_back_as_returned() -> None:
    async with service() as api, respx.mock(base_url=BASE_URL) as router:
        removed = {"open_ids": ["ou_a"], "wecom_userids": ["lisi"]}
        clear = router.post(f"{PATH}/group-chats/{KEY}/clear-members").respond(
            200, json=envelope({"removed": removed, "remaining_count": 0}))
        update = router.patch(f"{PATH}/group-chats/{KEY}").respond(
            200, json=envelope({"name": "群", "member_count": 2, "skipped": []}))
        result = await api.wecom.clear_group_chat_members(KEY, keep_owner=False)
        assert body_of(clear) == {"keep_owner": False} and result.remaining_count == 0
        await api.wecom.update_group_chat(KEY, add_members=result.removed, owner_open_id="ou_a")
        assert body_of(update) == {"add_members": removed, "owner_open_id": "ou_a"}
        await api.wecom.clear_group_chat_members(KEY)
        assert body_of(clear) == {"keep_owner": True}


@pytest.mark.parametrize("message", [
    pytest.param({"message_type": "textcard", "textcard": {"title": "t", "description": "d", "url": "https://example.com"}},
                 id="textcard"),
    pytest.param({"message_type": "text", "content": "请确认", "mention_all": True, "mention_open_ids": ["ou_a"]}, id="text"),
    pytest.param({"message_type": "markdown", "content": "**请确认**", "mention_wecom_userids": ["lisi"]}, id="markdown"),
])
async def test_send_message(message: dict[str, Any]) -> None:
    async with service() as api, respx.mock(base_url=BASE_URL) as router:
        route = router.post(f"{PATH}/group-chats/{KEY}/messages").respond(
            200, json=envelope({"status": "unknown", "duplicate": True, "skipped": [SKIPPED]}))
        arguments = dict(message)
        if "textcard" in arguments:
            arguments["textcard"] = Textcard(**arguments["textcard"])
        result = await api.wecom.send_message(KEY, message_key="project:42:started", **arguments)
        assert body_of(route) == {"message_key": "project:42:started", **message}
        assert (result.status, result.duplicate, result.skipped[0].reason) == ("unknown", True, "unbound")


@pytest.mark.parametrize("call", [
    pytest.param(lambda w: w.create_group_chat(external_key=" ", name="群", owner_open_id="a", members={}), id="blank-key"),
    pytest.param(lambda w: w.create_group_chat(external_key="k", name="群", members={}), id="no-owner"),
    pytest.param(lambda w: w.create_group_chat(
        external_key="k", name="群", owner_open_id="a", owner_wecom_userid="b", members={}), id="two-owners"),
    pytest.param(lambda w: w.update_group_chat(KEY), id="empty-update"),
    pytest.param(lambda w: w.send_message(KEY, message_key="", message_type="text", content="x"), id="blank-message-key"),
    pytest.param(lambda w: w.get_group_chat("../status"), id="path-escape"),
])
async def test_invalid_arguments_fail_before_request(call) -> None:
    async with service() as api, respx.mock(base_url=BASE_URL) as router:
        with pytest.raises(ValueError):
            await call(api.wecom)
        assert not router.calls


async def test_business_error_keeps_retry_hint() -> None:
    async with service() as api, respx.mock(base_url=BASE_URL) as router:
        data = {"reason": "rate_limited", "retryable": True, "errcode": 45009, "errmsg": "limit"}
        router.post(f"{PATH}/group-chats/{KEY}/messages").respond(
            200, json={"code": 4274, "message": "wecom_api_error", "data": data})
        with pytest.raises(EmooError) as exc:
            await api.wecom.send_message(KEY, message_key="k", message_type="text", content="x")
        assert exc.value.code == 4274 and exc.value.data == data
