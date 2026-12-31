"""emoo 对话能力 API（见 specs）。

对话任务：`create_task` 提交，按回答的 message_id 使用 `get_message` 查询
或 `stream_message_events` 订阅。

基础端点（v1.2.0）：
- `GET /chat`：分页查询当前用户对话列表
- `POST /chat`：创建对话（可指定标题）
- `POST /chat/messages`（deprecated）：发送消息——按返回类型拆两个方法：
  - `send_message`（stream=false）→ ChatMessageResult
  - `stream_message`（stream=true）→ AsyncIterator[ChatStreamEvent]

swagger v1.3.0 新增（首页外皮定制）：
- `history`：GET /chat/{chat_id}/messages 历史消息（分页，按「组」计数；回答带结果卡 `results`）
- `rename` / `delete` / `batch_delete`：会话管理
- `stop_generation`：流式回答取消生成（幂等）
- `set_feedback`：消息点赞/点踩/取消
- `tool_calls`：消息工具调用详情（执行过程的工具卡片还原；回答下方的结果卡读 `history` 的 `ChatMessage.results`）
- `query_approval_options` / `decide_approval` / `revise_approval`：审批卡选项查询、决策、修订
- `download_generated_file`：生成文件下载（二进制流，文件随会话长期保留）

swagger v2.4.0 新增：`send_message` / `stream_message` 的 `web_search`——
按轮次指定要不要联网（True 允许 / False 禁止 / 不传沿用现状由模型判断）。

服务身份主动推送使用 call("addAgentMessage", body=...)。

两种 SSE 方法走 `Emoo._request_stream`（绕过 _handle_response，body 不预读），
response 在异步生成器的 finally 中关闭，提前退出时请用 contextlib.aclosing。
download_generated_file 同样走 `_request_stream`（二进制响应不进 JSON
envelope 解析），aread 后 finally aclose。

`from __future__ import annotations` 让方法签名 annotation 延迟求值——本类有
`list` 方法名，类 namespace 内 `list[...]` annotation 会触发 TypeError。
"""

from __future__ import annotations

import json
import urllib.parse
from io import IncrementalNewlineDecoder
from typing import Any, AsyncGenerator, AsyncIterator, Literal

from .._base import segment, EmooError
from .types import (
    ApprovalOptionsPage,
    ApprovalState,
    _validate_option_id,
    ChatHistoryPage,
    ChatInfo,
    ChatListResult,
    ChatMessageEvent,
    ChatMessageResult,
    ChatMessageState,
    ChatStreamEvent,
    ChatTask,
    GeneratedFile,
    ReviseResult,
    ReviseUpdate,
    ToolCall,
)

__all__ = ["ChatsAPI"]

_CHAT_PATH = "/open-api/v1/chat"
_CHAT_MESSAGES_PATH = "/open-api/v1/chat/messages"
_CHAT_STREAM_EVENT_NAMES = {"status", "message_id", "token", "done", "error"}
_TASK_STREAM_EVENT_NAMES = {"snapshot", "status", "token", "result", "stream_unavailable", "error", "done"}


def _require_nonempty_query(query: str) -> None:
    if not query or not query.strip():
        raise ValueError("ChatsAPI: query must be a non-empty string")


def _split_header_parts(header: str) -> list[str]:
    """按 `;` 切 Content-Disposition 参数段，双引号内的 `;` 不切。"""
    parts: list[str] = []
    buf: list[str] = []
    in_quotes = False
    for ch in header:
        if ch == '"':
            in_quotes = not in_quotes
            buf.append(ch)
        elif ch == ";" and not in_quotes:
            parts.append("".join(buf).strip())
            buf = []
        else:
            buf.append(ch)
    parts.append("".join(buf).strip())
    return [p for p in parts if p]


def _filename_from_content_disposition(header: str | None) -> str | None:
    """解析 Content-Disposition 里的文件名；无该头或无 filename 段返回 None。

    RFC 5987 `filename*=UTF-8''%E6%8A%A5.pdf` 优先（percent-decode），
    兼容普通 `filename="report.pdf"`（引号内 `;` 不当分隔符）。
    charset 段忽略（emoo 固定 UTF-8）。
    """
    if not header:
        return None
    for part in _split_header_parts(header):
        if part.lower().startswith("filename*="):
            value = part[len("filename*="):].strip().strip('"')
            if "''" in value:
                _, _, encoded = value.partition("''")
                value = encoded
            return urllib.parse.unquote(value) or None
    for part in _split_header_parts(header):
        if part.lower().startswith("filename="):
            return part[len("filename="):].strip().strip('"') or None
    return None


class ChatsAPI:
    """`/open-api/v1/chat*` 端点（对话列表 + 创建 + 发消息）。"""

    def __init__(self, request_fn, stream_request_fn) -> None:
        self._request = request_fn
        self._stream_request = stream_request_fn

    async def list(
        self,
        *,
        current_page: int = 1,
        page_size: int = 50,
    ) -> ChatListResult:
        """GET /chat — 分页查询当前用户对话列表。

        错误码：4084 invalid_open_api_user_id。
        """
        params: dict[str, Any] = {
            "current_page": current_page,
            "page_size": page_size,
        }
        raw = await self._request("GET", _CHAT_PATH, params=params)
        return ChatListResult.model_validate(raw)

    async def create(self, *, title: str | None = None) -> int:
        """POST /chat — 创建对话，返回 chat_id。

        `title` 可不传（缺省/传 null 生成默认标题，如 `new_chat 2026-11-23
        08:31:22`）；传则非空、≤200 字——校验形态与改名相同：空串/超限
        返回 HTTP 400（body.code=400 validation_error，data.field_errors，
        2026-11-23 实测；chat swagger 已同步该口径并声明 400 响应结构）。

        错误码：400 validation_error（title 空/超长，HTTP 400）；
        4084 invalid_open_api_user_id。
        """
        body: dict[str, Any] = {}
        if title is not None:
            body["title"] = title
        raw = await self._request("POST", _CHAT_PATH, json=body)
        # CreateChatResponse.data = {chat_id: int}——直接展开，避免无意义 wrapper。
        return int(raw["chat_id"])

    async def rename(self, chat_id: int, *, title: str) -> ChatInfo:
        """PUT /chat/{chat_id} — 修改会话标题，返回对话信息（含 is_generating）。

        `title` 必填非空、≤200 字（后端 DRF 校验，HTTP 400）。

        错误码：4045 chat_not_found；4084 invalid_open_api_user_id。
        """
        raw = await self._request(
            "PUT", f"{_CHAT_PATH}/{segment(chat_id)}", json={"title": title}
        )
        return ChatInfo.model_validate(raw)

    async def delete(self, chat_id: int) -> bool:
        """DELETE /chat/{chat_id} — 删除本人会话及其全部消息。

        错误码：4045 chat_not_found（不存在或非本人会话）；4084。
        """
        raw = await self._request("DELETE", f"{_CHAT_PATH}/{segment(chat_id)}")
        return raw is True

    async def batch_delete(self, chat_ids: list[int]) -> list[int]:
        """POST /chat/batch-delete — 批量删除本人会话（原子）。

        `chat_ids` 非空、≤100 个（后端 DRF 校验）；任一 id 非本人会话整体
        拒绝（4045）。返回实际删除的 id 列表（去重后）。
        """
        raw = await self._request(
            "POST", f"{_CHAT_PATH}/batch-delete", json={"chat_ids": chat_ids}
        )
        return [int(i) for i in raw]

    async def history(
        self,
        chat_id: int,
        *,
        current_page: int = 1,
        page_size: int = 50,
    ) -> ChatHistoryPage:
        """GET /chat/{chat_id}/messages — 会话历史消息（分页）。

        按 parent 关系折叠为二维数组：每组 = [一条顶层消息, ...对它重新生成的
        版本]。一轮问答是相邻的两组（[用户消息] 与 [回答, ...重新生成的回答]），
        不带提问的主动推送消息自成一组；重新生成的版本归在原回答那一组，即使
        它产生得更晚。渲染按 role 区分提问与回答，不要把 group[0] 当提问、
        group[1:] 当回答。仅会话所有者可读。分页按「组」计数，组间时间正序
        （page 1 = 最早一组）；打开长会话时按 `total_pages` 取最后一页，向前
        翻页取更早消息。

        回答消息（assistant）带 `results`——回答下方的结果卡（生成的文件、
        改出的 Word/Excel 版本、统计图表、图片压缩包；chat swagger 2.2.0 起），
        展示字段由平台整理好，没有结果为 None。生成文件卡取 `results` 里
        type=file 的 `file_token` 调 `download_generated_file`，不必再查
        `tool_calls`。

        错误码：4045 chat_not_found；4084。
        """
        params: dict[str, Any] = {
            "current_page": current_page,
            "page_size": page_size,
        }
        raw = await self._request(
            "GET", f"{_CHAT_PATH}/{segment(chat_id)}/messages", params=params
        )
        return ChatHistoryPage.model_validate(raw)

    async def stop_generation(self, message_id: int) -> bool:
        """POST /chat/generation/stop — 流式回答过程中取消生成。

        按 `message_id`（正在生成的 assistant 消息 id）反查任务取消；
        幂等：任务不存在/已终态不报错，仍返回 True。
        """
        raw = await self._request(
            "POST",
            f"{_CHAT_PATH}/generation/stop",
            json={"message_id": message_id},
        )
        return raw is True

    async def set_feedback(
        self,
        chat_id: int,
        message_id: int,
        feedback: Literal["like", "dislike"] | None,
    ) -> int:
        """POST /chat/{chat_id}/messages/{message_id}/feedback — 点赞/点踩/取消。

        仅 assistant 消息可反馈。`feedback=None` 取消反馈（body 显式传
        null）；返回消息 id。

        错误码：4048 chat_message_not_found（消息不存在/非该会话/非本人/
        非 assistant 消息）。
        """
        raw = await self._request(
            "POST",
            f"{_CHAT_PATH}/{segment(chat_id)}/messages/{segment(message_id)}/feedback",
            json={"feedback": feedback},
        )
        return int(raw)

    async def tool_calls(self, message_id: int) -> list[ToolCall]:
        """GET /chat/messages/{message_id}/tool-calls — 消息工具调用详情。

        还原历史消息里执行过程的工具卡片（搜索、写库等）。回答下方的结果卡
        （生成的文件 / 改出的版本 / 图表 / 图片压缩包）在 `history` 返回的
        `ChatMessage.results` 里（chat swagger 2.2.0 起），不必从这里解析；
        generate_file 类工具的下载 token 是 `ToolCall.result` dict 的
        `file_token` 一等字段（2026-11-21 联调实测；swagger 标注 string
        滞后）。

        错误码：4048 chat_message_not_found；4084。
        """
        raw = await self._request(
            "GET", f"{_CHAT_PATH}/messages/{segment(message_id)}/tool-calls"
        )
        return [ToolCall.model_validate(tc) for tc in raw]

    async def query_approval_options(
        self,
        approval_id: str,
        *,
        field_key: str,
        column_key: str | None = None,
        dependencies: dict[str, str | int | float] | None = None,
        keyword: str | None = None,
        page: int | None = None,
        page_size: int | None = None,
        values: list[str | int | float] | None = None,
    ) -> ApprovalOptionsPage:
        """查询本人待审批卡上 remote=true 的 select 候选，不提交决策。

        表格列传 field_key=表字段键、column_key=列键，依赖名保留 row. 或
        form. 前缀。顶层选择不传 column_key。dependencies 只传 depends_on
        声明的字段及当前值。默认查第一页，每页 1–50 项，默认 50 项。
        keyword 最多 200 字符，支持空串。回显时改传 values（1–50 个不同的
        选项值），不能同时指定关键词或分页参数。选项 ID 和依赖值的数值
        绝对值不能超过 9007199254740991，长数字 ID 从源头使用字符串。
        """
        if not isinstance(field_key, str) or not field_key.strip():
            raise ValueError("field_key 不能为空")
        body: dict[str, Any] = {"field_key": field_key}
        if column_key is not None:
            if not isinstance(column_key, str) or not column_key.strip():
                raise ValueError("column_key 不能为空")
            body["column_key"] = column_key
        if dependencies is not None:
            for value in dependencies.values():
                _validate_option_id(value)
            body["dependencies"] = dependencies
        if values is None:
            if keyword is not None and (not isinstance(keyword, str) or len(keyword) > 200):
                raise ValueError("keyword 必须是最多 200 个字符的字符串")
            if page is not None and (type(page) is not int or page < 1):
                raise ValueError("page 必须是正整数")
            if page_size is not None and (type(page_size) is not int or not 1 <= page_size <= 50):
                raise ValueError("page_size 必须是 1 到 50 的整数")
            body.update(
                keyword="" if keyword is None else keyword,
                page=1 if page is None else page,
                page_size=50 if page_size is None else page_size,
            )
        else:
            if keyword is not None or page is not None or page_size is not None:
                raise ValueError("values 不能与 keyword、page 或 page_size 同时使用")
            if not isinstance(values, list) or not 1 <= len(values) <= 50:
                raise ValueError("values 必须是包含 1 到 50 个选项 ID 的数组")
            for value in values:
                _validate_option_id(value)
            if len(set(values)) != len(values):
                raise ValueError("values 中的选项 ID 不能重复")
            body["values"] = values
        raw = await self._request(
            "POST", f"{_CHAT_PATH}/approvals/{segment(approval_id)}/options", json=body
        )
        return ApprovalOptionsPage.model_validate(raw)

    async def decide_approval(
        self,
        approval_id: str,
        *,
        action_key: str,
        field_values: dict[str, Any] | None = None,
    ) -> ApprovalState:
        """POST /chat/approvals/{approval_id}/decide — 审批卡决策（强制点）。

        `action_key` 来自卡片快照（approve / reject / 具体按钮 key）；
        卡片含表单时 `field_values` 必传终值。按钮可见性只是 UX，本接口
        服务端强校验：越权、过期、已决策一律拒绝。决策后同步执行内部写卡，
        响应 `ApprovalState.execution` 携带执行进度。

        日期类字段传字符串。`date` 用 `YYYY-MM-DD`，`datetime` 用
        `YYYY-MM-DD HH:mm`（如 `2026-12-10 00:00`）。外部智能体的审批卡
        仅允许顶层字段使用 `datetime`，表格列不支持。SDK 原样传递字段值。

        从会话历史读取卡片后，按同一成员格式提交 field_values，响应也使用该格式。
        声明 open_id 的 Agent 卡与平台内部卡使用 open_id / open_ids；未声明或
        声明 ws_user_id 的 Agent 卡使用正整数 ws_user id / ws_user_ids。
        reject 宽松（草稿引用已离区成员不阻断）；approve 仍严格校验成员存在
        与工作区归属。

        常见错误包括 4231 approval_not_found（卡片不存在或非本人审批）、
        4228 approval_already_decided（已决策）、4229 approval_expired（已过期）
        和 4230 approval_field_values_invalid（表单值非法，原因见 data.reason）。
        """
        body: dict[str, Any] = {"action_key": action_key}
        if field_values is not None:
            body["field_values"] = field_values
        raw = await self._request(
            "POST", f"{_CHAT_PATH}/approvals/{segment(approval_id)}/decide", json=body
        )
        return ApprovalState.model_validate(raw)

    async def revise_approval(
        self,
        approval_id: str,
        *,
        updates: list[ReviseUpdate | dict[str, Any]],
    ) -> ReviseResult:
        """POST /chat/approvals/{approval_id}/revise — 整表修改卡抽屉编辑保存。

        卡面/基线服务端现算，客户端只传 `record_key` + `changes`；旧卡作废
        （superseded）、重发一张新修改卡。`updates` ≤100 项（后端校验）。

        错误码（2026-11-21 联调实测，swagger 未同步）：4231
        approval_not_found（不存在/非本人/非修改卡）；4228
        approval_already_decided。
        """
        items = [
            u.model_dump() if isinstance(u, ReviseUpdate) else u for u in updates
        ]
        raw = await self._request(
            "POST",
            f"{_CHAT_PATH}/approvals/{segment(approval_id)}/revise",
            json={"updates": items},
        )
        return ReviseResult.model_validate(raw)

    async def download_generated_file(self, token: str) -> GeneratedFile:
        """GET /chat/generated-files/download?token= — 下载生成文件。

        `token` 来自 `history` 返回的 `ChatMessage.results`（type=file 的
        `file_token`，chat swagger 2.2.0 起），也可从 `tool_calls` 的 result
        内取。`edit_office_file` 生成的版本也用此接口，保留 `ver-` 前缀。

        生成文件随会话长期保留。会话已删除、文件不存在或非本人访问均抛出
        `EmooError`（`status_code == 404`），无法区分原因。旧版 EMOO 的
        临时文件过期也可能返回 404。

        HTTP 200 的 JSON 业务错误同样抛出 `EmooError`。二进制响应整体读入
        内存，`filename` 解析自 Content-Disposition（RFC 5987 支持中文名）。
        """
        resp = await self._stream_request(
            "GET", f"{_CHAT_PATH}/generated-files/download", params={"token": token}
        )
        try:
            content_type = resp.headers.get("content-type", "")
            if "application/json" in content_type:
                raise await _emoo_error_from_stream(
                    resp, content_type, expected="binary file"
                )
            content = await resp.aread()
            return GeneratedFile(
                filename=_filename_from_content_disposition(
                    resp.headers.get("content-disposition")
                ),
                content_type=content_type or None,
                content=content,
            )
        finally:
            await resp.aclose()

    async def add_agent_message(self, chat_id: int, **fields: Any) -> dict:
        """应用主动向已有智能体会话追加消息。

        卡片原样透传 `layout`、`rules`、`group_id` 和 `issues`。同一会话中同一 Agent
        连续发送的同组卡仅合并展示，须使用不同的 `approval_id`。启用远程校验
        前须先在已认证回调中处理 `approval_validate`。`issues` 声明的字段问题
        只提示、不拦截确认，需要拦住批准仍用 `remote` 校验。
        `approval_request` 中的 `datetime` 仅限顶层字段，值用
        `YYYY-MM-DD HH:mm`，不能作为表格列。旧版 EMOO 可能只支持
        `date`（`YYYY-MM-DD`）。
        """
        return await self._request("POST", f"{_CHAT_PATH}/agent-messages",
                                   json=dict(chat_id=chat_id, **fields))

    async def create_task(
        self,
        query: str,
        *,
        chat_id: int | None = None,
        file_list: list[str] | None = None,
        ws_agent_key: str | None = None,
        web_search: bool | None = None,
        client_request_id: str | None = None,
    ) -> ChatTask:
        """POST /chat/tasks — 提交一轮对话，受理后立即返回 chat_id 和 message_id。

        省略 chat_id 会新建对话。同一对话上一轮仍在生成时提交新一轮返回 4177。
        如需断线重试，首次提交前生成并保存 client_request_id。原任务记录存在时，
        同一工作区、用户和 OAuth 客户端或 API Key 用相同参数重试会返回原 ID。
        同一请求 ID 换用不同参数会返回 4015。SDK 不自动生成请求 ID 或重试。
        ws_agent_key 和 web_search 只对本轮生效。第三方智能体不支持的联网
        设置可能在受理后失败，需查询或订阅最终状态。
        """
        body = _build_message_body(
            query=query,
            chat_id=chat_id,
            file_list=file_list,
            ws_agent_key=ws_agent_key,
            web_search=web_search,
        )
        if client_request_id is not None:
            body["client_request_id"] = client_request_id
        raw = await self._request("POST", f"{_CHAT_PATH}/tasks", json=body)
        return ChatTask.model_validate(raw)

    async def get_message(self, message_id: int) -> ChatMessageState:
        """GET /chat/messages/{message_id} — 查询回答状态，成功时返回完整正文。"""
        raw = await self._request("GET", f"{_CHAT_MESSAGES_PATH}/{segment(message_id)}")
        return ChatMessageState.model_validate(raw)

    async def stream_message_events(
        self, message_id: int, *, after: str | None = None,
    ) -> AsyncGenerator[ChatMessageEvent, None]:
        """GET /chat/messages/{message_id}/stream — 订阅已有回答，不会重新提问。

        首次省略 after，续接时传入最后处理的 event_id（如 17-0）。snapshot
        替换显示的正文和进度，token 追加正文，status 更新进度。result 是最终
        结果，可能直接到达。stream_unavailable 时改用 get_message 查询。
        done 仅代表连接结束。建流前的业务错误抛 EmooError，流内错误为 error
        事件。提前退出用 contextlib.aclosing 关闭流。
        """
        resp = await self._stream_request(
            "GET", f"{_CHAT_MESSAGES_PATH}/{segment(message_id)}/stream",
            params={"after": after} if after is not None else None,
        )
        try:
            async for event, data, event_id in _stream_events(resp, resumable=True):
                yield ChatMessageEvent(event=event, data=data, event_id=event_id)
        finally:
            await resp.aclose()

    async def send_message(
        self,
        query: str,
        *,
        chat_id: int | None = None,
        file_list: list[str] | None = None,
        ws_agent_key: str | None = None,
        web_search: bool | None = None,
    ) -> ChatMessageResult:
        """POST /chat/messages (stream=false) — 一次性返回 AI 完整回答。

        deprecated：此接口将在对话任务接口正式发布六个月后下线。
        请改用 create_task 提交、get_message 查询。

        `query` 必填非空；`chat_id` 不传则后端创建新对话；
        `file_list` 最多 10 个 file_key（由后端校验）。
        `ws_agent_key` 指定本轮由哪个智能体回答，每轮单独生效，不沿用上一轮；
        不传由默认助手回答。旧版 EMOO 不传时可能自动转给其他智能体。
        `web_search` 决定本轮联网（见 `_build_message_body`），不传沿用现状。

        错误码：4044 chat_message_query_required；4084；4092
        invalid_open_api_ws_agent_key（ws_agent_key 不存在或不属于当前
        OAuth Client 工作区）；4015 invalid_params（data.reason=
        web_search_not_enabled / web_search_unsupported_by_agent）。
        """
        body = _build_message_body(
            query=query,
            chat_id=chat_id,
            file_list=file_list,
            ws_agent_key=ws_agent_key,
            web_search=web_search,
            stream=False,
        )
        raw = await self._request("POST", _CHAT_MESSAGES_PATH, json=body)
        return ChatMessageResult.model_validate(raw)

    async def stream_message(
        self,
        query: str,
        *,
        chat_id: int | None = None,
        file_list: list[str] | None = None,
        ws_agent_key: str | None = None,
        web_search: bool | None = None,
    ) -> AsyncIterator[ChatStreamEvent]:
        """POST /chat/messages (stream=true) — SSE 流式返回。

        deprecated：此接口将在对话任务接口正式发布六个月后下线。
        请改用 create_task 提交、stream_message_events 订阅。

        async for event in emoo.chats.stream_message(query=...):
            if event.event == "token":
                print(event.data, end="")
            elif event.event == "error":
                ...

        `ws_agent_key` 的规则与 `send_message` 相同：每轮单独生效，不传由默认助手回答。

        事件类型：`status` / `message_id` / `token` / `done` / `error`。
        支持显式 `event:` 和 emoo 的 `data: {"token": "..."}` 单键 JSON。
        显式事件的 data 原样透传；单键 JSON 取值，字符串原样返回，其他值
        序列化为 JSON 字符串，caller 按事件类型解析。多行 data 用 `\\n` 拼接。

        **流开始前**若后端用 application/json 拒绝（query 空 / ws_agent_key 不存在 /
        `web_search` 不被接受等），抛 EmooError；流开始后业务错误走 `event=error`。

        提前停止消费时，用 `contextlib.aclosing` 及时关闭流。
        """
        body = _build_message_body(
            query=query,
            chat_id=chat_id,
            file_list=file_list,
            ws_agent_key=ws_agent_key,
            web_search=web_search,
            stream=True,
        )
        resp = await self._stream_request(
            "POST", _CHAT_MESSAGES_PATH, json=body
        )
        try:
            async for event, data, _ in _stream_events(resp, resumable=False):
                yield ChatStreamEvent(event=event, data=data)
        finally:
            await resp.aclose()


async def _task_stream_lines(resp) -> AsyncIterator[str]:
    # httpx.aiter_lines() 还会在 JSON 正文中的 U+2028 等字符处断行。
    # SSE 只按 CR、LF 和 CRLF 分行，CRLF 可能横跨两个分块。
    decoder = IncrementalNewlineDecoder(None, translate=True)
    parts: list[str] = []
    async for chunk in resp.aiter_text():
        *lines, tail = decoder.decode(chunk).split("\n")
        for line in lines:
            parts.append(line)
            yield "".join(parts)
            parts.clear()
        if tail:
            parts.append(tail)
    if parts:
        yield "".join(parts)


async def _stream_events(resp, *, resumable: bool) -> AsyncIterator[tuple[str, str, str | None]]:
    content_type = resp.headers.get("content-type", "")
    if "text/event-stream" not in content_type:
        # emoo 在 stream 开始前用 application/json 拒绝（HTTP 200 + envelope）
        raise await _emoo_error_from_stream(resp, content_type)

    current_event: str | None = None  # None 表示没有显式 event 字段
    data_lines: list[str] = []

    lines = _task_stream_lines(resp) if resumable else resp.aiter_lines()
    async for line in lines:
        if line == "":
            # 空行 = 事件边界
            if current_event is not None or data_lines:
                yield _parse_stream_event(current_event, "\n".join(data_lines), resumable)
            current_event = None
            data_lines = []
            continue
        if line.startswith(":"):
            continue  # SSE 注释
        if line.startswith("event:"):
            current_event = line[len("event:"):].strip() or "message"
        elif line == "data":
            data_lines.append("")
        elif line.startswith("data:"):
            # SSE 冒号后仅第一个 ASCII 空格是分隔符，其余空白属于正文。
            data_lines.append(line[len("data:"):].removeprefix(" "))
        # id: / retry: 等其他字段忽略
    # 流末尾若缓冲还有内容（最后一个事件后无空行收尾），flush 一次
    if current_event is not None or data_lines:
        yield _parse_stream_event(current_event, "\n".join(data_lines), resumable)


def _parse_stream_event(
    event: str | None, data: str, resumable: bool,
) -> tuple[str, str, str | None]:
    if event is None:
        try:
            payload = json.loads(data)
        except json.JSONDecodeError:
            payload = None
        if isinstance(payload, dict):
            event_id = payload.pop("event_id", None) if resumable else None
            names = _TASK_STREAM_EVENT_NAMES if resumable else _CHAT_STREAM_EVENT_NAMES
            if len(payload) == 1 and (event_id is None or isinstance(event_id, str)):
                name, value = next(iter(payload.items()))
                if name in names:
                    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
                    return name, text, event_id
    return event or "message", data, None


def _build_message_body(
    *,
    query: str,
    chat_id: int | None,
    file_list: list[str] | None,
    ws_agent_key: str | None,
    web_search: bool | None,
    stream: bool | None = None,
) -> dict[str, Any]:
    """构造消息请求。仅旧接口传 stream，未指定的可选字段不发送。

    `web_search`（契约 v2.4.0）是三态，所以不传和 False 必须区分开：True 允许本轮
    联网并明确告知模型可用网页资料，False 禁止，不传（None）沿用现状由模型按问题
    判断。旧接口的两种拒收都是 4015 invalid_params + data.reason：工作区或平台总
    开关没开联网却传 True → web_search_not_enabled；本轮由第三方智能体（非内置
    助手）接管 → web_search_unsupported_by_agent，因为那一轮联网与否不由 emoo 决定。
    会话里用户说过「不要联网」这类持续指令时，该指令仍然优先。
    """
    _require_nonempty_query(query)
    body: dict[str, Any] = {"query": query}
    if stream is not None:
        body["stream"] = stream
    if chat_id is not None:
        body["chat_id"] = chat_id
    if file_list is not None:
        body["file_list"] = file_list
    if ws_agent_key is not None:
        body["ws_agent_key"] = ws_agent_key
    if web_search is not None:
        body["web_search"] = web_search
    return body


async def _emoo_error_from_stream(
    resp, content_type: str, *, expected: str = "text/event-stream"
) -> EmooError:
    """非预期 Content-Type 的响应 → 读 body 构造 EmooError。

    走到这里通常是 HTTP 200 + application/json 业务错误（emoo 风格）；
    HTTP >= 400 已在 `_request_stream` 里抛过，不会进这里。`expected`
    描述调用方期待的内容类型（SSE 流 / 二进制文件），仅用于兜底 message。
    """
    body: Any = None
    try:
        raw = await resp.aread()
        body = json.loads(raw)
    except (ValueError, json.JSONDecodeError):
        body = None
    code: Any = "non_event_stream_response"
    message = (
        f"expected {expected} but got {content_type!r}"
        if content_type
        else f"expected {expected} but got empty content-type"
    )
    data = None
    if isinstance(body, dict):
        code = body.get("code", code)
        message = body.get("message", message)
        data = body.get("data")
    return EmooError(
        code=code, message=message, status_code=resp.status_code, data=data,
    )
