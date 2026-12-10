"""对比 emooSearch 与随包契约。传入 emooSearch 仓库根目录，无需数据库或凭证。"""

import argparse
import json
from pathlib import Path


def contracts(folder: Path):
    files = {p.name: json.loads(p.read_text(encoding="utf-8"))
             for p in folder.glob("*.swagger.json")}
    if not files:
        raise ValueError(f"没有找到契约文件 {folder}")
    return files


def check(root: Path):
    expected = contracts(root / "backend/apps/open/docs")
    actual = contracts(Path(__file__).resolve().parents[1] / "src/emoo/specs")
    changed = sorted(k for k in expected.keys() | actual.keys() if expected.get(k) != actual.get(k))
    if changed:
        raise SystemExit("以下契约已变化，请同步并复核 SDK\n" + "\n".join(changed))
    print(f"{len(actual)} 份 Open API 契约一致")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    check(parser.parse_args().root)
