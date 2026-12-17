"""emoo Agent 管理 DTO（见 specs）。

第三方集成 agent：4 种 agent_type（webhook / dify / coze / timus），每种有独立
config 结构（oneOf）。

**凭证只写不读**：config 里的凭证字段（webhook.bearer_token / dify.api_key /
coze.access_token / timus.access_token）写入后无法读取，**所有 GET 响应都不返回
config**——所以 `Agent` 模型**没有 config 字段**。创建/更新后请立即本地保存凭证。

`AgentType` / `AgentScope` / `AgentDataAuth` 用 str 透传（不 Literal/enum 重复
约束），让 emoo 后端兜底——本模块 DTO 只描述结构，不约束枚举值。

`TimusConfig.agentCode` 是 camelCase（emoo 后端字段名）——按字面接，不转 snake。
"""

from datetime import datetime

from pydantic import BaseModel, Field

__all__ = [
    "WebhookConfig",
    "DifyConfig",
    "CozeConfig",
    "TimusConfig",
    "AnyAgentConfig",
    "AgentDataAuthConfig",
    "Agent",
    "AgentSummary",
    "AgentListResult",
]


# ---------------------------------------------------------------------------
# 4 种 agent config（oneOf 分支）
# ---------------------------------------------------------------------------


# 地址也可能携带签名。隐藏文本展示中的凭据，保留 model_dump 发送所需的原值。
class WebhookConfig(BaseModel, hide_input_in_errors=True):
    """webhook 类型 config（agent_type=webhook）。

    `webhook_url` 必填。`auth_type` 决定凭证字段：bearer → bearer_token；
    custom_headers → custom_headers；none → 都不传。`response_mode=sse` 走 SSE
    流式响应。

    `file_delivery_method` 决定附件怎么传给 webhook：`extract_in_emoo`（默认）
    把文件解析成文本塞进 ref_docs；`send_raw_url` 把原始文件预签名 URL 放进
    payload.attachments（24h 有效，无需认证）。

    `approval_callback_url` 接收审批决策。启用远程选项时，同一地址还需
    按 `type="approval_options"` 分派同步只读查询。
    """

    webhook_url: str = Field(repr=False)
    auth_type: str | None = None
    bearer_token: str | None = Field(default=None, repr=False)
    custom_headers: list[dict[str, str]] | None = Field(default=None, repr=False)
    response_mode: str | None = None
    timeout: int | None = None
    chat_history_enabled: str | None = None
    chat_history_count: int | None = None
    file_delivery_method: str | None = None
    approval_callback_url: str | None = Field(default=None, repr=False)


class DifyConfig(BaseModel, hide_input_in_errors=True):
    """dify 类型 config（agent_type=dify）。三个字段都必填。"""

    base_url: str = Field(repr=False)
    api_key: str = Field(repr=False)
    file_upload_method: str


class CozeConfig(BaseModel, hide_input_in_errors=True):
    """coze 类型 config（agent_type=coze）。四个字段都必填。"""

    base_url: str = Field(repr=False)
    access_token: str = Field(repr=False)
    bot_id: str
    file_extract_method: str


class TimusConfig(BaseModel, hide_input_in_errors=True):
    """timus 类型 config（agent_type=timus）。

    `agentCode` 是 emoo 后端 camelCase 字段名，按字面接不转 snake_case。
    """

    base_url: str = Field(repr=False)
    access_token: str = Field(repr=False)
    agentCode: str


AnyAgentConfig = WebhookConfig | DifyConfig | CozeConfig | TimusConfig
"""4 种 config 之一的 union，给 create/update 类型 hint 用。"""


# ---------------------------------------------------------------------------
# Agent 对象（GET 响应，**不含 config**）
# ---------------------------------------------------------------------------


class AgentDataAuthConfig(BaseModel):
    """数据源绑定明细（`data_auth` 非 all 时必填，三个列表至少一个非空）。

    `ws_app_keys` 可通过 `emoo.apps.list()` 获取（ws_app_key 字段）；
    `doc_group_ids` 可通过 GET /app/{ws_app_key}/doc-groups 获取；
    `doc_ids` 可通过搜索结果获取。
    """

    ws_app_keys: list[str] | None = None
    doc_group_ids: list[int] | None = None
    doc_ids: list[int] | None = None


class Agent(BaseModel):
    """agent 对象（详情响应：GET /agents/{key}、创建/更新响应）。

    **不含 config**——emoo 后端凭证只写不读。`ws_agent_key` / `title` /
    `agent_type` / `is_enabled` 在实际响应中一定存在；其余字段为 nullable 兜底。

    `scope=public` 时 `specified_ws_group_ids=[]`；`scope=specified_ws_groups`
    时为角色 id 列表。

    `data_auth` 不传时按 all 处理（响应里可能为 null）；`data_auth_config`
    仅**详情**响应返回（`data_auth=all` 时为 null）——列表项没有这个字段。
    """

    ws_agent_key: str
    title: str
    agent_type: str
    is_enabled: bool
    description: str | None = None
    scope: str | None = None
    specified_ws_group_ids: list[int] = []
    data_auth: str | None = None
    data_auth_config: AgentDataAuthConfig | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class AgentSummary(BaseModel):
    """agent 列表项（列表响应专用，**不含 data_auth_config**）。

    需要数据源绑定明细时按 `ws_agent_key` 调 `retrieve()` 查单个详情。
    """

    ws_agent_key: str
    title: str
    agent_type: str
    is_enabled: bool
    description: str | None = None
    scope: str | None = None
    specified_ws_group_ids: list[int] = []
    data_auth: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class AgentListResult(BaseModel):
    """agent 列表分页结果。"""

    total: int
    page_size: int
    current_page: int
    total_pages: int
    results: list[AgentSummary]
