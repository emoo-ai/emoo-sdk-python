"""用安装包和合成数据验证首次接入示例。"""

import re
import runpy
import socket
from pathlib import Path

import httpx
import pytest
import respx

from emoo import Emoo, EmooError
from emoo.__main__ import install
from examples.backend_search import VerifiedSession, WorkspaceSearch
from examples.search import main as fixed_search
from tests.helpers import BASE_URL, body_of, envelope, search_example

ROOT = Path(__file__).resolve().parents[1]
V1 = BASE_URL + "/open-api/v1"


def test_offline_examples(tmp_path, monkeypatch, capsys):
    def offline(*args, **kwargs):
        pytest.fail("离线示例不能访问网络或读取部署配置")

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(socket, "getaddrinfo", offline)
    monkeypatch.setattr(socket.socket, "connect", offline)
    monkeypatch.setattr(Emoo, "from_env", offline)
    skill = install("codex").read_text(encoding="utf-8")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    demo = re.search(r"```python\n(.*?)```", skill, re.S)[1]
    assert demo in readme
    Path("search_demo.py").write_text(demo, encoding="utf-8")
    runpy.run_path("search_demo.py", run_name="__main__")
    assert capsys.readouterr().out == "模拟命中 1 条\n"
    runpy.run_path(str(ROOT / "examples/backend_search.py"), run_name="__main__")
    assert capsys.readouterr().out == "后端模拟命中 1 条\n"


def page(*ids):
    return httpx.Response(200, json=envelope({
        "total": len(ids), "current_page": 1, "page_size": 5,
        "total_pages": int(bool(ids)), "results": [{"id": i} for i in ids],
    }))


async def test_fixed_search(monkeypatch, capsys):
    monkeypatch.setenv("EMOO_BASE_URL", BASE_URL)
    monkeypatch.setenv("EMOO_API_KEY", "emoo_demo")
    monkeypatch.delenv("EMOO_CLIENT_ID", raising=False)
    monkeypatch.delenv("EMOO_CLIENT_SECRET", raising=False)
    with respx.mock() as router:
        denied = search_example(403, "noWorkspaceRole")
        route = router.post(V1 + "/search").mock(side_effect=[page(1), denied])
        await fixed_search("手册")
        assert capsys.readouterr().out == "1\n"
        assert "Emoo-User-Id" not in route.calls.last.request.headers
        assert body_of(route) == {"keyword": "手册", "page_size": 5}

        with pytest.raises(EmooError) as exc:
            await fixed_search("手册")
        assert (exc.value.status_code, exc.value.code) == (403, 403)


async def test_backend_search_isolates_members():
    async with Emoo(BASE_URL, "demo-id", "demo-secret") as api, respx.mock() as router:
        search = WorkspaceSearch(api, {"a": "member-a", "b": "member-b"})
        with pytest.raises(PermissionError):
            await search.count(VerifiedSession("unmapped"), "手册")
        assert not router.calls

        auth = router.get(V1 + "/auth/token").respond(200, json=envelope({"access_token": "demo"}))
        invalid_user = search_example(401, "invalidUser")
        route = router.post(V1 + "/search").mock(side_effect=[page(1, 2), page(), invalid_user])
        a, b = VerifiedSession("a"), VerifiedSession("b")
        assert await search.count(a, "手册") == 2
        assert await search.count(b, "手册") == 0
        with pytest.raises(EmooError) as exc:
            await search.count(a, "手册")
        assert (exc.value.status_code, exc.value.code) == (401, 4084)
        assert auth.call_count == 1
        assert [c.request.headers["Emoo-User-Id"] for c in route.calls] == [
            "member-a", "member-b", "member-a",
        ]
