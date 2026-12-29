"""emoo 文件管理 API（见 specs）。

emoo 文件走**客户端直传对象存储**模式：

1. `upload_credentials` 拿凭证 + `file_key` + 统一 `upload` 指令
2. `upload_to_storage` 把文件二进制按 `upload` 指令直传到对象存储（不经过 emoo 后端）
3. `confirm` 通知 emoo 上传完成：emoo 先到对象存储核对真实文件，再创建文件
   元数据，普通附件返回 24h 下载链接。花名册附件的链接通过成员查询获取。
4. 把当前工作区已确认的普通文件键写入数据表记录，花名册专用文件键写入成员的 custom_fields。
5. 普通文件用 `download_url` 刷新链接，花名册附件通过成员查询刷新。
6. `extract_content` 按普通文件的 `file_key` 批量提取文本；可解析的内容取决于格式和平台配置，
   取不到文本且能归因时带 `reason`（无 `reason` 不等于文件本身无文本）

底层 storage provider（MinIO / OSS / S3 / 其他）由 emoo 后端翻译，调用方零感知。

参数校验失败（files 缺失 / 超批量 / file_size 越界 / 超长等）是 **HTTP 400 +
body.code=400 validation_error**，经 `_handle_response` 转成
`EmooError(code=400, status_code=400)`；业务错误仍是 HTTP 200 + body.code。
"""

from typing import Any

import httpx

from .._base import EmooError
from .._http import http_client as new_client
from .types import (
    DownloadUrlResult,
    ExtractContentResult,
    ExtractOutcome,
    ExtractStatus,
    FileConfirmResult,
    FileConfirmSpec,
    FileUploadSpec,
    UploadCredentialsResult,
    UploadInstruction,
    UploadMethod,
)

__all__ = [
    "FilesAPI", "upload_to_storage", "upload_timeout", "storage_client",
    "UPLOAD_CONNECT_TIMEOUT", "UPLOAD_READ_TIMEOUT", "UPLOAD_WRITE_TIMEOUT",
]

UPLOAD_CONNECT_TIMEOUT = 10.0
UPLOAD_READ_TIMEOUT = 120.0
UPLOAD_WRITE_TIMEOUT = 300.0

_MAX_BATCH = 20


def storage_client(*, timeout: float = 30.0) -> httpx.AsyncClient:
    """批量附件传输复用的客户端。发送后移除签名查询串，避免进入 HTTP 日志。"""
    return new_client(timeout=timeout)


def upload_timeout() -> httpx.Timeout:
    """仅用于对象存储直传。写超时限制相邻数据块的等待时间。"""
    return httpx.Timeout(connect=UPLOAD_CONNECT_TIMEOUT, pool=UPLOAD_CONNECT_TIMEOUT,
                         read=UPLOAD_READ_TIMEOUT, write=UPLOAD_WRITE_TIMEOUT)


class FilesAPI:
    """`/open-api/v1/data/files/*` 相关端点（凭证 / 确认 / 下载链接）。"""

    def __init__(self, request_fn) -> None:
        self._request = request_fn

    async def upload_credentials(
        self,
        files: list[FileUploadSpec | dict[str, Any]],
    ) -> list[UploadCredentialsResult]:
        """POST /data/files/upload-credentials — 批量拿上传凭证（1-20 个）。

        每个 file 是 FileUploadSpec 或等价 dict（含 file_name / file_size /
        可选 mime_type、roster_file），dict 原样透传。凭证 1h 过期。返回与请求同序的
        UploadCredentialsResult。
        花名册附件须指定 roster_file=True，且当前成员须有 WS_USER EDIT 权限。

        emoo 约束：file_size 1 字节 - 100 MB、file_name ≤500 字符、mime_type
        ≤100 字符；越界返回 HTTP 400 validation_error（超 100 MB 也可能以
        HTTP 200 + 4035 file_too_large 返回）。
        """
        body_files = _normalize_batch(
            files, fn="upload_credentials", item_model=FileUploadSpec
        )
        raw = await self._request(
            "POST",
            "/open-api/v1/data/files/upload-credentials",
            json={"files": body_files},
        )
        creds = [UploadCredentialsResult.model_validate(item) for item in raw]
        keys = {cred.file_key for cred in creds}
        if len(creds) != len(files) or len(keys) != len(files) or not all(keys):
            raise EmooError("invalid_response", "上传凭证缺失或重复，请检查文件服务", 502)
        # 旧部署可能忽略 roster_file，阻止将花名册附件直传到普通文件区。
        if any(
            item.get("roster_file") and not cred.file_key.startswith("roster_files/")
            for item, cred in zip(body_files, creds)
        ):
            raise EmooError("invalid_response", "未取得花名册专用上传凭证，请检查平台版本", 502)
        return creds

    async def confirm(
        self,
        files: list[FileConfirmSpec | dict[str, Any]],
    ) -> list[FileConfirmResult]:
        """POST /data/files/confirm — 通知 emoo 直传完成（1-20 个）。

        emoo 先到对象存储核对真实文件（只读元信息），通过后创建文件元数据
        记录。普通文件返回 24h 下载链接，花名册附件的 url 为 None。
        任一文件在存储里不存在或为空对象
        → 4041 file_not_found，真实大小超过 100 MB → 4035 file_too_large：
        两者都在 `EmooError.data["file_keys"]` 带出有问题的 key，**整批拒收、
        不登记任何文件**（已发 file_key 作废，修正后整批重传）。登记的文件
        大小以存储里的真实值为准。同一 file_key 重复 confirm → 4034
        file_already_exists。
        """
        body_files = _normalize_batch(
            files, fn="confirm", item_model=FileConfirmSpec
        )
        raw = await self._request(
            "POST",
            "/open-api/v1/data/files/confirm",
            json={"files": body_files},
        )
        results = [FileConfirmResult.model_validate(item) for item in raw]
        keys = [item["file_key"] for item in body_files]
        by_key = {item.file_key: item for item in results}
        if len(results) != len(keys) or len(by_key) != len(keys) or by_key.keys() != set(keys):
            raise EmooError("invalid_response", "文件确认结果与上传凭证不匹配", 502)
        return [by_key[key] for key in keys]

    async def download_url(self, file_key: str) -> str:
        """GET /data/files/download-url — 拿 24h 有效下载链接。

        confirm 返回的链接、同工作区聊天或审批附件的链接过期时，可直接传原
        file_key 续签，无需转存。文件不存在或不属于当前工作区时按不存在处理。
        文件属于知识库文档、而当前用户看不到那份文档时返回 4042。历史版本的
        文件只给有编辑权的用户，回收站里的只给工作区管理员。
        花名册附件应通过指定 field_keys 的成员查询刷新链接。
        获取链接不会自动下载文件，也不会覆盖首次审批回调的审计值。
        """
        if not file_key:
            raise ValueError("download_url: file_key is required")
        raw = await self._request(
            "GET",
            "/open-api/v1/data/files/download-url",
            params={"file_key": file_key},
        )
        return DownloadUrlResult.model_validate(raw).url

    async def extract_content(
        self, file_keys: list[str], *, timeout: float | None = None
    ) -> list[ExtractOutcome]:
        """POST /data/files/extract-content — 批量解析文件内容为纯文本（1-20 个）。

        emoo 部署 2026-11-25 附件协议后，同工作区的聊天附件（含历史消息）和
        审批附件都可传原 key，不必转存。同步解析，按请求同序返回 ExtractOutcome：

        - `ok`：取得文本。
        - `empty`：响应中有该 key 但无文本。emoo 对可明确归因的情况带 `reason`
          （ExtractReason：类型不支持 / 图片未解析 / 超过 50MB / 下载或解析
          异常）；`reason` 为 None 只说明 emoo 没给出原因——文件没有文本层与
          无法归因的解析失败都落在这里，不能据此断言文件本身无文本。
        - `missing`：响应中没有该 key，例如文件不在本工作区，文件属于当前用户
          看不到的知识库文档，或旧版 emoo 尚不支持该附件。

        图片与 PDF 的识别取决于平台是否启用 MinerU，SaaS 和自部署相同。启用后
        解析为 markdown（非空结果缓存 24h），同步等待最长约 10 分钟，会超过客户端
        默认超时（30s），可传 timeout=900 单独延长本次请求的等待秒数。未启用或解析失败时只读
        文字层，纯扫描 PDF 可能返回空文本且不带 `reason`，图片带
        `reason=image_parse_skipped`。
        """
        if not 1 <= len(file_keys) <= _MAX_BATCH:
            raise ValueError(
                f"extract_content: file_keys must have "
                f"1-{_MAX_BATCH} items, got {len(file_keys)}"
            )
        raw = await self._request(
            "POST",
            "/open-api/v1/data/files/extract-content",
            json={"file_keys": file_keys},
            **({"timeout": timeout} if timeout is not None else {}),
        )
        results = [ExtractContentResult.model_validate(item) for item in raw]
        by_key = {r.file_key: r for r in results}
        outcomes: list[ExtractOutcome] = []
        for key in file_keys:
            found = by_key.get(key)
            if found is None:
                outcomes.append(
                    ExtractOutcome(file_key=key, status=ExtractStatus.MISSING)
                )
            else:
                outcomes.append(
                    ExtractOutcome(
                        file_key=key,
                        content=found.content,
                        status=(
                            ExtractStatus.OK
                            if found.content
                            else ExtractStatus.EMPTY
                        ),
                        reason=found.reason,
                    )
                )
        return outcomes


def _normalize_batch(
    files: list[Any], *, fn: str, item_model: type
) -> list[dict[str, Any]]:
    if not 1 <= len(files) <= _MAX_BATCH:
        raise ValueError(
            f"{fn}: files must have 1-{_MAX_BATCH} items, got {len(files)}"
        )
    return [
        f.model_dump(exclude_unset=True) if isinstance(f, item_model) else f
        for f in files
    ]


async def upload_to_storage(
    data: bytes,
    upload: UploadInstruction,
    *,
    http_client: httpx.AsyncClient | None = None,
) -> None:
    """按统一上传指令把文件二进制直传到对象存储（不经过 emoo 后端）。

    根据 `upload.method` 分支：
    - `PUT`：直接 PUT 二进制到 `upload.url`，附加 `upload.headers`
    - `POST`：multipart 表单，`upload.form_fields` 在前 + 文件字段
      （`upload.file_field` 或 `file`）在后

    对象存储通常同内网/同 docker network 直连，所以默认 `trust_env=False`，
    与 `Emoo` 根 client 一致。`http_client` 不传时创建临时 client；高频调用
    建议复用 caller 自己的 client。
    """
    headers = dict(upload.headers or {})
    owns_client = http_client is None
    client = http_client or storage_client()
    try:
        if upload.method == UploadMethod.PUT:
            resp = await client.put(upload.url, content=data, headers=headers, timeout=upload_timeout())
        elif upload.method == UploadMethod.POST:
            file_field = upload.file_field or "file"
            resp = await client.post(
                upload.url,
                data=dict(upload.form_fields or {}),
                files={file_field: data},
                headers=headers,
                timeout=upload_timeout(),
            )
        else:
            raise ValueError(
                f"upload_to_storage: unsupported method {upload.method!r}"
            )
        resp.raise_for_status()
    finally:
        if owns_client:
            await client.aclose()
