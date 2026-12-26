import base64
import hashlib
import json
import time
from dataclasses import replace
from urllib.parse import parse_qs, urlsplit

import httpx
import jwt
import pytest
import respx
from cryptography.hazmat.primitives.asymmetric import rsa

from emoo import Emoo
from emoo.sso import EmooSSO, LOGOUT_EVENT, SsoError

BASE = "https://emoo.test"
SSO = BASE + "/sso/v1"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
JWK = dict(json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(KEY.public_key())), kid="test", alg="RS256")
ACTIVE = dict(active=True, sub="alice", sid="session", ws_id=7, roles=["工程师"])


def signed(*, typ="JWT", key=KEY, **claims):
    now = int(time.time())
    data = dict(ACTIVE, iss=BASE, aud="sso-client", iat=now, exp=now + 600)
    data.update(claims)
    return jwt.encode(data, key, algorithm="RS256", headers={"kid": "test", "typ": typ})


@pytest.fixture
async def sso():
    async with EmooSSO(BASE, "sso-client", "secret", "https://app.test/callback") as client:
        yield client


def keys(router):
    return router.get(SSO + "/.well-known/jwks.json").respond(200, json={"keys": [JWK]})


async def test_code_pkce_refresh_and_session(sso):
    login = sso.begin()
    params = parse_qs(urlsplit(login.url).query)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(login.verifier.encode()).digest()).decode().rstrip("=")
    assert params["code_challenge"] == [challenge]
    assert params["code_challenge_method"] == ["S256"]
    assert params["state"] == [login.state]
    assert login.verifier not in repr(login)
    with respx.mock() as router:
        keys(router)
        token = signed()
        issue = router.post(SSO + "/token").respond(200, json={
            "access_token": token, "refresh_token": "private-refresh"})
        online = router.post(SSO + "/introspect").respond(200, json=ACTIVE)
        result = await sso.finish(login, code="code", state=login.state)
        assert result.identity.open_id == "alice"
        assert token not in repr(result) and "private-refresh" not in repr(result)
        assert parse_qs(issue.calls.last.request.content.decode())["code_verifier"] == [login.verifier]
        await sso.refresh(result.refresh_token)
        assert parse_qs(issue.calls.last.request.content.decode())["grant_type"] == ["refresh_token"]
        assert online.call_count == 2
        router.get(SSO + "/userinfo").respond(200, json={"sub": "alice"})
        assert (await sso.userinfo(token))["sub"] == "alice"


async def test_password_login_verifies_identity_and_hides_secrets(sso):
    with respx.mock() as router:
        keys(router)
        issue = router.post(SSO + "/password_login").respond(200, json={
            "access_token": signed(), "refresh_token": "private-refresh"})
        online = router.post(SSO + "/introspect").respond(200, json=ACTIVE)
        result = await sso.password_login("13800000000", "p@ss word", client_ip="203.0.113.7")
        assert result.identity.open_id == "alice" and online.called
        assert parse_qs(issue.calls.last.request.content.decode()) == {
            "client_id": ["sso-client"], "client_secret": ["secret"],
            "username": ["13800000000"], "password": ["p@ss word"], "client_ip": ["203.0.113.7"]}
        await sso.password_login("13800000000", "p@ss word")
        assert "client_ip" not in parse_qs(issue.calls.last.request.content.decode())


@pytest.mark.parametrize("status,body,code", [
    (400, {"error": "invalid_credentials", "error_description": "密码错误"}, "invalid_credentials"),
    (429, {"error": "account_locked"}, "account_locked"),
    (404, None, None), (502, ["bad gateway"], None), (400, {"error": {"nested": 1}}, None),
])
async def test_password_login_error_code(sso, status, body, code):
    with respx.mock() as router:
        router.post(SSO + "/password_login").respond(status, json=body)
        with pytest.raises(SsoError) as caught:
            await sso.password_login("13800000000", "private-password")
        assert caught.value.code == code
        assert "private-password" not in str(caught.value)


async def test_state_and_expiry_before_network(sso):
    login = sso.begin()
    with respx.mock() as router:
        for entry, state in [(login, "other"), (replace(login, expires_at=0), login.state)]:
            with pytest.raises(SsoError):
                await sso.finish(entry, code="code", state=state)
        assert not router.calls


@pytest.mark.parametrize("change", [
    {"iss": "https://other.test"}, {"aud": "other"}, {"exp": 1}, {"sid": ""},
    {"typ": "logout+jwt"}, {"key": rsa.generate_private_key(public_exponent=65537, key_size=2048)},
])
async def test_reject_invalid_signature_or_claims(sso, change):
    with respx.mock(assert_all_called=False) as router:
        keys(router)
        with pytest.raises(SsoError):
            await sso.verify(signed(**change))


@pytest.mark.parametrize("change", [
    {"active": False}, {"active": "false"}, {"sid": "other"}, {"sub": "other"},
    {"ws_id": 8}, {"ws_id": None}, {"roles": "admin"},
])
async def test_reject_revoked_or_mismatched_identity(sso, change):
    with respx.mock() as router:
        keys(router)
        router.post(SSO + "/introspect").respond(200, json=dict(ACTIVE, **change))
        with pytest.raises(SsoError):
            await sso.verify(signed())


async def test_bridge_checks_online_status_and_workspace(sso):
    token = signed()
    async with Emoo(BASE, "api-client", "api-secret") as api, respx.mock() as router:
        keys(router)
        online = router.post(SSO + "/introspect").respond(200, json=ACTIVE)
        v1 = BASE + "/open-api/v1"
        router.get(v1 + "/auth/token").respond(200, json={"code": 200, "data": {"access_token": "app"}})
        def ws(number):
            return {"code": 200, "data": dict(workspace_id=number, company_name="Demo", primary_color="#000")}
        workspace = router.get(v1 + "/workspace").respond(200, json=ws(8))
        with pytest.raises(SsoError):
            await sso.user(api, token)
        workspace.respond(200, json=ws(7))
        me = router.get(v1 + "/ws-user/me").respond(200, json={"code": 200, "data": {}})
        await (await sso.user(api, token)).call("getCurrentUser")
        headers = me.calls.last.request.headers
        assert headers["authorization"] == "Bearer app" and headers["Emoo-User-Id"] == "alice"
        online.respond(503)
        with pytest.raises(SsoError):
            await sso.user(api, token)
        assert me.call_count == 1
    async with Emoo("https://other.test", "id", "secret") as other:
        with pytest.raises(SsoError):
            await sso.user(other, token)


async def test_logout_separate_token_type(sso):
    with respx.mock() as router:
        keys(router)
        data = dict(typ="logout+jwt", jti="one", events={LOGOUT_EVENT: {}})
        assert (await sso.verify_logout(signed(**data)))["sid"] == "session"
        for invalid in [signed(), signed(**data, nonce="x"), signed(**dict(data, events={}))]:
            with pytest.raises(SsoError):
                await sso.verify_logout(invalid)


@pytest.mark.parametrize("field", ["base_url", "authorize_base_url", "redirect_uri"])
def test_sso_still_requires_tls_outside_loopback(field):
    kwargs = dict(base_url="https://example.test", client_id="id", client_secret="secret",
                  redirect_uri="https://app.test/callback")
    kwargs[field] = "http://example.test"
    with pytest.raises(ValueError, match="HTTPS"):
        EmooSSO(**kwargs)
