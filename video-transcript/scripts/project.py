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

from core import Failure
from runtime import default_project
from sources import source, video_id

SITES = ("Bilibili", "YouTube", "Douyin", "Local")
TIMECODES = "<!-- transcript-timecodes -->"
FULL_TIME = r"\d{2,}:[0-5]\d:[0-5]\d\.\d{3}"
FULL_LABEL = re.compile(rf"(?m)^\[({FULL_TIME})(?: --> ({FULL_TIME}))?\](?=[ \t])")


def compact_body(body, key):
    """Render short reference links without losing any original text or endpoints."""
    if TIMECODES in body.splitlines():
        return body
    refs = []

    def replace(match):
        start, end = match.groups()
        hours, minutes, seconds = start.split(":")
        label = start.split(".")[0] if int(hours) else f"{minutes}:{seconds[:2]}"
        whole, fraction = seconds.split(".")
        total_seconds = int(hours) * 3600 + int(minutes) * 60 + int(whole)
        if key.startswith("https://www.bilibili.com/video/"):
            dest = key + ("&" if "?" in key else "?") + f"t={total_seconds}.{fraction}"
        elif key.startswith("https://www.youtube.com/watch?"):
            dest = key + f"&t={total_seconds}s"
        elif key.startswith("https://"):
            dest = key  # A platform without a verified seek parameter.
        else:
            dest = "#"  # A local transcript has no online source URL.
        ref = f"t{len(refs) + 1:03d}"
        title = f"{start} → {end}" if end else start
        refs.append(f'[{ref}]: {dest} "{title}"')
        return f"[{label}][{ref}]"

    visible = FULL_LABEL.sub(replace, body)
    if not refs:
        return body
    return visible.rstrip("\n") + "\n\n" + TIMECODES + "\n" + "\n".join(refs) + "\n"



def project_root(value):
    if value:
        return Path(os.path.abspath(Path(value).expanduser()))
    configured = default_project()
    if configured:
        return configured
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
    """Keep the archive's UTC+8 calendar day and never expand a date to midnight."""
    for name in ("release_timestamp", "timestamp"):
        try:
            value = meta.get(name)
            if type(value) in (int, float):
                return datetime.fromtimestamp(value, timezone(timedelta(hours=8))).isoformat()
        except (ValueError, OverflowError, OSError):
            continue
    for name in ("release_date", "upload_date"):
        value = meta.get(name)
        if re.fullmatch(r"[0-9]{8}", str(value)):
            try:
                return datetime.strptime(str(value), "%Y%m%d").date().isoformat()
            except ValueError:
                continue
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
def writing(root, *, jobs=False):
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
        wanted = ["/Audio/", "/.video-transcript/"] if jobs else ["/Audio/"]
        missing = [rule for rule in wanted if rule not in rules.splitlines()]
        if missing:
            stream.write(("\n" if rules and not rules.endswith("\n") else "") + "\n".join(missing) + "\n")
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


def front_matter(fields):
    lines = "".join(f"{k}: {json.dumps(v, ensure_ascii=False)}\n" for k, v in fields.items())
    return f"---\n{lines}---\n"


@dataclass
class Entry:
    md: Path
    audio: Path
    fields: dict
    body: str = ""

    def result(self, reused):
        data = dict(md=str(self.md), source=identifier(self.fields["url"]), title=self.fields["title"],
                    method=self.fields.get("source"), reused=reused,
                    segments=sum(line.startswith("[") for line in self.body.split(TIMECODES, 1)[0].splitlines()))
        if usable(self.audio):
            data["audio"] = str(self.audio)
        for field in ("backend", "model", "device", "published_at"):
            data[field] = self.fields.get(field)
        if self.fields.get("warning"):
            data["warning"] = self.fields["warning"]
        return data

    def needs_publication(self):
        if "published_at" not in self.fields:
            raise Failure("归档缺少 published_at，请先执行 migrate.py。")
        current = self.fields["published_at"]
        if current is None:
            return True
        if not isinstance(current, str):
            raise Failure("归档 published_at 格式无效。")
        return len(current) == 10

    def update_published(self, meta):
        value = published(meta)
        if not value:
            raise Failure("平台未提供可用的发布时间。")
        current = self.fields.get("published_at")
        if current and len(value) == 10:
            return False
        # Preserve every byte of the body, including manual edits and line endings.
        raw = self.md.read_bytes()
        pattern = re.compile(rb"(?m)^published_at:[^\r\n]*")
        updated, count = pattern.subn(b"published_at: " + json.dumps(value).encode(), raw, count=1)
        if not count:
            raise Failure("无法定位发布时间字段。")
        with staged(self.md) as out:
            out.write_bytes(updated)
        self.fields["published_at"] = value
        return True

    def save_audio(self, pipeline, src):
        if not usable(self.audio):
            with staged(self.audio) as out:
                pipeline.archive(src, out, identifier(self.fields["url"]))

    def save_text(self, doc, aliases=()):
        fields = dict(self.fields, source=doc.method, proofread=False,
                      backend=doc.backend, model=doc.model, device=doc.device)
        fields.pop("threads", None)
        fields.pop("warning", None)
        if doc.warning:
            fields["warning"] = doc.warning
        if aliases:
            fields["aliases"] = sorted(set(fields.get("aliases", [])) | set(aliases))
        body = compact_body("\n\n".join(f"[{c.label}] " + " ".join(c.text.splitlines()) for c in doc.cues),
                            identifier(fields["url"])).rstrip("\n")
        with staged(self.md) as out:
            out.write_text(f"{front_matter(fields)}\n# {fields['title']}\n\n## 逐字稿\n\n{body}\n",
                           encoding="utf-8", newline="\n")
        self.fields, self.body = fields, body


class Archive:
    def __init__(self, root):
        if root.is_symlink():
            raise Failure(f"归档目录不能是符号链接：{root}")
        self.root = root
        self.index = {}  # Per invocation only. Markdown remains the source of truth.

    def local_source(self, file, pipeline):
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
                key = identifier(pipeline.audio_key(file))
                if key and platform(key) == parts[0]:
                    return key
                raise Failure("无法确定归档音频标识。请使用 --link 关联原视频。")
        return local_key(file)

    def _files(self, folder, pattern):
        if folder.is_dir():
            for author in sorted(folder.iterdir()):
                if not author.is_symlink() and author.is_dir():
                    for path in sorted(author.glob(pattern)):
                        if usable(path):
                            yield path

    def records(self, site):
        for md in self._files(safe_path(self.root, site), "*.md"):
            try:
                with md.open(encoding="utf-8-sig") as stream:
                    fields = header(stream)
            except UnicodeError:
                continue
            key = identifier(fields.get("url"))
            if not key or platform(key) != site:
                continue
            yield key, md, fields

    def _index(self, site):
        index = {}
        for key, md, fields in self.records(site):
            canonical = video_id(key)
            if canonical in index and index[canonical] != md:
                index[canonical] = None
            else:
                index[canonical] = md
            if site == "Douyin" and isinstance(fields.get("aliases"), list):
                for alias in fields["aliases"]:
                    if isinstance(alias, str) and alias.startswith("https://v.douyin.com/"):
                        index.setdefault(alias, md)
        return index

    def keys(self, author=None):
        for site in SITES:
            for key, _, fields in self.records(site):
                if author is None or fields.get("author") == author:
                    yield key

    def _entry(self, md, fields, body=""):
        audio = safe_path(self.root, "Audio", *md.relative_to(self.root).with_suffix(".m4a").parts)
        return Entry(md, audio, fields, body)

    def find(self, key, refresh=False):
        site = platform(key)
        if refresh or site not in self.index:
            self.index[site] = self._index(site)
        identity = video_id(key)
        if identity not in self.index[site]:
            return None
        md = self.index[site][identity]
        if md is None:
            raise Failure(f"存在重复归档，请先核对 {identity}")
        with md.open(encoding="utf-8-sig") as stream:
            fields = header(stream)
            body = transcript(stream.read())
        if not identifier(fields.get("url")):
            raise Failure(f"文稿缺少有效标识 {md}")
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
                          published_at=None if date == "Unknown" else date, language="und", tags=[])
            return Entry(md, audio, fields)
        return None

    def new(self, key, doc):
        site = platform(key)
        meta = doc.metadata or {}
        author = meta.get("uploader") or meta.get("channel") or "Unknown"
        when = published(meta)
        title = " ".join(doc.title.splitlines())
        folder = safe_path(self.root, site, component(author))
        stem = component(f"{when[:10] if when else 'Unknown'} {title}")
        fields = dict(title=title, author=author, platform=site, url=key, published_at=when,
                      language=meta.get("language") or "und", tags=[])
        # Never attach an unrelated, unidentified audio file by title alone.
        for suffix in ("", "-" + hashlib.sha256(key.encode()).hexdigest()[:12]):
            entry = self._entry(safe_path(folder, stem + suffix + ".md"), fields)
            if not entry.md.exists() and not entry.audio.exists():
                return entry
        raise Failure(f"归档文件重名：{stem}")
