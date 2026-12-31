import inspect
from operator import attrgetter
from typing import get_type_hints

import pytest
import respx

from emoo import Emoo, describe
from emoo.catalog import _METHODS, _index
from .helpers import BASE_URL, body_of, envelope


def test_all_operation_descriptions_include_inherited_parameters_and_resolve_refs():
    for name, (method, path, op, doc) in _index().items():
        spec = describe(name)
        def lookup(root, ref):
            for part in ref.split("/")[1:]:
                root = root[part]
            return root

        def params(root, items):
            result = {}
            for item in items:
                if "$ref" in item:
                    item = lookup(root, item["$ref"])
                result[item["in"], item["name"]] = item
            return result

        expected = params(doc, doc["paths"][path].get("parameters", []))
        expected.update(params(doc, op.get("parameters", [])))
        assert params(spec, spec["operation"].get("parameters", [])) == expected, name
        for required in doc["paths"][path].get("parameters", []):
            if "$ref" in required:
                assert lookup(spec, required["$ref"]) == lookup(doc, required["$ref"])

        expected_schemes = {
            scheme: doc["components"]["securitySchemes"][scheme]
            for requirement in op.get("security", [])
            for scheme in requirement
        }
        assert spec["components"].get("securitySchemes", {}) == expected_schemes, name


def test_search_security_scheme_is_isolated():
    spec = describe("searchDocs")
    assert spec["operation"]["security"] == [{"BearerAuth": []}]
    bearer = spec["components"]["securitySchemes"]["BearerAuth"]
    assert bearer["type"] == "http" and bearer["scheme"] == "bearer"

    bearer["scheme"] = "changed"
    assert describe("searchDocs")["components"]["securitySchemes"]["BearerAuth"]["scheme"] == "bearer"
    assert "securitySchemes" not in describe("aggregateData")["components"]


async def test_folder_permissions_and_shortcut_icons_round_trip():
    async with Emoo(BASE_URL, api_key="emoo_fixed") as api, respx.mock(base_url=BASE_URL + "/open-api/v1") as r:
        flags = dict(can_view=True, can_create=False, can_manage=True)
        r.get("/data/folder/items").respond(json=envelope({"items": [
            dict(type="folder", id=1, name="目录", **flags),
            dict(type="document", id=2, name="纪要", source_type="meeting_note")]}))
        folder, doc = await api.kb_folders.list_items()
        assert folder.model_dump(include=set(flags)) == flags
        assert doc.source_type == "meeting_note" and doc.can_manage is None
        base = dict(title="门户", url="https://example.org")
        icons = dict(icon_url="https://example.org/logo", auto_icon_url="https://example.org/icon")
        create = r.post("/shortcut").respond(json=envelope(dict(id=3, order=1, **base, **icons)))
        result = await api.shortcuts.create(**base, icon_url=icons["icon_url"])
        assert result.model_dump(include=set(icons)) == icons
        assert body_of(create)["icon_url"] == result.icon_url
        update = r.put("/shortcut/3").respond(json=envelope(dict(id=3, order=1, **base)))
        await api.shortcuts.update(3, **base)
        assert "icon_url" not in body_of(update)
        await api.shortcuts.update(3, **base, icon_url="")
        assert body_of(update)["icon_url"] == ""


async def test_batch_callbacks_and_reopen():
    async with Emoo(BASE_URL, api_key="emoo_fixed") as api, respx.mock(base_url=BASE_URL + "/open-api/v1") as r:
        rows = [dict(thread_key="a", updated_count=0), dict(thread_key="b", updated_count=2)]
        change = r.post("/message/status").respond(json=envelope({"results": rows}))
        assert await api.todos.update_status(["a", "b"], "resolved") == rows
        assert body_of(change) == dict(thread_keys=["a", "b"], status="resolved")
        assert await api.todos.reopen("a") == rows[0]
        assert body_of(change) == dict(thread_keys=["a"], status="reopened")
        items = [dict(thread_key="a", items=[]), dict(thread_key="b", items=[dict(done_source="user")])]
        query = r.post("/message/status/query").respond(json=envelope({"results": items}))
        assert await api.todos.query_status(["a", "b"]) == items
        assert body_of(query)["thread_keys"] == ["a", "b"]
        for invalid in ([], [" "], ["a"] * 101, "a"):
            with pytest.raises(ValueError):
                await api.todos.query_status(invalid)
        with pytest.raises(ValueError):
            await api.todos.update_status(["a"], "other")
        assert len(query.calls) == 1 and len(change.calls) == 2


async def test_gateway_only_uses_application_and_session_identity():
    async with Emoo(BASE_URL, "client", "secret") as api, respx.mock(base_url=BASE_URL + "/open-api/v1") as r:
        r.get("/auth/token").respond(json=envelope({"access_token": "app"}))
        g = api.dev_gateway
        root = "/dev-gateway"
        r.get(root + "/capabilities").respond(json=envelope({"protocol_version": 1}))
        assert (await g.capabilities())["protocol_version"] == 1
        create = r.post(root + "/sessions").respond(json=envelope({"session_id": "id"}))
        await g.create_session("code", "proof", "project")
        assert body_of(create) == dict(code="code", code_verifier="proof", project_id="project")
        url = root + "/sessions/id"
        read = r.get(url).respond(json=envelope({}))
        renew = r.post(url + "/renew").respond(json=envelope({}))
        delete = r.delete(url).respond(json=envelope(None))
        register = r.post("/agents").respond(json=envelope({}))
        await g.session("id", "session")
        await g.renew("id", "session")
        await g.register_agent("session", "project", "agent", title="测试", description=None, config={}, access={})
        await g.revoke("id", "session")
        for route in (read, renew, delete, register):
            headers = route.calls.last.request.headers
            assert headers["Authorization"] == "Bearer app"
            assert headers["X-Emoo-Dev-Session"] == "session"
            assert "Emoo-User-Id" not in headers
        with pytest.raises(ValueError):
            await g.session("..", "session")
        assert not hasattr(api.as_user("user"), "dev_gateway")
    async with Emoo(BASE_URL, api_key="emoo_fixed") as api:
        with pytest.raises(ValueError):
            _ = api.dev_gateway


async def test_history_tool_call_documented_response():
    example = describe("getMessageToolCalls")["operation"]["responses"]["200"]["content"]["application/json"]["example"]
    async with Emoo(BASE_URL, api_key="emoo_fixed") as api, respx.mock() as r:
        r.get(BASE_URL + "/open-api/v1/chat/messages/1/tool-calls").respond(json=example)
        assert (await api.chats.tool_calls(1))[0].result == example["data"][0]["result"]


def test_every_public_operation_has_a_callable_python_entry():
    assert _METHODS.keys() == _index().keys()
    assert _METHODS["generateToken"] == []  # 由 Session 自动处理


async def test_list_methods_do_not_shadow_builtin_list_in_annotations():
    """Python 3.14 延迟解析注解时，类中的 list 方法可能遮蔽内置类型。"""
    from emoo.kb_table_permissions import PermissionStrategy
    from emoo.kb_tables import ColumnDef

    async with Emoo(BASE_URL, api_key="emoo_fixed") as api:
        create = api.kb_tables.create
        columns = inspect.signature(create).parameters["columns"]
        assert columns.annotation == get_type_hints(create)["columns"] == list[ColumnDef] | None

        permissions = api.kb_table_permissions.list
        result = inspect.signature(permissions).return_annotation
        assert result == get_type_hints(permissions)["return"] == list[PermissionStrategy]


async def test_named_methods_cover_public_inputs():
    # 聚合参数、整策略对象、消息分支和流式开关分别由对应方法打包。
    packed = {
        "pushMessage": {"message_type", "agent_message_info", "normal_message_info"},
        "addChatMessage": {"stream"},
    }

    def fields(schema):
        schema = resolve(schema)
        keys = set(schema.get("properties", {}))
        for kind in ("allOf", "anyOf", "oneOf"):
            for part in schema.get(kind, []):
                keys.update(fields(part))
        return keys

    def resolve(node):
        if "$ref" in node:
            _, _, group, name = node["$ref"].split("/")
            return spec["components"][group][name]
        return node

    from emoo.kb_table_permissions import PermissionStrategyInput

    async with Emoo(BASE_URL, "client", "secret") as api:
        for name in _index():
            if name == "generateToken":
                continue
            spec = describe(name)
            assert spec["python_methods"], name
            operation = spec["operation"]
            expected = {resolve(p)["name"] for p in operation.get("parameters", [])
                        if resolve(p)["in"] in ("query", "path")}
            body = resolve(operation.get("requestBody", {}))
            expected.update(fields(body.get("content", {}).get("application/json", {}).get("schema", {})))
            supplied = set(packed.get(name, ()))
            if name in ("createPermissionStrategy", "updatePermissionStrategy"):
                supplied.update(PermissionStrategyInput.model_fields)
            for method in spec["python_methods"]:
                params = inspect.signature(attrgetter(method)(api)).parameters
                supplied.update(params)
                if any(p.kind == p.VAR_KEYWORD for p in params.values()):
                    supplied.update(expected)
            assert not expected - supplied, (name, expected - supplied)


@pytest.mark.parametrize("operation, schema_name", [
    ("listWsUsers", "WsUserInfo"),
    ("batchGetWsUsers", "WsUserInfo"),
    ("updateWsUsers", "UpdateWsUserItem"),
    ("updateWsUsers", "UpdateWsUserFailedItem"),
])
def test_employee_number_is_declared_in_packaged_spec(operation, schema_name):
    schema = _index()[operation][3]["components"]["schemas"][schema_name]
    assert describe(operation)["components"]["schemas"][schema_name] == schema
    number = schema["properties"]["employee_no"]
    assert number["type"] == "string" and number["nullable"] is True
    assert number["maxLength"] == 100
    assert "employee_no" not in schema["required"]
    if schema_name == "UpdateWsUserFailedItem":
        assert "employee_no_exists" in schema["properties"]["failed_type"]["enum"]


async def test_employee_numbers_are_preserved_in_requests_and_results():
    from emoo.contacts import UpdateWsUserItem

    async with Emoo(BASE_URL, api_key="emoo_fixed") as api, respx.mock(base_url=BASE_URL + "/open-api/v1") as r:
        user = dict(open_id="a", employee_no="001", workspace_id=1, is_active=True, ws_user_type=1)
        r.post("/ws-user/batch-get").respond(json=envelope([user]))
        assert (await api.ws_users.batch_get(["a"]))[0].employee_no == "001"
        update = r.put("/ws-user").respond(json=envelope([
            dict(open_id="b", employee_no="001", failed_type="employee_no_exists")]))
        rows = [dict(open_id="a", employee_no=""), dict(open_id="b", employee_no="001"), dict(open_id="c")]
        errors = await api.ws_users.update(items=[UpdateWsUserItem(**item) for item in rows])
        assert body_of(update) == rows
        assert errors[0].employee_no == "001" and errors[0].failed_type == "employee_no_exists"


def test_typed_models_keep_documented_fields():
    """同名契约与模型逐字段对照，防止新增字段在类型转换时被静默丢弃。"""
    from importlib import import_module
    from pydantic import BaseModel

    modules = ("agents", "app_navigation", "apps", "chats", "contacts", "kb_docs", "kb_files", "kb_folders",
               "kb_tables", "kb_table_permissions", "kb_table_records", "messages", "search",
               "shortcuts", "wecom", "work_items", "workspace")
    models = {}
    for module in modules:
        for key, cls in vars(import_module(f"emoo.{module}.types")).items():
            if inspect.isclass(cls) and issubclass(cls, BaseModel):
                models[key] = cls
    for name in _index():
        for key, schema in describe(name)["components"].get("schemas", {}).items():
            if key in models:
                # allOf 继承的属性也可能出现在当前模型的 required 中。
                fields = set(schema.get("properties", {})).union(schema.get("required", []))
                missing = fields - models[key].model_fields.keys()
                assert not missing, (name, key, missing)


def test_skill_methods_are_discoverable():
    for operation, method in (
        ("listRecords", "kb_table_records.list_all"),
        ("createChatTask", "chats.create_task"),
        ("getChatMessage", "chats.get_message"),
        ("streamChatMessage", "chats.stream_message_events"),
        ("queryApprovalOptions", "chats.query_approval_options"),
        ("pushMessage", "todos.send"),
        ("deleteMessage", "todos.delete"),
    ):
        assert method in describe(operation)["python_methods"]
