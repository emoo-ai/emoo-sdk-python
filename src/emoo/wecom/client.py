from collections.abc import Mapping, Sequence
from typing import Any

from pydantic import BaseModel

from .._base import require_nonempty, segment
from .types import (
    ClearMembersResult,
    DepartmentTree,
    GroupChat,
    GroupChatCreated,
    GroupChatUpdated,
    MemberSpec,
    MessageResult,
    MessageType,
    ResolvedMember,
    Textcard,
    WecomMemberPage,
    WecomStatus,
)

_PATH = "/open-api/v1/wecom"


def _fields(**values: Any) -> dict[str, Any]:
    """只提交传了的字段，模型转成 JSON。"""
    return {
        key: value.model_dump(exclude_none=True) if isinstance(value, BaseModel) else value
        for key, value in values.items() if value is not None
    }


class WecomAPI:
    """用工作区接入的企业微信自建应用建群、改群、发消息，以及查人和部门。

    OAuth 应用不需要指定用户，后台任务可直接调用。API Key 须绑定工作区管理员或拥有者。
    旧版 EMOO 没有这组接口，会返回 HTTP 404。
    """

    def __init__(self, request_fn) -> None:
        self._request = request_fn

    async def status(self) -> WecomStatus:
        """能不能用、为什么不能用。来自最近一次检查配置，不可用时也正常返回。"""
        return WecomStatus.model_validate(await self._request("GET", f"{_PATH}/status"))

    async def resolve_members(self, open_ids: Sequence[str]) -> list[ResolvedMember]:
        """一批 EMOO 成员能不能收到企业微信消息，每次 1～100 人，按传入顺序返回。"""
        raw = await self._request("POST", f"{_PATH}/members/resolve", json={"open_ids": list(open_ids)})
        return [ResolvedMember.model_validate(item) for item in raw]

    async def list_departments(self) -> DepartmentTree:
        """应用可见范围内的部门，每天同步一次。"""
        return DepartmentTree.model_validate(await self._request("GET", f"{_PATH}/departments"))

    async def list_members(
        self,
        *,
        department_id: int | None = None,
        keyword: str | None = None,
        page_size: int | None = None,
        current_page: int | None = None,
    ) -> WecomMemberPage:
        """查企业微信成员。department_id 含下级，传 0 查没归到任何部门的人。"""
        params = _fields(department_id=department_id, keyword=keyword, page_size=page_size, current_page=current_page)
        return WecomMemberPage.model_validate(await self._request("GET", f"{_PATH}/members", params=params))

    async def create_group_chat(
        self,
        *,
        external_key: str,
        name: str,
        members: MemberSpec | Mapping[str, Any],
        owner_open_id: str | None = None,
        owner_wecom_userid: str | None = None,
    ) -> GroupChatCreated:
        """建群。群主二选一，自动算作成员。同一个 external_key 不会多建群，超时后可直接重试。

        external_key 区分大小写，建议带上项目和环境，避免测试环境拿到正式环境的群。
        """
        require_nonempty(external_key, field="external_key", fn="WecomAPI.create_group_chat")
        require_nonempty(name, field="name", fn="WecomAPI.create_group_chat")
        if bool(owner_open_id) == bool(owner_wecom_userid):
            raise ValueError("WecomAPI.create_group_chat requires exactly one of owner_open_id or owner_wecom_userid")
        body = _fields(
            external_key=external_key, name=name, members=members,
            owner_open_id=owner_open_id, owner_wecom_userid=owner_wecom_userid,
        )
        return GroupChatCreated.model_validate(await self._request("POST", f"{_PATH}/group-chats", json=body))

    async def get_group_chat(self, group_key: str) -> GroupChat:
        """实时查群的当前情况，不要用来轮询。"""
        return GroupChat.model_validate(await self._request("GET", f"{_PATH}/group-chats/{segment(group_key)}"))

    async def update_group_chat(
        self,
        group_key: str,
        *,
        name: str | None = None,
        owner_open_id: str | None = None,
        owner_wecom_userid: str | None = None,
        add_members: MemberSpec | Mapping[str, Any] | None = None,
        remove_members: MemberSpec | Mapping[str, Any] | None = None,
    ) -> GroupChatUpdated:
        """改名、换群主、加人、移人，至少一项，可放心重试。移出现任群主须同时指定新群主。"""
        body = _fields(
            name=name, owner_open_id=owner_open_id, owner_wecom_userid=owner_wecom_userid,
            add_members=add_members, remove_members=remove_members,
        )
        if not body:
            raise ValueError("WecomAPI.update_group_chat requires at least one field")
        raw = await self._request("PATCH", f"{_PATH}/group-chats/{segment(group_key)}", json=body)
        return GroupChatUpdated.model_validate(raw)

    async def clear_group_chat_members(self, group_key: str, *, keep_owner: bool = True) -> ClearMembersResult:
        """移出群主以外的人。keep_owner=False 连群主一起移出，效果等于解散。

        以后可能要加回来的，先用 get_group_chat 存下 members。超时或中途失败时，已移出的人不会再出现在返回里。
        """
        raw = await self._request(
            "POST", f"{_PATH}/group-chats/{segment(group_key)}/clear-members", json={"keep_owner": keep_owner},
        )
        return ClearMembersResult.model_validate(raw)

    async def send_message(
        self,
        group_key: str,
        *,
        message_key: str,
        message_type: MessageType,
        content: str | None = None,
        textcard: Textcard | Mapping[str, Any] | None = None,
        mention_all: bool | None = None,
        mention_open_ids: Sequence[str] | None = None,
        mention_wecom_userids: Sequence[str] | None = None,
    ) -> MessageResult:
        """往群里发一条消息。24 小时内同一个群、同一个 message_key 只发一次。

        textcard 有跳转按钮但不能 @，text 可以 @ 指定的人和所有人，markdown 只能 @ 指定的人。
        返回 status 为 unknown 时不要自动重发，由人确认后换一个 message_key 再发。
        """
        require_nonempty(message_key, field="message_key", fn="WecomAPI.send_message")
        body = _fields(
            message_key=message_key, message_type=message_type, content=content, textcard=textcard,
            mention_all=mention_all, mention_open_ids=mention_open_ids, mention_wecom_userids=mention_wecom_userids,
        )
        raw = await self._request("POST", f"{_PATH}/group-chats/{segment(group_key)}/messages", json=body)
        return MessageResult.model_validate(raw)
