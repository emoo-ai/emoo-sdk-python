"""emoo 消息推送相关 DTO（见 specs）。

`PushMessageRequest` 是 oneOf(normal, agent)——客户端拆成 `MessagesAPI.push_normal`
与 `MessagesAPI.push_agent` 两个 typed 方法，避免 caller 漏传 message_info。
"""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

__all__ = [
    "NormalMessageInfo",
    "AgentMessageInfo",
    "PushResult",
    "DeleteMessageRequest",
    "DeleteResult",
    "BatchDeleteItemResult",
    "BatchDeleteResult",
]


class NormalMessageInfo(BaseModel):
    """普通消息附加信息（message_type=normal 时必填）。

    `from_title` 必填非空；`from_image_url` 不传时后端取 workspace 默认 logo。
    """

    from_title: str
    from_image_url: str | None = None
    detail_link: str | None = None


class AgentMessageInfo(BaseModel):
    """Agent 消息附加信息（message_type=agent 时必填）。

    `ws_agent_key` 必填非空；`chat_id` 不传或为空时后端自动创建新对话。
    v2.1.0 起 `chat_id` 是 integer（minimum 1），client 层序列化为 int。
    `title`（v2.7.0，可选，≤200，emoo 侧超过 100 字截断）是新对话的标题：
    不传用正文截断，纯文件用文件名；带 `chat_id` 时忽略。
    """

    ws_agent_key: str
    chat_id: int | None = None
    title: str | None = Field(default=None, min_length=1, max_length=200)


class PushResult(BaseModel):
    """推送结果（v2.1.0 工作项 OpenAPI：推送落地为统一工作项）。

    `item_id` 即收件人待办列表里的工作项 id；normal 类型不落 chat，
    `chat_id` / `chat_message_id` 为 null，agent 类型返回真实值。
    带 `approval_request` 推送时（工作项 swagger v2.6.0）返回卡片的
    `approval_id`（与请求体一致，emoo 侧已落卡）。
    """

    item_id: int
    chat_id: int | None
    chat_message_id: int | None
    approval_id: str | None = None


class DeleteMessageRequest(BaseModel):
    """按业务 key + 指定收件人删除推送待办（不回退到请求头身份）。"""

    model_config = ConfigDict(extra="forbid", strict=True, revalidate_instances="always")

    thread_key: str = Field(min_length=1, max_length=128)
    emoo_user_id: str = Field(min_length=1, max_length=100)

    @field_validator("thread_key", "emoo_user_id")
    @classmethod
    def require_nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must be a non-blank string")
        return value


class DeleteResult(BaseModel):
    """删除结果。deleted_count=0 表示无匹配项/重复删除，仍为成功。"""

    thread_key: str
    emoo_user_id: str
    deleted_count: Literal[0, 1]


class BatchDeleteItemResult(BaseModel):
    """批量删除逐条结果，index 与请求顺序对应。

    成功 data 为 DeleteResult，失败 data 保留字段/业务错误详情。
    thread_key / emoo_user_id 为 SDK 补充的定位信息；失败项可能是无效
    入参（包括缺失、null 或类型错误），故不强制字符串。
    """

    index: int = Field(ge=0, le=49, strict=True)
    code: int = Field(strict=True)
    message: str
    data: dict[str, Any] | DeleteResult | None = Field(union_mode="left_to_right")
    thread_key: Any = None
    emoo_user_id: Any = None

    @model_validator(mode="after")
    def validate_success_data(self) -> "BatchDeleteItemResult":
        if self.code == 200:
            self.data = DeleteResult.model_validate(self.data)
        return self

    @property
    def ok(self) -> bool:
        return self.code == 200

    @property
    def deleted_count(self) -> Literal[0, 1] | None:
        return self.data.deleted_count if self.ok else None

    @property
    def status_code(self) -> int:
        """逐项结果来自整体 HTTP 200 响应，字段错误的 code=400 是业务码。"""
        return 200

    @property
    def retry_after(self) -> float | None:
        """emoo 限流响应建议的等待秒数（无则 None）。"""
        if isinstance(self.data, dict):
            value = self.data.get("retry_after")
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                return float(value)
        return None


class BatchDeleteResult(BaseModel):
    """服务端批量删除汇总（每项独立事务，不整体原子）。"""

    success_count: int = Field(ge=0, le=50, strict=True)
    failure_count: int = Field(ge=0, le=50, strict=True)
    results: list[BatchDeleteItemResult] = Field(min_length=1, max_length=50)

    @model_validator(mode="after")
    def validate_counts(self) -> "BatchDeleteResult":
        successes = sum(item.ok for item in self.results)
        if self.success_count != successes or self.failure_count != len(self.results) - successes:
            raise ValueError("batch delete counts must match item results")
        return self

    @property
    def deleted_count(self) -> int:
        """SDK 便利汇总；服务端响应没有汇总 deleted_count 字段。"""
        return sum(item.deleted_count or 0 for item in self.results if item.ok)
