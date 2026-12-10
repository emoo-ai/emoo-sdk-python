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
