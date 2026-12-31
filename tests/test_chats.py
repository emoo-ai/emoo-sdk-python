"""Tests for emoo.chats (对话列表 / 创建 / 发消息 + SSE 流式)."""

import time
import json
from contextlib import aclosing
from typing import Any
from unittest.mock import AsyncMock

import httpx
import pytest
import respx

from emoo import Emoo, EmooError
from emoo._base import OAUTH_TOKEN_PATH
from emoo.chats import (
    ApprovalOption,
    ApprovalOptionsPage,
    ChatInfo,
    ChatListResult,
    ChatMessageEvent,
    ChatMessageResult,
    ChatMessageState,
    ChatStreamEvent,
    ChatTask,
    ChatsAPI,
)

BASE_URL = "https://emoo.test"
DEFAULT_USER_ID = "ou_test_user"


def _client() -> Emoo:
    # 预填 token，不打 token 端点（token 获取/缓存流程由 kb_folders 专项测试覆盖）
    client = Emoo(base_url=BASE_URL, client_id="cid", client_secret="csecret", user_id=DEFAULT_USER_ID)
    client._session.token = "tok_fixed"
    client._session.expires = time.monotonic() + 3600
    return client


def _oauth_client() -> Emoo:
    return Emoo(
        base_url=BASE_URL, client_id="cid", client_secret="csecret", user_id=DEFAULT_USER_ID
    )


def _mock_token(router) -> None:
    router.get(OAUTH_TOKEN_PATH).mock(
        return_value=httpx.Response(
            200,
            json=_envelope({"access_token": "tok_abc", "expires_in": 7200}),
        )
    )


def _envelope(data: Any, code: int = 200) -> dict[str, Any]:
    return {"code": code, "message": "success", "data": data}


def _sse(events: list[tuple[str, str]]) -> str:
    """构造 SSE 文本：每个 (event, data) → `event: X\\ndata: Y\\n\\n`。"""
    chunks: list[str] = []
    for event, data in events:
        chunks.append(f"event: {event}")
        # 多行 data 用 \n 分隔时各自一行 `data:` 前缀
        for line in data.split("\n"):
            chunks.append(f"data: {line}")
        chunks.append("")  # 事件边界空行
        chunks.append("")  # SSE 规范两行空行不必，但双空行更稳
    return "\n".join(chunks)


def _body_of(route) -> dict[str, Any]:
    return json.loads(route.calls.last.request.read().decode())


def _query_of(route) -> dict[str, str]:
    return dict(route.calls.last.request.url.params)


# --------------------------------------------------------------------------
# ChatsAPI.list
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_default_pagination() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.get("/open-api/v1/chat").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    {
                        "total": 1,
                        "page_size": 50,
                        "current_page": 1,
                        "total_pages": 1,
                        "results": [
                            {
                                "id": 123,
                                "title": "对话标题",
                                "created_at": "2026-01-01T00:00:00Z",
                                "updated_at": "2026-01-02T00:00:00Z",
                            }
                        ],
                    }
                ),
            )
        )
        result = await client.chats.list()

        query = _query_of(route)
        assert query == {"current_page": "1", "page_size": "50"}
        assert isinstance(result, ChatListResult)
        assert len(result.results) == 1
        chat: ChatInfo = result.results[0]
        assert chat.id == 123
        assert chat.title == "对话标题"
    await client.close()


@pytest.mark.asyncio
async def test_list_custom_pagination() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.get("/open-api/v1/chat").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    {
                        "total": 0,
                        "page_size": 20,
                        "current_page": 3,
                        "total_pages": 0,
                        "results": [],
                    }
                ),
            )
        )
        result = await client.chats.list(current_page=3, page_size=20)

        query = _query_of(route)
        assert query == {"current_page": "3", "page_size": "20"}
        assert result.results == []
    await client.close()


# --------------------------------------------------------------------------
# ChatsAPI.create
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_create_without_title() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/chat").mock(
            return_value=httpx.Response(
                200, json=_envelope({"chat_id": 456})
            )
        )
        chat_id = await client.chats.create()

        assert _body_of(route) == {}
        assert chat_id == 456
    await client.close()


@pytest.mark.asyncio
async def test_create_with_title() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/chat").mock(
            return_value=httpx.Response(
                200, json=_envelope({"chat_id": 789})
            )
        )
        chat_id = await client.chats.create(title="新对话")

        assert _body_of(route) == {"title": "新对话"}
        assert chat_id == 789
    await client.close()


@pytest.mark.asyncio
async def test_create_title_validation_error() -> None:
    """title 空/超长的校验形态与改名相同：空串/超限 HTTP 400
    validation_error（2026-11-23 联调实测；chat swagger `f95076859`
    已同步 400 口径并声明 ValidationErrorResponse）。"""

    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/chat").mock(
            return_value=httpx.Response(
                400,
                json={
                    "code": 400,
                    "message": "validation_error",
                    "data": {
                        "field_errors": {"title": "请确保这个字段不能超过 200 个字符。"}
                    },
                },
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.chats.create(title="超" * 201)
        assert exc.value.code == 400
        assert exc.value.status_code == 400
        assert exc.value.message == "validation_error"
    await client.close()


# --------------------------------------------------------------------------
# 对话任务
# --------------------------------------------------------------------------


@pytest.mark.parametrize("options", [
    pytest.param({}, id="new-chat"),
    pytest.param({"client_request_id": None}, id="omit-null-request-id"),
    pytest.param({"chat_id": 123, "file_list": ["doc"], "web_search": False}, id="continue"),
    pytest.param({"ws_agent_key": "agent"}, id="agent"),
    pytest.param({"web_search": True}, id="web-search"),
])
async def test_create_task(options) -> None:
    async with _client() as client, respx.mock(base_url=BASE_URL) as router:
        create = router.post("/open-api/v1/chat/tasks").respond(
            json=_envelope({"chat_id": 123, "message_id": 456})
        )
        task = await client.chats.create_task("你好", **options)
        assert task == ChatTask(chat_id=123, message_id=456)
        expected = {k: v for k, v in options.items() if v is not None}
        assert _body_of(create) == {"query": "你好", **expected}
        assert create.calls.last.request.headers["Emoo-User-Id"] == DEFAULT_USER_ID


async def test_create_task_caller_reuses_request_id_after_disconnect() -> None:
    async with _client() as client, respx.mock(base_url=BASE_URL) as router:
        create = router.post("/open-api/v1/chat/tasks").mock(side_effect=[
            httpx.ReadError("interrupted"),
            httpx.Response(200, json=_envelope({"chat_id": 123, "message_id": 456})),
        ])
        options = {"client_request_id": "Req-1", "web_search": False}
        with pytest.raises(httpx.ReadError):
            await client.chats.create_task("你好", **options)
        assert create.call_count == 1
        task = await client.chats.create_task("你好", **options)
        assert task == ChatTask(chat_id=123, message_id=456)
        assert create.call_count == 2
        for call in create.calls:
            assert json.loads(call.request.content) == {"query": "你好", **options}


@pytest.mark.parametrize("options,code", [
    pytest.param({"chat_id": 123}, 4177, id="busy-chat"),
    pytest.param({"client_request_id": "Req-1"}, 4015, id="request-id-conflict"),
])
async def test_create_task_does_not_retry_business_error(options, code) -> None:
    async with _client() as client, respx.mock(base_url=BASE_URL) as router:
        create = router.post("/open-api/v1/chat/tasks").respond(json={"code": code, "data": None})
        with pytest.raises(EmooError) as exc:
            await client.chats.create_task("你好", **options)
        assert exc.value.code == code and create.call_count == 1


@pytest.mark.parametrize("status,answer,error", [
    ("pending", None, None),
    ("running", None, None),
    ("success", "完整回答", None),
    ("failed", None, "4015"),
    ("failed", None, None),
    ("cancelled", None, None),
])
async def test_get_message(status, answer, error) -> None:
    data = dict(chat_id=123, message_id=456, status=status, complete_response=answer, error_code=error)
    async with _client() as client, respx.mock(base_url=BASE_URL) as router:
        route = router.get("/open-api/v1/chat/messages/456").respond(json=_envelope(data))
        message = await client.chats.get_message(456)
        assert isinstance(message, ChatMessageState)
        assert message.model_dump() == data
        assert route.calls.last.request.headers["Emoo-User-Id"] == DEFAULT_USER_ID


async def test_stream_message_events_resume_from_snapshot() -> None:
    headers = {"content-type": "text/event-stream"}
    snapshot = {"content": "正文", "status": "生成中"}
    result = dict(chat_id=123, message_id=456, status="success", complete_response="最终正文", error_code=None)
    first = f': heartbeat\n\ndata: {json.dumps({"snapshot": snapshot, "event_id": "17-0"})}\n\n'
    second = (
        'data: {"event_id":"18-0","token":" 续写 "}\n\n'
        'data: {"status":"结束","event_id":"19-0"}\n\n'
        f'data: {json.dumps({"result": result})}\n\n'
        'data: {"done":true}\n\n'
    )
    async with _client() as client, respx.mock(base_url=BASE_URL) as router:
        stream = router.get("/open-api/v1/chat/messages/456/stream").mock(side_effect=[
            httpx.Response(200, headers=headers, text=body) for body in (first, second)
        ])
        start, = [e async for e in client.chats.stream_message_events(456)]
        assert _query_of(stream) == {}
        assert isinstance(start, ChatMessageEvent)
        assert start.event_id == "17-0" and start.event == "snapshot"
        assert json.loads(start.data) == snapshot
        events = [e async for e in client.chats.stream_message_events(456, after=start.event_id)]
        assert _query_of(stream) == {"after": "17-0"}
        assert stream.calls.last.request.headers["Emoo-User-Id"] == DEFAULT_USER_ID
        assert [(e.event, e.event_id) for e in events] == [
            ("token", "18-0"), ("status", "19-0"), ("result", None), ("done", None),
        ]
        assert events[0].data == " 续写 " and events[1].data == "结束"
        assert ChatMessageState.model_validate_json(events[2].data).model_dump() == result
        assert events[3].data == "true"


async def test_stream_message_events_preserves_unicode_separators_across_chunks() -> None:
    text = "第一行\u2028第二行\u2029第三行\u0085第四行"
    snapshot = {"content": text, "status": "生成中"}
    result = dict(chat_id=123, message_id=456, status="success", complete_response=text, error_code=None)
    body = (
        f'data: {json.dumps({"snapshot": snapshot, "event_id": "17-0"}, ensure_ascii=False)}\r\n\r\n'
        f'data: {json.dumps({"token": text, "event_id": "18-0"}, ensure_ascii=False)}\n\n'
        f'data: {json.dumps({"result": result}, ensure_ascii=False)}\r\r'
    )

    async def chunks():
        # UTF-8 字符和 CRLF 都可能跨网络分块。
        for byte in body.encode():
            yield bytes([byte])

    response = httpx.Response(200, headers={"Content-Type": "text/event-stream"}, content=chunks())
    chats = ChatsAPI(None, AsyncMock(return_value=response))
    events = [e async for e in chats.stream_message_events(456)]
    assert [(e.event, e.event_id) for e in events] == [
        ("snapshot", "17-0"), ("token", "18-0"), ("result", None),
    ]
    assert json.loads(events[0].data) == snapshot
    assert events[1].data == text
    assert ChatMessageState.model_validate_json(events[2].data).model_dump() == result


@pytest.mark.parametrize("name,value", [
    ("stream_unavailable", True),
    ("error", {"code": 4048, "message": "chat_message_not_found"}),
    ("result", dict(chat_id=1, message_id=456, status="cancelled", complete_response=None, error_code=None)),
])
async def test_stream_message_events_without_cursor(name, value) -> None:
    async with _client() as client, respx.mock(base_url=BASE_URL) as router:
        router.get("/open-api/v1/chat/messages/456/stream").respond(
            headers={"content-type": "text/event-stream"}, text=f"data: {json.dumps({name: value})}\n\n"
        )
        event, = [e async for e in client.chats.stream_message_events(456)]
        assert event.event == name and event.event_id is None
        assert json.loads(event.data) == value


@pytest.mark.parametrize("http_status,code,message", [
    (200, 4015, "invalid_params"),
    (200, 4048, "chat_message_not_found"),
    (401, 4084, "invalid_open_api_user_id"),
])
async def test_stream_message_events_rejected_before_stream(http_status, code, message) -> None:
    async with _client() as client, respx.mock(base_url=BASE_URL) as router:
        data = {"field": "after"} if code == 4015 else None
        route = router.get("/open-api/v1/chat/messages/456/stream").respond(
            http_status, json={"code": code, "message": message, "data": data}
        )
        with pytest.raises(EmooError) as exc:
            await anext(client.chats.stream_message_events(456, after="invalid" if code == 4015 else None))
        assert exc.value.code == code and exc.value.status_code == http_status
        assert exc.value.data == data and route.call_count == 1


# --------------------------------------------------------------------------
# ChatsAPI.send_message（stream=false）
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_send_message_minimal() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/chat/messages").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    {
                        "chat_id": 123,
                        "complete_response": "AI 回答",
                        "message_id": 456,
                    }
                ),
            )
        )
        result = await client.chats.send_message(query="你好")

        assert _body_of(route) == {"query": "你好", "stream": False}
        assert isinstance(result, ChatMessageResult)
        assert result.chat_id == 123
        assert result.complete_response == "AI 回答"
        assert result.message_id == 456
    await client.close()


@pytest.mark.asyncio
async def test_send_message_with_all_optional() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/chat/messages").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    {
                        "chat_id": 123,
                        "complete_response": "...",
                        "message_id": 456,
                    }
                ),
            )
        )
        await client.chats.send_message(
            query="总结",
            chat_id=123,
            file_list=["fk_a", "fk_b"],
            ws_agent_key="agent_xxx",
            web_search=True,
        )

        body = _body_of(route)
        assert body == {
            "query": "总结",
            "stream": False,
            "chat_id": 123,
            "file_list": ["fk_a", "fk_b"],
            "ws_agent_key": "agent_xxx",
            "web_search": True,
        }
    await client.close()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "web_search, expected",
    [
        (True, {"query": "今年的政策有什么变化", "stream": False, "web_search": True}),
        (False, {"query": "今年的政策有什么变化", "stream": False, "web_search": False}),
        (None, {"query": "今年的政策有什么变化", "stream": False}),
    ],
    ids=["on", "off", "omitted"],
)
async def test_send_message_web_search_is_three_state(web_search, expected) -> None:
    """契约 v2.4.0：False 要发出去（禁止本轮联网），不传才是沿用现状。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/chat/messages").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    {"chat_id": 1, "complete_response": "...", "message_id": 2}
                ),
            )
        )
        await client.chats.send_message(
            query="今年的政策有什么变化", web_search=web_search
        )

        assert _body_of(route) == expected
    await client.close()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "reason",
    ["web_search_not_enabled", "web_search_unsupported_by_agent"],
)
async def test_send_message_surfaces_web_search_refusals(reason) -> None:
    """两种拒收都是 HTTP 200 + 4015，调用方要能从 data.reason 看出是哪种。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/chat/messages").mock(
            return_value=httpx.Response(
                200,
                json={
                    "code": 4015,
                    "message": "invalid_params",
                    "data": {"reason": reason},
                },
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.chats.send_message(query="今年的政策", web_search=True)

        assert exc.value.code == 4015
        assert exc.value.data == {"reason": reason}
    await client.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("method", ["send_message", "create_task"])
async def test_message_rejects_empty_query(method) -> None:
    async with _client() as client, respx.mock() as router:
        with pytest.raises(ValueError, match="query"):
            await getattr(client.chats, method)(query="   ")
        assert not router.calls


# --------------------------------------------------------------------------
# ChatsAPI.stream_message（SSE）
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_stream_message_parses_events() -> None:
    client = _client()
    sse_body = _sse(
        [
            ("status", '{"step":"thinking"}'),
            ("message_id", "456"),
            ("token", "你好"),
            ("token", "世界"),
            ("done", ""),
        ]
    )
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/chat/messages").mock(
            return_value=httpx.Response(
                200,
                headers={"content-type": "text/event-stream"},
                text=sse_body,
            )
        )
        events: list[ChatStreamEvent] = []
        async for ev in client.chats.stream_message(query="你好"):
            events.append(ev)

        body = _body_of(route)
        assert body == {"query": "你好", "stream": True}

        assert [e.event for e in events] == [
            "status",
            "message_id",
            "token",
            "token",
            "done",
        ]
        assert events[0].data == '{"step":"thinking"}'
        assert events[1].data == "456"
        assert events[2].data == "你好"
        assert events[4].data == ""
    await client.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("web_search, expected", [(False, False), (None, None)], ids=["off", "omitted"])
async def test_stream_message_forwards_web_search(web_search, expected) -> None:
    """流式和非流式各自拼一次 body，这里单独盯住流式那条路没漏传。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/chat/messages").mock(
            return_value=httpx.Response(
                200,
                headers={"content-type": "text/event-stream"},
                text=_sse([("done", "")]),
            )
        )
        async for _ in client.chats.stream_message(query="你好", web_search=web_search):
            pass

        assert _body_of(route).get("web_search") == expected
    await client.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("trailing_blank", [True, False])
async def test_stream_message_parses_emoo_json_key_events(trailing_blank) -> None:
    """平台实际使用 data 单键 JSON；调用方仍按 token/done 等事件消费。"""
    client = _client()
    payloads = [
        {"status": "正在生成"},
        {"message_id": 456},
        {"token": " 中文 "},
        {"token": "第二行\n正文"},
        {"done": True},
    ]
    sse_body = "".join(
        f"data: {json.dumps(payload, ensure_ascii=False)}\n\n" for payload in payloads
    )
    if not trailing_blank:
        sse_body = sse_body.rstrip("\n")
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/chat/messages").mock(
            return_value=httpx.Response(
                200, headers={"content-type": "text/event-stream"}, text=sse_body,
            )
        )
        events = [e async for e in client.chats.stream_message(query="x")]

    assert [e.event for e in events] == ["status", "message_id", "token", "token", "done"]
    assert events[0].model_dump() == {"event": "status", "data": "正在生成"}
    assert events[1].data == "456"
    assert "".join(e.data for e in events if e.event == "token") == " 中文 第二行\n正文"
    assert json.loads(events[-1].data) is True
    await client.close()


@pytest.mark.asyncio
async def test_stream_message_mixed_formats_and_json_error() -> None:
    client = _client()
    error = {"code": 4239, "message": "调用失败", "data": {"retry": False}}
    sse_body = (
        'data: {"status": {"step": "thinking"}}\n\n'
        + _sse([("token", '{"token":"正文 JSON"}')])
        + f"data: {json.dumps({'error': error}, ensure_ascii=False)}\n\n"
        + 'data: {"done": true}\n\n'
    )
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/chat/messages").mock(
            return_value=httpx.Response(
                200, headers={"content-type": "text/event-stream"}, text=sse_body,
            )
        )
        events = [e async for e in client.chats.stream_message(query="x")]

    assert [e.event for e in events] == ["status", "token", "error", "done"]
    assert json.loads(events[0].data) == {"step": "thinking"}
    assert events[1].data == '{"token":"正文 JSON"}'
    assert json.loads(events[2].data) == error
    assert json.loads(events[3].data) is True
    await client.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("event_name", ["message", ""])
async def test_stream_message_explicit_default_event_keeps_json_payload(event_name) -> None:
    client = _client()
    payload = '{"token":"普通消息 JSON"}'
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/chat/messages").mock(
            return_value=httpx.Response(
                200, headers={"content-type": "text/event-stream"},
                text=_sse([(event_name, payload)]),
            )
        )
        events = [e async for e in client.chats.stream_message(query="x")]

    assert len(events) == 1
    assert events[0].event == "message"
    assert events[0].data == payload
    await client.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("payload", [
    '{"future_event":"新事件"}',
    '{"token":"旧事件","event_id":"17-0"}',
    '{"stream_unavailable":true}',
    '{"token":"正文","done":true}',
    '["token","正文"]',
    '"普通 JSON 字符串"',
    '{"token":',
    '普通消息',
])
async def test_stream_message_unrecognized_data_is_preserved(payload) -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/chat/messages").mock(
            return_value=httpx.Response(
                200, headers={"content-type": "text/event-stream"},
                text=f"data: {payload}\n\n",
            )
        )
        events = [e async for e in client.chats.stream_message(query="x")]

    assert len(events) == 1
    assert events[0].event == "message"
    assert events[0].data == payload
    await client.close()


@pytest.mark.asyncio
async def test_stream_message_multiline_data_joined() -> None:
    """同一个事件多次 data: → 按 \\n 拼接（SSE 规范）。"""
    client = _client()
    sse_body = (
        "event: token\n"
        "data: line1\n"
        "data: line2\n"
        "data: line3\n"
        "\n"
        "event: done\n"
        "data: \n"
        "\n"
    )
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/chat/messages").mock(
            return_value=httpx.Response(
                200,
                headers={"content-type": "text/event-stream"},
                text=sse_body,
            )
        )
        events = [e async for e in client.chats.stream_message(query="x")]

        assert len(events) == 2
        assert events[0].event == "token"
        assert events[0].data == "line1\nline2\nline3"
        assert events[1].event == "done"
        assert events[1].data == ""
    await client.close()


@pytest.mark.asyncio
async def test_stream_message_removes_only_one_optional_space() -> None:
    body = (
        "event: token\n"
        "data:     if ready:  \n"
        "data:\n"
        "data\n"
        "data:\treturn 1\n"
        "data:  \n"
        "data:\n\n"
        'data:   {"token": " next"}\n\n'
        'event: token\ndata:  {"token": "raw"}'
    )
    async with _client() as client, respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/chat/messages").respond(
            200, headers={"content-type": "text/event-stream"}, text=body,
        )
        events = [e async for e in client.chats.stream_message(query="x")]
    assert [(e.event, e.data) for e in events] == [
        ("token", "    if ready:  \n\n\n\treturn 1\n \n"),
        ("token", " next"),
        ("token", ' {"token": "raw"}'),
    ]


@pytest.mark.asyncio
async def test_stream_message_ignores_comments() -> None:
    """以 `:` 开头的注释行忽略；data: 冒号后无空格也能解析。"""
    client = _client()
    sse_body = (
        ": this is a heartbeat comment\n"
        "event:token\n"
        "data:hello\n"
        "\n"
    )
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/chat/messages").mock(
            return_value=httpx.Response(
                200,
                headers={"content-type": "text/event-stream"},
                text=sse_body,
            )
        )
        events = [e async for e in client.chats.stream_message(query="x")]

        assert len(events) == 1
        assert events[0].event == "token"
        assert events[0].data == "hello"
    await client.close()


@pytest.mark.asyncio
async def test_stream_message_no_trailing_blank_flushes() -> None:
    """最后一个事件后没有空行也能 flush（健壮性）。"""
    client = _client()
    sse_body = "event: token\ndata: hi"  # 末尾无空行
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/chat/messages").mock(
            return_value=httpx.Response(
                200,
                headers={"content-type": "text/event-stream"},
                text=sse_body,
            )
        )
        events = [e async for e in client.chats.stream_message(query="x")]

        assert len(events) == 1
        assert events[0].event == "token"
        assert events[0].data == "hi"
    await client.close()


@pytest.mark.asyncio
async def test_stream_message_json_error_before_stream() -> None:
    """流开始前业务错误（HTTP 200 + application/json）→ 抛 EmooError。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/chat/messages").mock(
            return_value=httpx.Response(
                200,
                headers={"content-type": "application/json"},
                json={
                    "code": 4044,
                    "message": "chat_message_query_required",
                    "data": {"field": "query"},
                },
            )
        )
        with pytest.raises(EmooError) as exc:
            async for _ in client.chats.stream_message(query="x"):
                pass
        assert exc.value.code == 4044
        assert exc.value.message == "chat_message_query_required"
        assert exc.value.status_code == 200
        assert exc.value.data == {"field": "query"}
    await client.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("operation", ["download", "legacy", "subscribe"])
async def test_chat_json_read_failure_closes_response(operation) -> None:
    async def interrupted():
        yield b'{"code":'
        raise httpx.ReadError("interrupted")

    response = httpx.Response(200, headers={"Content-Type": "application/json"},
                              content=interrupted())
    chats = ChatsAPI(None, AsyncMock(return_value=response))
    with pytest.raises(httpx.ReadError):
        if operation == "download":
            await chats.download_generated_file("tok_test")
        elif operation == "subscribe":
            await anext(chats.stream_message_events(456))
        else:
            await anext(chats.stream_message(query="x"))
    assert response.is_closed


@pytest.mark.asyncio
@pytest.mark.parametrize("subscribe", [False, True])
async def test_stream_message_early_close_releases_response(subscribe) -> None:
    response = httpx.Response(200, headers={"Content-Type": "text/event-stream"},
                              stream=httpx.ByteStream(b"data: first\n\ndata: second\n\n"))
    chats = ChatsAPI(None, AsyncMock(return_value=response))
    stream = chats.stream_message_events(456) if subscribe else chats.stream_message(query="x")
    async with aclosing(stream) as events:
        assert (await anext(events)).data == "first"
        assert not response.is_closed
    assert response.is_closed


@pytest.mark.asyncio
async def test_stream_message_rejects_empty_query() -> None:
    client = _client()
    with pytest.raises(ValueError):
        async for _ in client.chats.stream_message(query=""):
            pass
    await client.close()


@pytest.mark.asyncio
async def test_stream_message_emits_error_event() -> None:
    """流开始后的业务错误通过 SSE `event: error` 报告——不抛异常，由 caller 处理。"""
    client = _client()
    sse_body = _sse(
        [
            ("token", "部分内容"),
            ("error", '{"detail":"model_timeout"}'),
        ]
    )
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/chat/messages").mock(
            return_value=httpx.Response(
                200,
                headers={"content-type": "text/event-stream"},
                text=sse_body,
            )
        )
        events = [e async for e in client.chats.stream_message(query="x")]

        assert [e.event for e in events] == ["token", "error"]
        assert events[1].data == '{"detail":"model_timeout"}'
    await client.close()


@pytest.mark.asyncio
async def test_stream_message_injects_emoo_user_id() -> None:
    """OAuth 模式下 stream_message 也注入 Emoo-User-Id（绕过 _handle_response 但仍走 _ensure_token + header）。

    API Key 模式按 swagger 自动继承绑定用户，不注入 Emoo-User-Id。
    """
    client = _oauth_client()
    sse_body = _sse([("done", "")])
    with respx.mock(base_url=BASE_URL) as router:
        _mock_token(router)
        route = router.post("/open-api/v1/chat/messages").mock(
            return_value=httpx.Response(
                200,
                headers={"content-type": "text/event-stream"},
                text=sse_body,
            )
        )
        async for _ in client.chats.stream_message(query="x"):
            pass

        request_headers = route.calls.last.request.headers
        assert request_headers["Emoo-User-Id"] == DEFAULT_USER_ID
        assert request_headers["Authorization"] == "Bearer tok_abc"
    await client.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("call", [
    pytest.param(lambda chats: anext(chats.stream_message(query="x")), id="legacy-stream"),
    pytest.param(lambda chats: chats.create_task("x"), id="create-task"),
    pytest.param(lambda chats: chats.get_message(456), id="get-message"),
    pytest.param(lambda chats: anext(chats.stream_message_events(456)), id="subscribe"),
])
async def test_chat_requires_bound_user(call) -> None:
    async with Emoo(BASE_URL, "cid", "secret") as client, respx.mock() as router:
        with pytest.raises(ValueError, match="as_user"):
            await call(client.chats)
        assert not router.calls


# --------------------------------------------------------------------------
# error handling
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_invalid_user_id_raises_http401() -> None:
    """4084 invalid_open_api_user_id（HTTP 401）。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.get("/open-api/v1/chat").mock(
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
            await client.chats.list()
        assert exc.value.status_code == 401
        assert exc.value.code == 4084
    await client.close()


@pytest.mark.asyncio
async def test_send_message_invalid_ws_agent_key() -> None:
    """4092 invalid_open_api_ws_agent_key。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/chat/messages").mock(
            return_value=httpx.Response(
                200,
                json={
                    "code": 4092,
                    "message": "invalid_open_api_ws_agent_key",
                    "data": None,
                },
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.chats.send_message(
                query="x", ws_agent_key="ghost_agent"
            )
        assert exc.value.code == 4092
    await client.close()


@pytest.mark.asyncio
async def test_stream_message_http401_raises() -> None:
    """流式路径 HTTP 401 → _request_stream 抛 EmooError。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/chat/messages").mock(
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
            async for _ in client.chats.stream_message(query="x"):
                pass
        assert exc.value.status_code == 401
        assert exc.value.code == 4084
    await client.close()


# --------------------------------------------------------------------------
# swagger v1.3.0（首页外皮定制）：history / rename / delete / batch_delete
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_history_paginated_groups() -> None:
    """v1.3.0 定稿：分页按「组」计数，响应为 PageResponse 包二维数组。

    分组口径（chat swagger 2026-11-25）：每组 = 一条顶层消息 + 对它重新生成的
    版本；一轮问答是相邻两组，parent_message_id 只在重新生成的版本上有值。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.get("/open-api/v1/chat/123/messages").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    {
                        "total": 2,
                        "page_size": 50,
                        "current_page": 1,
                        "total_pages": 1,
                        "results": [
                            [
                                {
                                    "id": 1,
                                    "chat_id": 123,
                                    "role": "user",
                                    "content": "帮我查一下上季度销量",
                                    "parent_message_id": None,
                                    "created_at": "2026-01-01T00:00:00Z",
                                },
                            ],
                            [
                                {
                                    "id": 2,
                                    "chat_id": 123,
                                    "role": "assistant",
                                    "content": "上季度销量为...",
                                    "parent_message_id": None,
                                    "feedback": None,
                                    "ws_agent": {
                                        "ws_agent_key": "agent_x",
                                        "title": "数据助手",
                                        "avatar_url": "",
                                        "type": "custom",
                                        "is_custom": True,
                                    },
                                    "input_tokens": 10,
                                    "output_tokens": 20,
                                    "approval": {
                                        "approval_id": "appr_9",
                                        "status": "pending",
                                        "action_key": "approve",
                                        "executor_type": "webhook",
                                    },
                                    "created_at": "2026-01-01T00:00:05Z",
                                },
                                {
                                    "id": 3,
                                    "chat_id": 123,
                                    "role": "assistant",
                                    "content": "上季度销量为……（重新生成）",
                                    "parent_message_id": 2,
                                    "created_at": "2026-01-01T00:00:30Z",
                                },
                            ],
                        ],
                    }
                ),
            )
        )
        page = await client.chats.history(123, current_page=2, page_size=30)

        assert _query_of(route) == {"current_page": "2", "page_size": "30"}
        assert page.total == 2
        assert page.total_pages == 1
        assert len(page.results) == 2
        [user_msg], [assistant_msg, regenerated] = page.results
        assert user_msg.role == "user"
        assert user_msg.parent_message_id is None
        assert assistant_msg.parent_message_id is None
        assert regenerated.parent_message_id == 2
        assert assistant_msg.ws_agent is not None
        assert assistant_msg.ws_agent.title == "数据助手"
        assert assistant_msg.input_tokens == 10
        # chat swagger 2.0.0：approval $ref ApprovalState（含 executor_type）
        from emoo.chats import ApprovalState

        assert isinstance(assistant_msg.approval, ApprovalState)
        assert assistant_msg.approval.approval_id == "appr_9"
        assert assistant_msg.approval.status == "pending"
        assert assistant_msg.approval.executor_type == "webhook"
        assert assistant_msg.approval.selected_options is None
        assert assistant_msg.approval.selected_table_options is None
        assert user_msg.approval is None
    await client.close()


@pytest.mark.asyncio
async def test_history_assistant_results() -> None:
    """chat swagger 2.2.0：回答消息带 `results`（回答下方的结果卡）。

    展示字段由平台从工具调用记录整理好：type=file 的 `file_token` 直接交给
    `download_generated_file`；旧版 emoo 不返回 `results` 时为 None，不抛
    ValidationError。"""
    client = _client()
    content = b"PK\x03\x04 fake xlsx"
    with respx.mock(base_url=BASE_URL) as router:
        router.get("/open-api/v1/chat/123/messages").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    {
                        "total": 3,
                        "page_size": 50,
                        "current_page": 1,
                        "total_pages": 1,
                        "results": [
                            [
                                {
                                    "id": 1,
                                    "chat_id": 123,
                                    "role": "user",
                                    "content": "整理成表格",
                                }
                            ],
                            [
                                {
                                    "id": 2,
                                    "chat_id": 123,
                                    "role": "assistant",
                                    "content": "文件已生成，可在下方下载。",
                                    "results": [
                                        {
                                            "type": "file",
                                            "tool_call_id": "call_1",
                                            "file_token": "tok_abc",
                                            "file_name": "销量汇总.xlsx",
                                            "file_format": "xlsx",
                                            "size_bytes": 2048,
                                            "row_count": 36,
                                        },
                                        {
                                            "type": "chart",
                                            "tool_call_id": "call_2",
                                            "chart_type": "bar",
                                            "metric_type": "count",
                                            "group_by_field": "部门",
                                            "buckets": [
                                                {"key": "华南", "doc_count": 28},
                                                {"key": "华东", "doc_count": 19},
                                            ],
                                            "total_docs": 47,
                                            "truncated": False,
                                        },
                                    ],
                                }
                            ],
                            [
                                {
                                    "id": 3,
                                    "chat_id": 123,
                                    "role": "assistant",
                                    "content": "没有结果卡的回答",
                                }
                            ],
                        ],
                    }
                ),
            )
        )
        page = await client.chats.history(123)

        [user_msg], [assistant_msg], [plain_msg] = page.results
        assert user_msg.results is None
        assert plain_msg.results is None
        file_result, chart_result = assistant_msg.results
        assert file_result["type"] == "file"
        assert file_result["file_name"] == "销量汇总.xlsx"
        assert chart_result["type"] == "chart"
        assert chart_result["buckets"][1]["key"] == "华东"

        # 结果卡里的 file_token 直接用于下载，不必再查 tool_calls
        download = router.get("/open-api/v1/chat/generated-files/download").mock(
            return_value=httpx.Response(
                200,
                headers={
                    "content-type": "application/octet-stream",
                    "content-disposition": "attachment; filename=sales.xlsx",
                },
                content=content,
            )
        )
        fetched = await client.chats.download_generated_file(file_result["file_token"])

        assert _query_of(download) == {"token": "tok_abc"}
        assert fetched.filename == "sales.xlsx"
        assert fetched.content == content
    await client.close()


@pytest.mark.asyncio
async def test_history_default_pagination() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.get("/open-api/v1/chat/123/messages").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    {
                        "total": 0,
                        "page_size": 50,
                        "current_page": 1,
                        "total_pages": 0,
                        "results": [],
                    }
                ),
            )
        )
        page = await client.chats.history(123)

        assert _query_of(route) == {"current_page": "1", "page_size": "50"}
        assert page.results == []
    await client.close()


@pytest.mark.asyncio
async def test_history_chat_not_found() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.get("/open-api/v1/chat/999/messages").mock(
            return_value=httpx.Response(
                200,
                json={"code": 4045, "message": "chat_not_found", "data": None},
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.chats.history(999)
        assert exc.value.code == 4045
    await client.close()


@pytest.mark.asyncio
async def test_rename_returns_chat_info_with_is_generating() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.put("/open-api/v1/chat/123").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    {
                        "id": 123,
                        "title": "新标题",
                        "created_at": "2026-01-01T00:00:00Z",
                        "updated_at": "2026-01-02T00:00:00Z",
                        "is_generating": False,
                    }
                ),
            )
        )
        info = await client.chats.rename(123, title="新标题")

        assert _body_of(route) == {"title": "新标题"}
        assert info.id == 123
        assert info.is_generating is False
    await client.close()


@pytest.mark.asyncio
async def test_delete_chat() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.delete("/open-api/v1/chat/123").mock(
            return_value=httpx.Response(200, json=_envelope(True))
        )
        assert await client.chats.delete(123) is True
        assert route.calls.last.request.content == b""
    await client.close()


@pytest.mark.asyncio
async def test_batch_delete_chats() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/chat/batch-delete").mock(
            return_value=httpx.Response(
                200, json=_envelope([123, 124])
            )
        )
        deleted = await client.chats.batch_delete([123, 124])

        assert _body_of(route) == {"chat_ids": [123, 124]}
        assert deleted == [123, 124]
    await client.close()


@pytest.mark.asyncio
async def test_batch_delete_atomic_reject() -> None:
    """任一 id 非本人会话 → 整体拒绝（4045）。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/chat/batch-delete").mock(
            return_value=httpx.Response(
                200,
                json={"code": 4045, "message": "chat_not_found", "data": None},
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.chats.batch_delete([123, 999])
        assert exc.value.code == 4045
    await client.close()


# --------------------------------------------------------------------------
# swagger v1.3.0：stop_generation / set_feedback / tool_calls
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_stop_generation_idempotent_true() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/chat/generation/stop").mock(
            return_value=httpx.Response(200, json=_envelope(True))
        )
        assert await client.chats.stop_generation(456) is True
        assert _body_of(route) == {"message_id": 456}
    await client.close()


@pytest.mark.asyncio
async def test_set_feedback_like_and_cancel() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post(
            "/open-api/v1/chat/123/messages/456/feedback"
        ).mock(return_value=httpx.Response(200, json=_envelope(456)))
        assert await client.chats.set_feedback(123, 456, "like") == 456
        assert _body_of(route) == {"feedback": "like"}

        # None → body 显式 null（取消反馈）
        assert await client.chats.set_feedback(123, 456, None) == 456
        assert _body_of(route) == {"feedback": None}
    await client.close()


@pytest.mark.asyncio
async def test_set_feedback_non_assistant_rejected() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/chat/123/messages/1/feedback").mock(
            return_value=httpx.Response(
                200,
                json={
                    "code": 4048,
                    "message": "chat_message_not_found",
                    "data": None,
                },
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.chats.set_feedback(123, 1, "dislike")
        assert exc.value.code == 4048
    await client.close()


@pytest.mark.asyncio
async def test_tool_calls() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.get("/open-api/v1/chat/messages/456/tool-calls").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    [
                        {
                            "id": 1,
                            "chat_message_id": 456,
                            "tool_call_id": "tc_1",
                            "tool_name": "search_data",
                            "status": "success",
                            "args": {"keyword": "销量"},
                            "result": {
                                "references": [
                                    {"doc_key": "doc_1", "title": "月度销量"}
                                ]
                            },
                            "error_msg": None,
                            "started_at": "2026-01-01T00:00:00Z",
                            "completed_at": "2026-01-01T00:00:01Z",
                        }
                    ]
                ),
            )
        )
        calls = await client.chats.tool_calls(456)

        assert len(calls) == 1
        assert calls[0].tool_name == "search_data"
        assert calls[0].args == {"keyword": "销量"}
        assert calls[0].result == {
            "references": [{"doc_key": "doc_1", "title": "月度销量"}]
        }
    await client.close()


@pytest.mark.asyncio
async def test_tool_calls_generate_file_dict_result() -> None:
    """generate_file 类工具 result 是结构化 dict，下载 token 为 file_token
    一等字段（chat swagger 2.0.0 已把 result 从 string 修正为 object，
    与 2026-11-21 联调实测一致）。"""

    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.get("/open-api/v1/chat/messages/456/tool-calls").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    [
                        {
                            "id": 2,
                            "chat_message_id": 456,
                            "tool_call_id": "tc_2",
                            "tool_name": "generate_file",
                            "status": "success",
                            "args": {"query": "导出上月报表"},
                            "result": {
                                "file_token": "tok_abc",
                                "file_name": "上月报表.xlsx",
                                "mime_type": "application/vnd"
                                ".openxmlformats-officedocument"
                                ".spreadsheetml.sheet",
                                "size_bytes": 10240,
                            },
                            "error_msg": None,
                            "started_at": "2026-01-01T00:00:00Z",
                            "completed_at": "2026-01-01T00:00:02Z",
                        }
                    ]
                ),
            )
        )
        calls = await client.chats.tool_calls(456)

        assert len(calls) == 1
        result = calls[0].result
        assert isinstance(result, dict)
        assert result["file_token"] == "tok_abc"
        assert result["file_name"] == "上月报表.xlsx"
    await client.close()


# --------------------------------------------------------------------------
# 审批卡候选查询、决策与修订
# --------------------------------------------------------------------------


@pytest.mark.parametrize("args", [
    pytest.param({}, id="first-page"),
    pytest.param({"keyword": "焊" * 200, "page": 1, "page_size": 50}, id="max-keyword"),
    pytest.param({"values": ["0", *range(49)]}, id="max-lookup-with-distinct-id-types"),
    pytest.param(
        {"keyword": "焊", "dependencies": {"drawing_no": "A12001"}, "page": 2, "page_size": 10},
        id="dependent-search",
    ),
    pytest.param(
        {"column_key": "process", "dependencies": {"row.drawing": 0, "form.workshop": "A"},
         "keyword": "焊", "page": 1, "page_size": 50}, id="table-search",
    ),
    pytest.param(
        {"column_key": "drawing", "values": [0, "001"]}, id="table-resolve",
    ),
    pytest.param({
        "values": [0, "001", "1888888888888888889", -1.25, 2**53 - 1],
        "dependencies": {"drawing_no": 0, "site": -(2**53 - 1), "project": "1888888888888888888"},
    }, id="resolve-no-pagination"),
])
async def test_query_approval_options(args) -> None:
    body = args or {"keyword": "", "page": 1, "page_size": 50}
    options = [
        {"value": 0, "label": "焊接", "color": "#123abc"},
        {"value": "001", "label": "焊缝检测"},
        {"value": "1888888888888888889", "label": "激光焊接"},
        {"value": -1.25, "label": "精磨"},
        {"value": 2**53 - 1, "label": "复检"},
    ]
    has_more = "values" not in args
    if not has_more:
        options = [item for item in options if item["value"] in args["values"]]
    async with _client() as client, respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/chat/approvals/appr_1/options").respond(
            json=_envelope({"options": options, "has_more": has_more})
        )
        key = "items" if "column_key" in args else "process_id"
        page = await client.chats.query_approval_options("appr_1", field_key=key, **args)
        assert _body_of(route) == {"field_key": key, **body}
        assert route.calls.last.request.headers["Emoo-User-Id"] == DEFAULT_USER_ID
        assert isinstance(page, ApprovalOptionsPage)
        assert page.has_more is has_more
        assert [item.model_dump(exclude_none=True) for item in page.options] == options
        assert [type(item.value) for item in page.options] == [type(o["value"]) for o in options]


@pytest.mark.parametrize("value", [2**53, float(-(2**53)), float("inf"), float("nan"), True, " "])
async def test_remote_option_ids_reject_invalid_values(value) -> None:
    async with _client() as client, respx.mock() as router:
        for query in ({"values": [value]}, {"dependencies": {"drawing_no": value}}):
            with pytest.raises(ValueError, match="长数字 ID 请传字符串"):
                await client.chats.query_approval_options("appr_1", field_key="process_id", **query)
        assert not router.calls
    with pytest.raises(ValueError, match="长数字 ID 请传字符串"):
        ApprovalOption(value=value, label="工序")


@pytest.mark.parametrize("args, field", [
    pytest.param({"values": ["P001"], key: value}, "values", id=f"mixed-{key}")
    for key, value in (("keyword", ""), ("page", 1), ("page_size", 50))
] + [
    pytest.param({"field_key": " "}, "field_key", id="blank-field"),
    pytest.param({"column_key": " "}, "column_key", id="blank-column"),
    pytest.param({"keyword": "焊" * 201}, "keyword", id="long-keyword"),
    pytest.param({"page": 0}, "page", id="zero-page"),
    pytest.param({"page": True}, "page", id="boolean-page"),
    pytest.param({"page_size": 0}, "page_size", id="zero-size"),
    pytest.param({"page_size": 51}, "page_size", id="oversize-page"),
    pytest.param({"values": []}, "values", id="empty-lookup"),
    pytest.param({"values": [0, 0.0]}, "values", id="duplicate-lookup"),
    pytest.param({"values": list(range(51))}, "values", id="oversize-lookup"),
])
async def test_query_approval_options_rejects_invalid_query(args, field) -> None:
    async with _client() as client, respx.mock() as router:
        with pytest.raises(ValueError, match=field):
            await client.chats.query_approval_options("appr_1", **{"field_key": "process_id", **args})
        assert not router.calls


async def test_query_approval_options_failure_is_not_empty_page() -> None:
    async with _client() as client, respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/chat/approvals/appr_1/options").respond(
            json={"code": 4230, "message": "approval_field_values_invalid", "data": None}
        )
        with pytest.raises(EmooError) as exc:
            await client.chats.query_approval_options("appr_1", field_key="drawing_no")
        assert exc.value.code == 4230


@pytest.mark.asyncio
async def test_decide_approval_with_field_values() -> None:
    client = _client()
    values = {"due_date": "2026-12-01", "start_at": "2026-12-01 00:00", "process_id": "P001"}
    selected = {"value": "P001", "label": "激光焊接"}
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/chat/approvals/appr_1/decide").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    {
                        "approval_id": "appr_1",
                        "status": "approved",
                        "delivery_status": "delivered",
                        "execution_status": "succeeded",
                        "action_key": "approve",
                        "decided_at": "2026-01-01T00:00:00Z",
                        "expires_at": "2026-01-02T00:00:00Z",
                        "field_values": values,
                        "selected_options": {"process_id": [selected]},
                        "selected_table_options": {"items": [{}, {"process": [selected]}]},
                        "execution": {"rows_written": 3},
                    }
                ),
            )
        )
        state = await client.chats.decide_approval(
            "appr_1",
            action_key="approve",
            field_values=values,
        )

        assert _body_of(route) == {
            "action_key": "approve",
            "field_values": values,
        }
        assert state.field_values == values
        assert state.selected_options == {"process_id": [ApprovalOption(**selected)]}
        assert state.selected_table_options == {"items": [{}, {"process": [ApprovalOption(**selected)]}]}
        assert state.status == "approved"
        assert state.execution_status == "succeeded"
        assert state.execution == {"rows_written": 3}
    await client.close()


@pytest.mark.asyncio
async def test_decide_approval_already_decided() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/chat/approvals/appr_1/decide").mock(
            return_value=httpx.Response(
                200,
                json={"code": 4015, "message": "invalid_params", "data": None},
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.chats.decide_approval("appr_1", action_key="approve")
        assert exc.value.code == 4015
    await client.close()


@pytest.mark.asyncio
async def test_revise_approval_model_updates() -> None:
    from emoo.chats import ReviseUpdate

    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/chat/approvals/appr_1/revise").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    {"accepted": True, "skipped": None, "approval_id": "appr_2"}
                ),
            )
        )
        result = await client.chats.revise_approval(
            "appr_1",
            updates=[ReviseUpdate(record_key="rec_1", changes={"数量": 120})],
        )

        assert _body_of(route) == {
            "updates": [{"record_key": "rec_1", "changes": {"数量": 120}}]
        }
        assert result.accepted is True
        assert result.approval_id == "appr_2"
    await client.close()


@pytest.mark.asyncio
async def test_revise_approval_dict_updates_passthrough() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/chat/approvals/appr_1/revise").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    {"accepted": False, "skipped": "card_superseded",
                     "approval_id": None}
                ),
            )
        )
        result = await client.chats.revise_approval(
            "appr_1",
            updates=[{"record_key": "rec_1", "changes": {"数量": 1}}],
        )

        assert _body_of(route)["updates"] == [
            {"record_key": "rec_1", "changes": {"数量": 1}}
        ]
        assert result.accepted is False
        assert result.skipped == "card_superseded"
    await client.close()


# --------------------------------------------------------------------------
# swagger v1.3.0：download_generated_file
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_download_generated_file_rfc5987_filename() -> None:
    client = _client()
    content = b"%PDF-1.4 fake"
    from urllib.parse import quote

    with respx.mock(base_url=BASE_URL) as router:
        route = router.get("/open-api/v1/chat/generated-files/download").mock(
            return_value=httpx.Response(
                200,
                headers={
                    "content-type": "application/octet-stream",
                    "content-disposition": (
                        "attachment; "
                        f"filename*=UTF-8''{quote('季度报告.pdf')}"
                    ),
                },
                content=content,
            )
        )
        f = await client.chats.download_generated_file("tok_1")

        assert _query_of(route) == {"token": "tok_1"}
        assert f.filename == "季度报告.pdf"
        assert f.content == content
    await client.close()


@pytest.mark.asyncio
async def test_download_generated_file_plain_filename() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.get("/open-api/v1/chat/generated-files/download").mock(
            return_value=httpx.Response(
                200,
                headers={
                    "content-disposition": 'attachment; filename="report.xlsx"',
                },
                content=b"x",
            )
        )
        f = await client.chats.download_generated_file("tok_2")
        assert f.filename == "report.xlsx"
        assert f.content_type is None
    await client.close()


@pytest.mark.asyncio
async def test_download_generated_file_semicolon_in_filename() -> None:
    """普通 filename 引号内含 `;` 不当分隔符截断。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.get("/open-api/v1/chat/generated-files/download").mock(
            return_value=httpx.Response(
                200,
                headers={
                    "content-disposition": 'attachment; filename="Q3;final.xlsx"',
                },
                content=b"x",
            )
        )
        f = await client.chats.download_generated_file("tok_3")
        assert f.filename == "Q3;final.xlsx"
    await client.close()


@pytest.mark.asyncio
async def test_download_generated_file_json_envelope_raises() -> None:
    """HTTP 200 + JSON envelope 业务错误 → 抛 EmooError，不当文件内容返回。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.get("/open-api/v1/chat/generated-files/download").mock(
            return_value=httpx.Response(
                200,
                headers={"content-type": "application/json"},
                json={
                    "code": 4012,
                    "message": "data_not_found",
                    "data": [],
                },
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.chats.download_generated_file("tok_4")
        assert exc.value.code == 4012
        assert exc.value.message == "data_not_found"
        assert exc.value.status_code == 200
        assert exc.value.data == []
    await client.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("token", ["tok_missing", "ver-missing"])
async def test_download_generated_file_unavailable_404(token: str) -> None:
    """会话已删除、文件不存在、非本人及旧版文件过期均返回 HTTP 404。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.get("/open-api/v1/chat/generated-files/download").mock(
            return_value=httpx.Response(404, text="Not Found")
        )
        with pytest.raises(EmooError) as exc:
            await client.chats.download_generated_file(token)
        assert exc.value.status_code == 404
        assert _query_of(route) == {"token": token}
        assert route.call_count == 1
    await client.close()
