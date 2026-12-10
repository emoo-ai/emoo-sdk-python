"""开发辅助命令。保持原有 emoo CLI 的命令和配置不变。"""

import argparse
import asyncio
import json
import os
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

import httpx

from . import Emoo, EmooError, __version__, describe, operations


def install(target: str) -> Path:
    source = Path(__file__).with_name("SKILL.md").read_bytes()
    if target == "workbuddy":
        path = Path("emoo-sdk.zip")
        with ZipFile(path, "x", ZIP_DEFLATED) as archive:
            archive.writestr("emoo-sdk/SKILL.md", source)
    else:
        root = ".agents" if target == "codex" else ".claude"
        path = Path(root, "skills/emoo-sdk/SKILL.md")
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists() and path.read_bytes() == source:
            return path
        with path.open("xb") as dest:
            dest.write(source)
    return path


async def check() -> None:
    async with Emoo.from_env() as client:
        workspace = await client.workspace.get()
        print(f"连接成功，工作区 ID {workspace.workspace_id}，SDK {__version__}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="cmd", required=True)
    schema = commands.add_parser("schema", help="离线列出操作，或查看单项参数")
    schema.add_argument("operation", nargs="?")
    skill = commands.add_parser("skill", help="安装项目指引，WorkBuddy 生成本地导入包")
    skill.add_argument("target", choices=["codex", "claude", "workbuddy"])
    commands.add_parser("check", help="只读验证凭证和工作区，不输出密钥")
    args = parser.parse_args()
    if args.cmd == "schema":
        if args.operation and args.operation not in operations():
            parser.error("未知操作，请先执行 python -m emoo schema")
        data = describe(args.operation) if args.operation else operations()
        print(json.dumps(data, ensure_ascii=False, indent=2))
    elif args.cmd == "skill":
        try:
            print(install(args.target))
        except FileExistsError as exc:
            parser.error(f"已有不同文件或同名压缩包，请先检查并移走旧文件 {exc.filename}")
    else:
        if not os.getenv("EMOO_BASE_URL"):
            parser.error("请设置 EMOO_BASE_URL")
        try:
            asyncio.run(check())
        except EmooError as exc:
            parser.error(f"连接失败，HTTP {exc.status_code}，EMOO {exc.code}")
        except ValueError as exc:
            parser.error(str(exc))
        except httpx.HTTPError as exc:
            parser.error(f"连接失败，请检查网络和配置（{type(exc).__name__}）")


if __name__ == "__main__":
    main()
