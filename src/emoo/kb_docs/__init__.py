"""emoo 知识库文件（见 specs）。

re-export DTO 和 API class，caller 用 `from emoo.kb_docs import ...`；
根 client 挂在 `Emoo.kb_docs` 属性下。
"""

from .client import DocsAPI
from .types import (
    AudienceType,
    DocPermissionAudience,
    DocPermissionSetting,
    KbFileDoc,
    KbFileExtra,
)

__all__ = [
    "DocsAPI",
    "KbFileExtra",
    "KbFileDoc",
    "AudienceType",
    "DocPermissionAudience",
    "DocPermissionSetting",
]
