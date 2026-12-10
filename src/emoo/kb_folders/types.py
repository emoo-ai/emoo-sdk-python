"""folder（emoo 知识库 folder）相关 DTO。

created_by / updated_by 在 emoo 当前契约中为整数或 null。解析时也兼容
open_id 投影对象 ``{"id": "<open_id>", "name": "..."}``。
"""

from datetime import datetime
from enum import Enum

from pydantic import BaseModel, StrictInt

__all__ = ["FolderInfo", "FolderItem", "FolderItemType", "FolderActor"]


class FolderItemType(str, Enum):
    FOLDER = "folder"
    TABLE = "table"
    DOCUMENT = "document"


class FolderActor(BaseModel):
    """folder 创建/更新人的 open_id 投影。"""

    id: str
    name: str | None = None


class FolderInfo(BaseModel):
    id: int
    ws_app_id: int
    workspace_id: int | None = None
    name: str
    parent_id: int | None = None
    created_by: StrictInt | FolderActor | None = None
    created_at: datetime | None = None
    updated_by: StrictInt | FolderActor | None = None
    updated_at: datetime | None = None
    # 仅 list_folders 返回；create/update/delete 不返
    table_count: int | None = None
    order: int | None = None


class FolderItem(BaseModel):
    """folder 直接 children 列表项（folder/table/document 混合）。

    swagger 明确：下列字段在 OpenAPI items 接口恒为 null，但模型按 swagger
    字面对齐保留——后端如果将来返值不必再改模型：
    - file_key / file_name：document 专用（文件标识 / 文件名）
    - folder_order：table/document 在 folder 内的排序值
    - record_count：table 专用记录数
    - can_delete：当前用户是否有删除权限
    - has_children：folder 专用是否有可见子节点
    """

    type: FolderItemType
    id: int
    name: str
    # folder 专用：父 folder ID
    parent_id: int | None = None
    # table/document 专用：所属 folder ID
    folder_id: int | None = None
    table_key: str | None = None
    doc_key: str | None = None
    # document 专用
    file_key: str | None = None
    file_name: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    # 下列字段 swagger 标注「OpenAPI items 接口恒为 null」
    folder_order: int | None = None
    record_count: int | None = None
    can_delete: bool | None = None
    has_children: bool | None = None
