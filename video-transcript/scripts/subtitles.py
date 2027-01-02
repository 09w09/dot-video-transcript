"""Parse user and platform captions without guessing missing times."""
from decimal import Decimal
import html
import json
from pathlib import Path
import re
from urllib.parse import parse_qs, urlsplit

from core import Cue, Failure, milliseconds

CLOCK = r"(?:(?:[0-9]{1,3}:[0-5][0-9])|[0-9]{1,3}):[0-5][0-9](?:[.,][0-9]{1,3})?"
INTERVAL = re.compile(rf"^({CLOCK})\s*-->\s*({CLOCK})(?:\s|$)")
STAMP = re.compile(rf"^[\[（(]?\s*({CLOCK})(?=$|\s|[\]）)\u4e00-\u9fff])[\]）)]?\s*(.*)$")
TYPES = ("srt", "vtt", "json", "txt")


def clock_ms(stamp):
    if not re.fullmatch(CLOCK, stamp):
        raise ValueError("字幕时间码无效")
    *prefix, seconds = stamp.replace(",", ".").split(":")
    minutes = int(prefix[-1]) + (60 * int(prefix[0]) if len(prefix) == 2 else 0)
    return minutes * 60_000 + milliseconds(seconds)


def _json(text):
    try:
        rows = json.loads(text, parse_float=Decimal)
        if isinstance(rows, dict):
            rows = next((rows[k] for k in ("body", "segments", "transcription") if k in rows), [])
        if not isinstance(rows, list):
            raise ValueError
        cues = []
        for row in rows:
            body = row.get("content", row.get("text"))
            if not isinstance(body, str) or not body.strip():
                continue
            if "offsets" in row:  # Integer milliseconds.
                start, end = (row["offsets"][k] for k in ("from", "to"))
            elif "timestamps" in row:
                start, end = (clock_ms(row["timestamps"][k]) for k in ("from", "to"))
            else:  # Bilibili JSON and segment lists use seconds.
                start = row.get("from", row.get("start"))
                end = row.get("to", row.get("end"))
                start = milliseconds(start) if start is not None else None
                end = milliseconds(end) if end is not None else None
            cues.append(Cue(len(cues) + 1, start, end, body.strip()))
        return cues
    except (TypeError, ValueError, KeyError, AttributeError) as exc:
        raise Failure("请检查 JSON 字幕格式和时间码。") from exc


def _intervals(lines, webvtt):
    if any("-->" in line and not INTERVAL.match(line) for line in lines):
        raise Failure("字幕时间码无效。")
    cues = []
    i = 0
    while i < len(lines):
        match = INTERVAL.match(lines[i])
        i += 1
        if not match:
            continue
        start, end = map(clock_ms, match.groups())
        if end <= start:
            raise Failure("字幕时间码无效。")
        body = []
        while i < len(lines) and lines[i] and not INTERVAL.match(lines[i]):
            if lines[i].isdigit() and i + 1 < len(lines) and INTERVAL.match(lines[i + 1]):
                break
            row = html.unescape(re.sub(r"</?(?:[a-zA-Z][^>]*|[0-9][0-9:.,]*)>", "", lines[i])).strip()
            i += 1
            # Rolling WebVTT captions may repeat the preceding line.
            if webvtt and not body and cues and start <= cues[-1].end + 50 and row == cues[-1].text:
                continue
            if row:
                body.append(row)
        if body:
            cues.append(Cue(len(cues) + 1, start, end, " ".join(body)))
    return cues


def _plain(lines):
    cues = []
    start = None
    body = []
    for line in filter(None, lines):
        match = STAMP.match(line)
        if match:
            if body:
                cues.append(Cue(len(cues) + 1, start, None, " ".join(body)))
            elif start is None:
                headers = ("transcript", "search in video", "文稿", "转写文稿", "视频字幕", "在视频中搜索")
                while cues and cues[-1].text.lower() in headers:
                    cues.pop()
            start = clock_ms(match[1])
            body = [match[2]] if match[2] else []
        elif start is not None:
            body.append(line)
        else:
            chunk = ""
            for char in line:
                chunk += char
                if len(chunk) >= 200 or (len(chunk) >= 90 and char in "。！？.!? "):
                    cues.append(Cue(len(cues) + 1, None, None, chunk))
                    chunk = ""
            if chunk:
                cues.append(Cue(len(cues) + 1, None, None, chunk))
    if body:
        cues.append(Cue(len(cues) + 1, start, None, " ".join(body)))
    return cues


def read(file):
    file = Path(file)
    if not file.is_file() or file.stat().st_size > 32 * 1024 * 1024:
        raise Failure("请导入小于 32 MB 的有效字幕文件。")
    raw = file.read_bytes()
    ext = file.suffix.lower().lstrip(".")
    encoding = "utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
    try:
        text = raw.decode(encoding).strip()
    except UnicodeError as exc:
        raise Failure("请将字幕另存为 UTF-8 编码后导入。") from exc
    if ext == "json":
        cues = _json(text)
    else:
        lines = [line.strip() for line in text.splitlines()]
        webvtt = text.startswith("WEBVTT")
        if ext in ("srt", "vtt") or webvtt or any(INTERVAL.match(line) for line in lines):
            cues = _intervals(lines, webvtt)
        else:
            cues = _plain(lines)
    if not cues:
        raise Failure("没有读到有效的字幕或文字，请检查文件内容。")
    return cues


def matching(url, folder):
    parsed = urlsplit(url)
    query = parse_qs(parsed.query)
    ident = query.get("v", [parsed.path.strip("/").split("/")[-1]])[0]
    page = query.get("p", ["1"])[0]
    tag = re.escape(ident)

    def match(file):
        if file.suffix.lower().lstrip(".") not in TYPES or not file.is_file() or file.is_symlink():
            return False
        base = file.stem
        if re.search(rf"(?:^{tag}|\[{tag}\])[_ .-][Pp]0*{page}$|\[{tag}_[Pp]0*{page}\]$", base):
            return True
        if base == ident:
            return page == "1"
        if not base.endswith("[" + ident + "]"):
            return False
        mark = re.search(r"(?:^|[\s_–.\[-])[Pp]([0-9]+)(?:[\] ._–-]|$)", base[:-(len(ident) + 2)])
        return int(mark[1]) == int(page) if mark else page == "1"

    try:
        files = [f for f in Path(folder).iterdir() if match(f)]
    except OSError:
        return None
    return min(files, key=lambda f: (TYPES.index(f.suffix.lower().lstrip(".")), f.name), default=None)
