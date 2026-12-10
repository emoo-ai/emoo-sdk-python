"""emoo 搜索能力相关 DTO（见 specs）。

四个端点：
- `POST /search`：关键词检索（`SearchResult`）
- `POST /data`：游标分页批量拉取（`CursorListResult`）
- `GET /data/doc`：文档详情含正文（`DocInfo` | `KbDocDetail`，按定位符二选一）
- `POST /search/filter_candidates`：搜索筛选候选（`FilterCandidates`）

- `DocInfo` / `DocGroupBrief` / `WsAppBrief` 描述文档元数据
- `FilterCondition` 描述单条过滤条件，组合在 `filter_conditions` 二维数组中
  （外层 OR、内层 AND：`[[A, B], [C]]` 即 `(A AND B) OR C`）

`field` / `operator` / `content_type` / `text_format` 都是 swagger 中 enum，本 schema
不重复约束——保持字符串透传，让 emoo 后端兜底校验（参考项目准则：OpenAPI 是唯一
行为约束来源）。
"""

from datetime import datetime
from typing import Any

from pydantic import BaseModel

__all__ = [
    "FilterCondition",
    "DocGroupBrief",
    "WsAppBrief",
    "DocInfo",
    "SearchResult",
    "CursorListResult",
    "KbDocFileExtra",
    "KbDocDetail",
    "AuthorCandidate",
    "WsAppUser",
    "DocGroupCandidate",
    "WsAppCandidate",
    "FilterCandidates",
    "FilterConditions",
]


class FilterCondition(BaseModel):
    """单条过滤条件。

    field ∈ {id, app_doc_id, doc_group.id, doc_group.app_group_id,
    app_updated_at, app_created_at, ws_app.id, ws_app.app_id,
    author_ws_app_user_id, ws_app.ws_app_key}（ws_app.ws_app_key 由后端转 ws_app.id）。

    operator ∈ {eq, neq, in, nin, gte, lte}；in/nin 用数组 value，其他单值。
    """

    field: str
    operator: str
    value: str | int | list[str | int]


class DocGroupBrief(BaseModel):
    """文档分组信息（仅 id 必填）。"""

    id: int
    app_group_id: str | None = None
    app_group_name: str | None = None
    app_group_desc: str | None = None
    url: str | None = None


class WsAppBrief(BaseModel):
    """文档所属应用信息（仅 id 必填）。"""

    id: int
    title: str | None = None
    ws_app_key: str | None = None
    app_id: int | None = None
    app_name: str | None = None


class DocInfo(BaseModel):
    """文档信息（仅 id 必填，其余字段均可能为 null）。

    `content` 多形态（emoo 2026-11 已修契约对齐，覆盖 /search 结果与
    GET /data/doc?doc_id=）：
    - `content_type=text` → 字符串：text_format=plain（默认）去除 HTML
      标签；markdown 返回原文含标签
    - `content_type=json` → 字段对象（知识库表行原始字段），**按调用用户
      的字段级权限裁剪**（无权字段不出现在对象里）；text_format 对 json
      不生效，取字段请按对象解析
    """

    id: int
    app_doc_id: str | None = None
    title: str | None = None
    url: str | None = None
    app_created_at: datetime | None = None
    app_updated_at: datetime | None = None
    content_type: str | None = None
    content: str | dict[str, Any] | None = None
    doc_group: DocGroupBrief | None = None
    ws_app: WsAppBrief | None = None


class SearchResult(BaseModel):
    """`/search` 分页结果。"""

    total: int
    page_size: int
    current_page: int
    total_pages: int
    results: list[DocInfo]


class CursorListResult(BaseModel):
    """`/data` 游标分页结果。

    `has_more=False` 时 `next_cursor` 为 None，拉取结束。
    """

    page_size: int
    has_more: bool
    next_cursor: str | None
    results: list[DocInfo]


# filter_conditions 二维数组类型别名：外层 OR、内层 AND
FilterConditions = list[list[FilterCondition | dict[str, Any]]]


# --------------------------------------------------------------------------
# swagger 新增（首页外皮定制）：GET /data/doc 文档详情、POST /search/filter_candidates
# --------------------------------------------------------------------------


class KbDocFileExtra(BaseModel):
    """知识库文档详情里的文件元信息（file_name/file_size/mime_type 全可空）。

    与 kb_docs.KbFileExtra 是不同契约（那边的 file_name 必填）——swagger
    各自定义，不共用模型。
    """

    file_name: str | None = None
    file_size: int | None = None
    mime_type: str | None = None


class KbDocDetail(BaseModel):
    """知识库文档详情（GET /data/doc?doc_key= 定位的响应）。

    `content_text` 为富文本正文，内嵌文件已替换为临时签名 URL（带过期）；
    `folder_path` 是祖先文件夹链（根→直属），元素结构 swagger 未完整定义
    （含 id/name 等）→ dict 透传。
    """

    id: int
    doc_key: str
    ws_app_id: int
    title: str
    summary: str | None = None
    content_text: str | None = None
    file_key: str | None = None
    extra: KbDocFileExtra | None = None
    scope: str | None = None
    folder_id: int | None = None
    folder_path: list[dict[str, Any]] | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class WsAppUser(BaseModel):
    """数据源侧用户（ws_app_user）公开信息——作者维度的定型口径
    （search swagger 1.3.0 inline 定义）。

    与通讯录（ws_user）是两套用户域：作者是飞书/企微等连接器同步的账号，
    主键 `id` + 数据源侧 `app_user_id`，无 open_id——只有连接器通讯录
    匹配上才存在关联（匹配不上的常见：外部协作账号、离职、机器人号）。
    筛选栏展示 name + avatar_url 足够；若日后需要「点作者进通讯录」，
    由 emoo 侧评估补可空 matched_open_id。
    """

    id: int
    app_user_id: str | None = None
    name: str | None = None
    avatar_url: str | None = None
    ws_app_id: int | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class AuthorCandidate(BaseModel):
    """作者维度筛选候选。`author` 定型为 WsAppUser（数据源侧用户，
    见该模型 docstring）。"""

    author: WsAppUser
    count: int


class DocGroupCandidate(BaseModel):
    """分组维度筛选候选。"""

    id: int | None = None
    name: str | None = None
    count: int | None = None


class WsAppCandidate(BaseModel):
    """应用维度筛选候选。"""

    ws_app_key: str | None = None
    name: str | None = None
    count: int | None = None


class FilterCandidates(BaseModel):
    """POST /search/filter_candidates 响应：作者/分组/应用三维度候选 + 计数。"""

    authors: list[AuthorCandidate] = []
    doc_groups: list[DocGroupCandidate] = []
    ws_apps: list[WsAppCandidate] = []
