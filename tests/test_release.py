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
    {"GITHUB_EVENT_NAME": "pull_request"}, {"GITHUB_EVENT_NAME": "workflow_run"},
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


@pytest.mark.parametrize("event,visibility", [
    ("workflow_dispatch", "private"), ("workflow_dispatch", "public"), ("push", "public"),
])
def test_release_retry_and_conflict(candidate, monkeypatch, event, visibility):
    folder, env = candidate
    env.update(GITHUB_EVENT_NAME=event, EXPECTED_VISIBILITY=visibility)
    if event == "push":
        del env["RELEASE_TAG"], env["EXPECTED_VISIBILITY"]
    refs, calls = [], []
    draft = None
    head = "first"

    def fake(*args):
        nonlocal draft, head
        calls.append(args)
        if args[0] == "api":
            if args[-1] == ".visibility":
                return visibility
            if args[-1] == ".tag_name":
                return "v0.1.2" if draft == "false" else "v0.1.1"
            if "matching-refs" in args[1]:
                return json.dumps(refs)
            if "commits/main" in args[1]:
                return head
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
                if event == "push":
                    head = "new"
                else:
                    raise RuntimeError("interrupted")
        elif args[1] == "edit":
            assert "--latest" in args
            draft = "false"
        return ""

    monkeypatch.setattr(release, "gh", fake)
    with pytest.raises(RuntimeError, match="main 已更新" if event == "push" else "interrupted"):
        release.publish(folder, env)
    assert draft == "true"
    head = "first"
    assert release.publish(folder, env) == "v0.1.2"
    assert draft == "false"
    assert release.publish(folder, env) == "v0.1.2"
    assert sum(c[1] == "upload" for c in calls) == 2
    refs[0]["object"]["sha"] = "conflict"
    if event == "push":
        calls.clear()
        assert release.publish(folder, env) is None
        assert all(c[0] == "api" and "-f" not in c for c in calls)
        draft = "true"
    with pytest.raises(RuntimeError, match="其他提交"):
        release.publish(folder, env)


@pytest.mark.parametrize("visibility,latest,error", [
    ("private", "v0.1.1", "可见性"),
    ("public", "v0.1.10", "低于"),
])
def test_automatic_release_refuses_private_and_older_versions(candidate, monkeypatch, visibility, latest, error):
    folder, env = candidate

    def read_only(*args):
        assert args[0] == "api" and "-f" not in args
        if "matching-refs" in args[1]:
            return "[]"
        return {".visibility": visibility, ".sha": "first", ".tag_name": latest}[args[-1]]

    monkeypatch.setattr(release, "gh", read_only)
    with pytest.raises(RuntimeError, match=error):
        release.publish(folder, env | {"GITHUB_EVENT_NAME": "push", "EXPECTED_VISIBILITY": "private"})
