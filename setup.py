#!/usr/bin/env python3
"""Verify tools and download a pinned local model; no admin commands."""
import argparse
import hashlib
import os
from pathlib import Path
import sys
import tempfile
import urllib.request

sys.path.insert(0,str(Path(__file__).resolve().parent/'video-transcript/scripts'))
from pipeline import tool, DEFAULT_MODEL

URL='https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-small.bin'
SHA='1be3a9b2063867b937e64e2ec7483364a79917e157fa98c5d94b5c1fffea987b'

def digest(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''): h.update(block)
    return h.hexdigest()

def main():
    p=argparse.ArgumentParser(); p.add_argument('--check',action='store_true'); args=p.parse_args()
    missing=[n for n in ('yt-dlp','ffmpeg','whisper-cli') if not tool(n)]
    if missing:
        print('缺少：'+', '.join(missing)+'。请根据 README 安装并加入 PATH。',file=sys.stderr); return 1
    model=DEFAULT_MODEL
    if model.exists() or model.is_symlink():
        if not model.is_file() or digest(model)!=SHA:
            print('模型校验失败，未覆盖：'+str(model),file=sys.stderr); return 1
    elif args.check:
        print('缺少模型：'+str(model),file=sys.stderr); return 1
    else:
        model.parent.mkdir(parents=True,exist_ok=True)
        fd,name=tempfile.mkstemp(prefix='ggml-small-',dir=model.parent); os.close(fd); tmp=Path(name)
        try:
            print('下载 Whisper small 多语言模型（约 465 MiB）…')
            with urllib.request.urlopen(URL,timeout=60) as response,tmp.open('wb') as out:
                while chunk:=response.read(1024*1024): out.write(chunk)
            if digest(tmp)!=SHA: raise RuntimeError('模型 SHA-256 校验失败。')
            # Atomic no-overwrite on all three platforms supporting hard links.
            os.link(tmp,model)
        finally: tmp.unlink(missing_ok=True)
    print('✓ 工具与 Whisper small 模型可用。'); return 0

if __name__=='__main__':
    try: sys.exit(main())
    except (OSError,RuntimeError) as exc: print(str(exc),file=sys.stderr); sys.exit(1)
