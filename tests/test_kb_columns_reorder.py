"""全量字段排序：请求契约、身份注入、拒绝非法输入与服务端错误透传。"""

import json
from pathlib import Path

import httpx
import pytest
import respx
from pydantic import ValidationError

from emoo import EmooError
from emoo.kb_tables import ReorderColumnsResult
from tests.helpers import (
    BASE_URL, DEFAULT_USER_ID, body_of, envelope, make_emoo,
)

_PATH = "/open-api/v1/data/table/columns/reorder"


@pytest.mark.asyncio
@pytest.mark.parametrize("locator", [
    {"table_key": "tb_x"}, {"table_name": "合同台账"},
    {"table_key": "tb_x", "table_name": "忽略的表名"},
])
async def test_reorder_preserves_full_array_and_identity(locator):
    client = make_emoo()
    keys = ["fld_c", "fld_a", "fld_b"]
    with respx.mock(base_url=BASE_URL) as router:
        route = router.put(_PATH).mock(return_value=httpx.Response(200, json=envelope({"table_key": "tb_x"})))
        result = await client.kb_columns.reorder(**locator, column_keys=keys)
        assert result == ReorderColumnsResult(table_key="tb_x")
        assert body_of(route.calls[0]) == {**locator, "column_keys": keys}
        assert route.calls[0].request.headers["Emoo-User-Id"] == DEFAULT_USER_ID
        assert keys == ["fld_c", "fld_a", "fld_b"]
        assert route.call_count == 1
    await client.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("keys", [
    None, [], "fld_a", ("fld_a",), {}, [None], [False], [1], [[]], [""], ["  "],
    ["fld_a", "fld_a"], ["fld_a", "fld_b", "fld_a"],
])
async def test_reorder_rejects_invalid_keys_without_request(keys):
    client = make_emoo()
    with respx.mock(base_url=BASE_URL, assert_all_called=False) as router:
        route = router.put(_PATH)
        with pytest.raises(ValueError, match="column_keys"):
            await client.kb_columns.reorder(table_key="tb_x", column_keys=keys)
        assert not route.called
    await client.close()


@pytest.mark.asyncio
async def test_reorder_requires_table_identifier():
    client = make_emoo()
    with respx.mock(base_url=BASE_URL, assert_all_called=False) as router:
        route = router.put(_PATH)
        with pytest.raises(ValueError, match="table_key or table_name"):
            await client.kb_columns.reorder(column_keys=["fld_a"])
        assert not route.called
    await client.close()


@pytest.mark.asyncio
async def test_reorder_requires_bound_identity():
    from emoo import Emoo
    client = Emoo(BASE_URL, "cid", "secret")
    with respx.mock(base_url=BASE_URL, assert_all_called=False) as router:
        route = router.put(_PATH)
        with pytest.raises(ValueError, match="as_user"):
            await client.kb_columns.reorder(table_key="tb_x", column_keys=["fld_a"])
        assert not route.called
    await client.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("status,code,message", [
    (200, 4015, "invalid_params"), (200, 4042, "permission_denied"),
    (200, 4133, "base_table_not_found"), (200, 4199, "base_ws_app_not_found"),
    (400, 400, "validation_error"), (401, 4084, "invalid_open_api_user_id"),
])
async def test_reorder_errors_propagate_without_automatic_retry(status, code, message):
    client = make_emoo()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.put(_PATH).mock(return_value=httpx.Response(
            status, json={"code": code, "message": message, "data": None},
        ))
        with pytest.raises(EmooError) as exc:
            await client.kb_columns.reorder(table_key="tb_x", column_keys=["fld_a"])
        assert exc.value.code == code
        assert exc.value.status_code == status
        assert route.call_count == 1
    await client.close()


@pytest.mark.asyncio
async def test_reorder_does_not_treat_malformed_success_as_success():
    client = make_emoo()
    with respx.mock(base_url=BASE_URL) as router:
        router.put(_PATH).mock(return_value=httpx.Response(200, json=envelope({})))
        with pytest.raises(ValidationError):
            await client.kb_columns.reorder(table_key="tb_x", column_keys=["fld_a"])
    await client.close()


def test_reorder_swagger_contract_and_references():
    path = Path(__file__).resolve().parents[1] / "src/emoo/specs/openapi_kb_table.swagger.json"
    spec = json.loads(path.read_text(encoding="utf-8"))
    assert spec["info"]["version"] == "1.2.1"
    operation = spec["paths"]["/data/table/columns/reorder"]["put"]
    assert operation["operationId"] == "reorderColumns"
    assert set(operation["responses"]) == {"200", "400", "401"}
    assert operation["requestBody"]["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/ReorderColumnsRequest",
    }
    body = spec["components"]["schemas"]["ReorderColumnsRequest"]["allOf"][1]
    assert body["required"] == ["column_keys"]
    assert body["properties"]["column_keys"]["minItems"] == 1
    assert body["properties"]["column_keys"]["uniqueItems"] is True
    assert body["properties"]["column_keys"]["items"] == {"type": "string", "minLength": 1}
    for code in (4015, 4042, 4133, 4199):
        assert str(code) in operation["responses"]["200"]["description"]

    def check_refs(value):
        if isinstance(value, dict):
            if "$ref" in value:
                target = spec
                for key in value["$ref"].removeprefix("#/").split("/"):
                    target = target[key]
            for nested in value.values():
                check_refs(nested)
        elif isinstance(value, list):
            for nested in value:
                check_refs(nested)

    check_refs(spec)
