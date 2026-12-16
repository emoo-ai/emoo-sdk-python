"""为已有市场条目生成提审包。只写本地文件，市场版本独立于 SDK。"""

import argparse
import hashlib
import re
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile, ZipInfo

import yaml

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "src/emoo"

# 与 scripts/assets.py 一样，只使用当前检出的源码，避免从旧版 SDK 打包。
sys.path.insert(0, str(SOURCE))
try:
    from _workbuddy import market_skill
finally:
    sys.path.pop(0)

QWEN_NOTICE = (
    "本技能用于开发接入和虚构资料试用。在当前助手里只运行离线示例，不连接企业系统。"
    "要接入真实数据时，先确认授权方式，再提供供用户在自有后台运行的代码。"
    "不要在当前助手中执行真实请求，也不要让用户上传凭据或公司资料。"
)


def package_files(channel: str, version: str) -> dict[str, bytes]:
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise ValueError("市场版本号应为 X.Y.Z")
    skill = market_skill(SOURCE, version=version)
    header, body = skill.split("\n---\n", 1)
    info = yaml.safe_load(header)
    title, sep, guide = body.lstrip("\n").partition("\n\n")
    if title != "# " + info["display_name"] or not sep:
        raise ValueError("技能标题与展示名不一致")

    if channel == "workbuddy":
        prefix = "emoo-sdk/"
        # 保留市场已发布的中英文名称和原有 YAML 格式。
        names = {"display_name": "EMOO 开发助手", "display_name_en": "EMOO Developer Assistant"}
        for key, value in names.items():
            header = header.replace(f"\n{key}: {info[key]}\n", f"\n{key}: {value}\n")
        if yaml.safe_load(header) != info | names:
            raise ValueError("WorkBuddy 市场展示名未正确写入")
        title = "# " + names["display_name"]
    elif channel == "qwenwork":
        prefix = ""
        fields = ("name", "description", "display_name", "author", "version")
        listing = {key: info[key] for key in fields}
        listing["initial_prompt"] = "我想给自己的小工具加个 EMOO 搜索，先用假资料帮我查查出差规定。"
        header = "---\n" + yaml.safe_dump(
            listing, allow_unicode=True, sort_keys=False, width=1200
        ).rstrip()
        guide = QWEN_NOTICE + "\n\n" + guide
    else:
        raise ValueError("未知市场")

    content = f"{header}\n---\n\n{title}\n\n{guide}"
    return {
        prefix + "SKILL.md": content.encode(),
        prefix + "scripts/search_demo.py": (SOURCE / "_search_demo.py").read_bytes(),
    }


def check(channel: str, version: str, package: Path) -> None:
    """校验发布前选中的实际 ZIP，忽略压缩时间和文件顺序。"""
    expected = package_files(channel, version)
    with ZipFile(package) as archive:
        if sorted(archive.namelist()) != sorted(expected):
            raise ValueError("市场包目录或文件清单不匹配")
        for name, data in expected.items():
            if archive.getinfo(name).file_size != len(data) or archive.read(name) != data:
                raise ValueError(f"{name} 与当前源码生成的市场内容不一致")


def build(channel: str, version: str, folder: Path) -> Path:
    files = package_files(channel, version)
    folder.mkdir(parents=True, exist_ok=True)
    package = folder / f"emoo-sdk-{channel}-{version}.zip"
    with ZipFile(package, "x") as archive:
        for path, data in files.items():
            item = ZipInfo(path)
            item.create_system = 3
            item.external_attr = 0o100644 << 16
            archive.writestr(item, data, compress_type=ZIP_DEFLATED)
    return package


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("channel", choices=["workbuddy", "qwenwork"])
    parser.add_argument("version", help="目标市场包版本 X.Y.Z")
    parser.add_argument("--check", type=Path, metavar="ZIP", help="只核对已有提审包")
    args = parser.parse_args()
    try:
        path = args.check or build(args.channel, args.version, ROOT / "build/market")
        check(args.channel, args.version, path)
    except (ValueError, OSError, BadZipFile) as exc:
        parser.error(str(exc))
    print(hashlib.sha256(path.read_bytes()).hexdigest(), path)
