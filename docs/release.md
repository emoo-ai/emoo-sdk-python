# 贡献与发布

## 本地验证

使用 Python 3.11 或以上版本，在已激活的空虚拟环境中执行下列命令。构建前请确认 `dist/` 为空。测试使用模拟 HTTP、临时文件和临时生成的 RSA 密钥，无需真实工作区或客户凭证。

```bash
python -m pip install -e '.[sso,test]' build
python -m pytest -q
python -m build
python scripts/assets.py
```

在新的虚拟环境中安装生成的 wheel，执行 `python -m emoo --version` 和 `python -m emoo schema listRecords`，检查版本和离线契约。需要验证 SSO 时再安装该 wheel 的 `[sso]` 额外依赖。

## 提交改动

- 修改 `src/emoo/specs` 时，一并核对 Python 方法映射、参数签名、模型和测试。重命名操作会影响按 `operationId` 调用的项目。
- 涉及认证、上传、流式和批量操作时，覆盖失败与部分成功的情况。使用虚构数据和示例域名，不要附带真实请求头、令牌、签名链接或业务数据。
- 在 PR 中说明对现有调用方的影响和验证方法。自动化测试覆盖模拟环境，实际权限和部署兼容性需在有授权的测试工作区验证。

## 发布正式版本

1. 在 PR 中将 `pyproject.toml` 的版本更新为尚未使用的 `X.Y.Z`。如果当前版本尚未发布，可沿用它。版本号与提交数量无关。
2. PR 和普通 main 更新只构建和测试。检查 Python 3.11 和 3.13 的测试结果，下载并检查构建产物。构建包中应只含可公开的文件。
3. 在官方仓库的 Actions → SDK → Run workflow 选择 main，输入与项目版本完全一致的标签（如 `v0.1.5`），并确认仓库当前可见性。公开仓库请选择 public。发布会使用该仓库的可见性，工作流不会修改仓库访问设置。
4. 手动运行会重新构建和测试。发布前核对目标仓库、分支、当前提交、可见性和版本。已有标签必须指向同一提交。失败后，若 main 未变化，可重跑以补齐草稿。已发布版本不会被覆盖。
5. 核对 GitHub Release 中的 wheel、源码包、技能包和 `SHA256SUMS`。出现问题时回退到上一个已验证版本，通过新 PR 发布修复版，保留原标签。

## 发布到 PyPI

GitHub Release 和 PyPI 分两次手动发布。先检查正式 Release，确认 main 仍指向该标签的提交。不要将账号密码或长期 API 令牌写入仓库。

1. 第一次发布时，在 [PyPI 发布设置](https://pypi.org/manage/account/publishing/) 添加 GitHub 待发布项目。项目名为 `emoo-sdk`，所有者为 `emoo-ai`，仓库为 `emoo-sdk-python`，工作流文件名为 `pypi.yml`，环境为 `pypi`。已有项目应在该项目的 Publishing 页面管理授权。
2. 在公开仓库的 Actions → Publish to PyPI → Run workflow 选择 main，输入同一正式版本标签。准备任务只读下载原始 wheel 和源码包，并核对标签、GitHub 附件摘要和 SHA256SUMS。已在 PyPI 发布且摘要相同的文件会跳过，同名文件摘要冲突时停止。
3. 只有独立的上传任务可以申请短期发布凭据。发布后核对 PyPI 两个文件的摘要，并在空虚拟环境安装指定版本，执行 `python -m emoo --version` 和离线契约查询。

## WorkBuddy 和千问办公技能市场

GitHub Release 附件 `emoo-sdk-skill.zip` 和 `python -m emoo skill workbuddy` 导出的 `emoo-sdk.zip` 用于本地导入，版本跟随 SDK。公开市场更新使用下方脚本，在仓库中从同一提交的 `src/emoo` 生成提审包。按本页「本地验证」安装开发依赖，核对各市场已发布和在审的版本，再把示例版本号替换为实际目标版本。

```bash
python scripts/market_skills.py workbuddy 1.2.3
python scripts/market_skills.py qwenwork 2.3.4
python -m pytest -q tests/plugins tests/test_workbuddy_package.py
```

脚本在 `build/market/` 生成带渠道和版本号的 ZIP，输出 SHA-256，遇同名文件即停止。不会上传、修改 SDK 版本或更新线上技能。提审前核对选中的实际 ZIP，例如 `python scripts/market_skills.py workbuddy 1.2.3 --check build/market/emoo-sdk-workbuddy-1.2.3.zip`。如只改版本号却仍带有旧正文，检查会失败。正文未变时无需为了对齐版本号重复提交。

| 渠道 | 保留的市场名称 | 包内布局和差异 |
| --- | --- | --- |
| [WorkBuddy](https://open.workbuddy.cn/skill/all) | EMOO 开发助手 | `emoo-sdk/` 中包含 `SKILL.md` 和 `scripts/search_demo.py`，保留中英文展示字段和试用问题 |
| [千问办公](https://open.qwenwork.cn/skills) | EMOO AI 开发助手 | `SKILL.md` 和 `scripts/search_demo.py` 在 ZIP 根目录下，保留首问与仅在助手内运行离线示例的说明 |

1. 用候选包在空项目里按 README 试查出差规定、换成年假，再试「只画 EMOO 搜索框，不安装依赖」。确认演示使用随包脚本。接入真实数据的提问应先明确查询身份、复用已有授权，避免索取凭证。只用虚构资料测试助手。
2. 记录源提交、实际安装的 SDK 版本、目标市场版本和包摘要。更新原技能条目，分别核对名称、版本和图标。仅换图时按平台要求确认是否需要上传新包，勿将市场展示版本误填为 SDK 版本。不要上传企业数据或密钥。
3. 审核通过后核实是否还需手动上线。用未安装过的账号搜 EMOO，从市场安装后复测试查与换词。已有用户另验升级。仓库合并和 SDK 发版均不会自动更新市场条目。

## Codex 和 Claude Code 插件

Codex 和 Claude Code 共用 `plugins/emoo-sdk/assets/emoo.png`。图标来自 [EMOO AI 官网](https://emooai.com/emoo-logo.png?v=transparent)，导出为 512×512 透明 PNG，品牌色为 `#7429EC`。两个仓库市场指向同一个 `plugins/emoo-sdk`。项目指引 `src/emoo/SKILL.md` 提供通用接入步骤，`src/emoo/INTRO.md` 提供带脚本的首次试用步骤，`src/emoo/WORKBUDDY.md` 提供本地导入包的元数据。修改指引或 `src/emoo/_search_demo.py` 后运行 `python scripts/sync_skill.py` 生成插件文件。发布测试对比插件、市场包、SDK 本地导出和同次构建的 Release 附件。插件内容变化时同步递增两份插件清单的版本，SDK 单独发版无需重发未改变的插件。

1. 在临时空目录将 `CODEX_HOME` 指向一个临时目录。运行 `codex plugin marketplace add /仓库绝对路径`、`codex plugin add emoo-sdk@emoo-ai` 及 `codex plugin list --marketplace emoo-ai`。确认安装包能独立运行，避免误用项目中的同名技能。
2. 在仓库根目录运行 `claude plugin validate . --strict` 和 `claude plugin validate ./plugins/emoo-sdk --strict --profile directory`。清单验证通过后，仍需在有使用权限的真实客户端验收。
3. 提交后从新的环境按 README 验证仓库安装、新会话自然触发、换词、只画界面及升级。只看界面时不应安装依赖。依赖下载被拒时应明确未运行 SDK。缺少网络或可用账号时单独记录。
4. 如需向 OpenAI 目录提审，从已审查的提交导出桌面插件，核对 ZIP 根目录内的清单、图标和技能。使用有发布权限的已验证主体按[官方流程](https://developers.openai.com/plugins/deploy/desktop-only)提交。仓库安装与官方目录上架分开验收。

```bash
git archive --format=zip --output=emoo-codex.zip HEAD:plugins/emoo-sdk .codex-plugin assets skills
```
