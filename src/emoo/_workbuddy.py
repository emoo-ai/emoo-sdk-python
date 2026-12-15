"""Build the same WorkBuddy skill from a wheel or an installed package."""

from pathlib import Path
from zipfile import ZIP_DEFLATED, Path as ZipPath, ZipFile, ZipInfo


def write_skill(source: Path | ZipPath, version: str, output: Path) -> None:
    intro = (source / "WORKBUDDY.md").read_text(encoding="utf-8")
    common = (source / "SKILL.md").read_text(encoding="utf-8")
    _, heading, guide = common.partition("## 真实接入前确认授权与身份")
    if not heading or not guide.strip() or intro.count("{version}") != 1:
        raise ValueError("WorkBuddy 技能缺少版本或接入指引")
    content = intro.replace("{version}", version).rstrip() + "\n\n" + heading + guide
    demo = (source / "_search_demo.py").read_bytes()
    with ZipFile(output, "x") as archive:
        for name, data in (("SKILL.md", content.encode()), ("scripts/search_demo.py", demo)):
            archive.writestr(ZipInfo(f"emoo-sdk/{name}"), data, compress_type=ZIP_DEFLATED)
