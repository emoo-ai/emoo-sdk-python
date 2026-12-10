"""emoo 工作区相关 DTO（见 specs）。"""

from pydantic import BaseModel

__all__ = ["WorkspaceInfo"]


class WorkspaceInfo(BaseModel):
    """工作区信息（品牌展示字段，外皮顶栏与整体配色数据源）。

    `logo_url` 为签名 URL（有过期）；`logo_url_large` 未设置为 null；
    `primary_color` 为 #RRGGBB。
    """

    workspace_id: int
    company_name: str
    logo_url: str | None = None
    logo_url_large: str | None = None
    primary_color: str
