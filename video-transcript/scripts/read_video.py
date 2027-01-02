#!/usr/bin/env python3
"""Prepare a transcript, or explicitly maintain a selection of existing entries."""
import argparse
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile

from core import Failure
from jobs import run_jobs, save_document
from pipeline import Pipeline
from project import Archive, identifier, project_root, usable, writing
import runtime
from sources import resolve_short, source, video_id
from subtitles import TYPES, matching


def log(text):
    print(text, file=sys.stderr, flush=True)


def acquire(pipeline, key, entry, args, subtitle):
    file = args.file
    if file and file.suffix.lower().lstrip(".") in TYPES:
        return pipeline.local(file)
    if entry and usable(entry.audio):
        return pipeline.transcribe(entry.audio, entry.fields["title"])
    if file:
        return pipeline.local(file, prefer_subtitles=args.prefer_subtitles)
    if subtitle:
        try:
            return pipeline.local(subtitle)
        except Failure:
            if args.offline:
                raise
    if args.offline:
        raise Failure("离线模式下未找到匹配文稿、字幕或归档音频。未联网。")
    return pipeline.online(key, prefer_subtitles=args.prefer_subtitles)


def process(archive, key, aliases, args, pipeline):
    media = args.file if args.file and args.file.suffix.lower().lstrip(".") not in TYPES else None
    entry = archive.find(key)
    if entry and entry.body and (usable(entry.audio) or not media):
        return entry.result(reused=True)

    subtitle = matching(key, args.folder) if not args.file and args.folder else None
    if args.offline and not args.file and not subtitle:
        prior = entry or archive.orphan(key, pipeline)
        if not prior or not usable(prior.audio):
            raise Failure("离线模式下未找到匹配文稿、字幕或归档音频。未联网。")
    with writing(archive.root):
        # Another writer may have completed the same video while we waited.
        entry = archive.find(key, refresh=True)
        if entry and entry.body:
            data = entry.result(reused=True)
            if media and "audio" not in data:
                try:
                    entry.save_audio(pipeline, media)
                    data["audio"] = str(entry.audio)
                except (Failure, OSError, subprocess.SubprocessError) as exc:
                    data["warning"] = (data.get("warning", "") + " 补齐音轨失败。" + str(exc)).strip()
            return data
        entry = entry or archive.orphan(key, pipeline, args.file)
        doc = acquire(pipeline, key, entry, args, subtitle)
        entry = entry or archive.new(key, doc)
        if doc.audio:
            entry.save_audio(pipeline, doc.audio)
        return save_document(entry, doc, aliases)


def identify(raw, args, archive, pipeline):
    if raw is None:
        return archive.local_source(args.file, pipeline), []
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


def prepare(archive, args, spec):
    seen = set()
    for raw in args.link or [None]:
        try:
            with tempfile.TemporaryDirectory(prefix="video-transcript-") as tmp:
                pipeline = Pipeline(Path(tmp), spec, args.lang, log)
                key, aliases = identify(raw, args, archive, pipeline)
                identity = video_id(key)
                if identity in seen:
                    continue
                seen.add(identity)
                yield process(archive, key, aliases, args, pipeline)
        except (Failure, OSError, ValueError, subprocess.SubprocessError) as exc:
            yield dict(source=raw or str(args.file), error=str(exc))


def parse_args():
    parser = argparse.ArgumentParser(description="视频逐字稿与归档维护", allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="检查依赖和设备")
    mode.add_argument("--set-default", action="store_true", help="保存已部署的默认模型与设备")
    mode.add_argument("--retranscribe", action="store_true", help="仅用归档音频重新听写，成功后覆盖原文稿")
    mode.add_argument("--update-published", action="store_true", help="仅联网补齐发布时间")
    parser.add_argument("--resume", action="store_true", help="继续同一归档维护任务")
    parser.add_argument("--project", default=os.environ.get("VIDEO_TRANSCRIPT_PROJECT"))
    runtime.add_options(parser)
    parser.add_argument("--lang", choices=("auto", "zh", "en", "ja", "ko"), default="auto")
    parser.add_argument("--link", action="append", default=[], help="视频链接，可重复传入")
    parser.add_argument("--batch", type=Path, help="UTF-8 清单，每行一条链接")
    parser.add_argument("--file", type=Path, help="导入本地音视频或字幕，可关联一条链接")
    parser.add_argument("--folder", type=Path, help="查找本地字幕的目录")
    parser.add_argument("--prefer-subtitles", action="store_true", help="新任务优先使用平台或同名字幕")
    parser.add_argument("--offline", action="store_true", help="禁止联网")
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--author", help="精确匹配作者")
    scope.add_argument("--all", action="store_true", help="选择全部归档")
    a = parser.parse_args()
    maintenance = a.retranscribe or a.update_published
    group = a.all or a.author is not None
    if a.author is not None and not a.author.strip():
        parser.error("--author 不能为空")
    if (group or a.resume) and not maintenance:
        parser.error("--author、--all、--resume 仅用于 --retranscribe 或 --update-published")
    if group and (a.link or a.batch or a.file):
        parser.error("按作者或全部处理时不能另选视频")
    if maintenance and (a.folder or a.prefer_subtitles):
        parser.error("归档维护不读取外部字幕")
    if a.update_published and a.offline:
        parser.error("--update-published 需要联网")
    if a.check or a.set_default:
        if a.link or a.batch or a.file:
            parser.error("检查或设置默认模型时不能指定输入")
        if a.set_default and not (a.backend or a.model or a.device):
            parser.error("--set-default 需要指定后端、模型或设备")
        return a
    if a.file and (maintenance or a.batch or len(a.link) > 1):
        parser.error("--file 只用于导入单个文件。维护任务请用 --link 指定视频标识。")
    if a.batch:
        lines = a.batch.expanduser().read_text(encoding="utf-8-sig").splitlines()
        a.link.extend(line.strip() for line in lines if line.strip() and not line.lstrip().startswith("#"))
    if not (a.file or a.link or group):
        parser.error("未指定输入或归档范围")
    if a.folder:
        a.folder = a.folder.expanduser().absolute()
    elif a.prefer_subtitles or a.offline:
        a.folder = Path.cwd()
    if a.file:
        a.file = Path(os.path.abspath(a.file.expanduser()))
        if not a.file.is_file():
            raise Failure("找不到本地文件。")
        a.offline = True
    return a


def main():
    args = parse_args()
    spec = runtime.resolve(args.backend, args.model, args.device)
    if args.check or args.set_default:
        status = runtime.check(spec)
        if args.set_default and status["ready"]:
            runtime.set_default(spec)
            status["default"] = True
        print(json.dumps(status, ensure_ascii=False, indent=2))
        return 0 if status["ready"] else 1

    archive = Archive(project_root(args.project))
    batch = args.batch or len(args.link) > 1 or args.author or args.all
    if args.retranscribe or args.update_published:
        items = run_jobs(archive, args, spec, log)
    else:
        items = prepare(archive, args, spec)
    results = []
    for data in items:
        if "error" in data:
            log(f"{data['source']} 处理失败。{data['error']}")
        results.append(data)
    print(json.dumps(results if batch else results[0], ensure_ascii=False, indent=2))
    return int(any("error" in item for item in results))


def interrupted(_signum, _frame):
    raise KeyboardInterrupt


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    signal.signal(signal.SIGTERM, interrupted)
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        log("任务已停止。")
        sys.exit(130)
    except (Failure, OSError, ValueError, subprocess.SubprocessError) as exc:
        log(str(exc))
        sys.exit(1)
