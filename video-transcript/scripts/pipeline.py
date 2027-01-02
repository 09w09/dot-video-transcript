"""Acquire captions or media, normalize audio, and dispatch to the selected ASR."""
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import subprocess
from threading import Event
import time
from urllib.parse import urlsplit

import asr
from core import Cue, Failure, milliseconds
from runtime import Spec, tool
from subtitles import TYPES, read

PUBLISHED = "timestamp,release_timestamp,upload_date,release_date"
FORMATS = ("srt", "vtt", "json")


@dataclass
class Document:
    title: str
    method: str
    cues: list[Cue]
    duration: int | None = None
    decoded: int | None = None
    audio: Path | None = None
    warning: str | None = None
    metadata: dict | None = None
    backend: str | None = None
    model: str | None = None
    device: str | None = None


@dataclass
class Acquired:
    """Downloaded/local audio or already-read subtitles, before ASR and archive writes."""
    title: str
    audio: Path | None = None
    document: Document | None = None
    metadata: dict | None = None
    duration: int | None = None
    warning: str | None = None


class Pipeline:
    def __init__(self, temp, spec: Spec, lang="auto", report=lambda _: None, cancel=None):
        self.temp = Path(temp).absolute()
        self.spec = spec
        self.lang = lang
        self.report = report
        self.cancel = cancel if cancel is not None else Event()

    def run(self, name, args, timeout=None):
        exe = tool(name)
        if not exe:
            raise Failure(f"未找到 {name}，请先检查安装。")
        env = dict(os.environ, PYTHONUTF8="1")
        if name == "yt-dlp":
            # Keep user config, browser data and Python extensions out of the downloader.
            for key in ("PYTHONPATH", "PYTHONHOME"):
                env.pop(key, None)
            for key in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "XDG_CONFIG_HOME", "XDG_CACHE_HOME"):
                env[key] = str(self.temp)
            env["PYTHONNOUSERSITE"] = "1"
        out = self.temp / (name + ".out")
        err = self.temp / (name + ".err")
        with out.open("wb") as stdout, err.open("wb") as stderr:
            command = [exe, *map(str, args)]
            deadline = time.monotonic() + timeout if timeout is not None else None
            with subprocess.Popen(command, cwd=self.temp, env=env, stdin=subprocess.DEVNULL,
                                  stdout=stdout, stderr=stderr) as proc:
                try:
                    while True:
                        if self.cancel.is_set():
                            raise Failure("任务已停止。")
                        remaining = deadline - time.monotonic() if deadline is not None else .2
                        if remaining <= 0:
                            raise subprocess.TimeoutExpired(command, timeout)
                        try:
                            proc.wait(timeout=min(.2, remaining))
                            break
                        except subprocess.TimeoutExpired:
                            continue
                except BaseException:
                    if proc.poll() is None:
                        proc.kill()
                    proc.wait()
                    raise
        if proc.returncode:
            # Keep multiline diagnostics, hiding signed URLs.
            reason = re.sub(r"https?://\S+", "[链接]", err.read_text(encoding="utf-8", errors="replace")).strip()
            raise Failure(f"{name} 失败（{proc.returncode}）。\n{reason[-4000:]}")
        return out

    def audio_key(self, path):
        """Read the identifier embedded in an archived M4A, if available."""
        try:
            probe = self.run("ffprobe", ["-v", "error", "-protocol_whitelist", "file", "-i", path,
                                         "-show_entries", "format_tags=comment", "-of", "default=nw=1:nk=1"],
                             timeout=10)
            return probe.read_text(encoding="utf-8").strip() or None
        except (Failure, OSError, UnicodeError, subprocess.TimeoutExpired):
            return None

    def archive(self, inp, out, key):
        if out.exists() or out.is_symlink():
            raise Failure(f"音频输出文件已存在 {out}")
        source = ["-v", "error", "-protocol_whitelist", "file", "-i", inp]
        args = ["-nostdin", *source, "-map", "0:a:0", "-vn", "-metadata", "comment=" + key]
        ext = inp.suffix.lower()
        copy = ext == ".m4a"
        if ext in (".mp4", ".m4v", ".mov", ".mkv", ".mka", ".flv", ".ts", ".aac"):
            # Remux only the same audio stream that was transcribed.
            try:
                probe = self.run("ffprobe", [*source, "-select_streams", "a:0", "-show_entries",
                                             "stream=codec_name", "-of", "csv=p=0"], timeout=10)
                copy = probe.read_bytes().strip() == b"aac"
            except (Failure, OSError, subprocess.TimeoutExpired):
                pass
        if copy:
            try:
                self.run("ffmpeg", [*args, "-c:a", "copy", out])
                return
            except Failure:
                out.unlink(missing_ok=True)
        self.run("ffmpeg", [*args, "-c:a", "aac", "-b:a", "128k", out])

    def fetch_local(self, file, *, prefer_subtitles=False):
        if not file.is_file():
            raise Failure("找不到本地文件。")
        if file.suffix.lower().lstrip(".") in TYPES:
            return Acquired(file.stem, document=Document(file.stem, "本地文稿", read(file)))
        for ext in FORMATS if prefer_subtitles else ():
            sub = file.with_suffix("." + ext)
            if sub.is_file() and not sub.is_symlink():
                try:
                    return Acquired(file.stem, audio=file, document=Document(file.stem, "同名字幕", read(sub)))
                except Failure as exc:
                    self.report(f"忽略无效同名字幕 {sub.name}。{exc}")
        return Acquired(file.stem, audio=file)

    def prepare_audio(self, inp):
        """Return a mono 16 kHz PCM file and the decoded duration in milliseconds."""
        wav = self.temp / "speech.wav"
        self.report("FFmpeg · 提取单声道 16 kHz 音频")
        stats = self.run("ffmpeg", ["-nostdin", "-v", "error", "-xerror", "-nostats", "-progress", "pipe:1",
                                    "-protocol_whitelist", "file", "-i", inp, "-map", "0:a:0", "-vn",
                                    "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", wav])
        times = re.findall(r"^out_time_us=(\d+)", stats.read_text(errors="replace"), re.M)
        return wav, (int(times[-1]) + 500) // 1000 if times else None

    def transcribe(self, inp, title):
        wav, decoded = self.prepare_audio(inp)
        self.report(f"ASR · {self.spec.backend} · {self.spec.model}")
        result = asr.transcribe(wav, self.spec, self.lang)
        return Document(title, "ASR", result.cues, duration=decoded, decoded=decoded, audio=inp,
                        backend=result.backend, model=result.model, device=result.device, warning=result.warning)

    def _fetch(self, url, args, *, audio=False):
        site = {"www.youtube.com": "youtube", "www.douyin.com": "douyin",
                "www.bilibili.com": "bilibili"}.get(urlsplit(url).hostname)
        if not site:
            raise Failure("视频地址未规范化。")
        standard = [
            "--ignore-config", "--no-plugin-dirs", "--no-cookies", "--no-cookies-from-browser",
            "--no-cache-dir", "--no-remote-components", "--no-js-runtimes", "--xff", "never",
            "--use-extractors", site, "--no-playlist", "--playlist-items", "1", "--match-filters", "!is_live",
            "--extractor-args", "youtube:skip=translated_subs", "--quiet", "--no-progress",
            "--socket-timeout", "15", "--retries", "4", "--fragment-retries", "4",
            "--retry-sleep", "http:exp=1:8", "--retry-sleep", "fragment:exp=1:8", "--extractor-retries", "1",
            "--abort-on-unavailable-fragments", "--fixup", "never", "--output", "clip.%(ext)s",
        ]
        if audio:
            self.report("yt-dlp · 获取音轨")
            formats = "bestaudio[ext=m4a]/bestaudio" + ("/best" if site == "douyin" else "")
            standard.extend(["--format", formats, "--max-filesize", "512M"])
        try:
            return self.run("yt-dlp", [*standard, *args, "--", url], timeout=600 if audio else 75)
        except Failure as exc:
            if site == "douyin":
                raise Failure(f"{exc} 抖音可能限制匿名访问，请提供获准处理的本地文件。") from exc
            raise

    def download_audio(self, url):
        self._fetch(url, [], audio=True)
        for ext in ("m4a", "webm", "opus", "mp3", "aac", "ogg", "flac", "wav", "mka", "mp4"):
            path = self.temp / ("clip." + ext)
            if path.is_file() and not path.is_symlink() and path.stat().st_size > 0:
                return path
        raise Failure("未取得可用音轨，可能超出 512 MB 上限。")

    def metadata(self, url, *, video=False, captions=False):
        """A publication-only query never requests captions or media."""
        args = ["--simulate"]
        fields = PUBLISHED
        if video:
            fields += ",title,uploader,channel,language,duration"
        if captions:
            args.extend(["--write-subs", "--write-auto-subs"])
            fields += ",subtitles,automatic_captions"
        self.report("yt-dlp · 读取单条视频信息")
        out = self._fetch(url, [*args, "--print", "%(.{" + fields + "})j"])
        try:
            meta = json.loads(out.read_text(encoding="utf-8"))
            if not isinstance(meta, dict) or (video and not isinstance(meta.get("title"), str)):
                raise ValueError
            return meta
        except ValueError as exc:
            raise Failure("未取得单条视频信息。") from exc

    def _captions(self, url, title, code, auto):
        self._fetch(url, ["--skip-download", "--write-auto-subs" if auto else "--write-subs",
                          "--sub-langs", "^" + re.escape(code) + "$", "--sub-format", "/".join(FORMATS)])
        for ext in FORMATS:
            path = self.temp / f"clip.{code}.{ext}"
            if path.is_file() and not path.is_symlink():
                return Document(title, "平台字幕 · " + code, read(path))
        raise Failure("未收到字幕文件。")

    def fetch_online(self, url, *, prefer_subtitles=False):
        meta = self.metadata(url, video=True, captions=prefer_subtitles)
        track = select_track(meta, self.lang) if prefer_subtitles else None
        doc = None
        if track:
            try:
                doc = self._captions(url, meta["title"], *track)
            except (Failure, subprocess.TimeoutExpired) as exc:
                self.report("字幕不可用，改试音轨。" + str(exc))
        warning = None
        audio = None
        try:
            audio = self.download_audio(url)
        except (Failure, subprocess.TimeoutExpired) as exc:
            if doc is None:
                raise
            warning = "已取得字幕，但无法保存音轨。" + str(exc)
        duration = milliseconds(meta["duration"]) if meta.get("duration") is not None else None
        return Acquired(meta["title"], audio, doc,
                        {k: v for k, v in meta.items() if k not in ("subtitles", "automatic_captions")},
                        duration, warning)

    def finish(self, acquired):
        """Only the consumer calls ASR; subtitle imports use the same output path."""
        doc = acquired.document
        if doc is None:
            if acquired.audio is None:
                raise Failure("未取得可用音轨或字幕。")
            doc = self.transcribe(acquired.audio, acquired.title)
        if acquired.audio is not None:
            doc.audio = acquired.audio
        if acquired.metadata is not None:
            doc.metadata = acquired.metadata
        if acquired.duration is not None:
            doc.duration = acquired.duration
        if acquired.warning:
            doc.warning = "；".join(v for v in (doc.warning, acquired.warning) if v)
        return doc


def select_track(meta, lang):
    def available(tracks):
        return sorted(code for code, formats in (tracks or {}).items()
                      if re.fullmatch(r"[a-zA-Z]{2,3}(-[a-zA-Z0-9]{1,12})*", code)
                      and any(f.get("ext") in FORMATS for f in formats))

    def base(code):
        return code.removeprefix("ai-").split("-")[0].lower()

    manual = available(meta.get("subtitles"))
    originals = [c for c in available(meta.get("automatic_captions")) if c.endswith("-orig")]
    tracks = [c for c in manual if not c.startswith("ai-")] + originals + [c for c in manual if c.startswith("ai-")]
    if lang == "auto":
        lang = next(iter(originals), None) or meta.get("language")
        if not lang and len(set(map(base, manual))) == 1:
            lang = manual[0]
    code = next((c for c in tracks if lang and base(c) == base(lang)), None)
    return (code, code in originals) if code else None
