"""通过独立脚本验证 WorkBuddy 演示无需部署配置或网络。"""

import json
import os
import runpy
import socket
import sys
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest

from emoo import Emoo

DEMO = Path(__file__).resolve().parents[1] / "src/emoo/_search_demo.py"


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def blocked(*args, **kwargs):
        pytest.fail("离线演示不能连接网络或读取 EMOO 配置")

    getitem = type(os.environ).__getitem__

    def guarded(self, key):
        if os.fsdecode(key).startswith("EMOO_"):
            blocked()
        return getitem(self, key)

    monkeypatch.setattr(type(os.environ), "__getitem__", guarded)
    monkeypatch.setattr(Emoo, "from_env", blocked)
    monkeypatch.setattr(socket, "getaddrinfo", blocked)
    monkeypatch.setattr(socket.socket, "connect", blocked)


@pytest.mark.parametrize(("args", "expected", "excluded"), [
    ([], "出差规定", "年假申请指南"),
    (["年假"], "年假申请指南", "出差规定"),
    (["住宿"], "公司报销制度", "出差规定"),
    (["报销"], "公司报销制度", "年假申请指南"),
    (["Travel policy"], "出差规定", "年假申请指南"),
    (["reimbursement"], "公司报销制度", "年假申请指南"),
    (["leave policy"], "直属主管审批", "出差规定"),
    (["星际旅行"], "没搜到「星际旅行」", "公司报销制度"),
])
def test_standalone_demo(tmp_path, monkeypatch, capsys, args, expected, excluded):
    script = tmp_path / "search_demo.py"
    script.write_bytes(DEMO.read_bytes())
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", [script.name, *args])
    requests = []
    build_request = httpx.AsyncClient.build_request

    def record(*a, **kw):
        request = build_request(*a, **kw)
        requests.append(request)
        return request

    monkeypatch.setattr(httpx.AsyncClient, "build_request", record)
    original_send = httpx.AsyncClient.send
    runpy.run_path(script.name, run_name="__main__")
    output = capsys.readouterr().out
    assert expected in output and excluded not in output
    assert all(label in output for label in ("可见结果", "没有搜索权限", "身份无效", "搜索失败"))
    assert len(requests) == 5
    assert all(
        r.method == "POST" and str(r.url) == "https://example.invalid/open-api/v1/search"
        for r in requests
    )
    assert json.loads(requests[0].content)["keyword"] == (args or ["出差"])[0]
    assert httpx.AsyncClient.send is original_send
    assert list(tmp_path.iterdir()) == [script]


@pytest.mark.parametrize(("status", "code", "expected"), [
    (403, 403, "没有搜索权限"),
    (401, 4084, "身份无效"),
    (401, 4001, "搜索失败"),
    (200, 4081, "搜索失败"),
    (200, 4042, "搜索失败"),
    (200, 403, "搜索失败"),
    (403, 4084, "搜索失败"),
])
async def test_same_keyword_and_message_different_outcomes(status, code, expected):
    search = runpy.run_path(str(DEMO))["search"]
    response = httpx.Response(status, json={"code": code, "message": "same"})
    with patch.object(httpx.AsyncClient, "send", return_value=response):
        async with Emoo("https://example.invalid", api_key="emoo_demo") as api:
            result = await search(api, "出差")
    assert result.startswith(expected)
