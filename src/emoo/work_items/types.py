"""emoo 工作项（个人管理面）相关 DTO（见 specs）。

与 `messages` 模块共用同一份工作项 swagger：`messages` 是**推送面**
（/message*，源系统向收件人落推送待办）；本模块是**个人管理面**
（/work_item*，以 Emoo-User-Id 身份读改本人待办、直发站内信、管理
「我发出的」批次）——首页外皮定制（home skin）新增的操作面。

枚举值（source/status/track_status/sent status）保持字符串透传，
不在客户端重复约束（OpenAPI 是唯一行为约束来源）。
"""

from datetime import date, datetime
from typing import Annotated, Any

from pydantic import BaseModel, BeforeValidator

__all__ = [
    "WorkItemDetail",
    "MarkReadResult",
    "WorkItemStatistic",
    "DirectSendResult",
    "SentBatch",
    "SentBatchPage",
    "SentBatchRecipient",
    "SentRecipient",
    "SentRecipients",
    "WithdrawSentResult",
    "TrackSentResult",
    "SentDeleteResult",
]


def _parse_sent_due(value: Any) -> Any:
    # 直接让 Pydantic 匹配 date | datetime 会把显式的 00:00 折叠为纯日期。
    if isinstance(value, str) and len(value) > 10:
        return datetime.fromisoformat(value)
    return value


_SentDue = Annotated[date | datetime, BeforeValidator(_parse_sent_due)]


class WorkItemDetail(BaseModel):
    """单条工作项详情（推送项返回完整原文；列表接口只给 500 字预览）。

    source ∈ self（自建，内容层可改）/ push（外部推送，仅态度层可改）。
    files 是交付文件（emoo 2026-11-25）：{file_key, file_name, file_size,
    mime_type}，不含签名 URL；纯文件待办的 content 是空串，无文件时为 None。
    """

    id: int
    source: str
    content: str
    files: list[dict[str, Any]] | None = None
    updated_at: datetime | None = None


class MarkReadResult(BaseModel):
    """批量标记已读/未读的回执。"""

    item_ids: list[int]
    has_read: bool


class WorkItemStatistic(BaseModel):
    """新版的逾期、今日到期、未来三天到期互不重叠。旧版未返回逾期数时为 None。"""

    work_item_pending_count: int
    work_item_unread_count: int
    work_item_overdue_count: int | None = None
    work_item_expire_today_count: int
    work_item_expire_in3_days_count: int
    work_item_done_count: int


class DirectSendResult(BaseModel):
    """直发站内信结果：approval_id 是跟进/撤回/名单的操作锚点。"""

    approval_id: str
    total: int


class SentBatchRecipient(BaseModel):
    """批次行收件人标签：发送时选的成员 / 用户组。

    type ∈ user（成员）/ group（用户组，整组广播）；id 在 user 时是 User 表
    id（与 SentRecipient.user_id 同域，不是 open_id），在 group 时是用户组 id；
    avatar_url 空字符串=无头像。
    """

    type: str
    id: int
    name: str
    avatar_url: str


class SentBatch(BaseModel):
    """「我发出的」批次：一次确认的群发 + 收件人进度聚合。

    `due_at` 仅有日期时为 date，指定时间（包括 00:00）时为 datetime。
    无时区的时间按 Asia/Shanghai 解读。无截止时间时为 None。

    `track_item_id` null=未跟进；track_status ∈ active/stopped/completed。
    `recipients` 是发送时选的成员/用户组标签，撤回后不变；没有选择记录的
    批次（如定时任务推送）给实际收件人，无收件人为空数组（旧版 emoo 不返回
    该字段，同样是空数组）。逐人办理状态走 `list_sent_recipients`。

    已撤回的行别拿 `total` / `done` 算完成率：发起人撤回会删掉未办条目
    （total 缩到已办人数），管理员代撤全删（total 为 0）。
    """

    approval_id: str | None = None
    title: str | None = None
    content: str | None = None
    sent_at: datetime | None = None
    due_at: _SentDue | None = None
    withdrawn: bool | None = None
    withdrawn_by_admin: bool | None = None
    track_item_id: int | None = None
    track_status: str | None = None
    total: int | None = None
    done: int | None = None
    unread: int | None = None
    recipients: list[SentBatchRecipient] = []


class SentBatchPage(BaseModel):
    """批次列表分页结果。"""

    total: int
    page_size: int
    current_page: int
    total_pages: int
    results: list[SentBatch]


class SentRecipient(BaseModel):
    """批次收件人逐人状态（avatar_url 空字符串=无头像）。"""

    user_id: int | None = None
    name: str | None = None
    avatar_url: str | None = None
    status: str | None = None
    done_at: datetime | None = None
    has_read: bool | None = None


class SentRecipients(BaseModel):
    """批次正文、撤回状态、追踪项和收件人名单。due_at 精度与 SentBatch 一致。"""

    content: str
    due_at: _SentDue | None = None
    withdrawn: bool | None = None
    withdrawn_by_admin: bool | None = None
    track_item_id: int | None = None
    track_status: str | None = None
    recipients: list[SentRecipient] = []


class WithdrawSentResult(BaseModel):
    """撤回批次结果：remaining=撤回后剩余（已办保留）条数。"""

    withdrawn: bool
    remaining: int
    total: int


class TrackSentResult(BaseModel):
    """批次跟进为待办结果（幂等创建/复活发送人回执追踪项）。"""

    track_item_id: int
    track_status: str


class SentDeleteResult(BaseModel):
    """批量归档发送记录结果（仅软隐藏发起人侧）。"""

    deleted: int
    approval_ids: list[str] = []
