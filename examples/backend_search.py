"""可信后端只读搜索。直接运行只用模拟数据，无需企业凭证。

实际服务按部署和工作区分别管理 OAuth 客户端和账号映射。启动时用
Emoo.from_env() 创建根客户端，关闭时 await api.close()。每个请求由
认证中间件提供已验证的会话，调用 await search.count(session, keyword)。
"""

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass
from unittest.mock import patch

import httpx

from emoo import Emoo


@dataclass(frozen=True)
class VerifiedSession:
    # 来自后端已经验证的登录会话，不能用请求体或模型输出构造。
    subject: str


class WorkspaceSearch:
    def __init__(self, api: Emoo, members: Mapping[str, str]):
        self.api = api
        self.members = members  # 服务端维护的账号到本工作区 open_id 的映射

    async def count(self, session: VerifiedSession, keyword: str) -> int:
        open_id = self.members.get(session.subject)
        if not open_id:
            raise PermissionError("当前账号没有工作区成员映射")
        user = self.api.as_user(open_id)
        page = await user.search.search(keyword=keyword, page_size=5)
        return page.total


async def demo():
    # 仅供本地独立演示。真实后端不使用模拟响应或示例会话。
    token = httpx.Response(200, json={"code": 200, "data": {"access_token": "demo"}})
    data = {
        "total": 1, "current_page": 1, "page_size": 5, "total_pages": 1,
        "results": [{"id": 1}],
    }
    result = httpx.Response(200, json={"code": 200, "data": data})
    with patch.object(httpx.AsyncClient, "send", side_effect=[token, result]):
        async with Emoo("https://example.invalid", "demo-id", "demo-secret") as api:
            search = WorkspaceSearch(api, {"account-a": "member-a"})
            total = await search.count(VerifiedSession("account-a"), "手册")
            print(f"后端模拟命中 {total} 条")


if __name__ == "__main__":
    asyncio.run(demo())
