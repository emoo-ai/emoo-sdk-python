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
