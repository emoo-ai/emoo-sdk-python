"""emoo 对话相关 DTO（见 specs）。

新对话用 `create_task` 提交，再用 `get_message` 查询或 `stream_message_events` 订阅。

旧版 `POST /chat/messages` 有两种返回形态——`stream=false`（JSON 一次性）与
`stream=true`（SSE 流）。客户端按返回类型拆成两个方法：
- `ChatsAPI.send_message` → ChatMessageResult
- `ChatsAPI.stream_message` → AsyncIterator[ChatStreamEvent]

`ChatStreamEvent.data` 统一为 str——显式 SSE 事件保留原始 data；emoo 单键
JSON 事件取值后，字符串原样返回，其他值序列化为 JSON。token 是片段，
message_id 是整数串，status/error 可是 JSON，caller 按事件类型自己解析。
"""

from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, Field

__all__ = [
    "ChatInfo",
    "ChatListResult",
    "ChatTask",
    "ChatMessageState",
    "ChatMessageEvent",
    "ChatMessageResult",
    "ChatStreamEvent",
    "ChatMessage",
    "ChatHistoryPage",
    "RefFileInfo",
    "AgentBrief",
    "ToolCall",
    "ApprovalOption",
    "ApprovalOptionsPage",
    "ApprovalState",
    "ReviseUpdate",
    "ReviseResult",
    "GeneratedFile",
]


class ChatInfo(BaseModel):
    """对话信息（id 必填，title/时间戳可空）。

    `is_generating` 仅 PUT /chat/{chat_id} 改名响应携带（列表接口不返回）。
    """

    id: int
    title: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    is_generating: bool | None = None


class ChatListResult(BaseModel):
    """对话列表分页结果。"""

    total: int
    page_size: int
    current_page: int
    total_pages: int
    results: list[ChatInfo]


class ChatTask(BaseModel):
    """对话任务已受理。用回答的 message_id 查询或订阅。"""

    chat_id: int
    message_id: int


class ChatMessageState(ChatTask):
    """仅 success 返回完整回答。failed 时 error_code 可能包含公开错误码。"""

    status: Literal["pending", "running", "success", "failed", "cancelled"]
    complete_response: str | None
    error_code: str | None


class ChatMessageResult(BaseModel):
    """非流式消息响应（stream=false）。"""

    chat_id: int
    complete_response: str
    message_id: int


class ChatStreamEvent(BaseModel):
    """SSE 单个事件。

    `event` 取值 `status` / `message_id` / `token` / `done` / `error`
    （显式 event 名可扩展）。无显式 event 的单键 JSON 包按已知键识别事件；
    其他包保留为 `message`，data 原样透传。

    显式事件的 `data` 保留原始 payload；单键 JSON 事件取值，字符串原样
    返回，其他值序列化为 JSON 字符串，caller 按事件类型解析。

    多行 `data:` 已用 `\\n` 拼接。显式空 done 的 data 为 `""`，JSON
    `{"done": true}` 的 data 为 `"true"`。
    """

    event: str
    data: str


class ChatMessageEvent(ChatStreamEvent):
    """任务订阅事件。用最后处理的 event_id 续接，未携带游标的事件不更新它。

    snapshot 和 result 的 data 为 JSON 字符串。前者替换显示内容和进度，
    后者可用 ChatMessageState.model_validate_json 解析。
    """

    event_id: str | None = None


# --------------------------------------------------------------------------
# swagger v1.3.0 新增（首页外皮定制）：历史消息 / 工具调用 / 审批卡 / 下载
# --------------------------------------------------------------------------


class RefFileInfo(BaseModel, hide_input_in_errors=True):
    """消息引用文件（url 为临时下载地址，带过期）。"""

    file_key: str | None = None
    file_name: str | None = None
    url: str | None = Field(default=None, repr=False)
    file_size: int | None = None
    mime_type: str | None = None


class AgentBrief(BaseModel):
    """回答所用智能体（消息内嵌的简版信息）。"""

    ws_agent_key: str | None = None
    title: str | None = None
    avatar_url: str | None = None
    type: str | None = None
    is_custom: bool | None = None


def _validate_option_id(value: Any) -> str | int | float:
    # 在 JSON 进入浏览器前拦住精度丢失，不能把已舍入的数字自动转成字符串。
    if isinstance(value, str) and value.strip():
        return value
    if type(value) in (int, float) and abs(value) <= 2**53 - 1:
        return value
    raise ValueError("审批选项和依赖值须为非空字符串或绝对值不超过 9007199254740991 的有限数值，长数字 ID 请传字符串")


class ApprovalOption(BaseModel):
    """审批选项。展示 label，提交时保留 value 的原始类型。"""

    value: Annotated[str | int | float, BeforeValidator(_validate_option_id)]
    label: str
    color: str | None = None


class ApprovalOptionsPage(BaseModel):
    """待审批卡的远程候选项。has_more 为真时可以继续查询下一页。"""

    options: list[ApprovalOption]
    has_more: bool


class ApprovalState(BaseModel):
    """审批卡状态（decide 响应 / 卡片消息内嵌状态，chat swagger 2.0.0 起
    ChatMessage.approval $ref 本结构）。

    status ∈ pending/approved/rejected/expired/superseded；
    delivery_status ∈ none/delivering/delivered/failed；
    execution_status ∈ none/queued/running/succeeded/failed（内部写卡执行
    进度）；executor_type ∈ webhook/internal（webhook=协议 v1 卡（外部
    agent），internal=内部工具意图卡）。均保持字符串透传。`execution` 仅
    decide 响应携带（同步执行结果，结构未定义 → dict）。
    `selected_options` 按字段键保存批准时核验的顶层选项。表格选项存放在
    `selected_table_options[表字段键][行下标][列键]`，与 field_values 行序相同。
    旧卡这两个属性均可为 None。
    """

    approval_id: str | None = None
    status: str | None = None
    delivery_status: str | None = None
    execution_status: str | None = None
    executor_type: str | None = None
    action: str | None = None
    action_key: str | None = None
    decided_at: datetime | None = None
    expires_at: datetime | None = None
    field_values: dict[str, Any] | None = None
    selected_options: dict[str, list[ApprovalOption]] | None = None
    selected_table_options: dict[str, list[dict[str, list[ApprovalOption]]]] | None = None
    execution: dict[str, Any] | None = None


class ChatMessage(BaseModel, hide_input_in_errors=True):
    """历史消息（GET /chat/{chat_id}/messages 的元素）。

    swagger 对 ChatMessage **未声明任何 required 字段**——全部给默认值，
    类型仍校验（drift 检测靠字段类型）。`role` 实际取值 user/assistant、
    `feedback` 取值 like/dislike/null、`agent_task_status` 取值
    pending/running/success/failed/cancelled——保持字符串透传（OpenAPI 是
    唯一行为约束来源，不在客户端重复约束）。

    `approval` 与 decide 响应同构（ApprovalState，仅卡片消息有；chat
    swagger 2.0.0 起 $ref，含 executor_type）。

    `parent_message_id` 仅「重新生成」的回答有值，指向被重新生成的那个回答
    版本；其余为 null（不再指向提问）。

    `results`（chat swagger 2.2.0 起）是回答下方的结果卡，展示字段由平台从
    工具调用记录整理好：`generate_file` 生成的文件、`edit_office_file` 改出的
    Word/Excel 版本、`aggregate_data` 的统计图表（用户明确要图时）、
    `export_kb_images` 的图片压缩包。按 `type` 分两种形态——`file`：
    {tool_call_id, file_name, file_format, size_bytes, row_count, file_token, …}
    （`file_token` 直接交给 `ChatsAPI.download_generated_file`）；`chart`：
    {tool_call_id, chart_type, metric_type, buckets, …}。仅 assistant 消息有，
    没有结果为 None；结构以 swagger 为准，这里 dict 透传。
    """

    id: int | None = None
    chat_id: int | None = None
    role: str | None = None
    content: str | None = None
    parent_message_id: int | None = None
    ref_file_keys: list[str] | None = None
    ref_files: list[RefFileInfo] | None = None
    feedback: str | None = None
    ws_agent: AgentBrief | None = None
    has_search_tool_call: bool | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    cache_read_tokens: int | None = None
    cache_creation_tokens: int | None = None
    reasoning_tokens: int | None = None
    approval: ApprovalState | None = None
    agent_task_status: str | None = None
    ext_info: dict[str, Any] | None = None
    results: list[dict[str, Any]] | None = Field(default=None, repr=False)
    created_at: datetime | None = None


class ChatHistoryPage(BaseModel, hide_input_in_errors=True):
    """`GET /chat/{chat_id}/messages` 分页结果（分页按「组」计数）。

    每组 = 一条顶层消息 + 对它重新生成的版本；一轮问答是相邻的两组，主动
    推送自成一组（分组口径见 `ChatsAPI.history`）。
    组间时间正序：page 1 = 最早一组；打开长会话时按 `total_pages` 取最后
    一页，向前翻页取更早消息。
    """

    total: int
    page_size: int
    current_page: int
    total_pages: int
    results: list[list[ChatMessage]]


class ToolCall(BaseModel, hide_input_in_errors=True):
    """消息工具调用记录（工具卡片的还原数据源）。

    `result` 通常为结构化对象，兼容历史文本结果。generate_file：`file_token` 一等字段
    （另有 file_name/file_format/mime_type/size_bytes/row_count），失败时
    `{note: ...}` 无 file_token；search 类工具为引用列表对象。
    """

    id: int | None = None
    chat_message_id: int | None = None
    tool_call_id: str | None = None
    tool_name: str | None = None
    status: str | None = None
    args: dict[str, Any] | None = None
    result: dict[str, Any] | str | None = Field(default=None, repr=False)
    error_msg: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None


class ReviseUpdate(BaseModel):
    """整表修订单项：record_key + 字段名→新值。"""

    record_key: str
    changes: dict[str, Any]


class ReviseResult(BaseModel):
    """审批卡修订结果：accepted=false 时 skipped 给原因，approval_id 为新卡。"""

    accepted: bool
    skipped: str | None = None
    approval_id: str | None = None


class GeneratedFile(BaseModel):
    """生成文件下载结果（文件流整体读入内存）。

    `filename` 解析自 Content-Disposition（RFC 5987 filename* 优先，兼容
    普通 filename=）；后端未携带时为 None。
    """

    filename: str | None
    content_type: str | None = None
    content: bytes
