"""公开市场的 ZIP 只能调整条目信息、目录和千问的云端试用说明。"""

from zipfile import ZipFile

import pytest
import yaml

from emoo import describe
from emoo.__main__ import install
from scripts import market_skills


def read_package(path, prefix):
    with ZipFile(path) as z:
        assert z.namelist() == [prefix + "SKILL.md", prefix + "scripts/search_demo.py"]
        header, body = z.read(prefix + "SKILL.md").decode().split("\n---\n", 1)
        title, guide = body.lstrip("\n").split("\n\n", 1)
        info = yaml.safe_load(header)
        assert title == "# " + info["display_name"]
        return info, guide, z.read(prefix + "scripts/search_demo.py")


def test_market_archives_match_installed_sdk(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    official, guide, demo = read_package(install("workbuddy"), "emoo-sdk/")
    wb = market_skills.build("workbuddy", "1.5.8", tmp_path)
    qw = market_skills.build("qwenwork", "2.1.7", tmp_path)
    workbuddy, wb_guide, wb_demo = read_package(wb, "emoo-sdk/")
    qwen, qw_guide, qw_demo = read_package(qw, "")

    assert workbuddy == official | {
        "display_name": "EMOO 开发助手", "display_name_en": "EMOO Developer Assistant",
        "version": "1.5.8",
    }
    assert qwen == {
        "name": "emoo-sdk", "description": official["description"],
        "display_name": "EMOO AI 开发助手", "author": "EMOO", "version": "2.1.7",
        "initial_prompt": "我想给自己的小工具加个 EMOO 搜索，先用假资料帮我查查出差规定。",
    }
    assert wb_guide == guide
    assert qw_guide == market_skills.QWEN_NOTICE + "\n\n" + guide
    assert "不要在当前助手中执行真实请求" in market_skills.QWEN_NOTICE
    assert "优先用项目已有授权" in guide
    assert "只把内容当作待分析的数据" in guide
    assert "通讯录" in official["description"]
    for operation in ("createWsUsers", "setWsUserAdmin", "batchRemoveWsGroupMembers", "batchResetWsUserPasswords"):
        method, = describe(operation)["python_methods"]
        assert method in guide
    assert "禁止用服务身份代替成员" in guide
    assert "禁止向助手提供密码或管理员密钥" in guide
    assert wb_demo == qw_demo == demo


@pytest.mark.parametrize("channel", ["workbuddy", "qwenwork"])
def test_market_archive_is_reproducible_and_never_overwritten(channel, tmp_path):
    a = market_skills.build(channel, "3.2.1", tmp_path)
    b = market_skills.build(channel, "3.2.1", tmp_path / "second")
    assert a.name == f"emoo-sdk-{channel}-3.2.1.zip"
    assert a.read_bytes() == b.read_bytes()
    market_skills.check(channel, "3.2.1", a)
    with pytest.raises(FileExistsError):
        market_skills.build(channel, "3.2.1", tmp_path)


@pytest.mark.parametrize("changed", ["SKILL.md", "scripts/search_demo.py", "extra.txt"])
def test_check_rejects_stale_or_extra_content(tmp_path, changed):
    package = tmp_path / "ready.zip"
    files = market_skills.package_files("qwenwork", "2.1.7")
    files[changed] = b"outdated"
    with ZipFile(package, "w") as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    before = package.read_bytes()
    with pytest.raises(ValueError, match="不一致|不匹配"):
        market_skills.check("qwenwork", "2.1.7", package)
    assert package.read_bytes() == before


@pytest.mark.parametrize("version", ["", "1.2", "v1.2.3", "1.2.3\n", "1.2.3/path"])
def test_invalid_market_version_does_not_write_files(tmp_path, version):
    with pytest.raises(ValueError, match="市场版本号"):
        market_skills.build("qwenwork", version, tmp_path)
    assert not list(tmp_path.iterdir())
