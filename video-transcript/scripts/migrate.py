#!/usr/bin/env python3
"""One-time, offline conversion to the current archive format. No legacy reader."""
import argparse
from collections import Counter
from io import StringIO
import json
import os
import re
import sys

from core import Failure, timestamp
from project import Archive, SITES, compact_body, front_matter, header, identifier, project_root, staged, writing


def convert(text):
    stream = StringIO(text)
    fields = header(stream)
    key = identifier(fields.get("url"))
    if not key:
        return None
    if "date" not in fields:
        prefix = text[:stream.tell()]
        body = stream.read()
        updated = compact_body(body, key)
        return prefix + updated if updated != body else None
    if "published_at" in fields:
        raise Failure("同时存在 date 和 published_at，无法确定应保留的值。")
    fields["published_at"] = fields.pop("date")
    device = fields.pop("whisper_backend", None)
    if "whisper_threads" in fields:
        fields["threads"] = fields.pop("whisper_threads")
    whisper = device or "whisper" in str(fields.get("source")).lower()
    fields.setdefault("backend", "whisper" if whisper else None)
    fields.setdefault("model", None)
    fields.setdefault("device", device)

    def expand(match):
        parts = list(map(int, match[1].split(":")))
        seconds = sum(value * 60**i for i, value in enumerate(reversed(parts)))
        return f"[{timestamp(seconds * 1000)}]"

    body = re.sub(r"(?m)^\[((?:\d+:)?\d{2}:[0-5]\d)\](?=[ \t])", expand, stream.read())
    return front_matter(fields) + compact_body(body, key)


def migrate(root, dry_run):
    archive = Archive(root)
    stats = Counter()
    for site in SITES:
        for _, md, _ in archive.records(site):
            try:
                raw = md.read_bytes()
                text = raw.decode("utf-8-sig").replace("\r\n", "\n")
                output = convert(text)
                if output is None:
                    stats["skipped"] += 1
                    continue
                if not dry_run:
                    with staged(md) as out:
                        out.write_text(output, encoding="utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "utf-8",
                                       newline="\r\n" if b"\r\n" in raw else "\n")
                stats["planned" if dry_run else "converted"] += 1
            except (Failure, ValueError, OSError) as exc:
                stats["failed"] += 1
                print(md, exc, file=sys.stderr)
    print(json.dumps(stats))
    return int(bool(stats["failed"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", default=os.environ.get("VIDEO_TRANSCRIPT_PROJECT"))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    root = project_root(args.project)
    if not root.is_dir() or root.is_symlink():
        parser.error(f"归档目录无效 {root}")
    if args.dry_run:
        return migrate(root, True)
    with writing(root):
        return migrate(root, False)


if __name__ == "__main__":
    sys.exit(main())
