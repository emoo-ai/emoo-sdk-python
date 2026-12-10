"""把已发布的原始 wheel 放在私有 sdk-dist 分支，供跨仓库升级读取。"""

import base64
import hashlib
import json
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.release import gh


def post(path, **data):
    return json.loads(subprocess.check_output(
        ["gh", "api", "repos/{owner}/{repo}/" + path, "--input", "-"],
        input=json.dumps(data), text=True,
    ))


def mirror(folder: Path, sha: str):
    base = "repos/{owner}/{repo}"
    if gh("api", base, "--jq", ".private") != "true":
        raise RuntimeError("仅允许在私有 SDK 仓库内分发")
    branch = "sdk-dist"
    ref = "refs/heads/" + branch
    refs = json.loads(gh("api", base + "/git/matching-refs/heads/" + branch))
    parent = next((r["object"]["sha"] for r in refs if r["ref"] == ref), None)
    if gh("api", base + "/commits/main", "--jq", ".sha") != sha:
        print("已有更新的 main，跳过旧提交")
        return
    wheel, = folder.glob("emoo_sdk-*-py3-none-any.whl")
    tag = "v" + wheel.name.split("-")[1]
    if gh("api", base + "/git/ref/tags/" + tag, "--jq", ".object.sha") != sha:
        raise RuntimeError("发布标签与源码提交不一致")

    # 重跑时本次构建的 ZIP 时间戳可能不同，始终从已发布附件取包。
    with TemporaryDirectory() as dest:
        gh("release", "download", tag, "--dir", dest, "-p", wheel.name, "-p", "SHA256SUMS")
        data = (Path(dest) / wheel.name).read_bytes()
        checksum = hashlib.sha256(data).hexdigest() + "  " + wheel.name
        if checksum not in (Path(dest) / "SHA256SUMS").read_text().splitlines():
            raise RuntimeError("正式安装包校验失败")

    blob = post("git/blobs", content=base64.b64encode(data).decode("ascii"), encoding="base64")
    files = [
        dict(path=wheel.name, sha=blob["sha"]),
        dict(path="SHA256SUMS", content=checksum + "\n"),
        dict(path="SOURCE", content=sha + "\n"),
    ]
    tree = post("git/trees", tree=[dict(type="blob", mode="100644", **f) for f in files])["sha"]
    if parent and gh("api", base + "/git/commits/" + parent, "--jq", ".tree.sha") == tree:
        print("正式包已同步", checksum)
        return
    commit = post("git/commits", message=f"chore: 同步正式安装包 {tag}",
                  tree=tree, parents=[parent] if parent else [],
                  author=dict(name="github-actions[bot]",
                              email="41898282+github-actions[bot]@users.noreply.github.com"))
    if parent:
        # 只允许快进，避免并发发布或重跑把新版覆盖掉。
        gh("api", "--method", "PATCH", base + "/git/refs/heads/" + branch, "-f", "sha=" + commit["sha"])
    else:
        post("git/refs", ref=ref, sha=commit["sha"])
    print("正式包已同步", checksum)


if __name__ == "__main__":
    if os.environ["GITHUB_REF"] != "refs/heads/main":
        raise SystemExit("只同步 main 的正式包")
    mirror(Path("dist"), os.environ["GITHUB_SHA"])
