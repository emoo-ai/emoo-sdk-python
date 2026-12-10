"""emoo 应用与文档组 API（见 specs）。

两个端点（同一 swagger tag，单 API class）：
- `GET /apps`：返回**数组**（非分页对象）——首个返回纯数组的 endpoint；
  用户无可见应用时为 `[]`（不报错）。
- `GET /app/{ws_app_key}/doc-groups`：分页返回 doc_group，doc_group 是 app
  的子资源（RESTful 嵌套路径），故两类实体放同一 API class。

方法名带实体名（`list_apps` / `list_doc_groups`）避免歧义。

`from __future__ import annotations` 规避方法返回类型 annotation 中
`list[WsAppInfo]` 在类 namespace 内求值问题（本类没有 list 方法，但保持
与其他 sub-API 一致）。
"""

from __future__ import annotations

from typing import Any

from .._base import segment
from .types import DocGroupListResult, WsAppInfo

__all__ = ["AppsAPI"]

_APPS_PATH = "/open-api/v1/apps"


class AppsAPI:
    """`/open-api/v1/apps` 与 `/open-api/v1/app/{key}/doc-groups` 端点。"""

    def __init__(self, request_fn) -> None:
        self._request = request_fn

    async def list_apps(self) -> list[WsAppInfo]:
        """GET /apps — 当前用户在工作区可见的全部应用（含可见计数）。

        用户无可见应用时返回 `[]`（swagger 明文，不报错）。
        `doc_group_count` / `doc_count` 按用户实际可见范围统计，非应用全局总量。

        错误码：4084 invalid_open_api_user_id。
        """
        raw = await self._request("GET", _APPS_PATH)
        # data 直接是数组——不分页。
        return [WsAppInfo.model_validate(item) for item in raw]

    async def list_doc_groups(
        self,
        ws_app_key: str,
        *,
        page_size: int = 100,
        current_page: int = 1,
    ) -> DocGroupListResult:
        """GET /app/{ws_app_key}/doc-groups — 分页返回应用下可见文档组。

        `page_size` 后端默认 100、上限 200（超限由后端 clamp）。
        `doc_count` 是该文档组下用户可见的文档数。

        错误码：4008 ws_app_not_found；4042 permission_denied（用户对该应用
        无可见权限）；4084 invalid_open_api_user_id。
        """
        if not ws_app_key or not ws_app_key.strip():
            raise ValueError("AppsAPI.list_doc_groups: ws_app_key must be non-empty")
        params: dict[str, Any] = {
            "page_size": page_size,
            "current_page": current_page,
        }
        raw = await self._request(
            "GET",
            f"/open-api/v1/app/{segment(ws_app_key)}/doc-groups",
            params=params,
        )
        return DocGroupListResult.model_validate(raw)
