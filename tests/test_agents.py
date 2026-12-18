"""Tests for emoo.agents (第三方集成 agent CRUD + 4 种 config oneOf)."""

import time
import json
from typing import Any

import httpx
import pytest
import respx

from emoo import Emoo, EmooError, describe
from emoo._base import OAUTH_TOKEN_PATH
from emoo.agents import (
    Agent,
    AgentDataAuthConfig,
    AgentListResult,
    AgentSummary,
    CozeConfig,
    DifyConfig,
    TimusConfig,
    WebhookConfig,
)

BASE_URL = "https://emoo.test"
DEFAULT_USER_ID = "ou_test_user"


def _client() -> Emoo:
    # 预填 token，不打 token 端点（token 获取/缓存流程由 kb_folders 专项测试覆盖）
    client = Emoo(base_url=BASE_URL, client_id="cid", client_secret="csecret", user_id=DEFAULT_USER_ID)
    client._session.token = "tok_fixed"
    client._session.expires = time.monotonic() + 3600
    return client


def _oauth_client() -> Emoo:
    return Emoo(
        base_url=BASE_URL, client_id="cid", client_secret="csecret", user_id=DEFAULT_USER_ID
    )


def _mock_token(router) -> None:
    """OAuth 模式 mock：返回固定 access_token，单测里复用。"""
    router.get(OAUTH_TOKEN_PATH).mock(
        return_value=httpx.Response(
            200,
            json=_envelope({"access_token": "tok_abc", "expires_in": 7200}),
        )
    )


def _envelope(data: Any, code: int = 200) -> dict[str, Any]:
    return {"code": code, "message": "success", "data": data}


def _agent(**over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "ws_agent_key": "a1b2c3d4e5f6g7h8",
        "title": "我的 webhook 助手",
        "agent_type": "webhook",
        "is_enabled": True,
        "description": None,
        "scope": "public",
        "specified_ws_group_ids": [],
        "created_at": "2026-07-04T10:00:00Z",
        "updated_at": "2026-07-04T10:00:00Z",
    }
    base.update(over)
    return base


def _body_of(route) -> dict[str, Any]:
    return json.loads(route.calls.last.request.read().decode())


def _query_of(route) -> dict[str, str]:
    return dict(route.calls.last.request.url.params)


@pytest.mark.parametrize("operation", ["createAgent", "partialUpdateAgent"])
def test_webhook_schema_includes_approval_callbacks(operation):
    schemas = describe(operation)["components"]["schemas"]
    assert {"ApprovalRequest", "ApprovalDecisionCallback", "ApprovalOptionsCallback"} <= schemas.keys()
    assert schemas["ApprovalField"]["properties"]["remote"]["type"] == "boolean"
    assert "layout" not in schemas["ApprovalRequest"]["required"]
    assert "group_id" not in schemas["ApprovalRequest"]["required"]
    assert schemas["ApprovalRequest"]["properties"]["group_id"]["maxLength"] == 128
    assert "issues" not in schemas["ApprovalRequest"]["required"]
    assert schemas["ApprovalRequest"]["properties"]["issues"]["items"]["$ref"].endswith("/ApprovalIssue")
    assert set(schemas["ApprovalIssue"]["required"]) == {"field_key", "level"}
    assert schemas["ApprovalIssue"]["properties"]["level"]["enum"] == ["error", "warning"]
    assert schemas["ApprovalRequest"]["properties"]["layout"]["$ref"].endswith("/ApprovalLayout")
    assert {"desktop", "mobile", "sections"} == schemas["ApprovalLayout"]["properties"].keys()
    assert {"precision", "max_rows", "row_layout", "aggregates"} <= schemas["ApprovalField"]["properties"].keys()
    assert "rules" not in schemas["ApprovalRequest"]["required"]
    assert schemas["ApprovalRequest"]["properties"]["rules"]["items"]["$ref"].endswith("/ApprovalRule")
    assert set(schemas["ApprovalAction"]["required"]) == {"key", "label", "decision"}
    assert {"confirm", "style", "reason_field"} <= schemas["ApprovalAction"]["properties"].keys()
    assert schemas["ApprovalValidateCallback"]["properties"]["type"]["enum"] == ["approval_validate"]
    response = schemas["ApprovalValidateResponse"]
    assert {"field_key", "row_index", "column_key"} <= response["properties"].keys()
    assert response["additionalProperties"] is False
    assert "HTTP 200" in schemas["ApprovalValidateCallback"]["description"]
    assert schemas["ApprovalOptionsCallback"]["properties"]["type"]["enum"] == ["approval_options"]
    field_type = schemas["ApprovalField"]["properties"]["type"]
    assert {"date", "datetime"} <= set(field_type["enum"])
    column = schemas["ApprovalField"]["properties"]["columns"]["items"]
    allowed = next(part["properties"]["type"]["enum"] for part in column["allOf"] if "properties" in part)
    assert set(allowed) == {"text", "number", "select", "date", "file", "member", "role", "audience"}
    assert "YYYY-MM-DD HH:mm" in field_type["description"]
    assert "不能作为表格列" in field_type["description"]


# --------------------------------------------------------------------------
# AgentsAPI.list
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_default_pagination() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.get("/open-api/v1/agents").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    {
                        "total": 1,
                        "page_size": 20,
                        "current_page": 1,
                        "total_pages": 1,
                        "results": [_agent()],
                    }
                ),
            )
        )
        result = await client.agents.list()

        query = _query_of(route)
        assert query == {"page_size": "20", "current_page": "1"}
        assert isinstance(result, AgentListResult)
        assert len(result.results) == 1
        a: AgentSummary = result.results[0]
        assert isinstance(a, AgentSummary)
        assert a.ws_agent_key == "a1b2c3d4e5f6g7h8"
        assert a.agent_type == "webhook"
        assert a.scope == "public"
        # 列表项没有 data_auth_config（绑定明细要查单个详情）
        assert not hasattr(a, "data_auth_config")
    await client.close()


@pytest.mark.asyncio
async def test_list_with_agent_type_filter() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.get("/open-api/v1/agents").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    {
                        "total": 0,
                        "page_size": 50,
                        "current_page": 2,
                        "total_pages": 0,
                        "results": [],
                    }
                ),
            )
        )
        await client.agents.list(
            page_size=50, current_page=2, agent_type="dify"
        )

        query = _query_of(route)
        assert query == {
            "page_size": "50",
            "current_page": "2",
            "agent_type": "dify",
        }
    await client.close()


@pytest.mark.asyncio
async def test_list_response_has_no_config() -> None:
    """凭证只写不读——GET 响应不含 config。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.get("/open-api/v1/agents").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    {
                        "total": 1,
                        "page_size": 20,
                        "current_page": 1,
                        "total_pages": 1,
                        "results": [
                            # 注意：response 故意带 config——验证 Agent 模型忽略未知字段
                            {**_agent(), "config": {"webhook_url": "should be ignored"}}
                        ],
                    }
                ),
            )
        )
        result = await client.agents.list()

        a = result.results[0]
        # Agent 模型根本没有 config 字段
        assert not hasattr(a, "config")
    await client.close()


# --------------------------------------------------------------------------
# AgentsAPI.retrieve
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_retrieve_basic() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.get("/open-api/v1/agents/somekey").mock(
            return_value=httpx.Response(200, json=_envelope(_agent()))
        )
        result = await client.agents.retrieve("somekey")

        assert isinstance(result, Agent)
        assert result.title == "我的 webhook 助手"
        assert result.specified_ws_group_ids == []
        assert result.data_auth_config is None
    await client.close()


@pytest.mark.asyncio
async def test_retrieve_returns_data_auth_config() -> None:
    """详情响应返回 data_auth_config 绑定明细（列表响应没有）。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.get("/open-api/v1/agents/somekey").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    _agent(
                        data_auth="include_specified_data",
                        data_auth_config={
                            "ws_app_keys": ["a1b2c3d4e5f6"],
                            "doc_group_ids": [101],
                            "doc_ids": [],
                        },
                    )
                ),
            )
        )
        result = await client.agents.retrieve("somekey")

        assert result.data_auth == "include_specified_data"
        assert isinstance(result.data_auth_config, AgentDataAuthConfig)
        assert result.data_auth_config.ws_app_keys == ["a1b2c3d4e5f6"]
        assert result.data_auth_config.doc_group_ids == [101]
    await client.close()


@pytest.mark.asyncio
async def test_retrieve_rejects_empty_key() -> None:
    client = _client()
    with pytest.raises(ValueError):
        await client.agents.retrieve("   ")
    await client.close()


# --------------------------------------------------------------------------
# AgentsAPI.create
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_create_webhook_minimal() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/agents").mock(
            return_value=httpx.Response(200, json=_envelope(_agent()))
        )
        result = await client.agents.create(
            title="我的 webhook 助手",
            agent_type="webhook",
            config=WebhookConfig(webhook_url="https://my-agent.example.com/webhook"),
        )

        body = _body_of(route)
        assert body == {
            "title": "我的 webhook 助手",
            "agent_type": "webhook",
            "config": {"webhook_url": "https://my-agent.example.com/webhook"},
        }
        assert isinstance(result, Agent)
    await client.close()


@pytest.mark.asyncio
async def test_create_webhook_full_config_exclude_unset() -> None:
    """WebhookConfig 走 model_dump(exclude_unset=True)——只写传过的字段。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/agents").mock(
            return_value=httpx.Response(200, json=_envelope(_agent()))
        )
        await client.agents.create(
            title="full webhook",
            agent_type="webhook",
            config=WebhookConfig(
                webhook_url="https://x.example.com/h",
                auth_type="bearer",
                bearer_token="shared-secret-xxx",
                response_mode="sse",
                timeout=300,
            ),
            description="带描述",
            scope="specified_ws_groups",
            specified_ws_group_ids=[1, 2, 3],
        )

        body = _body_of(route)
        assert body == {
            "title": "full webhook",
            "agent_type": "webhook",
            "config": {
                "webhook_url": "https://x.example.com/h",
                "auth_type": "bearer",
                "bearer_token": "shared-secret-xxx",
                "response_mode": "sse",
                "timeout": 300,
            },
            "description": "带描述",
            "scope": "specified_ws_groups",
            "specified_ws_group_ids": [1, 2, 3],
        }
    await client.close()


@pytest.mark.asyncio
async def test_create_dify_config() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/agents").mock(
            return_value=httpx.Response(
                200, json=_envelope(_agent(agent_type="dify"))
            )
        )
        await client.agents.create(
            title="dify 助手",
            agent_type="dify",
            config=DifyConfig(
                base_url="https://api.dify.ai",
                api_key="sk-xxx",
                file_upload_method="upload_to_dify",
            ),
        )

        body = _body_of(route)
        assert body["config"] == {
            "base_url": "https://api.dify.ai",
            "api_key": "sk-xxx",
            "file_upload_method": "upload_to_dify",
        }
    await client.close()


@pytest.mark.asyncio
async def test_create_coze_config() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/agents").mock(
            return_value=httpx.Response(
                200, json=_envelope(_agent(agent_type="coze"))
            )
        )
        await client.agents.create(
            title="coze 助手",
            agent_type="coze",
            config=CozeConfig(
                base_url="https://api.coze.com",
                access_token="pat-xxx",
                bot_id="bot-123",
                file_extract_method="extract_in_coze",
            ),
        )

        body = _body_of(route)
        assert body["config"] == {
            "base_url": "https://api.coze.com",
            "access_token": "pat-xxx",
            "bot_id": "bot-123",
            "file_extract_method": "extract_in_coze",
        }
    await client.close()


@pytest.mark.asyncio
async def test_create_timus_config_preserves_camelCase() -> None:
    """TimusConfig.agentCode 是 camelCase——按字面接不转 snake。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/agents").mock(
            return_value=httpx.Response(
                200, json=_envelope(_agent(agent_type="timus"))
            )
        )
        await client.agents.create(
            title="timus 助手",
            agent_type="timus",
            config=TimusConfig(
                base_url="https://api.timus.com",
                access_token="tk-xxx",
                agentCode="agent-001",
            ),
        )

        body = _body_of(route)
        assert body["config"] == {
            "base_url": "https://api.timus.com",
            "access_token": "tk-xxx",
            "agentCode": "agent-001",  # camelCase 保留
        }
    await client.close()


@pytest.mark.asyncio
async def test_create_config_dict_passthrough() -> None:
    """config 也支持 dict 透传——caller 自负责结构。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/agents").mock(
            return_value=httpx.Response(200, json=_envelope(_agent()))
        )
        await client.agents.create(
            title="dict config",
            agent_type="webhook",
            config={
                "webhook_url": "https://x.example.com/h",
                "custom_field": "caller 自定义",  # dict 能带额外字段
            },
        )

        body = _body_of(route)
        assert body["config"] == {
            "webhook_url": "https://x.example.com/h",
            "custom_field": "caller 自定义",
        }
    await client.close()


@pytest.mark.asyncio
async def test_create_is_enabled_explicit_false() -> None:
    """is_enabled=False 时 body 显式带（不能因 falsy 漏掉）。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/agents").mock(
            return_value=httpx.Response(
                200, json=_envelope(_agent(is_enabled=False))
            )
        )
        await client.agents.create(
            title="disabled",
            agent_type="webhook",
            config=WebhookConfig(webhook_url="https://x.example.com/h"),
            is_enabled=False,
        )

        body = _body_of(route)
        assert body["is_enabled"] is False
    await client.close()


@pytest.mark.asyncio
async def test_create_rejects_empty_title() -> None:
    client = _client()
    with pytest.raises(ValueError):
        await client.agents.create(
            title="   ",
            agent_type="webhook",
            config=WebhookConfig(webhook_url="https://x.example.com/h"),
        )
    await client.close()


@pytest.mark.asyncio
async def test_create_with_data_auth_specified() -> None:
    """data_auth 非 all 时带 data_auth_config（AgentDataAuthConfig exclude_unset）。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/agents").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(_agent(data_auth="include_specified_data")),
            )
        )
        await client.agents.create(
            title="受限数据源助手",
            agent_type="webhook",
            config=WebhookConfig(webhook_url="https://x.example.com/h"),
            data_auth="include_specified_data",
            data_auth_config=AgentDataAuthConfig(
                ws_app_keys=["a1b2c3d4e5f6"], doc_group_ids=[101]
            ),
        )

        body = _body_of(route)
        assert body["data_auth"] == "include_specified_data"
        # exclude_unset：没传的 doc_ids 不进 body
        assert body["data_auth_config"] == {
            "ws_app_keys": ["a1b2c3d4e5f6"],
            "doc_group_ids": [101],
        }
    await client.close()


@pytest.mark.asyncio
async def test_create_data_auth_omitted_by_default() -> None:
    """不传 data_auth 时 body 不带该字段（后端按 all 处理）。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/agents").mock(
            return_value=httpx.Response(200, json=_envelope(_agent()))
        )
        await client.agents.create(
            title="x",
            agent_type="webhook",
            config=WebhookConfig(webhook_url="https://x.example.com/h"),
        )

        body = _body_of(route)
        assert "data_auth" not in body
        assert "data_auth_config" not in body
    await client.close()


# --------------------------------------------------------------------------
# AgentsAPI.update（description 三态 + 各字段部分更新）
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_update_title_only() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.patch("/open-api/v1/agents/somekey").mock(
            return_value=httpx.Response(
                200, json=_envelope(_agent(title="新名称"))
            )
        )
        result = await client.agents.update("somekey", title="新名称")

        assert _body_of(route) == {"title": "新名称"}
        assert result.title == "新名称"
    await client.close()


@pytest.mark.asyncio
async def test_update_description_unset_not_in_body() -> None:
    """description 默认 UNSET → 不进 body（保持原值）。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.patch("/open-api/v1/agents/somekey").mock(
            return_value=httpx.Response(200, json=_envelope(_agent()))
        )
        await client.agents.update("somekey", title="x")

        assert _body_of(route) == {"title": "x"}
    await client.close()


@pytest.mark.asyncio
async def test_update_description_none_clears() -> None:
    """description=None → body 显式带 null（清空语义）。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.patch("/open-api/v1/agents/somekey").mock(
            return_value=httpx.Response(200, json=_envelope(_agent(description=None)))
        )
        await client.agents.update("somekey", description=None)

        assert _body_of(route) == {"description": None}
    await client.close()


@pytest.mark.asyncio
async def test_update_description_str_sets() -> None:
    """description=str → body 带新值。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.patch("/open-api/v1/agents/somekey").mock(
            return_value=httpx.Response(
                200, json=_envelope(_agent(description="新描述"))
            )
        )
        await client.agents.update("somekey", description="新描述")

        assert _body_of(route) == {"description": "新描述"}
    await client.close()


@pytest.mark.asyncio
async def test_update_is_enabled_toggle() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.patch("/open-api/v1/agents/somekey").mock(
            return_value=httpx.Response(
                200, json=_envelope(_agent(is_enabled=False))
            )
        )
        await client.agents.update("somekey", is_enabled=False)

        assert _body_of(route) == {"is_enabled": False}
    await client.close()


@pytest.mark.asyncio
async def test_update_config_webhook() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.patch("/open-api/v1/agents/somekey").mock(
            return_value=httpx.Response(200, json=_envelope(_agent()))
        )
        await client.agents.update(
            "somekey",
            config=WebhookConfig(
                webhook_url="https://new.example.com/h",
                auth_type="none",
                response_mode="json",
            ),
        )

        assert _body_of(route) == {
            "config": {
                "webhook_url": "https://new.example.com/h",
                "auth_type": "none",
                "response_mode": "json",
            }
        }
    await client.close()


@pytest.mark.asyncio
async def test_update_scope_to_specified() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.patch("/open-api/v1/agents/somekey").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    _agent(
                        scope="specified_ws_groups",
                        specified_ws_group_ids=[5, 6],
                    )
                ),
            )
        )
        await client.agents.update(
            "somekey", scope="specified_ws_groups", specified_ws_group_ids=[5, 6]
        )

        assert _body_of(route) == {
            "scope": "specified_ws_groups",
            "specified_ws_group_ids": [5, 6],
        }
    await client.close()


@pytest.mark.asyncio
async def test_update_specified_ws_group_ids_empty_list() -> None:
    """传 [] → body 带空数组（切回 public 语义），None=不带。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.patch("/open-api/v1/agents/somekey").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(_agent(scope="public", specified_ws_group_ids=[])),
            )
        )
        await client.agents.update(
            "somekey", scope="public", specified_ws_group_ids=[]
        )

        assert _body_of(route) == {
            "scope": "public",
            "specified_ws_group_ids": [],
        }
    await client.close()


@pytest.mark.asyncio
async def test_update_data_auth_all_clears_binding() -> None:
    """data_auth=all → 清除既有绑定恢复全部数据（不带 data_auth_config）。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.patch("/open-api/v1/agents/somekey").mock(
            return_value=httpx.Response(
                200, json=_envelope(_agent(data_auth="all"))
            )
        )
        await client.agents.update("somekey", data_auth="all")

        assert _body_of(route) == {"data_auth": "all"}
    await client.close()


@pytest.mark.asyncio
async def test_update_data_auth_specified_replaces_binding() -> None:
    """data_auth 非 all + data_auth_config → 整体替换既有绑定。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.patch("/open-api/v1/agents/somekey").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    _agent(data_auth="exclude_specified_data")
                ),
            )
        )
        await client.agents.update(
            "somekey",
            data_auth="exclude_specified_data",
            data_auth_config=AgentDataAuthConfig(doc_ids=[7, 8]),
        )

        assert _body_of(route) == {
            "data_auth": "exclude_specified_data",
            "data_auth_config": {"doc_ids": [7, 8]},
        }
    await client.close()


@pytest.mark.asyncio
async def test_update_data_auth_dict_passthrough() -> None:
    """data_auth_config 也支持 dict 透传。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.patch("/open-api/v1/agents/somekey").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(_agent(data_auth="include_specified_data")),
            )
        )
        await client.agents.update(
            "somekey",
            data_auth="include_specified_data",
            data_auth_config={"ws_app_keys": ["k1"]},
        )

        assert _body_of(route)["data_auth_config"] == {"ws_app_keys": ["k1"]}
    await client.close()


@pytest.mark.asyncio
async def test_update_requires_at_least_one_field() -> None:
    client = _client()
    with pytest.raises(ValueError):
        await client.agents.update("somekey")
    await client.close()


@pytest.mark.asyncio
async def test_update_rejects_empty_key() -> None:
    client = _client()
    with pytest.raises(ValueError):
        await client.agents.update("   ", title="x")
    await client.close()


# --------------------------------------------------------------------------
# AgentsAPI.delete
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_delete() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.delete("/open-api/v1/agents/somekey").mock(
            return_value=httpx.Response(200, json=_envelope(None))
        )
        result = await client.agents.delete("somekey")

        assert result is None
        assert route.calls.last.request.method == "DELETE"
    await client.close()


@pytest.mark.asyncio
async def test_delete_rejects_empty_key() -> None:
    client = _client()
    with pytest.raises(ValueError):
        await client.agents.delete("")
    await client.close()


# --------------------------------------------------------------------------
# error handling
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_invalid_user_id_raises_http401() -> None:
    """4084 invalid_open_api_user_id（HTTP 401）。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.get("/open-api/v1/agents").mock(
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
            await client.agents.list()
        assert exc.value.status_code == 401
        assert exc.value.code == 4084
    await client.close()


@pytest.mark.asyncio
async def test_ws_agent_not_found_raises() -> None:
    """4081 ws_agent_not_found。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.get("/open-api/v1/agents/ghost_key").mock(
            return_value=httpx.Response(
                200,
                json={
                    "code": 4081,
                    "message": "ws_agent_not_found",
                    "data": None,
                },
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.agents.retrieve("ghost_key")
        assert exc.value.code == 4081
    await client.close()


@pytest.mark.asyncio
async def test_create_invalid_params_raises() -> None:
    """4015 invalid_params（config 与 agent_type 不匹配）。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/agents").mock(
            return_value=httpx.Response(
                200,
                json={
                    "code": 4015,
                    "message": "invalid_params",
                    "data": None,
                },
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.agents.create(
                title="x",
                agent_type="webhook",
                config=DifyConfig(  # 故意用错 config 类型
                    base_url="https://api.dify.ai",
                    api_key="sk-x",
                    file_upload_method="upload_to_dify",
                ),
            )
        assert exc.value.code == 4015
    await client.close()


@pytest.mark.asyncio
async def test_update_emoo_user_id_injected() -> None:
    """OAuth 模式下 agent 操作注入 Emoo-User-Id（越权防护不漏路径）。

    API Key 模式自动继承绑定用户、不需要 Emoo-User-Id——OAuth 模式才是注入
    越权防护的核心场景。
    """
    client = _oauth_client()
    with respx.mock(base_url=BASE_URL) as router:
        _mock_token(router)
        route = router.patch("/open-api/v1/agents/somekey").mock(
            return_value=httpx.Response(200, json=_envelope(_agent()))
        )
        await client.agents.update("somekey", title="x")

        headers = route.calls.last.request.headers
        assert headers["Emoo-User-Id"] == DEFAULT_USER_ID
        assert headers["Authorization"] == "Bearer tok_abc"
    await client.close()


# --------------------------------------------------------------------------
# POST /agents/pin（置顶偏好，swagger v1.3.0 / 首页外皮新增）
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_pin_sends_agent_key() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/agents/pin").mock(
            return_value=httpx.Response(200, json=_envelope(True))
        )
        assert await client.agents.pin("agent_xxx") is True
        assert _body_of(route) == {"ws_agent_key": "agent_xxx"}
    await client.close()


@pytest.mark.asyncio
async def test_unpin_sends_null() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/agents/pin").mock(
            return_value=httpx.Response(200, json=_envelope(True))
        )
        assert await client.agents.pin(None) is True
        assert _body_of(route) == {"ws_agent_key": None}
    await client.close()


@pytest.mark.asyncio
async def test_pin_empty_string_normalized_to_null() -> None:
    """契约：null/空字符串均为取消置顶——空串归一为 null。"""
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        route = router.post("/open-api/v1/agents/pin").mock(
            return_value=httpx.Response(200, json=_envelope(True))
        )
        await client.agents.pin("")
        assert _body_of(route) == {"ws_agent_key": None}
    await client.close()


@pytest.mark.asyncio
async def test_pin_unknown_agent_4092() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.post("/open-api/v1/agents/pin").mock(
            return_value=httpx.Response(
                200,
                json={
                    "code": 4092,
                    "message": "invalid_open_api_ws_agent_key",
                    "data": None,
                },
            )
        )
        with pytest.raises(EmooError) as exc:
            await client.agents.pin("ghost_agent")
        assert exc.value.code == 4092
    await client.close()
