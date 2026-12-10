"""只发布已验证的 main 提交。失败后可以重跑，已发布资产不覆盖。"""

import json
import os
import subprocess
from pathlib import Path
from zipfile import ZipFile


def gh(*args: str) -> str:
    return subprocess.check_output(["gh", *args], text=True).strip()


def publish(folder: Path, sha: str) -> None:
    wheel, = folder.glob("emoo_sdk-*-py3-none-any.whl")
    version = wheel.name.split("-")[1]
    tag = "v" + version
    assets = [wheel, folder / f"emoo_sdk-{version}.tar.gz",
              folder / "emoo-sdk-skill.zip", folder / "SHA256SUMS"]
    if not all(p.is_file() for p in assets):
        raise RuntimeError("发布文件不完整")
    with ZipFile(wheel) as package:
        if package.testzip() is not None:
            raise RuntimeError("wheel 已损坏")
    base = "repos/{owner}/{repo}"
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
    if os.environ["GITHUB_REF"] != "refs/heads/main":
        raise SystemExit("只能发布 main")
    publish(Path("dist"), os.environ["GITHUB_SHA"])
