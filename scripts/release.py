"""手动发布当前 main 的指定版本，所有写操作之前核对发布目标。"""

import json
import os
import subprocess
import tomllib
from collections.abc import Mapping
from pathlib import Path
from zipfile import ZipFile


def gh(*args: str) -> str:
    return subprocess.check_output(["gh", *args], text=True).strip()


def publish(folder: Path, env: Mapping[str, str]) -> None:
    if (env.get("GITHUB_EVENT_NAME") != "workflow_dispatch"
            or env.get("GITHUB_REF") != "refs/heads/main"
            or env.get("GITHUB_REPOSITORY") != "emoo-ai/emoo-sdk-python"):
        raise RuntimeError("仅允许在官方仓库从 main 手动发布")
    sha = env["GITHUB_SHA"]
    with (folder.parent / "pyproject.toml").open("rb") as config:
        version = tomllib.load(config)["project"]["version"]
    tag = "v" + version
    if env.get("RELEASE_TAG") != tag:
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
    visibility = env.get("EXPECTED_VISIBILITY")
    if visibility not in {"private", "public"} or gh("api", base, "--jq", ".visibility") != visibility:
        raise RuntimeError("仓库可见性与发布选择不符")
    if gh("api", f"{base}/commits/main", "--jq", ".sha") != sha:
        raise RuntimeError("main 已更新，请重新核对待发布版本")
    refs = json.loads(gh("api", f"{base}/git/matching-refs/tags/{tag}"))
    existing = next((r for r in refs if r["ref"] == f"refs/tags/{tag}"), None)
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
            return
        if draft != "true":
            raise RuntimeError("无法确认发布状态")
    gh("release", "upload", tag, "--clobber", *map(str, assets))
    head = gh("api", f"{base}/commits/main", "--jq", ".sha")
    latest = "--latest" if head == sha else "--latest=false"
    gh("release", "edit", tag, "--draft=false", latest)
    print(f"{tag} 发布完成")


if __name__ == "__main__":
    publish(Path("dist"), os.environ)
