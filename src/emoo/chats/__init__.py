"""emoo 对话能力（见 specs）。

re-export DTO 和 API class，caller 用 `from emoo.chats import ...`；
根 client 挂在 `Emoo.chats` 属性下。
"""

from .client import ChatsAPI
from .types import (
    AgentBrief,
    ApprovalOption,
    ApprovalOptionsPage,
    ApprovalState,
    ChatHistoryPage,
    ChatInfo,
    ChatListResult,
    ChatMessage,
    ChatMessageResult,
    ChatStreamEvent,
    GeneratedFile,
    RefFileInfo,
    ReviseResult,
    ReviseUpdate,
    ToolCall,
)

__all__ = [
    "ChatsAPI",
    "ChatInfo",
    "ChatListResult",
    "ChatMessageResult",
    "ChatStreamEvent",
    "ChatMessage",
    "ChatHistoryPage",
    "RefFileInfo",
    "AgentBrief",
    "ToolCall",
    "ApprovalOption",
    "ApprovalOptionsPage",
    "ApprovalState",
    "ReviseUpdate",
    "ReviseResult",
    "GeneratedFile",
]
