from typing import Literal

from pydantic import BaseModel

OpenMode = Literal["main", "side", "new_window"]
IconColor = Literal[
    "default", "slate", "mist", "indigo", "purple", "blue",
    "teal", "green", "amber", "orange", "coral", "rose",
]


class AppNavigation(BaseModel):
    """工作区的应用入口及其可见范围。"""

    id: int
    title: str
    url: str
    group_name: str
    icon: str
    icon_color: IconColor | None = None  # 旧平台未返回时保持 None，不能视为已恢复默认色。
    open_mode: OpenMode
    is_active: bool
    visible_to_all: bool
    user_open_ids: list[str]
    ws_group_ids: list[int]
