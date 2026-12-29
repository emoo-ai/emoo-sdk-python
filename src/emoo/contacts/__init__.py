"""emoo 通讯录（见 specs）。

re-export DTO 和 API class；`UsersAPI` 挂在 `Emoo.ws_users`，
`GroupsAPI` 挂在 `Emoo.ws_groups`。
"""

from .client import GroupsAPI, UsersAPI
from .types import (
    CreateWsGroupRequest,
    CreateWsUserItem,
    CreateWsUserResult,
    CurrentUser,
    GroupListResult,
    GroupMembersResult,
    ResetWsUserPasswordRequest,
    UpdateWsGroupItem,
    UpdateWsUserFailedItem,
    UpdateWsUserItem,
    UserListResult,
    WsGroupBrief,
    WsGroupInfo,
    WsGroupMemberInfo,
    WsUserField,
    WsUserInfo,
)

__all__ = [
    "UsersAPI",
    "GroupsAPI",
    "WsGroupBrief",
    "WsUserField",
    "WsUserInfo",
    "CurrentUser",
    "CreateWsUserItem",
    "CreateWsUserResult",
    "ResetWsUserPasswordRequest",
    "UpdateWsUserItem",
    "UpdateWsUserFailedItem",
    "CreateWsGroupRequest",
    "UpdateWsGroupItem",
    "WsGroupInfo",
    "WsGroupMemberInfo",
    "UserListResult",
    "GroupListResult",
    "GroupMembersResult",
]
