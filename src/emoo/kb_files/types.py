"""emoo 文件管理相关 DTO（见 specs）。"""

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field

__all__ = [
    "UploadMethod",
    "UploadInstruction",
    "FileUploadSpec",
    "UploadCredentialsResult",
    "FileConfirmSpec",
    "FileConfirmResult",
    "DownloadUrlResult",
    "ExtractContentResult",
    "ExtractReason",
    "ExtractStatus",
    "ExtractOutcome",
]


class UploadMethod(str, Enum):
    """对象存储直传方法（PUT = presigned URL；POST = multipart 表单）。"""

    PUT = "PUT"
    POST = "POST"


class UploadInstruction(BaseModel, hide_input_in_errors=True):
    """统一上传指令（调用方无需关心底层是 MinIO / OSS / S3 / 其他）。

    swagger 是 `oneOf(PUT 形态, POST 形态)`，但两者字段集相同、值不同：
    - PUT：`form_fields={}`、`file_field=null`
    - POST：`form_fields={OSSAccessKeyId/policy/Signature/key/...}`、`file_field="file"`

    用单一模型按 swagger 字面接收，调用方按 `method` 分支处理。
    """

    method: UploadMethod
    url: str = Field(repr=False)
    headers: dict[str, str] = Field(repr=False)
    form_fields: dict[str, str] = Field(repr=False)
    file_field: str | None


class FileUploadSpec(BaseModel):
    """请求上传凭证的单个文件信息（请求 item）。"""

    file_name: str
    file_size: int
    mime_type: str | None = None
    roster_file: bool = False


class UploadCredentialsResult(BaseModel, hide_input_in_errors=True):
    """单个文件的上传凭证结果（响应 item）。"""

    file_key: str
    file_name: str
    file_size: int
    mime_type: str
    upload: UploadInstruction


class FileConfirmSpec(BaseModel):
    """确认上传完成的单个文件信息（请求 item）。"""

    file_key: str
    file_name: str
    file_size: int
    mime_type: str | None = None


class FileConfirmResult(BaseModel, hide_input_in_errors=True):
    """确认上传完成的结果。花名册附件只返回 file_key，url 为 None。"""

    file_key: str
    url: str | None = Field(repr=False)


class DownloadUrlResult(BaseModel, hide_input_in_errors=True):
    """下载链接响应。"""

    url: str = Field(repr=False)


class ExtractContentResult(BaseModel):
    """单个文件的内容解析结果（swagger 原始 item）。

    `content` 为空表示未取得文本；emoo 对可明确归因的情况带 `reason`（已知
    取值见 ExtractReason）。`content` 为空且无 `reason` 只说明 emoo 没给出
    原因，不等于文件本身无文本。`reason` 是普通 str 而非 Enum：emoo 新增取值
    时原样透传，不让整批结果因一个说明字段校验失败。
    """

    file_key: str
    content: str
    reason: str | None = None


class ExtractReason(str, Enum):
    """extract_content 空内容的已知原因（swagger enum）。

    str Enum，可直接与 `outcome.reason` 比较；枚举外的新取值原样透传为 str。
    """

    UNSUPPORTED_FILE_TYPE = "unsupported_file_type"  # 不支持的类型（如 .mp4 / .zip）
    IMAGE_PARSE_SKIPPED = "image_parse_skipped"  # 图片跳过解析或未取得文字
    FILE_TOO_LARGE = "file_too_large"  # 超过 50MB 解析上限
    EXTRACT_FAILED = "extract_failed"  # 下载或解析异常


class ExtractStatus(str, Enum):
    """extract_content 对账三态（wrapper 层语义，非 swagger 字段）。"""

    OK = "ok"  # 解析出文本
    EMPTY = "empty"  # 返回了该 key，但没有文本；原因见 reason（None = emoo 未给出原因）
    MISSING = "missing"  # 响应中没有该 key，不代表一定跨工作区


class ExtractOutcome(BaseModel):
    """extract_content 按**请求** file_key 对账后的结果（与请求同序）。

    比 swagger 原始 item 多了对账：请求了但 API 静默丢弃的 key 以
    `status=missing` 补齐，caller 不用自己 diff。`reason` 按 swagger 只在
    `status=empty` 时出现；为 None 只说明 emoo 没给出原因，不能据此断言文件
    本身无文本。
    """

    file_key: str
    content: str = ""
    status: ExtractStatus
    reason: str | None = None
