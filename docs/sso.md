# 将已有应用接入 EMOO 登录

用带 `[sso]` 的 SDK 安装选项。在 EMOO 配置 SSO 应用、精确回调地址和退出通知地址。登录与 Open API 使用不同凭证。

| 变量 | 用途 |
| --- | --- |
| EMOO_BASE_URL | 服务端访问部署的根地址 |
| EMOO_SSO_CLIENT_ID、EMOO_SSO_CLIENT_SECRET | 登录应用凭证 |
| EMOO_SSO_REDIRECT_URI | 本应用固定回调 URL |
| EMOO_SSO_ISSUER | 可选，前后端分离时填写部署实际签发者 |
| EMOO_SSO_AUTHORIZE_BASE_URL | 可选，浏览器可访问的 EMOO 前端地址 |
| EMOO_CLIENT_ID、EMOO_CLIENT_SECRET | 仅在需要调用 Open API 时配置 |

下面示意如何接入已有路由。store 和 redirect 由宿主框架提供。服务启动时创建客户端，关闭时分别 await close()。

```python
from emoo import Emoo
from emoo.sso import EmooSSO

api = Emoo.from_env()
sso = EmooSSO.from_env()

async def start(browser):
    login = sso.begin()
    await store.save_login(browser, login.state, login, ttl=600)
    return redirect(login.url)

async def callback(browser, code, state):
    login = await store.consume_login(browser, state)
    if login is None:
        raise PermissionError("请重新登录")
    tokens = await sso.finish(login, code=code, state=state)
    return await store.rotate_session(browser, tokens)

async def search(session, keyword):
    user = await sso.user(api, session.access_token)
    return await user.search(keyword)

async def logout_notice(logout_token):
    claims = await sso.verify_logout(logout_token)
    await store.revoke_once(claims["iss"], claims["aud"], claims["sid"], claims["jti"])
```

## 开通工作区 SSO 应用

初始化服务端使用未绑定用户的工作区 OAuth 客户端。开通本身只需要基础 SDK。请先核对目标部署和工作区，使用固定的项目标识、环境和受信任的 HTTPS 域名。已有应用可用 `await api.sso_apps.get(**target)` 查询真实登记地址、启用状态及授权人。旧平台仍可手工配置。

```python
from emoo import Emoo

target = dict(workspace_id=52, project_id="orders", environment="demo")
domain = "orders.example.com"
async with Emoo.from_env() as api:
    if (await api.workspace.get()).workspace_id != target["workspace_id"]:
        raise ValueError("请核对工作区")
    approval = api.sso_apps.begin(**target, domain=domain)
    # 由宿主仅展示 approval.url，等待管理员明确确认。校验串保留在服务端。
    await wait_for_admin(approval.url)
    app = await api.sso_apps.provision(**target, domain=domain, code_verifier=approval.code_verifier)
    if app.client_secret is not None:
        await save_new_credentials(app.client_id, app.client_secret)
```

`wait_for_admin` 和 `save_new_credentials` 由宿主实现。前后端分域时为 `begin` 传入可信的 `authorize_base_url`。管理员授权后 10 分钟内领取。登录和退出分别登记 `https://orders.example.com/api/me/callback` 和 `https://orders.example.com/api/me/backchannel-logout`。只有首次创建返回密钥，避免记录原始响应。响应丢失先查询，重试不会补发密钥，请由管理员决定是否重置。不要用空值覆盖已有配置。

`app.approved_by_open_id` 仅用于管理员明确同意的管理操作，实际权限由平台逐次检查。授权人离开工作区时可能为空。不得用它代替业务请求的用户身份。通过 `EmooError.status_code` 和 `EmooError.code` 区分无权访问或未绑定（403）、配置冲突（409）、校验失败或过期（4220）和管理员权限失效（4224）。不要在这些情况下自动改绑应用。

## 应用负责的部分

1. 用服务端生成的随机标识绑定浏览器和登录事务，原子取出并删除。浏览器只接收不透明会话标识，Cookie 设置 Secure、HttpOnly 及适合回调的 SameSite。禁止任意回跳地址。登录后轮换本地会话 ID。
2. finish 校验 state、时效、PKCE 换码、RS256 签名、签发者、受众和在线身份。只用登录时可调用 verify(access_token) 获取当前身份，userinfo 取展示信息。按部署、工作区和 open_id 关联本地用户。
3. 每个受保护请求重新检查身份。user 还会校验 API 部署与工作区，返回仅供本次请求使用的视图。不要跨请求缓存。验证失败或服务不可用时拒绝访问。应用自身的对象权限继续独立校验。
4. 在 expires_at 前串行刷新，调用 refresh(refresh_token) 后核对新旧 sid、open_id、workspace_id 一致，再原子替换整组令牌。刷新失败重新登录。令牌仅存于服务端，禁止写日志。
5. 本地退出清除本地会话。收到 EMOO 后台退出通知，先验签，再按应用、sid 撤销所有对应会话并按 jti 去重。保留撤销标记防止并发登录或刷新重新激活。仅处理成功后返回 200 或 204。

若应用已有登录路由和会话存储，请沿用现有流程，避免在同一应用启用两套独立的登录机制。
