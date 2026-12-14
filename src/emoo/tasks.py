"""跨接口的常用操作。"""

import asyncio
import mimetypes
from datetime import datetime
from pathlib import Path
from typing import Literal

from ._base import require_nonempty
from .kb_docs import DocsAPI, KbFileDoc
from .kb_files import FilesAPI, upload_to_storage
from .messages import MessagesAPI, PushResult


class Knowledge:
    def __init__(self, files: FilesAPI, docs: DocsAPI):
        self._files = files
        self._docs = docs

    async def upload(self, file: str | Path, *, folder_id: int | None = None,
                     title: str | None = None) -> KbFileDoc:
        """读取一个本地文件，直传、确认并登记。文件需能放入内存。"""
        path = Path(file)
        data = await asyncio.to_thread(path.read_bytes)
        info = dict(file_name=path.name, file_size=len(data),
                    mime_type=mimetypes.guess_type(path.name)[0] or "application/octet-stream")
        cred, = await self._files.upload_credentials([info])
        await upload_to_storage(data, cred.upload)
        confirmed, = await self._files.confirm([dict(file_key=cred.file_key, **info)])
        return await self._docs.register(file_key=confirmed.file_key, folder_id=folder_id,
                                         title=title, **info)


class Todos:
    def __init__(self, messages: MessagesAPI, request):
        self._messages = messages
        self._request = request

    async def send(self, *, to: str, title: str, key: str, content: str = "",
                   link: str | None = None, source: str = "EMOO",
                   due_at: datetime | None = None,
                   due_has_time: bool | None = None) -> PushResult:
        """推送待办。due_at 和 due_has_time 的处理同 messages.push_normal。"""
        for name, value in (("to", to), ("title", title), ("key", key)):
            require_nonempty(value, field=name, fn="todos.send")
        return await self._messages.push_normal(
            emoo_user_id=to, content=title + ("\n\n" + content if content else ""),
            from_title=source, detail_link=link, thread_key=key, due_at=due_at,
            due_has_time=due_has_time,
        )

    @staticmethod
    def _keys(keys: list[str]) -> list[str]:
        if not isinstance(keys, list) or not 1 <= len(keys) <= 100:
            raise ValueError("请提供 1 到 100 个待办业务键")
        for key in keys:
            require_nonempty(key, field="key", fn="todos")
        return keys

    async def update_status(self, thread_keys: list[str], status: Literal["resolved", "reopened"]) -> list[dict]:
        """按业务键批量核销或重开，影响同工作区同键的所有收件人。"""
        if status not in ("resolved", "reopened"):
            raise ValueError("状态必须是 resolved 或 reopened")
        result = await self._request("POST", "/open-api/v1/message/status",
                                     json={"thread_keys": self._keys(thread_keys), "status": status})
        return result["results"]

    async def query_status(self, thread_keys: list[str]) -> list[dict]:
        """批量对账，保留每个业务键和全部收件人的状态。"""
        result = await self._request("POST", "/open-api/v1/message/status/query",
                                     json={"thread_keys": self._keys(thread_keys)})
        return result["results"]

    async def resolve(self, key: str) -> dict:
        """核销本工作区同 key 的全部收件人，检查 updated_count。"""
        return (await self.update_status([key], "resolved"))[0]

    async def reopen(self, key: str) -> dict:
        return (await self.update_status([key], "reopened"))[0]

    async def status(self, key: str) -> list[dict]:
        return (await self.query_status([key]))[0]["items"]

    async def delete(self, key: str, *, to: str):
        return await self._messages.delete(thread_key=key, emoo_user_id=to)
