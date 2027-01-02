"""Read and write the Markdown archive and its mirrored M4A tracks."""
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import time
from urllib.parse import urlsplit

from subtitles import Failure, source, video_id


def project_root(value):
    if value:
        return Path(os.path.abspath(Path(value).expanduser()))
    configured = Path(__file__).resolve().parent.parent / "project-root"
    if configured.is_file() and not configured.is_symlink():
        default = Path(configured.read_text(encoding="utf-8").strip())
        if default.is_absolute():
            return default
    if Path.cwd().name == "Transcript":
        return Path.cwd()
    sibling = Path(__file__).resolve().parents[3] / "Transcript"
    if sibling.is_dir() and not sibling.is_symlink():
        return sibling
    return Path.home() / "Transcript"


def local_key(file):
    digest = hashlib.sha256()
    with file.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return "sha256:" + digest.hexdigest()


def platform(key):
    if key.startswith("sha256:"):
        return "Local"
    return {"www.bilibili.com": "Bilibili", "www.youtube.com": "YouTube",
            "www.douyin.com": "Douyin", "v.douyin.com": "Douyin"}[urlsplit(key).hostname]


def component(value):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '-', value).strip(' .')
    if re.match(r'(?i)^(con|prn|aux|nul|conin\$|conout\$|com\d|lpt\d)(\.|$)', name):
        name = '_' + name
    return name.encode()[:210].decode(errors='ignore').rstrip(' .') or 'Unknown'


def published(meta):
    try:
        return datetime.fromtimestamp(meta['timestamp'], timezone(timedelta(hours=8))).date().isoformat()
    except (KeyError, TypeError, ValueError, OverflowError, OSError):
        try:
            return datetime.strptime(meta['upload_date'], '%Y%m%d').date().isoformat()
        except (KeyError, TypeError, ValueError):
            return None


def safe_path(root, *parts):
    for part in parts:
        root = root / part
        if root.is_symlink():
            raise Failure(f"归档路径不能是符号链接：{root}")
    return root


def usable(path):
    return not path.is_symlink() and path.is_file() and path.stat().st_size > 0


@contextmanager
def writing(root):
    """Serialize writers without leaving a lock file or blocking ordinary reads."""
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    ignore = safe_path(root, ".gitignore")
    with ignore.open("a+", encoding="utf-8", newline="") as stream:
        if os.name == "nt":
            import msvcrt
            # Lock a byte beyond EOF so Git can still read the ignore rules.
            while True:
                try:
                    stream.seek(1 << 30)
                    msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError as exc:
                    if exc.errno not in (13, 11, 36):
                        raise
                    time.sleep(.2)
        else:
            import fcntl
            fcntl.flock(stream, fcntl.LOCK_EX)
        stream.seek(0)
        rules = stream.read()
        if "/Audio/" not in rules.splitlines():
            stream.write(("\n" if rules and not rules.endswith("\n") else "") + "/Audio/\n")
            stream.flush()
        yield


@contextmanager
def staged(path):
    """FFmpeg needs a nonexistent output with the correct extension."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent, prefix=".writing-") as tmp:
        output = Path(tmp) / ("item" + path.suffix)
        yield output
        if not usable(output):
            raise Failure(f"未生成有效归档：{path}")
        os.replace(output, path)


def header(stream):
    """Read only the flat, JSON-valued front matter emitted by this archive."""
    if stream.readline().strip() != "---":
        return {}
    fields = {}
    for line in stream:
        if line.strip() == "---":
            return fields
        name, sep, value = line.partition(":")
        if sep:
            try:
                fields[name] = json.loads(value)
            except ValueError:
                fields[name] = value.strip().strip("'")
    return {}


def identifier(value):
    if not isinstance(value, str):
        return None
    if re.fullmatch(r"sha256:[0-9a-f]{64}", value):
        return value
    return source(value)


def transcript(text):
    # Keep a hand-edited document even if its section heading was renamed.
    parts = re.split(r"(?m)^##[ \t]+逐字稿[ \t]*$", text, maxsplit=1)
    if len(parts) == 2:
        return parts[1].strip()
    return re.sub(r"^# [^\n]*", "", text.strip(), count=1).strip()


@dataclass
class Entry:
    md: Path
    audio: Path
    fields: dict
    body: str = ""

    def result(self, reused):
        data = dict(md=str(self.md), source=identifier(self.fields["url"]), title=self.fields["title"],
                    method=self.fields.get("source"), reused=reused,
                    segments=sum(line.startswith("[") for line in self.body.splitlines()))
        if usable(self.audio):
            data["audio"] = str(self.audio)
        for field, key in (("warning", "warning"), ("whisper_backend", "whisperBackend"),
                           ("whisper_threads", "whisperThreads")):
            if field in self.fields:
                data[key] = self.fields[field]
        return data

    def save_audio(self, pipeline, src):
        if not usable(self.audio):
            with staged(self.audio) as out:
                pipeline.archive(src, out, identifier(self.fields["url"]))

    def save_text(self, doc, aliases):
        fields = self.fields
        fields.update(source=doc.method, proofread=False)
        for key, value in (("warning", doc.warning), ("whisper_backend", doc.whisper_backend),
                           ("whisper_threads", doc.whisper_threads)):
            if value:
                fields[key] = value
            else:
                fields.pop(key, None)
        if aliases:
            fields["aliases"] = sorted(set(fields.get("aliases", [])) | set(aliases))
        self.body = "\n\n".join(f"[{c.label}] " + " ".join(c.text.splitlines()) for c in doc.cues)
        front = "".join(f"{k}: {json.dumps(v, ensure_ascii=False)}\n" for k, v in fields.items())
        with staged(self.md) as out:
            out.write_text(f"---\n{front}---\n\n# {fields['title']}\n\n## 逐字稿\n\n{self.body}\n",
                           encoding="utf-8", newline="\n")


class Archive:
    def __init__(self, root):
        if root.is_symlink():
            raise Failure(f"归档目录不能是符号链接：{root}")
        self.root = root
        self.index = {}  # Per invocation only. Markdown remains the source of truth.

    def local_source(self, file):
        # Passing a mirrored track directly must not create a second Local entry.
        if file.is_relative_to(self.root / "Audio") and file.suffix.lower() == ".m4a":
            parts = file.relative_to(self.root / "Audio").with_suffix(".md").parts
            if len(parts) == 3 and ".." not in parts:
                md = safe_path(self.root, *parts)
                if usable(md):
                    with md.open(encoding="utf-8-sig") as stream:
                        key = identifier(header(stream).get("url"))
                    if key and platform(key) == parts[0]:
                        return key
        return local_key(file)

    def _files(self, folder, pattern):
        if folder.is_dir():
            for author in sorted(folder.iterdir()):
                if not author.is_symlink() and author.is_dir():
                    for path in sorted(author.glob(pattern)):
                        if usable(path):
                            yield path

    def _index(self, site):
        index = {}
        for md in self._files(safe_path(self.root, site), "*.md"):
            try:
                with md.open(encoding="utf-8-sig") as stream:
                    fields = header(stream)
            except UnicodeError:
                continue
            key = identifier(fields.get("url"))
            if not key or platform(key) != site:
                continue
            index.setdefault(video_id(key), md)
            if site == "Douyin" and isinstance(fields.get("aliases"), list):
                for alias in fields["aliases"]:
                    if isinstance(alias, str) and alias.startswith("https://v.douyin.com/"):
                        index.setdefault(alias, md)
        return index

    def _entry(self, md, fields, body=""):
        audio = safe_path(self.root, "Audio", *md.relative_to(self.root).with_suffix(".m4a").parts)
        return Entry(md, audio, fields, body)

    def find(self, key, refresh=False):
        site = platform(key)
        if refresh or site not in self.index:
            self.index[site] = self._index(site)
        md = self.index[site].get(video_id(key))
        if not md:
            return None
        with md.open(encoding="utf-8-sig") as stream:
            fields = header(stream)
            body = transcript(stream.read())
        fields.setdefault("title", md.stem)
        return self._entry(md, fields, body)

    def orphan(self, key, pipeline, file=None):
        """Identify a lone track by its tag or an explicit link/file pairing."""
        site = platform(key)
        for audio in self._files(safe_path(self.root, "Audio", site), "*.m4a"):
            md = safe_path(self.root, site, audio.parent.name, audio.stem + ".md")
            if usable(md):
                continue
            tag = identifier(pipeline.audio_key(audio))
            if tag and video_id(tag) != video_id(key):
                continue
            if not tag and file != audio:
                continue
            date, _, title = md.stem.partition(" ")
            fields = dict(title=title or md.stem, author=md.parent.name, platform=site, url=key,
                          date=None if date == "Unknown" else date, language="und", tags=[])
            return Entry(md, audio, fields)
        return None

    def new(self, key, doc):
        site = platform(key)
        meta = doc.metadata or {}
        author = meta.get("uploader") or meta.get("channel") or "Unknown"
        date = published(meta)
        title = " ".join(doc.title.splitlines())
        folder = safe_path(self.root, site, component(author))
        stem = component(f"{date or 'Unknown'} {title}")
        fields = dict(title=title, author=author, platform=site, url=key, date=date,
                      language=meta.get("language") or "und", tags=[])
        # Never attach an unrelated, unidentified audio file by title alone.
        for suffix in ("", "-" + hashlib.sha256(key.encode()).hexdigest()[:12]):
            entry = self._entry(safe_path(folder, stem + suffix + ".md"), fields)
            if not entry.md.exists() and not entry.audio.exists():
                return entry
        raise Failure(f"归档文件重名：{stem}")
