"""Assemble the shared developer skill for plugin and WorkBuddy distribution."""

from pathlib import Path
from zipfile import ZIP_DEFLATED, Path as ZipPath, ZipFile, ZipInfo


def market_skill(source: Path | ZipPath, *, version: str | None = None) -> str:
    """Share one script-based demo and the installed SDK's integration guide."""
    common = (source / "SKILL.md").read_text(encoding="utf-8")
    intro = (source / "INTRO.md").read_text(encoding="utf-8")
    _, heading, guide = common.partition("## 真实接入前确认授权与身份")
    if not heading or not guide.strip() or not intro.strip():
        raise ValueError("技能缺少试用或接入指引")
    if version is None:
        header, sep, _ = common.partition("\n---\n")
        if not sep or not header.startswith("---\n"):
            raise ValueError("技能缺少元数据")
        header += sep
    else:
        header = (source / "WORKBUDDY.md").read_text(encoding="utf-8")
        if header.count("{version}") != 1:
            raise ValueError("WorkBuddy 技能缺少版本")
        header = header.replace("{version}", version)
    return header.rstrip() + "\n\n" + intro.rstrip() + "\n\n" + heading + guide


def write_skill(source: Path | ZipPath, version: str, output: Path) -> None:
    content = market_skill(source, version=version)
    demo = (source / "_search_demo.py").read_bytes()
    with ZipFile(output, "x") as archive:
        for name, data in (("SKILL.md", content.encode()), ("scripts/search_demo.py", demo)):
            archive.writestr(ZipInfo(f"emoo-sdk/{name}"), data, compress_type=ZIP_DEFLATED)
