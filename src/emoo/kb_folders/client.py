"""emoo 知识库 folder 管理 API（见 specs）。

folder 是 table 与 document 共享的树形容器：
- 写（create / update / delete）限 workspace 超管
- 读（list_items）所有成员可调，对 table/document 按用户 Casbin READ 权限过滤
- folder 本身不过滤，作为公共导航
"""

from typing import Any

from .._base import UNSET
from .types import FolderInfo, FolderItem

__all__ = ["FoldersAPI"]


class FoldersAPI:
    """`/open-api/v1/data/folder*` 相关端点。"""

    def __init__(self, request_fn) -> None:
        # `request_fn` 是 Emoo._request 的 bound method — 共享底层 httpx + token + Emoo-User-Id 注入。
        self._request = request_fn

    async def create(
        self, *, name: str, parent_id: int | None = None
    ) -> FolderInfo:
        """POST /data/folder — 创建 folder。

        限 workspace 超管。同 parent 下 folder 名唯一（重复 → 4206）。
        `parent_id` 为 None = 根 folder。深度超 10 层 → 4207。
        """
        body: dict[str, Any] = {"name": name}
        if parent_id is not None:
            body["parent_id"] = parent_id
        raw = await self._request("POST", "/open-api/v1/data/folder", json=body)
        return FolderInfo.model_validate(raw)

    async def update(
        self,
        *,
        folder_id: int,
        name: str | None = None,
        parent_id: int | None | type[UNSET] = UNSET,
    ) -> FolderInfo:
        """PUT /data/folder — 改名 / 移动 folder。

        限 workspace 超管。`name` 和 `parent_id` 至少传一项。

        `parent_id` 三态（swagger 的 PATCH 语义）：
        - 不传（默认 UNSET）= 不改
        - None = 移到根
        - int = 移到目标 parent（环 → 4208）
        """
        if name is None and parent_id is UNSET:
            raise ValueError(
                "FoldersAPI.update requires at least one of name / parent_id"
            )
        body: dict[str, Any] = {"folder_id": folder_id}
        if name is not None:
            body["name"] = name
        if parent_id is not UNSET:
            # None 也要显式发出去（= 移到根）
            body["parent_id"] = parent_id
        raw = await self._request("PUT", "/open-api/v1/data/folder", json=body)
        return FolderInfo.model_validate(raw)

    async def delete(self, *, folder_id: int) -> int:
        """DELETE /data/folder — 删除 folder。

        限 workspace 超管。子孙级联删除，下属 table/document 上浮到祖父
        （业务数据不删）。返回被删除的 folder_id。
        """
        raw = await self._request(
            "DELETE", "/open-api/v1/data/folder", json={"folder_id": folder_id}
        )
        # raw 形如 {"folder_id": <int>}
        if not isinstance(raw, dict) or "folder_id" not in raw:
            raise KeyError(
                f"unexpected delete folder response shape: {raw!r}"
            )
        return int(raw["folder_id"])

    async def list_items(
        self, *, folder_id: int | None = None
    ) -> list[FolderItem]:
        """GET /data/folder/items — 列出 folder 直接 children。

        所有 workspace 成员可调。`folder_id` 不传 / None = 列根级；
        int = 列指定 folder 直接 children。混合返回 folder + table + document，
        不递归（顺序：先 folder 按 order，再 table+document 按 folder_order）。
        """
        params = {"folder_id": folder_id} if folder_id is not None else None
        raw = await self._request(
            "GET", "/open-api/v1/data/folder/items", params=params
        )
        if raw is None:
            return []
        items = raw.get("items", []) if isinstance(raw, dict) else []
        return [FolderItem.model_validate(item) for item in items]
