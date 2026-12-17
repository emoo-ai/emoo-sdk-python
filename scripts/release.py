"""发布官方 main 的已测试版本，已有正式版不可覆盖。"""

import json
import os
import re
import subprocess
import tomllib
from collections.abc import Mapping
from pathlib import Path
from zipfile import ZipFile


def gh(*args: str) -> str:
    return subprocess.check_output(["gh", *args], text=True).strip()


def publish(folder: Path, env: Mapping[str, str]) -> str | None:
    event = env.get("GITHUB_EVENT_NAME")
    if (event not in {"workflow_dispatch", "push"}
            or env.get("GITHUB_REF") != "refs/heads/main"
            or env.get("GITHUB_REPOSITORY") != "emoo-ai/emoo-sdk-python"):
        raise RuntimeError("仅允许在官方仓库从 main 发布")
    sha = env["GITHUB_SHA"]
    with (folder.parent / "pyproject.toml").open("rb") as config:
        version = tomllib.load(config)["project"]["version"]
    tag = "v" + version
    automatic = event == "push"
    if automatic and not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", tag):
        raise RuntimeError("自动发布需要 X.Y.Z 格式的正式版本号")
    if not automatic and env.get("RELEASE_TAG") != tag:
        raise RuntimeError(f"标签必须与项目版本一致，当前应为 {tag}")
    wheel = folder / f"emoo_sdk-{version}-py3-none-any.whl"
    assets = [wheel, folder / f"emoo_sdk-{version}.tar.gz",
              folder / "emoo-sdk-skill.zip", folder / "SHA256SUMS"]
    if not all(p.is_file() for p in assets):
        raise RuntimeError("发布文件不完整")
    with ZipFile(wheel) as package:
        if package.testzip() is not None:
            raise RuntimeError("wheel 已损坏")
    base = "repos/{owner}/{repo}"
    visibility = "public" if automatic else env.get("EXPECTED_VISIBILITY")
    if visibility not in {"private", "public"} or gh("api", base, "--jq", ".visibility") != visibility:
        raise RuntimeError("仓库可见性与发布选择不符")
    if gh("api", f"{base}/commits/main", "--jq", ".sha") != sha:
        raise RuntimeError("main 已更新，请重新核对待发布版本")
    refs = json.loads(gh("api", f"{base}/git/matching-refs/tags/{tag}"))
    existing = next((r for r in refs if r["ref"] == f"refs/tags/{tag}"), None)
    if automatic:
        latest = gh("api", f"{base}/releases/latest", "--jq", ".tag_name")
        if latest == tag and existing and existing["object"]["sha"] != sha:
            print(f"{tag} 已发布，版本没有变化，跳过发布")
            return None
        if tuple(map(int, version.split("."))) < tuple(map(int, latest.removeprefix("v").split("."))):
            raise RuntimeError(f"项目版本 {tag} 低于已发布版本 {latest}")
    if existing:
        if existing["object"]["sha"] != sha:
            raise RuntimeError(f"{tag} 已指向其他提交，拒绝覆盖")
    else:
        gh("api", f"{base}/git/refs", "-f", f"ref=refs/tags/{tag}", "-f", f"sha={sha}")

    # gh release view 也能查看草稿。查询失败时 create 会拒绝同名发布。
    try:
        draft = gh("release", "view", tag, "--json", "isDraft", "--jq", ".isDraft")
    except subprocess.CalledProcessError:
        gh("release", "create", tag, "--verify-tag", "--draft", "--title", tag, "--generate-notes")
    else:
        if draft == "false":
            print(f"{tag} 已发布")
            return tag
        if draft != "true":
            raise RuntimeError("无法确认发布状态")
    gh("release", "upload", tag, "--clobber", *map(str, assets))
    head = gh("api", f"{base}/commits/main", "--jq", ".sha")
    if automatic and head != sha:
        raise RuntimeError("上传期间 main 已更新，保留草稿，停止自动发布")
    latest = "--latest" if head == sha else "--latest=false"
    gh("release", "edit", tag, "--draft=false", latest)
    print(f"{tag} 发布完成")
    return tag


if __name__ == "__main__":
    tag = publish(Path("dist"), os.environ)
    if tag and os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
            print(f"release_tag={tag}", file=output)
