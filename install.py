#!/usr/bin/env python3
"""Deploy a backend, then publish an independently usable Dot skill."""
from pathlib import Path
import shutil
import sys
import tempfile

SRC = Path(__file__).resolve().parent / "video-transcript"
sys.path.insert(0, str(SRC / "scripts"))
from core import Failure
from deploy import cli


def install_skill(base):
    target = base / SRC.name
    if target.resolve().is_relative_to(SRC) or SRC.is_relative_to(target.resolve()) or target.is_symlink():
        raise Failure("不能覆盖项目源码或符号链接。")
    if target.exists() and not (target / "SKILL.md").is_file():
        raise Failure(f"目标目录有其他内容，请更换 --skills-dir。{target}")
    base.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".video-transcript-", dir=base) as tmp:
        stage, previous = Path(tmp) / "stage", Path(tmp) / "previous"
        (stage / "scripts").mkdir(parents=True)
        shutil.copy2(SRC / "SKILL.md", stage)
        for script in (SRC / "scripts").glob("*.py"):
            shutil.copy2(script, stage / "scripts")
        if target.exists():
            target.rename(previous)
        try:
            stage.rename(target)
        except BaseException:
            if previous.exists():
                previous.rename(target)
            raise
    return target


if __name__ == "__main__":
    sys.exit(cli(install_skill))
