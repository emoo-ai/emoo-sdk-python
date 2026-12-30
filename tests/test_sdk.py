import asyncio
import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest
import respx

from emoo import Emoo, EmooError, describe, operations
from emoo.__main__ import install
from emoo.catalog import endpoint

BASE = "https://emoo.test"
V1 = BASE + "/open-api/v1"
TOKEN = {"access_token": "app-token", "expires_in": 7200}
WORKSPACE = {"workspace_id": 7, "company_name": "Demo", "primary_color": "#222222"}


def ok(data):
    return httpx.Response(200, json={"code": 200, "data": data})


def test_package_matches_contract():
    specs = Path(__file__).parents[1] / "src/emoo/specs"
    expected = {}
    for file in specs.glob("*.swagger.json"):
        for path, methods in json.loads(file.read_text(encoding="utf-8"))["paths"].items():
            for method, op in methods.items():
                if method in ("get", "post", "put", "patch", "delete"):
                    expected[op["operationId"]] = (method.upper(), path)
    assert operations().keys() == expected.keys()
    for name, (method, path) in expected.items():
        assert describe(name)["operation"]["operationId"] == name
        params = dict.fromkeys(re.findall(r"{(\w+)}", path), "x")
        assert endpoint(name, params) == (method, "/open-api/v1" + path.format(**params))


async def test_dispatch_every_public_operation():
    # 按随包契约逐项核对 HTTP 路由。结构化返回值由各模块的测试覆盖。
    async with Emoo(BASE, "client", "secret") as api, Emoo(BASE, api_key="emoo_fixed") as key, respx.mock() as router:
        router.get(V1 + "/auth/token").mock(return_value=ok(TOKEN))
        user = api.as_user("alice")
        for name in operations():
            spec = describe(name)
            path = dict.fromkeys(re.findall(r"{(\w+)}", spec["path"]), "key")
            if name == "generateToken":
                with pytest.raises(ValueError):
                    await api.call(name)
                continue
            if name == "streamChatMessage":
                with pytest.raises(ValueError, match="chats.stream_message_events"):
                    await user.call(name, path=path)
                continue
            url = V1 + spec["path"].format(**path)
            route = router.route(method=spec["method"], url=url)
            if name == "downloadGeneratedFile":
                route.mock(return_value=httpx.Response(200, content=b"pdf"))
                assert (await user.call(name, query={"token": "download"})).content == b"pdf"
            else:
                route.mock(return_value=ok({"name": name}))
                caller = api if name in ("addAgentMessage", "getSsoAppBinding", "provisionSsoApp") else user
                if name in ("resetWsUserPassword", "batchResetWsUserPasswords"):
                    caller = key
                assert await caller.call(name, path=path) == {"name": name}


async def test_key_and_subpath(monkeypatch):
    monkeypatch.setenv("EMOO_BASE_URL", BASE + "/tenant/")
    monkeypatch.setenv("EMOO_API_KEY", "emoo_fixed")
    for key in ("EMOO_CLIENT_ID", "EMOO_CLIENT_SECRET"):
        monkeypatch.delenv(key, raising=False)
    async with Emoo.from_env() as api, respx.mock() as router:
        with pytest.raises(ValueError):
            api.as_user("other")
        route = router.get(BASE + "/tenant/open-api/v1/workspace").mock(return_value=ok(WORKSPACE))
        assert (await api.workspace.get()).workspace_id == 7
        headers = route.calls.last.request.headers
        assert headers["authorization"] == "Bearer emoo_fixed"
        assert "Emoo-User-Id" not in headers
    assert api._session.http.is_closed
    with pytest.raises(ValueError):
        Emoo(BASE, "cid", "secret", api_key="emoo_fixed")
    with pytest.raises(ValueError):
        Emoo(BASE, api_key="emoo_fixed", user_id="other")


@pytest.mark.parametrize("url", ["https://user:pass@host", "ftp://example.com",
                                 BASE + "?token=bad", V1, "//other"])
def test_invalid_deployment(url):
    with pytest.raises(ValueError):
        Emoo(url, api_key="emoo_fixed")


async def test_isolation_and_token_single_flight():
    async def token(request):
        await asyncio.sleep(0.01)
        return ok(TOKEN)

    def identity(request):
        return ok(request.headers["Emoo-User-Id"])

    async with Emoo(BASE, "client", "secret") as api, respx.mock() as router:
        auth = router.get(V1 + "/auth/token").mock(side_effect=token)
        router.get(V1 + "/ws-user/me").mock(side_effect=identity)
        names = [f"user-{i}" for i in range(40)]
        assert await asyncio.gather(*(api.as_user(n).call("getCurrentUser") for n in names)) == names
        assert auth.call_count == 1
        with pytest.raises(ValueError):
            await api.call("getCurrentUser")
        with pytest.raises(ValueError):
            api.as_user("a\nb")
        with pytest.raises(TypeError):
            await api.call("getWorkspace", headers={"Emoo-User-Id": "other"})


async def test_expired_token_invalidated_without_replaying_write():
    async with Emoo(BASE, "client", "secret") as api, respx.mock() as router:
        auth = router.get(V1 + "/auth/token").mock(side_effect=[ok(TOKEN), ok(dict(TOKEN, access_token="new"))])
        write = router.post(V1 + "/message").mock(return_value=httpx.Response(401, json={"code": 4084}))
        with pytest.raises(EmooError):
            await api.todos.send(to="bob", key="erp:1", title="审批")
        assert write.call_count == 1
        read = router.get(V1 + "/workspace").mock(return_value=ok(WORKSPACE))
        await api.workspace.get()
        assert auth.call_count == 2
        assert read.calls.last.request.headers["authorization"] == "Bearer new"


async def test_token_not_in_httpx_log(monkeypatch, caplog):
    async def wire(self, request):
        if request.url.path.endswith("/token"):
            assert request.url.params["client_secret"] == "private-test-secret"
            return ok(TOKEN)
        return ok(WORKSPACE)

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", wire)
    caplog.set_level(logging.INFO, "httpx")
    async with Emoo(BASE, "client", "private-test-secret") as api:
        await api.workspace.get()
    assert "/auth/token" in caplog.text
    assert "private-test-secret" not in caplog.text


async def test_closed_routes_and_no_redirects():
    async with Emoo(BASE, api_key="emoo_fixed") as api, respx.mock() as router:
        for bad in ["../workspace", ".", "%2f", "https://host", "a/b", ""]:
            with pytest.raises(ValueError):
                await api.call("retrieveAgent", path={"ws_agent_key": bad})
            with pytest.raises(ValueError):
                await api.agents.retrieve(bad)
        with pytest.raises(ValueError):
            await api.call("https://other.test")
        assert not router.calls
        router.get(V1 + "/workspace").respond(302, headers={"Location": "https://other.test"})
        with pytest.raises(EmooError):
            await api.workspace.get()
        assert len(router.calls) == 1


async def test_todo_lifecycle():
    async with Emoo(BASE, "client", "secret") as api, respx.mock() as router:
        router.get(V1 + "/auth/token").mock(return_value=ok(TOKEN))
        send = router.post(V1 + "/message").mock(return_value=ok(
            dict(item_id=9, chat_id=None, chat_message_id=None)))
        query = router.post(V1 + "/message/status/query").mock(return_value=ok(
            {"results": [{"thread_key": "erp:1", "items": [{"item_id": 9}]}]}))
        resolve = router.post(V1 + "/message/status").mock(return_value=ok(
            {"results": [{"thread_key": "erp:1", "status": "done", "updated_count": 2}]}))
        result = await api.todos.send(to="alice", key="erp:1", title="审核", content="订单", source="ERP")
        assert result.item_id == 9
        assert "Emoo-User-Id" not in send.calls.last.request.headers
        assert json.loads(send.calls.last.request.content) == dict(
            emoo_user_id="alice", message_type="normal", thread_key="erp:1",
            content="审核\n\n订单", normal_message_info={"from_title": "ERP"})
        assert await api.todos.status("erp:1") == [{"item_id": 9}]
        assert json.loads(query.calls.last.request.content) == {"thread_keys": ["erp:1"]}
        assert (await api.todos.resolve("erp:1"))["updated_count"] == 2
        assert json.loads(resolve.calls.last.request.content)["status"] == "resolved"


@pytest.mark.parametrize("timed", [True, False])
async def test_todo_send_forwards_due_has_time(timed):
    async with Emoo(BASE, api_key="emoo_fixed") as api, respx.mock() as router:
        send = router.post(V1 + "/message").mock(return_value=ok(
            dict(item_id=9, chat_id=None, chat_message_id=None)))
        await api.todos.send(to="alice", key="erp:1", title="审核",
                             due_at=datetime(2026, 12, 9, 16, tzinfo=timezone.utc),
                             due_has_time=timed)
        body = json.loads(send.calls.last.request.content)
        assert body["due_at"] == "2026-12-10T00:00:00+08:00"
        assert body["due_has_time"] is timed


async def test_knowledge_upload(tmp_path):
    path = tmp_path / "手册.pdf"
    path.write_bytes(b"pdf")
    url = "https://storage.test/upload?sig=abc"
    info = dict(file_name=path.name, file_size=3, mime_type="application/pdf")
    async with Emoo(BASE, api_key="emoo_test") as api, respx.mock() as router:
        router.post(V1 + "/data/files/upload-credentials").mock(return_value=ok([
            dict(info, file_key="fk", upload=dict(method="PUT", url=url, headers={},
                                                  form_fields={}, file_field=None))]))
        put = router.put(url).respond(200)
        confirm = router.post(V1 + "/data/files/confirm").mock(return_value=ok([dict(file_key="fk", url=url)]))
        register = router.post(V1 + "/data/kb-file").mock(return_value=ok(dict(
            id=1, doc_key="doc", ws_app_id=2, title="手册", file_key="fk", scope="private",
            folder_id=5, created_at="2026-01-01T00:00:00Z")))
        assert (await api.knowledge.upload(path, folder_id=5)).doc_key == "doc"
        assert put.calls.last.request.content == b"pdf"
        assert "authorization" not in put.calls.last.request.headers
        assert json.loads(confirm.calls.last.request.content)["files"] == [dict(info, file_key="fk")]
        assert json.loads(register.calls.last.request.content)["folder_id"] == 5


def test_skill_targets(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    codex = install("codex")
    assert install("codex") == codex
    assert install("claude").read_bytes() == codex.read_bytes()
    workbuddy = install("workbuddy")
    with pytest.raises(FileExistsError):
        install("workbuddy")
    assert workbuddy.is_file()
    codex.write_text("custom")
    with pytest.raises(FileExistsError):
        install("codex")
    assert codex.read_text() == "custom"


@pytest.mark.parametrize("operation,invoke,payload", [
    ("createWorkItem", lambda u: u.work_items.create("复核", tag_id=2),
     {"content": "复核", "tag_id": 2, "due_at": None}),
    ("listWorkItems", lambda u: u.work_items.list(scope="pending"), {"scope": "pending"}),
    ("updateWorkItem", lambda u: u.work_items.update(1, due_at=None), {"due_at": None}),
    ("deleteWorkItem", lambda u: u.work_items.delete(1), None),
    ("createWorkItemTag", lambda u: u.work_items.create_tag("审核", "#000000"),
     {"name": "审核", "color": "#000000"}),
    ("listWorkItemTags", lambda u: u.work_items.list_tags(), {}),
    ("updateWorkItemTag", lambda u: u.work_items.update_tag(1, name="快", color="#fff"),
     {"name": "快", "color": "#fff"}),
    ("deleteWorkItemTag", lambda u: u.work_items.delete_tag(1), None),
    ("updateWorkItemTagOrder", lambda u: u.work_items.reorder_tags([1, 2]), {"tag_ids": [1, 2]}),
    ("batchPushMessage", lambda u: u.messages.batch_push([{"content": "a"}]), {"messages": [{"content": "a"}]}),
    ("createKbFileBatch", lambda u: u.kb_docs.register_batch([{"file_key": "f"}], folder_id=1),
     {"folder_id": 1, "items": [{"file_key": "f"}]}),
    ("aggregateData", lambda u: u.search.aggregate("count", group_by_field="部门"),
     {"metric_type": "count", "group_by_field": "部门"}),
])
async def test_named_methods_follow_contract(operation, invoke, payload):
    spec = describe(operation)
    url = V1 + re.sub(r"{\w+}", "1", spec["path"])
    async with Emoo(BASE, api_key="emoo_fixed") as api, respx.mock() as router:
        route = router.route(method=spec["method"], url=url).mock(return_value=ok({"received": True}))
        assert await invoke(api) == {"received": True}
        request = route.calls.last.request
        actual = (dict(request.url.params) if request.method == "GET"
                  else json.loads(request.content) if request.content else None)
        assert actual == payload


async def test_agent_push_is_explicit_service_operation():
    async with Emoo(BASE, "client", "secret") as api, respx.mock() as router:
        with pytest.raises(ValueError):
            await api.as_user("alice").chats.add_agent_message(1, content="ok")
        router.get(V1 + "/auth/token").mock(return_value=ok(TOKEN))
        route = router.post(V1 + "/chat/agent-messages").mock(return_value=ok({"chat_id": 1}))
        assert await api.chats.add_agent_message(1, content="ok") == {"chat_id": 1}
        assert "Emoo-User-Id" not in route.calls.last.request.headers
        assert json.loads(route.calls.last.request.content) == dict(chat_id=1, content="ok")


async def test_quick_search_identity_and_no_shared_cookie():
    async with Emoo(BASE, "client", "secret") as api, respx.mock() as router:
        router.get(V1 + "/auth/token").mock(return_value=ok(TOKEN))
        result = ok(dict(total=0, page_size=5, current_page=1, total_pages=0, results=[]))
        result.headers["Set-Cookie"] = "sid=first; Path=/"
        route = router.post(V1 + "/search").mock(return_value=result)
        for user in ["alice", "bob"]:
            assert (await api.as_user(user).search("质量", page_size=5)).total == 0
            request = route.calls.last.request
            assert request.headers["Emoo-User-Id"] == user
            assert "Cookie" not in request.headers
            assert json.loads(request.content) == dict(keyword="质量", page_size=5)


async def test_expiry_refresh_and_reject_external_url(monkeypatch):
    from emoo import _http
    from types import SimpleNamespace

    now = 0
    monkeypatch.setattr(_http, "time", SimpleNamespace(monotonic=lambda: now))
    async with Emoo(BASE, "id", "secret") as api, respx.mock() as router:
        auth = router.get(V1 + "/auth/token").mock(return_value=ok(dict(TOKEN, expires_in=10)))
        router.get(V1 + "/workspace").mock(return_value=ok(WORKSPACE))
        await api.workspace.get()
        now = 5
        await api.workspace.get()
        assert auth.call_count == 1
        now = 10
        await api.workspace.get()
        assert auth.call_count == 2
        with pytest.raises(ValueError):
            await api._request("GET", "https://other.test/open-api/v1/workspace")


async def test_shortcut_check_is_read_only(monkeypatch, capsys):
    from emoo.__main__ import check

    monkeypatch.setenv("EMOO_BASE_URL", BASE)
    monkeypatch.setenv("EMOO_API_KEY", "emoo_private")
    for key in ("EMOO_CLIENT_ID", "EMOO_CLIENT_SECRET"):
        monkeypatch.delenv(key, raising=False)
    with respx.mock() as router:
        router.get(V1 + "/workspace").mock(return_value=ok(WORKSPACE))
        await check()
        assert len(router.calls) == 1
    output = capsys.readouterr().out
    assert "7" in output and "emoo_private" not in output


async def test_explicit_http_warns_without_credentials_and_never_follows_redirect():
    url = "http://192.0.2.1:8080/tenant"
    with pytest.warns(RuntimeWarning, match="明文") as warnings:
        api = Emoo(url, "cid", "private-secret")
    assert "private-secret" not in str(warnings[0].message)
    async with api, respx.mock() as router:
        router.get(url + "/open-api/v1/auth/token").mock(return_value=ok(TOKEN))
        router.get(url + "/open-api/v1/workspace").respond(
            302, headers={"Location": "https://other.test/"}
        )
        with pytest.raises(EmooError):
            await api.workspace.get()
        assert len(router.calls) == 2


async def test_http_api_key_from_env(monkeypatch):
    monkeypatch.setenv("EMOO_BASE_URL", "http://internal.test")
    monkeypatch.setenv("EMOO_API_KEY", "emoo_fixed")
    for key in ("EMOO_CLIENT_ID", "EMOO_CLIENT_SECRET"):
        monkeypatch.delenv(key, raising=False)
    with pytest.warns(RuntimeWarning, match="明文"):
        api = Emoo.from_env()
    async with api, respx.mock() as router:
        router.get("http://internal.test/open-api/v1/workspace").mock(return_value=ok(WORKSPACE))
        assert (await api.workspace.get()).workspace_id == 7
