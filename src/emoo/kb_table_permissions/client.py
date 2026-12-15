"""emoo 表权限管理 API（见 specs）。

emoo 表权限是表维度的高层抽象，底层 role+binding+policy 由后端自动翻译。
4 个接口都要求 workspace 超管权限（非超管返 4042）。

跨表保护：update/delete 时若 role 命中其他表，后端拒绝（4209）。
客户端不做后端已覆盖的语义校验（如 description 非空 / data_range specified
必填 conditions / 全 hidden 空策略），让 4015 直接抛回调用方——后端是唯一
行为约束来源。
"""

import builtins
from typing import Any

from .._base import segment
from .types import PermissionStrategy, PermissionStrategyInput

__all__ = ["TablePermissionsAPI"]

_TABLE_PATH = "/open-api/v1/data/table"


class TablePermissionsAPI:
    """`/open-api/v1/data/table/{table_key}/permissions*` 相关端点。"""

    def __init__(self, request_fn) -> None:
        self._request = request_fn

    async def list(self, table_key: str) -> builtins.list[PermissionStrategy]:
        """GET /data/table/{table_key}/permissions — 列出表的全部权限策略。

        非超管 → 4042；表不存在 → 4133。
        """
        if not table_key:
            raise ValueError("list: table_key is required")
        raw = await self._request(
            "GET", f"{_TABLE_PATH}/{segment(table_key)}/permissions"
        )
        return [PermissionStrategy.model_validate(item) for item in raw]

    async def create(
        self,
        table_key: str,
        strategy: PermissionStrategyInput | dict[str, Any],
    ) -> PermissionStrategy:
        """POST /data/table/{table_key}/permissions — 创建权限策略。

        `role_key` 由后端自动生成。`strategy` 是 PermissionStrategyInput 或等价 dict。
        用 PermissionStrategyInput 时走 `exclude_unset=True`，只发显式传的字段。
        """
        if not table_key:
            raise ValueError("create: table_key is required")
        body = _dump_strategy(strategy)
        raw = await self._request(
            "POST", f"{_TABLE_PATH}/{segment(table_key)}/permissions", json=body
        )
        return PermissionStrategy.model_validate(raw)

    async def update(
        self,
        table_key: str,
        role_key: str,
        strategy: PermissionStrategyInput | dict[str, Any],
    ) -> PermissionStrategy:
        """PUT /data/table/{table_key}/permissions/{role_key} — 整策略覆盖更新。

        未传字段会被后端置为默认值。跨表保护：role 命中其他表 → 4209；
        role_key 不存在 → 4201。
        """
        if not table_key:
            raise ValueError("update: table_key is required")
        if not role_key:
            raise ValueError("update: role_key is required")
        body = _dump_strategy(strategy)
        raw = await self._request(
            "PUT",
            f"{_TABLE_PATH}/{segment(table_key)}/permissions/{segment(role_key)}",
            json=body,
        )
        return PermissionStrategy.model_validate(raw)

    async def delete(self, table_key: str, role_key: str) -> bool:
        """DELETE /data/table/{table_key}/permissions/{role_key} — 物理删除策略。

        底层 role+binding+policy 全部清除。跨表保护同 update。
        """
        if not table_key:
            raise ValueError("delete: table_key is required")
        if not role_key:
            raise ValueError("delete: role_key is required")
        raw = await self._request(
            "DELETE", f"{_TABLE_PATH}/{segment(table_key)}/permissions/{segment(role_key)}"
        )
        return bool(isinstance(raw, dict) and raw.get("deleted", False))


def _dump_strategy(
    strategy: PermissionStrategyInput | dict[str, Any],
) -> dict[str, Any]:
    if isinstance(strategy, PermissionStrategyInput):
        return strategy.model_dump(exclude_unset=True)
    return strategy
