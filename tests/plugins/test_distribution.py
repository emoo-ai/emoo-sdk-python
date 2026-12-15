"""检查 Git 分发的两个插件入口和演示文件，不依赖宿主登录。"""

import json
import struct
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
PLUGIN = ROOT / "plugins/emoo-sdk"
SKILL = PLUGIN / "skills/emoo-sdk"


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_markets_resolve_same_plugin():
    codex = read_json(ROOT / ".agents/plugins/marketplace.json")
    claude = read_json(ROOT / ".claude-plugin/marketplace.json")
    assert codex["name"] == claude["name"] == "emoo-ai"
    a, = codex["plugins"]
    b, = claude["plugins"]
    assert a["name"] == b["name"] == PLUGIN.name
    assert a["source"] == {"source": "local", "path": b["source"]}
    assert ROOT / b["source"] == PLUGIN
    assert a["policy"]["installation"] == "AVAILABLE"


def test_plugin_metadata():
    codex = read_json(PLUGIN / ".codex-plugin/plugin.json")
    claude = read_json(PLUGIN / ".claude-plugin/plugin.json")
    assert codex["name"] == claude["name"] == PLUGIN.name
    assert codex["version"] == claude["version"]
    assert codex["requires_local_executor"] is True
    assert PLUGIN / codex["skills"] == SKILL.parent
    listing = codex["interface"]
    workbuddy = (ROOT / "src/emoo/WORKBUDDY.md").read_text(encoding="utf-8")
    header = yaml.safe_load(workbuddy.split("---", 2)[1])
    assert listing["displayName"] == claude["displayName"] == header["display_name"]
    assert listing["displayName"] == "EMOO AI 开发助手"
    assert header["display_name_en"] == "EMOO AI Developer Assistant"
    assert listing["brandColor"] == "#7429EC"
    assert 0 < len(listing["shortDescription"]) <= 30
    assert 0 < len(listing["defaultPrompt"]) <= 3
    assert all(0 < len(p) <= 128 for p in listing["defaultPrompt"])
    assert listing["composerIcon"] == listing["logo"] == claude["icon"]
    icon = (PLUGIN / listing["logo"]).read_bytes()
    assert icon.startswith(b"\x89PNG\r\n\x1a\n")
    assert struct.unpack(">II", icon[16:24]) == (512, 512)
    assert len(icon) <= 500 * 1024


def test_plugin_uses_sdk_demo():
    _, header, body = (SKILL / "SKILL.md").read_text(encoding="utf-8").split("---", 2)
    assert yaml.safe_load(header)["name"] == SKILL.name
    assert "scripts/search_demo.py" in body
    demo = SKILL / "scripts/search_demo.py"
    assert not demo.is_symlink()
    assert demo.read_bytes() == (ROOT / "src/emoo/_search_demo.py").read_bytes()


def test_distributed_skills_share_body_and_demo(tmp_path):
    """A platform may change the listing, never fork the integration guide."""
    from zipfile import ZipFile

    from emoo._workbuddy import write_skill

    package = tmp_path / "emoo-sdk.zip"
    write_skill(ROOT / "src/emoo", "0.0.1", package)
    with ZipFile(package) as archive:
        workbuddy = archive.read("emoo-sdk/SKILL.md").decode()
        assert archive.read("emoo-sdk/scripts/search_demo.py") == (
            SKILL / "scripts/search_demo.py"
        ).read_bytes()
    plugin = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    project = (ROOT / "src/emoo/SKILL.md").read_text(encoding="utf-8")
    assert plugin.split("\n---\n", 1)[0] == project.split("\n---\n", 1)[0]
    assert plugin.split("\n---\n", 1)[1] == workbuddy.split("\n---\n", 1)[1]
    assert project[project.index("## 真实接入前确认授权与身份"):] in plugin
