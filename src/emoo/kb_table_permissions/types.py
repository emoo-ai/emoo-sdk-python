"""emoo 表权限管理相关 DTO（见 specs）。"""

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field

__all__ = [
    "ColumnPermission",
    "DataRange",
    "AudienceType",
    "Audience",
    "ConditionItem",
    "PermissionStrategy",
    "PermissionStrategyInput",
]


class ColumnPermission(str, Enum):
    """列访问级别。"""

    VISIBLE = "visible"
    EDITABLE = "editable"
    HIDDEN = "hidden"


class DataRange(str, Enum):
    """行可见范围。"""

    ALL = "all"
    SPECIFIED = "specified"


class AudienceType(str, Enum):
    """策略受众类型。"""

    ALL = "all"
    SPECIFIED = "specified"


class Audience(BaseModel):
    """策略受众：所有成员 或 指定用户/组。

    swagger 是 oneOf(all, specified)，但字段集相同、值不同：
    - all：user_open_ids/group_ids 不使用
    - specified：user_open_ids/group_ids 至少有一个非空（后端校验）

    用单一模型按 swagger 字面接收，调用方按 type 决定要不要填后两个字段。
    """

    type: AudienceType
    user_open_ids: list[str] | None = None
    group_ids: list[int] | None = None


class ConditionItem(BaseModel):
    """行级过滤条件（与 emoo base 前端权限弹窗的条件构造器一致）。

    `value` 类型随 `op` 与字段类型变化（单值字符串/数值、或数组用于 in 操作）。
    字段类型对应的合法 op 由后端校验；客户端原样传递 op/value，不展开动态引用。

    user/group 的 contains/not_contains 按完整 ID 判断成员包含，不是子串匹配：
    - ConditionItem(field="fld_owners", op="contains", value="$current_user")
    - ConditionItem(field="fld_groups", op="not_contains", value="$current_groups")
    单个 ID 也可作为 value；$current_groups 命中任一角色即为包含，全部未命中
    才是不包含。空字段不包含任何成员；缺少当前用户上下文时动态引用条件不匹配。
    eq/neq/in/not_in 不变：多值字段 eq 是精确单值，in 是子集，不能自动换成 contains。
    """

    field: str
    op: str
    value: str | float | list[str]


class PermissionStrategy(BaseModel):
    """完整权限策略（list/create/update 返回值）。

    `role_key` 由后端自动生成（格式 strategy_<8位>）。
    """

    role_key: str
    description: str
    audience: Audience
    data_range: DataRange
    column_permissions: dict[str, ColumnPermission]
    conditions: list[ConditionItem] = Field(default_factory=list)
    allow_create: bool = False
    allow_delete: bool = False
    allow_schema_update: bool = False
    allow_schema_delete: bool = False


class PermissionStrategyInput(BaseModel):
    """创建/更新策略请求体（不含 role_key）。

    整覆盖语义：update 时未传字段会被后端置为默认值，所以序列化时用
    `exclude_unset=True`，只发 caller 显式传的字段。
    """

    description: str
    audience: Audience
    data_range: DataRange
    column_permissions: dict[str, ColumnPermission]
    conditions: list[ConditionItem] | None = None
    allow_create: bool = False
    allow_delete: bool = False
    allow_schema_update: bool = False
    allow_schema_delete: bool = False
