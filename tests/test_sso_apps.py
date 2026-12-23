import base64
import hashlib
from urllib.parse import parse_qsl, urlsplit

import pytest
import respx

from emoo import Emoo, EmooError
from emoo.sso_apps import ProvisionedSsoApp, SsoAppBinding
from .helpers import BASE_URL, body_of, envelope


TARGET = dict(workspace_id=7, project_id="orders", environment="demo")
DOMAIN = "orders.example.com"
REQUEST = dict(TARGET, domain=DOMAIN, code_verifier="v" * 43)
BINDING = dict(TARGET, app_id=23, client_id="login-client", is_active=True, approved_by_open_id="ou_admin",
               redirect_uris=[f"https://{DOMAIN}/api/me/callback"],
               backchannel_logout_uri=f"https://{DOMAIN}/api/me/backchannel-logout")


@pytest.fixture
async def app():
    async with Emoo(BASE_URL, "initializer", "oauth-secret") as api, respx.mock(base_url=BASE_URL + "/open-api/v1") as r:
        r.get("/auth/token").respond(json=envelope({"access_token": "app-token"}))
        yield api.sso_apps, r


async def test_approve_provision_retry_and_query(app):
    apps, r = app
    approval = apps.begin(**TARGET, domain=DOMAIN, authorize_base_url="https://console.example.com")
    url = urlsplit(approval.url)
    assert (url.scheme, url.netloc, url.path) == ("https", "console.example.com", "/sso/provision")
    verifier = approval.code_verifier
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    query = dict(TARGET, workspace_id="7")
    assert dict(parse_qsl(url.query)) == dict(query, domain=DOMAIN, client_id="initializer", code_challenge=challenge)
    assert verifier not in repr(approval) and verifier not in approval.url
    assert not r.calls

    body = dict(REQUEST, code_verifier=verifier)
    create = r.post("/sso/app").respond(json=envelope(dict(BINDING, client_secret="login-secret")))
    first = await apps.provision(**body)
    assert body_of(create) == body and not create.calls.last.request.url.query
    assert isinstance(first, ProvisionedSsoApp) and first.client_secret == "login-secret"
    assert first.model_dump() == BINDING
    assert "login-secret" not in repr(first) + str(first) + first.model_dump_json()

    create.respond(json=envelope(BINDING))
    retry = await apps.provision(**body)
    assert retry.client_secret is None and retry.model_dump() == BINDING
    actual = dict(BINDING, approved_by_open_id=None, is_active=False, backchannel_logout_uri="")
    get = r.get("/sso/app", params=query).respond(json=envelope(actual))
    binding = await apps.get(**TARGET)
    assert isinstance(binding, SsoAppBinding) and not hasattr(binding, "client_secret")
    assert binding.model_dump() == actual
    for call in [*create.calls, *get.calls]:
        assert call.request.headers["Authorization"] == "Bearer app-token"
        assert "Emoo-User-Id" not in call.request.headers


async def test_call_rejects_user_credentials_and_verifier_in_query():
    async with Emoo(BASE_URL, "client", "secret") as api, Emoo(BASE_URL, api_key="emoo_fixed") as key, respx.mock() as r:
        with pytest.raises(ValueError):
            _ = key.sso_apps
        for client in (api.as_user("ou_admin"), key):
            with pytest.raises(ValueError):
                await client.call("provisionSsoApp", body=REQUEST)
            with pytest.raises(ValueError):
                await client.call("getSsoAppBinding", query=TARGET)
        for operation in ("provisionSsoApp", "getSsoAppBinding"):
            with pytest.raises(ValueError):
                await api.call(operation, query=REQUEST)
        assert not r.calls


@pytest.mark.parametrize("status, code", [(403, 403), (409, 409), (200, 4220), (200, 4224)])
async def test_provision_preserves_http_and_business_errors(app, status, code):
    apps, r = app
    route = r.post("/sso/app").respond(status, json=envelope(None, code))
    with pytest.raises(EmooError) as exc:
        await apps.provision(**REQUEST)
    assert (exc.value.status_code, exc.value.code) == (status, code)
    assert route.call_count == 1


@pytest.mark.parametrize("change", [dict(workspace_id=8), dict(project_id="other"), dict(environment="prod"),
                                     dict(redirect_uris=["https://other.example.com/api/me/callback"]),
                                     dict(backchannel_logout_uri="")])
async def test_reject_other_binding(app, change):
    apps, r = app
    other = dict(BINDING, **change)
    if change.keys() & TARGET.keys():
        r.get("/sso/app").respond(json=envelope(other))
        with pytest.raises(ValueError):
            await apps.get(**TARGET)
    r.post("/sso/app").respond(json=envelope(dict(other, client_secret="login-secret")))
    with pytest.raises(ValueError) as exc:
        await apps.provision(**REQUEST)
    assert "login-secret" not in str(exc.value)


@pytest.mark.parametrize("domain", ["*.example.com", "https://orders.example.com", "orders.example.com/path"])
async def test_invalid_domain_cannot_produce_approval_link(domain):
    async with Emoo(BASE_URL, "client", "secret") as api:
        with pytest.raises(ValueError):
            api.sso_apps.begin(**TARGET, domain=domain)


async def test_invalid_verifier_stays_local():
    async with Emoo(BASE_URL, "client", "secret") as api, respx.mock() as r:
        with pytest.raises(ValueError) as exc:
            await api.sso_apps.provision(**TARGET, domain=DOMAIN, code_verifier="invalid-secret")
        assert "invalid-secret" not in str(exc.value) and not r.calls
