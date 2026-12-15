---
name: emoo-sdk
description: 帮开发者给应用、小工具或空项目接入 EMOO 搜索，用虚构资料试查出差规定、报销或年假，或用 EMOO Python SDK 对接知识库、数据表、待办或排查接口。Use for EMOO Python integrations and local search demos. 普通查制度、只画界面和与 EMOO 无关的搜索无需使用。
---

# EMOO AI 开发助手

根据用户的目标区分试用、正式接入和纯界面原型。只画界面时不安装依赖。演示使用虚构资料，不需要公司账号。不要索取、读取或输出密钥、凭证文件或环境变量。

## 第一次试用

1. 在用户选定的项目中复用项目的 Python 3.11+ 虚拟环境。空目录用 `python3 -m venv .venv`（Windows 用 `py -m venv .venv`）。保留已有文件，不改系统环境。下文的 `python` 指项目解释器，如 `.venv/bin/python` 或 `.venv\Scripts\python.exe`。
2. 用 `python -m emoo --version` 确认 SDK。已有项目按项目依赖约束操作。新环境缺包时用 `python -m pip install emoo-sdk`，通过正常的包管理器安装并复核版本。安装受限时说明需要允许下载依赖，或使用用户提供的离线安装包。不要搜索项目外的缓存、解包临时文件或降级拼装依赖。用户要求完全离线时不要联网。
3. 将与本文件同目录的 `scripts/search_demo.py` 原样复制到项目，若同名文件不同则换名。用项目解释器执行副本，例如 `python search_demo.py 出差`。用简短关键词（年假、报销、travel policy、leave policy），按单独参数传入。追问换词时重跑同一脚本。演示脚本调用 SDK，在发送 HTTP 请求前返回模拟响应。不要连接企业工作区或运行 `emoo check`。
4. 先回答用户的问题，注明资料虚构，给出运行过的文件和下一句可以问的话。区分实际模拟命中与后续错误对照。未运行成功时说明卡点，保留可运行的脚本和重试方法，不编造结果。

## 接入已有应用

- 按安装版本运行 `python -m emoo schema` 查操作，用 `python -m emoo schema searchDocs` 等确认参数及 Python 方法。正式接入前移除演示拦截，参考 [SDK 使用说明](https://github.com/emoo-ai/emoo-sdk-python#readme)。
- 真实接入需要管理员授权。固定脚本用最小权限的绑定用户，多用户应用由可信后端核验登录身份并映射成员。映射缺失时拒绝访问，不接受前端直接指定的成员身份，不回退到管理员。仅按用户授权范围读取或写入。
- 空结果只表示当前可见范围内没有命中。搜索被拒绝（HTTP 403、业务码 403）和身份无效（401、4084）分开提示。根据 `EmooError.status_code` 和 `code` 识别失败，其他错误单独报告。
