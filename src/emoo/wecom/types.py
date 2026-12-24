from datetime import datetime
from typing import Literal

from pydantic import BaseModel

MessageType = Literal["textcard", "text", "markdown"]


class MemberSpec(BaseModel):
    """成员写法，四项可以混用，至少填一项。角色和部门在调用时展开成当时的成员。"""

    open_ids: list[str] | None = None
    ws_group_ids: list[int] | None = None
    wecom_userids: list[str] | None = None
    wecom_department_ids: list[int] | None = None


class Skipped(BaseModel):
    """没处理成功的一项，不影响其他人。type 和 reason 按服务端原样返回，以后可能增加取值。"""

    type: str
    id: str | int
    name: str | None = None
    reason: str


class Availability(BaseModel):
    """能不能用。message 可直接显示给用户。"""

    available: bool
    reason: str | None = None
    message: str | None = None


class WecomStatus(BaseModel):
    """directory 管查人和部门树，group_chat 管建群和发消息。"""

    app_name: str | None = None
    directory: Availability
    group_chat: Availability
    checked_at: datetime | None = None


class ResolvedMember(BaseModel):
    open_id: str
    name: str | None = None
    reachable: bool
    reason: str | None = None


class Department(BaseModel):
    department_id: int
    name: str | None = None  # 应用没有读取名称的权限时为空，可显示部门编号。
    parent_id: int | None = None
    order: int | None = None
    member_count: int


class DepartmentTree(BaseModel):
    """部门平铺返回，按 parent_id 组成树。"""

    departments: list[Department]
    ungrouped_count: int
    synced_at: datetime | None = None


class WecomMember(BaseModel):
    """企业微信成员。open_id 为空说明没绑定 EMOO 成员，仍可按 wecom_userid 拉进群。"""

    wecom_userid: str
    name: str
    department_paths: list[list[str]]
    open_id: str | None = None


class WecomMemberPage(BaseModel):
    total: int
    page_size: int
    current_page: int
    total_pages: int
    results: list[WecomMember]


class GroupChatCreated(BaseModel):
    """created 为 False 说明这个 external_key 建过群，返回的是原来的群。"""

    group_key: str
    external_key: str
    created: bool
    name: str
    member_count: int
    skipped: list[Skipped]


class GroupMember(BaseModel):
    wecom_userid: str
    open_id: str | None = None
    name: str


class GroupChat(BaseModel):
    """status 为 unavailable 说明群已解散，或接入配置换了应用、企业，此时 owner 和 members 为空。"""

    group_key: str
    external_key: str
    name: str
    status: str
    owner: GroupMember | None = None
    members: list[GroupMember]
    created_at: datetime


class GroupChatUpdated(BaseModel):
    name: str
    member_count: int
    skipped: list[Skipped]


class ClearMembersResult(BaseModel):
    """removed 可原样传给 update_group_chat 的 add_members 加回来。"""

    removed: MemberSpec
    remaining_count: int


class Textcard(BaseModel):
    """带跳转按钮的卡片。title ≤128 字节，description ≤512 字节，button_text ≤4 个字。"""

    title: str
    description: str
    url: str
    button_text: str | None = None


class MessageResult(BaseModel):
    """status 为 unknown 说明超时，不确定群里有没有收到，不要自动重发。"""

    status: str
    duplicate: bool
    skipped: list[Skipped]
