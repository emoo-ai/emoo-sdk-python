"""emoo 应用与文档组相关 DTO（见 specs）。

两类实体：
- ws_app（应用）：工作区下用户可见的应用，doc_group_count / doc_count 按用户
  实际可见范围统计（非应用全局总量）。
- doc_group（文档组）：app 下的子集合，`app_group_*` 字段是数据源侧的原始映射
  （飞书 / Confluence / ...），`url` 是数据源侧链接。

注意：`GET /apps` 不分页——data 直接是数组（用户无可见应用时为 `[]`），
不与其他分页 endpoint 一致，但这是 swagger 明文行为，按字面接。
"""

from datetime import datetime

from pydantic import BaseModel

__all__ = [
    "WsAppInfo",
    "DocGroupInfo",
    "DocGroupListResult",
]


class WsAppInfo(BaseModel):
    """应用信息（id/ws_app_key/title 必填，计数字段可缺失）。"""

    id: int
    ws_app_key: str
    title: str
    # swagger required 不含这两项——后端某些场景（如统计未跑完）可能不带，按可空兜底。
    doc_group_count: int | None = None
    doc_count: int | None = None


class DocGroupInfo(BaseModel):
    """文档组信息（id/doc_count 必填，其余 nullable 可选）。"""

    id: int
    doc_count: int
    app_group_id: str | None = None
    app_group_name: str | None = None
    app_group_desc: str | None = None
    url: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class DocGroupListResult(BaseModel):
    """文档组列表分页结果。"""

    total: int
    page_size: int
    current_page: int
    total_pages: int
    results: list[DocGroupInfo]
