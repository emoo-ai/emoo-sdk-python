"""核对安装包、Release 和本地生成的 WorkBuddy 技能。"""

import tomllib
from importlib.metadata import version
from pathlib import Path
from zipfile import ZipFile

import pytest
import yaml

import emoo
from emoo.__main__ import install
from scripts import assets

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = Path(emoo.__file__).parent


def test_workbuddy_package(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    local = install("workbuddy")
    with ZipFile(local) as archive:
        assert sorted(archive.namelist()) == ["emoo-sdk/SKILL.md", "emoo-sdk/scripts/search_demo.py"]
        skill = archive.read("emoo-sdk/SKILL.md").decode()
        demo = archive.read("emoo-sdk/scripts/search_demo.py")
    assert demo == (ROOT / "src/emoo/_search_demo.py").read_bytes()
    assert demo == (PACKAGE / "_search_demo.py").read_bytes()
    _, header, body = skill.split("---", 2)
    info = yaml.safe_load(header)
    assert info["name"] == "emoo-sdk"
    assert info["version"] == version("emoo-sdk") == tomllib.loads(
        (ROOT / "pyproject.toml").read_text()
    )["project"]["version"]
    for field in ("display_name", "display_name_en", "description", "description_zh",
                  "description_en", "author"):
        assert isinstance(info[field], str) and info[field].strip()
    for field in ("examples_zh", "examples_en"):
        assert isinstance(info[field], list) and info[field]
        assert all(isinstance(item, str) and item.strip() for item in info[field])
    assert "scripts/search_demo.py" in body
    assert "EMOO_BASE_URL" in body
    assert "display_name:" not in install("codex").read_text()

    # CI 解压保存同一次构建的 Release 附件，核对每个文件的内容。
    release = ROOT / "dist/emoo-sdk-skill.zip"
    if release.exists():
        with ZipFile(release) as bundle:
            assert sorted(bundle.namelist()) == ["emoo-sdk/SKILL.md", "emoo-sdk/scripts/search_demo.py"]
            assert bundle.read("emoo-sdk/SKILL.md").decode() == skill
            assert bundle.read("emoo-sdk/scripts/search_demo.py") == demo


def test_reject_mismatched_wheel(tmp_path):
    (tmp_path / "emoo_sdk-0.1.7.tar.gz").touch()
    with ZipFile(tmp_path / "emoo_sdk-0.1.7-py3-none-any.whl", "w") as package:
        package.writestr("emoo_sdk-0.1.7.dist-info/METADATA", "Version: 0.1.6\n")
    with pytest.raises(ValueError, match="版本"):
        assets.prepare(tmp_path)
    assert not (tmp_path / "emoo-sdk-skill.zip").exists()
