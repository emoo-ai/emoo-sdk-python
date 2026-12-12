"""验证正式 Release 的原始附件，只将 PyPI 缺少的文件放入 dist。"""

import hashlib
import json
import os
import subprocess
import tomllib
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen


def github(path: str, *, binary: bool = False):
    accept = "application/octet-stream" if binary else "application/vnd.github+json"
    data = subprocess.check_output([
        "gh", "api", "--hostname", "github.com", f"repos/emoo-ai/emoo-sdk-python/{path}",
        "-H", f"Accept: {accept}",
    ], timeout=90)
    return data if binary else json.loads(data)


def published(version: str) -> dict[str, str]:
    try:
        with urlopen(f"https://pypi.org/pypi/emoo-sdk/{version}/json", timeout=30) as response:
            files = json.load(response)["urls"]
    except HTTPError as error:
        if error.code == 404:
            return {}
        raise
    return {item["filename"]: item["digests"]["sha256"] for item in files}


def prepare(folder: Path, tag: str, sha: str) -> None:
    with (folder.parent / "pyproject.toml").open("rb") as config:
        version = tomllib.load(config)["project"]["version"]
    if tag != f"v{version}":
        raise ValueError(f"标签必须与项目版本一致，当前应为 v{version}")
    folder.mkdir(exist_ok=True)
    if folder.is_symlink() or any(folder.iterdir()):
        raise ValueError("上传目录必须是空目录")

    ref = github(f"git/ref/tags/{tag}")
    if (ref["ref"] != f"refs/tags/{tag}" or ref["object"]["type"] != "commit"
            or ref["object"]["sha"] != sha):
        raise ValueError("版本标签未直接指向本次运行的提交")
    release = github(f"releases/tags/{tag}")
    if release["tag_name"] != tag or release["draft"] or release["prerelease"]:
        raise ValueError("只能上传指定标签的正式 Release")

    names = (f"emoo_sdk-{version}-py3-none-any.whl", f"emoo_sdk-{version}.tar.gz")
    files = {}
    digests = {}
    for name in (*names, "SHA256SUMS"):
        assets = [item for item in release["assets"] if item["name"] == name]
        if len(assets) != 1:
            raise ValueError(f"正式附件缺失或重复 {name}")
        item = assets[0]
        files[name] = github(f"releases/assets/{int(item['id'])}", binary=True)
        digests[name] = hashlib.sha256(files[name]).hexdigest()
        if item["digest"] != "sha256:" + digests[name]:
            raise ValueError(f"GitHub 附件摘要不符 {name}")

    checksums = files["SHA256SUMS"].decode("ascii").splitlines()
    existing = published(version)
    for name in names:
        if [s for s in checksums if s.endswith(name)] != [f"{digests[name]}  {name}"]:
            raise ValueError(f"SHA256SUMS 校验失败 {name}")
        if name in existing and existing[name] != digests[name]:
            raise ValueError(f"PyPI 同名文件摘要不符 {name}")

    # 只有两个包都核对完成才允许写入，防止重跑时上传部分冲突的版本。
    for name in names:
        if name not in existing:
            (folder / name).write_bytes(files[name])
        print(name, digests[name], "已发布" if name in existing else "待上传")


if __name__ == "__main__":
    prepare(Path("dist"), os.environ["RELEASE_TAG"], os.environ["GITHUB_SHA"])
