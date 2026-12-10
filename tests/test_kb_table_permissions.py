"""Tests for emoo.kb_table_permissions (table access policy CRUD)."""

import time
import json
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx

from emoo import Emoo, EmooError
from emoo.kb_table_permissions import (
    Audience,
    AudienceType,
    ColumnPermission,
    ConditionItem,
    DataRange,
    PermissionStrategyInput,
)

BASE_URL = "https://emoo.test"
DEFAULT_USER_ID = "ou_test_user"
TABLE_KEY = "tbl_xxx"
ROLE_KEY = "strategy_abc12345"

# 仅验证客户端传输契约；成员命中、空字段与动态身份求值由 emoo 后端负责。
_IDENTITY_CONDITIONS = [
    pytest.param(field, op, value, id=f"{field}-{op}-{value}")
    for field, value in (
        ("fld_user", "123"),
        ("fld_user", "$current_user"),
        ("fld_group", "42"),
        ("fld_group", "$current_groups"),
    )
    for op in ("contains", "not_contains")
] + [
    pytest.param(field, op, value, id=f"{field}-{op}")
    for field, single, multiple in (
        ("fld_user", "$current_user", ["123", "456"]),
        ("fld_group", "42", ["42", "43"]),
    )
    for op, value in (
        ("eq", single), ("neq", single), ("in", multiple), ("not_in", multiple),
    )
]


def _client() -> Emoo:
    # 预填 token，不打 token 端点（token 获取/缓存流程由 kb_folders 专项测试覆盖）
    client = Emoo(base_url=BASE_URL, client_id="cid", client_secret="csecret", user_id=DEFAULT_USER_ID)
    client._session.token = "tok_fixed"
    client._session.expires = time.monotonic() + 3600
    return client


def _envelope(data: Any, code: int = 200) -> dict[str, Any]:
    return {"code": code, "message": "success", "data": data}


def _audience_specified() -> dict[str, Any]:
    return {
        "type": "specified",
        "user_open_ids": ["ou_abc", "ou_def"],
        "group_ids": [1],
    }


def _strategy_full(**over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "role_key": ROLE_KEY,
        "description": "技术部可编辑",
        "audience": _audience_specified(),
        "data_range": "all",
        "conditions": [],
        "column_permissions": {
            "fld_name": "editable",
            "fld_age": "visible",
            "fld_salary": "hidden",
        },
        "allow_create": True,
        "allow_delete": False,
        "allow_schema_update": False,
        "allow_schema_delete": False,
    }
    base.update(over)
    return base


def _strategy_with_conditions() -> dict[str, Any]:
    return _strategy_full(
        data_range="specified",
        conditions=[
            {"field": "fld_dept", "op": "eq", "value": "技术部"}
        ],
    )


def _body_of(route) -> dict[str, Any]:
    return json.loads(route.calls.last.request.read().decode())


# --------------------------------------------------------------------------
# list
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_returns_strategies() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.get(
            f"/open-api/v1/data/table/{TABLE_KEY}/permissions"
        ).mock(
            return_value=httpx.Response(
                200, json=_envelope([_strategy_full(), _strategy_with_conditions()])
            )
        )
        strategies = await client.kb_table_permissions.list(TABLE_KEY)

        assert route.calls.last.request.url.path.endswith(
            f"/data/table/{TABLE_KEY}/permissions"
        )
        assert len(strategies) == 2
        first = strategies[0]
        assert first.role_key == ROLE_KEY
        assert first.audience.type is AudienceType.SPECIFIED
        assert first.audience.user_open_ids == ["ou_abc", "ou_def"]
        assert first.column_permissions["fld_name"] is ColumnPermission.EDITABLE
        # data_range=specified 分支正确解析 conditions
        assert strategies[1].data_range is DataRange.SPECIFIED
        assert strategies[1].conditions[0].field == "fld_dept"
    await client.close()


@pytest.mark.asyncio
async def test_list_requires_table_key() -> None:
    client = _client()
    with pytest.raises(ValueError):
        await client.kb_table_permissions.list("")
    await client.close()


# --------------------------------------------------------------------------
# create
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_create_with_model_excludes_unset() -> None:
    """PermissionStrategyInput 走 exclude_unset：未传的 allow_* 默认值不带。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post(
            f"/open-api/v1/data/table/{TABLE_KEY}/permissions"
        ).mock(
            return_value=httpx.Response(200, json=_envelope(_strategy_full()))
        )
        await client.kb_table_permissions.create(
            TABLE_KEY,
            PermissionStrategyInput(
                description="所有人可编辑",
                audience=Audience(type=AudienceType.ALL),
                data_range=DataRange.ALL,
                column_permissions={
                    "fld_name": ColumnPermission.EDITABLE,
                    "fld_age": ColumnPermission.EDITABLE,
                },
                allow_create=True,
            ),
        )

        body = _body_of(route)
        assert body == {
            "description": "所有人可编辑",
            "audience": {"type": "all"},
            "data_range": "all",
            "column_permissions": {"fld_name": "editable", "fld_age": "editable"},
            "allow_create": True,
        }
        # 未显式传的不带
        assert "allow_delete" not in body
        assert "conditions" not in body
        assert "allow_schema_update" not in body
    await client.close()


@pytest.mark.asyncio
async def test_create_with_dict_passes_through() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post(
            f"/open-api/v1/data/table/{TABLE_KEY}/permissions"
        ).mock(
            return_value=httpx.Response(200, json=_envelope(_strategy_full()))
        )
        await client.kb_table_permissions.create(
            TABLE_KEY,
            {
                "description": "x",
                "audience": {"type": "all"},
                "data_range": "all",
                "column_permissions": {"fld_name": "visible"},
                "extra_field_we_dont_know": True,
            },
        )

        # dict 路径不经过 model，原样透传（包括未知字段）
        body = _body_of(route)
        assert body["extra_field_we_dont_know"] is True
        assert body["description"] == "x"
    await client.close()


@pytest.mark.asyncio
async def test_create_serializes_nested_audience_and_conditions() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post(
            f"/open-api/v1/data/table/{TABLE_KEY}/permissions"
        ).mock(
            return_value=httpx.Response(200, json=_envelope(_strategy_full()))
        )
        await client.kb_table_permissions.create(
            TABLE_KEY,
            PermissionStrategyInput(
                description="技术部可编辑自己部门",
                audience=Audience(
                    type=AudienceType.SPECIFIED,
                    user_open_ids=["ou_abc", "ou_def"],
                    group_ids=[1],
                ),
                data_range=DataRange.SPECIFIED,
                conditions=[
                    ConditionItem(field="fld_dept", op="eq", value="技术部"),
                    ConditionItem(
                        field="fld_status", op="in", value=["active", "pending"]
                    ),
                ],
                column_permissions={"fld_name": ColumnPermission.EDITABLE},
            ),
        )

        body = _body_of(route)
        assert body["audience"] == {
            "type": "specified",
            "user_open_ids": ["ou_abc", "ou_def"],
            "group_ids": [1],
        }
        assert body["conditions"] == [
            {"field": "fld_dept", "op": "eq", "value": "技术部"},
            {"field": "fld_status", "op": "in", "value": ["active", "pending"]},
        ]
    await client.close()


@pytest.mark.asyncio
async def test_create_requires_table_key() -> None:
    client = _client()
    with pytest.raises(ValueError):
        await client.kb_table_permissions.create(
            "",
            PermissionStrategyInput(
                description="x",
                audience=Audience(type=AudienceType.ALL),
                data_range=DataRange.ALL,
                column_permissions={"fld_name": ColumnPermission.VISIBLE},
            ),
        )
    await client.close()


# --------------------------------------------------------------------------
# update
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_update_with_model() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.put(
            f"/open-api/v1/data/table/{TABLE_KEY}/permissions/{ROLE_KEY}"
        ).mock(
            return_value=httpx.Response(200, json=_envelope(_strategy_full()))
        )
        await client.kb_table_permissions.update(
            TABLE_KEY,
            ROLE_KEY,
            PermissionStrategyInput(
                description="v2",
                audience=Audience(type=AudienceType.ALL),
                data_range=DataRange.ALL,
                column_permissions={"fld_name": ColumnPermission.EDITABLE},
                allow_create=True,
                allow_delete=True,
            ),
        )

        # path 含 role_key
        assert route.calls.last.request.url.path.endswith(
            f"/permissions/{ROLE_KEY}"
        )
        body = _body_of(route)
        assert body["description"] == "v2"
        assert body["allow_delete"] is True
        # 未传的 allow_schema_* 不带
        assert "allow_schema_update" not in body
    await client.close()


@pytest.mark.asyncio
async def test_update_requires_role_key() -> None:
    client = _client()
    with pytest.raises(ValueError):
        await client.kb_table_permissions.update(
            TABLE_KEY,
            "",
            PermissionStrategyInput(
                description="x",
                audience=Audience(type=AudienceType.ALL),
                data_range=DataRange.ALL,
                column_permissions={"fld_name": ColumnPermission.VISIBLE},
            ),
        )
    await client.close()


# --------------------------------------------------------------------------
# condition transport and schema
# --------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("field,op,value", _IDENTITY_CONDITIONS)
@pytest.mark.parametrize("method", ["create", "update"])
@pytest.mark.parametrize("as_model", [True, False], ids=["model", "dict"])
async def test_write_preserves_identity_conditions(
    field, op, value, method, as_model
) -> None:
    condition = {"field": field, "op": op, "value": value}
    body = {
        "description": "成员条件传输测试",
        "audience": {"type": "all"},
        "data_range": "specified",
        "conditions": [condition],
        "column_permissions": {"fld_name": "visible"},
    }
    strategy = PermissionStrategyInput.model_validate(body) if as_model else body
    response = _strategy_full(**body)
    client = _client()
    try:
        with respx.mock(base_url=BASE_URL) as router:
            path = f"/open-api/v1/data/table/{TABLE_KEY}/permissions"
            if method == "create":
                route = router.post(path).mock(
                    return_value=httpx.Response(200, json=_envelope(response))
                )
                result = await client.kb_table_permissions.create(TABLE_KEY, strategy)
            else:
                route = router.put(f"{path}/{ROLE_KEY}").mock(
                    return_value=httpx.Response(200, json=_envelope(response))
                )
                result = await client.kb_table_permissions.update(
                    TABLE_KEY, ROLE_KEY, strategy
                )
            assert _body_of(route) == body
            assert [c.model_dump() for c in result.conditions] == [condition]
    finally:
        await client.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("field,op,value", _IDENTITY_CONDITIONS)
async def test_list_preserves_identity_conditions(field, op, value) -> None:
    condition = {"field": field, "op": op, "value": value}
    client = _client()
    try:
        with respx.mock(base_url=BASE_URL) as router:
            router.get(f"/open-api/v1/data/table/{TABLE_KEY}/permissions").mock(
                return_value=httpx.Response(200, json=_envelope([
                    _strategy_full(data_range="specified", conditions=[condition])
                ]))
            )
            strategies = await client.kb_table_permissions.list(TABLE_KEY)
            assert len(strategies) == 1
            assert [c.model_dump() for c in strategies[0].conditions] == [condition]
    finally:
        await client.close()


def test_swagger_identity_membership_operators() -> None:
    path = Path(__file__).resolve().parents[1] / "src/emoo/specs/openapi_kb_table_permission.swagger.json"
    schemas = json.loads(path.read_text(encoding="utf-8"))["components"]["schemas"]
    existing = {"eq", "neq", "in", "not_in", "is_empty", "is_not_empty"}
    for name in ("UserCondition", "GroupCondition"):
        assert set(schemas[name]["properties"]["op"]["enum"]) == (
            existing | {"contains", "not_contains"}
        )
    for name in ("SelectCondition", "ReferenceCondition"):
        assert set(schemas[name]["properties"]["op"]["enum"]) == existing
    assert set(schemas["StringCondition"]["properties"]["op"]["enum"]) == (
        existing | {"contains"}
    )


# --------------------------------------------------------------------------
# delete
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_delete_returns_true() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.delete(
            f"/open-api/v1/data/table/{TABLE_KEY}/permissions/{ROLE_KEY}"
        ).mock(
            return_value=httpx.Response(
                200,
                json=_envelope({"role_key": ROLE_KEY, "deleted": True}),
            )
        )
        ok = await client.kb_table_permissions.delete(TABLE_KEY, ROLE_KEY)

        assert ok is True
        assert route.calls.last.request.url.path.endswith(
            f"/permissions/{ROLE_KEY}"
        )
    await client.close()


@pytest.mark.asyncio
async def test_delete_requires_role_key() -> None:
    client = _client()
    with pytest.raises(ValueError):
        await client.kb_table_permissions.delete(TABLE_KEY, "")
    await client.close()


# --------------------------------------------------------------------------
# error handling
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_table_not_found_raises() -> None:
    """4133 = base_table_not_found."""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.get(
            f"/open-api/v1/data/table/{TABLE_KEY}/permissions"
        ).mock(
            return_value=httpx.Response(
                200,
                json={
                    "code": 4133,
                    "message": "base_table_not_found",
                    "data": {"table_key": TABLE_KEY},
                },
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.kb_table_permissions.list(TABLE_KEY)
        assert exc.value.code == 4133
    await client.close()


@pytest.mark.asyncio
async def test_permission_denied_raises() -> None:
    """4042 = permission_denied（非超管）。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.post(
            f"/open-api/v1/data/table/{TABLE_KEY}/permissions"
        ).mock(
            return_value=httpx.Response(
                200,
                json={"code": 4042, "message": "permission_denied", "data": None},
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.kb_table_permissions.create(
                TABLE_KEY,
                PermissionStrategyInput(
                    description="x",
                    audience=Audience(type=AudienceType.ALL),
                    data_range=DataRange.ALL,
                    column_permissions={"fld_name": ColumnPermission.VISIBLE},
                ),
            )
        assert exc.value.code == 4042
    await client.close()


@pytest.mark.asyncio
async def test_column_not_found_raises() -> None:
    """4137 = base_column_not_found（column_permissions 含未知列）。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.post(
            f"/open-api/v1/data/table/{TABLE_KEY}/permissions"
        ).mock(
            return_value=httpx.Response(
                200,
                json={
                    "code": 4137,
                    "message": "base_column_not_found",
                    "data": {
                        "invalid_column_keys": ["fld_unknown"],
                        "table_key": TABLE_KEY,
                    },
                },
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.kb_table_permissions.create(
                TABLE_KEY,
                {
                    "description": "x",
                    "audience": {"type": "all"},
                    "data_range": "all",
                    "column_permissions": {"fld_unknown": "visible"},
                },
            )
        assert exc.value.code == 4137
    await client.close()


@pytest.mark.asyncio
async def test_role_cross_table_conflict_raises() -> None:
    """4209 = base_role_cross_table_conflict。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.delete(
            f"/open-api/v1/data/table/{TABLE_KEY}/permissions/{ROLE_KEY}"
        ).mock(
            return_value=httpx.Response(
                200,
                json={
                    "code": 4209,
                    "message": "base_role_cross_table_conflict",
                    "data": None,
                },
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.kb_table_permissions.delete(TABLE_KEY, ROLE_KEY)
        assert exc.value.code == 4209
    await client.close()


@pytest.mark.asyncio
async def test_title_column_hidden_forbidden_raises() -> None:
    """4212 = base_title_column_hidden_forbidden。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.post(
            f"/open-api/v1/data/table/{TABLE_KEY}/permissions"
        ).mock(
            return_value=httpx.Response(
                200,
                json={
                    "code": 4212,
                    "message": "base_title_column_hidden_forbidden",
                    "data": {
                        "title_column_keys": ["fld_title"],
                        "table_key": TABLE_KEY,
                    },
                },
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.kb_table_permissions.create(
                TABLE_KEY,
                {
                    "description": "x",
                    "audience": {"type": "all"},
                    "data_range": "all",
                    "column_permissions": {"fld_title": "hidden"},
                },
            )
        assert exc.value.code == 4212
    await client.close()


@pytest.mark.asyncio
async def test_http_401_raises() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.get(
            f"/open-api/v1/data/table/{TABLE_KEY}/permissions"
        ).mock(
            return_value=httpx.Response(
                401,
                json={
                    "code": 4084,
                    "message": "invalid_open_api_user_id",
                    "data": None,
                },
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.kb_table_permissions.list(TABLE_KEY)
        assert exc.value.status_code == 401
    await client.close()
