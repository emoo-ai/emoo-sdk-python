"""emoo 消息推送（见 specs）。

re-export DTO 和 API class；`MessagesAPI` 挂在 `Emoo.messages`。
"""

from .client import MessagesAPI
from .types import (
    AgentMessageInfo,
    BatchDeleteItemResult,
    BatchDeleteResult,
    DeleteMessageRequest,
    DeleteResult,
    NormalMessageInfo,
    PushResult,
)

__all__ = [
    "MessagesAPI",
    "NormalMessageInfo",
    "AgentMessageInfo",
    "PushResult",
    "DeleteMessageRequest",
    "DeleteResult",
    "BatchDeleteItemResult",
    "BatchDeleteResult",
]
