# 维护和验收

## 本地验证

在完整仓库的虚拟环境执行。测试使用模拟 HTTP、临时 RSA 密钥和临时文件，不读取客户凭证。

```bash
python -m pip install -e '.[sso,test]' build
python -m pytest -q
python -m build
python scripts/assets.py
```

构建前请清空或移走旧 dist，脚本只接受一份 wheel 和一份 sdist。第三方授权说明见 THIRD_PARTY_LICENSE.txt。首版类型、封装与回归用例取自 emoo-project-template 的 0364c660，已移除框架上下文依赖。接口快照取自 emooSearch 的 484270ef，含 15 份分模块契约、101 个方法与路径组合。

## 更新接口

在 emooSearch 运行 `python scripts/verify_openapi_sync.py` 验证路由与文档。在 SDK 运行 `python scripts/check_openapi.py /path/to/emooSearch` 逐文件比较两仓契约，差异会令命令失败。两个私有仓库之间的检查需要同时有两份检出。将 backend/apps/open/docs 中全部 *.swagger.json 同步到本仓 src/emoo/specs，删除已下线的快照，审查差异并提交 PR。SDK 按 operationId 自动识别普通 JSON 接口。变更操作名会影响调用者。新增服务身份、流式或二进制操作需单独检查。更新 catalog 中的 Python 方法映射，补充类型、常用方法、错误处理和用例。CI 检查映射、继承参数、方法签名及同名模型字段。平台 4a0aabe6 已实现通讯录工号，尚未写入原始 Swagger，describe 会补上它。平台文档补齐后移除该补充。测试会逐项检查调用路由，无法替代与目标服务版本的真实联调。

## 发布规则

本仓保持私有，启用 GitHub Actions 并允许发布任务使用仓库的 contents:write。无需长期发布密钥。建议保护 main，仅允许检查通过的 PR 更新，并审查工作流和发布脚本变更。

- PR 构建 sdist，再从 sdist 构建 wheel。Python 3.11、3.13 分别验证基础安装、可选 SSO 和全套测试。PR 没有发布权限。
- main 每次更新后重新构建和测试，包括文档合并。通过后自动创建轻量标签和私有 Release，附 wheel、sdist、开发技能包及 SHA256SUMS。标准合并每次推进一个补丁号。手动运行仅 main 会发布。
- 版本为 0.1.N，N 是当前提交沿第一父链的提交数。无需修改版本文件。初始化提交计入，因此第一次正常合并为 0.1.2。不要重写 main 历史。需要提升主次版本时修改 setup.py 的前缀。分支构建仅供验证，不按版本号分发。
- 标签与提交不符时停止。中断可重跑同一任务，草稿会补传文件，已发布的版本保持不变。旧提交补发不会主动设为最新。按标签选择部署版本。
- 回退时安装上一个已验证的标签或 wheel，通过新 PR 修复。不要移动旧标签。使用 Release 附带的 sdist 或 wheel；GitHub 自动生成的源码快照没有 Git 历史，构建版本为开发占位值。

## Template 自动升级

正式发布后，Actions 重新下载 Release 的 wheel，核对标签、源码提交和 SHA256，将原包、校验值和 SOURCE 同步到私有 `sdk-dist` 分支。该分支只存已发布产物，独立于 main 的版本计数。不要手工改动。重跑使用原发布附件，旧提交不会回退分发版本。

跨仓库步骤由 ChatGPT 的 GitHub 合并事件自动化「自动提交 Template SDK 升级 PR」执行，依赖维护账号保持两个私有仓库的 GitHub 连接和自动化有效。SDK 的 PR 合入 main 后，任务等待发布成功，核对 SOURCE、标签和包标识，向 emoo-project-template 的 main 提中文升级 PR。只替换 app/vendor 内的 wheel 与校验文件，保留人工合并。首次接入 PR 合并时也检查一次。客户 fork 仍按各自计划同步 Template。

更换维护账号时需重新订阅 SDK 的 PR 合并事件。直接推送、手动补发和失败后重跑不会产生合并事件，需检查升级 PR，必要时手动运行该任务或按 Template README 更新。多版未合并时优先验收最新版本，关闭被替代的旧 PR。

## 上线验收

1. 在空虚拟环境安装发布版本，运行 `python -m emoo --version` 和 `python -m emoo schema listRecords`。
2. 在测试工作区配置最低必要权限，运行 `python -m emoo check`。使用两个权限不同的账号搜索同一份受限文档，核对可见范围。
3. 仅对测试收件人完成一次待办推送、对账、核销。验证零更新与批次部分失败的处理。
4. 接入登录时验证错误 state、跨工作区、退出后再次访问和令牌刷新。导入开发指引后，要求助手生成只读示例并检查其身份来源。
