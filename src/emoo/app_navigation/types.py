from typing import Literal

from pydantic import BaseModel

OpenMode = Literal["main", "side", "new_window"]


class AppNavigation(BaseModel):
    """工作区的应用入口及其可见范围。"""

    id: int
    title: str
    url: str
    group_name: str
    icon: str
    open_mode: OpenMode
    is_active: bool
    visible_to_all: bool
    user_open_ids: list[str]
    ws_group_ids: list[int]
