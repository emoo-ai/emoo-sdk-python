# EMOO Python SDK

在已有 Python 项目中接入企业搜索、知识库、Base、待办、对话和单点登录。支持 Python 3.11 及以上的异步服务和脚本。基础包直接依赖 httpx 和 Pydantic，SSO 按需安装。无需启动数据库或安装 CLI。

## 第一次接入

需要 Python 3.11 或更高版本。请在项目虚拟环境中安装。对于已在 [PyPI](https://pypi.org/project/emoo-sdk/) 发布的版本，使用包名 `emoo-sdk`，在 Python 中导入 `emoo`。

```bash
python -m pip install emoo-sdk
python -m emoo schema getWorkspace
```

需要单点登录时运行 `python -m pip install "emoo-sdk[sso]"`。生产项目建议固定已验收的版本。如果目标版本还未同步到 PyPI，或需要离线安装，请从 [GitHub Releases](https://github.com/emoo-ai/emoo-sdk-python/releases) 下载 wheel，对照同版 `SHA256SUMS` 验证后安装。离线部署还需要准备对应 Python 和操作系统的依赖包。

用部署环境或密钥管理服务注入变量。SDK 不读取项目的 .env，也不复用 CLI 的默认账号。

| 用途 | 配置 |
| --- | --- |
| 所有项目 | EMOO_BASE_URL，例如 https://app.emooai.com 或私有化部署根地址 |
| 固定身份脚本 | EMOO_API_KEY，绑定权限适合该任务的用户 |
| 可信后台服务 | EMOO_CLIENT_ID 和 EMOO_CLIENT_SECRET，与 API Key 二选一 |
| 员工登录 | 另配独立 SSO 应用，见[登录指南](https://github.com/emoo-ai/emoo-sdk-python/blob/main/docs/sso.md) |

运行 `python -m emoo check` 验证连接。它只读取工作区并输出 ID 和 SDK 版本。下面的首个脚本使用固定用户 API Key，只打印搜索结果数量。

```python
import asyncio
from emoo import Emoo

async def main():
    async with Emoo.from_env() as api:
        result = await api.search("质量检验标准", page_size=5)
        print(result.total)

asyncio.run(main())
```

## 让开发助手接入

在已有项目根目录选择一个命令。查契约和安装指引均可离线完成。

| 工具 | 命令 | 结果 |
| --- | --- | --- |
| Codex | `python -m emoo skill codex` | 写入项目 .agents/skills/emoo-sdk |
| Claude Code | `python -m emoo skill claude` | 写入项目 .claude/skills/emoo-sdk |
| WorkBuddy | `python -m emoo skill workbuddy` | 生成 emoo-sdk.zip，在技能管理中导入，或直接导入 Release 的技能包 |

升级时若已有不同内容，先检查本地修改，移走旧副本后再生成。也可以直接让助手执行 `python -m emoo schema` 查询当前版本支持的操作。

可以把这句话交给开发助手。

> 在当前项目接入 EMOO。先用 emoo-sdk 的本地契约确认参数。采购单提交时通知审批人，审批完成时核销待办。沿用项目现有账号映射，先用模拟请求写测试，暂时不向真实员工推送。

对象存储直传的连接、连接池等待、读取和写入超时分别为 10、10、120、300 秒。PUT 与表单 POST 均生效，复用已有 HTTP 客户端时只覆盖本次请求。写入超时按数据块之间的等待计算。慢文件解析可用 `await client.kb_files.extract_content(keys, timeout=300)` 单独延长等待。普通 Open API 请求超时保持不变。批量上传会检查凭证数量、唯一性和确认结果，按请求顺序返回。

## 常用操作

长驻服务按部署和凭证复用根客户端，在服务关闭时调用 `await api.close()`。每次请求根据已核验的身份生成用户视图。以下片段在异步函数内执行。

```python
# 可信服务使用 OAuth。verified_open_id 来自服务端已验证的账号映射。
user = api.as_user(verified_open_id)
me = await user.ws_users.me()
page = await user.search("采购流程")
table = await user.kb_table_records.list(table_name="采购订单", page_size=10)
doc = await user.knowledge.upload("采购制度.pdf", folder_id=folder_id)
```

文件上传依次获取凭证、直传存储、确认和登记。单文件会读入内存。请事先确认目录及默认可见范围。多步失败时可通过 kb_files 和 kb_docs 分步排查，登记成功后索引可能仍在更新。

```python
key = f"erp:purchase:{order_id}:{approval_round}"
await api.todos.send(to=approver_open_id, title="采购单待审批", key=key,
                     content="请核对单价和交期", source="ERP", link=order_url)
states = await api.todos.status(key)

# 在 ERP 已完成本轮审批之后执行
receipt = await api.todos.resolve(key)
print(receipt["updated_count"])
```

单条重开用 `await api.todos.reopen(key)`。批量用 `await api.todos.update_status(keys, "resolved")`（重开传 `"reopened"`）和 `await api.todos.query_status(keys)`，一次 1 到 100 个业务键，逐项检查返回结果。

同一工作区同一人同键重推会更新并重新提醒。核销会影响同键的**全部收件人**。若按人分别办结，将收件人也放入键中。删除单个收件人的推送用 `await api.todos.delete(key, to=open_id)`。个人勾选完成和源系统核销有不同语义。

| 能力 | Python 入口 |
| --- | --- |
| 工作区、通讯录、应用 | workspace、ws_users、ws_groups、apps |
| 搜索、聚合、文档正文 | search、search.aggregate、search.get_doc |
| 知识库、目录、文件 | knowledge、kb_docs、kb_folders、kb_files |
| Base | kb_tables、kb_columns、kb_table_records、kb_table_permissions |
| 消息和工作项 | messages、todos、work_items |
| 智能体、对话、快捷方式 | agents、chats、shortcuts |

需要全部字段时，使用 `python -m emoo schema listRecords` 查看单个操作的请求、响应和对应的 `python_methods`。也可按 operationId 调用。普通接口返回解包后的 data，传参保留服务端字段名。令牌由 SDK 管理。流式对话使用 `chats.stream_message`，提前停止消费时用 `contextlib.aclosing` 关闭流。生成文件下载返回包含内容和文件名的对象。

```python
rows = await user.call("listRecords", body={"table_name": "采购订单"})
agent = await user.call("retrieveAgent", path={"ws_agent_key": agent_key})
items = await user.call("listWorkItems", query={"page_size": 10})
```

## 接口范围

随包契约对应 101 个公开操作，含自动换令牌。目录项保留文档来源与服务端返回的权限标记，缺失时为 None。快捷方式可传 icon_url，更新时省略保留原图，空字符串清除。成员工号 employee_no 同样支持省略、设置和清除，批量更新要检查重复工号等失败项。

### 在 EMOO 中联调本地智能体

本地智能体开发网关让开发者在 EMOO 对话中测试本机运行的 Agent。开发工具通过未绑定用户的 OAuth 客户端调用 `await api.dev_gateway.capabilities()` 探测目标部署是否支持网关 v1。固定用户 API Key 不支持此功能。

网关单独提供能力探测、创建会话、读取会话、续期和撤销五个操作，不计入上述 101 个操作。注册本地智能体复用智能体创建接口。开发工具负责浏览器授权、保存会话凭据和维护 WebSocket 长连接。完整流程见 EMOO 帮助中心的「本地智能体开发指南」。

## 授权与异常

- 仅在可信服务端保管应用密钥。OAuth 客户端可以指定同工作区用户，SDK 的身份检查只能防止误用。不要直接采用前端、模型或未验证 Webhook 传入的 open_id。对外开放时通过受控后端限制可调用操作、资源、收件人和用户映射。不要把通用 call 直接转发给浏览器。
- 无用户的 OAuth 调用仅开放工作区信息、消息推送及状态、Agent 主动消息。主动消息只从应用入口调用。成员身份不会自动缩小应用凭证本身的权限。服务端检查因接口而异。
- EMOO 业务失败即使 HTTP 200 也抛 EmooError，含 code、status_code、data。批量请求需检查每项结果。限流可读取 data.retry_after。网络错误由 httpx 抛出。SDK 不自动重放写入。401 会让下一次调用重新取应用令牌。
- 公网使用 HTTPS。Open API 尊重显式配置的 `http://` 地址，非回环 HTTP 会告警，凭证和业务数据将明文传输，仅适合可信隔离网络。不会自动降级 HTTP 或跟随重定向。非本地 SSO 仍要求 HTTPS。SDK 默认直连，不继承系统代理。现有 v1 换令牌通过 GET 查询参数传密钥，网关和追踪系统应屏蔽查询串。不要记录令牌、预签名链接和业务正文。

原有 `emoo` 命令继续独立使用。本包只提供 `python -m emoo` 开发辅助命令。详见[设计与使用边界](https://github.com/emoo-ai/emoo-sdk-python/blob/main/docs/design.md)及[贡献与发布](https://github.com/emoo-ai/emoo-sdk-python/blob/main/docs/release.md)。

## 许可证

SDK 采用 [MIT 许可证](https://github.com/emoo-ai/emoo-sdk-python/blob/main/LICENSE)。引入的第三方代码保留[原始许可声明](https://github.com/emoo-ai/emoo-sdk-python/blob/main/THIRD_PARTY_LICENSE.txt)。
