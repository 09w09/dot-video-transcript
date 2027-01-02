#!/usr/bin/env python3
"""Process one or more videos against a single transcript archive."""
import argparse
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time

from pipeline import DEFAULT_MODEL, Pipeline, readable_model, tool, whisper_config
from project import Archive, identifier, project_root, usable, writing
from subtitles import Cue, Failure, TYPES, matching, resolve_short, source, video_id


def log(text):
    print(text, file=sys.stderr)


def check_cues(doc):
    warnings = [doc.warning] if doc.warning else []
    cues = doc.cues
    if doc.decoded and any(c.end > doc.decoded for c in cues):
        cues = [Cue(c.id, c.start, min(c.end, doc.decoded), c.text)
                for c in cues if c.start < doc.decoded]
        if not cues:
            raise Failure("没有位于音轨时间范围内的有效文字。")
        warnings.append(f"识别时间超出音轨，已按音频时长截断。请回听核对 {cues[-1].label} 附近的末句。")
    if doc.duration and doc.decoded and doc.duration - doc.decoded > max(3, doc.duration * .01):
        warnings.append("解码音轨短于视频，文稿可能不完整。")
    for i in range(3, len(cues)):
        if len({c.text for c in cues[i-3:i+1]}) == 1:
            warnings.append(f"{cues[i-3].label} 附近有连续重复，可能是识别错误，请回听核实。")
            break
    doc.cues = cues
    doc.warning = "；".join(warnings) or None


def check(model, device="auto", threads=None):
    missing = []
    name, count, gpu = whisper_config(device, threads)
    for program in ("yt-dlp", "ffmpeg", name):
        found = tool(program)
        print("✓ " + found if found else "缺少 " + program)
        if not found:
            missing.append(program)
    if readable_model(model):
        print("✓ " + str(model))
    else:
        print("模型不可用 " + str(model))
        missing.append("Whisper 模型")
    mode = ("GPU 优先" if device == "auto" else "请求 GPU") if gpu else "CPU"
    print(f"Whisper 计划　{mode} · {count} 线程")
    print("本地字幕导入　可用")
    if missing:
        raise Failure("依赖未齐，仍可导入本地字幕。")


def acquire(pipeline, key, entry, file, subtitle, offline):
    if file and not pipeline.force and file.suffix.lower().lstrip(".") in TYPES:
        return pipeline.local(file)
    if entry and usable(entry.audio):
        return pipeline.transcribe(entry.audio, entry.fields["title"])
    if file:
        return pipeline.local(file)
    if subtitle:
        try:
            return pipeline.local(subtitle)
        except Failure:
            if offline:
                raise
    if offline:
        if pipeline.force:
            raise Failure("离线模式下没有匹配的归档音频。请指定本地音视频。")
        raise Failure("离线模式下未找到匹配文稿或有效字幕。未联网。")
    return pipeline.online(key, direct=pipeline.force)


def process(archive, key, aliases, args):
    """Only a miss, a missing track or explicit re-transcription needs a writer."""
    media = args.file if args.file and args.file.suffix.lower().lstrip(".") not in TYPES else None
    entry = archive.find(key)
    if entry and entry.body and not args.transcribe:
        if usable(entry.audio) or (args.offline and not media):
            return entry.result(reused=True)

    with tempfile.TemporaryDirectory(prefix="video-transcript-") as tmp:
        pipeline = Pipeline(tmp, args.lang, args.model, args.transcribe,
                            (lambda _: None) if args.agent else log, args.device, args.threads)
        subtitle = None
        if not args.file and not args.transcribe and not (entry and entry.body):
            subtitle = matching(key, args.folder)
        if args.offline and not args.file and not subtitle:
            prior = entry or archive.orphan(key, pipeline)
            if not prior or not usable(prior.audio):
                raise Failure("离线模式下未找到匹配文稿、字幕或归档音频。未联网。")
        with writing(archive.root):
            # Another process may have completed the same video while we waited.
            entry = archive.find(key, refresh=True)
            if entry and entry.body and not args.transcribe:
                data = entry.result(reused=True)
                if "audio" not in data and (media or not args.offline):
                    try:
                        entry.save_audio(pipeline, media or pipeline.download_audio(key))
                        data["audio"] = str(entry.audio)
                    except (Failure, subprocess.TimeoutExpired) as exc:
                        data["warning"] = (data.get("warning", "") + " 补齐音轨失败。" + str(exc)).strip()
                return data

            entry = entry or archive.orphan(key, pipeline, args.file)
            doc = acquire(pipeline, key, entry, args.file, subtitle, args.offline)
            check_cues(doc)
            entry = entry or archive.new(key, doc)
            if doc.audio:
                entry.save_audio(pipeline, doc.audio)
            entry.save_text(doc, aliases)
            data = entry.result(reused=False)
            if doc.duration is not None:
                data["mediaSeconds"] = doc.duration
            if doc.decoded is not None:
                data["decodedSeconds"] = doc.decoded
            if all(c.timed for c in doc.cues):
                data.update(firstStart=min(c.start for c in doc.cues), lastEnd=max(c.end for c in doc.cues))
            return data


def identify(raw, args, archive):
    if raw is None:
        return archive.local_source(args.file), []
    link = source(raw)
    if not link:
        raise Failure("请提供 B 站、YouTube 或抖音单条视频的完整地址。")
    if link.startswith("https://v.douyin.com/"):
        entry = archive.find(link)
        if entry:
            return identifier(entry.fields["url"]), []
        if not args.offline:
            return resolve_short(link), [link]
    return link, []


def main():
    parser = argparse.ArgumentParser(description="Dot 视频逐字稿：Mac / Linux / Windows")
    parser.add_argument("--link", action="append", default=[], help="视频链接，可重复指定")
    parser.add_argument("--batch", type=Path, help="UTF-8 链接清单，每行一条")
    parser.add_argument("--file", type=Path, help="本地音视频或字幕文件")
    parser.add_argument("--folder", type=Path, default=Path.cwd(), help="搜索同一视频的本地字幕")
    parser.add_argument("--model", type=Path, default=os.environ.get("VIDEO_TRANSCRIPT_MODEL", DEFAULT_MODEL))
    parser.add_argument("--project", default=os.environ.get("VIDEO_TRANSCRIPT_PROJECT"),
                        help="Markdown 和音频归档根目录")
    parser.add_argument("--lang", choices=("auto", "zh", "en", "ja", "ko"), default="auto")
    devices = ("auto", "cpu", "gpu")
    parser.add_argument("--device", choices=devices, default=os.environ.get("VIDEO_TRANSCRIPT_DEVICE", "auto"),
                        help="选择 Whisper 计算设备")
    parser.add_argument("--threads", type=int, default=os.environ.get("VIDEO_TRANSCRIPT_THREADS"),
                        help="Whisper 线程数，默认自动选择")
    parser.add_argument("--agent", action="store_true", help="只输出 Markdown 绝对路径")
    parser.add_argument("--offline", action="store_true", help="禁止联网")
    parser.add_argument("--transcribe", action="store_true", help="重新听写并更新原逐字稿")
    parser.add_argument("--check", action="store_true", help="检查依赖和计算设备")
    a = parser.parse_args()
    if a.device not in devices:
        parser.error("VIDEO_TRANSCRIPT_DEVICE 应为 auto、cpu 或 gpu")
    if a.threads is not None and not 1 <= a.threads <= 512:
        parser.error("--threads 应为 1 到 512 之间的整数")
    a.model = a.model.expanduser().absolute()
    if a.check:
        return check(a.model, a.device, a.threads)
    batch = a.batch is not None or len(a.link) > 1
    if batch and a.file:
        parser.error("--file 只能关联单条视频")
    if a.batch:
        lines = a.batch.expanduser().read_text(encoding="utf-8-sig").splitlines()
        a.link.extend(line.strip() for line in lines if line.strip() and not line.lstrip().startswith("#"))
    if not a.file and not a.link:
        raise Failure("请提供 --link、非空 --batch 清单或 --file。")
    a.folder = a.folder.expanduser().absolute()
    if a.file:
        a.file = Path(os.path.abspath(a.file.expanduser()))
        if not a.file.is_file():
            raise Failure("找不到本地文件。")
        a.offline = True

    archive = Archive(project_root(a.project))
    results = []
    seen = set()
    failed = False
    for raw in a.link or [None]:
        start = time.monotonic()
        try:
            key, aliases = identify(raw, a, archive)
            identity = video_id(key)
            if identity in seen:
                continue
            seen.add(identity)
            data = process(archive, key, aliases, a)
            data["elapsedSeconds"] = round(time.monotonic() - start, 4)
            if a.agent:
                if data.get("warning"):
                    log("警告：" + data["warning"])
                print(data["md"], flush=True)
        except (Failure, OSError, ValueError, subprocess.TimeoutExpired) as exc:
            if not batch:
                raise
            failed = True
            data = {"source": raw, "error": str(exc)}
            log(f"{raw} 处理失败。{exc}")
        results.append(data)
    if not a.agent:
        print(json.dumps(results if batch else results[0], ensure_ascii=False, indent=2))
    if failed:
        raise SystemExit(1)


def interrupted(_signum, _frame):
    raise KeyboardInterrupt


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    signal.signal(signal.SIGTERM, interrupted)
    try:
        main()
    except KeyboardInterrupt:
        log("任务已停止。")
        sys.exit(130)
    except subprocess.TimeoutExpired as exc:
        log(f"处理超时（{exc.timeout} 秒）。")
        sys.exit(1)
    except (Failure, OSError, ValueError) as exc:
        log(str(exc))
        sys.exit(1)
