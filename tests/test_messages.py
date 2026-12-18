"""Tests for emoo.messages (消息推送 normal/agent，工作项 v2.4.0)。"""

import time
import json
from datetime import datetime, timezone
from typing import Any

import httpx
import pytest
import respx
from pydantic import ValidationError

from emoo import Emoo, EmooError
from emoo.messages import PushResult
from emoo.file_delivery import MAX_FILES_PER_MESSAGE, FileDelivery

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


def _body_of(route) -> dict[str, Any]:
    return json.loads(route.calls.last.request.read().decode())


# --------------------------------------------------------------------------
# push_normal
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_push_normal_minimal() -> None:
    """只传必填字段 → body 不带 from_image_url/detail_link/emoo_user_id。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/message").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    {"item_id": 1001, "chat_id": None, "chat_message_id": None}
                ),
            )
        )
        result = await client.messages.push_normal(
            content="您有一条新通知",
            from_title="系统通知",
        )

        assert _body_of(route) == {
            "message_type": "normal",
            "content": "您有一条新通知",
            "normal_message_info": {"from_title": "系统通知"},
        }
        assert isinstance(result, PushResult)
        assert result.item_id == 1001
        assert result.chat_id is None
        assert result.chat_message_id is None
    await client.close()


@pytest.mark.asyncio
async def test_push_normal_with_all_optional() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/message").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    {"item_id": 1002, "chat_id": None, "chat_message_id": None}
                ),
            )
        )
        await client.messages.push_normal(
            content="通知",
            from_title="系统通知",
            from_image_url="https://x/logo.png",
            detail_link="https://x/detail",
            emoo_user_id="ou_target",
        )

        body = _body_of(route)
        assert body["emoo_user_id"] == "ou_target"
        assert body["normal_message_info"] == {
            "from_title": "系统通知",
            "from_image_url": "https://x/logo.png",
            "detail_link": "https://x/detail",
        }
    await client.close()


@pytest.mark.asyncio
async def test_push_normal_rejects_empty_content() -> None:
    client = _client()
    with pytest.raises(ValueError):
        await client.messages.push_normal(content="   ", from_title="系统")
    await client.close()


@pytest.mark.asyncio
async def test_push_normal_rejects_empty_from_title() -> None:
    client = _client()
    with pytest.raises(ValueError):
        await client.messages.push_normal(content="x", from_title="")
    await client.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("message_type", ["normal", "agent"])
async def test_push_preserves_long_markdown(message_type) -> None:
    """单条推送完整传递长正文，不剥离 Markdown、不裁剪、不添格式字段。"""
    content = (
        "### 审批详情\n\n- 金额：**1,280 元**\n\n"
        "| 项目 | 金额 |\n| --- | --- |\n| 差旅 | 1,280 元 |\n\n"
        "> 请核对凭证。\n\n```text\n保留原始换行\n```\n\n"
        "[查看凭证](https://oa.example.com/expense/8821)\n\n"
        + "审批明细😀\n" * 1000 + "\n**正文结尾**\n"
    )
    client = _client()
    try:
        with respx.mock(base_url=BASE_URL) as router:
            route = router.post("/open-api/v1/message").mock(
                return_value=httpx.Response(200, json=_envelope(
                    {"item_id": 1001, "chat_id": None, "chat_message_id": None}
                ))
            )
            if message_type == "normal":
                await client.messages.push_normal(content=content, from_title="审批系统")
                info = {"normal_message_info": {"from_title": "审批系统"}}
            else:
                await client.messages.push_agent(content=content, ws_agent_key="agent_x")
                info = {"agent_message_info": {"ws_agent_key": "agent_x"}}
            assert _body_of(route) == {
                "message_type": message_type, "content": content, **info,
            }
    finally:
        await client.close()


# --------------------------------------------------------------------------
# push_agent
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_push_agent_minimal() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/message").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    {"item_id": 2001, "chat_id": 200, "chat_message_id": 300}
                ),
            )
        )
        result = await client.messages.push_agent(
            content="任务已完成",
            ws_agent_key="agent_xxx",
        )

        assert _body_of(route) == {
            "message_type": "agent",
            "content": "任务已完成",
            "agent_message_info": {"ws_agent_key": "agent_xxx"},
        }
        assert result.item_id == 2001
        assert result.chat_id == 200
        assert result.chat_message_id == 300
    await client.close()


@pytest.mark.asyncio
async def test_push_agent_with_chat_id() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/message").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    {"item_id": 2002, "chat_id": 999, "chat_message_id": 301}
                ),
            )
        )
        await client.messages.push_agent(
            content="继续对话",
            ws_agent_key="agent_xxx",
            chat_id=999,
            emoo_user_id="ou_target",
        )

        body = _body_of(route)
        assert body["emoo_user_id"] == "ou_target"
        # v2.1.0：chat_id 是 integer，序列化为 int（str 传入也收口成 int）
        assert body["agent_message_info"] == {
            "ws_agent_key": "agent_xxx",
            "chat_id": 999,
        }
    await client.close()


@pytest.mark.asyncio
async def test_push_agent_title_names_new_chat() -> None:
    """v2.7.0：title 进 agent_message_info（去首尾空白），是 emoo 新建会话的标题；
    带 chat_id 时照带（emoo 忽略），调用方无需按有无会话分叉。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/message").mock(
            return_value=httpx.Response(
                200,
                json=_envelope({"item_id": 2003, "chat_id": 42, "chat_message_id": 302}),
            )
        )
        await client.messages.push_agent(
            content="线上新注册工作区「云杉科技」待处理",
            ws_agent_key="agent_xxx",
            chat_id=42,
            title="  新工作区线索：云杉科技  ",
        )
        assert _body_of(route)["agent_message_info"] == {
            "ws_agent_key": "agent_xxx",
            "chat_id": 42,
            "title": "新工作区线索：云杉科技",
        }
    await client.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("title", [None, "", "   "])
async def test_push_agent_blank_title_omitted(title) -> None:
    """不传 / 空白 title：请求体不带该键（emoo 拒收空白串），由 emoo 用正文截断。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/message").mock(
            return_value=httpx.Response(
                200, json=_envelope({"item_id": 1, "chat_id": 2, "chat_message_id": 3}),
            )
        )
        await client.messages.push_agent(
            content="任务已完成", ws_agent_key="agent_xxx", title=title,
        )
        assert _body_of(route)["agent_message_info"] == {"ws_agent_key": "agent_xxx"}
    await client.close()


@pytest.mark.asyncio
async def test_push_agent_rejects_overlong_title() -> None:
    """title > 200 本地 ValueError（emoo 整条拒收），不发请求。"""
    client = _client()
    # 不注册路由：真发了请求会以 respx not mocked 失败，比注册后未被调用更直接
    with respx.mock(base_url=BASE_URL) as router:
        with pytest.raises(ValueError, match="title 超长"):
            await client.messages.push_agent(content="x", ws_agent_key="agent_x", title="标" * 201)
        assert not router.calls
    await client.close()


@pytest.mark.asyncio
async def test_push_agent_rejects_empty_ws_agent_key() -> None:
    client = _client()
    with pytest.raises(ValueError):
        await client.messages.push_agent(content="x", ws_agent_key="")
    await client.close()


@pytest.mark.asyncio
async def test_push_agent_rejects_empty_content() -> None:
    client = _client()
    with pytest.raises(ValueError):
        await client.messages.push_agent(content="", ws_agent_key="agent_x")
    await client.close()


# --------------------------------------------------------------------------
# 交付文件（emoo 2026-11-25）：files 与 content 至少一项，只发文件时不传 content
# --------------------------------------------------------------------------


async def _push(client: Emoo, message_type: str, **kw) -> PushResult:
    """normal / agent 两支共用入参，差异只在各自的 message_info 必填字段。"""
    if message_type == "normal":
        return await client.messages.push_normal(from_title="系统通知", **kw)
    return await client.messages.push_agent(ws_agent_key="agent_x", **kw)


def _info(message_type: str) -> dict[str, Any]:
    if message_type == "normal":
        return {"normal_message_info": {"from_title": "系统通知"}}
    return {"agent_message_info": {"ws_agent_key": "agent_x"}}


@pytest.mark.asyncio
@pytest.mark.parametrize("message_type", ["normal", "agent"])
async def test_push_with_content_and_files(message_type) -> None:
    """正文 + 文件：files 随 body 发出；映射入参同样清洗展示名、同 key 去重。"""
    client = _client()
    try:
        with respx.mock(base_url=BASE_URL) as router:
            route = router.post("/open-api/v1/message").mock(
                return_value=httpx.Response(200, json=_envelope(
                    {"item_id": 3001, "chat_id": None, "chat_message_id": None}
                ))
            )
            await _push(
                client, message_type, content="交接包见附件",
                files=[
                    {"file_key": "fk_zip", "file_name": "out/报销交接包.zip"},
                    FileDelivery(file_key="fk_pdf"),
                    {"file_key": "fk_zip", "file_name": "重复.zip"},
                ],
            )
            assert _body_of(route) == {
                "message_type": message_type,
                "content": "交接包见附件",
                **_info(message_type),
                "files": [
                    {"file_key": "fk_zip", "file_name": "报销交接包.zip"},
                    {"file_key": "fk_pdf"},
                ],
            }
    finally:
        await client.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("message_type", ["normal", "agent"])
@pytest.mark.parametrize("content", [None, "", "   "])
async def test_push_files_only_omits_content(message_type, content) -> None:
    """只发文件：body 不带 content 键——不拿别的文字（如 from_title）拼正文。"""
    client = _client()
    try:
        with respx.mock(base_url=BASE_URL) as router:
            route = router.post("/open-api/v1/message").mock(
                return_value=httpx.Response(200, json=_envelope(
                    {"item_id": 3002, "chat_id": None, "chat_message_id": None}
                ))
            )
            await _push(
                client, message_type, content=content,
                files=[{"file_key": "fk_zip", "file_name": "报销交接包.zip"}],
            )
            assert _body_of(route) == {
                "message_type": message_type,
                **_info(message_type),
                "files": [{"file_key": "fk_zip", "file_name": "报销交接包.zip"}],
            }
    finally:
        await client.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("message_type", ["normal", "agent"])
async def test_push_rejects_blank_content_without_files(message_type) -> None:
    """正文与文件都为空：沿用 content 非空校验的 ValueError（emoo 同样拒收）。"""
    client = _client()
    try:
        # assert_all_called=False：断言的正是「一次请求都不发」
        with respx.mock(base_url=BASE_URL, assert_all_called=False) as router:
            route = router.post("/open-api/v1/message").mock(
                return_value=httpx.Response(200, json=_envelope(
                    {"item_id": 1, "chat_id": None, "chat_message_id": None}
                ))
            )
            for blank in (None, "", "   "):
                with pytest.raises(ValueError):
                    await _push(client, message_type, content=blank)
            assert not route.called
    finally:
        await client.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("message_type", ["normal", "agent"])
async def test_push_rejects_invalid_files_before_request(message_type) -> None:
    """超上限 / 形状无效在发送前拦住：emoo 对前者整条拒收、后者报参数错误。"""
    client = _client()
    try:
        with respx.mock(base_url=BASE_URL, assert_all_called=False) as router:
            route = router.post("/open-api/v1/message").mock(
                return_value=httpx.Response(200, json=_envelope(
                    {"item_id": 1, "chat_id": None, "chat_message_id": None}
                ))
            )
            too_many = [{"file_key": f"fk_{i}"} for i in range(MAX_FILES_PER_MESSAGE + 1)]
            with pytest.raises(ValueError, match="上限"):
                await _push(client, message_type, content="x", files=too_many)
            with pytest.raises(ValidationError):
                await _push(client, message_type, content="x", files=[{"file_key": ""}])
            with pytest.raises(ValueError):
                await _push(client, message_type, content="x", files={"file_key": "fk_a"})
            assert not route.called
    finally:
        await client.close()


# --------------------------------------------------------------------------
# v2.1.0 新增字段：thread_key / due_at / chat_id int 收口
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_push_normal_with_thread_key_and_due_at() -> None:
    """thread_key 透传 body 顶层，due_at 从 UTC 转为 +08:00。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/message").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    {"item_id": 1003, "chat_id": None, "chat_message_id": None}
                ),
            )
        )
        # 2026-09-10 10:00 UTC → 18:00 +08:00
        await client.messages.push_normal(
            content="您有一条新的审批待办",
            from_title="OA 系统",
            thread_key="oa:approval-8821",
            due_at=datetime(2026, 9, 10, 10, 0, tzinfo=timezone.utc),
        )

        body = _body_of(route)
        assert body["thread_key"] == "oa:approval-8821"
        assert body["due_at"] == "2026-09-10T18:00:00+08:00"
        assert "due_has_time" not in body
    await client.close()


@pytest.mark.asyncio
async def test_push_agent_with_thread_key_and_naive_due_at() -> None:
    """agent 支路同样支持 thread_key/due_at；朴素 due_at 按 UTC 解释。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/message").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    {"item_id": 2003, "chat_id": 7, "chat_message_id": 8}
                ),
            )
        )
        await client.messages.push_agent(
            content="任务已完成",
            ws_agent_key="agent_xxx",
            thread_key="w:1:design:ou_a",
            due_at=datetime(2026, 9, 10, 10, 0),  # 朴素 → 按 UTC
        )

        body = _body_of(route)
        assert body["thread_key"] == "w:1:design:ou_a"
        assert body["due_at"] == "2026-09-10T18:00:00+08:00"
        assert "due_has_time" not in body
    await client.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("message_type", ["normal", "agent"])
@pytest.mark.parametrize("due_has_time", [True, False, None])
async def test_push_due_has_time(message_type, due_has_time) -> None:
    """同一上海午夜可表示到点截止或只有日期，None 留给服务端推断。"""
    async with _client() as client, respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/message").mock(
            return_value=httpx.Response(200, json=_envelope(
                {"item_id": 1, "chat_id": None, "chat_message_id": None}
            ))
        )
        await _push(
            client, message_type, content="请确认",
            due_at=datetime(2026, 12, 9, 16, tzinfo=timezone.utc),
            due_has_time=due_has_time,
        )
        body = _body_of(route)
        assert body["due_at"] == "2026-12-10T00:00:00+08:00"
        if due_has_time is None:
            assert "due_has_time" not in body
        else:
            assert body["due_has_time"] is due_has_time


@pytest.mark.asyncio
async def test_batch_push_preserves_due_has_time_and_partial_results() -> None:
    messages = [
        {"message_type": kind, "content": "请确认", **_info(kind),
         "due_at": "2026-12-10T15:30:00+08:00", "due_has_time": timed}
        for kind, timed in [("normal", False), ("agent", True)]
    ]
    results = {
        "success_count": 1, "failure_count": 1,
        "results": [
            {"index": 0, "code": 200, "message": "success",
             "data": {"item_id": 1, "chat_id": None, "chat_message_id": None}},
            {"index": 1, "code": 4081, "message": "ws_agent_not_found", "data": None},
        ],
    }
    async with _client() as client, respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/message/batch").respond(200, json=_envelope(results))
        assert await client.messages.batch_push(messages) == results
        assert _body_of(route) == {"messages": messages}
        assert route.call_count == 1


async def test_batch_push_rate_limited_without_replay() -> None:
    data = {"retry_after": 30, "limit": 300}
    async with _client() as client, respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/message/batch").respond(
            429, json={"code": 4154, "message": "rate_limit_exceeded", "data": data}
        )
        with pytest.raises(EmooError) as exc:
            await client.messages.batch_push([
                {"message_type": "normal", "content": "请确认", **_info("normal")}
            ])
        assert exc.value.status_code == 429
        assert exc.value.code == 4154
        assert exc.value.data == data
        assert route.call_count == 1


@pytest.mark.asyncio
async def test_push_agent_chat_id_str_coerced_to_int() -> None:
    """str chat_id 容忍传入，序列化收口为 integer。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/message").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    {"item_id": 2004, "chat_id": 42, "chat_message_id": 9}
                ),
            )
        )
        await client.messages.push_agent(
            content="继续对话", ws_agent_key="agent_xxx", chat_id="42"
        )

        assert _body_of(route)["agent_message_info"]["chat_id"] == 42
    await client.close()


@pytest.mark.asyncio
async def test_push_normal_rejects_blank_thread_key() -> None:
    client = _client()
    with pytest.raises(ValueError):
        await client.messages.push_normal(
            content="x", from_title="系统", thread_key="   "
        )
    await client.close()


# --------------------------------------------------------------------------
# error handling
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_from_title_required_raises() -> None:
    """4015 normal_message_from_title_required（caller 应已被客户端拦截，
    这里测的是后端兜底返回 4015 的场景）。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/message").mock(
            return_value=httpx.Response(
                200,
                json={
                    "code": 4015,
                    "message": "invalid_params",
                    "data": {"reason": "normal_message_from_title_required"},
                },
            )
        )
        with pytest.raises(EmooError) as exc:
            # 客户端必填校验已挡住空 from_title，这里用一个绕过校验的方式触发：
            # 直接调底层 _request 模拟后端 4015
            await client._request(
                "POST",
                "/open-api/v1/message",
                json={"message_type": "normal", "content": "x", "normal_message_info": {}},
            )
        assert exc.value.code == 4015
    await client.close()


@pytest.mark.asyncio
async def test_ws_agent_not_found_raises() -> None:
    """4081 ws_agent_not_found（ws_agent_key 存在但不属于本 workspace）。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/message").mock(
            return_value=httpx.Response(
                200,
                json={
                    "code": 4081,
                    "message": "ws_agent_not_found",
                    "data": None,
                },
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.messages.push_agent(
                content="x", ws_agent_key="agent_other_ws"
            )
        assert exc.value.code == 4081
    await client.close()


@pytest.mark.asyncio
async def test_chat_not_found_raises() -> None:
    """4045 chat_not_found（chat_id 不属于当前用户/workspace）。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/message").mock(
            return_value=httpx.Response(
                200,
                json={
                    "code": 4045,
                    "message": "chat_not_found",
                    "data": None,
                },
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.messages.push_agent(
                content="x", ws_agent_key="agent_xxx", chat_id=99999
            )
        assert exc.value.code == 4045
    await client.close()


@pytest.mark.asyncio
async def test_invalid_user_id_raises() -> None:
    """4084 invalid_open_api_user_id（既无 emoo_user_id 又无 Emoo-User-Id）。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/message").mock(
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
            await client.messages.push_normal(content="x", from_title="t")
        assert exc.value.status_code == 401
        assert exc.value.code == 4084
    await client.close()


@pytest.mark.asyncio
async def test_data_not_found_user_raises() -> None:
    """4012 data_not_found（emoo_user_id 在 workspace 中找不到用户）。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/message").mock(
            return_value=httpx.Response(
                200,
                json={
                    "code": 4012,
                    "message": "data_not_found",
                    "data": None,
                },
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.messages.push_agent(
                content="x", ws_agent_key="agent_xxx", emoo_user_id="ou_unknown"
            )
        assert exc.value.code == 4012
    await client.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("grouped", [False, True], ids=["legacy", "grouped-form"])
async def test_push_agent_with_approval_request(grouped) -> None:
    """v2.6.0：agent 消息可携带 approval_request——卡与待办一步推送，
    content 可省（emoo 用卡 summary 当待办摘要），响应回 approval_id。"""
    client = _client()
    card_event = {
        "approval_id": "appr_abc123",
        "title": "处理工作区线索",
        "summary": "新注册工作区待确认",
        "ttl_seconds": 604800,
        "fields": [
            {"key": "customer_company", "type": "text", "label": "客户公司全称", "value": "某公司"},
            {"key": "deadline", "type": "datetime", "value": "2026-12-10 15:30"},
        ],
        "callback_member_id_format": "open_id",
    }
    if grouped:
        card_event.update({
            "group_id": "batch-1",
            "layout": {"desktop": [["customer_company", "deadline"]]},
            "rules": [{"effect": "remote"}],
            "issues": [{"field_key": "customer_company", "level": "error", "message": "请核对公司全称"}],
            "actions": [
                {"key": "submit", "label": "提交", "decision": "approve", "confirm": "确认提交？"},
                {"key": "cancel", "label": "取消", "decision": "reject"},
            ],
        })
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/message").mock(
            return_value=httpx.Response(
                200,
                json=_envelope({
                    "item_id": 2003, "chat_id": 77, "chat_message_id": 302,
                    "approval_id": "appr_abc123",
                }),
            )
        )
        result = await client.messages.push_agent(
            ws_agent_key="agent_xxx",
            emoo_user_id="ou_manager",
            thread_key="workspace-review:66",
            approval_request=card_event,
        )

        body = _body_of(route)
        assert body["message_type"] == "agent"
        assert body["agent_message_info"] == {"ws_agent_key": "agent_xxx"}
        assert body["thread_key"] == "workspace-review:66"
        # content 可省、files 不出现；卡原样透传
        assert "content" not in body
        assert "files" not in body
        assert body["approval_request"] == card_event
        assert result.approval_id == "appr_abc123"
        assert result.chat_id == 77
    await client.close()


@pytest.mark.asyncio
async def test_push_agent_approval_request_with_content_digest() -> None:
    """带卡时 content 作为待办摘要照常透传。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/message").mock(
            return_value=httpx.Response(
                200,
                json=_envelope({"item_id": 1, "chat_id": 2, "chat_message_id": 3}),
            )
        )
        await client.messages.push_agent(
            content="新工作区线索：云杉科技",
            ws_agent_key="agent_xxx",
            approval_request={"approval_id": "appr_x", "title": "t", "summary": "s",
                              "ttl_seconds": 3600},
        )
        body = _body_of(route)
        assert body["content"] == "新工作区线索：云杉科技"
        assert body["approval_request"]["approval_id"] == "appr_x"
    await client.close()


@pytest.mark.asyncio
async def test_push_agent_approval_request_conflicts_with_files() -> None:
    """卡与 files 互斥：本地 fail fast（emoo 同样整条拒收）。"""
    client = _client()
    with pytest.raises(ValueError, match="互斥"):
        await client.messages.push_agent(
            ws_agent_key="agent_xxx",
            files=[FileDelivery(file_key="fk_1", file_name="a.png")],
            approval_request={"approval_id": "appr_x", "title": "t", "summary": "s",
                              "ttl_seconds": 3600},
        )
    await client.close()
