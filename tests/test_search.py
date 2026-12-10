"""Tests for emoo.search (文档检索 + 游标分页)."""

import time
import json
from typing import Any

import httpx
import pytest
import respx

from emoo import Emoo, EmooError
from emoo.search import CursorListResult, DocInfo, FilterCondition, SearchResult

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


def _doc(**over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "id": 101,
        "app_doc_id": "app_doc_1",
        "title": "测试文档",
        "url": "https://x/docs/101",
        "app_created_at": "2026-01-01T00:00:00Z",
        "app_updated_at": "2026-01-02T00:00:00Z",
        "content_type": "text",
        "content": "hello world",
        "doc_group": {
            "id": 7,
            "app_group_id": "g_1",
            "app_group_name": "默认分组",
            "app_group_desc": None,
            "url": "https://x/groups/7",
        },
        "ws_app": {
            "id": 5,
            "title": "wiki",
            "ws_app_key": "wapp_xxx",
            "app_id": 42,
            "app_name": "知识库",
        },
    }
    base.update(over)
    return base


def _body_of(route) -> dict[str, Any]:
    return json.loads(route.calls.last.request.read().decode())


def _query_of(route) -> dict[str, str]:
    return dict(route.calls.last.request.url.params)


# --------------------------------------------------------------------------
# search
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_search_minimal_body() -> None:
    """不传任何可选参数 → body 为 {}。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/search").mock(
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
        result = await client.search.search()

        assert _body_of(route) == {}
        assert isinstance(result, SearchResult)
        assert result.results == []
    await client.close()


@pytest.mark.asyncio
async def test_search_basic_with_all_params() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/search").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    {
                        "total": 1,
                        "page_size": 10,
                        "current_page": 1,
                        "total_pages": 1,
                        "results": [_doc()],
                    }
                ),
            )
        )
        result = await client.search.search(
            keyword="测试",
            ws_agent_key="wagent_abc",
            current_page=1,
            page_size=10,
            text_format="markdown",
        )

        body = _body_of(route)
        assert body == {
            "keyword": "测试",
            "ws_agent_key": "wagent_abc",
            "current_page": 1,
            "page_size": 10,
            "text_format": "markdown",
        }
        assert result.total == 1
        assert len(result.results) == 1
    await client.close()


@pytest.mark.asyncio
async def test_search_filter_conditions_mixed() -> None:
    """filter_conditions 支持混合 FilterCondition 实例 + dict；二维 OR/AND 结构保留。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/search").mock(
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
        await client.search.search(
            keyword="x",
            filter_conditions=[
                # (A AND B) OR C
                [
                    FilterCondition(
                        field="ws_app.ws_app_key", operator="eq", value="wapp_1"
                    ),
                    {"field": "doc_group.id", "operator": "in", "value": [1, 2]},
                ],
                [
                    {"field": "app_updated_at", "operator": "gte", "value": 1700000000},
                ],
            ],
        )

        body = _body_of(route)
        assert body["filter_conditions"] == [
            [
                {"field": "ws_app.ws_app_key", "operator": "eq", "value": "wapp_1"},
                {"field": "doc_group.id", "operator": "in", "value": [1, 2]},
            ],
            [
                {"field": "app_updated_at", "operator": "gte", "value": 1700000000},
            ],
        ]
    await client.close()


@pytest.mark.asyncio
async def test_search_response_parses_doc_info() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/search").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    {
                        "total": 1,
                        "page_size": 50,
                        "current_page": 1,
                        "total_pages": 1,
                        "results": [_doc()],
                    }
                ),
            )
        )
        result = await client.search.search(keyword="x")

        doc: DocInfo = result.results[0]
        assert doc.id == 101
        assert doc.title == "测试文档"
        assert doc.doc_group is not None
        assert doc.doc_group.id == 7
        assert doc.doc_group.app_group_name == "默认分组"
        assert doc.ws_app is not None
        assert doc.ws_app.ws_app_key == "wapp_xxx"
    await client.close()


@pytest.mark.asyncio
async def test_search_response_handles_null_nested() -> None:
    """doc_group / ws_app 后端可返回 null。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/search").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    {
                        "total": 1,
                        "page_size": 50,
                        "current_page": 1,
                        "total_pages": 1,
                        "results": [_doc(doc_group=None, ws_app=None, content=None)],
                    }
                ),
            )
        )
        result = await client.search.search(keyword="x")

        doc = result.results[0]
        assert doc.doc_group is None
        assert doc.ws_app is None
        assert doc.content is None
    await client.close()


@pytest.mark.asyncio
async def test_search_json_content_is_dict() -> None:
    """content_type=json 的文档（知识库表行）content 是整行字段对象——
    swagger `content: string` 与其 content_type 枚举内部矛盾（2026-08-29
    实测），DTO 宽容收 str | dict（见 DocInfo docstring）。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/search").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    {
                        "total": 1,
                        "page_size": 50,
                        "current_page": 1,
                        "total_pages": 1,
                        "results": [
                            _doc(
                                title="客户台账使用说明",
                                content_type="json",
                                content={"标题": "客户台账使用说明", "内容": "# 客户…"},
                                doc_group={
                                    "id": 8,
                                    "app_group_id": "tb_help",
                                    "app_group_name": "台账使用帮助",
                                    "app_group_desc": None,
                                    "url": None,
                                },
                            )
                        ],
                    }
                ),
            )
        )
        result = await client.search.search(keyword="客户")

        doc = result.results[0]
        assert doc.content_type == "json"
        assert isinstance(doc.content, dict)
        assert doc.content["标题"] == "客户台账使用说明"
        assert doc.doc_group is not None
        assert doc.doc_group.app_group_id == "tb_help"
    await client.close()


# --------------------------------------------------------------------------
# list_by_cursor
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_by_cursor_first_page() -> None:
    """首次不传 cursor。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/data").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    {
                        "page_size": 100,
                        "has_more": True,
                        "next_cursor": "eyJwYWdlIjoxfQ==",
                        "results": [_doc(id=1), _doc(id=2)],
                    }
                ),
            )
        )
        result = await client.search.list_by_cursor(page_size=100)

        assert _body_of(route) == {"page_size": 100}
        assert isinstance(result, CursorListResult)
        assert result.has_more is True
        assert result.next_cursor == "eyJwYWdlIjoxfQ=="
        assert len(result.results) == 2
    await client.close()


@pytest.mark.asyncio
async def test_list_by_cursor_continue() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/data").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    {
                        "page_size": 100,
                        "has_more": False,
                        "next_cursor": None,
                        "results": [],
                    }
                ),
            )
        )
        result = await client.search.list_by_cursor(
            cursor="eyJwYWdlIjoyfQ==", page_size=100, text_format="markdown"
        )

        body = _body_of(route)
        assert body == {
            "cursor": "eyJwYWdlIjoyfQ==",
            "page_size": 100,
            "text_format": "markdown",
        }
        assert result.has_more is False
        assert result.next_cursor is None
    await client.close()


@pytest.mark.asyncio
async def test_list_by_cursor_empty_body() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/data").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    {
                        "page_size": 50,
                        "has_more": False,
                        "next_cursor": None,
                        "results": [],
                    }
                ),
            )
        )
        await client.search.list_by_cursor()

        assert _body_of(route) == {}
    await client.close()


@pytest.mark.asyncio
async def test_list_by_cursor_filter_conditions() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/data").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    {
                        "page_size": 100,
                        "has_more": False,
                        "next_cursor": None,
                        "results": [],
                    }
                ),
            )
        )
        await client.search.list_by_cursor(
            page_size=100,
            filter_conditions=[
                [
                    FilterCondition(field="ws_app.app_id", operator="eq", value=42),
                ]
            ],
        )

        body = _body_of(route)
        assert body["filter_conditions"] == [
            [{"field": "ws_app.app_id", "operator": "eq", "value": 42}]
        ]
    await client.close()


# --------------------------------------------------------------------------
# error handling
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_search_invalid_ws_agent_key_raises() -> None:
    """4092 = invalid_open_api_ws_agent_key（HTTP 200，body code=4092）。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/search").mock(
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
            await client.search.search(ws_agent_key="wagent_missing")
        assert exc.value.code == 4092
    await client.close()


@pytest.mark.asyncio
async def test_search_invalid_user_id_body_raises() -> None:
    """4084 in body（HTTP 200）。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/search").mock(
            return_value=httpx.Response(
                200,
                json={
                    "code": 4084,
                    "message": "invalid_open_api_user_id",
                    "data": None,
                },
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.search.search(keyword="x")
        assert exc.value.code == 4084
    await client.close()


@pytest.mark.asyncio
async def test_list_by_cursor_http_401_raises() -> None:
    """HTTP 401（认证失败）。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/data").mock(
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
            await client.search.list_by_cursor()
        assert exc.value.status_code == 401
    await client.close()


@pytest.mark.asyncio
async def test_search_response_preserves_json_table_record() -> None:
    """知识库表行 content 是字段对象，不能当文本丢失或拒收。"""
    client = _client()
    fields = {"标题": "项目操作说明", "内容": "# 项目操作说明\n保存前核对修改。"}
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/search").mock(return_value=httpx.Response(
            200, json=_envelope({
                "total": 1, "page_size": 10, "current_page": 1, "total_pages": 1,
                "results": [_doc(content_type="json", content=fields)],
            }),
        ))
        result = await client.search.search(keyword="保存")
        assert result.results[0].content == fields
    await client.close()


@pytest.mark.parametrize("content", [["unexpected"], 123, True])
def test_search_content_rejects_non_contract_shapes(content):
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        DocInfo(id=1, content=content)


# --------------------------------------------------------------------------
# GET /data/doc（文档详情，首页外皮定制新增）
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_doc_by_doc_id_returns_doc_info() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.get("/open-api/v1/data/doc").mock(
            return_value=httpx.Response(200, json=_envelope(_doc()))
        )
        doc = await client.search.get_doc(doc_id=101, text_format="plain")

        assert _query_of(route) == {"doc_id": "101", "text_format": "plain"}
        assert isinstance(doc, DocInfo)
        assert doc.id == 101
        assert doc.title == "测试文档"
    await client.close()


@pytest.mark.asyncio
async def test_get_doc_by_doc_key_returns_kb_doc_detail() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.get("/open-api/v1/data/doc").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    {
                        "id": 5,
                        "doc_key": "dk_xxx",
                        "ws_app_id": 3,
                        "title": "产品手册",
                        "summary": None,
                        "content_text": "<p>……富文本正文……</p>",
                        "file_key": None,
                        "extra": None,
                        "scope": "all",
                        "folder_id": 2,
                        "folder_path": [
                            {"id": 1, "name": "产品资料"},
                            {"id": 2, "name": "手册"},
                        ],
                        "created_at": "2026-01-01T00:00:00Z",
                    }
                ),
            )
        )
        doc = await client.search.get_doc(doc_key="dk_xxx")

        from emoo.search import KbDocDetail

        assert _query_of(route) == {"doc_key": "dk_xxx"}
        assert isinstance(doc, KbDocDetail)
        assert doc.doc_key == "dk_xxx"
        assert doc.folder_path == [
            {"id": 1, "name": "产品资料"},
            {"id": 2, "name": "手册"},
        ]
        assert doc.content_text.startswith("<p>")
    await client.close()


@pytest.mark.asyncio
async def test_get_doc_requires_exactly_one_locator() -> None:
    client = _client()
    with pytest.raises(ValueError):
        await client.search.get_doc()
    with pytest.raises(ValueError):
        await client.search.get_doc(doc_id=1, doc_key="dk")
    await client.close()


@pytest.mark.asyncio
async def test_get_doc_no_permission_4012() -> None:
    """无权限/不存在一律 4012，不区分原因。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.get("/open-api/v1/data/doc").mock(
            return_value=httpx.Response(
                200,
                json={"code": 4012, "message": "data_not_found", "data": None},
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.search.get_doc(doc_key="dk_secret")
        assert exc.value.code == 4012
    await client.close()


# --------------------------------------------------------------------------
# POST /search/filter_candidates（搜索筛选候选，首页外皮定制新增）
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_filter_candidates_body_matches_search() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/search/filter_candidates").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    {
                        "authors": [{"author": {"id": 3, "name": "张三"},
                                     "count": 12}],
                        "doc_groups": [{"id": 7, "name": "销售部", "count": 8}],
                        "ws_apps": [
                            {"ws_app_key": "app_xxx", "name": "飞书", "count": 20}
                        ],
                    }
                ),
            )
        )
        result = await client.search.filter_candidates(
            keyword="销量",
            filter_conditions=[
                [
                    {
                        "field": "ws_app.ws_app_key",
                        "operator": "eq",
                        "value": "app_xxx",
                    }
                ]
            ],
        )

        body = _body_of(route)
        assert body["keyword"] == "销量"
        assert body["filter_conditions"] == [
            [{"field": "ws_app.ws_app_key", "operator": "eq", "value": "app_xxx"}]
        ]
        assert "current_page" not in body and "page_size" not in body

        from emoo.search import FilterCandidates, WsAppUser

        assert isinstance(result, FilterCandidates)
        # author 定型为 WsAppUser（数据源侧用户，无 open_id——口径已确认接受）
        assert isinstance(result.authors[0].author, WsAppUser)
        assert result.authors[0].author.id == 3
        assert result.authors[0].author.name == "张三"
        assert result.authors[0].author.avatar_url is None
        assert result.authors[0].count == 12
        assert result.doc_groups[0].count == 8
        assert result.ws_apps[0].ws_app_key == "app_xxx"
    await client.close()


@pytest.mark.asyncio
async def test_filter_candidates_null_data_returns_none() -> None:
    """swagger 标注 data 可为 null——null 返回 None 而非抛错。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/search/filter_candidates").mock(
            return_value=httpx.Response(
                200, json={"code": 200, "message": "success", "data": None}
            )
        )
        assert await client.search.filter_candidates() is None
    await client.close()
