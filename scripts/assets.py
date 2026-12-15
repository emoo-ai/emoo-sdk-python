"""从已构建的 wheel 导出同版 Skill 和校验和。"""

import hashlib
import sys
from email.parser import BytesParser
from pathlib import Path
from zipfile import Path as ZipPath, ZipFile

# 构建环境未安装 SDK 或其运行依赖。只导入纯标准库打包器。
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src" / "emoo"))
try:
    from _workbuddy import write_skill
finally:
    sys.path.pop(0)


def prepare(folder: Path):
    wheel, = folder.glob("*.whl")
    source, = folder.glob("*.tar.gz")
    skill = folder / "emoo-sdk-skill.zip"
    with ZipFile(wheel) as package:
        metadata, = [name for name in package.namelist() if name.endswith(".dist-info/METADATA")]
        version = BytesParser().parsebytes(package.read(metadata), headersonly=True)["Version"]
        if not version or not wheel.name.startswith(f"emoo_sdk-{version}-"):
            raise ValueError("wheel 版本与文件名不一致")
        write_skill(ZipPath(package, "emoo/"), version, skill)
    checksums = "".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n"
                        for p in (wheel, source, skill))
    (folder / "SHA256SUMS").write_text(checksums, encoding="ascii")


if __name__ == "__main__":
    prepare(Path("dist"))
