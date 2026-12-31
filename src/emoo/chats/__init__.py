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
    ChatMessageEvent,
    ChatMessageResult,
    ChatMessageState,
    ChatStreamEvent,
    ChatTask,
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
    "ChatTask",
    "ChatMessageState",
    "ChatMessageEvent",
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
