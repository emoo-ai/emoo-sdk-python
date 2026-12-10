"""跨接口的常用操作。"""

import asyncio
import mimetypes
from datetime import datetime
from pathlib import Path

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
                   due_at: datetime | None = None) -> PushResult:
        for name, value in (("to", to), ("title", title), ("key", key)):
            require_nonempty(value, field=name, fn="todos.send")
        return await self._messages.push_normal(
            emoo_user_id=to, content=title + ("\n\n" + content if content else ""),
            from_title=source, detail_link=link, thread_key=key, due_at=due_at,
        )

    async def resolve(self, key: str) -> dict:
        """核销本工作区同 key 的全部收件人，检查 updated_count。"""
        require_nonempty(key, field="key", fn="todos.resolve")
        result = await self._request("POST", "/open-api/v1/message/status",
                                     json={"thread_keys": [key], "status": "resolved"})
        return result["results"][0]

    async def status(self, key: str) -> list[dict]:
        require_nonempty(key, field="key", fn="todos.status")
        result = await self._request("POST", "/open-api/v1/message/status/query",
                                     json={"thread_keys": [key]})
        return result["results"][0]["items"]

    async def delete(self, key: str, *, to: str):
        return await self._messages.delete(thread_key=key, emoo_user_id=to)
