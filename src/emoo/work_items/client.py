"""emoo 工作项个人管理面 API（见 specs）。

`/open-api/v1/work_item*` 端点（首页外皮定制新增的个人操作面），
以 Emoo-User-Id 身份执行，只能访问/操作本人数据：

- `get`：GET /work_item/{item_id} 待办详情（完整原文）
- `mark_read`：POST /work_item/read 批量标记已读/未读（未读角标消除）
- `statistic`：GET /work_item/statistic 首页待办统计
- `send`：POST /work_item/send 直发站内信（口径同对话 send_message 确认卡）
- `list_sent`：GET /work_item/sent 「我发出的」批次列表（分页 + 状态过滤）
- `list_sent_recipients`：GET /work_item/sent/{id}/recipients 批次收件人名单
- `withdraw_sent`：POST /work_item/sent/{id}/withdraw 撤回批次（幂等）
- `track_sent`：POST /work_item/sent/{id}/track 批次跟进为待办（幂等）
- `delete_sent`：POST /work_item/sent/delete 批量归档发送记录

`from __future__ import annotations` 规避方法名遮蔽内置导致的 annotation
求值问题（沿用 chats/agents 模块惯例）。
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

from .._base import segment, require_nonempty
from .types import (
    DirectSendResult,
    MarkReadResult,
    SentBatchPage,
    SentDeleteResult,
    SentRecipients,
    TrackSentResult,
    WithdrawSentResult,
    WorkItemDetail,
    WorkItemStatistic,
)

__all__ = ["WorkItemsAPI"]

# 后端按 Asia/Shanghai 解读 due_at 文本（与 messages/client.py 同一口径）
_CN_TZ = timezone(timedelta(hours=8))
_WORK_ITEM_PATH = "/open-api/v1/work_item"
_SENT_PATH = f"{_WORK_ITEM_PATH}/sent"


def _fmt_due(due_at: date | str | None) -> str | None:
    """due_at 归一为后端接受的两种写法之一。

    date → 'YYYY-MM-DD'（只有日期，当天过完才逾期）；datetime →
    'YYYY-MM-DD HH:MM'（有具体时间，到点即逾期）；str 透传，格式由后端校验。

    后端按 Asia/Shanghai 解读这个字符串，所以带时区的 datetime 必须先换算到
    +08:00 再取墙面时间 —— 直接 strftime 会把绝对时刻整体平移（UTC 10:00 被
    读成 10:00+08:00，差 8 小时，发出去就可能已经逾期）。朴素 datetime 无从
    消歧，按墙面时间原样用，与契约的 Shanghai 口径一致。秒被丢弃：后端只收
    到分钟。
    """
    if due_at is None:
        return None
    if isinstance(due_at, datetime):
        # 必须先判 datetime：它是 date 的子类，走 date 分支会丢掉时间成分
        local = due_at.astimezone(_CN_TZ) if due_at.tzinfo else due_at
        return local.strftime("%Y-%m-%d %H:%M")
    if isinstance(due_at, date):
        return due_at.isoformat()
    return due_at


class WorkItemsAPI:
    """`/open-api/v1/work_item*` 个人管理面端点。"""

    def __init__(self, request_fn) -> None:
        self._request = request_fn

    async def create(self, content: str, *, due_at: datetime | None = None,
                     tag_id: int | None = None, due_has_time: bool | None = None) -> dict:
        """due_has_time：截止时间是否带具体时刻。True=到点即逾期，False=只有日期、
        当天过完才逾期；None（默认）由服务端按 Asia/Shanghai 推断（due_at 为 0 点整
        算只有日期，其余算有具体时间）。"""
        return await self._request("POST", _WORK_ITEM_PATH, json={
            "content": content, "due_at": due_at.isoformat() if due_at else None, "tag_id": tag_id,
            "due_has_time": due_has_time,
        })

    async def list(self, **filters: Any) -> dict:
        """可传 scope、tag_id、not_taged、page_size 和 current_page。"""
        return await self._request("GET", _WORK_ITEM_PATH, params=filters)

    async def update(self, item_id: int, **changes: Any) -> dict:
        """只提交显式传入的字段，传 None 可清空可空字段。"""
        body = {k: v.isoformat() if isinstance(v, datetime) else v for k, v in changes.items()}
        return await self._request("PUT", f"{_WORK_ITEM_PATH}/{segment(item_id)}", json=body)

    async def delete(self, item_id: int) -> dict:
        return await self._request("DELETE", f"{_WORK_ITEM_PATH}/{segment(item_id)}")

    async def list_tags(self) -> list[dict]:
        return await self._request("GET", f"{_WORK_ITEM_PATH}/tags")

    async def create_tag(self, name: str, color: str) -> dict:
        return await self._request("POST", f"{_WORK_ITEM_PATH}/tags", json=dict(name=name, color=color))

    async def update_tag(self, tag_id: int, *, name: str, color: str) -> dict:
        return await self._request("PUT", f"{_WORK_ITEM_PATH}/tags/{segment(tag_id)}",
                                   json=dict(name=name, color=color))

    async def delete_tag(self, tag_id: int) -> dict:
        return await self._request("DELETE", f"{_WORK_ITEM_PATH}/tags/{segment(tag_id)}")

    async def reorder_tags(self, tag_ids: list[int]) -> list[dict]:
        return await self._request("POST", f"{_WORK_ITEM_PATH}/tags/order", json={"tag_ids": tag_ids})

    async def get(self, item_id: int) -> WorkItemDetail:
        """GET /work_item/{item_id} — 待办详情（完整原文）。

        推送项返回完整原文（列表接口只给 500 字预览）。

        错误码：4006 workspace_not_found；4012 data_not_found（item_id
        不存在或不属于当前用户）；4084。
        """
        raw = await self._request("GET", f"{_WORK_ITEM_PATH}/{segment(item_id)}")
        return WorkItemDetail.model_validate(raw)

    async def mark_read(
        self, *, item_ids: list[int], has_read: bool
    ) -> MarkReadResult:
        """POST /work_item/read — 批量标记已读/未读。

        `item_ids` 非空、不可重复（4015）；任一 id 不属于当前用户整体
        拒绝（4012，data.item_id=第一个缺失项）。

        错误码：4006；4012；4015（重复）；4084。
        """
        raw = await self._request(
            "POST",
            f"{_WORK_ITEM_PATH}/read",
            json={"has_read": has_read, "item_ids": item_ids},
        )
        return MarkReadResult.model_validate(raw)

    async def statistic(self) -> WorkItemStatistic:
        """GET /work_item/statistic — 首页待办统计（分组计数）。

        错误码：4006 workspace_not_found；4084。
        """
        raw = await self._request("GET", f"{_WORK_ITEM_PATH}/statistic")
        return WorkItemStatistic.model_validate(raw)

    async def send(
        self,
        content: str,
        *,
        recipient_open_ids: list[str] | None = None,
        group_ids: list[int] | None = None,
        due_at: date | str | None = None,
        track_progress: bool = False,
    ) -> DirectSendResult:
        """POST /work_item/send — 直发站内信。

        给成员/用户组逐人落推送待办（口径同对话 send_message 确认卡）；
        `recipient_open_ids` 与 `group_ids` 至少一项（都空 → 本地直接
        ValueError，后端同样 4015）。收件人并集去重后送达，`total` 为实际
        送达人数。`track_progress=True` 时为发送人创建回执追踪待办。
        `content` ≤2000 字（后端校验）；`due_at` 传 date = 只有日期（当天过完
        才逾期），传 datetime = 有具体时间（到点即逾期），也可直接传
        'YYYY-MM-DD' / 'YYYY-MM-DD HH:MM' 字符串。后端按 Asia/Shanghai 解读：
        带时区的 datetime 会先换算到 +08:00，朴素 datetime 按字面时间用。

        错误码：4006；4012 data_not_found（open_id/group_id 不存在）；
        4015（收件人全空）；4084。
        """
        require_nonempty(content, field="content", fn="WorkItemsAPI.send")
        if not recipient_open_ids and not group_ids:
            raise ValueError(
                "WorkItemsAPI.send: recipient_open_ids / group_ids 至少一项"
            )
        body: dict[str, Any] = {"content": content}
        if recipient_open_ids is not None:
            body["recipient_open_ids"] = recipient_open_ids
        if group_ids is not None:
            body["group_ids"] = group_ids
        due = _fmt_due(due_at)
        if due is not None:
            body["due_at"] = due
        if track_progress:
            body["track_progress"] = True
        raw = await self._request("POST", f"{_WORK_ITEM_PATH}/send", json=body)
        return DirectSendResult.model_validate(raw)

    async def list_sent(
        self,
        *,
        current_page: int = 1,
        page_size: int = 20,
        status: str = "all",
        keyword: str | None = None,
    ) -> SentBatchPage:
        """GET /work_item/sent — 「我发出的」批次列表。

        本人确认且执行成功的直发/群发批次 + 收件人进度聚合。
        `status` ∈ all（默认）/ pending（进行中）/ done（全员办结）/
        withdrawn（已撤回）；`keyword`（≤100 字，大小写不敏感）匹配正文、
        发送时所选成员/用户组名、实际收件人姓名。

        每行带 `recipients`（发送时选的成员/用户组，撤回后不变；没有选择
        记录的批次如定时任务推送给实际收件人），列表直接显示收件人，不必
        逐行调 `list_sent_recipients`；逐人办理状态仍走它。

        错误码：4006；4084。
        """
        params: dict[str, Any] = {
            "current_page": current_page,
            "page_size": page_size,
            "status": status,
        }
        if keyword is not None:
            params["keyword"] = keyword
        raw = await self._request("GET", _SENT_PATH, params=params)
        return SentBatchPage.model_validate(raw)

    async def list_sent_recipients(self, approval_id: str) -> SentRecipients:
        """GET /work_item/sent/{approval_id}/recipients — 批次收件人名单。

        批次正文全文 + 收件人逐人状态。仅批次发起人或工作区管理员可读，
        其余一律 4012 data_not_found（业务码，非 HTTP 404），不泄露存在性。

        错误码：4006；4012（批次不存在或非发起人且非管理员）；4084。
        """
        require_nonempty(
            approval_id, field="approval_id", fn="WorkItemsAPI.list_sent_recipients"
        )
        raw = await self._request("GET", f"{_SENT_PATH}/{segment(approval_id)}/recipients")
        return SentRecipients.model_validate(raw)

    async def withdraw_sent(self, approval_id: str) -> WithdrawSentResult:
        """POST /work_item/sent/{approval_id}/withdraw — 撤回批次（幂等）。

        pending 收件项删除（WS 实时移除），已办/已勾条目保留，追踪项定格
        「已撤回 x/y」。`remaining`=撤回后剩余条数。工作区管理员可代撤：
        全量硬删（含已办与追踪项），落 withdrawn_by_admin 审计痕迹。

        错误码：4006；4012（批次不存在或非发起人且非管理员）；4084。
        """
        require_nonempty(
            approval_id, field="approval_id", fn="WorkItemsAPI.withdraw_sent"
        )
        raw = await self._request("POST", f"{_SENT_PATH}/{segment(approval_id)}/withdraw")
        return WithdrawSentResult.model_validate(raw)

    async def track_sent(self, approval_id: str) -> TrackSentResult:
        """POST /work_item/sent/{approval_id}/track — 批次跟进为待办（幂等）。

        创建/复活发送人回执追踪待办（收件人不受影响）；再次调用返回
        现有追踪项。仅批次发起人可跟进，管理员不代跟进。

        错误码：4006；4012（批次不存在或非发起人且非管理员）；
        4042 permission_denied（管理员不可代跟进，仅发起人）；4084。
        """
        require_nonempty(
            approval_id, field="approval_id", fn="WorkItemsAPI.track_sent"
        )
        raw = await self._request("POST", f"{_SENT_PATH}/{segment(approval_id)}/track")
        return TrackSentResult.model_validate(raw)

    async def delete_sent(self, approval_ids: list[str]) -> SentDeleteResult:
        """POST /work_item/sent/delete — 批量归档发送记录。

        仅软隐藏发起人侧批次（收件人条目不受影响），已跟进的联动移除
        追踪项。`approval_ids` 非空、≤50 个（后端校验）。

        错误码：4006；4012（批次不存在）；4084。
        """
        if not approval_ids:
            raise ValueError("WorkItemsAPI.delete_sent: approval_ids 不能为空")
        raw = await self._request(
            "POST", f"{_SENT_PATH}/delete", json={"approval_ids": approval_ids}
        )
        return SentDeleteResult.model_validate(raw)
