"""emoo 个人快捷方式（见 specs）。

re-export DTO 和 API class；`ShortcutsAPI` 挂在 `Emoo.shortcuts`。
"""

from .client import ShortcutsAPI
from .types import Shortcut

__all__ = ["ShortcutsAPI", "Shortcut"]
