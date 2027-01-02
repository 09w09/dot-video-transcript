"""Local media processing, using only explicit unauthenticated online requests."""
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from urllib.parse import urlsplit
from subtitles import Failure, read, TYPES

HOME = Path.home()
DEFAULT_MODEL = HOME / ".cache/whisper/ggml-small.bin"


def tool(name):
    override = os.environ.get("VIDEO_TRANSCRIPT_"+name.upper().replace("-","_"))
    if override:
        path=Path(override)
        return str(path.resolve()) if path.is_file() and os.access(path,os.X_OK) else None
    found=shutil.which(name)
    if found: return str(Path(found).absolute())
    for base in (HOME/".local/bin",Path("/opt/homebrew/bin"),Path("/usr/local/bin"),Path("/usr/bin")):
        candidate=base/name
        if candidate.is_file() and os.access(candidate,os.X_OK): return str(candidate)
    if name=="yt-dlp":
        try:
            import yt_dlp
            return sys.executable
        except ImportError: pass
    return None


def readable_model(path):
    try:
        if not path.is_file() or path.stat().st_size<=4: return False
        with path.open("rb") as f: return f.read(4)==b"lmgg"
    except OSError: return False


def available_threads():
    """Respect process affinity and the CPU quota exposed by Linux containers."""
    count=getattr(os,"process_cpu_count",os.cpu_count)() or 1
    if hasattr(os,"sched_getaffinity"):
        try: count=min(count,len(os.sched_getaffinity(0)))
        except OSError: pass
    if sys.platform=="linux":
        try:
            quota,period=map(int,Path("/sys/fs/cgroup/cpu.max").read_text().split())
            if quota>0 and period>0: count=min(count,(quota+period-1)//period)
        except (OSError,ValueError): pass  # Includes the unlimited "max" quota.
    return max(1,count)


def gpu_visible():
    # A host driver can be installed while the sandbox hides all GPU devices.
    if sys.platform!="linux": return True
    return any(os.access(path,os.R_OK|os.W_OK) for path in (
        Path("/dev/nvidiactl"),Path("/dev/dxg"),*Path("/dev/dri").glob("renderD*")))


def whisper_config(device,threads):
    gpu=device=="gpu" or (device=="auto" and gpu_visible())
    name="whisper-cli"
    # An explicitly configured executable takes precedence over optional builds.
    if not os.environ.get("VIDEO_TRANSCRIPT_WHISPER_CLI"):
        if gpu:
            if tool("whisper-cli-gpu"): name="whisper-cli-gpu"
            elif device=="auto" and not tool(name): gpu=False
        if not gpu:
            if tool("whisper-cli-cpu"): name="whisper-cli-cpu"
            elif not tool(name) and tool("whisper-cli-gpu"): name="whisper-cli-gpu"
    # Whisper's decoder can slow down with too many competing threads.
    count=threads or min(8 if gpu else 16,available_threads())
    return name,count,gpu


def whisper_backend(log):
    """Report the backend actually used, even with a CPU-only whisper-cli."""
    try: text=log.read_text(encoding="utf-8",errors="replace")
    except OSError: return None
    if "no GPU found" in text or "whisper_backend_init_gpu: failed to initialize" in text:
        return "CPU"
    match=re.search(r"whisper_backend_init_gpu: using (\S+) backend",text)
    return match.group(1) if match else None


@dataclass
class Document:
    title: str
    method: str
    cues: list
    duration: float | None = None
    decoded: float | None = None
    audio: Path | None = None
    warning: str | None = None
    whisper_backend: str | None = None
    whisper_threads: int | None = None
    metadata: dict | None = None


class Pipeline:
    def __init__(self,temp,lang,model,force,report,device="auto",threads=None):
        self.temp=Path(temp); self.lang=lang; self.model=model; self.force=force; self.report=report
        self.device=device; self.threads=threads

    def run(self,name,args,timeout=None):
        exe=tool(name)
        if not exe: raise Failure(f"未找到 {name}，请先检查安装。")
        cmd=[exe]
        if name=="yt-dlp" and exe==sys.executable: cmd += ["-m","yt_dlp"]
        # Avoid user config, browser data and inherited Python injection.
        # Respect the execution host network proxy (required by some cloud hosts).
        env=os.environ.copy()
        if name=="yt-dlp":
            for key in list(env):
                if key in ("PYTHONPATH","PYTHONHOME","XDG_CONFIG_HOME","XDG_CACHE_HOME","APPDATA","LOCALAPPDATA"):
                    env.pop(key,None)
            env.update(HOME=str(self.temp),USERPROFILE=str(self.temp),APPDATA=str(self.temp),LOCALAPPDATA=str(self.temp),XDG_CONFIG_HOME=str(self.temp),XDG_CACHE_HOME=str(self.temp),PYTHONNOUSERSITE="1")
        env["PYTHONUTF8"]="1"
        out=self.temp/(name+".out"); err=self.temp/(name+".err")
        with out.open("wb") as stdout,err.open("wb") as stderr:
            proc=subprocess.Popen(cmd+list(map(str,args)),cwd=self.temp,env=env,stdin=subprocess.DEVNULL,stdout=stdout,stderr=stderr)
            try: proc.wait(timeout=timeout)
            except BaseException:
                proc.terminate()
                try: proc.wait(timeout=2)
                except subprocess.TimeoutExpired: proc.kill(); proc.wait()
                raise
        if proc.returncode:
            reason=re.sub(r"https?://\S+","[链接]",err.read_text(encoding="utf-8",errors="replace")).strip()
            # yt-dlp may put ERROR: on a line by itself. Keep the diagnostic
            # tail, including its following lines, while hiding signed URLs.
            if len(reason)>4000: reason="…（前文省略）\n"+reason[-4000:]
            raise Failure(f"{name} 失败（{proc.returncode}）。"+("\n"+reason if reason else ""))
        return out

    def audio_key(self,path):
        """Read the identifier embedded in an archived M4A, if available."""
        try:
            probe=self.run("ffprobe",["-v","error","-protocol_whitelist","file","-i",path,
                                      "-show_entries","format_tags=comment","-of","default=nw=1:nk=1"],timeout=10)
            return probe.read_text(encoding="utf-8").strip() or None
        except (Failure,OSError,UnicodeError,subprocess.TimeoutExpired):
            return None

    def archive(self,inp,out,key=None):
        source=["-v","error","-protocol_whitelist","file","-i",inp]
        args=["-nostdin",*source,"-map","0:a:0","-vn"]
        if key: args.extend(["-metadata","comment="+key])
        ext=inp.suffix.lower()
        if ext==".m4a":
            self.run("ffmpeg",[*args,"-c:a","copy",out])
            return
        if ext in (".mp4",".m4v",".mov",".mkv",".mka",".flv",".ts",".aac") and not out.exists():
            # ffprobe is optional. Only remux the same stream we transcribed.
            try:
                probe=self.run("ffprobe",[*source,"-select_streams","a:0","-show_entries","stream=codec_name","-of","csv=p=0"],timeout=10)
                aac=probe.read_bytes().strip()==b"aac"
            except (Failure,OSError,subprocess.TimeoutExpired):
                aac=False
            if aac:
                try:
                    self.run("ffmpeg",[*args,"-c:a","copy",out])
                    return
                except Failure:
                    out.unlink(missing_ok=True)
        self.run("ffmpeg",[*args,"-c:a","aac","-b:a","128k",out])

    def local(self,file,title=None):
        if not file.is_file(): raise Failure("找不到本地文件。")
        title=title or file.stem
        if file.suffix.lower().lstrip(".") in TYPES:
            if self.force: raise Failure("强制听写需要音频或视频文件。")
            return Document(title,"本地文稿",read(file))
        if not self.force:
            for ext in ("srt","vtt","json"):
                sub=file.with_suffix("."+ext)
                if sub.is_file() and not sub.is_symlink():
                    try: return Document(title,"同名字幕",read(sub),audio=file)
                    except Failure: pass
        return self.transcribe(file,title)

    def transcribe(self,inp,title,online=False,duration=None):
        if not readable_model(self.model): raise Failure(f"Whisper 模型不可用 {self.model}。请用 --model 指定 ggml 模型。")
        wav=self.temp/"speech.wav"
        self.report("FFmpeg · 提取单声道 16 kHz 音频")
        stats=self.run("ffmpeg",["-nostdin","-v","error","-nostats","-progress","pipe:1","-protocol_whitelist","file","-i",inp,"-map","0:a:0","-vn","-ac","1","-ar","16000","-c:a","pcm_s16le",wav])
        m=re.findall(r"^out_time_us=(\d+)",stats.read_text(errors="replace"),re.M)
        decoded=int(m[-1])/1e6 if m else None
        stem=self.temp/"speech"
        output=stem.with_suffix(".json")
        def infer(name,count,gpu):
            args=["-m",self.model,"-f",wav,"-l",self.lang,"-t",str(count),"-mc","96","-nth","0.35","-lpt","-0.6","-oj","-of",stem]
            if not gpu: args.append("-ng")
            self.report(f"Whisper · {self.model.name} · {name} · {count} 线程")
            self.run(name,args)

        name,count,gpu=whisper_config(self.device,self.threads)
        try:
            infer(name,count,gpu)
        except (Failure,OSError) as exc:
            if self.device!="auto" or not gpu: raise
            # Retry only the inference step. Never reuse a partial GPU result.
            self.report(f"Whisper · 加速运行失败，改用 CPU。{exc}")
            output.unlink(missing_ok=True)
            name,count,gpu=whisper_config("cpu",self.threads)
            infer(name,count,gpu)
        backend=whisper_backend(self.temp/(name+".err")) if gpu else "CPU"
        if backend: self.report("Whisper · 实际后端 "+backend)
        warning = None
        def invalid_utf8(message):
            nonlocal warning
            warning = message
            self.report(message)
        cues = read(output, on_invalid_utf8=invalid_utf8)
        return Document(title,"在线音轨 · Whisper" if online else "本地音视频 · Whisper",
                        cues,duration if duration is not None else decoded,decoded,inp,
                        warning=warning,whisper_backend=backend,whisper_threads=count)

    def _fetch(self,url,args,*,audio=False):
        host=urlsplit(url).hostname
        site="youtube" if host=="www.youtube.com" else "douyin" if host and host.endswith("douyin.com") else "bilibili"
        standard=["--ignore-config","--no-plugin-dirs","--no-cookies","--no-cookies-from-browser","--no-cache-dir","--no-remote-components","--no-js-runtimes","--xff","never","--use-extractors",site,"--no-playlist","--playlist-items","1","--match-filters","!is_live","--extractor-args","youtube:skip=translated_subs","--quiet","--no-progress","--socket-timeout","15","--retries","4","--fragment-retries","4","--retry-sleep","http:exp=1:8","--retry-sleep","fragment:exp=1:8","--extractor-retries","1","--abort-on-unavailable-fragments","--fixup","never","--output","clip.%(ext)s"]
        if audio:
            self.report("yt-dlp · 获取音轨")
            format_="bestaudio[ext=m4a]/bestaudio"+("/best" if site=="douyin" else "")
            standard.extend(["--format",format_,"--max-filesize","512M"])
        try: return self.run("yt-dlp",standard+args+["--",url],600 if audio else 75)
        except Failure as exc:
            if site=="douyin": raise Failure(str(exc)+" 抖音可能限制匿名访问；请提供获准处理的本地文件。") from exc
            raise

    def _audio_file(self):
        for ext in ("m4a","webm","opus","mp3","aac","ogg","flac","wav","mka","mp4"):
            f=self.temp/("clip."+ext)
            if f.is_file() and not f.is_symlink() and f.stat().st_size>0: return f
        raise Failure("未取得可用音轨，可能超出 512 MB 上限。")

    def download_audio(self,url):
        self._fetch(url,[],audio=True)
        return self._audio_file()

    def online(self,url,direct):
        def metadata(path):
            try:
                obj=json.loads(path.read_text(encoding="utf-8"))
                if not isinstance(obj.get("title"),str): raise ValueError()
                return obj
            except (ValueError,AttributeError) as exc: raise Failure("未取得单条视频信息。") from exc
        def check_tools():
            name,_,_=whisper_config(self.device,self.threads)
            if not readable_model(self.model) or not tool("ffmpeg") or not tool(name):
                raise Failure("需要 FFmpeg、whisper-cli 和本地 ggml 模型，请运行 --check。")
        def annotated(doc):
            doc.metadata={k:meta[k] for k in ("uploader","channel","timestamp","upload_date","language") if k in meta}
            return doc
        if direct:
            check_tools()
            meta=metadata(self._fetch(url,["--no-simulate","--print","after_move:%(.{title,uploader,channel,timestamp,upload_date,language,duration})j"],audio=True))
            return annotated(self.transcribe(self._audio_file(),meta["title"],True,meta.get("duration")))
        self.report("yt-dlp · 读取单条视频信息")
        meta=metadata(self._fetch(url,["--simulate","--write-subs","--write-auto-subs","--print","%(.{title,uploader,channel,timestamp,upload_date,language,duration,subtitles,automatic_captions})j"]))
        track=select_track(meta,self.lang)
        if track and not self.force:
            code,auto=track
            try:
                self._fetch(url,["--skip-download","--write-auto-subs" if auto else "--write-subs","--sub-langs","^"+re.escape(code)+"$","--sub-format","srt/vtt/json"])
                sub=next((self.temp/("clip."+code+"."+ext) for ext in ("srt","vtt","json") if (self.temp/("clip."+code+"."+ext)).is_file()),None)
                if not sub: raise Failure("未收到字幕文件。")
                doc=Document(meta["title"],"平台字幕 · "+code,read(sub),meta.get("duration"))
                try: doc.audio=self.download_audio(url)
                except (Failure,subprocess.TimeoutExpired) as exc: doc.warning="已取得字幕，但无法保存音轨。"+str(exc)
                return annotated(doc)
            except (Failure,subprocess.TimeoutExpired) as exc: self.report("字幕不可用，改试音轨。"+str(exc))
        check_tools()
        return annotated(self.transcribe(self.download_audio(url),meta["title"],True,meta.get("duration")))


def select_track(meta,lang):
    def available(tracks):
        return sorted(code for code,formats in (tracks or {}).items() if re.fullmatch(r"[a-zA-Z]{2,3}(-[a-zA-Z0-9]{1,12})*",code) and any(f.get("ext") in ("srt","vtt","json") for f in formats))
    def base(code): return code.removeprefix("ai-").split("-")[0].lower()
    manual=available(meta.get("subtitles")); originals=[c for c in available(meta.get("automatic_captions")) if c.endswith("-orig")]
    tracks=[c for c in manual if not c.startswith("ai-")]+originals+[c for c in manual if c.startswith("ai-")]
    detected=next(iter(originals),None) or meta.get("language") or (manual[0] if len(set(map(base,manual)))==1 else None)
    wanted=detected if lang=="auto" else lang
    code=next((c for c in tracks if wanted and base(c)==base(wanted)),None)
    return (code,code in originals) if code else None
