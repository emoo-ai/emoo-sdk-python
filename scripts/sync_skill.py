"""Regenerate the tracked Git plugin from the same sources as the WorkBuddy ZIP."""

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "src/emoo"
TARGET = ROOT / "plugins/emoo-sdk/skills/emoo-sdk"


def main():
    # Keep plugin generation independent of installed SDK versions and dependencies.
    sys.path.insert(0, str(SOURCE))
    try:
        from _workbuddy import market_skill
    finally:
        sys.path.pop(0)
    content = market_skill(SOURCE)
    (TARGET / "SKILL.md").write_text(content, encoding="utf-8", newline="\n")
    shutil.copyfile(SOURCE / "_search_demo.py", TARGET / "scripts/search_demo.py")


if __name__ == "__main__":
    main()
