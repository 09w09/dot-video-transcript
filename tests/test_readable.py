"""Human-readable archives retain every exact timestamp and original phrase."""
from io import StringIO
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'video-transcript/scripts'))
from core import Cue
from pipeline import Document
from project import Archive, header
import migrate


class Readable(unittest.TestCase):
    def test_render_and_reuse(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            url = 'https://www.bilibili.com/video/BV1EF1ZztEWh?p=2'
            doc = Document('示例', 'ASR', [Cue(1,1120,3520,'原句一'),
                Cue(2,4001,None,'原句二'), Cue(3,3600123,3600578,'原句三'),
                Cue(4,None,None,'无时间')])
            archive = Archive(root)
            entry = archive.new(url, doc)
            entry.save_text(doc)
            text = entry.md.read_text(encoding='utf-8')
            self.assertIn('[00:01][t001] 原句一',text)
            self.assertIn('[00:04][t002] 原句二',text)
            self.assertIn('[01:00:00][t003] 原句三',text)
            self.assertIn('[第 4 段] 无时间',text)
            self.assertIn(f'[t001]: {url}&t=1.120 "00:00:01.120 → 00:00:03.520"',text)
            self.assertIn(f'[t002]: {url}&t=4.001 "00:00:04.001"',text)
            self.assertIn('"01:00:00.123 → 01:00:00.578"',text)
            self.assertEqual(entry.result(False)['segments'],4)
            self.assertEqual(archive.find(url).result(True)['segments'],4)
            self.assertIsNone(migrate.convert(text))

    def test_existing_precision_and_metadata_unchanged(self):
        url='https://www.youtube.com/watch?v=01234567890'
        original='---\nurl: "'+url+'"\npublished_at: "2026-01-01"\nproofread: true\n---\n\n# Title\n\n## 逐字稿\n\n[00:00:01.120 --> 00:00:03.520] 文本 A\n\n[00:00:01.999] 文本 B\n'
        converted=migrate.convert(original)
        self.assertIsNotNone(converted)
        self.assertIn('[00:01][t001] 文本 A\n\n[00:01][t002] 文本 B',converted)
        self.assertIn(f'[t001]: {url}&t=1s "00:00:01.120 → 00:00:03.520"',converted)
        self.assertIn(f'[t002]: {url}&t=1s "00:00:01.999"',converted)
        self.assertEqual(header(StringIO(original)), header(StringIO(converted)))
        self.assertIsNone(migrate.convert(converted))
