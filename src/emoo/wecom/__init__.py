"""企业微信群聊。"""

from .client import WecomAPI
from .types import (
    Availability,
    ClearMembersResult,
    Department,
    DepartmentTree,
    GroupChat,
    GroupChatCreated,
    GroupChatUpdated,
    GroupMember,
    MemberSpec,
    MessageResult,
    ResolvedMember,
    Skipped,
    Textcard,
    WecomMember,
    WecomMemberPage,
    WecomStatus,
)

__all__ = [
    "WecomAPI",
    "Availability",
    "ClearMembersResult",
    "Department",
    "DepartmentTree",
    "GroupChat",
    "GroupChatCreated",
    "GroupChatUpdated",
    "GroupMember",
    "MemberSpec",
    "MessageResult",
    "ResolvedMember",
    "Skipped",
    "Textcard",
    "WecomMember",
    "WecomMemberPage",
    "WecomStatus",
]
