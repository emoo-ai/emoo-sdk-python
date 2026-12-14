"""Tests for emoo.work_items (待办详情/统计/已读/直发/我发出的批次管理)."""

import json
import time
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfoNotFoundError

import httpx
import pytest
import respx

from emoo import Emoo, EmooError
from emoo.work_items import (
    DirectSendResult,
    MarkReadResult,
    SentBatch,
    SentBatchPage,
    SentBatchRecipient,
    SentDeleteResult,
    SentRecipients,
    TrackSentResult,
    WithdrawSentResult,
    WorkItemDetail,
    WorkItemStatistic,
)

BASE_URL = "https://emoo.test"
DEFAULT_USER_ID = "ou_test_user"
_SWAGGER = Path(__file__).resolve().parents[1] / "src/emoo/specs/openapi_work_item.swagger.json"


def _client() -> Emoo:
    client = Emoo(base_url=BASE_URL, client_id="cid", client_secret="csecret", user_id=DEFAULT_USER_ID)
    client._session.token = "tok_fixed"
    client._session.expires = time.monotonic() + 3600
    return client


def _envelope(data: Any, code: int = 200) -> dict[str, Any]:
    return {"code": code, "message": "success", "data": data}


def _body_of(route) -> dict[str, Any]:
    return json.loads(route.calls.last.request.read().decode())


def _query_of(route) -> dict[str, str]:
    return dict(route.calls.last.request.url.params)


@pytest.mark.parametrize("timed", [True, False])
async def test_create_and_update_due_has_time(timed: bool) -> None:
    due = datetime(2026, 12, 9, 16, tzinfo=timezone.utc)
    fields = {"due_at": due.isoformat(), "due_has_time": timed}
    async with _client() as client, respx.mock(base_url=BASE_URL) as router:
        create = router.post("/open-api/v1/work_item").respond(200, json=_envelope(fields))
        update = router.put("/open-api/v1/work_item/1").respond(200, json=_envelope(fields))
        created = await client.work_items.create("复核", due_at=due, due_has_time=timed)
        assert _body_of(create) == {"content": "复核", "tag_id": None, **fields}
        assert created["due_has_time"] is timed
        updated = await client.work_items.update(1, due_at=due, due_has_time=timed)
        assert _body_of(update) == fields
        assert updated["due_has_time"] is timed


async def test_due_inference_and_partial_update() -> None:
    due = datetime(2026, 12, 10, 15, 30)
    async with _client() as client, respx.mock(base_url=BASE_URL) as router:
        create = router.post("/open-api/v1/work_item").respond(200, json=_envelope({}))
        update = router.put("/open-api/v1/work_item/1").respond(200, json=_envelope({}))
        await client.work_items.create("复核", due_at=due)
        assert _body_of(create) == {"content": "复核", "tag_id": None, "due_at": due.isoformat()}
        await client.work_items.update(1, due_at=due)
        assert _body_of(update) == {"due_at": due.isoformat()}
        await client.work_items.update(1, status="done")
        assert _body_of(update) == {"status": "done"}
        await client.work_items.update(1, due_at=None)
        assert _body_of(update) == {"due_at": None}


# --------------------------------------------------------------------------
# WorkItemsAPI.get
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_returns_full_content() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.get("/open-api/v1/work_item/101").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    {
                        "id": 101,
                        "source": "push",
                        "content": "完整原文" * 300,
                        "updated_at": "2026-01-01T00:00:00Z",
                    }
                ),
            )
        )
        item = await client.work_items.get(101)

        assert isinstance(item, WorkItemDetail)
        assert item.id == 101
        assert item.source == "push"
        assert len(item.content) == 1200  # "完整原文"(4字) × 300，超 500 字预览
        assert item.files is None  # 没带文件的待办（旧版响应也没有该键）
    await client.close()


@pytest.mark.asyncio
async def test_get_exposes_delivered_files() -> None:
    """交付文件随详情返回（emoo 2026-11-25）：纯文件待办的 content 是空串，
    files 含平台补全的大小与类型、不含签名 URL。"""
    files = [{
        "file_key": "fk_zip", "file_name": "报销交接包.zip",
        "file_size": 2048, "mime_type": "application/zip",
    }]
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.get("/open-api/v1/work_item/102").mock(
            return_value=httpx.Response(
                200,
                json=_envelope({
                    "id": 102, "source": "push", "content": "",
                    "files": files, "updated_at": None,
                }),
            )
        )
        item = await client.work_items.get(102)

        assert item.content == ""
        assert item.files == files
    await client.close()


@pytest.mark.asyncio
async def test_get_not_found_raises() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.get("/open-api/v1/work_item/999").mock(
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
            await client.work_items.get(999)
        assert exc.value.code == 4012
    await client.close()


# --------------------------------------------------------------------------
# WorkItemsAPI.mark_read
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_mark_read_sends_has_read_and_ids() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/work_item/read").mock(
            return_value=httpx.Response(
                200,
                json=_envelope({"item_ids": [1, 2, 3], "has_read": True}),
            )
        )
        result = await client.work_items.mark_read(
            item_ids=[1, 2, 3], has_read=True
        )

        assert _body_of(route) == {"has_read": True, "item_ids": [1, 2, 3]}
        assert isinstance(result, MarkReadResult)
        assert result.item_ids == [1, 2, 3]
        assert result.has_read is True
    await client.close()


@pytest.mark.asyncio
async def test_mark_unread() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/work_item/read").mock(
            return_value=httpx.Response(
                200,
                json=_envelope({"item_ids": [7], "has_read": False}),
            )
        )
        await client.work_items.mark_read(item_ids=[7], has_read=False)

        assert _body_of(route)["has_read"] is False
    await client.close()


# --------------------------------------------------------------------------
# WorkItemsAPI.statistic
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_statistic_counts() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.get("/open-api/v1/work_item/statistic").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    {
                        "work_item_pending_count": 12,
                        "work_item_unread_count": 3,
                        "work_item_expire_today_count": 2,
                        "work_item_expire_in3_days_count": 5,
                        "work_item_done_count": 40,
                    }
                ),
            )
        )
        stat = await client.work_items.statistic()

        assert isinstance(stat, WorkItemStatistic)
        assert stat.work_item_pending_count == 12
        assert stat.work_item_expire_in3_days_count == 5
        assert stat.work_item_overdue_count is None
    await client.close()


@pytest.mark.parametrize("overdue", [0, 1])
async def test_statistic_keeps_overdue_count(overdue: int) -> None:
    spec = json.loads(_SWAGGER.read_text(encoding="utf-8"))
    response = spec["paths"]["/work_item/statistic"]["get"]["responses"]["200"]
    example = response["content"]["application/json"]["example"]
    example["data"]["work_item_overdue_count"] = overdue
    async with _client() as client, respx.mock(base_url=BASE_URL) as router:
        router.get("/open-api/v1/work_item/statistic").respond(200, json=example)
        stat = await client.work_items.statistic()
        assert stat.work_item_overdue_count == overdue


# --------------------------------------------------------------------------
# WorkItemsAPI.send
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_send_minimal_body() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/work_item/send").mock(
            return_value=httpx.Response(
                200,
                json=_envelope({"approval_id": "appr_send_1", "total": 8}),
            )
        )
        result = await client.work_items.send(
            "请各位在本周五前完成季度盘点",
            recipient_open_ids=["ou_a", "ou_b"],
        )

        assert _body_of(route) == {
            "content": "请各位在本周五前完成季度盘点",
            "recipient_open_ids": ["ou_a", "ou_b"],
        }
        assert isinstance(result, DirectSendResult)
        assert result.approval_id == "appr_send_1"
        assert result.total == 8
    await client.close()


@pytest.mark.asyncio
async def test_send_group_ids_due_and_track() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/work_item/send").mock(
            return_value=httpx.Response(
                200,
                json=_envelope({"approval_id": "appr_2", "total": 3}),
            )
        )
        await client.work_items.send(
            "内容",
            group_ids=[5, 6],
            due_at=date(2026, 12, 1),
            track_progress=True,
        )

        body = _body_of(route)
        assert body["group_ids"] == [5, 6]
        assert body["due_at"] == "2026-12-01"
        assert body["track_progress"] is True
        assert "recipient_open_ids" not in body
    await client.close()


@pytest.mark.asyncio
async def test_send_requires_recipients() -> None:
    client = _client()
    with pytest.raises(ValueError):
        await client.work_items.send("内容")
    await client.close()


@pytest.mark.asyncio
async def test_send_rejects_empty_content() -> None:
    client = _client()
    with pytest.raises(ValueError):
        await client.work_items.send("  ", recipient_open_ids=["ou_a"])
    await client.close()


@pytest.mark.parametrize(("due", "expected"), [
    ("2026-12-10", "2026-12-10"),
    ("2026-12-10 15:30", "2026-12-10 15:30"),
    (datetime(2026, 12, 10, 15, 30), "2026-12-10 15:30"),
    (datetime(2026, 12, 9, 16, tzinfo=timezone.utc), "2026-12-10 00:00"),
    # 上海曾使用夏令时，固定偏移量会把此例的日期算早一天。
    (datetime(1990, 7, 1, 15, 30, tzinfo=timezone.utc), "1990-07-02 00:30"),
])
async def test_send_due_text(due, expected) -> None:
    async with _client() as client, respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/work_item/send").respond(
            200, json=_envelope({"approval_id": "appr_1", "total": 1})
        )
        await client.work_items.send("内容", recipient_open_ids=["ou_a"], due_at=due)
        assert _body_of(route) == {
            "content": "内容", "recipient_open_ids": ["ou_a"], "due_at": expected,
        }


async def test_send_without_timezone_database(monkeypatch) -> None:
    def unavailable(key):
        raise ZoneInfoNotFoundError(key)

    monkeypatch.setattr("emoo.work_items.client.ZoneInfo", unavailable)
    async with _client() as client, respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/work_item/send").respond(
            200, json=_envelope({"approval_id": "appr_1", "total": 1})
        )
        current = datetime(2026, 12, 9, 16, tzinfo=timezone.utc)
        await client.work_items.send("内容", group_ids=[1], due_at=current)
        assert _body_of(route)["due_at"] == "2026-12-10 00:00"
        with pytest.raises(ValueError, match="tzdata"):
            historical = datetime(1990, 7, 1, 15, tzinfo=timezone.utc)
            await client.work_items.send("内容", group_ids=[1], due_at=historical)
        assert route.call_count == 1


@pytest.mark.asyncio
async def test_send_recipient_not_found() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/work_item/send").mock(
            return_value=httpx.Response(
                200,
                json={"code": 4012, "message": "data_not_found", "data": None},
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.work_items.send(
                "内容", recipient_open_ids=["ou_ghost"]
            )
        assert exc.value.code == 4012
    await client.close()


# --------------------------------------------------------------------------
# WorkItemsAPI.list_sent
# --------------------------------------------------------------------------


@pytest.mark.parametrize(("raw", "expected"), [
    ("2026-12-10", date(2026, 12, 10)),
    ("2026-12-10 15:30", datetime(2026, 12, 10, 15, 30)),
    ("2026-12-10 00:00", datetime(2026, 12, 10)),
    ("2026-12-10T00:00:00+00:00", datetime(2026, 12, 10, tzinfo=timezone.utc)),
    (None, None),
])
async def test_sent_due_precision(raw, expected) -> None:
    """旧版纯日期仍是 date，显式午夜必须保留为 datetime。"""
    item = {"content": "内容", "due_at": raw}
    page = {"total": 1, "page_size": 20, "current_page": 1, "total_pages": 1, "results": [item]}
    async with _client() as client, respx.mock(base_url=BASE_URL) as router:
        router.get("/open-api/v1/work_item/sent").respond(200, json=_envelope(page))
        router.get("/open-api/v1/work_item/sent/appr_1/recipients").respond(200, json=_envelope(item))
        batch = (await client.work_items.list_sent()).results[0]
        detail = await client.work_items.list_sent_recipients("appr_1")
        for result in (batch, detail):
            assert type(result.due_at) is type(expected)
            assert result.due_at == expected


@pytest.mark.asyncio
async def test_list_sent_default_query() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.get("/open-api/v1/work_item/sent").mock(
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
                                "approval_id": "appr_send_1",
                                "title": "请各位在本周五前…",
                                "content": "请各位在本周五前完成季度盘点",
                                "sent_at": "2026-01-01T00:00:00Z",
                                "due_at": "2026-12-01",
                                "withdrawn": False,
                                "withdrawn_by_admin": False,
                                "track_item_id": 9,
                                "track_status": "active",
                                "total": 8,
                                "done": 3,
                                "unread": 2,
                            }
                        ],
                    }
                ),
            )
        )
        page = await client.work_items.list_sent()

        assert _query_of(route) == {
            "current_page": "1",
            "page_size": "20",
            "status": "all",
        }
        assert isinstance(page, SentBatchPage)
        batch = page.results[0]
        assert batch.approval_id == "appr_send_1"
        assert batch.due_at is not None
        assert str(batch.due_at) == "2026-12-01"
        assert batch.track_status == "active"
    await client.close()


@pytest.mark.asyncio
async def test_list_sent_status_keyword_pagination() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.get("/open-api/v1/work_item/sent").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    {
                        "total": 0,
                        "page_size": 10,
                        "current_page": 2,
                        "total_pages": 0,
                        "results": [],
                    }
                ),
            )
        )
        await client.work_items.list_sent(
            current_page=2, page_size=10, status="withdrawn", keyword="盘点"
        )

        assert _query_of(route) == {
            "current_page": "2",
            "page_size": "10",
            "status": "withdrawn",
            "keyword": "盘点",
        }
    await client.close()


@pytest.mark.asyncio
async def test_list_sent_rows_carry_recipients() -> None:
    """行内 recipients 原样解析；无收件人是 []，旧版 emoo 不带该字段也是 []。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.get("/open-api/v1/work_item/sent").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    {
                        "total": 3,
                        "page_size": 20,
                        "current_page": 1,
                        "total_pages": 1,
                        "results": [
                            {
                                "approval_id": "appr_1",
                                "total": 8,
                                "recipients": [
                                    {
                                        "type": "user",
                                        "id": 201,
                                        "name": "王总",
                                        "avatar_url": "https://f/k1.png",
                                    },
                                    {
                                        "type": "group",
                                        "id": 7,
                                        "name": "采购部",
                                        "avatar_url": "",
                                    },
                                ],
                            },
                            {"approval_id": "appr_2", "total": 0, "recipients": []},
                            {"approval_id": "appr_3", "total": 3},
                        ],
                    }
                ),
            )
        )
        page = await client.work_items.list_sent()

        first, second, third = page.results
        assert first.recipients == [
            SentBatchRecipient(
                type="user", id=201, name="王总", avatar_url="https://f/k1.png"
            ),
            SentBatchRecipient(type="group", id=7, name="采购部", avatar_url=""),
        ]
        assert second.recipients == []
        assert third.recipients == []
    await client.close()


def _sent_list_swagger() -> tuple[dict[str, Any], dict[str, Any]]:
    """（整份快照, GET /work_item/sent 的 200 JSON 响应定义）。"""
    spec = json.loads(_SWAGGER.read_text(encoding="utf-8"))
    media = spec["paths"]["/work_item/sent"]["get"]["responses"]["200"]["content"][
        "application/json"
    ]
    return spec, media


@pytest.mark.asyncio
async def test_list_sent_parses_swagger_example() -> None:
    """快照里的响应示例能被客户端解析。"""
    _, media = _sent_list_swagger()
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.get("/open-api/v1/work_item/sent").mock(
            return_value=httpx.Response(200, json=media["example"])
        )
        page = await client.work_items.list_sent()

        assert page.results[0].recipients == [
            SentBatchRecipient(type="group", id=7, name="采购部", avatar_url="")
        ]
    await client.close()


def test_sent_list_swagger_contract() -> None:
    """快照列出的响应字段 DTO 都要有——DTO 不拦未知字段，emoo 加字段不会自己报错。"""
    spec, media = _sent_list_swagger()
    schemas = spec["components"]["schemas"]
    page = schemas["SentBatchListResponse"]["properties"]["data"]  # DTO 收 envelope 的 data

    assert media["schema"] == {"$ref": "#/components/schemas/SentBatchListResponse"}
    assert page["properties"]["results"]["items"] == {
        "$ref": "#/components/schemas/SentBatch"
    }
    assert schemas["SentBatch"]["properties"]["recipients"]["items"] == {
        "$ref": "#/components/schemas/SentBatchRecipient"
    }
    for schema, model in (
        (page, SentBatchPage),
        (schemas["SentBatch"], SentBatch),
        (schemas["SentBatchRecipient"], SentBatchRecipient),
    ):
        assert set(schema["properties"]) <= set(model.model_fields), model.__name__


# --------------------------------------------------------------------------
# WorkItemsAPI.list_sent_recipients
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_sent_recipients() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.get("/open-api/v1/work_item/sent/appr_1/recipients").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    {
                        "content": "批次正文",
                        "due_at": None,
                        "withdrawn": False,
                        "withdrawn_by_admin": False,
                        "track_item_id": None,
                        "track_status": None,
                        "recipients": [
                            {
                                "user_id": 5,
                                "name": "张三",
                                "avatar_url": "",
                                "status": "done",
                                "done_at": "2026-01-02T00:00:00Z",
                                "has_read": True,
                            }
                        ],
                    }
                ),
            )
        )
        detail = await client.work_items.list_sent_recipients("appr_1")

        assert isinstance(detail, SentRecipients)
        assert detail.recipients[0].name == "张三"
        assert detail.recipients[0].status == "done"
        assert detail.track_item_id is None
    await client.close()


@pytest.mark.asyncio
async def test_list_sent_recipients_other_owner_not_found() -> None:
    """非发起人读名单 → 4012 不泄露存在性。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.get("/open-api/v1/work_item/sent/appr_x/recipients").mock(
            return_value=httpx.Response(
                200,
                json={"code": 4012, "message": "data_not_found", "data": None},
            )
        )
        with pytest.raises(EmooError):
            await client.work_items.list_sent_recipients("appr_x")
    await client.close()


# --------------------------------------------------------------------------
# WorkItemsAPI.withdraw_sent / track_sent / delete_sent
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_withdraw_sent() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/work_item/sent/appr_1/withdraw").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    {"withdrawn": True, "remaining": 3, "total": 8}
                ),
            )
        )
        result = await client.work_items.withdraw_sent("appr_1")

        assert isinstance(result, WithdrawSentResult)
        assert result.withdrawn is True
        assert result.remaining == 3
        # 无请求体（路径参数操作）
        assert route.calls.last.request.content == b""
    await client.close()


@pytest.mark.asyncio
async def test_track_sent() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/work_item/sent/appr_1/track").mock(
            return_value=httpx.Response(
                200,
                json=_envelope({"track_item_id": 9, "track_status": "active"}),
            )
        )
        result = await client.work_items.track_sent("appr_1")

        assert isinstance(result, TrackSentResult)
        assert result.track_item_id == 9
        assert result.track_status == "active"
    await client.close()


@pytest.mark.asyncio
async def test_delete_sent() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/work_item/sent/delete").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    {"deleted": 1, "approval_ids": ["appr_send_1"]}
                ),
            )
        )
        result = await client.work_items.delete_sent(["appr_send_1"])

        assert _body_of(route) == {"approval_ids": ["appr_send_1"]}
        assert isinstance(result, SentDeleteResult)
        assert result.deleted == 1
    await client.close()


@pytest.mark.asyncio
async def test_delete_sent_rejects_empty() -> None:
    client = _client()
    with pytest.raises(ValueError):
        await client.work_items.delete_sent([])
    await client.close()
