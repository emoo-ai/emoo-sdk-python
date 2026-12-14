---
name: emoo-sdk
description: 在现有 Python 项目接入 EMOO，包括企业搜索、知识库、Base 数据表、单点登录、消息、待办和对话。适用于编写集成代码、核对 EMOO Open API 或排查授权问题。
---

# 在现有项目接入 EMOO

使用项目解释器。先运行 `python -m emoo --version`。缺包时按项目指定的版本从 [官方 Release](https://github.com/emoo-ai/emoo-sdk-python/releases) 或已核实的 [PyPI 项目](https://pypi.org/project/emoo-sdk/) 安装。已有 `emoo` 命令属于独立 CLI。

## 先确定身份

- 公网使用 HTTPS。显式配置的非本地 HTTP 会告警且明文传输凭证，仅适用于可信隔离网络。不要自动降级。非本地 SSO 保持 HTTPS。
- 从部署配置读取 EMOO_BASE_URL（根地址）。固定用户仅配置 EMOO_API_KEY。可信服务配置 EMOO_CLIENT_ID 和 EMOO_CLIENT_SECRET。不要同时配置两组，不打印密钥，不传给浏览器或模型。
- `python -m emoo check` 只读取工作区。仅在获准访问的环境运行。用户操作通过可信会话映射取得 open_id，禁止直接信任请求参数。应用凭证持有者可代表工作区成员，不能交给不受信的插件。
- 已有 EMOO 登录时安装 sso 可选依赖，使用独立 SSO 凭证。EmooSSO.begin() 的 Login 存在服务端并绑定浏览器，回调一次性取出后 finish(login, code=..., state=...)。每次请求用 await sso.user(api, access_token) 取得核验后的用户视图。验证失败就拒绝访问。退出通知用 verify_logout 校验，按 jti 去重、sid 撤销本地会话。应用自行管理 Cookie 和本地权限。

## 按当前安装版本写代码

```python
from emoo import Emoo

async def find(keyword):
    async with Emoo.from_env() as api:  # 固定用户 API Key
        return await api.search.search(keyword=keyword, page_size=5)
```

长驻服务复用根客户端。可信 OAuth 服务按请求使用 api.as_user(verified_open_id)，不要全局保存用户视图。

- 上传并登记文件用 await user.knowledge.upload(path, folder_id=...)。确认目标目录和可见范围。
- 数据表用 user.kb_table_records.list / insert / update。先查真实表和字段，不猜键名。
- 推送用 await api.todos.send(to=open_id, title=title, key=key, source="ERP")。业务键带系统前缀。同工作区同键的所有收件人都会被 resolve(key) 核销。超时后先 status(key)，不要盲目重发。重开用 reopen(key)，批量状态变更和查询用 update_status(thread_keys, status)、query_status(thread_keys)。
- 待办创建、更新和推送建议传带时区的 due_at。新版 EMOO 可同时传 due_has_time=True 表示到点截止（含午夜），False 表示当天结束后截止。直发 work_items.send 用日期或上海时间到分钟的文本区分精度。兼容旧版时省略 due_has_time，直发只传日期。
- 普通对话用 chats.send_message，流式用 chats.stream_message。批量写入检查逐项结果。
- 方法不确定时运行 `python -m emoo schema` 查 operationId，再运行 `python -m emoo schema listRecords` 查看这一项的字段、响应和 python_methods。目录权限缺失时不能推断有权。通用调用示例为 `await user.call("listRecords", body={"table_key": key})`，路径和查询参数分别传 path、query。返回值已经解开 data，HTTP 200 的业务失败也会抛 EmooError。

先用模拟响应验证代码。对真实工作区的发送、写入、删除必须在用户授权范围内执行。汇报时区分模拟验证与实际联调。
