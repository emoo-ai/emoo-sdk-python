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

## 应用负责的部分

1. 用服务端生成的随机标识绑定浏览器和登录事务，原子取出并删除。浏览器只接收不透明会话标识，Cookie 设置 Secure、HttpOnly 及适合回调的 SameSite。禁止任意回跳地址。登录后轮换本地会话 ID。
2. finish 校验 state、时效、PKCE 换码、RS256 签名、签发者、受众和在线身份。只用登录时可调用 verify(access_token) 获取当前身份，userinfo 取展示信息。按部署、工作区和 open_id 关联本地用户。
3. 每个受保护请求重新检查身份。user 还会校验 API 部署与工作区，返回仅供本次请求使用的视图。不要跨请求缓存。验证失败或服务不可用时拒绝访问。应用自身的对象权限继续独立校验。
4. 在 expires_at 前串行刷新，调用 refresh(refresh_token) 后核对新旧 sid、open_id、workspace_id 一致，再原子替换整组令牌。刷新失败重新登录。令牌仅存于服务端，禁止写日志。
5. 本地退出清除本地会话。收到 EMOO 后台退出通知，先验签，再按应用、sid 撤销所有对应会话并按 jti 去重。保留撤销标记防止并发登录或刷新重新激活。仅处理成功后返回 200 或 204。

若已有 Template，继续使用其登录路由和会话存储。不要在同一应用启用两个相互独立的登录流程。
