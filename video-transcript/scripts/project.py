"""Publish a content-only copy while keeping the CLI cache independent."""
from datetime import datetime, timedelta, timezone
import hashlib
import json
from contextlib import contextmanager
from pathlib import Path
import re
import shutil
from urllib.parse import urlsplit

from subtitles import Failure


def component(value):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '-', value).strip(' .')
    if re.match(r'(?i)^(con|prn|aux|nul|com\d|lpt\d)(\.|$)', name):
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


def directory(root, *parts):
    for part in parts:
        root = root / part
        if root.is_symlink():
            raise Failure(f'归档目录不能是符号链接：{root}')
        root.mkdir(exist_ok=True)
    return root


@contextmanager
def create(path, mode, **kwargs):
    stream = path.open(mode, **kwargs)
    try:
        with stream:
            yield stream
    except BaseException:
        path.unlink(missing_ok=True)
        raise


def publish(root, data):
    link = data.get('source', '')
    platform = {'www.bilibili.com': 'Bilibili', 'www.youtube.com': 'YouTube'}.get(urlsplit(link).hostname)
    if not platform:
        return
    root.mkdir(parents=True, exist_ok=True)
    ignore = root / '.gitignore'
    if ignore.is_symlink():
        raise Failure('.gitignore 不能是符号链接')
    rules = ignore.read_text(encoding='utf-8') if ignore.exists() else ''
    if '/Audio/' not in rules.splitlines():
        with ignore.open('a', encoding='utf-8') as f:
            f.write(('\n' if rules and not rules.endswith('\n') else '') + '/Audio/\n')

    meta = data.get('metadata', {})
    author = meta.get('uploader') or meta.get('channel') or 'Unknown'
    date = published(meta)
    title = data['title']
    base = directory(root, platform)
    folder = base / component(author)
    if folder.is_symlink():
        raise Failure("作者目录不能是符号链接")
    stem = component(f"{date or 'Unknown'} {title}")
    # Reuse the original path even when a legacy cache lacks author/date.
    marker = 'url: ' + json.dumps(link, ensure_ascii=False)
    def matches(path):
        if path.is_symlink() or not path.is_file():
            return False
        with path.open(encoding='utf-8') as f:
            return marker in f.read(4096).split('\n---\n', 1)[0].splitlines()

    md = folder / (stem + '.md')
    if not matches(md):
        prior = next((p for p in folder.parent.glob('*/*.md')
                      if not p.parent.is_symlink() and matches(p)), None)
        if prior:
            md = prior
        elif md.exists() or md.is_symlink():
            md = folder / (stem + '-' + hashlib.sha256(link.encode()).hexdigest()[:12] + '.md')
    if not matches(md):
        directory(base, folder.name)
        fields = dict(title=title, author=author, platform=platform, url=link, date=date,
                      language=meta.get('language') or 'und', tags=[], source=data['method'], proofread=False)
        if data.get('warning'):
            fields['warning'] = data['warning']
        header = ''.join(f'{k}: {json.dumps(v, ensure_ascii=False)}\n' for k,v in fields.items())
        lines = Path(data['txt']).read_text(encoding='utf-8').splitlines()
        with create(md, 'x', encoding='utf-8', newline='\n') as f:
            f.write('---\n' + header + '---\n\n# ' + title + '\n\n## 逐字稿\n\n' + '\n\n'.join(lines) + '\n')
    data['projectMarkdown'] = str(md)
    if data.get('audio'):
        audio = directory(root, 'Audio', platform, md.parent.name) / (md.stem + '.m4a')
        if audio.is_symlink():
            raise Failure('音频不能是符号链接')
        if not audio.exists():
            with Path(data['audio']).open('rb') as src, create(audio, 'xb') as dest:
                shutil.copyfileobj(src, dest)
        data['projectAudio'] = str(audio)
