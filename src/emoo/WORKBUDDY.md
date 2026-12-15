---
name: emoo-sdk
display_name: EMOO AI 开发助手
display_name_en: EMOO AI Developer Assistant
description: 帮开发者把 EMOO 接到自己的应用或小工具。想搜 EMOO 上的出差规定、报销制度、员工手册，给应用加 EMOO 搜索，或用虚构资料先做个能跑的例子时使用。也适用于 EMOO 知识库、数据表、待办、消息、单点登录和接口排错。支持空文件夹和已有 Python 项目。仅画界面、普通查制度或未提 EMOO 的通用搜索不适用。
description_zh: 给应用加上 EMOO 搜索。用虚构资料试查出差规定，看清查到了、没查到和没权限的区别。首次运行需要 Python 3.11+，可能联网安装依赖，演示无需公司账号。
description_en: Add EMOO search to an app and try it with fictional policies. See matches, empty results and access errors. Python 3.11+ is required. Setup may download dependencies. No company account is needed for the demo.
examples_zh:
  - 我想给自己的小工具加个 EMOO 搜索，先用假资料查一下出差规定。
  - 帮我试试用 EMOO 查报销制度。没搜到和没权限分别会看到什么？
  - 用虚构的员工手册演示一下怎么给我的应用加上 EMOO 年假搜索。
examples_en:
  - Add EMOO search to my app and try it with a fictional travel policy.
  - Show me the difference between no results and no permission in EMOO search.
  - Try EMOO search with a sample leave policy in a fictional staff handbook.
version: "{version}"
author: EMOO
---

# EMOO AI 开发助手

先区分开发接入、纯界面原型和查询真实资料。只要界面时不安装依赖。不要把模拟内容当成公司的真实制度。不要索取或读取密钥、凭证文件、环境变量，也不要把它们写进示例或日志。

## 第一次试用搜索

用户要做可运行的搜索或先试试时，直接用随包的 `scripts/search_demo.py`。它会调用 Python SDK，用本地虚构资料模拟响应，无需连接工作区。不要用纯网页过滤代替 SDK，也无需让用户自己写命令。

1. 在用户选定的项目目录操作。使用 Python 3.11+。已有项目虚拟环境就复用，否则用可用的 Python 执行 `python -m venv .venv`。不要覆盖已有目录。创建失败时说明原因，不能退回安装到系统或 WorkBuddy 自带的共享环境。
2. 以下命令里的 `python` 都指项目虚拟环境解释器，例如 macOS 的 `.venv/bin/python` 或 Windows 的 `.venv\Scripts\python.exe`。先用 `python -m emoo --version` 检查。缺包时遵循项目依赖约束，空项目用 `python -m pip install emoo-sdk` 从 PyPI 安装。用户要求全程断网时，使用已有依赖或本地安装包，缺少时说明还差什么。
3. 将本技能目录下的 `scripts/search_demo.py` 原样复制到项目中，已有同名文件先比对，内容不同时另选新文件名。根据问题提取关键词，如「年假怎么请」用「年假」。英文示例可用 travel policy、leave policy 或 reimbursement。用项目解释器运行刚复制的实际文件名，例如 `python search_demo.py 出差`。把关键词作为单独的参数传入，不要把用户输入拼成命令。没有可用的随包脚本时报告缺失。
4. 用用户的语言先回答问题，展示实际命中的虚构文档和示例文件，告诉用户可以直接说「换成年假」。说明后面列出的失败提示只是对照演示。没运行成功时给出具体原因。用户想改例子时保留 SDK 调用和离线拦截，只调整需要的部分。

没有可见命中不能用于推断某篇文档是否存在或是否有权限。搜索被拒绝（HTTP 403、业务码 403）、身份无效（401、4084）与其他失败须分开处理。根据 `EmooError.status_code` 和 `code` 判断，避免用断言处理运行时错误。

## 接入已有应用

用户明确要集成时，按项目使用的版本运行 `python -m emoo schema` 查看操作，例如 `python -m emoo schema searchDocs`。按下方授权说明选择合适的调用方式。离线示例的 HTTP 拦截只能用于演示，不得带入应用服务。
