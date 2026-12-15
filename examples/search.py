"""真实只读搜索。获授权后由运行环境注入 EMOO_BASE_URL 和固定用户 EMOO_API_KEY。"""

import asyncio
import sys

from emoo import Emoo


async def main(keyword: str):
    async with Emoo.from_env() as api:
        result = await api.search.search(keyword=keyword, page_size=5)
        print(result.total)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("用法 python examples/search.py 搜索词")
    asyncio.run(main(sys.argv[1]))
