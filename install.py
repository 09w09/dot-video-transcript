#!/usr/bin/env python3
"""Install only the Dot skill. No admin rights or compiler required."""
import argparse
import hashlib
from datetime import datetime
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import uuid
import urllib.request

ROOT=Path(__file__).resolve().parent
SRC=ROOT/"video-transcript"
MODEL_URL="https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-small.bin"
MODEL_SHA="1be3a9b2063867b937e64e2ec7483364a79917e157fa98c5d94b5c1fffea987b"


def digest(path):
    h=hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda:stream.read(1024*1024),b""): h.update(block)
    return h.hexdigest()


def setup():
    sys.path.insert(0,str(SRC/"scripts"))
    from pipeline import tool, DEFAULT_MODEL, whisper_config
    whisper,_,_=whisper_config(os.environ.get("VIDEO_TRANSCRIPT_DEVICE","auto"),None)
    missing=[name for name in ("yt-dlp","ffmpeg",whisper) if not tool(name)]
    if missing: raise RuntimeError("缺少："+", ".join(missing)+"。请根据 README 安装并加入 PATH。")
    model=DEFAULT_MODEL
    if model.exists() or model.is_symlink():
        if not model.is_file() or digest(model)!=MODEL_SHA:
            raise RuntimeError("模型校验失败，未覆盖："+str(model))
    else:
        model.parent.mkdir(parents=True,exist_ok=True)
        fd,name=tempfile.mkstemp(prefix="ggml-small-",dir=model.parent)
        os.close(fd); tmp=Path(name)
        try:
            print("下载 Whisper small 多语言模型（约 465 MiB）…")
            with urllib.request.urlopen(MODEL_URL,timeout=60) as response,tmp.open("wb") as out:
                while chunk:=response.read(1024*1024): out.write(chunk)
            if digest(tmp)!=MODEL_SHA: raise RuntimeError("模型 SHA-256 校验失败。")
            os.link(tmp,model)
        finally: tmp.unlink(missing_ok=True)
    print("✓ 工具与 Whisper small 模型可用。")


def main():
    parser=argparse.ArgumentParser(description="安装 Dot video-transcript Skill")
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument("--offline",action="store_true",help="安装 Skill，不下载依赖（默认）")
    mode.add_argument("--setup",action="store_true",help="检查已安装依赖并下载校验模型")
    mode.add_argument("--check",action="store_true",help="仅检查依赖")
    parser.add_argument("--skills-dir",type=Path,help="Dot 可发现的 skills 父目录")
    parser.add_argument("--project", type=Path, help="为安装的 Skill 指定默认归档根目录")
    a=parser.parse_args()
    if a.check:
        return subprocess.call([sys.executable,str(SRC/"scripts/read_video.py"),"--check"])
    if a.setup: setup()
    base=(a.skills_dir or Path.home()/".agents/skills").expanduser().absolute()
    target=base/"video-transcript"
    if target.resolve()==SRC.resolve() or target.is_symlink(): raise RuntimeError("不能覆盖项目源码或符号链接。")
    if target.exists() and (not target.is_dir() or not (target/"SKILL.md").is_file()): raise RuntimeError("安装位置已有其他文件，保留原样。")
    base.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".video-transcript-",dir=base) as tmp:
        stage=Path(tmp)/"video-transcript"; stage.mkdir()
        shutil.copy2(SRC/"SKILL.md",stage/"SKILL.md")
        config = target / "project-root"
        if a.project:
            (stage / "project-root").write_text(os.path.abspath(a.project.expanduser()), encoding="utf-8")
        elif config.is_file() and not config.is_symlink():
            shutil.copy2(config, stage / "project-root")
        (stage/"scripts").mkdir()
        for file in (SRC/"scripts").glob("*.py"): shutil.copy2(file,stage/"scripts"/file.name)
        sample=ROOT/"examples/demo.srt"
        subprocess.check_call([sys.executable,str(stage/"scripts/read_video.py"),"--file",str(sample),"--agent","--offline","--project",str(Path(tmp)/"test")],stdout=subprocess.DEVNULL)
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
    if backup: print("安装备份："+str(backup))
    return 0

if __name__=="__main__":
    try: sys.exit(main())
    except (OSError,RuntimeError,subprocess.CalledProcessError) as exc: print(str(exc),file=sys.stderr); sys.exit(1)
