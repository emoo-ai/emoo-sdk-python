# EMOO AI 开发助手

在一个空项目里说「我想给自己的小工具加个 EMOO 搜索，先用假资料查一下出差规定。」再说「换成年假呢？」。助手会用虚构的员工手册运行 Python 示例。安装插件本身不会安装依赖，也不会连接 EMOO。

需要 Python 3.11+。首次准备环境时可能需要允许助手从包管理器下载 `emoo-sdk` 及其依赖。演示无需公司账号。接入公司数据时，优先复用可信后台已有的企业应用授权和成员映射。需要新开通时再联系工作区管理员。不要将密钥发给助手。

## 安装和更新

Codex 用户在终端依次运行下面两行。

```bash
codex plugin marketplace add emoo-ai/emoo-sdk-python
codex plugin add emoo-sdk@emoo-ai
```

Claude Code 用户在会话中输入下面这行。

```text
/plugin install emoo-sdk --marketplace emoo-ai/emoo-sdk-python
```

更新前确认插件来源为 `emoo-ai`。更新后新开会话。插件和项目中安装的 Python 包分别更新。

- Codex 先用 `codex plugin marketplace upgrade emoo-ai` 刷新市场，再用 `codex plugin list --marketplace emoo-ai` 核对已安装版本。若仍是旧版，重新运行 `codex plugin add emoo-sdk@emoo-ai` 后再核对。
- Claude Code 先刷新市场，再更新插件。跳过第一步可能会把缓存的旧版误报为最新版。在终端依次运行以下命令，确认 `emoo-sdk@emoo-ai` 的版本和启用状态，更新后重启 Claude Code。

```bash
claude plugin marketplace update emoo-ai
claude plugin update emoo-sdk@emoo-ai
claude plugin list
```

[其他安装方式](https://github.com/emoo-ai/emoo-sdk-python#developer-plugins) · [反馈](https://github.com/emoo-ai/emoo-sdk-python/issues)

## Try it in English

Ask the assistant to add EMOO search to your app using a fictional travel policy. Then ask about the leave policy. The assistant uses Python 3.11 or later in your project and may need permission to download the SDK and its dependencies. The script simulates search responses locally. No company account is needed for this example. For real data, reuse your backend’s existing app authorization and member mapping. Contact your workspace administrator if you need new access. Keep credentials on your server.
