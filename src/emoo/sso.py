"""可选登录协议。应用保存一次性登录事务、管理会话和处理退出通知。"""

import base64
import hashlib
import os
import secrets
import time
from dataclasses import dataclass, field
from urllib.parse import urlencode

import httpx
import jwt

from . import Emoo, UserAPI
from ._http import deployment, http_client

LOGOUT_EVENT = "http://schemas.openid.net/event/backchannel-logout"


class SsoError(Exception):
    """登录、在线验证或退出通知校验失败。不得沿用未经确认的身份。

    code 是平台返回的错误标识，如 invalid_credentials。平台没有返回时为 None。
    """

    def __init__(self, message: str, code: str | None = None):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Login:
    url: str
    state: str
    verifier: str = field(repr=False)
    expires_at: float


@dataclass(frozen=True)
class Identity:
    open_id: str
    workspace_id: int
    sid: str = field(repr=False)
    roles: tuple[str, ...]


@dataclass(frozen=True)
class Tokens:
    identity: Identity
    access_token: str = field(repr=False)
    refresh_token: str | None = field(repr=False)
    expires_at: int


def _error_code(response: httpx.Response) -> str | None:
    try:
        code = response.json()["error"]
    except (ValueError, KeyError, TypeError):
        return None
    return code if isinstance(code, str) else None


def _object(response: httpx.Response) -> dict:
    if response.status_code != 200:
        raise SsoError(f"SSO 请求失败，HTTP {response.status_code}", _error_code(response))
    try:
        data = response.json()
    except ValueError as exc:
        raise SsoError("SSO 响应不是 JSON") from exc
    if not isinstance(data, dict):
        raise SsoError("SSO 响应格式错误")
    return data


def _text(data: dict, key: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value.strip():
        raise SsoError(f"缺少有效的 {key}")
    return value


class EmooSSO:
    def __init__(self, base_url: str, client_id: str, client_secret: str, redirect_uri: str,
                 *, issuer: str | None = None, authorize_base_url: str | None = None):
        if not (client_id and client_secret):
            raise ValueError("需要独立的 SSO 应用凭证")
        self.base_url = deployment(base_url)
        self.issuer = (issuer or self.base_url).rstrip("/")
        self._authorize = deployment(authorize_base_url or self.issuer)
        self.client_id = client_id
        self._secret = client_secret
        deployment(redirect_uri)
        self.redirect_uri = redirect_uri
        self._http = http_client(self.base_url, timeout=10)
        self._keys = {}
        self._until = 0.0

    @classmethod
    def from_env(cls):
        return cls(os.environ["EMOO_BASE_URL"], os.environ["EMOO_SSO_CLIENT_ID"],
                   os.environ["EMOO_SSO_CLIENT_SECRET"], os.environ["EMOO_SSO_REDIRECT_URI"],
                   issuer=os.getenv("EMOO_SSO_ISSUER"),
                   authorize_base_url=os.getenv("EMOO_SSO_AUTHORIZE_BASE_URL"))

    def begin(self) -> Login:
        """仅重定向到 url。服务端把 Login 与发起登录的浏览器绑定并一次性消费。"""
        state = secrets.token_urlsafe(32)
        verifier = secrets.token_urlsafe(48)
        digest = hashlib.sha256(verifier.encode()).digest()
        challenge = base64.urlsafe_b64encode(digest).decode().rstrip("=")
        query = urlencode(dict(response_type="code", client_id=self.client_id,
                               redirect_uri=self.redirect_uri, scope="openid", state=state,
                               code_challenge=challenge, code_challenge_method="S256"))
        return Login(f"{self._authorize}/sso/authorize?{query}", state, verifier, time.time() + 600)

    async def finish(self, login: Login, *, code: str, state: str) -> Tokens:
        if (not code or not state or not state.isascii() or time.time() >= login.expires_at
                or not secrets.compare_digest(login.state, state)):
            raise SsoError("登录事务无效或过期")
        return await self._tokens("token", grant_type="authorization_code", code=code,
                                  redirect_uri=self.redirect_uri, code_verifier=login.verifier)

    async def password_login(self, username: str, password: str, *, client_ip: str | None = None) -> Tokens:
        """用 EMOO 账号密码登录，供必须使用自有登录页的应用。能跳转登录时优先用 begin 和 finish。

        需管理员为应用开启密码登录，未开启时 SsoError.code 为 unauthorized_client。
        client_ip 是最终用户的真实 IP，拿不准时不传。密码不得写入日志或保存。
        """
        fields = dict(username=username, password=password)
        if client_ip:
            fields["client_ip"] = client_ip
        return await self._tokens("password_login", **fields)

    async def refresh(self, refresh_token: str) -> Tokens:
        """用返回的新凭证原子替换旧凭证，调用方应串行刷新同一会话。"""
        return await self._tokens("token", grant_type="refresh_token", refresh_token=refresh_token)

    async def _post(self, path: str, **fields) -> dict:
        return _object(await self._http.post("/sso/v1/" + path, data={
            "client_id": self.client_id, "client_secret": self._secret, **fields,
        }))

    async def _tokens(self, path: str, **fields) -> Tokens:
        data = await self._post(path, **fields)
        token = _text(data, "access_token")
        identity, exp = await self._verify(token)
        return Tokens(identity, token, data.get("refresh_token"), exp)

    async def _decode(self, token: str, *, logout: bool = False) -> dict:
        try:
            header = jwt.get_unverified_header(token)
            kid = _text(header, "kid")
            if header.get("alg") != "RS256" or header.get("typ") != ("logout+jwt" if logout else "JWT"):
                raise SsoError("令牌类型或签名算法错误")
            if kid not in self._keys or time.monotonic() >= self._until:
                jwks = _object(await self._http.get("/sso/v1/.well-known/jwks.json"))
                self._keys = {j["kid"]: jwt.PyJWK(j).key for j in jwks["keys"]
                              if j.get("kty") == "RSA" and j.get("use", "sig") == "sig"}
                self._until = time.monotonic() + 300
            claims = jwt.decode(token, self._keys[kid], algorithms=["RS256"],
                                audience=self.client_id, issuer=self.issuer,
                                options={"require": ["iss", "aud", "iat", "exp", "sid"]})
        except (jwt.PyJWTError, KeyError, TypeError, ValueError, AttributeError) as exc:
            raise SsoError("SSO 令牌验签失败") from exc
        _text(claims, "sid")
        return claims

    async def _verify(self, token: str) -> tuple[Identity, int]:
        claims = await self._decode(token)
        info = await self._post("introspect", token=token)
        ws = claims.get("ws_id")
        if (info.get("active") is not True or type(ws) is not int or type(info.get("ws_id")) is not int
                or any(info.get(k) != claims.get(k) for k in ("sid", "sub", "ws_id"))):
            raise SsoError("会话已失效或身份不匹配")
        roles = info.get("roles", [])
        if not isinstance(roles, list) or not all(isinstance(r, str) for r in roles):
            raise SsoError("角色格式错误")
        return Identity(_text(claims, "sub"), ws, claims["sid"], tuple(roles)), int(claims["exp"])

    async def verify(self, access_token: str) -> Identity:
        """每次受保护请求在线确认登录状态和最新角色。"""
        identity, _ = await self._verify(access_token)
        return identity

    async def user(self, api: Emoo, access_token: str) -> UserAPI:
        """对同一部署、同一工作区建立当前请求的 Open API 用户视图。"""
        if api._session.base_url != self.base_url:
            raise SsoError("SSO 和 Open API 部署不一致")
        identity = await self.verify(access_token)
        if (await api.workspace.get()).workspace_id != identity.workspace_id:
            raise SsoError("SSO 和 Open API 工作区不一致")
        return api.as_user(identity.open_id)

    async def userinfo(self, access_token: str) -> dict:
        return _object(await self._http.get("/sso/v1/userinfo", headers={
            "Authorization": f"Bearer {access_token}",
        }))

    async def verify_logout(self, logout_token: str) -> dict:
        """调用方按 jti 去重并撤销对应 sid 的本地会话。"""
        claims = await self._decode(logout_token, logout=True)
        _text(claims, "jti")
        events = claims.get("events")
        if "nonce" in claims or not isinstance(events, dict) or events.get(LOGOUT_EVENT) != {}:
            raise SsoError("无效退出通知")
        return claims

    async def close(self):
        await self._http.aclose()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        await self.close()
