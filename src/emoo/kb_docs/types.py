"""emoo 知识库文件相关 DTO（见 specs）。

知识库文件 = 把已上传的文件（`file_key`）登记成的知识库文档（`doc_key`），
区别于 `kb_files`（对象存储层的文件管理）。
"""

from datetime import datetime
from enum import Enum

from pydantic import BaseModel

__all__ = [
    "KbFileExtra",
    "KbFileDoc",
    "AudienceType",
    "DocPermissionAudience",
    "DocPermissionSetting",
]


class KbFileExtra(BaseModel):
    """服务端返回的文件元信息。旧文档缺少的字段为 None，零字节文件保留 0。"""

    file_name: str | None = None
    file_size: int | None = None
    mime_type: str | None = None


class KbFileDoc(BaseModel):
    """知识库文件文档（`doc_key` 是删除 / 权限接口的定位标识）。"""

    id: int
    doc_key: str
    ws_app_id: int
    title: str
    summary: str | None = None
    file_key: str
    extra: KbFileExtra | None = None
    scope: str
    # swagger required 字段（folder_id required 且可空、created_at required）：
    # 不带默认值，emoo 漏发即 ValidationError——strict 契约检测的姿态
    folder_id: int | None
    folder_order: int | None = None
    created_at: datetime
    updated_at: datetime | None = None
    deleted_at: datetime | None = None


class AudienceType(str, Enum):
    """权限受众三态：all=workspace 全员；none=不授权（仅超管与创建者仍可访问）；specified=指定用户/组。"""

    ALL = "all"
    NONE = "none"
    SPECIFIED = "specified"


class DocPermissionAudience(BaseModel):
    """单维权限受众（visible / deletable 同构）。"""

    type: AudienceType
    # 仅 type=specified 时使用；specified 时与 user_open_ids 至少一个非空
    user_open_ids: list[str] = []
    group_ids: list[int] = []


class DocPermissionSetting(BaseModel):
    """文件权限配置：可见 / 可删除（设置接口是整体覆盖语义）。"""

    visible: DocPermissionAudience
    deletable: DocPermissionAudience
