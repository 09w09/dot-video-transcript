"""Explicit maintenance of an existing archive, serialized under its write lock."""
from dataclasses import asdict
import hashlib
import json
import subprocess
import tempfile
from pathlib import Path

from core import Failure
from pipeline import Pipeline
from project import identifier, safe_path, staged, usable, writing
from sources import video_id


class Progress:
    """One checkpoint per operation and selection, independent of the Markdown index."""

    def __init__(self, root, request, targets, resume):
        token = hashlib.sha256(json.dumps(request, sort_keys=True).encode()).hexdigest()[:20]
        self.path = safe_path(root, ".video-transcript", token + ".json")
        if resume:
            if not usable(self.path):
                raise Failure("没有匹配的断点。请核对操作、范围、模型、设备与语言。")
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(self.data, dict) or self.data.get("request") != request:
                raise Failure("断点与任务不匹配。")
        else:
            selected = list(dict.fromkeys(targets))
            if not selected:
                raise Failure("未找到符合条件的归档。")
            self.data = dict(request=request, targets=selected, completed=[], failed={})
            self.save()
        self.targets = self.data["targets"]
        self.completed = set(self.data["completed"])

    def record(self, key, error):
        if error is not None:
            self.data["failed"][key] = error
        else:
            self.data["failed"].pop(key, None)
            self.data["completed"].append(key)
            self.completed.add(key)
        self.save()

    def save(self):
        with staged(self.path) as out:
            out.write_text(json.dumps(self.data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def maintain(entry, pipeline, update):
    if not entry:
        raise Failure("归档中没有匹配的文稿。")
    if update:
        key = identifier(entry.fields["url"])
        changed = False
        if not key.startswith("sha256:") and entry.needs_publication():
            changed = entry.update_published(pipeline.metadata(key))
        return dict(entry.result(reused=True), updated=changed)
    if not usable(entry.audio):
        raise Failure(f"缺少归档音频 {entry.audio}")
    doc = pipeline.transcribe(entry.audio, entry.fields["title"])
    return save_document(entry, doc)


def save_document(entry, doc, aliases=()):
    if not doc.cues or any(not c.text.strip() for c in doc.cues):
        raise Failure("转录内容为空。")
    warnings = [doc.warning] if doc.warning else []
    if doc.decoded and any(c.end is not None and c.end > doc.decoded for c in doc.cues):
        warnings.append("模型时间超出解码音轨，已保留原始时间，请回听核对。")
    if doc.duration and doc.decoded and doc.duration - doc.decoded > max(3000, doc.duration // 100):
        warnings.append("解码音轨短于视频，文稿可能不完整。")
    for i in range(3, len(doc.cues)):
        if len({c.text for c in doc.cues[i-3:i+1]}) == 1:
            warnings.append(f"{doc.cues[i-3].label} 附近有连续重复，请回听核实。")
            break
    doc.warning = "；".join(warnings) or None
    entry.save_text(doc, aliases)
    data = entry.result(reused=False)
    if doc.duration is not None:
        data["duration_ms"] = doc.duration
    if doc.decoded is not None:
        data["decoded_ms"] = doc.decoded
    if all(c.timed for c in doc.cues):
        data.update(first_start_ms=min(c.start for c in doc.cues), last_end_ms=max(c.end for c in doc.cues))
    return data


def run_jobs(archive, args, spec, log):
    """Resolve only local identities, never short-link redirects or remote audio."""
    links = [identifier(raw) or raw for raw in args.link]
    scope = dict(all=args.all, author=args.author, links=links)
    request = dict(action="update-published" if args.update_published else "retranscribe", scope=scope)
    if args.retranscribe:
        request.update(asdict(spec), lang=args.lang)
    if not archive.root.is_dir():
        raise Failure("归档目录不存在。")
    with writing(archive.root, jobs=True):
        progress = Progress(archive.root, request, links or archive.keys(args.author), args.resume)
        log(f"进度与失败记录 {progress.path}")
        seen = set()
        for raw in progress.targets:
            key = raw
            try:
                link = identifier(raw)
                if not link:
                    raise Failure("无效的视频标识。")
                key = video_id(link)
                entry = archive.find(link)
                if entry:
                    key = video_id(identifier(entry.fields["url"]))
                    if args.author and entry.fields.get("author") != args.author:
                        raise Failure("归档作者已变化，请重新确认范围。")
                if key in seen:
                    continue
                seen.add(key)
                if key in progress.completed:
                    if not entry:
                        raise Failure("已完成的文稿已移除。")
                    yield dict(entry.result(reused=True), resumed=True)
                    continue
                log(f"[{len(seen)}/{len(progress.targets)}] {key}")
                with tempfile.TemporaryDirectory(prefix="video-transcript-") as tmp:
                    pipeline = Pipeline(Path(tmp), spec, args.lang, log)
                    result = maintain(entry, pipeline, args.update_published)
            except (Failure, ValueError, OSError, subprocess.SubprocessError) as exc:
                result = dict(source=key, error=str(exc))
            progress.record(key, result.get("error"))
            yield result
