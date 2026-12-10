"""Tests for emoo.kb_table_records (record CRUD)."""

import time
import json
from typing import Any

import httpx
import pytest
import respx

from emoo import Emoo, EmooError
from emoo.kb_table_records import BatchUpdateItem, RecordInfo

BASE_URL = "https://emoo.test"
DEFAULT_USER_ID = "ou_test_user"
TABLE_KEY = "tbl_xxx"


def _client() -> Emoo:
    # 预填 token，不打 token 端点（token 获取/缓存流程由 kb_folders 专项测试覆盖）
    client = Emoo(base_url=BASE_URL, client_id="cid", client_secret="csecret", user_id=DEFAULT_USER_ID)
    client._session.token = "tok_fixed"
    client._session.expires = time.monotonic() + 3600
    return client


def _envelope(data: Any, code: int = 200) -> dict[str, Any]:
    return {"code": code, "message": "success", "data": data}


def _record_info(**over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "id": 1,
        "record_key": "rec_abc",
        "fields": {"name": "张三", "age": 28},
        "created_by": {"id": "ou_xxx", "name": "操作人"},
        "created_at": "2026-01-01T00:00:00Z",
        "updated_by": None,
        "updated_at": None,
    }
    base.update(over)
    return base


def _body_of(route) -> dict[str, Any]:
    return json.loads(route.calls.last.request.read().decode())


# --------------------------------------------------------------------------
# insert
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_insert_basic() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/data/records").mock(
            return_value=httpx.Response(
                200, json=_envelope([_record_info()])
            )
        )
        results = await client.kb_table_records.insert(
            table_key=TABLE_KEY,
            records=[{"name": "张三", "age": 28}],
        )

        assert _body_of(route) == {
            "table_key": TABLE_KEY,
            "records": [{"name": "张三", "age": 28}],
        }
        assert len(results) == 1
        assert results[0].record_key == "rec_abc"
        # created_by.id 是 open_id 字符串（不是 integer）
        assert results[0].created_by is not None
        assert results[0].created_by.id == "ou_xxx"
        assert results[0].fields["name"] == "张三"
    await client.close()


@pytest.mark.asyncio
async def test_insert_multiple_records() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/data/records").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    [
                        _record_info(record_key="rec_a"),
                        _record_info(id=2, record_key="rec_b"),
                    ]
                ),
            )
        )
        results = await client.kb_table_records.insert(
            table_name="员工",
            records=[{"name": "甲"}, {"name": "乙"}],
        )

        body = _body_of(route)
        assert body["table_name"] == "员工"
        assert len(body["records"]) == 2
        assert len(results) == 2
    await client.close()


@pytest.mark.asyncio
async def test_insert_requires_table_id() -> None:
    client = _client()
    with pytest.raises(ValueError):
        await client.kb_table_records.insert(records=[{"x": 1}])
    await client.close()


@pytest.mark.asyncio
async def test_insert_rejects_empty_records() -> None:
    client = _client()
    with pytest.raises(ValueError):
        await client.kb_table_records.insert(table_key=TABLE_KEY, records=[])
    await client.close()


@pytest.mark.asyncio
async def test_insert_rejects_too_many() -> None:
    client = _client()
    too_many = [{"x": i} for i in range(101)]
    with pytest.raises(ValueError):
        await client.kb_table_records.insert(
            table_key=TABLE_KEY, records=too_many
        )
    await client.close()


# --------------------------------------------------------------------------
# update
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_update_by_record_key() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.put("/open-api/v1/data/records").mock(
            return_value=httpx.Response(
                200, json=_envelope(_record_info(fields={"age": 29}))
            )
        )
        result = await client.kb_table_records.update(
            table_key=TABLE_KEY,
            record_key="rec_abc",
            fields={"age": 29},
        )

        assert _body_of(route) == {
            "table_key": TABLE_KEY,
            "record_key": "rec_abc",
            "fields": {"age": 29},
        }
        assert result.fields == {"age": 29}
    await client.close()


@pytest.mark.asyncio
async def test_update_by_record_title() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.put("/open-api/v1/data/records").mock(
            return_value=httpx.Response(200, json=_envelope(_record_info()))
        )
        await client.kb_table_records.update(
            table_name="员工",
            record_title="张三",
            fields={"age": 30},
        )

        assert _body_of(route) == {
            "table_name": "员工",
            "record_title": "张三",
            "fields": {"age": 30},
        }
    await client.close()


@pytest.mark.asyncio
async def test_update_requires_record_locator() -> None:
    client = _client()
    with pytest.raises(ValueError):
        await client.kb_table_records.update(
            table_key=TABLE_KEY, fields={"age": 30}
        )
    await client.close()


@pytest.mark.asyncio
async def test_update_requires_table_id() -> None:
    client = _client()
    with pytest.raises(ValueError):
        await client.kb_table_records.update(
            record_key="rec_abc", fields={"age": 30}
        )
    await client.close()


@pytest.mark.asyncio
async def test_update_rejects_empty_fields() -> None:
    client = _client()
    with pytest.raises(ValueError):
        await client.kb_table_records.update(
            table_key=TABLE_KEY, record_key="rec_abc", fields={}
        )
    await client.close()


# --------------------------------------------------------------------------
# delete
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_delete_by_record_keys() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.delete("/open-api/v1/data/records").mock(
            return_value=httpx.Response(
                200, json=_envelope({"deleted_count": 2})
            )
        )
        count = await client.kb_table_records.delete(
            table_key=TABLE_KEY, record_keys=["rec_a", "rec_b"]
        )

        assert _body_of(route) == {
            "table_key": TABLE_KEY,
            "record_keys": ["rec_a", "rec_b"],
        }
        assert count == 2
    await client.close()


@pytest.mark.asyncio
async def test_delete_by_record_titles() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.delete("/open-api/v1/data/records").mock(
            return_value=httpx.Response(
                200, json=_envelope({"deleted_count": 1})
            )
        )
        await client.kb_table_records.delete(
            table_name="员工", record_titles=["张三"]
        )

        assert _body_of(route) == {
            "table_name": "员工",
            "record_titles": ["张三"],
        }
    await client.close()


@pytest.mark.asyncio
async def test_delete_requires_locator() -> None:
    client = _client()
    with pytest.raises(ValueError):
        await client.kb_table_records.delete(table_key=TABLE_KEY)
    await client.close()


@pytest.mark.asyncio
async def test_delete_rejects_too_many() -> None:
    client = _client()
    too_many = [f"rec_{i}" for i in range(101)]
    with pytest.raises(ValueError):
        await client.kb_table_records.delete(
            table_key=TABLE_KEY, record_keys=too_many
        )
    await client.close()


# --------------------------------------------------------------------------
# list
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_default_pagination() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/data/records/list").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    {
                        "total": 0,
                        "page_size": 20,
                        "current_page": 1,
                        "total_pages": 0,
                        "results": [],
                    }
                ),
            )
        )
        result = await client.kb_table_records.list(table_key=TABLE_KEY)

        body = _body_of(route)
        assert body == {
            "table_key": TABLE_KEY,
            "page_size": 20,
            "current_page": 1,
        }
        assert result.total == 0
        assert result.results == []
    await client.close()


@pytest.mark.asyncio
async def test_list_with_filters_and_sort() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/data/records/list").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    {
                        "total": 1,
                        "page_size": 50,
                        "current_page": 2,
                        "total_pages": 1,
                        "results": [_record_info()],
                    }
                ),
            )
        )
        await client.kb_table_records.list(
            table_key=TABLE_KEY,
            page_size=50,
            current_page=2,
            filters=["age:gte:18", "name:eq:张三", "remark:contains:紧急"],
            sort="created_at:desc",
        )

        body = _body_of(route)
        # filters 原样透传（含新增的 contains op），格式由 emoo 校验
        assert body["filters"] == [
            "age:gte:18",
            "name:eq:张三",
            "remark:contains:紧急",
        ]
        assert body["sort"] == "created_at:desc"
        assert body["page_size"] == 50
        assert body["current_page"] == 2
    await client.close()


@pytest.mark.asyncio
async def test_list_requires_table_id() -> None:
    client = _client()
    with pytest.raises(ValueError):
        await client.kb_table_records.list()
    await client.close()


# --------------------------------------------------------------------------
# list_all
# --------------------------------------------------------------------------


def _list_page_payload(
    results: list[dict[str, Any]],
    *,
    total: int,
    total_pages: int,
    page_size: int = 100,
    current_page: int = 1,
) -> dict[str, Any]:
    return {
        "total": total,
        "page_size": page_size,
        "current_page": current_page,
        "total_pages": total_pages,
        "results": results,
    }


@pytest.mark.asyncio
async def test_list_all_single_page() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/data/records/list").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    _list_page_payload(
                        [
                            _record_info(record_key="rec_a"),
                            _record_info(id=2, record_key="rec_b"),
                        ],
                        total=2,
                        total_pages=1,
                    )
                ),
            )
        )
        records = await client.kb_table_records.list_all(table_key=TABLE_KEY)

        assert len(route.calls) == 1
        body = _body_of(route)
        assert body["page_size"] == 100
        assert body["current_page"] == 1
        assert [r.record_key for r in records] == ["rec_a", "rec_b"]
    await client.close()


@pytest.mark.asyncio
async def test_list_all_multi_page_merges_in_order() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/data/records/list").mock(
            side_effect=[
                httpx.Response(
                    200,
                    json=_envelope(
                        _list_page_payload(
                            [
                                _record_info(record_key="rec_a"),
                                _record_info(id=2, record_key="rec_b"),
                            ],
                            total=3,
                            total_pages=2,
                        )
                    ),
                ),
                httpx.Response(
                    200,
                    json=_envelope(
                        _list_page_payload(
                            [_record_info(id=3, record_key="rec_c")],
                            total=3,
                            total_pages=2,
                            current_page=2,
                        )
                    ),
                ),
            ]
        )
        records = await client.kb_table_records.list_all(
            table_key=TABLE_KEY, filters=["age:gte:18"], sort="age:asc"
        )

        assert [r.record_key for r in records] == ["rec_a", "rec_b", "rec_c"]
        pages_requested = [
            json.loads(c.request.read().decode())["current_page"]
            for c in route.calls
        ]
        assert pages_requested == [1, 2]
        body = _body_of(route)
        assert body["filters"] == ["age:gte:18"]
        assert body["sort"] == "age:asc"
    await client.close()


@pytest.mark.asyncio
async def test_list_all_dedupes_when_pages_shift() -> None:
    """并发写入导致翻页移位：第 2 页重复出现第 1 页记录，按 record_key 去重。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/data/records/list").mock(
            side_effect=[
                httpx.Response(
                    200,
                    json=_envelope(
                        _list_page_payload(
                            [_record_info(record_key="rec_a")],
                            total=2,
                            total_pages=2,
                        )
                    ),
                ),
                httpx.Response(
                    200,
                    json=_envelope(
                        _list_page_payload(
                            [
                                _record_info(record_key="rec_a"),
                                _record_info(id=2, record_key="rec_b"),
                            ],
                            total=3,
                            total_pages=2,
                            current_page=2,
                        )
                    ),
                ),
            ]
        )
        records = await client.kb_table_records.list_all(table_key=TABLE_KEY)

        assert [r.record_key for r in records] == ["rec_a", "rec_b"]
    await client.close()


@pytest.mark.asyncio
async def test_list_all_empty_table() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/data/records/list").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(_list_page_payload([], total=0, total_pages=0)),
            )
        )
        records = await client.kb_table_records.list_all(table_key=TABLE_KEY)

        assert records == []
        assert len(route.calls) == 1
    await client.close()


@pytest.mark.asyncio
async def test_list_all_stops_on_shrunken_table() -> None:
    """翻页期间表被清空：第 2 页空结果，停止不再请求第 3 页。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/data/records/list").mock(
            side_effect=[
                httpx.Response(
                    200,
                    json=_envelope(
                        _list_page_payload(
                            [_record_info(record_key="rec_a")],
                            total=2,
                            total_pages=2,
                        )
                    ),
                ),
                httpx.Response(
                    200,
                    json=_envelope(
                        _list_page_payload([], total=0, total_pages=0, current_page=2)
                    ),
                ),
            ]
        )
        records = await client.kb_table_records.list_all(table_key=TABLE_KEY)

        assert [r.record_key for r in records] == ["rec_a"]
        assert len(route.calls) == 2
    await client.close()


@pytest.mark.asyncio
async def test_list_all_requires_table_id() -> None:
    client = _client()
    with pytest.raises(ValueError):
        await client.kb_table_records.list_all()
    await client.close()


@pytest.mark.asyncio
async def test_list_all_max_pages_stop_loss() -> None:
    """止损：超过 max_pages 直接 raise，不静默截断（截断会让反查/查重假阴性）。"""
    client = _client()

    def _always_more(request: httpx.Request) -> httpx.Response:
        page = json.loads(request.read().decode())["current_page"]
        return httpx.Response(
            200,
            json=_envelope(
                _list_page_payload(
                    [_record_info(id=page, record_key=f"rec_{page}")],
                    total=10_000,
                    total_pages=999,
                    current_page=page,
                )
            ),
        )

    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/data/records/list").mock(
            side_effect=_always_more
        )
        with pytest.raises(ValueError, match="max_pages"):
            await client.kb_table_records.list_all(
                table_key=TABLE_KEY, max_pages=3
            )
        assert len(route.calls) == 3
    await client.close()


# --------------------------------------------------------------------------
# batch_update
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_batch_update_with_model_excludes_unset() -> None:
    """BatchUpdateItem 走 exclude_unset：record_title 不传时不带。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/data/records/batch-update").mock(
            return_value=httpx.Response(
                200,
                json=_envelope([_record_info(), _record_info(id=2, record_key="rec_b")]),
            )
        )
        results = await client.kb_table_records.batch_update(
            table_key=TABLE_KEY,
            records=[
                BatchUpdateItem(record_key="rec_abc", fields={"age": 30}),
                BatchUpdateItem(record_title="李四", fields={"age": 25}),
            ],
        )

        body = _body_of(route)
        assert body["table_key"] == TABLE_KEY
        assert body["records"] == [
            {"record_key": "rec_abc", "fields": {"age": 30}},
            {"record_title": "李四", "fields": {"age": 25}},
        ]
        assert len(results) == 2
    await client.close()


@pytest.mark.asyncio
async def test_batch_update_with_dict_passes_through() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/data/records/batch-update").mock(
            return_value=httpx.Response(200, json=_envelope([_record_info()]))
        )
        await client.kb_table_records.batch_update(
            table_key=TABLE_KEY,
            records=[{"record_key": "rec_abc", "fields": {"x": 1}}],
        )

        # dict 原样透传
        assert _body_of(route)["records"] == [
            {"record_key": "rec_abc", "fields": {"x": 1}}
        ]
    await client.close()


@pytest.mark.asyncio
async def test_batch_update_requires_table_id() -> None:
    client = _client()
    with pytest.raises(ValueError):
        await client.kb_table_records.batch_update(
            records=[BatchUpdateItem(record_key="rec_abc", fields={"x": 1})]
        )
    await client.close()


@pytest.mark.asyncio
async def test_batch_update_rejects_empty() -> None:
    client = _client()
    with pytest.raises(ValueError):
        await client.kb_table_records.batch_update(
            table_key=TABLE_KEY, records=[]
        )
    await client.close()


# --------------------------------------------------------------------------
# polymorphic fields parsing
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_response_polymorphic_fields() -> None:
    """fields 内 SELECT/USER/FILE 等多态值原样保留，schema 不约束。"""
    client = _client()
    poly_fields = {
        "name": "张三",
        "tags": ["技术", "管理"],
        "owner": {"id": "ou_abc", "name": "张三"},
        "attachments": [
            {"file_key": "fk_1", "name": "a.pdf", "size": 100, "url": "https://x/a"}
        ],
    }
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/data/records").mock(
            return_value=httpx.Response(
                200, json=_envelope([_record_info(fields=poly_fields)])
            )
        )
        results = await client.kb_table_records.insert(
            table_key=TABLE_KEY, records=[{"name": "张三"}]
        )

        info: RecordInfo = results[0]
        assert info.fields["tags"] == ["技术", "管理"]
        assert info.fields["owner"] == {"id": "ou_abc", "name": "张三"}
        assert info.fields["attachments"][0]["file_key"] == "fk_1"
    await client.close()


# --------------------------------------------------------------------------
# error handling
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_table_not_found_raises() -> None:
    """4133 = base_table_not_found."""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/data/records").mock(
            return_value=httpx.Response(
                200,
                json={
                    "code": 4133,
                    "message": "base_table_not_found",
                    "data": None,
                },
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.kb_table_records.insert(
                table_key="tbl_missing", records=[{"x": 1}]
            )
        assert exc.value.code == 4133
    await client.close()


@pytest.mark.asyncio
async def test_record_not_found_raises() -> None:
    """4140 = base_record_not_found."""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.put("/open-api/v1/data/records").mock(
            return_value=httpx.Response(
                200,
                json={
                    "code": 4140,
                    "message": "base_record_not_found",
                    "data": None,
                },
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.kb_table_records.update(
                table_key=TABLE_KEY,
                record_title="不存在的人",
                fields={"age": 30},
            )
        assert exc.value.code == 4140
    await client.close()


@pytest.mark.asyncio
async def test_record_field_invalid_raises() -> None:
    """4142 = base_record_field_invalid."""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/data/records").mock(
            return_value=httpx.Response(
                200,
                json={
                    "code": 4142,
                    "message": "base_record_field_invalid",
                    "data": {"field": "unknown_col"},
                },
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.kb_table_records.insert(
                table_key=TABLE_KEY, records=[{"unknown_col": "x"}]
            )
        assert exc.value.code == 4142
    await client.close()


@pytest.mark.asyncio
async def test_select_value_invalid_raises() -> None:
    """4200 = base_record_select_value_invalid."""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/data/records").mock(
            return_value=httpx.Response(
                200,
                json={
                    "code": 4200,
                    "message": "base_record_select_value_invalid",
                    "data": None,
                },
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.kb_table_records.insert(
                table_key=TABLE_KEY,
                records=[{"dept": "未知部门"}],
            )
        assert exc.value.code == 4200
    await client.close()


@pytest.mark.asyncio
async def test_open_id_invalid_raises() -> None:
    """4210 = base_open_id_invalid（USER 字段 open_id 无效）。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.put("/open-api/v1/data/records").mock(
            return_value=httpx.Response(
                200,
                json={
                    "code": 4210,
                    "message": "base_open_id_invalid",
                    "data": {"invalid_open_ids": ["ou_unknown"]},
                },
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.kb_table_records.update(
                table_key=TABLE_KEY,
                record_key="rec_abc",
                fields={"owner": "ou_unknown"},
            )
        assert exc.value.code == 4210
    await client.close()


@pytest.mark.asyncio
async def test_record_title_not_unique_raises() -> None:
    """4143 = base_record_title_not_unique（record_title 对应多条记录）。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.put("/open-api/v1/data/records").mock(
            return_value=httpx.Response(
                200,
                json={
                    "code": 4143,
                    "message": "base_record_title_not_unique",
                    "data": None,
                },
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.kb_table_records.update(
                table_key=TABLE_KEY, record_title="张三", fields={"age": 30}
            )
        assert exc.value.code == 4143
    await client.close()


@pytest.mark.asyncio
async def test_reference_record_key_invalid_raises() -> None:
    """4213 = base_record_key_invalid（REFERENCE 字段 record_key 不存在）。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/data/records").mock(
            return_value=httpx.Response(
                200,
                json={
                    "code": 4213,
                    "message": "base_record_key_invalid",
                    "data": None,
                },
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.kb_table_records.insert(
                table_key=TABLE_KEY, records=[{"dept": "rec_missing"}]
            )
        assert exc.value.code == 4213
    await client.close()


@pytest.mark.asyncio
async def test_file_key_not_confirmed_raises_with_file_keys() -> None:
    """FILE 字段引用非本工作区已 confirm 的文件 → 4041，data.file_keys 带出 key。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/data/records/batch-update").mock(
            return_value=httpx.Response(
                200,
                json={
                    "code": 4041,
                    "message": "file_not_found",
                    "data": {"file_keys": ["fk_foreign"]},
                },
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.kb_table_records.batch_update(
                table_key=TABLE_KEY,
                records=[
                    {"record_key": "rec_abc", "fields": {"attachments": ["fk_foreign"]}}
                ],
            )
        assert exc.value.code == 4041
        assert exc.value.data == {"file_keys": ["fk_foreign"]}
    await client.close()


@pytest.mark.asyncio
async def test_http_400_validation_error_raises() -> None:
    """DRF 字段校验失败是 HTTP 400 + body.code=400 validation_error（不再是 4015）。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/data/records/list").mock(
            return_value=httpx.Response(
                400,
                json={"code": 400, "message": "validation_error", "data": None},
            )
        )
        with pytest.raises(EmooError) as exc:
            # page_size 超出 1-100：emoo 以 HTTP 400 拒绝
            await client.kb_table_records.list(table_key=TABLE_KEY, page_size=200)
        assert (exc.value.code, exc.value.status_code, exc.value.message) == (
            400,
            400,
            "validation_error",
        )
    await client.close()


@pytest.mark.asyncio
async def test_http_401_raises() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.delete("/open-api/v1/data/records").mock(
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
            await client.kb_table_records.delete(
                table_key=TABLE_KEY, record_keys=["rec_abc"]
            )
        assert exc.value.status_code == 401
    await client.close()
