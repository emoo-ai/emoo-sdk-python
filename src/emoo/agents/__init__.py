"""emoo Agent 管理（见 specs）。

re-export API class、Agent 模型与 4 种 config 模型；`AgentsAPI` 挂在
`Emoo.agents`。

**凭证只写不读**：config 中的 bearer_token / api_key / access_token 写入后
无法读取——Agent 模型不含 config 字段，创建/更新后请立即本地保存。
"""

from .client import AgentsAPI
from .types import (
    Agent,
    AgentDataAuthConfig,
    AgentListResult,
    AgentSummary,
    AnyAgentConfig,
    CozeConfig,
    DifyConfig,
    TimusConfig,
    WebhookConfig,
)

__all__ = [
    "AgentsAPI",
    "Agent",
    "AgentSummary",
    "AgentDataAuthConfig",
    "AgentListResult",
    "WebhookConfig",
    "DifyConfig",
    "CozeConfig",
    "TimusConfig",
    "AnyAgentConfig",
]
