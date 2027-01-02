"""Canonical video URLs, archive identifiers and restricted short-link resolution."""
import re
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, ProxyHandler, Request

from core import Failure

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
    if BILI.fullmatch(raw):
        return BROOT + raw
    if not re.fullmatch(r"(?:https?://)?[a-zA-Z0-9.-]+/[a-zA-Z0-9_./?&=%+#-]+", raw):
        return None
    parsed = urlsplit(raw if "://" in raw else "https://" + raw)
    host = parsed.hostname
    parts = parsed.path.strip("/").split("/")
    query = parse_qs(parsed.query, keep_blank_values=True)
    if host in ("bilibili.com", "www.bilibili.com", "m.bilibili.com"):
        if len(parts) != 2 or parts[0] != "video" or not BILI.fullmatch(parts[1]):
            return None
        page = query.get("p", ["1"])[0]
        if not re.fullmatch(r"[0-9]{1,18}", page) or int(page) < 1:
            return None
        return BROOT + parts[1] + (f"?p={int(page)}" if int(page) > 1 else "")
    if host in ("www.douyin.com", "douyin.com", "www.iesdouyin.com", "iesdouyin.com"):
        if parts[:-1] in (["video"], ["share", "video"]) and re.fullmatch(r"[0-9]{5,25}", parts[-1]):
            return "https://www.douyin.com/video/" + parts[-1]
        return None
    if host == "v.douyin.com" and len(parts) == 1 and re.fullmatch(r"[A-Za-z0-9_-]+", parts[0]):
        return "https://v.douyin.com/" + parts[0] + "/"
    video = None
    if host == "youtu.be" and len(parts) == 1:
        video = parts[0]
    elif host in ("youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"):
        if parts == ["watch"]:
            video = query.get("v", [None])[0]
        elif len(parts) == 2 and parts[0] in ("shorts", "embed", "live"):
            video = parts[1]
    return "https://www.youtube.com/watch?v=" + video if video and YT.fullmatch(video) else None


def resolve_short(url):
    """Resolve only an explicit Douyin short link. Never follow a foreign redirect."""
    if not url.startswith("https://v.douyin.com/"):
        return url

    class NoRedirect(HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None

    opener = build_opener(ProxyHandler(), NoRedirect())
    try:
        with opener.open(Request(url, method="HEAD"), timeout=15):
            raise Failure("抖音短链接未返回视频地址。")
    except HTTPError as exc:
        exc.close()
        target = source(exc.headers.get("Location", "")) if exc.code in (301, 302, 303, 307, 308) else None
        if target and target.startswith("https://www.douyin.com/video/"):
            return target
        raise Failure("抖音短链接未解析为允许的单条视频。") from exc
    except URLError as exc:
        raise Failure("抖音短链接解析失败：" + str(exc.reason)) from exc
