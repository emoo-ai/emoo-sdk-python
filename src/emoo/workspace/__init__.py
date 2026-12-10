"""emoo 工作区（见 specs）。

re-export DTO 和 API class，caller 用 `from emoo.workspace import ...`；
根 client 挂在 `Emoo.workspace` 属性下。
"""

from .client import WorkspaceAPI
from .types import WorkspaceInfo

__all__ = ["WorkspaceAPI", "WorkspaceInfo"]
