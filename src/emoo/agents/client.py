"""emoo Agent 管理 API（见 specs）。

6 个方法：
- `list`：GET /agents 分页（可按 agent_type 过滤）
- `retrieve`：GET /agents/{key}
- `create`：POST /agents（必传 title/agent_type/config）
- `update`：PATCH /agents/{key}（部分更新，agent_type 不可改）
- `delete`：DELETE /agents/{key}
- `pin`：POST /agents/pin 置顶/取消置顶（v1.3.0 新增，首页外皮）

**config 多类型 input**：4 种 agent_type 对应 4 种 config 结构，但客户端**不**按
agent_type 拆方法（会变成 4×2=8 个）——而是单一 create/update 接受
`AnyAgentConfig | dict[str, Any]`：
- pydantic 实例 → `model_dump(exclude_unset=True)` 享受类型安全 + 只写传过的字段
- dict → 原样透传（caller 自负责结构）
- agent_type ↔ config 类型匹配由后端 4015 兜底（不重复约束）

**description 三态**（仅 update）：UNSET=不改 / None=清空 / str=新值——
swagger 明确允许 `description=null` 表示清空，需 UNSET sentinel 区分"不传"。
其他字段（title/is_enabled/scope/specified_ws_group_ids/config）用 `None=不带`，
因为它们没有"清空 vs 不改"的语义歧义。

`from __future__ import annotations` 规避 list 方法名遮蔽内置导致的 annotation 求值错误。
"""

from __future__ import annotations

from typing import Any

from .._base import segment, UNSET, require_nonempty
from .types import (
    Agent,
    AgentDataAuthConfig,
    AgentListResult,
    AnyAgentConfig,
    CozeConfig,
    DifyConfig,
    TimusConfig,
    WebhookConfig,
)

__all__ = ["AgentsAPI"]

_AGENTS_PATH = "/open-api/v1/agents"

_CONFIG_TYPES = (WebhookConfig, DifyConfig, CozeConfig, TimusConfig)


def _dump_config(config: AnyAgentConfig | dict[str, Any]) -> dict[str, Any]:
    """config 多类型 → dict：pydantic 实例走 exclude_unset；dict 透传。"""
    if isinstance(config, _CONFIG_TYPES):
        return config.model_dump(exclude_unset=True)
    return config


def _dump_data_auth_config(
    config: AgentDataAuthConfig | dict[str, Any],
) -> dict[str, Any]:
    """data_auth_config → dict：pydantic 实例走 exclude_unset；dict 透传。"""
    if isinstance(config, AgentDataAuthConfig):
        return config.model_dump(exclude_unset=True)
    return config


class AgentsAPI:
    """`/open-api/v1/agents*` 端点（第三方集成 agent CRUD）。"""

    def __init__(self, request_fn) -> None:
        self._request = request_fn

    async def list(
        self,
        *,
        page_size: int = 20,
        current_page: int = 1,
        agent_type: str | None = None,
    ) -> AgentListResult:
        """GET /agents — 分页查询当前 workspace 的 agent 列表。

        `agent_type` 过滤 webhook / dify / coze / timus 之一（不传=全类型）。
        `page_size` 后端默认 20、上限 200（超限由后端 clamp）。

        错误码：4084 invalid_open_api_user_id。
        """
        params: dict[str, Any] = {
            "page_size": page_size,
            "current_page": current_page,
        }
        if agent_type is not None:
            params["agent_type"] = agent_type
        raw = await self._request("GET", _AGENTS_PATH, params=params)
        return AgentListResult.model_validate(raw)

    async def retrieve(self, ws_agent_key: str) -> Agent:
        """GET /agents/{key} — 获取 agent 详情（**不含 config**）。

        错误码：4081 ws_agent_not_found；4084 invalid_open_api_user_id。
        """
        require_nonempty(
            ws_agent_key, field="ws_agent_key", fn="AgentsAPI.retrieve"
        )
        raw = await self._request("GET", f"{_AGENTS_PATH}/{segment(ws_agent_key)}")
        return Agent.model_validate(raw)

    async def create(
        self,
        *,
        title: str,
        agent_type: str,
        config: AnyAgentConfig | dict[str, Any],
        is_enabled: bool | None = None,
        description: str | None = None,
        scope: str | None = None,
        specified_ws_group_ids: list[int] | None = None,
        data_auth: str | None = None,
        data_auth_config: AgentDataAuthConfig | dict[str, Any] | None = None,
    ) -> Agent:
        """POST /agents — 创建 agent。

        `title` / `agent_type` / `config` 必填；`config` 按 agent_type 不同有
        不同结构（4 种 typed config 模型见 types.py，也支持 dict 透传）。
        `is_enabled` 不传时后端默认 true。`scope=specified_ws_groups` 时必须传
        `specified_ws_group_ids`（minItems=1）；角色 id 可通过 `emoo.ws_groups.list()` 拿到。

        数据源权限：`data_auth` 不传按 all；非 all 时必须传 `data_auth_config`
        （三个列表至少一个非空），`data_auth=all` 时不允许传。`ws_app_keys` 可通过
        `emoo.apps.list()` 获取。更新为非 all 模式会整体替换既有绑定。

        **凭证只写不读**——config 里的 bearer_token / api_key / access_token 写入
        后无法读取，请创建后立即本地保存。

        错误码：4015 invalid_params（config 与 agent_type 不匹配 / scope 联动
        缺失 / 角色不属于本 workspace / data_auth 联动违规 / ws_app_keys 不属于
        本 workspace）；4084 invalid_open_api_user_id。
        """
        require_nonempty(title, field="title", fn="AgentsAPI.create")
        require_nonempty(
            agent_type, field="agent_type", fn="AgentsAPI.create"
        )
        body: dict[str, Any] = {
            "title": title,
            "agent_type": agent_type,
            "config": _dump_config(config),
        }
        if is_enabled is not None:
            body["is_enabled"] = is_enabled
        if description is not None:
            body["description"] = description
        if scope is not None:
            body["scope"] = scope
        if specified_ws_group_ids is not None:
            body["specified_ws_group_ids"] = specified_ws_group_ids
        if data_auth is not None:
            body["data_auth"] = data_auth
        if data_auth_config is not None:
            body["data_auth_config"] = _dump_data_auth_config(data_auth_config)
        raw = await self._request("POST", _AGENTS_PATH, json=body)
        return Agent.model_validate(raw)

    async def update(
        self,
        ws_agent_key: str,
        *,
        title: str | None = None,
        description: Any = UNSET,
        is_enabled: bool | None = None,
        config: AnyAgentConfig | dict[str, Any] | None = None,
        scope: str | None = None,
        specified_ws_group_ids: list[int] | None = None,
        data_auth: str | None = None,
        data_auth_config: AgentDataAuthConfig | dict[str, Any] | None = None,
    ) -> Agent:
        """PATCH /agents/{key} — 部分更新 agent。

        `agent_type` 不可改（后端 4015 拒绝）；其他字段按 None=不带、传=新值。
        传 `config` 必须匹配原 agent_type 结构。`scope` 与 `specified_ws_group_ids`
        联动规则同 create。

        数据源权限：`data_auth` 不传=不修改；传 `all` 会清除既有绑定并恢复全部
        数据；传非 all 时必须带 `data_auth_config`（整体替换既有绑定）。

        **description 三态**：
        - UNSET（默认）：不传，保持原值
        - None：清空描述（body 显式带 null）
        - str：新描述（包括空串 "" 也是清空语义）

        错误码：4015 invalid_params；4081 ws_agent_not_found；4084。
        """
        require_nonempty(
            ws_agent_key, field="ws_agent_key", fn="AgentsAPI.update"
        )
        if (
            title is None
            and description is UNSET
            and is_enabled is None
            and config is None
            and scope is None
            and specified_ws_group_ids is None
            and data_auth is None
            and data_auth_config is None
        ):
            raise ValueError(
                "AgentsAPI.update: require at least one field to update"
            )
        body: dict[str, Any] = {}
        if title is not None:
            body["title"] = title
        if description is not UNSET:
            body["description"] = description  # None=清空 / str=新值
        if is_enabled is not None:
            body["is_enabled"] = is_enabled
        if config is not None:
            body["config"] = _dump_config(config)
        if scope is not None:
            body["scope"] = scope
        if specified_ws_group_ids is not None:
            body["specified_ws_group_ids"] = specified_ws_group_ids
        if data_auth is not None:
            body["data_auth"] = data_auth
        if data_auth_config is not None:
            body["data_auth_config"] = _dump_data_auth_config(data_auth_config)
        raw = await self._request(
            "PATCH", f"{_AGENTS_PATH}/{segment(ws_agent_key)}", json=body
        )
        return Agent.model_validate(raw)

    async def delete(self, ws_agent_key: str) -> None:
        """DELETE /agents/{key} — 删除 agent。

        错误码：4081 ws_agent_not_found；4084 invalid_open_api_user_id。
        """
        require_nonempty(
            ws_agent_key, field="ws_agent_key", fn="AgentsAPI.delete"
        )
        await self._request("DELETE", f"{_AGENTS_PATH}/{segment(ws_agent_key)}")

    async def pin(self, ws_agent_key: str | None) -> bool:
        """POST /agents/pin — 置顶/取消置顶智能体（swagger v1.3.0 新增）。

        设置当前用户（Emoo-User-Id）在工作区的置顶偏好，影响对话列表与
        首页输入框的智能体排序。每个用户每个工作区只有一个置顶位，再次
        调用即覆盖；`ws_agent_key=None`（或空串，按契约等同 null）取消
        置顶。返回 data（恒 True）。

        错误码：4092 invalid_open_api_ws_agent_key；4084。
        """
        if ws_agent_key is not None and not ws_agent_key.strip():
            # 契约：null/空字符串均为取消置顶——空串归一为 null
            ws_agent_key = None
        raw = await self._request(
            "POST", f"{_AGENTS_PATH}/pin", json={"ws_agent_key": ws_agent_key}
        )
        return raw is True
