#!/usr/bin/env python3
"""Install only the Dot skill. No admin rights or compiler required."""
import argparse
from datetime import datetime
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import uuid

ROOT=Path(__file__).resolve().parent
SRC=ROOT/"video-transcript"

def main():
    parser=argparse.ArgumentParser(description="安装 Dot video-transcript Skill")
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument("--offline",action="store_true",help="安装 Skill，不下载依赖（默认）")
    mode.add_argument("--setup",action="store_true",help="检查已安装依赖并下载校验模型")
    mode.add_argument("--check",action="store_true",help="仅检查依赖")
    parser.add_argument("--skills-dir",type=Path,help="Dot 可发现的 skills 父目录")
    a=parser.parse_args()
    if a.check:
        return subprocess.call([sys.executable,str(SRC/"scripts/read_video.py"),"--check"])
    if a.setup:
        subprocess.check_call([sys.executable,str(ROOT/"setup.py")])
    base=Path(os.environ.get("CODEX_HOME",str(Path.home()/".agents")))/"skills"
    legacy=Path.home()/".codex/skills"
    if not a.skills_dir and "CODEX_HOME" not in os.environ and not (base/"video-transcript").exists() and (legacy/"video-transcript/SKILL.md").is_file(): base=legacy
    base=(a.skills_dir or base).expanduser().absolute()
    target=base/"video-transcript"
    if target.resolve()==SRC.resolve() or target.is_symlink(): raise RuntimeError("不能覆盖项目源码或符号链接。")
    if target.exists() and (not target.is_dir() or not (target/"SKILL.md").is_file()): raise RuntimeError("安装位置已有其他文件，保留原样。")
    base.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".video-transcript-",dir=base) as tmp:
        stage=Path(tmp)/"video-transcript"; stage.mkdir()
        shutil.copy2(SRC/"SKILL.md",stage/"SKILL.md")
        (stage/"scripts").mkdir()
        for file in (SRC/"scripts").glob("*.py"): shutil.copy2(file,stage/"scripts"/file.name)
        # Portable Python entry plus legacy Unix command.
        for name in ("read-video","read-video.cmd"):
            shutil.copy2(SRC/"scripts"/name,stage/"scripts"/name)
        sample=ROOT/"examples/demo.srt"
        subprocess.check_call([sys.executable,str(stage/"scripts/read_video.py"),"--file",str(sample),"--agent","--offline","--output",str(Path(tmp)/"test")],stdout=subprocess.DEVNULL)
        backup=None
        if target.exists():
            backups=base.parent/"skill-backups"; backups.mkdir(exist_ok=True)
            backup=backups/("video-transcript-"+datetime.now().strftime("%Y%m%d-%H%M%S")+"-"+uuid.uuid4().hex[:6]); target.rename(backup)
        try: stage.rename(target)
        except BaseException:
            if backup: backup.rename(target)
            raise
    print("✓ 离线示例通过")
    print("✓ 已安装："+str(target))
    if backup: print("旧版备份："+str(backup))
    return 0

if __name__=="__main__":
    try: sys.exit(main())
    except (OSError,RuntimeError,subprocess.CalledProcessError) as exc: print(str(exc),file=sys.stderr); sys.exit(1)
