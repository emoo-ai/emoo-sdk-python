"""emoo 工作区 API（见 specs）。

首页外皮定制新增：`GET /workspace` 返回当前 OAuth Client 授权工作区的
品牌展示字段（名称/logo/主题色）。logo 是签名 URL，过期需重新拉取。

错误码：4084 invalid_open_api_user_id。
"""

from .types import WorkspaceInfo

__all__ = ["WorkspaceAPI"]

_WORKSPACE_PATH = "/open-api/v1/workspace"


class WorkspaceAPI:
    """`/open-api/v1/workspace` 端点。"""

    def __init__(self, request_fn) -> None:
        self._request = request_fn

    async def get(self) -> WorkspaceInfo:
        """GET /workspace — 工作区品牌展示信息。"""
        raw = await self._request("GET", _WORKSPACE_PATH)
        return WorkspaceInfo.model_validate(raw)
