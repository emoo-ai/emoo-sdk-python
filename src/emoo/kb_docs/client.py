"""emoo 知识库文件 API（见 specs）。

把一个**已上传**的文件（`kb_files` 的 upload-credentials → confirm 链路拿到
的 `file_key`）登记为知识库文档，出现在知识库应用的 folder 里、可被用户浏览；
配套软删除与读/设权限。

- 登记的扩展名白名单：pdf/docx/doc/pptx/xlsx/xls/csv/txt/md/markdown/html/
  htm/json/xml/jpg/jpeg/png/gif/bmp（`file_name` 的扩展名决定校验）
- 门禁：建档 / 删除只要工作区成员；权限读/写限 workspace 超管
  （非超管 → 4042 permission_denied）
"""

from typing import Any

from .._base import segment
from .types import DocPermissionAudience, DocPermissionSetting, KbFileDoc

__all__ = ["DocsAPI"]


class DocsAPI:
    """`/open-api/v1/data/kb-file*` 相关端点（登记 / 删除 / 读设权限）。"""

    def __init__(self, request_fn) -> None:
        # `request_fn` 是 Emoo._request 的 bound method — 共享底层 httpx + token + Emoo-User-Id 注入。
        self._request = request_fn

    async def register(
        self,
        *,
        file_key: str,
        file_name: str,
        file_size: int,
        mime_type: str | None = None,
        folder_id: int | None = None,
        title: str | None = None,
    ) -> KbFileDoc:
        """POST /data/kb-file — 把已上传文件登记为知识库文档。

        `file_key` 必须已 confirm（未确认上传 → 4041）。`file_name` 的扩展名
        决定白名单校验（不在白名单 → 4015，data 带 `ext`）；图片单文件
        >20MB → 4035。`folder_id` None/不传 = 根目录（folder 必须属于当前
        应用，否则 4012）。`title` 缺省 = file_name。
        """
        body: dict[str, Any] = {
            "file_key": file_key,
            "file_name": file_name,
            "file_size": file_size,
        }
        if mime_type is not None:
            body["mime_type"] = mime_type
        if folder_id is not None:
            body["folder_id"] = folder_id
        if title is not None:
            body["title"] = title
        raw = await self._request("POST", "/open-api/v1/data/kb-file", json=body)
        return KbFileDoc.model_validate(raw)

    async def register_batch(self, items: list[dict], *, folder_id: int | None = None) -> dict:
        """批量登记已确认上传的文件，检查返回的逐项结果。"""
        return await self._request("POST", "/open-api/v1/data/kb-file/batch",
                                   json={"items": items, "folder_id": folder_id})

    async def delete(self, *, doc_key: str) -> bool:
        """DELETE /data/kb-file — 软删除知识库文件。

        `doc_key` 不存在或不属于当前应用 → 4012。返回 data.deleted（恒 True）。
        """
        raw = await self._request(
            "DELETE", "/open-api/v1/data/kb-file", json={"doc_key": doc_key}
        )
        # raw 形如 {"deleted": true}
        if not isinstance(raw, dict) or "deleted" not in raw:
            raise KeyError(
                f"unexpected delete kb-file response shape: {raw!r}"
            )
        return bool(raw["deleted"])

    async def get_permission(self, *, doc_key: str) -> DocPermissionSetting:
        """GET /data/kb-file/{doc_key}/permission — 读访问范围（谁可见/谁可删）。

        限 workspace 超管（非超管 → 4042）。
        """
        raw = await self._request(
            "GET", f"/open-api/v1/data/kb-file/{segment(doc_key)}/permission"
        )
        return DocPermissionSetting.model_validate(raw)

    async def set_permission(
        self,
        *,
        doc_key: str,
        visible: DocPermissionAudience | dict[str, Any],
        deletable: DocPermissionAudience | dict[str, Any],
    ) -> None:
        """PUT /data/kb-file/{doc_key}/permission — 整体覆盖访问范围。

        限 workspace 超管。`type=specified` 时 user_open_ids / group_ids 至少
        一个非空（均空 → 4015）；user_open_ids 含工作区内不存在的 open_id →
        4210（data.invalid_open_ids 列出无效项）。
        """
        body = {
            "visible": _audience_body(visible),
            "deletable": _audience_body(deletable),
        }
        await self._request(
            "PUT",
            f"/open-api/v1/data/kb-file/{segment(doc_key)}/permission",
            json=body,
        )


def _audience_body(
    audience: DocPermissionAudience | dict[str, Any],
) -> dict[str, Any]:
    if isinstance(audience, DocPermissionAudience):
        # mode="json"：enum 落值、datetime 落字符串；exclude_unset 让
        # `type=none` 时不带空列表字段
        return audience.model_dump(mode="json", exclude_unset=True)
    return audience
