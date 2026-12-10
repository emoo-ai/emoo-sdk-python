"""emoo 文件管理（见 specs）。

re-export DTO、API class 与直传 helper；`FilesAPI` 挂在 `Emoo.kb_files`。
"""

from .client import FilesAPI, storage_client, upload_to_storage
from .types import (
    DownloadUrlResult,
    ExtractContentResult,
    ExtractOutcome,
    ExtractReason,
    ExtractStatus,
    FileConfirmResult,
    FileConfirmSpec,
    FileUploadSpec,
    UploadCredentialsResult,
    UploadInstruction,
    UploadMethod,
)

__all__ = [
    "FilesAPI",
    "storage_client",
    "upload_to_storage",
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
