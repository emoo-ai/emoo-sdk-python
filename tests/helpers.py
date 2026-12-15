import json, time
from typing import Any

import httpx

from emoo import Emoo, describe

BASE_URL = "https://emoo.test"
DEFAULT_USER_ID = "ou_test_user"


def make_emoo(*, base_url: str = BASE_URL) -> Emoo:
    """预填 token 的 Emoo——不触发 token 端点。"""
    client = Emoo(base_url=base_url, client_id="cid", client_secret="csecret", user_id=DEFAULT_USER_ID)
    client._session.token = "tok_fixed"
    client._session.expires = time.monotonic() + 3600
    return client


def envelope(data: Any, code: int = 200) -> dict[str, Any]:
    return {"code": code, "message": "success", "data": data}


def search_example(status: int, name: str) -> httpx.Response:
    """用随包 searchDocs 契约中的示例构造模拟响应。"""
    response = describe("searchDocs")["operation"]["responses"][str(status)]
    example = response["content"]["application/json"]["examples"][name]
    return httpx.Response(status, json=example["value"])


def body_of(target: Any) -> dict[str, Any]:
    """respx route → 最后一次请求的 body dict；单个 call → 该请求的 body。"""
    if hasattr(target, "calls"):
        target = target.calls.last
    return json.loads(target.request.read().decode())
