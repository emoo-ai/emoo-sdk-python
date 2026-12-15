import json
import subprocess
from zipfile import ZipFile

import pytest

from scripts import assets, release


@pytest.fixture
def candidate(tmp_path):
    (tmp_path / "pyproject.toml").write_text('[project]\nversion = "0.1.2"\n')
    folder = tmp_path / "dist"
    folder.mkdir()
    with ZipFile(folder / "emoo_sdk-0.1.2-py3-none-any.whl", "w") as wheel:
        wheel.writestr("emoo_sdk-0.1.2.dist-info/METADATA", "Version: 0.1.2\n")
        wheel.writestr("emoo/SKILL.md", "## 真实接入前确认授权与身份\nshared")
        wheel.writestr("emoo/INTRO.md", "search demo")
        wheel.writestr("emoo/WORKBUDDY.md", "version: {version}")
        wheel.writestr("emoo/_search_demo.py", "mock demo")
    (folder / "emoo_sdk-0.1.2.tar.gz").write_bytes(b"source")
    assets.prepare(folder)
    with ZipFile(folder / "emoo-sdk-skill.zip") as skill:
        assert skill.read("emoo-sdk/SKILL.md").startswith(b"version: 0.1.2")
        assert skill.read("emoo-sdk/scripts/search_demo.py") == b"mock demo"
    assert len((folder / "SHA256SUMS").read_text().splitlines()) == 3
    return folder, {
        "GITHUB_EVENT_NAME": "workflow_dispatch", "GITHUB_REF": "refs/heads/main",
        "GITHUB_REPOSITORY": "emoo-ai/emoo-sdk-python", "GITHUB_SHA": "first",
        "RELEASE_TAG": "v0.1.2", "EXPECTED_VISIBILITY": "public",
    }


@pytest.mark.parametrize("override", [
    {"GITHUB_EVENT_NAME": "push"}, {"GITHUB_EVENT_NAME": "pull_request"},
    {"GITHUB_REF": "refs/heads/other"}, {"GITHUB_REPOSITORY": "another/emoo-sdk"},
    {"RELEASE_TAG": "v0.1.3"}, {"RELEASE_TAG": ""}, {"EXPECTED_VISIBILITY": ""},
    {"EXPECTED_VISIBILITY": "private"}, {"GITHUB_SHA": "stale"},
])
def test_wrong_target_never_writes(candidate, monkeypatch, override):
    folder, env = candidate

    def read_only(*args):
        assert args[0] == "api" and args[2] == "--jq"
        return {".visibility": "public", ".sha": "first"}[args[3]]

    monkeypatch.setattr(release, "gh", read_only)
    with pytest.raises(RuntimeError):
        release.publish(folder, env | override)


@pytest.mark.parametrize("visibility", ["private", "public"])
def test_release_retry_and_conflict(candidate, monkeypatch, visibility):
    folder, env = candidate
    env["EXPECTED_VISIBILITY"] = visibility
    refs, calls = [], []
    draft = None

    def fake(*args):
        nonlocal draft
        calls.append(args)
        if args[0] == "api":
            if args[-1] == ".visibility":
                return visibility
            if "matching-refs" in args[1]:
                return json.dumps(refs)
            if "commits/main" in args[1]:
                return "first"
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
            assert "--latest" in args
            draft = "false"
        return ""

    monkeypatch.setattr(release, "gh", fake)
    with pytest.raises(RuntimeError, match="interrupted"):
        release.publish(folder, env)
    assert draft == "true"
    release.publish(folder, env)
    assert draft == "false"
    release.publish(folder, env)
    assert sum(c[1] == "upload" for c in calls) == 2
    refs[0]["object"]["sha"] = "conflict"
    with pytest.raises(RuntimeError, match="其他提交"):
        release.publish(folder, env)
