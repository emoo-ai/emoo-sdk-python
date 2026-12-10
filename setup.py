"""同一 main 提交在源码安装、wheel、sdist 与发布重跑中使用同一版本。"""

import subprocess
from email.parser import Parser
from pathlib import Path

from setuptools import setup


def version():
    metadata = Path("PKG-INFO")
    if metadata.exists():  # 从 sdist 构建
        return Parser().parsestr(metadata.read_text(encoding="utf-8"))["Version"]
    if not Path(".git").exists():
        return "0.1.0.dev0"

    def git(*args):
        return subprocess.check_output(["git", *args], text=True).strip()

    if git("rev-parse", "--is-shallow-repository") == "true":
        raise RuntimeError("请使用完整 Git 历史或安装 Release 中的 wheel")
    return "0.1." + git("rev-list", "--first-parent", "--count", "HEAD")


if __name__ == "__main__":
    setup(version=version())
