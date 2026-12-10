"""Tests for emoo.workspace (工作区品牌展示信息)."""

import time
from typing import Any

import httpx
import pytest
import respx

from emoo import Emoo, EmooError
from emoo.workspace import WorkspaceInfo

BASE_URL = "https://emoo.test"
DEFAULT_USER_ID = "ou_test_user"


def _client() -> Emoo:
    client = Emoo(base_url=BASE_URL, client_id="cid", client_secret="csecret", user_id=DEFAULT_USER_ID)
    client._session.token = "tok_fixed"
    client._session.expires = time.monotonic() + 3600
    return client


def _envelope(data: Any, code: int = 200) -> dict[str, Any]:
    return {"code": code, "message": "success", "data": data}


@pytest.mark.asyncio
async def test_get_workspace_info() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.get("/open-api/v1/workspace").mock(
            return_value=httpx.Response(
                200,
                json=_envelope(
                    {
                        "workspace_id": 1,
                        "company_name": "某某科技有限公司",
                        "logo_url": "https://oss.example.com/logo.png?sig=...",
                        "logo_url_large": None,
                        "primary_color": "#7C5CFC",
                    }
                ),
            )
        )
        info = await client.workspace.get()

        assert isinstance(info, WorkspaceInfo)
        assert info.workspace_id == 1
        assert info.company_name == "某某科技有限公司"
        assert info.logo_url_large is None
        assert info.primary_color == "#7C5CFC"
    await client.close()


@pytest.mark.asyncio
async def test_get_workspace_invalid_user() -> None:
    client = _client()
    with respx.mock(base_url=BASE_URL) as router:
        router.get("/open-api/v1/workspace").mock(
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
            await client.workspace.get()
        assert exc.value.code == 4084
        assert exc.value.status_code == 401
    await client.close()
