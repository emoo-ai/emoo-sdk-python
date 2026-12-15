"""运行 python search_demo.py [关键词]，离线体验 EMOO 搜索。"""

import argparse
import asyncio
import json
from unittest.mock import patch

import httpx
from emoo import Emoo, EmooError


DOCUMENTS = [
    {"id": 1, "title": "出差规定", "content": "订票前请提交出差申请，注明目的地和行程。"},
    {"id": 2, "title": "公司报销制度", "content": "出差结束后在财务系统提交差旅报销单，附交通和住宿发票。"},
    {"id": 3, "title": "年假申请指南", "content": "在员工服务台选择「请假 → 年假」，填写起止日期和交接人，提交给直属主管审批。"},
]


def local_search(request: httpx.Request, **kwargs) -> httpx.Response:
    """用 SDK 真正发出的查询词匹配虚构文档。"""
    keyword = json.loads(request.content)["keyword"].strip()
    # 演示文档均为中文，给市场英文示例提供等价检索词。
    aliases = {"travel policy": "出差", "reimbursement": "报销", "leave policy": "年假"}
    keyword = aliases.get(keyword.casefold(), keyword)
    hits = [
        doc for doc in DOCUMENTS
        if keyword and (keyword in doc["title"] or keyword in doc["content"])
    ]
    data = {
        "total": len(hits), "current_page": 1, "page_size": 5,
        "total_pages": int(bool(hits)), "results": hits,
    }
    return httpx.Response(200, json={"code": 200, "data": data}, request=request)


async def search(api: Emoo, keyword: str) -> str:
    try:
        page = await api.search.search(keyword=keyword, page_size=5)
    except EmooError as exc:
        if (exc.status_code, exc.code) == (403, 403):
            return "没有搜索权限。请联系管理员核对工作区角色。"
        if (exc.status_code, exc.code) == (401, 4084):
            return "身份无效。请检查当前登录用户与工作区成员的对应关系。"
        return f"搜索失败。请核对错误信息（HTTP {exc.status_code}，业务码 {exc.code}）。"

    if not page.results:
        return f"没搜到「{keyword}」的可见结果。可以换个词试试。"
    lines = [f"搜到「{keyword}」相关的 {page.total} 份文档。"]
    lines.extend(f"  《{doc.title}》{doc.content}" for doc in page.results)
    return "\n".join(lines)


async def demo(keyword: str):
    print("EMOO 离线搜索体验 · 以下资料均为虚构，未连接公司系统。")
    # 只在本次独立演示中替换 HTTP 发送，保留 SDK 的请求构造与响应解析。
    with patch.object(httpx.AsyncClient, "send", side_effect=local_search) as send:
        async with Emoo("https://example.invalid", api_key="emoo_demo") as api:
            print(await search(api, keyword))
            print("\n以下模拟不同情况，供你对比提示")
            print(await search(api, "月球差旅"))
            send.side_effect = None
            for status, code in [(403, 403), (401, 4084), (200, 4081)]:
                send.return_value = httpx.Response(status, json={"code": code})
                print(await search(api, keyword))
            print("\n演示完成。换个词试试，如「报销」「年假」或「住宿」。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("keyword", nargs="?", default="出差", help="试试出差、报销、住宿或年假")
    asyncio.run(demo(parser.parse_args().keyword))
