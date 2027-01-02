"""Portable transcript parsing and video source identity."""
from dataclasses import dataclass
import html
import json
import math
from pathlib import Path
import re
from urllib.parse import urlsplit, parse_qs
from urllib.request import build_opener, HTTPRedirectHandler, ProxyHandler, Request
from urllib.error import HTTPError, URLError


class Failure(Exception):
    pass


@dataclass
class Cue:
    id: int
    start: float
    end: float
    text: str

    @property
    def timed(self):
        return self.end > self.start

    @property
    def label(self):
        return timestamp(self.start) if self.timed else f"第 {self.id} 段"


def timestamp(value):
    secs = round(value * 1000) // 1000
    h, rem = divmod(secs, 3600)
    m, s = divmod(rem, 60)
    return (f"{h:02d}:" if h else "") + f"{m:02d}:{s:02d}"


CLOCK = r"(?:[0-9]{1,3}:)?[0-9]{1,3}:[0-5][0-9](?:[.,][0-9]{1,3})?"
INTERVAL = re.compile(rf"^({CLOCK})\s*-->\s*({CLOCK})(?:\s|$)")
STAMP = re.compile(rf"^[\[（(]?\s*({CLOCK})(?=$|\s|[\]）)\u4e00-\u9fff])[\]）)]?\s*(.*)$")
TYPES = ("srt", "vtt", "json", "txt")


def seconds(stamp):
    out = 0
    for part in stamp.replace(",", ".").split(":"):
        out = out * 60 + float(part)
    return out


def read(file, *, on_invalid_utf8=None):
    file = Path(file)
    if not file.is_file() or file.stat().st_size > 32 * 1024 * 1024:
        raise Failure("请导入小于 32 MB 的有效字幕文件。")
    raw = file.read_bytes()
    ext = file.suffix.lower().lstrip(".")
    encoding = "utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
    try:
        text = raw.decode(encoding).strip()
    except UnicodeError as exc:
        # Only caller-identified ASR JSON may contain malformed token bytes.
        # Imported subtitles remain strict; JSON parsing still validates structure.
        if on_invalid_utf8 is None or ext != "json" or encoding != "utf-8-sig":
            raise Failure("请将字幕另存为 UTF-8 编码后导入。") from exc
        text = raw.decode(encoding, errors="replace").strip()
        on_invalid_utf8("ASR 输出含非法 UTF-8 字节，已用 � 替换，请回听核对。")
    rows = []

    def add(body, start=0, end=0):
        if not isinstance(body, str):
            return
        body = body.strip()
        if body and all(isinstance(v, (int,float)) and math.isfinite(v) for v in (start,end)) and 0 <= start <= end < 1e8 and (end > start or start == end == 0):
            rows.append(Cue(len(rows)+1,start,end,body))

    if ext == "json":
        try:
            data = json.loads(text)
        except ValueError as exc:
            raise Failure("请检查 JSON 字幕格式。") from exc
        if isinstance(data, dict):
            data = next((data[key] for key in ("body","segments","transcription") if key in data), [])
        if isinstance(data,list):
            for row in data:
                if not isinstance(row,dict):
                    continue
                body = row.get("content",row.get("text"))
                try:
                    if "offsets" in row:
                        a,b = (row["offsets"][k]/1000 for k in ("from","to"))
                    elif "timestamps" in row:
                        a,b = (seconds(row["timestamps"][k]) for k in ("from","to"))
                    else:
                        a,b = row.get("from",row.get("start")),row.get("to",row.get("end"))
                    add(body,a,b)
                except (TypeError,ValueError,KeyError,AttributeError):
                    continue
    else:
        lines = [line.strip() for line in text.splitlines()]
        if ext in ("srt","vtt") or text.startswith("WEBVTT") or any(INTERVAL.match(line) for line in lines):
            if any("-->" in line and not INTERVAL.match(line) for line in lines):
                raise Failure("字幕时间码无效。")
            i = 0
            while i < len(lines):
                m = INTERVAL.match(lines[i]); i += 1
                if not m:
                    continue
                start,end = map(seconds,m.groups())
                if end <= start:
                    raise Failure("字幕时间码无效。")
                body = []
                while i < len(lines) and lines[i] and not INTERVAL.match(lines[i]):
                    if lines[i].isdigit() and i+1<len(lines) and INTERVAL.match(lines[i+1]):
                        break
                    row = html.unescape(re.sub(r"</?(?:[a-zA-Z][^>]*|[0-9][0-9:.,]*)>","",lines[i])).strip()
                    i += 1
                    if not body and text.startswith("WEBVTT") and rows and start <= rows[-1].end+.05 and row == rows[-1].text:
                        continue
                    if row: body.append(row)
                add(" ".join(body),start,end)
        else:
            start = None; body = []
            for line in filter(None,lines):
                m = STAMP.match(line)
                if m:
                    t = seconds(m[1])
                    if start is not None: add(" ".join(body),start,t if t>start else start+1)
                    else:
                        while rows and rows[-1].text.lower() in ("transcript","search in video","文稿","转写文稿","视频字幕","在视频中搜索"):
                            rows.pop()
                    start = t; body = [m[2]] if m[2] else []
                elif start is not None: body.append(line)
                else:
                    chunk = ""
                    for char in line:
                        chunk += char
                        if len(chunk)>=200 or (len(chunk)>=90 and char in "。！？.!? "):
                            add(chunk); chunk=""
                    add(chunk)
            if start is not None: add(" ".join(body),start,start+3)
    if not rows:
        raise Failure("没有读到有效的字幕或文字，请检查文件内容。")
    return rows


BILI = re.compile(r"(?:BV[0-9a-zA-Z]{10}|av[0-9]{1,18})")
YT = re.compile(r"[0-9a-zA-Z_-]{11}")
BROOT = "https://www.bilibili.com/video/"
BV_ALPHABET = "FcwAPNKTMug3GV5Lj7EJnHpWsx4tb8haYeviqBz6rkCy12mUSDQX9RdoZf"


def video_id(key):
    """Use the same identity for Bilibili's decimal and base-58 video IDs."""
    if not key.startswith(BROOT + "av"):
        return key
    number, sep, part = key[len(BROOT + "av"):].partition("?")
    aid = int(number)
    if not 0 < aid < 1 << 51:
        return key
    value = (aid | (1 << 51)) ^ 23442827791579
    digits = list("BV1000000000")
    for i in range(11, 2, -1):
        value, index = divmod(value, 58)
        digits[i] = BV_ALPHABET[index]
    digits[3], digits[9] = digits[9], digits[3]
    digits[4], digits[7] = digits[7], digits[4]
    return BROOT + "".join(digits) + sep + part


def source(raw):
    raw = raw.strip()
    if BILI.fullmatch(raw): return BROOT+raw
    if not re.fullmatch(r"(?:https?://)?[a-zA-Z0-9.-]+/[a-zA-Z0-9_./?&=%+#-]+",raw): return None
    try:
        p = urlsplit(raw if "://" in raw else "https://"+raw)
        host = p.hostname
        parts = p.path.strip("/").split("/")
        q = parse_qs(p.query,keep_blank_values=True)
    except ValueError:
        return None
    if host in ("bilibili.com","www.bilibili.com","m.bilibili.com"):
        if len(parts)!=2 or parts[0]!="video" or not BILI.fullmatch(parts[1]): return None
        page=q.get("p",["1"])[0]
        if not re.fullmatch(r"[0-9]{1,18}",page) or int(page)<1: return None
        return BROOT+parts[1]+(f"?p={int(page)}" if int(page)>1 else "")
    if host in ("www.douyin.com","douyin.com","www.iesdouyin.com","iesdouyin.com"):
        if ((len(parts)==2 and parts[0]=="video") or (len(parts)==3 and parts[:2]==["share","video"])) and re.fullmatch(r"[0-9]{5,25}",parts[-1]):
            return "https://www.douyin.com/video/"+parts[-1]
        return None
    if host=="v.douyin.com" and len(parts)==1 and re.fullmatch(r"[A-Za-z0-9_-]+",parts[0]):
        return "https://v.douyin.com/"+parts[0]+"/"
    video = None
    if host=="youtu.be" and len(parts)==1: video=parts[0]
    elif host in ("youtube.com","www.youtube.com","m.youtube.com","music.youtube.com"):
        if parts==["watch"]: video=q.get("v",[None])[0]
        elif len(parts)==2 and parts[0] in ("shorts","embed","live"): video=parts[1]
    return "https://www.youtube.com/watch?v="+video if video and YT.fullmatch(video) else None


def resolve_short(url):
    """Resolve only an explicit Douyin short link; never follow a foreign redirect."""
    if not url.startswith("https://v.douyin.com/"):
        return url
    class NoRedirect(HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs): return None
    opener=build_opener(ProxyHandler(),NoRedirect())
    try:
        with opener.open(Request(url,method="HEAD"),timeout=15):
            raise Failure("抖音短链接未返回视频地址。")
    except HTTPError as exc:
        target=source(exc.headers.get("Location","")) if exc.code in (301,302,303,307,308) else None
        if target and target.startswith("https://www.douyin.com/video/"):
            return target
        raise Failure("抖音短链接未解析为允许的单条视频。") from exc
    except URLError as exc:
        raise Failure("抖音短链接解析失败："+str(exc.reason)) from exc


def matching(url, folder):
    p=urlsplit(url); q=parse_qs(p.query)
    ident=q.get("v",[p.path.strip("/").split("/")[-1]])[0]; page=q.get("p",["1"])[0]
    tag=re.escape(ident)
    def match(f):
        if f.suffix.lower().lstrip(".") not in TYPES or not f.is_file() or f.is_symlink(): return False
        base=f.stem
        if re.search(rf"(?:^{tag}|\[{tag}\])[_ .-][Pp]0*{page}$|\[{tag}_[Pp]0*{page}\]$",base): return True
        if base==ident: return page=="1"
        if not base.endswith("["+ident+"]"): return False
        mark=re.search(r"(?:^|[\s_–.\[-])[Pp]([0-9]+)(?:[\] ._–-]|$)",base[:-(len(ident)+2)])
        return int(mark[1])==int(page) if mark else page=="1"
    try: files=[f for f in Path(folder).iterdir() if match(f)]
    except OSError: return None
    return min(files,key=lambda f:(TYPES.index(f.suffix.lower().lstrip(".")),f.name)) if files else None
