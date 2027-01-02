#!/usr/bin/env python3
"""Dot transcript backend: versioned transcript library."""
import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import uuid

from project import publish
from pipeline import DEFAULT_MODEL, Pipeline, readable_model, tool, whisper_config
from subtitles import Failure, Cue, source, jump, matching, timestamp, resolve_short

LIBRARY = Path.home() / "Movies/VideoTranscript"
SCHEMA_VERSION = 1


def log(text):
    print(text, file=sys.stderr)


def usable(path):
    try: return path.is_file() and not path.is_symlink() and path.stat().st_size>0
    except OSError: return False


def identity(link,file):
    if link: return link
    if file:
        stat=file.stat()
        return "|".join((str(file.resolve()),str(stat.st_size),str(stat.st_mtime)))
    raise Failure("请提供 --link 或 --file。")


def existing(key,root,require_audio=False):
    result=None
    try: entries=list(root.iterdir())
    except FileNotFoundError: return None
    for folder in entries:
        if folder.name.startswith(".") or not folder.is_dir() or folder.is_symlink(): continue
        record=folder/".record.json"
        if not usable(record): continue
        try:
            data=json.loads(record.read_text(encoding="utf-8"))
            if not isinstance(data,dict) or type(data.get("schemaVersion")) is not int or data["schemaVersion"] != SCHEMA_VERSION or (data.get("key")!=key and key not in (data.get("aliases") if isinstance(data.get("aliases"),list) else [])) or not isinstance(data.get("saved"),(int,float)): continue
            for ext in ("txt","md","srt","audio"):
                path=folder/("audio.m4a" if ext=="audio" else "transcript."+ext)
                if usable(path): data[ext]=str(path)
                else: data.pop(ext,None)
            if ("audio" if require_audio else "txt") not in data: continue
            if result is None or data["saved"]>result["saved"]: result=data
        except (OSError,ValueError): continue
    return result


@contextmanager
def lock_library(root):
    root.mkdir(parents=True,exist_ok=True,mode=0o700)
    lock=root/".lock"
    if lock.is_symlink(): raise Failure("文稿目录锁不能是符号链接。")
    fd=os.open(lock,os.O_CREAT|os.O_RDWR|getattr(os,"O_NOFOLLOW",0),0o600)
    try:
        if os.name=="nt":
            import msvcrt
            if os.fstat(fd).st_size==0: os.write(fd,b"\0")
            while True:
                try:
                    os.lseek(fd,0,os.SEEK_SET); msvcrt.locking(fd,msvcrt.LK_NBLCK,1); break
                except OSError as exc:
                    if exc.errno not in (13, 11, 36): raise
                    time.sleep(.2)
        else:
            import fcntl
            fcntl.flock(fd,fcntl.LOCK_EX)
        yield
    finally: os.close(fd)


def atomic_write(path,text):
    tmp=path.with_name(path.name+".tmp-"+uuid.uuid4().hex)
    try:
        tmp.write_text(text,encoding="utf-8",newline="\n")
        os.replace(tmp,path)
    finally:
        tmp.unlink(missing_ok=True)


def escape(text):
    text=" ".join(text.splitlines()).replace("&","&amp;").replace("<","&lt;")
    return re.sub(r"([\\*`_\[\]~|])",r"\\\1",text)


def safe_name(title):
    name=re.sub(r'[<>:"/\\|?*\x00-\x1f]',"-",title[:32]).strip(" .")
    if not name or re.fullmatch(r"(?i)(CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|COM[1-9]|LPT[1-9])(?:\..*)?",name):
        name="视频-"+(name or "未命名")
    return name


def save(doc,root,link,key,start,pipeline,aliases=()):
    warnings=[doc.warning] if doc.warning else []
    cues=doc.cues
    if doc.decoded and any(c.end>doc.decoded for c in cues):
        cues=[Cue(c.id,c.start,min(c.end,doc.decoded),c.text) for c in cues if c.start<doc.decoded]
        if not cues: raise Failure("没有位于音轨时间范围内的有效文字。")
        warnings.append(f"识别时间超出音轨，已按音频时长截断。请回听核对 {cues[-1].label} 附近的末句。")
    if doc.duration and doc.decoded and doc.duration-doc.decoded>max(3,doc.duration*.01):
        warnings.append("解码音轨短于视频，文稿可能不完整。")
    for i in range(3,len(cues)):
        if len({c.text for c in cues[i-3:i+1]})==1:
            warnings.append(f"{cues[i-3].label} 附近有连续重复，可能是识别错误，请回听核实。"); break
    title=" ".join(doc.title.splitlines()); name=safe_name(title); folder=root/name
    if folder.exists() or folder.is_symlink(): folder=root/(name+"-"+uuid.uuid4().hex[:8])
    folder.mkdir(mode=0o700)
    info={"schemaVersion":SCHEMA_VERSION,"title":title,"method":doc.method,"segments":len(cues),"key":key,"cached":False}
    if doc.metadata: info["metadata"]=doc.metadata
    if link: info["source"]=link
    if aliases: info["aliases"]=list(aliases)
    if doc.duration is not None: info["mediaSeconds"]=doc.duration
    if doc.decoded is not None: info["decodedSeconds"]=doc.decoded
    if doc.whisper_backend: info["whisperBackend"]=doc.whisper_backend
    if doc.whisper_threads: info["whisperThreads"]=doc.whisper_threads
    if warnings: info["warning"]="；".join(warnings)
    md=f"# {escape(title)}\n\n{doc.method} · {len(cues)} 段" + (f" · [原视频]({link})" if link else "")
    if warnings: md+="\n\n> "+info["warning"]
    md+="\n\n"; txt=[]; srt=[]
    for c in cues:
        body=" ".join(c.text.splitlines())
        txt.append(f"[{c.label}] {body}\n")
        target=jump(link,c.start) if link and c.timed else None
        label=f"[{c.label}]({target})" if target else f"**{c.label}**"
        md+=label+"　"+escape(body)+"\n\n"
        if c.timed: srt.append(f"{c.id}\n{timestamp(c.start,True)} --> {timestamp(c.end,True)}\n{body}\n\n")
    try:
        if doc.audio:
            path=folder/"audio.m4a"; pipeline.archive(doc.audio,path); info["audio"]=str(path)
        for ext,body in (("txt","".join(txt)),("md",md)):
            path=folder/("transcript."+ext); atomic_write(path,body); info[ext]=str(path)
        if all(c.timed for c in cues):
            path=folder/"transcript.srt"; atomic_write(path,"".join(srt)); info.update(srt=str(path),firstStart=min(c.start for c in cues),lastEnd=max(c.end for c in cues))
        info.update(saved=time.time(),elapsedSeconds=round(time.monotonic()-start,2))
        atomic_write(folder/".record.json",json.dumps(info,ensure_ascii=False,indent=2))
        return info
    except BaseException:
        shutil.rmtree(folder,ignore_errors=True); raise


def check(model,device="auto",threads=None):
    missing=[]
    name,count,gpu=whisper_config(device,threads)
    for n in ("yt-dlp","ffmpeg",name):
        found=tool(n); print("✓ "+found if found else "缺少 "+n)
        if not found: missing.append(n)
    ok=readable_model(model); print("✓ "+str(model) if ok else "模型不可用 "+str(model))
    if not ok: missing.append("Whisper 模型")
    mode=("GPU 优先" if device=="auto" else "请求 GPU") if gpu else "CPU"
    print(f"Whisper 计划　{mode} · {count} 线程")
    print("本地字幕导入　可用")
    if missing: raise Failure("依赖未齐，仍可导入本地字幕。")


def main():
    start=time.monotonic()
    parser=argparse.ArgumentParser(description="Dot 视频逐字稿：Mac / Linux / Windows")
    for k in ("link","file","folder","output","model"): parser.add_argument("--"+k)
    parser.add_argument("--project",default=os.environ.get("VIDEO_TRANSCRIPT_PROJECT"),help="Markdown 和音频归档根目录")
    parser.add_argument("--lang",choices=("auto","zh","en","ja","ko"),default="auto")
    devices=("auto","cpu","gpu")
    parser.add_argument("--device",choices=devices,default=os.environ.get("VIDEO_TRANSCRIPT_DEVICE","auto"),help="选择 Whisper 计算设备")
    parser.add_argument("--threads",type=int,default=os.environ.get("VIDEO_TRANSCRIPT_THREADS"),help="Whisper 线程数，默认自动选择")
    parser.add_argument("--agent",action="store_true")
    for k in ("offline","transcribe","check"): parser.add_argument("--"+k,action="store_true")
    a=parser.parse_args()
    if a.device not in devices: parser.error("VIDEO_TRANSCRIPT_DEVICE 应为 auto、cpu 或 gpu")
    if a.threads is not None and not 1<=a.threads<=512: parser.error("--threads 应为 1 到 512 之间的整数")
    model=Path(a.model).expanduser().absolute() if a.model else Path(os.environ.get("VIDEO_TRANSCRIPT_MODEL",str(DEFAULT_MODEL))).expanduser().absolute()
    if a.check: return check(model,a.device,a.threads)
    link=source(a.link) if a.link else None
    if a.link and not link: raise Failure("请提供 B 站、YouTube 或抖音单条视频的完整地址。")
    file=Path(a.file).expanduser().absolute() if a.file else None
    if file and not file.is_file(): raise Failure("找不到本地文件。")
    root=Path(a.output).expanduser().absolute() if a.output else Path(os.environ.get("VIDEO_TRANSCRIPT_LIBRARY",str(LIBRARY))).expanduser().absolute()
    key=identity(link,file)
    offline=a.offline or file is not None
    explicit=link is not None and file is not None
    folder=Path(a.folder).expanduser().absolute() if a.folder else Path.cwd()
    project=Path(a.project).expanduser().absolute() if a.project else None
    if not project and not a.output and link:
        repo=Path(__file__).resolve().parent.parent.parent
        for candidate in (Path.cwd(), repo.parent/"Transcript"):
            if (candidate.name=="Transcript" and not candidate.is_symlink()
                    and (candidate/".git").exists() and (candidate/".gitignore").is_file()):
                project=candidate
                break
    def emit(data,cached=False):
        if project and link:
            publish(project,data)
        if cached: data.update(cached=True,elapsedSeconds=round(time.monotonic()-start,4))
        if a.agent:
            if data.get("warning"): log("警告："+data["warning"])
            print(data["txt"])
        else: print(json.dumps(data,ensure_ascii=False,indent=2))
    def hit():
        if a.transcribe or explicit: return False
        data=existing(key,root)
        if data: emit(data,True); return True
        return False
    if hit(): return
    aliases=[]
    if not offline and link and link.startswith("https://v.douyin.com/"):
        short=link
        link=resolve_short(link); key=link; aliases=[short]
        if not a.transcribe and not explicit:
            data=existing(key,root)
            if data:
                # Add a short alias without changing content; failure to write does not prevent a read.
                try:
                    with lock_library(root):
                        record=Path(data["txt"]).parent/".record.json"
                        original=json.loads(record.read_text(encoding="utf-8"))
                        original["aliases"]=sorted(set(original.get("aliases",[])+aliases))
                        atomic_write(record,json.dumps(original,ensure_ascii=False,indent=2))
                except (OSError,ValueError,TypeError): pass
                emit(data,True); return
    miss="离线模式下没有匹配的归档音频。请指定本地音视频。" if a.transcribe else "离线模式下未找到匹配文稿或有效字幕。未联网。"
    if offline and not file and not a.transcribe and not matching(link,folder): raise Failure(miss)
    if not file and not link: raise Failure("请提供 --link 或 --file。")
    with lock_library(root):
        if hit(): return
        with tempfile.TemporaryDirectory(prefix="video-transcript-") as tmp:
            p=Pipeline(tmp,a.lang,model,a.transcribe,lambda text: None if a.agent else log(text),a.device,a.threads)
            prior=existing(key,root,True) if a.transcribe or (a.agent and not offline) else None
            if file: doc=p.local(file)
            elif prior: doc=p.local(Path(prior["audio"]),prior.get("title"))
            else:
                sub=matching(link,folder) if not a.transcribe else None
                doc=None
                if sub:
                    try: doc=p.local(sub)
                    except Failure: pass
                if doc is None:
                    if offline: raise Failure(miss)
                    doc=p.online(link,a.agent)
            if prior and not file: doc.metadata=prior.get("metadata")
            emit(save(doc,root,link,key,start,p,aliases))


def interrupted(_signum,_frame):
    raise KeyboardInterrupt


if __name__=="__main__":
    for stream in (sys.stdout,sys.stderr):
        if hasattr(stream,"reconfigure"): stream.reconfigure(encoding="utf-8")
    signal.signal(signal.SIGTERM,interrupted)
    try: main()
    except KeyboardInterrupt: log("任务已停止。"); sys.exit(130)
    except subprocess.TimeoutExpired as exc: log(f"处理超时（{exc.timeout} 秒）。"); sys.exit(1)
    except (Failure,OSError,ValueError) as exc: log(str(exc)); sys.exit(1)
