"""emoo 消息推送 API（工作项 OpenAPI v2.7.0 的推送面，见 specs）。

同一份工作项 swagger 的**个人管理面**（/work_item* 详情/统计/直发/
「我发出的」批次管理）在 `work_items` 模块；本模块只管 /message* 推送。

同一 `/open-api/v1/message` 路径，POST 推送按 `message_type` 分两支：
- `push_normal`：普通消息，带 `normal_message_info`（from_title 必填）
- `push_agent`：Agent 消息，带 `agent_message_info`（ws_agent_key 必填）
- `delete`：DELETE /message，按 thread_key + 收件人删除推送待办
- `batch_delete`：DELETE /message/batch，批量删除 1～50 条推送待办

推送落地为收件人待办列表里的一条工作项（source=push）；带 `thread_key`
时同 (workspace, user, thread_key) 只保留一条，重推刷新内容并浮回。
content 原样传递普通文本/Markdown，完整原文保存；远端生成最多 500 字的
纯文本折叠预览，展开后渲染完整 Markdown，无需格式参数。
交付文件（emoo 2026-11-25）：`files` 引用本工作区已上传并确认的 file_key
（emoo/file_delivery.py），emoo 出文件卡并随消息持久保存；正文与文件至少
一项，只发文件时不传 content（不拿别的文字拼正文）。同 thread_key 重推会
替换原文件列表，要保留的文件须一起传。任一 file_key 无效（不存在 / 私有 /
跨工作区）整条拒收（4041，越权按不存在）。
审批卡（工作项 swagger v2.6.0）：agent 消息可携带 `approval_request`
（字段同回合内事件体），卡落在收件人与该 agent 的会话里、待办指向该会话；
卡与 files 互斥，approval_id 全局唯一（同 thread_key 重推不要再带卡，
emoo 4015 duplicate 拒收）。
会话标题（工作项 swagger v2.7.0）：agent 消息 `agent_message_info.title`
（可选，≤200，emoo 侧超过 100 字截断）是 emoo **新建会话**的标题——传了就用它，
不传用正文截断（纯文件用文件名）；带 `chat_id` 时忽略。旧版 emoo 会同步
调 LLM 起标题（每条 1～3 秒，批量推送因此超时），升级后不再调；旧版 emoo
忽略该字段，两边上线顺序无关。
限流 429（body.code=4154 rate_limit_exceeded，data.retry_after 秒），
默认 300 次/分钟。

推送目标用户：body 中 `emoo_user_id` 优先，不传时后端取 header `Emoo-User-Id`
。OAuth 应用未绑定用户时须显式指定收件人。
"""

from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta, timezone
from typing import Any

from .._base import require_nonempty
from .types import (
    BatchDeleteResult,
    DeleteMessageRequest,
    DeleteResult,
    PushResult,
)
from emoo.file_delivery import FileDelivery, content_or_files

__all__ = ["MessagesAPI"]

_MESSAGE_PATH = "/open-api/v1/message"
_MESSAGE_BATCH_PATH = f"{_MESSAGE_PATH}/batch"
_MAX_DELETE_BATCH = 50
_MAX_TITLE = 200  # emoo AgentMessageInfo.title 上限；空白串 emoo 同样拒收

# 朴素 due_at 按 UTC 解释，序列化为 +08:00 墙面时间
_CN_TZ = timezone(timedelta(hours=8))


def _fmt_due(due_at: datetime) -> str:
    aware = due_at if due_at.tzinfo else due_at.replace(tzinfo=timezone.utc)
    return aware.astimezone(_CN_TZ).isoformat()


def _apply_common(
    body: dict[str, Any],
    *,
    thread_key: str | None,
    due_at: datetime | None,
    due_has_time: bool | None,
    fn: str,
) -> None:
    """两种推送共用的业务键和截止时间，未指定的字段不发送。"""
    if thread_key is not None:
        require_nonempty(thread_key, field="thread_key", fn=fn)
        body["thread_key"] = thread_key
    if due_at is not None:
        body["due_at"] = _fmt_due(due_at)
    if due_has_time is not None:
        body["due_has_time"] = due_has_time


def _content_or_files(
    content: str | None,
    files: Sequence[FileDelivery | Mapping[str, Any]] | None,
    *,
    fn: str,
) -> tuple[str | None, list[dict[str, str]]]:
    """正文与交付文件至少一项 → (content, files 线形态)。

    口径同 content_or_files（emoo/file_delivery.py）：纯文件消息 content 为
    None——请求体不带该键，emoo 展示侧用文件名兜底。两者都空沿用 content
    非空校验的报错（emoo 同样拒收）。
    """
    text, refs = content_or_files(content, files)
    if not refs:
        require_nonempty(text, field="content", fn=fn)
    return text, [ref.as_ref() for ref in refs]


def _approval_payload(approval_request: Mapping[str, Any], *, fn: str) -> dict[str, Any]:
    """审批卡事件体 → 协议 dict。接受现成 Mapping 或带 model_dump 的
    pydantic 模型（实现 model_dump 的审批请求）；空字典直接报错。"""
    if hasattr(approval_request, "model_dump") and not isinstance(approval_request, Mapping):
        payload = approval_request.model_dump(exclude_none=True)
    else:
        payload = dict(approval_request)
    if not payload:
        raise ValueError(f"{fn}: approval_request 不能为空对象")
    return payload


class MessagesAPI:
    """`/open-api/v1/message` 与 `/message/batch` 消息端点。"""

    def __init__(self, request_fn) -> None:
        self._request = request_fn

    async def batch_push(self, messages: list[dict]) -> dict:
        """逐条透传 JSON，可在每条消息中提供 ISO 8601 字符串 due_at 和布尔值 due_has_time。

        检查 failure_count 和每项 code，整批 HTTP 成功仍可能有单项失败。
        """
        return await self._request("POST", _MESSAGE_BATCH_PATH, json={"messages": messages})

    async def push_normal(
        self,
        *,
        content: str | None = None,
        from_title: str,
        from_image_url: str | None = None,
        detail_link: str | None = None,
        emoo_user_id: str | None = None,
        thread_key: str | None = None,
        due_at: datetime | None = None,
        due_has_time: bool | None = None,
        files: Sequence[FileDelivery | Mapping[str, Any]] | None = None,
    ) -> PushResult:
        """POST /message (message_type=normal) — 推送普通消息。

        content 支持普通文本/Markdown，完整原文落工作项；不截断为 500 字。
        远端生成最多 500 字的纯文本预览，展开按 Markdown 渲染，无需格式参数。
        `from_title` 必填非空。
        `emoo_user_id` 不传时取请求头 Emoo-User-Id。
        `thread_key` 幂等锚点：同 key 重推刷新内容并浮回（≤128 字）。
        `due_at` 朴素值按 UTC 解释，序列化 +08:00。
        `due_has_time=True` 表示到点即逾期，False 表示当天过完才逾期。
        默认不发送该字段，新版 EMOO 按 Asia/Shanghai 推断，零点整视为只有日期。
        同一 `thread_key` 重推会同时覆盖截止时间和该标志。
        `files` 交付文件（FileDelivery 或 `{file_key, file_name}`）：与 content
        至少一项；只发文件时 body 不带 content。同 thread_key 重推替换文件列表。

        错误码：4006 workspace_not_found；4012 data_not_found（用户不存在）；
        4015 invalid_params（from_title 空 / files 超限或结构无效）；4041
        file_not_found（任一 file_key 不存在、私有或跨工作区，data.file_keys
        列出无效项，整条拒收）；4084 invalid_open_api_user_id；
        429/4154 限流（data.retry_after 秒）。
        """
        require_nonempty(
            from_title, field="from_title", fn="MessagesAPI.push_normal"
        )
        text, file_refs = _content_or_files(
            content, files, fn="MessagesAPI.push_normal"
        )
        info: dict[str, Any] = {"from_title": from_title}
        if from_image_url is not None:
            info["from_image_url"] = from_image_url
        if detail_link is not None:
            info["detail_link"] = detail_link
        body: dict[str, Any] = {"message_type": "normal"}
        if text is not None:
            body["content"] = text
        body["normal_message_info"] = info
        if file_refs:
            body["files"] = file_refs
        if emoo_user_id is not None:
            body["emoo_user_id"] = emoo_user_id
        _apply_common(
            body, thread_key=thread_key, due_at=due_at, due_has_time=due_has_time,
            fn="MessagesAPI.push_normal",
        )
        raw = await self._request("POST", _MESSAGE_PATH, json=body)
        return PushResult.model_validate(raw)

    async def delete(
        self, *, thread_key: str, emoo_user_id: str,
    ) -> DeleteResult:
        """DELETE /message — 删除指定收件人的推送待办（pending/done 均可）。

        两项必填：thread_key ≤128 字、emoo_user_id ≤100 字，不从请求头
        回退收件人。无匹配项返回 deleted_count=0（幂等成功）。
        不记完成、不删关联聊天；同 key 重推会新建待办。
        与 push 方法一样保留调用上下文身份约束，业务错误抛 EmooError。
        """
        request = DeleteMessageRequest(
            thread_key=thread_key, emoo_user_id=emoo_user_id,
        )
        raw = await self._request("DELETE", _MESSAGE_PATH, json=request.model_dump())
        return DeleteResult.model_validate(raw)

    async def batch_delete(
        self, messages: Sequence[DeleteMessageRequest | dict[str, Any]],
    ) -> BatchDeleteResult:
        """DELETE /message/batch — 一次请求删除 1～50 条推送待办。

        本地只预检数量和对象结构；每条字段由服务端独立校验、删除，
        字段/业务错误保留在 results，不影响其他条目。结果按请求顺序
        返回且不去重；重复删除成功（deleted_count=0）。
        每批只消耗一次请求额度，不整体原子，不自动拆批或重试。
        整批失败（含 429/4154）抛 EmooError，限流详情在 exc.data；
        网络异常直接上抛。deleted_count 汇总为 SDK 便利属性。
        """
        if not isinstance(messages, Sequence) or isinstance(messages, (str, bytes)):
            raise ValueError("MessagesAPI.batch_delete: messages must be a sequence of objects")
        if not 1 <= len(messages) <= _MAX_DELETE_BATCH:
            raise ValueError(
                f"MessagesAPI.batch_delete: messages must have 1-{_MAX_DELETE_BATCH} items, "
                f"got {len(messages)}"
            )
        body_messages: list[dict[str, Any]] = []
        for item in messages:
            if isinstance(item, DeleteMessageRequest):
                body_messages.append(item.model_dump())
            elif isinstance(item, dict):
                body_messages.append(dict(item))
            else:
                raise ValueError("MessagesAPI.batch_delete: each message must be an object")

        raw = await self._request(
            "DELETE", _MESSAGE_BATCH_PATH, json={"messages": body_messages},
        )
        result = BatchDeleteResult.model_validate(raw)
        if [item.index for item in result.results] != list(range(len(body_messages))):
            raise ValueError("MessagesAPI.batch_delete: response indices must match request order")
        for item, target in zip(result.results, body_messages):
            if item.ok:
                item.thread_key = item.data.thread_key
                item.emoo_user_id = item.data.emoo_user_id
            else:
                item.thread_key = target.get("thread_key")
                item.emoo_user_id = target.get("emoo_user_id")
        return result

    async def push_agent(
        self,
        *,
        content: str | None = None,
        ws_agent_key: str,
        chat_id: int | str | None = None,
        title: str | None = None,
        emoo_user_id: str | None = None,
        thread_key: str | None = None,
        due_at: datetime | None = None,
        due_has_time: bool | None = None,
        files: Sequence[FileDelivery | Mapping[str, Any]] | None = None,
        approval_request: Mapping[str, Any] | None = None,
    ) -> PushResult:
        """POST /message (message_type=agent) — 推送 Agent 消息。

        content 支持普通文本/Markdown，完整原文同时写入工作项和 chat 表
        （assistant 消息）；远端生成最多 500 字的纯文本预览，展开显示完整正文。
        `ws_agent_key` 必填非空；`chat_id` 不传时自动创建新对话。
        `chat_id` v2.1.0 为 integer（minimum 1）——容忍 str 传入，序列化时
        int() 收口（非数字 str 本地 ValueError）。`thread_key` / `due_at` /
        `due_has_time` 语义同 push_normal。`files` 语义同 push_normal（只发文件时新建会话的
        标题由 emoo 用文件名生成）。
        `title`（v2.7.0，可选，≤200，emoo 侧超过 100 字截断）：新建会话的标题，
        由调用方按待办意图给（SDK 不截正文、不调模型）；空白不传，超长本地
        ValueError（emoo 整条拒收）。不传时 emoo 用正文截断，纯文件用文件名；
        带 `chat_id` 时 emoo 忽略。

        `approval_request`（工作项 swagger v2.6.0）— 审批卡事件体，字段与
        回合内 approval_request 协议完全一致（approval_id / title / summary /
        ttl_seconds / fields / actions / supersedes / callback_member_id_format）。
        卡片原样透传 `layout`、`rules`、`group_id` 和 `issues`。同一会话中同一 Agent
        连续发送的同组卡仅合并展示，须使用不同的 `approval_id`。启用远程校验
        前须先在已认证回调中处理 `approval_validate`。`issues` 声明的字段问题
        只提示、不拦截确认，需要拦住批准仍用 `remote` 校验。
        `datetime` 仅用于顶层审批字段，值为 `YYYY-MM-DD HH:MM`，不能作为表格列。
        卡落在收件人与该 agent 的会话里，待办指向该会话；content 可省
        （emoo 用卡 summary 当待办摘要），带了就作为待办摘要。约束：
        - 卡与 `files` 互斥（emoo 整条拒收），本地同样 fail fast
        - approval_id 全局唯一：同 thread_key 重推不要重复带卡（emoo 4015
          duplicate 整条拒收）——待办刷新只重推文本，让已落的卡留在会话里
        - emoo 对浅校验不过 / approval_id 重复 / 卡与 content+files 冲突
          均返 4015（data.reason 区分），同步接口不降级
        回调仍走既有通道②（该 ws_agent_key 的 webhook），execute 无需感知
        卡是回合内还是回合外发出的。

        错误码：4045 chat_not_found；4081 ws_agent_not_found（不属于本
        workspace）；4092 invalid_open_api_ws_agent_key（不存在）；4015
        invalid_params（ws_agent_key 空 / invalid_chat_id / files 超限或结构
        无效 / approval_request_*）；4041 file_not_found（任一 file_key 无效，
        整条拒收）；4084 invalid_open_api_user_id；429/4154 限流。
        """
        require_nonempty(
            ws_agent_key, field="ws_agent_key", fn="MessagesAPI.push_agent"
        )
        if approval_request is not None and files:
            raise ValueError(
                "MessagesAPI.push_agent: approval_request 与 files 互斥"
                "（emoo 整条拒收），请去掉 files"
            )
        title_text = title.strip() if isinstance(title, str) else ""
        if len(title_text) > _MAX_TITLE:
            raise ValueError(
                f"MessagesAPI.push_agent: title 超长（≤{_MAX_TITLE}）: {title_text[:40]!r}"
            )
        if approval_request is not None:
            # 带卡时 content 可省（emoo 用卡 summary 当待办摘要），不做
            # 「正文与文件至少一项」校验
            text = content.strip() if isinstance(content, str) and content.strip() else None
            file_refs: list[dict[str, str]] = []
        else:
            text, file_refs = _content_or_files(
                content, files, fn="MessagesAPI.push_agent"
            )
        info: dict[str, Any] = {"ws_agent_key": ws_agent_key}
        if chat_id is not None:
            info["chat_id"] = int(chat_id)
        if title_text:
            info["title"] = title_text
        body: dict[str, Any] = {"message_type": "agent"}
        if text is not None:
            body["content"] = text
        body["agent_message_info"] = info
        if file_refs:
            body["files"] = file_refs
        if approval_request is not None:
            body["approval_request"] = _approval_payload(
                approval_request, fn="MessagesAPI.push_agent"
            )
        if emoo_user_id is not None:
            body["emoo_user_id"] = emoo_user_id
        _apply_common(
            body, thread_key=thread_key, due_at=due_at, due_has_time=due_has_time,
            fn="MessagesAPI.push_agent",
        )
        raw = await self._request("POST", _MESSAGE_PATH, json=body)
        return PushResult.model_validate(raw)
