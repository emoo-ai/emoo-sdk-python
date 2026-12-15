"""检查 Git 分发的两个插件入口和演示文件，不依赖宿主登录。"""

import json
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
    assert listing["displayName"] == claude["displayName"]
    assert 0 < len(listing["shortDescription"]) <= 30
    assert 0 < len(listing["defaultPrompt"]) <= 3
    assert all(0 < len(p) <= 128 for p in listing["defaultPrompt"])
    assert listing["composerIcon"] == listing["logo"] == claude["icon"]
    assert (PLUGIN / listing["logo"]).is_file()


def test_plugin_uses_sdk_demo():
    _, header, body = (SKILL / "SKILL.md").read_text(encoding="utf-8").split("---", 2)
    assert yaml.safe_load(header)["name"] == SKILL.name
    assert "scripts/search_demo.py" in body
    demo = SKILL / "scripts/search_demo.py"
    assert not demo.is_symlink()
    assert demo.read_bytes() == (ROOT / "src/emoo/_search_demo.py").read_bytes()
