"""emoo 应用与文档组（见 specs）。

re-export API class 与 DTO；`AppsAPI` 挂在 `Emoo.apps`。
"""

from .client import AppsAPI
from .types import DocGroupInfo, DocGroupListResult, WsAppInfo

__all__ = [
    "AppsAPI",
    "WsAppInfo",
    "DocGroupInfo",
    "DocGroupListResult",
]
