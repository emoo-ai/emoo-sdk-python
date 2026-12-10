import json
import subprocess
from zipfile import ZipFile

import pytest

from scripts import assets, release


def test_release_retry_and_conflict(tmp_path, monkeypatch):
    with ZipFile(tmp_path / "emoo_sdk-0.1.2-py3-none-any.whl", "w") as wheel:
        wheel.writestr("emoo/SKILL.md", "skill")
    (tmp_path / "emoo_sdk-0.1.2.tar.gz").write_bytes(b"source")
    assets.prepare(tmp_path)
    assert len((tmp_path / "SHA256SUMS").read_text().splitlines()) == 3
    refs, calls = [], []
    draft = None

    def fake(*args):
        nonlocal draft
        calls.append(args)
        if args[0] == "api":
            if "matching-refs" in args[1]:
                return json.dumps(refs)
            if "commits/main" in args[1]:
                return "newer"
            assert args[-1] == "sha=first"
            refs.append(dict(ref="refs/tags/v0.1.2", object={"sha": "first"}))
        elif args[1] == "view":
            if draft is None:
                raise subprocess.CalledProcessError(1, "gh")
            return draft
        elif args[1] == "create":
            assert draft is None
            draft = "true"
        elif args[1] == "upload":
            if sum(c[1] == "upload" for c in calls) == 1:
                raise RuntimeError("interrupted")
        elif args[1] == "edit":
            assert "--latest=false" in args
            draft = "false"
        return ""

    monkeypatch.setattr(release, "gh", fake)
    with pytest.raises(RuntimeError, match="interrupted"):
        release.publish(tmp_path, "first")
    assert draft == "true"
    release.publish(tmp_path, "first")
    assert draft == "false"
    release.publish(tmp_path, "first")
    assert sum(c[1] == "upload" for c in calls) == 2
    with pytest.raises(RuntimeError, match="其他提交"):
        release.publish(tmp_path, "conflict")


def test_distribution_uses_published_bytes_and_only_fast_forwards(tmp_path, monkeypatch):
    import base64
    import hashlib
    from scripts import distribute

    name = "emoo_sdk-0.1.4-py3-none-any.whl"
    (tmp_path / name).write_bytes(b"rebuilt")
    published = b"official"
    digest = hashlib.sha256(published).hexdigest()
    state = dict(private="true", head="source", tag="source", digest=digest,
                 refs=[], tree="other", writes=[])

    def gh(*args):
        if args[0] == "release":
            dest = tmp_path / args[args.index("--dir") + 1]
            (dest / name).write_bytes(published)
            (dest / "SHA256SUMS").write_text(state["digest"] + "  " + name + "\n")
        elif "--method" in args:
            assert "PATCH" in args and "sha=commit" in args and not any("force" in a for a in args)
            state["writes"].append("patch")
        elif "matching-refs" in args[1]:
            return json.dumps(state["refs"])
        elif "tags/" in args[1]:
            return state["tag"]
        elif "commits/main" in args[1]:
            return state["head"]
        elif args[-1] == ".tree.sha":
            return state["tree"]
        else:
            return state["private"]

    def post(path, **data):
        state["writes"].append(path)
        if path == "git/blobs":
            assert base64.b64decode(data["content"]) == published
            return dict(sha="wheel")
        if path == "git/trees":
            files = {f["path"]: f for f in data["tree"]}
            assert files[name]["sha"] == "wheel"
            assert files["SOURCE"]["content"] == "source\n"
            assert files["SHA256SUMS"]["content"] == digest + "  " + name + "\n"
            return dict(sha="tree")
        if path == "git/commits":
            assert data["parents"] == (["old"] if state["refs"] else [])
            return dict(sha="commit")
        assert data == dict(ref="refs/heads/sdk-dist", sha="commit")

    monkeypatch.setattr(distribute, "gh", gh)
    monkeypatch.setattr(distribute, "post", post)
    for key in ("private", "tag", "digest"):
        with monkeypatch.context() as m, pytest.raises(RuntimeError):
            m.setitem(state, key, "wrong")
            distribute.mirror(tmp_path, "source")
    distribute.mirror(tmp_path, "older")
    assert state["writes"] == []
    distribute.mirror(tmp_path, "source")
    assert state["writes"][-1] == "git/refs"
    state["refs"] = [dict(ref="refs/heads/sdk-dist", object=dict(sha="old"))]
    distribute.mirror(tmp_path, "source")
    assert state["writes"][-1] == "patch"
    state.update(tree="tree", writes=[])
    distribute.mirror(tmp_path, "source")
    assert state["writes"] == ["git/blobs", "git/trees"]
