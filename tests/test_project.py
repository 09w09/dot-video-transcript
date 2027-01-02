import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'video-transcript/scripts'))
from project import publish


class Project(unittest.TestCase):
    def test_layout_cache_and_duplicates(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)/'Transcript'
            txt = Path(tmp)/'test.txt'
            txt.write_text('[00:00] hello', encoding='utf-8')
            audio = Path(tmp)/'test.m4a'
            audio.write_bytes(b'fixture')
            data = dict(source='https://www.bilibili.com/video/BV1EF1ZztEWh',
                        title='A/B', metadata=dict(uploader='技术', upload_date='20261228'),
                        method='Whisper', txt=str(txt), audio=str(audio))
            publish(root, data)
            md = root/'Bilibili/技术/2026-12-28 A-B.md'
            self.assertIn('[00:00] hello', md.read_text(encoding='utf-8'))
            self.assertEqual((root/'Audio/Bilibili/技术/2026-12-28 A-B.m4a').read_bytes(), b'fixture')
            self.assertEqual((root/'.gitignore').read_text(), '/Audio/\n')
            md.write_text(md.read_text(encoding='utf-8')+'edited', encoding='utf-8')
            publish(root, dict(data, metadata={}))
            self.assertTrue(md.read_text(encoding='utf-8').endswith('edited'))
            self.assertFalse((root/'Bilibili/Unknown').exists())
            publish(root, dict(data, source=data['source']+'?p=2'))
            self.assertEqual(len(list(root.rglob('*.md'))), 2)
            publish(root, dict(data, source='https://www.youtube.com/watch?v=01234567890'))
            self.assertTrue((root/'YouTube/技术/2026-12-28 A-B.md').exists())
