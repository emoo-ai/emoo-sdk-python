"""emoo 搜索能力 API（见 specs）。

常用端点：
- `search`：POST /search 按关键词检索用户可见的文档
- `list_by_cursor`：POST /data 游标分页批量拉取文档（不支持 keyword /
  ws_agent_key，适用大数据量导出；首次不传 cursor，has_more=False 时结束）
- `get_doc`：GET /data/doc 文档详情含正文（doc_id / doc_key 二选一定位，
  响应结构不同——首页外皮定制新增）
- `filter_candidates`：POST /search/filter_candidates 搜索筛选候选
  （请求体与 search 一致——首页外皮定制新增）

- `aggregate`：按可见数据聚合统计。

`filter_conditions` 是二维数组：外层 OR、内层 AND——`[[A, B], [C]]` 即
`(A AND B) OR C`。客户端不强校验条件结构，让 emoo 后端兜底。
"""

from typing import Any

from .types import (
    CursorListResult,
    DocInfo,
    FilterCandidates,
    FilterCondition,
    KbDocDetail,
    SearchResult,
)

__all__ = ["SearchAPI"]

_SEARCH_PATH = "/open-api/v1/search"
_DATA_PATH = "/open-api/v1/data"
_DATA_DOC_PATH = "/open-api/v1/data/doc"
_FILTER_CANDIDATES_PATH = "/open-api/v1/search/filter_candidates"


def _dump_filter_conditions(
    rows: list[list[FilterCondition | dict[str, Any]]] | None,
) -> list[list[dict[str, Any]]] | None:
    """二维 filter_conditions 转 list of list of dict。

    每条 item：FilterCondition 实例走 model_dump（享受 pydantic 校验）；
    dict 原样透传（caller 自己保证结构）。None 不写入 body。
    """
    if rows is None:
        return None
    return [
        [c.model_dump() if isinstance(c, FilterCondition) else c for c in row]
        for row in rows
    ]


def _build_search_body(
    *,
    keyword: str | None,
    ws_agent_key: str | None,
    current_page: int | None,
    page_size: int | None,
    text_format: str | None,
    filter_conditions: list[list[FilterCondition | dict[str, Any]]] | None,
) -> dict[str, Any]:
    """`POST /search` 与 `POST /search/filter_candidates` 共用的请求体构造。"""
    body: dict[str, Any] = {}
    if keyword is not None:
        body["keyword"] = keyword
    if ws_agent_key is not None:
        body["ws_agent_key"] = ws_agent_key
    if current_page is not None:
        body["current_page"] = current_page
    if page_size is not None:
        body["page_size"] = page_size
    if text_format is not None:
        body["text_format"] = text_format
    dumped = _dump_filter_conditions(filter_conditions)
    if dumped is not None:
        body["filter_conditions"] = dumped
    return body


class SearchAPI:
    """`/search`、`/data`、`/data/doc` 与 `/search/filter_candidates` 端点。"""

    def __init__(self, request_fn) -> None:
        self._request = request_fn

    async def __call__(self, keyword: str, *, page_size: int | None = None) -> SearchResult:
        return await self.search(keyword=keyword, page_size=page_size)

    async def aggregate(self, metric_type: str, **options: Any) -> dict:
        """其余参数见 python -m emoo schema aggregateData。"""
        return await self._request("POST", "/open-api/v1/search/aggregate",
                                   json=dict(metric_type=metric_type, **options))

    async def search(
        self,
        *,
        keyword: str | None = None,
        ws_agent_key: str | None = None,
        current_page: int | None = None,
        page_size: int | None = None,
        text_format: str | None = None,
        filter_conditions: list[list[FilterCondition | dict[str, Any]]] | None = None,
    ) -> SearchResult:
        """POST /search — 关键词检索用户可见的文档，支持分页与过滤。

        `keyword` 省略或仅含空白时返回空结果。
        `page_size` 后端默认 50，超 200 自动 clamp（由后端处理）。
        `text_format` 后端默认 plain。

        成功返回 `total=0` 且 `results=[]` 表示没有可见命中。
        失败时同时检查 `EmooError.status_code` 和 `EmooError.code`。
        HTTP 401、code=4084 表示 OAuth 请求缺少有效的用户身份（invalid_open_api_user_id）。
        API Key 绑定的用户无工作区角色时，搜索被拒绝（HTTP 403、code=403）。
        找不到指定的工作区智能体时（HTTP 200、code=4081，ws_agent_not_found），
        SDK 也会抛出 `EmooError`。
        """
        body = _build_search_body(
            keyword=keyword,
            ws_agent_key=ws_agent_key,
            current_page=current_page,
            page_size=page_size,
            text_format=text_format,
            filter_conditions=filter_conditions,
        )
        raw = await self._request("POST", _SEARCH_PATH, json=body)
        return SearchResult.model_validate(raw)

    async def list_by_cursor(
        self,
        *,
        cursor: str | None = None,
        page_size: int | None = None,
        text_format: str | None = None,
        filter_conditions: list[list[FilterCondition | dict[str, Any]]] | None = None,
    ) -> CursorListResult:
        """POST /data — 游标分页批量拉取文档。

        不支持 keyword / ws_agent_key；首次不传 cursor，后续带上一次响应
        的 `next_cursor`。`has_more=False` 时 `next_cursor` 为 None，结束。

        错误码：4084 invalid_open_api_user_id。
        """
        body: dict[str, Any] = {}
        if cursor is not None:
            body["cursor"] = cursor
        if page_size is not None:
            body["page_size"] = page_size
        if text_format is not None:
            body["text_format"] = text_format
        dumped = _dump_filter_conditions(filter_conditions)
        if dumped is not None:
            body["filter_conditions"] = dumped
        raw = await self._request("POST", _DATA_PATH, json=body)
        return CursorListResult.model_validate(raw)

    async def get_doc(
        self,
        *,
        doc_id: int | None = None,
        doc_key: str | None = None,
        text_format: str | None = None,
    ) -> DocInfo | KbDocDetail:
        """GET /data/doc — 文档详情（含正文）。

        定位符二选一，两种定位符响应结构不同：
        - `doc_id`：搜索结果/记录列表命中的**数据源文档**（连接器同步、
          外部系统）→ DocInfo（结构同 /search 结果）；`text_format` 仅此
          定位生效（默认 plain 去 HTML 标签；markdown 返回原文含标签）。
        - `doc_key`：**知识库文档**（/data/kb-file、folder items 返回的
          key）→ KbDocDetail（content_text 富文本正文，内嵌文件为临时
          签名 URL）。

        按用户行级权限过滤，无权限/不存在一律 4012 data_not_found，不区分
        原因；参数错误（双传/都缺/doc_id 非数字/text_format 非法）为 4015
        invalid_params。响应判别：data 含 `doc_key` 字段 → KbDocDetail，
        否则 DocInfo（swagger oneOf 无显式 discriminator，按字段存在性判别）。

        错误码：4012 data_not_found；4015 invalid_params（参数校验）；4084。
        """
        if (doc_id is None) == (doc_key is None):
            raise ValueError(
                "SearchAPI.get_doc: exactly one of doc_id / doc_key is required"
            )
        params: dict[str, Any] = {}
        if doc_id is not None:
            params["doc_id"] = doc_id
        if doc_key is not None:
            params["doc_key"] = doc_key
        if text_format is not None:
            params["text_format"] = text_format
        raw = await self._request("GET", _DATA_DOC_PATH, params=params)
        if isinstance(raw, dict) and "doc_key" in raw:
            return KbDocDetail.model_validate(raw)
        return DocInfo.model_validate(raw)

    async def filter_candidates(
        self,
        *,
        keyword: str | None = None,
        ws_agent_key: str | None = None,
        current_page: int | None = None,
        page_size: int | None = None,
        text_format: str | None = None,
        filter_conditions: list[list[FilterCondition | dict[str, Any]]] | None = None,
    ) -> FilterCandidates | None:
        """POST /search/filter_candidates — 搜索页筛选栏候选数据源。

        请求体与 `search` 一致（keyword 可空；filter_conditions 支持
        `ws_app.ws_app_key` 口径），权限口径同 /search，可与 search 并行
        调用。返回作者/分组/应用三维度候选值与计数。

        分页参数按契约透传，当前服务端返回候选集合，不对候选分页。
        swagger 标注 data 可空仅是防御异常场景——正常路径 keyword 为空也
        返回空候选对象（各维度空列表），不为 null；data 为 null 时返回 None。

        错误码：4084；4092 invalid_open_api_ws_agent_key。
        """
        body = _build_search_body(
            keyword=keyword,
            ws_agent_key=ws_agent_key,
            current_page=current_page,
            page_size=page_size,
            text_format=text_format,
            filter_conditions=filter_conditions,
        )
        raw = await self._request("POST", _FILTER_CANDIDATES_PATH, json=body)
        if raw is None:
            return None
        return FilterCandidates.model_validate(raw)
