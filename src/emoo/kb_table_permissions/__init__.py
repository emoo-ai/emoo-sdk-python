"""emoo 表权限管理（见 specs）。

re-export DTO 和 API class；`TablePermissionsAPI` 挂在 `Emoo.kb_table_permissions`。
"""

from .client import TablePermissionsAPI
from .types import (
    Audience,
    AudienceType,
    ColumnPermission,
    ConditionItem,
    DataRange,
    PermissionStrategy,
    PermissionStrategyInput,
)

__all__ = [
    "TablePermissionsAPI",
    "ColumnPermission",
    "DataRange",
    "AudienceType",
    "Audience",
    "ConditionItem",
    "PermissionStrategy",
    "PermissionStrategyInput",
]
