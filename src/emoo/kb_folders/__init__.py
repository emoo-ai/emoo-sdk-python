"""emoo 知识库 folder 管理（见 specs）。

re-export DTO 和 API class，caller 用 `from emoo.kb_folders import ...`；
根 client 挂在 `Emoo.kb_folders` 属性下。
"""

from .client import FoldersAPI
from .types import FolderItem, FolderInfo, FolderItemType

__all__ = ["FoldersAPI", "FolderInfo", "FolderItem", "FolderItemType"]
