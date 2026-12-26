"""emoo 知识库文件 API（见 specs）。

把一个**已上传**的文件（`kb_files` 的 upload-credentials → confirm 链路拿到
的 `file_key`）登记为知识库文档，出现在知识库应用的 folder 里、可被用户浏览；
配套换源文件、改名/移动、软删除与读/设权限。

建档与替换源文件都需要已确认上传的 file_key。服务端按上传记录校验
文件格式与大小。改名、移动与替换需要用户身份，具体权限由服务端检查。
"""

from typing import Any

from .._base import UNSET, segment
from .types import DocPermissionAudience, DocPermissionSetting, KbFileDoc

__all__ = ["DocsAPI"]


class DocsAPI:
    """知识库文件的登记、替换、改名、移动、删除与权限管理。"""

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

        `file_key` 必须已 confirm（未确认上传 → 4041）。文件格式不支持时
        返回 4015，超过知识库建档上限时返回 4035。`file_key` 已被别的知识库
        文档使用、而当前用户看不到那份文档时返回 4042。
        `folder_id` None/不传 = 根目录（folder 必须属于当前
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
        """批量登记已确认上传的文件，检查返回的逐项结果。

        `file_key` 已被别的知识库文档使用、而当前用户看不到那份文档时，该项
        以 4042 计入 `failed`，其余项照常登记。
        """
        return await self._request("POST", "/open-api/v1/data/kb-file/batch",
                                   json={"items": items, "folder_id": folder_id})

    async def replace_file(
        self,
        *,
        doc_key: str,
        file_key: str,
        file_name: str,
        file_size: int,
        mime_type: str | None = None,
    ) -> KbFileDoc:
        """替换已建档文档的源文件，保留 doc_key、目录、权限和创建者。

        传入已确认上传的 file_key、原始文件名和字节数。换成新文件后
        服务端重新解析正文。展示名与原文件名相同时，展示名跟随新文件名。
        重复提交当前 file_key 通常返回原文档，保留已有元数据。
        如果解析已终态失败，重提会重新触发解析。

        需要上传者本人或有编辑权的用户。文件未确认上传时返回 4041，
        文档不存在或不属于当前应用时返回 4012，无权编辑时返回 4042。
        新 file_key 已被别的知识库文档使用、而当前用户看不到那份文档时也返回
        4042。这份文档自己的历史版本，有编辑权的用户可以换回。
        """
        body: dict[str, Any] = {
            "file_key": file_key,
            "file_name": file_name,
            "file_size": file_size,
        }
        if mime_type is not None:
            body["mime_type"] = mime_type
        raw = await self._request(
            "PUT", f"/open-api/v1/data/kb-file/{segment(doc_key)}/file", json=body
        )
        return KbFileDoc.model_validate(raw)

    async def update(
        self,
        *,
        doc_key: str,
        title: str | None = None,
        folder_id: int | None = UNSET,
    ) -> KbFileDoc:
        """改展示名或移动文档，保留 doc_key。未传任何变更时本地抛出 ValueError。

        仅改名时省略 folder_id。传 None 移到根目录，传正整数移到对应目录。
        传入当前目录不会改变排序，仍会校验文档的移动权限。实际移动时
        还需在目标位置有新建权限。权限不足时返回 4042。
        文档不存在时返回 4012。目标目录无效时，权限校验可能返回 4205，
        写入时复查可能返回 4012。
        """
        if title is None and folder_id is UNSET:
            raise ValueError(
                "DocsAPI.update requires at least one of title / folder_id"
            )
        body: dict[str, Any] = {}
        if title is not None:
            body["title"] = title
        if folder_id is not UNSET:
            body["folder_id"] = folder_id
        raw = await self._request(
            "PUT", f"/open-api/v1/data/kb-file/{segment(doc_key)}", json=body
        )
        return KbFileDoc.model_validate(raw)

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
