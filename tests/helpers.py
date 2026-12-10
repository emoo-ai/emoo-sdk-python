import json, time
from typing import Any
from emoo import Emoo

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


def body_of(target: Any) -> dict[str, Any]:
    """respx route → 最后一次请求的 body dict；单个 call → 该请求的 body。"""
    if hasattr(target, "calls"):
        target = target.calls.last
    return json.loads(target.request.read().decode())
