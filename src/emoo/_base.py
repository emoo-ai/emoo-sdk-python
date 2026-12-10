"""共享底层：错误类型、常量、三态 sentinel、表定位 helper。

被 `emoo/__init__.py` 的 `Emoo` 根类与各子 API（`folders.py` 等）共用。
不依赖任何子 API，避免循环 import。
"""

from typing import Any

__all__ = [
    "EmooError",
    "OAUTH_TOKEN_PATH",
    "OAUTH_TOKEN_TTL_FALLBACK",
    "UNSET",
    "require_nonempty",
    "require_table_id",
    "table_id_body",
]


class EmooError(Exception):
    """emoo OpenAPI 返回错误时抛出。`code` 是 emoo 业务错误码，caller 可据此分支。

    `data` 透传 body 里的错误详情（无则 None）——如限流 4154 的
    `{"retry_after": <秒>}`，caller 可取出精确等待时间。
    """

    def __init__(
        self, code: Any, message: str, status_code: int, data: Any = None
    ) -> None:
        self.code = code
        self.message = message
        self.status_code = status_code
        self.data = data
        super().__init__(f"{code} (HTTP {status_code}): {message}")


OAUTH_TOKEN_PATH = "/open-api/v1/auth/token"
OAUTH_TOKEN_TTL_FALLBACK = 7200


# Sentinel for "argument not provided" — distinguishes
# `update(folder_id=13, parent_id=None)` (move to root) from omitting the
# kwarg (keep current parent). Static checkers can't see object() as a valid
# `int | None`; runtime behavior is what matters here.
UNSET: Any = object()


def require_nonempty(value: str, *, field: str, fn: str) -> None:
    """必填字符串入参的非空校验（strip 后判空），多个子 API 共用。"""
    if not value or not value.strip():
        raise ValueError(f"{fn}: {field} must be a non-empty string")


def require_table_id(
    *, table_key: str | None, table_name: str | None, fn: str
) -> None:
    """多个 swagger 都用 table_key / table_name 二选一定位表，统一在这里校验。"""
    if not table_key and not table_name:
        raise ValueError(f"{fn} requires table_key or table_name")


def table_id_body(
    *, table_key: str | None, table_name: str | None
) -> dict[str, Any]:
    """构造只含已传字段的 table 定位 dict（None 不写入 body）。"""
    body: dict[str, Any] = {}
    if table_key:
        body["table_key"] = table_key
    if table_name:
        body["table_name"] = table_name
    return body


def segment(value: str | int) -> str:
    """路径参数只允许占一个段，拒绝分隔符和重复编码。"""
    from urllib.parse import quote

    text = str(value)
    if value is None or not text.strip() or text in (".", "..") or any(c in text for c in "/\\%"):
        raise ValueError("无效路径参数")
    return quote(text, safe="")
