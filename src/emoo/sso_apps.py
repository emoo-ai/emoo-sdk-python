"""工作区 SSO 应用开通。无需安装登录协议的可选依赖。"""

import base64
import hashlib
import re
import secrets
from dataclasses import dataclass, field
from urllib.parse import urlencode

from pydantic import BaseModel, ConfigDict, Field

from ._http import deployment

_PATH = "/open-api/v1/sso/app"


@dataclass(frozen=True)
class SsoAppApproval:
    """只向管理员展示 url，对应的 code_verifier 留在发起开通的服务端。"""

    url: str
    code_verifier: str = field(repr=False)


class _Target(BaseModel):
    model_config = ConfigDict(strict=True, hide_input_in_errors=True)

    workspace_id: int = Field(gt=0, le=2**63 - 1)
    project_id: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{0,63}$")
    environment: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{0,31}$")


class _Application(_Target):
    domain: str = Field(max_length=253, pattern=r"^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")


class SsoAppBinding(_Target):
    app_id: int
    client_id: str = Field(min_length=1)
    is_active: bool
    redirect_uris: list[str]
    backchannel_logout_uri: str
    approved_by_open_id: str | None


class ProvisionedSsoApp(SsoAppBinding):
    """仅首次创建时有密钥，必须显式读取后交给密钥存储。"""

    client_secret: str | None = Field(default=None, min_length=1, repr=False, exclude=True)


class SsoAppsAPI:
    def __init__(self, request_fn, base_url: str, client_id: str):
        self._request = request_fn
        self._base_url = deployment(base_url)
        self._client_id = client_id

    def begin(self, *, workspace_id: int, project_id: str, environment: str, domain: str,
              authorize_base_url: str | None = None) -> SsoAppApproval:
        """生成主站确认链接。authorize_base_url 只能来自可信的部署配置。"""
        app = _Application(workspace_id=workspace_id, project_id=project_id, environment=environment, domain=domain)
        verifier = secrets.token_urlsafe(32)
        digest = hashlib.sha256(verifier.encode()).digest()
        challenge = base64.urlsafe_b64encode(digest).decode().rstrip("=")
        query = urlencode(dict(**app.model_dump(), client_id=self._client_id, code_challenge=challenge))
        return SsoAppApproval(f"{deployment(authorize_base_url or self._base_url)}/sso/provision?{query}", verifier)

    async def get(self, *, workspace_id: int, project_id: str, environment: str) -> SsoAppBinding:
        """查询当前登记信息。没有绑定或无权访问时由服务端返回 403。"""
        target = _Target(workspace_id=workspace_id, project_id=project_id, environment=environment)
        raw = await self._request("GET", _PATH, params=target.model_dump())
        binding = SsoAppBinding.model_validate(raw)
        _check_target(binding, target)
        return binding

    async def provision(self, *, workspace_id: int, project_id: str, environment: str, domain: str,
                        code_verifier: str) -> ProvisionedSsoApp:
        """管理员确认后领取。重试仅返回绑定，HTTP 409 表示已有配置冲突。"""
        app = _Application(workspace_id=workspace_id, project_id=project_id, environment=environment, domain=domain)
        if not re.fullmatch(r"[A-Za-z0-9._~-]{43,128}", code_verifier):
            raise ValueError("SSO 开通校验串格式错误")
        raw = await self._request("POST", _PATH, json=dict(**app.model_dump(), code_verifier=code_verifier))
        binding = ProvisionedSsoApp.model_validate(raw)
        _check_target(binding, app)
        if (binding.redirect_uris != [f"https://{domain}/api/me/callback"]
                or binding.backchannel_logout_uri != f"https://{domain}/api/me/backchannel-logout"):
            raise ValueError("SSO 回调地址与授权域名不符")
        return binding


def _check_target(binding: SsoAppBinding, target: _Target) -> None:
    if (binding.workspace_id != target.workspace_id or binding.project_id != target.project_id
            or binding.environment != target.environment):
        raise ValueError("SSO 绑定与请求的工作区、项目或环境不符")
