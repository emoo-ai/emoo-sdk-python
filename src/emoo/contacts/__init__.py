"""emoo 通讯录（见 specs）。

re-export DTO 和 API class；`UsersAPI` 挂在 `Emoo.ws_users`，
`GroupsAPI` 挂在 `Emoo.ws_groups`。
"""

from .client import GroupsAPI, UsersAPI
from .types import (
    CurrentUser,
    GroupListResult,
    GroupMembersResult,
    UpdateWsUserFailedItem,
    UpdateWsUserItem,
    UserListResult,
    WsGroupBrief,
    WsGroupInfo,
    WsGroupMemberInfo,
    WsUserInfo,
)

__all__ = [
    "UsersAPI",
    "GroupsAPI",
    "WsGroupBrief",
    "WsUserInfo",
    "CurrentUser",
    "UpdateWsUserItem",
    "UpdateWsUserFailedItem",
    "WsGroupInfo",
    "WsGroupMemberInfo",
    "UserListResult",
    "GroupListResult",
    "GroupMembersResult",
]
