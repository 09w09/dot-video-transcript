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


@dataclass
class Document:
    title: str
    method: str
    cues: list
    duration: float | None = None
    decoded: float | None = None
    audio: Path | None = None
    warning: str | None = None


class Pipeline:
    def __init__(self,temp,lang,model,force,report):
        self.temp=Path(temp); self.lang=lang; self.model=model; self.force=force; self.report=report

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

    def archive(self,inp,out):
        codec=["-c:a","copy"] if inp.suffix.lower()==".m4a" else ["-c:a","aac","-b:a","128k"]
        self.run("ffmpeg",["-nostdin","-v","error","-protocol_whitelist","file","-i",inp,"-map","0:a:0","-vn",*codec,out])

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
        self.report("Whisper · 本机转写 "+self.model.name)
        stem=self.temp/"speech"
        args=["-m",self.model,"-f",wav,"-l",self.lang,"-t",str(min(4,os.cpu_count() or 1)),"-mc","96","-nth","0.35","-lpt","-0.6","-oj","-of",stem]
        # CPU is the portable default on Linux/Windows; built-in Metal remains
        # available on Mac. Explicit opt-in uses whatever backend whisper.cpp has.
        device=os.environ.get("VIDEO_TRANSCRIPT_DEVICE","auto")
        if device=="cpu" or (device=="auto" and sys.platform!="darwin"): args.append("-ng")
        self.run("whisper-cli",args)
        return Document(title,"在线音轨 · Whisper" if online else "本地音视频 · Whisper",read(stem.with_suffix(".json")),duration if duration is not None else decoded,decoded,inp)

    def online(self,url,direct):
        host=urlsplit(url).hostname
        site="youtube" if host=="www.youtube.com" else "douyin" if host and host.endswith("douyin.com") else "bilibili"
        standard=["--ignore-config","--no-plugin-dirs","--no-cookies","--no-cookies-from-browser","--no-cache-dir","--no-remote-components","--no-js-runtimes","--xff","never","--use-extractors",site,"--no-playlist","--playlist-items","1","--match-filters","!is_live","--extractor-args","youtube:skip=translated_subs","--quiet","--no-progress","--socket-timeout","15","--retries","4","--fragment-retries","4","--retry-sleep","http:exp=1:8","--retry-sleep","fragment:exp=1:8","--extractor-retries","1","--abort-on-unavailable-fragments","--fixup","never","--output","clip.%(ext)s"]
        def fetch(args,timeout=75):
            try: return self.run("yt-dlp",standard+args+["--",url],timeout)
            except Failure as exc:
                if site=="douyin": raise Failure(str(exc)+" 抖音可能限制匿名访问；请提供获准处理的本地文件。") from exc
                raise
        def metadata(path):
            try:
                obj=json.loads(path.read_text(encoding="utf-8"))
                if not isinstance(obj.get("title"),str): raise ValueError()
                return obj
            except (ValueError,AttributeError) as exc: raise Failure("未取得单条视频信息。") from exc
        format_="bestaudio[ext=m4a]/bestaudio"+("/best" if site=="douyin" else "")
        audio_args=["--format",format_,"--max-filesize","512M"]
        def audio():
            for ext in ("m4a","webm","opus","mp3","aac","ogg","flac","wav","mka","mp4"):
                f=self.temp/("clip."+ext)
                if f.is_file() and f.stat().st_size>0: return f
            raise Failure("未取得可用音轨，可能超出 512 MB 上限。")
        def download():
            self.report("yt-dlp · 获取音轨"); fetch(audio_args,600); return audio()
        def check_tools():
            if not readable_model(self.model) or not all(tool(n) for n in ("ffmpeg","whisper-cli")):
                raise Failure("需要 FFmpeg、whisper-cli 和本地 ggml 模型，请运行 --check。")
        if direct:
            check_tools()
            meta=metadata(fetch(audio_args+["--no-simulate","--print","after_move:%(.{title,duration})j"],600))
            return self.transcribe(audio(),meta["title"],True,meta.get("duration"))
        self.report("yt-dlp · 读取单条视频信息")
        meta=metadata(fetch(["--simulate","--write-subs","--write-auto-subs","--print","%(.{title,duration,language,subtitles,automatic_captions})j"]))
        track=select_track(meta,self.lang)
        if track and not self.force:
            code,auto=track
            try:
                fetch(["--skip-download","--write-auto-subs" if auto else "--write-subs","--sub-langs","^"+re.escape(code)+"$","--sub-format","srt/vtt/json"])
                sub=next((self.temp/("clip."+code+"."+ext) for ext in ("srt","vtt","json") if (self.temp/("clip."+code+"."+ext)).is_file()),None)
                if not sub: raise Failure("未收到字幕文件。")
                doc=Document(meta["title"],"平台字幕 · "+code,read(sub),meta.get("duration"))
                try: doc.audio=download()
                except (Failure,subprocess.TimeoutExpired) as exc: doc.warning="已取得字幕，但无法保存音轨。"+str(exc)
                return doc
            except (Failure,subprocess.TimeoutExpired) as exc: self.report("字幕不可用，改试音轨。"+str(exc))
        check_tools()
        return self.transcribe(download(),meta["title"],True,meta.get("duration"))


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
