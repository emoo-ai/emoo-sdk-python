"""使用绑定用户的 EMOO_API_KEY 和 EMOO_BASE_URL，只读查询并打印命中数。"""

import asyncio
import sys

from emoo import Emoo


async def main(keyword: str):
    async with Emoo.from_env() as api:
        result = await api.search(keyword, page_size=5)
        print(result.total)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("用法 python examples/search.py 搜索词")
    asyncio.run(main(sys.argv[1]))
