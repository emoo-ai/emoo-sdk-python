"""emoo 个人快捷方式 DTO（见 specs）。

单一实体 `Shortcut`（个人主页快捷方式）。特殊语义：

- **私人数据**：所有接口只操作当前认证用户本人的快捷方式，
  不接受任何 user 标识入参（`Emoo-User-Id` header 照常注入决定"本人"是谁）。
- 上限 10 个（超过返 4113 data_limit_exceeded），与前端个人主页完全等价。
- `url` 仅约束长度（≤500），**不校验 URL 格式**——自定义协议
  （`feishu://docs/home` 等）合法，DTO 不加任何格式约束。
"""

from pydantic import BaseModel

__all__ = ["Shortcut"]


class Shortcut(BaseModel):
    id: int
    title: str
    url: str
    order: int
    icon_url: str = ""
    auto_icon_url: str = ""
