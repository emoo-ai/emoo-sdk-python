# EMOO Python SDK

用 Python 接入 EMOO 企业搜索、知识库、Base、待办、对话和单点登录。

## 在 WorkBuddy 或千问办公试一次 EMOO 搜索

在技能市场搜 **EMOO**，用虚构的员工手册试查出差规定和年假。演示无需企业账号或密钥。首次运行可能需要下载 Python 依赖。

- **WorkBuddy 桌面端**　打开「专家·技能·连接器 → 技能」，安装 **EMOOAI** 发布的 **EMOO 开发助手**。点「去试试」，在「选择分组 → 选择本地文件夹」中选一个空文件夹。请准备 Python 3.11 或更高版本。
- **千问办公网页版**　在「技能·扩展 → 技能 → 市场」搜索，或直接打开 [EMOO AI 开发助手](https://qwenwork.cn/app/market/skills?resource_id=b8452deb-a7be-4b71-9bce-bd4bbf8a7b49)。点「安装」，再点「使用」。

在新任务里确认已选中技能，发送下面这句话。WorkBuddy 也可以直接发送预填示例。

> 我想给自己的小工具加个 EMOO 搜索，先用假资料查一下出差规定。不要连接公司系统。

看到虚构的《出差规定》后，再问「换成年假呢？」。这次应该能看到《年假申请指南》。接入真实数据时先确认用谁的权限，凭证由可信后端保管。请勿在对话中粘贴密钥或上传公司资料。

### WorkBuddy 备用安装方式

[下载最新正式版技能 ZIP](https://github.com/emoo-ai/emoo-sdk-python/releases/latest/download/emoo-sdk-skill.zip)，在「专家·技能·连接器 → 技能 → 添加技能 → 上传技能」中选择原 ZIP。下载受限时，先在项目虚拟环境中[安装 Python SDK](#python-quickstart)，再运行 `python -m emoo skill workbuddy`，上传当前目录生成的 `emoo-sdk.zip`。在「已安装」中打开 **EMOO AI 开发助手**，按上面的步骤试用。本地包版本跟随 SDK，市场版本单独更新。

**升级本地 ZIP**　如果 WorkBuddy 提示重名，先确认原技能来源，备份自己的改动。仅在确认旧版可以移除后，从 **已安装 → 旧版技能 → … → 卸载** 移除旧版，再导入新 ZIP 并新建任务。升级 Python 包不会替换 WorkBuddy 中的技能。

<a id="developer-plugins"></a>
## 在 Codex 或 Claude Code 里试用

选择你正在用的助手，安装一次 **EMOO AI 开发助手** 即可在多个项目中使用。插件来自 [EMOO 的 GitHub 仓库](https://github.com/emoo-ai/emoo-sdk-python/tree/main/plugins/emoo-sdk)，不需要先安装 SDK。需要能访问 GitHub，安装范围为当前用户。

**Codex**　在终端依次运行下面两行。请使用支持 `codex plugin` 的 Codex CLI。

```bash
codex plugin marketplace add emoo-ai/emoo-sdk-python
codex plugin add emoo-sdk@emoo-ai
```

**Claude Code**　2.1.275 或更新版本可在会话中输入下面这行。

```text
/plugin install emoo-sdk --marketplace emoo-ai/emoo-sdk-python
```

**试一次**　在助手里选一个空文件夹，开新对话，直接说下面这句话。

> 我想给自己的小工具加个 EMOO 搜索，先用假资料查一下出差规定。

首次试用需要 Python 3.11+，助手可能会申请下载依赖。用项目虚拟环境运行后，会看到虚构的《出差规定》和一个可以重跑的 Python 文件。再问「换成年假呢？」。演示无需企业账号。若依赖下载失败，允许助手安装后请它重试。确认示例实际运行成功后再接真实数据。

若只想在一个项目中使用，或已装过同名技能，请看[项目内安装](#project-skills)，同一项目选择一种来源。更新插件请看[维护说明](https://github.com/emoo-ai/emoo-sdk-python/blob/main/plugins/emoo-sdk/README.md)。

<a id="python-quickstart"></a>
## 直接用 Python 开始

SDK 支持 Python 3.11 及以上的异步服务和脚本。基础包直接依赖 httpx 和 Pydantic，SSO 按需安装。无需启动数据库或安装 CLI。

在空项目根目录用 Python 3.11+ 建立虚拟环境。Windows PowerShell 前两行改用 `py -m venv .venv` 和 `.\.venv\Scripts\Activate.ps1`。已有虚拟环境时直接激活，后续 `python` 均使用项目解释器。

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install emoo-sdk
python -m emoo --version
python -m emoo schema searchDocs
```

确认 SDK 版本，再看搜索契约中的 `python_methods`，应包含 `search.search`。安装后可离线运行以下示例，无需克隆仓库或配置企业凭证。

**换词搜索虚构文档**　前两行从 SDK 导出并解压示例包，只需运行一次。`workbuddy` 是导出选项，无需安装 WorkBuddy 或登录技能市场。

```bash
python -m emoo skill workbuddy
python -m zipfile -e emoo-sdk.zip .
python emoo-sdk/scripts/search_demo.py 出差
python emoo-sdk/scripts/search_demo.py 年假
```

查「出差」会看到《出差规定》和《公司报销制度》，换成「年假」会看到《年假申请指南》。每次输出末尾的空结果和错误提示都是模拟场景。

**查看 Python 调用**　将以下代码保存为项目根目录的 `search_demo.py`，执行 `python search_demo.py`。这段代码固定返回《示例手册》，换词也会输出 `模拟命中 1 条`。占位 Key 无需替换，HTTP 拦截仅用于独立演示脚本。

```python
import asyncio
from unittest.mock import patch

import httpx
from emoo import Emoo


async def main():
    data = {
        "total": 1, "current_page": 1, "page_size": 5, "total_pages": 1,
        "results": [{"id": 1, "title": "示例手册"}],
    }
    response = httpx.Response(200, json={"code": 200, "data": data})
    with patch.object(httpx.AsyncClient, "send", return_value=response):
        async with Emoo("https://example.invalid", api_key="emoo_demo") as api:
            page = await api.search.search(keyword="手册", page_size=5)
            assert page.total == 1 and page.results[0].id == 1
            print(f"模拟命中 {page.total} 条")


asyncio.run(main())
```

## 获授权后查询真实工作区

先确认工具始终按固定账号查询，还是每次按登录人查询。已有企业应用授权和后台成员映射时，直接使用下方的可信后端示例，无需另配单点登录或新建 API Key。

需要新开通时，请工作区创建者或管理员在目标工作区左侧栏底部打开 **企业管理 → 设置 → 访问令牌**。其他开发者请联系上述角色。根据用途选择一组凭证，由受信任的运行环境注入，勿把密钥交给开发助手、写进代码或日志。

| 用途 | 开通方式 | 环境变量 |
| --- | --- | --- |
| 固定用户脚本 | API Key → 创建 API Key，绑定仅具所需权限的用户。Key 只显示一次，建议设置期限 | `EMOO_API_KEY`（以 `emoo_` 开头） |
| 可信后端 | OAuth 应用 → 创建访问令牌，取得 Client ID 和 Client Secret | `EMOO_CLIENT_ID` 和 `EMOO_CLIENT_SECRET` |

两种方式都需配置 `EMOO_BASE_URL`。公有云用 `https://app.emooai.com`，私有部署保留部署路径前缀。只填根地址，不要附加 `/open-api` 或 `/open-api/v1`。SDK 不读取项目的 `.env`，也不复用 CLI 默认账号。

在获授权的运行环境执行 `python -m emoo check`。**成功只表示工作区可读**，搜索还需要用户身份和相应的数据权限。

以下脚本和仓库示例默认查询凭证所属的工作区。若用户指定了工作区，先核对部署，再在搜索前将 `(await api.workspace.get()).workspace_id` 与目标 ID 比较，不一致就停止查询。两种方式的完整校验示例见[接入指引](https://github.com/emoo-ai/emoo-sdk-python/blob/main/src/emoo/SKILL.md#真实接入前确认授权与身份)。

**固定用户脚本**使用已绑定的身份。另存以下代码为 `search_live.py`，将关键词换为获准查询的已知测试词，再执行 `python search_live.py`。脚本只输出命中数。已克隆仓库也可执行 `python examples/search.py 已知测试词`。

```python
import asyncio
from emoo import Emoo


async def main():
    async with Emoo.from_env() as api:
        page = await api.search.search(keyword="已知测试词", page_size=5)
        print(page.total)


asyncio.run(main())
```

**可信后端**按请求从已验证的会话查服务端账号映射，再用 `api.as_user(verified_open_id)` 搜索。缺少映射就拒绝，不能采用外部传入的 `open_id` 或回退到管理员身份。见[后端只读示例](https://github.com/emoo-ai/emoo-sdk-python/blob/main/examples/backend_search.py)。单独运行该文件只使用模拟数据。

| 现象 | 先检查 |
| --- | --- |
| 地址报错、404 或连接失败 | 核对网络、部署前缀和根地址，勿直接复制 HTTP 文档里的接口地址 |
| OAuth 缺少有效的用户身份（HTTP 401、`code=4084`） | 确认目标工作区及该成员的服务端映射 |
| API Key 搜索被拒绝（HTTP 403、`code=403`） | 请管理员确认绑定用户在目标工作区是否有角色 |
| 搜索成功但没有可见命中（`total=0`、`results=[]`） | 用同一成员在同一工作区核对测试词、可见范围和索引状态。零结果本身无法判定权限 |

<a id="project-skills"></a>
## 项目内安装及可选依赖

按需执行 `python -m pip install "emoo-sdk[sso]"` 并配置独立 SSO 应用，见[登录指南](https://github.com/emoo-ai/emoo-sdk-python/blob/main/docs/sso.md)。生产项目建议固定已验收的版本。若目标版本尚未同步到 [PyPI](https://pypi.org/project/emoo-sdk/)，或需要离线安装，请从 [GitHub Releases](https://github.com/emoo-ai/emoo-sdk-python/releases) 下载 wheel，对照同版 `SHA256SUMS` 验证后安装。离线部署还需准备对应 Python 和操作系统的依赖包。

已有 SDK 的项目可以用下面的命令在当前目录生成技能。Codex 和 Claude Code 生成项目指引，插件另带可换词的演示脚本。项目指引安装后，在同一项目开新会话，试着说「用 EMOO SDK 给我跑一个离线搜索例子」。在 Codex 里也可以明确点名 `$emoo-sdk`。

| 工具 | 命令 | 结果 |
| --- | --- | --- |
| Codex | `python -m emoo skill codex` | 写入项目 .agents/skills/emoo-sdk |
| Claude Code | `python -m emoo skill claude` | 写入项目 .claude/skills/emoo-sdk |
| WorkBuddy | `python -m emoo skill workbuddy` | 本地生成 `emoo-sdk.zip`，与同版 Release 的 `emoo-sdk-skill.zip` 包含同一份技能指引与可运行的搜索示例 |

升级时若已有不同内容，先检查本地修改，移走旧副本后再生成。也可以直接让助手执行 `python -m emoo schema` 查询当前版本支持的操作。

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

对象存储直传的连接、连接池等待、读取和写入超时分别为 10、10、120、300 秒。PUT 与表单 POST 均生效，复用已有 HTTP 客户端时只覆盖本次请求。写入超时按数据块之间的等待计算。慢文件解析可用 `await client.kb_files.extract_content(keys, timeout=900)` 单独延长等待。普通 Open API 请求超时保持不变。批量上传会检查凭证数量、唯一性和确认结果，按请求顺序返回。

在支持知识库文件更新的部署上，可以保留原文档的 `doc_key` 并替换源文件。先用 `kb_files` 上传和确认新文件，再将确认后的 `file_key` 和文件信息交给 `replace_file`。服务端会重新解析新文件，索引更新可能稍后完成。

```python
updated = await user.kb_docs.replace_file(
    doc_key=doc.doc_key, file_key=new_file_key,
    file_name="采购制度修订版.pdf", file_size=new_file_size,
)
await user.kb_docs.update(doc_key=updated.doc_key, title="采购制度", folder_id=target_folder_id)
```

重复提交当前 `file_key` 通常会返回原文档，保留已有元数据。如果上次解析已终态失败，重提会重新触发解析。列目录时，`FolderItem.file_size` 以字节为单位，未知为 `None`。同名且大小相同的文件仍可能有不同内容。

仅改名时省略 `folder_id`，显式传 `None` 会移到根目录。传入当前目录不会改变排序，仍会校验移动权限。实际移动还需要目标位置的新建权限。目标目录无效时，`EmooError.code` 可能为 `4205` 或 `4012`，错误详情可能为空。旧部署可能不支持这两个写操作，请先确认接口可用，避免失败后自动删除原文档。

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
| 企业应用导航 | app_navigation |
| 搜索、聚合、文档正文 | search、search.aggregate、search.get_doc |
| 知识库、目录、文件 | knowledge、kb_docs、kb_folders、kb_files |
| Base | kb_tables、kb_columns、kb_table_records、kb_table_permissions |
| 消息和工作项 | messages、todos、work_items |
| 智能体、对话、快捷方式 | agents、chats、shortcuts |
| 企业微信群 | wecom |

需要全部字段时，使用 `python -m emoo schema listRecords` 查看单个操作的请求、响应和对应的 `python_methods`。也可按 operationId 调用普通接口，返回解包后的 data，传参保留服务端字段名。令牌由 SDK 管理。流式对话使用 `chats.stream_message_events`。生成文件下载返回包含内容和文件名的对象。

```python
rows = await user.call("listRecords", body={"table_name": "采购订单"})
agent = await user.call("retrieveAgent", path={"ws_agent_key": agent_key})
items = await user.call("listWorkItems", query={"page_size": 10})
```

### 企业应用导航

需要目标部署支持 `/open-api/v1/app-navigation`，操作者须为当前工作区已启用的管理员或拥有者。可用该成员绑定的 API Key，或由可信后端通过 `api.as_user(verified_open_id)` 指定操作者。

每次 `create` 都会新建入口。首次发布后，按工作区和页面保存返回的 `id`。已有入口可直接使用企业管理中显示的 ID。

```python
nav = user.app_navigation
item = await nav.create(
    title="采购台账", url="https://example.com/purchase", group_name="供应链",
    icon="table", icon_color="indigo",
)

# 后续发布只改地址，保留管理员设置的标题、分组、颜色和可见范围
await nav.update(item.id, url="https://example.com/purchase/v2")
```

- `update` 只发送指定的字段。传 `group_name=""` 可取消分组，传 `is_active=False` 可停用入口。
- `icon_color` 使用 12 种预设色之一，详见 `emoo.app_navigation.IconColor`。创建时省略使用默认灰色，更新时省略保留原色，传 `"default"` 恢复灰色。旧平台未返回颜色时，`item.icon_color` 为 `None`，请核实平台版本和实际配置。
- 设置 `visible_to_all=False` 时，至少指定一个成员（`user_open_ids`）或角色（`ws_group_ids`）。两个列表分别整体替换。改回 `visible_to_all=True` 时会清空两者。
- 用 `list()` 查看全部入口，`get(item_id)` 查询详情，`delete(item_id)` 删除入口。`reorder(ids)` 需要按新顺序提交全部 ID，包括已停用的入口。

### 企业微信群

需要目标部署支持 `/open-api/v1/wecom`，旧版会返回 HTTP 404。工作区须已接入企业微信自建应用，应用的可见范围为全公司。后台任务可直接用 OAuth 客户端调用，无需指定用户。使用 API Key 时，绑定的成员须是工作区管理员或拥有者。

```python
status = await api.wecom.status()
if not status.group_chat.available:
    raise RuntimeError(status.group_chat.message)  # 说明可直接显示给用户

chat = await api.wecom.create_group_chat(
    external_key="erp:prod:project:42:1", name="华东仓改造",
    owner_open_id=manager_open_id,
    members={"open_ids": member_open_ids, "wecom_department_ids": [12]},
)
await api.wecom.send_message(
    chat.group_key, message_key="project:42:started", message_type="textcard",
    textcard={"title": "项目已启动", "description": "计划 3 月 1 日完成", "url": "https://example.com/projects/42"},
)
```

- `external_key` 由调用方起，区分大小写。同一个键再次建群会返回原来的群，`created` 为 `False`。请带上项目和环境，避免测试环境的消息发进正式群。
- 成员可混用 EMOO 成员、EMOO 角色、企业微信账号和部门。进不了群的人不影响其他人，原因在 `chat.skipped` 中逐项返回。群里只能是企业内部成员，不支持外部联系人。
- `message_key` 用于防重，24 小时内同一个群只发一次。返回 `status` 为 `unknown` 时不确定群里有没有收到，不要自动重发。
- `textcard` 有跳转按钮但不能 @，`text` 可以 @ 指定的人和所有人，`markdown` 只能 @ 指定的人。
- 企业微信没有解散群的接口。`clear_group_chat_members(group_key, keep_owner=False)` 会移出所有人，效果等于解散。以后可能要加回来的，先用 `get_group_chat` 存下成员。

### 通讯录成员和角色

请先确认部署支持相应操作。普通通讯录操作使用绑定有效成员的 API Key，或由可信后端用 `api.as_user(verified_open_id)` 指定有权限的操作者。目标成员用当前工作区的 `open_id` 标识。查询结果中的 `username` 是登录用户名，旧版可能省略，`ws_username` 是工作区显示名，`employee_no` 是工号。

以下示例把已有账号加入工作区。添加需要通讯录新增权限，指定角色还需要编辑权限。SaaS 只允许加入已有账号。平台和工作区均为私有化时，可用 `CreateWsUserItem(username=login, initial_password=initial_password)` 新建账号。每个新账号单独设置至少 6 个字符的密码，由调用方安全分发，平台不发通知。

```python
from emoo.contacts import CreateWsUserItem

results = await user.ws_users.create(items=[
    CreateWsUserItem(email=member_email, ws_group_ids=[group_id]),
])
for result in results:
    if result.code == 200:
        member_open_id = result.open_id
    else:
        print("加入失败，业务码", result.code)
```

- `ws_users.create` 每次提交 1 至 100 条，单人也传列表。格式错误整批拒绝，业务结果按输入顺序逐项返回。重试已有成员返回原 `open_id`，保留密码、资料、角色和启停状态。原有 `ws_users.update(items=...)` 只返回失败条目。
- `ws_users.disable(open_ids)`、`enable(open_ids)`、`remove(open_ids)` 每次处理 1 至 100 个成员，整批生效。禁用和移出只影响当前工作区，平台账号保留。禁用后以该成员身份访问此工作区会收到 HTTP 403。
- `await user.ws_users.list(ws_user_type=2)` 分页查询工作区管理员，不含创建人。传 `1` 查普通成员，传 `3` 查创建人，省略时包含所有类型。可与 `keyword` 组合，`total` 和 `total_pages` 按筛选结果计算。
- 仅当前工作区创建人可设置管理员。OAuth 用 `await api.as_user(operator_open_id).ws_users.set_admin(member_open_id, is_admin=True)`，API Key 用 `await api.ws_users.set_admin(member_open_id, is_admin=True)`。操作者取自已核验的用户身份或密钥绑定成员，`member_open_id` 指定目标成员。传 `False` 撤销。重复调用结果相同，不影响其他管理员。不能修改创建人，停用成员只能撤销权限。
- 角色沿用 `ws_groups.create`、`update`、`delete` 和 `batch_get`，也可用 `batch_create(items=...)`、`batch_update(items=...)`、`batch_delete(ws_group_ids)`。批量创建和更新按输入顺序返回角色。更新时每项传唯一的 `ws_group_id`，改名按请求顺序检查重名，省略 `group_desc` 保留描述，传 `None` 或空串清空。用 `batch_remove_members(group_id, open_ids=...)` 移除角色关系，保留工作区成员。以上批量写入每次 1 至 100 项，任一项失败则整批不生效。

**重置密码会让目标账号在所有工作区的登录会话失效。** 仅限私有化平台和私有化工作区。平台管理员须用本人创建且绑定自己的 API Key，为同一工作区的其他成员调用 `ws_users.reset_password(open_id, new_password=...)`。批量用 `ws_users.batch_reset_password(items=[{"open_id": member_open_id, "new_password": new_password}])`，每批 1 至 100 人，逐人指定新密码，成员不能重复，整批生效。请勿记录请求体、密码或包含原始输入的校验详情。

### 花名册自定义字段

先在花名册配置字段，再用 `ws_users.fields()` 确认部署已支持并取得本工作区的字段定义。查询定义、读写字段和上传附件都需要通讯录编辑权限。查询成员仍需查看权限。示例中的 `city_key` 和 `city_value` 分别取自单选字段的 `field_key` 和选项的 `value`，请按工作区保存这两个稳定标识。

```python
fields = {f.field_key: f for f in await user.ws_users.fields()}
city = fields[city_key]
if city.multiple or not city.options or city_value not in {o.value for o in city.options.options}:
    raise ValueError("请核对办公地字段和选项")

members = await user.ws_users.batch_get([member_open_id], field_keys=[city_key])
if not members or members[0].custom_fields is None:
    raise ValueError("未查到成员或指定字段")
if members[0].custom_fields[city_key] != city_value:
    failures = await user.ws_users.update(items=[
        {"open_id": member_open_id, "custom_fields": {city_key: city_value}},
    ])
    if failures:
        raise ValueError(failures[0].failed_type)
```

- `list(field_keys=[...])` 和 `batch_get` 均按需查询。未指定时成员的 `custom_fields` 为 `None`，指定时仅返回所选键，未填写的值为 `None`。日期用 `YYYY-MM-DD`，选择字段用选项的 `value`，`multiple=True` 时用列表。
- `update` 只修改指定的键，非必填项传 `None` 清空。请检查每个失败项，`invalid_custom_fields` 表示该成员的字段或值无效。`create` 另需新增权限，传入 `custom_fields` 时新成员须填全必填项，已有成员保留原资料。
- 上传附件时用 `kb_files.upload_credentials`，对应的 `FileUploadSpec` 指定 `roster_file=True`。按凭证调用 `upload_to_storage`，再调用 `kb_files.confirm`。确认结果的 `url` 为 `None`，将 `file_key` 写入附件字段，多附件用列表。查询成员时每份附件返回 `file_key`、`name`、`size` 和 5 分钟有效的 `url`。链接到期后重新查询成员。

### 待办截止时间

`work_items.create`、`work_items.update`、`todos.send`、`messages.push_normal` 和 `messages.push_agent` 可在传入 `due_at` 时指定 `due_has_time`。设为 `True` 表示到点逾期，`False` 表示当天结束后逾期。省略时新版 EMOO 按上海时间推断，零点整视为只有日期，其余视为具体时刻。

```python
from datetime import datetime

midnight = datetime.fromisoformat("2026-12-10T00:00:00+08:00")
# 12 月 10 日零点截止
item = await user.work_items.create("确认交期", due_at=midnight, due_has_time=True)
# 改为 12 月 10 日全天有效
await user.work_items.update(item["id"], due_at=midnight, due_has_time=False)
```

- 更新时省略 `due_at` 保持原值，单传 `due_has_time` 不生效。传 `due_at=None` 清空截止时间。用同一 `thread_key` 重推时，请一并传入要保留的截止时间和标志。
- 建议传带时区的 `datetime`。无时区时，个人待办创建和更新按上海时间处理，单条消息推送（含 `todos.send`）沿用 UTC 解释。批量推送 `messages.batch_push` 逐条透传 JSON，`due_at` 用带偏移量的 ISO 8601 字符串。
- 直发站内信 `work_items.send` 只用 `due_at` 区分精度。可传 `date`、`datetime` 或字符串（`2026-12-10`、`2026-12-10 00:00`）。带时区的时间先转为上海时间，再保留到分钟。若系统没有时区数据库，换算 1992 年以前的时间需安装 `tzdata` 或直接传上海时间字符串。
- `list_sent` 和 `list_sent_recipients` 返回的纯日期为 `date`，具体时间为 `datetime`（包括午夜），无截止时间为 `None`。无时区的时间按上海时间解读。
- 新版 `work_items.statistic()` 的逾期、今日到期和未来三天到期互不重叠。旧版不返回逾期数时，`work_item_overdue_count` 为 `None`，与明确返回的 `0` 区分。对接旧版时请省略 `due_has_time`，直发只传日期。

### 提交对话任务和续接回答

用用户身份提交一次问题，保存返回的 `chat_id` 和回答的 `message_id`。继续同一对话时传入 `chat_id`，若上一轮仍在生成会收到 `4177`。创建任务无需传 `stream` 或 `async`。

```python
task = await user.chats.create_task("出差可以报销哪些费用？", web_search=False)
message = await user.chats.get_message(task.message_id)
```

**首次提交还没收到响应就断线**时，只有事先传了请求 ID 才能按 ID 重试。先确认目标部署支持 `client_request_id`，在首次发送前为本轮生成并保存唯一的 `request_id`（例如 `str(uuid.uuid4())`），首次和重试都调用 `await user.chats.create_task(query, client_request_id=request_id)`。服务端去除首尾空白后要求 1–128 个字符，区分大小写。SDK 不自动生成 ID，也不自动重试。

在同一工作区，以同一用户和同一个 OAuth 客户端或 API Key 重试，保持问题及所有参数不变。只要原任务记录仍在，即使任务已失败或取消，也会返回原 `chat_id` 和 `message_id`。同一请求 ID 搭配不同参数会抛出 `EmooError`（`code=4015`）。要实际发起新一轮，请换用新的请求 ID。

`pending` 和 `running` 表示仍在处理，稍后可按同一 `message_id` 再查。只有 `success` 才返回完整的 `complete_response`。其余状态此字段为 `None`。`failed` 时可查看 `error_code`（可能为 `None`），`cancelled` 表示已取消。第三方智能体不支持的联网设置可能在受理后失败。

需要实时展示时，直接订阅这条回答。断线后保留显示内容和最后处理的 `event_id`，将它作为 `after` 再次订阅同一条消息。若本地内容丢失，省略 `after` 重新订阅。提前退出用 `aclosing` 关闭连接。

```python
import json
from contextlib import aclosing
from emoo.chats import ChatMessageState

after = None
text = progress = ""
result = None
async with aclosing(user.chats.stream_message_events(task.message_id, after=after)) as events:
    async for event in events:
        if event.event == "snapshot":
            snapshot = json.loads(event.data)
            text, progress = snapshot["content"], snapshot["status"]
        elif event.event == "token":
            text += event.data
        elif event.event == "status":
            progress = event.data
        elif event.event == "result":
            result = ChatMessageState.model_validate_json(event.data)
            break
        elif event.event in ("stream_unavailable", "error", "done"):
            break
        if event.event_id is not None:
            after = event.event_id

if result is None:
    result = await user.chats.get_message(task.message_id)
```

`snapshot` 整体替换当前内容和进度。`result` 可直接到达，以其中的状态和完整回答为准。`done` 只表示连接结束。若收到 `stream_unavailable`，改为定期查询 `get_message`，避免重复提交。需要主动停止生成时调用 `await user.chats.stop_generation(task.message_id)`。

**旧接口已弃用（deprecated）。** `chats.send_message` 和 `chats.stream_message` 仍按原方式调用 `POST /chat/messages`。该接口将在对话任务接口正式发布六个月后下线。请先确认目标部署已支持对话任务，再将两种调用分别迁移到提交后查询或订阅。

### 智能体审批和生成文件

审批卡的 `date` 值用 `YYYY-MM-DD`。新版支持顶层 `datetime` 字段，值用 `YYYY-MM-DD HH:mm`（如 `2026-12-10 15:30`），表格列不能使用 `datetime`。SDK 原样传递这些字符串。兼容旧版时请使用 `date`。

**在自己的页面展示审批卡**时，静态 `select` 直接过滤卡内的 `options`。对本人待审批卡的远程字段，用审批人的客户端查询。下面的工序字段声明了 `depends_on=["drawing_no"]`，图号变化时需清空已选工序并重新查询。

```python
page = await user.chats.query_approval_options(
    approval_id, field_key="process_id",
    dependencies={"drawing_no": "A12001"}, keyword="焊",
)
choices = [(option.value, option.label) for option in page.options]
```

同一张审批卡上的表格也能搜索远程选项。表格列 `process` 声明 `depends_on=["row.drawing", "form.workshop"]` 后，查询时分别传入该行图号和顶层车间。顶层字段仍省略 `column_key`。

```python
page = await user.chats.query_approval_options(
    approval_id, field_key="items", column_key="process",
    dependencies={"row.drawing": "A12001", "form.workshop": "A"}, keyword="焊",
)
```

历史卡的 `state.selected_table_options` 可为空，存在时按表格字段键、最终行下标、列键取选项数组。表格列和顶层字段均保留原始 ID 类型。

关键词最多 200 个字符。默认从第 1 页开始，每页最多 50 项。`page.has_more` 为真时加上 `page=2` 取下一页。回显时用 `values=["1888888888888888889"]` 替换关键词和分页参数，每批传 1 到 50 个不同的 ID。选项 ID 和依赖值可用非空字符串或绝对值不超过 `9007199254740991` 的有限数值。长数字 ID 从业务系统取出时就使用字符串，避免浏览器舍入。审批人确认后，用原始 `value` 提交 `field_values`，包括数值 `0`。已审批卡可从 `ApprovalState.selected_options` 按字段键读取保存的选项，旧卡该属性为 `None`。

**由 Agent 发卡**时，先升级平台和 Agent 模板并配置 Webhook 认证。顶层可编辑 `select` 可设 `remote=True`，支持多选，不支持 `allow_other`。模板用 `execution_value=SelectExecution.raw()` 保留数值 ID，并在 `snapshot` 保存同名初值。见[图号与工序的完整字段示例](https://github.com/emoo-ai/emoo-sdk-python/blob/main/src/emoo/SKILL.md#审批卡下拉搜索)。

用 `python -m emoo schema createAgent` 离线查看发卡格式以及选项查询、审批决策两种回调。平台向该 Agent 的 `approval_callback_url` 发送只读 `approval_options` 事件。模板按字段分派给已注册的查询函数。函数按操作人权限和当前依赖查询业务系统，`ctx.values` 有值时按 ID 精确复核，避免在回调里再次调用 `query_approval_options`。旧 Agent 沿用静态 `options`。

用 `await user.chats.download_generated_file(token)` 下载本人会话中的生成文件，原样传入 `file_token`（包括 `ver-` 前缀）。新版随会话长期保留文件。会话已删除、文件不存在或非本人访问都会抛出 `EmooError`，且 `status_code == 404`。旧版临时文件过期也可能返回 404，不能据此判断具体原因。

## 接口范围

随包契约对应 136 个公开操作，含自动换令牌。目录项保留文档来源与服务端返回的权限标记，缺失时为 None。快捷方式可传 icon_url，更新时省略保留原图，空字符串清除。成员工号 employee_no 同样支持省略、设置和清除，批量更新要检查重复工号等失败项。

支持工作区 SSO 自动开通的部署可在服务端通过 `api.sso_apps` 生成管理员确认链接、开通应用及查询绑定。需要独立 OAuth 应用身份，详见[开通流程](https://github.com/emoo-ai/emoo-sdk-python/blob/main/docs/sso.md#开通工作区-sso-应用)。

### 在 EMOO 中联调本地智能体

本地智能体开发网关让开发者在 EMOO 对话中测试本机运行的 Agent。开发工具通过未绑定用户的 OAuth 客户端调用 `await api.dev_gateway.capabilities()` 探测目标部署是否支持网关 v1。固定用户 API Key 不支持此功能。

网关单独提供能力探测、创建会话、读取会话、续期和撤销五个操作，不计入上述公开操作。注册本地智能体复用智能体创建接口。开发工具负责浏览器授权、保存会话凭据和维护 WebSocket 长连接。完整流程见 EMOO 帮助中心的「本地智能体开发指南」。

## 授权与异常

- 仅在可信服务端保管应用密钥。OAuth 客户端可以指定同工作区用户，SDK 的身份检查只能防止误用。不要直接采用前端、模型或未验证 Webhook 传入的 open_id。对外开放时通过受控后端限制可调用操作、资源、收件人和用户映射。不要把通用 call 直接转发给浏览器。
- 无用户的 OAuth 调用仅开放工作区信息、消息推送及状态、Agent 主动消息。主动消息只从应用入口调用。成员身份不会自动缩小应用凭证本身的权限。服务端检查因接口而异。
- EMOO 业务失败即使 HTTP 200 也抛 EmooError，含 code、status_code、data。批量请求需检查每项结果。限流可读取 data.retry_after。网络错误由 httpx 抛出。SDK 不自动重放写入。401 会让下一次调用重新取应用令牌。
- 公网使用 HTTPS。Open API 尊重显式配置的 `http://` 地址，非回环 HTTP 会告警，凭证和业务数据将明文传输，仅适合可信隔离网络。不会自动降级 HTTP 或跟随重定向。非本地 SSO 仍要求 HTTPS。SDK 默认直连，不继承系统代理。现有 v1 换令牌通过 GET 查询参数传密钥，网关和追踪系统应屏蔽查询串。不要记录令牌、预签名链接和业务正文。

原有 `emoo` 命令继续独立使用。本包只提供 `python -m emoo` 开发辅助命令。详见[设计与使用边界](https://github.com/emoo-ai/emoo-sdk-python/blob/main/docs/design.md)及[贡献与发布](https://github.com/emoo-ai/emoo-sdk-python/blob/main/docs/release.md)。

## 许可证

SDK 采用 [MIT 许可证](https://github.com/emoo-ai/emoo-sdk-python/blob/main/LICENSE)。引入的第三方代码保留[原始许可声明](https://github.com/emoo-ai/emoo-sdk-python/blob/main/THIRD_PARTY_LICENSE.txt)。
