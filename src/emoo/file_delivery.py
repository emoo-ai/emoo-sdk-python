"""消息附件引用及文件名校验。"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import Any

from pydantic import BaseModel, model_validator

MAX_FILES_PER_MESSAGE = 30  # emoo 单条消息文件上限（与对话附件一致）
FILE_NAME_MAX_LENGTH = 255

_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f-\x9f]")


def sanitize_file_name(name: str) -> str:
    """展示名清洗（口径见模块 docstring）；非字符串按空串处理。"""
    if not isinstance(name, str):
        return ""
    basename = re.split(r"[/\\]", name)[-1]
    return _CONTROL_CHARS.sub("", basename).strip()[:FILE_NAME_MAX_LENGTH]


class FileDelivery(BaseModel):
    """emoo 交付文件引用：`{"file": {...}}` 事件体 / 推送接口 `files` 元素。

    构造即校验（fail fast 同 OpenLink / Status）：file_key 空白或非字符串直接
    ValidationError——emoo 对这种引用是静默丢弃 / 整条拒收，业务 bug 要在源头
    炸出来。file_name 在构造时清洗完毕。
    """

    file_key: str
    file_name: str = ""

    @model_validator(mode="before")
    @classmethod
    def _normalize(cls, data: Any) -> Any:
        # 只改入参 dict、不在 after 校验器里回写字段（同 Status 先例）
        if isinstance(data, dict):
            data = dict(data)
            if isinstance(data.get("file_key"), str):
                data["file_key"] = data["file_key"].strip()
            file_name = data.get("file_name")
            if file_name is None:
                data.pop("file_name", None)
            elif isinstance(file_name, str):
                data["file_name"] = sanitize_file_name(file_name)
        return data

    @model_validator(mode="after")
    def _check_file_key(self) -> "FileDelivery":
        if not self.file_key:
            raise ValueError("file_key 不能为空白")
        return self

    def as_ref(self) -> dict[str, str]:
        """协议线形态 `{file_key[, file_name]}`：展示名为空则不传。"""
        ref = {"file_key": self.file_key}
        if self.file_name:
            ref["file_name"] = self.file_name
        return ref


def normalize_files(
    files: Iterable[FileDelivery | Mapping[str, Any]] | None,
) -> list[FileDelivery]:
    """files 入参归一：FileDelivery 或 `{file_key, file_name}` 映射 → FileDelivery 列表。

    None → []；同一 file_key 重复只留第一个（emoo 同口径）；超过单条
    上限 raise ValueError——推送接口对超限是整条拒收，必须在发送前拦住。
    """
    if files is None:
        return []
    if (
        isinstance(files, (str, bytes, Mapping, FileDelivery))
        or not isinstance(files, Iterable)
    ):
        # 单个引用 / 字符串 / 非序列：给出明确报错，不逐字符或逐属性解析
        raise ValueError(
            "files 必须是文件引用序列（FileDelivery 或 {file_key, file_name}）"
        )
    out: list[FileDelivery] = []
    seen: set[str] = set()
    for item in files:
        delivery = item if isinstance(item, FileDelivery) else FileDelivery.model_validate(item)
        if delivery.file_key in seen:
            continue
        seen.add(delivery.file_key)
        out.append(delivery)
        if len(out) > MAX_FILES_PER_MESSAGE:
            raise ValueError(f"files 超过单条消息上限 {MAX_FILES_PER_MESSAGE} 个")
    return out


def content_or_files(
    content: str | None,
    files: Iterable[FileDelivery | Mapping[str, Any]] | None,
) -> tuple[str | None, list[FileDelivery]]:
    """正文与交付文件 → (content, 归一后的文件)，各发送口共用的一条口径。

    纯文件消息（正文空白且有文件）content 返回 None——请求体不带该键，emoo
    展示侧用文件名兜底，不拿别的文字拼正文；其余情况原样返回正文（None 归
    空串）。「正文与文件都空」emoo 同样拒收，由调用方决定 raise 还是跳过。
    files 的形状 / 去重 / 上限在这里校验（normalize_files）。
    """
    refs = normalize_files(files)
    text = content or ""
    if refs and not text.strip():
        return None, refs
    return text, refs
