"""从已构建的 wheel 导出同版 Skill 和校验和。"""

import hashlib
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED


def prepare(folder: Path):
    wheel, = folder.glob("*.whl")
    source, = folder.glob("*.tar.gz")
    skill = folder / "emoo-sdk-skill.zip"
    with ZipFile(wheel) as package, ZipFile(skill, "w", ZIP_DEFLATED) as archive:
        archive.writestr("emoo-sdk/SKILL.md", package.read("emoo/SKILL.md"))
    checksums = "".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n"
                        for p in (wheel, source, skill))
    (folder / "SHA256SUMS").write_text(checksums, encoding="ascii")


if __name__ == "__main__":
    prepare(Path("dist"))
