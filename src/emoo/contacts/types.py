"""emoo 通讯录相关 DTO（见 specs）。

两类实体：
- ws_user（工作区用户）：对外统一用 open_id 标识，ws_user_type=1/2/3
  （1=用户、2=管理员、3=拥有者）。
- ws_group（角色）：被 Agent scope 与表权限引用，group_name 在 workspace 内唯一。

特殊语义：
- `UpdateWsUserFailedItem.failed_type` 包含 `open_id_not_found`、`employee_no_exists` 和 `invalid_custom_fields`，按 str 透传
  不重复约束（emoo 后端可能扩展）。
- PATCH 角色的 `group_desc` 三态在 client 层用 UNSET sentinel 处理，types 层不感知。
- `avatar_url` 是 7 天有效期的签名 URL，不长期存储/缓存；无头像时为空字符串。
- batch-get（POST /ws-user/batch-get、/ws-groups/batch-get）查不到的 id 静默省略，
  调用方用「请求集合 - 返回集合」推导缺失项。
"""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, SecretStr

from ..kb_tables.types import ColumnOptions, ColumnType

__all__ = [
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
    "UserListResult",
    "GroupListResult",
    "WsGroupMemberInfo",
    "GroupMembersResult",
]


class CurrentUser(BaseModel):
    """当前用户信息（GET /ws-user/me，Emoo-User-Id 对应的展示字段）。

    首页外皮顶栏头像/名字来源。仅需登录态，无需通讯录查看权限。
    `name` 按 ws_username → display_name → username → mobile_num 回退；
    `avatar_url` 为 7 天有效期签名 URL，null 时调用方按首字+哈希取色兜底。
    """

    open_id: str
    name: str
    avatar_url: str | None = None


class WsGroupBrief(BaseModel):
    """用户嵌套显示的所属角色简要信息（仅 id/group_name/workspace_id 必填）。"""

    id: int
    group_name: str
    workspace_id: int
    created_at: datetime | None = None
    updated_at: datetime | None = None
    avatar_url: str | None = None
    avatar_file_key: str | None = None
    group_desc: str | None = None


class WsUserField(BaseModel):
    """工作区花名册字段。按 field_key 关联成员资料，选择项按 value 读写。"""

    field_key: str
    field_name: str
    type: ColumnType
    multiple: bool
    required: bool
    order: int
    options: ColumnOptions | None = None


class WsUserInfo(BaseModel, hide_input_in_errors=True):
    """工作区用户。

    `ws_username` 缺失时后端按 display_name / username / mobile_num 回退。
    `ws_group_list` / `email` / `mobile_num` / `ext_info` 可能为 None。
    `custom_fields` 仅含查询指定的字段，未指定时为 None。
    `user_id`（平台全局用户 id）2026-11-24 起可选且标记 deprecated——兼容
    保留，存量代码不炸；对外标识成员一律用 `open_id`，新代码不要读 user_id。
    """

    open_id: str
    is_active: bool
    workspace_id: int
    ws_user_type: int
    # deprecated（emoo 2026-11-24）：兼容保留，仅为存量响应解析；勿新用
    user_id: int | None = None
    username: str | None = None
    ws_username: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    ws_group_list: list[WsGroupBrief] | None = None
    email: str | None = None
    mobile_num: str | None = None
    avatar_url: str | None = None
    employee_no: str | None = None
    ext_info: dict[str, Any] | None = None
    custom_fields: dict[str, Any] | None = Field(default=None, repr=False)


class CreateWsUserItem(BaseModel, hide_input_in_errors=True):
    """加入工作区时提供登录用户名、手机号或邮箱。私有化新建账号还需初始密码。"""

    username: str | None = None
    mobile_num: str | None = None
    country_code: str | None = None
    email: str | None = None
    ws_username: str | None = None
    initial_password: SecretStr | None = Field(default=None, repr=False)
    employee_no: str | None = None
    ws_group_ids: list[int] | None = None
    ext_info: dict[str, Any] | None = None
    custom_fields: dict[str, Any] | None = Field(default=None, repr=False)


class CreateWsUserResult(BaseModel, hide_input_in_errors=True):
    """按输入顺序逐项返回。成功时有 open_id，失败时有业务码和消息。"""

    code: int
    open_id: str | None = None
    message: str | None = None


class ResetWsUserPasswordRequest(BaseModel, hide_input_in_errors=True):
    """私有化平台管理员为当前工作区的其他成员重置平台密码。"""

    open_id: str
    new_password: SecretStr = Field(repr=False)


class UpdateWsUserItem(BaseModel, hide_input_in_errors=True):
    """open_id 必填。工号传空字符串清除，custom_fields 按键更新，非必填项传 None 清空。"""

    open_id: str
    ws_username: str | None = None
    employee_no: str | None = None
    ext_info: dict[str, Any] | None = None
    custom_fields: dict[str, Any] | None = Field(default=None, repr=False)


class UpdateWsUserFailedItem(BaseModel):
    """批量更新失败条目。

    failed_type 包括 open_id_not_found、employee_no_exists 和 invalid_custom_fields。
    """

    open_id: str
    failed_type: str
    ws_username: str | None = None
    employee_no: str | None = None
    ext_info: dict[str, Any] | None = None


class CreateWsGroupRequest(BaseModel):
    group_name: str
    group_desc: str | None = None


class UpdateWsGroupItem(BaseModel):
    """省略 group_desc 保留原值，显式传 None 或空串清空。"""

    ws_group_id: int = Field(strict=True, gt=0)
    group_name: str | None = None
    group_desc: str | None = None


class WsGroupInfo(BaseModel):
    """角色完整信息（id/group_name/created_at 必填）。

    emoo OpenAPI 2026-07：list/create/patch 响应不返 workspace_id / updated_at /
    avatar_file_key（旧 swagger 把这些标进 WsGroupInfo 是文档错误，新版已修正）。
    2026-08 新增 avatar_url（7 天签名 URL，无头像为空字符串）。
    """

    id: int
    group_name: str
    group_desc: str | None = None
    created_at: datetime | None = None
    avatar_url: str | None = None


class UserListResult(BaseModel, hide_input_in_errors=True):
    """用户列表分页结果。"""

    total: int
    page_size: int
    current_page: int
    total_pages: int
    results: list[WsUserInfo]


class GroupListResult(BaseModel):
    """角色列表分页结果。"""

    total: int
    page_size: int
    current_page: int
    total_pages: int
    results: list[WsGroupInfo]


class WsGroupMemberInfo(BaseModel):
    """角色成员项：用户标准字段子集（不含 ws_group_list 及记账字段）。"""

    open_id: str
    ws_user_type: int
    is_active: bool
    username: str | None = None
    ws_username: str | None = None
    email: str | None = None
    mobile_num: str | None = None
    avatar_url: str | None = None


class GroupMembersResult(BaseModel):
    """角色成员列表分页结果。"""

    total: int
    page_size: int
    current_page: int
    total_pages: int
    results: list[WsGroupMemberInfo]
