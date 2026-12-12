import hashlib
import json
from io import BytesIO
from urllib.error import HTTPError

import pytest

from scripts import prepare_pypi as pypi


WHEEL = "emoo_sdk-0.1.5-py3-none-any.whl"
SOURCE = "emoo_sdk-0.1.5.tar.gz"
TAG = "v0.1.5"


def digest(data):
    return hashlib.sha256(data).hexdigest()


@pytest.fixture
def release(tmp_path, monkeypatch):
    (tmp_path / "pyproject.toml").write_text('[project]\nversion = "0.1.5"\n')
    files = {WHEEL: b"wheel", SOURCE: b"source", "emoo-sdk-skill.zip": b"skill"}
    files["SHA256SUMS"] = "".join(
        f"{digest(data)}  {name}\n" for name, data in files.items()
    ).encode()
    info = dict(tag_name=TAG, draft=False, prerelease=False, assets=[])
    ref = dict(ref="refs/tags/" + TAG, object=dict(type="commit", sha="current"))
    routes = {"git/ref/tags/" + TAG: ref, "releases/tags/" + TAG: info}
    for i, (name, data) in enumerate(files.items()):
        info["assets"].append(dict(name=name, id=i, digest="sha256:" + digest(data)))
        routes[f"releases/assets/{i}"] = data
    monkeypatch.setattr(pypi, "github", lambda path, **kwargs: routes[path])
    existing = []

    def read(url, timeout):
        assert url == "https://pypi.org/pypi/emoo-sdk/0.1.5/json"
        if not existing:
            raise HTTPError(url, 404, "not found", {}, None)
        return BytesIO(json.dumps({"urls": existing}).encode())

    monkeypatch.setattr(pypi, "urlopen", read)
    return tmp_path / "dist", info, routes, existing


@pytest.mark.parametrize("present", [(), (WHEEL,), (SOURCE,), (WHEEL, SOURCE)])
def test_only_missing_original_files(release, present):
    folder, _, _, existing = release
    packages = {WHEEL: b"wheel", SOURCE: b"source"}
    for name in present:
        existing.append(dict(filename=name, digests=dict(sha256=digest(packages.pop(name)))))
    pypi.prepare(folder, TAG, "current")
    assert {f.name: f.read_bytes() for f in folder.iterdir()} == packages


@pytest.mark.parametrize("problem", [
    "version", "sha", "draft", "prerelease", "tag_name", "missing", "digest", "checksums", "conflict",
])
def test_invalid_publication_writes_nothing(release, problem):
    folder, info, routes, existing = release
    if problem in ("draft", "prerelease"):
        info[problem] = True
    elif problem == "tag_name":
        info["tag_name"] = "v0.1.4"
    elif problem == "missing":
        info["assets"].pop()
    elif problem == "digest":
        routes["releases/assets/1"] = b"altered"
    elif problem == "checksums":
        data = routes["releases/assets/3"].replace(digest(b"source").encode(), b"wrong")
        routes["releases/assets/3"] = data
        info["assets"][3]["digest"] = "sha256:" + digest(data)
    elif problem == "conflict":
        existing.append(dict(filename=SOURCE, digests=dict(sha256="different")))
    with pytest.raises(ValueError):
        pypi.prepare(folder, "v0.1.4" if problem == "version" else TAG,
                     "other" if problem == "sha" else "current")
    assert not list(folder.glob("*"))


def test_network_error_is_not_a_missing_release(release, monkeypatch):
    folder, *_ = release

    def unavailable(url, timeout):
        raise HTTPError(url, 503, "unavailable", {}, None)

    monkeypatch.setattr(pypi, "urlopen", unavailable)
    with pytest.raises(HTTPError):
        pypi.prepare(folder, TAG, "current")
    assert not list(folder.iterdir())
