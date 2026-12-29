"""只向配置的部署发送凭证。共享连接和应用 token，不共享用户身份。"""

import asyncio
import time
import warnings
from typing import Any

import httpx

from .dev_gateway import DevGatewayAPI
from ._base import EmooError, OAUTH_TOKEN_PATH, OAUTH_TOKEN_TTL_FALLBACK


def deployment(url: str, *, allow_http: bool = False) -> str:
    parsed = httpx.URL(url)
    if (not parsed.host or parsed.scheme not in {"https", "http"} or parsed.userinfo
            or parsed.query or parsed.fragment or parsed.path.rstrip("/").endswith("/open-api/v1")):
        raise ValueError("请填写 EMOO 部署根地址，不含凭证、查询参数或 /open-api/v1")
    if parsed.scheme == "http" and parsed.host not in {"localhost", "127.0.0.1", "::1"}:
        if not allow_http:
            raise ValueError("非本地 SSO 请使用 HTTPS")
        warnings.warn(
            "EMOO Open API 配置了 HTTP，凭证和业务数据将明文传输。仅在可信隔离网络使用，公网请改用 HTTPS。",
            RuntimeWarning, stacklevel=3,
        )
    return str(parsed).rstrip("/")


class PrivateQueryTransport(httpx.AsyncHTTPTransport):
    """v1 用 GET 换 token。在 httpx 记录请求或构造异常之前移除查询串。"""

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        try:
            return await super().handle_async_request(request)
        finally:
            if request.url.query:
                request.url = request.url.copy_with(query=None)


async def _omit_cookie(request: httpx.Request) -> None:
    # 共享连接可能收到网关设置的 Cookie，不能带入下一个用户的请求。
    request.headers.pop("Cookie", None)


def http_client(base_url: str = "", timeout: float = 30) -> httpx.AsyncClient:
    return httpx.AsyncClient(base_url=base_url, timeout=timeout, trust_env=False,
                             transport=PrivateQueryTransport(trust_env=False),
                             event_hooks={"request": [_omit_cookie]})


def unpack(response: httpx.Response) -> Any:
    if response.status_code == 204:
        return None
    try:
        body = response.json()
    except ValueError:
        body = None
    if not isinstance(body, dict) or not response.is_success or body.get("code") != 200:
        error = body if isinstance(body, dict) else {}
        raise EmooError(error.get("code", "http_error"),
                        error.get("message") or f"HTTP {response.status_code}，请检查部署地址和响应",
                        response.status_code, error.get("data"))
    return body.get("data")


class Session:
    """宿主适配用的共享连接。每次调用显式传入已验证身份。"""

    def __init__(self, base_url: str, client_id: str | None, client_secret: str | None,
                 api_key: str | None, timeout: float):
        self.base_url = deployment(base_url, allow_http=True)
        if api_key is not None:
            if not api_key.startswith("emoo_"):
                raise ValueError("请使用以 emoo_ 开头的固定用户 API Key")
            if client_id is not None or client_secret is not None:
                raise ValueError("API Key 和 OAuth 应二选一")
        elif not (client_id and client_id.strip() and client_secret and client_secret.strip()):
            raise ValueError("需要 API Key 或完整的 OAuth client_id 和 client_secret")
        self.api_key = api_key
        self._id = client_id
        self._secret = client_secret
        self._lock = asyncio.Lock()
        self.token = ""
        self.expires = 0.0
        self.http = http_client(self.base_url, timeout)
        self.dev_gateway = DevGatewayAPI(self._gateway_request)

    async def _gateway_request(self, method, path, *, headers=None, json=None):
        if self.api_key:
            raise ValueError("开发网关需要 OAuth 应用凭证")
        return unpack(await self._send(method, path, headers or {}, json=json))

    async def request(self, method, path, user, **kwargs):
        return unpack(await self.send(method, path, user, **kwargs))

    async def close(self):
        await self.http.aclose()

    async def bearer(self) -> str:
        if self.api_key:
            return self.api_key
        async with self._lock:
            now = time.monotonic()
            if self.token and now < self.expires:
                return self.token
            data = unpack(await self.http.get(OAUTH_TOKEN_PATH, params={
                "grant_type": "client_credentials", "client_id": self._id, "client_secret": self._secret,
            }))
            ttl = int(data.get("expires_in", OAUTH_TOKEN_TTL_FALLBACK))
            self.token = data["access_token"]
            self.expires = now + ttl - min(60, ttl / 10)
            return self.token

    async def send(self, method: str, path: str, user: str | None, *, stream: bool = False,
                   params=None, json=None, timeout: float | None = None) -> httpx.Response:
        if self.api_key and user is not None:
            raise ValueError("API Key 已绑定用户")
        if not self.api_key and path == "/open-api/v1/ws-user/admin":
            raise ValueError("设置工作区管理员需要当前工作区创建人本人创建且绑定自己的 API Key")
        if not self.api_key and path in {
            "/open-api/v1/ws-user/reset-password", "/open-api/v1/ws-user/batch-reset-password",
        }:
            raise ValueError("重置密码需要私有化平台管理员本人创建且绑定自己的 API Key")
        if path == "/open-api/v1/chat/agent-messages" and (self.api_key or user):
            raise ValueError("Agent 主动推送请使用未绑定用户的 OAuth 应用客户端")
        if path == "/open-api/v1/sso/app":
            if self.api_key or user:
                raise ValueError("SSO 开通需要未绑定用户的 OAuth 应用客户端")
            if params and (method != "GET" or set(params) - {"workspace_id", "project_id", "environment"}):
                raise ValueError("SSO 开通校验串只能通过 POST 请求体提交")
            deployment(self.base_url)
        if not self.api_key and not user and path not in {
            "/open-api/v1/sso/app",
            "/open-api/v1/chat/agent-messages", "/open-api/v1/workspace", "/open-api/v1/message", "/open-api/v1/message/batch",
            "/open-api/v1/message/status", "/open-api/v1/message/status/query",
        } and not path.startswith("/open-api/v1/wecom/"):
            raise ValueError("此接口需要用户身份，请使用 as_user(open_id)")
        headers = {"Emoo-User-Id": user} if user else {}
        return await self._send(method, path, headers, stream=stream, params=params, json=json, timeout=timeout)

    async def _send(self, method, path, headers, *, stream=False, params=None, json=None, timeout=None):
        if not path.startswith("/open-api/v1/") or any(part in (".", "..") for part in path.split("/")):
            raise ValueError("仅允许当前部署的 Open API 路径")
        token = await self.bearer()
        headers = {**headers, "Authorization": f"Bearer {token}"}
        options = {} if timeout is None else {"timeout": timeout}
        req = self.http.build_request(method, path, headers=headers, params=params, json=json, **options)
        resp = await self.http.send(req, stream=stream)
        if resp.status_code == 401 and self.token == token:
            self.expires = 0
        if not resp.is_success:
            try:
                await resp.aread()
                unpack(resp)
            finally:
                await resp.aclose()
        return resp
