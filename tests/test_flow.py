"""The real archive CLI overlaps one acquisition with one recognition."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
from threading import Event, Lock
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'video-transcript/scripts'))
from core import Cue, Failure
from pipeline import Document, Pipeline
import read_video

URLS = ['https://www.bilibili.com/video/BV1aBC23De45?p=2',
        'https://www.bilibili.com/video/BV1aBC23De45?p=3',
        'https://www.youtube.com/watch?v=01234567890']


class Flow(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name).resolve() / 'Transcript'
        self.downloaded = [Event() for _ in URLS]
        self.active = 0
        self.max_active = 0
        self.lock = Lock()
        self.order = []

    def run_cli(self, *urls, status=0):
        argv = ['read_video.py', '--project', str(self.project)]
        for url in urls:
            argv += ['--link', url]
        with patch.object(sys, 'argv', argv), redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
            self.assertEqual(read_video.main(), status, err.getvalue())
            return json.loads(out.getvalue())

    def test_prefetch_bounded_and_results_ordered(self):
        owner = self
        def metadata(pipeline, url, **kwargs):
            return {'title': str(URLS.index(url)), 'uploader': 'fixture'}
        def download(pipeline, url):
            index = URLS.index(url)
            path = pipeline.temp / 'clip.m4a'
            path.write_bytes(str(index).encode())
            owner.downloaded[index].set()
            return path
        def recognize(pipeline, path, title):
            index = int(title)
            with owner.lock:
                owner.active += 1
                owner.max_active = max(owner.max_active, owner.active)
            try:
                if index == 0:
                    owner.assertTrue(owner.downloaded[1].wait(2), 'next audio must download while first ASR runs')
                    owner.assertFalse(owner.downloaded[2].is_set(), 'only one item may be prefetched')
                owner.assertEqual(path.read_bytes(), str(index).encode())
                owner.order.append(index)
                return Document(title, 'ASR', [Cue(1, 100, 400, 'text')], audio=path)
            finally:
                with owner.lock:
                    owner.active -= 1
        def archive(pipeline, source, dest, key):
            dest.write_bytes(source.read_bytes())
        with patch.object(Pipeline, 'metadata', metadata), patch.object(Pipeline, 'download_audio', download), \
             patch.object(Pipeline, 'transcribe', recognize), patch.object(Pipeline, 'archive', archive):
            results = self.run_cli(*URLS)
            cached = self.run_cli(*URLS)
        self.assertEqual(self.order, [0, 1, 2])
        self.assertEqual(self.max_active, 1)
        self.assertEqual([r['source'] for r in results], URLS)
        self.assertTrue(all(r['reused'] for r in cached))
        self.assertEqual([Path(r['audio']).read_bytes() for r in results], [b'0', b'1', b'2'])

    def test_fetch_failure_does_not_block_later_videos(self):
        def metadata(pipeline, url, **kwargs):
            if url == URLS[1]:
                raise Failure('network unavailable')
            return {'title': str(URLS.index(url)), 'uploader': 'fixture'}
        def download(pipeline, url):
            path = pipeline.temp / 'clip.m4a'
            path.write_bytes(b'clip')
            return path
        def recognize(pipeline, path, title):
            return Document(title, 'ASR', [Cue(1, 100, 400, 'text')], audio=path)
        def archive(pipeline, source, dest, key):
            dest.write_bytes(source.read_bytes())
        with patch.object(Pipeline, 'metadata', metadata), patch.object(Pipeline, 'download_audio', download), \
             patch.object(Pipeline, 'transcribe', recognize), patch.object(Pipeline, 'archive', archive):
            results = self.run_cli(*URLS, status=1)
        self.assertEqual([r['source'] for r in results], URLS)
        self.assertIn('network unavailable', results[1]['error'])
        self.assertTrue(Path(results[2]['md']).is_file())

    def test_consumer_interrupt_cancels_and_cleans_prefetch(self):
        owner = self
        started = Event()
        stopped = Event()
        temporary = []
        def metadata(pipeline, url, **kwargs):
            return {'title': str(URLS.index(url)), 'uploader': 'fixture'}
        def download(pipeline, url):
            temporary.append(pipeline.temp)
            path = pipeline.temp / 'clip.m4a'
            path.write_bytes(b'clip')
            if url == URLS[1]:
                started.set()
                owner.assertTrue(pipeline.cancel.wait(4), 'interruption must cancel producer')
                stopped.set()
                raise Failure('cancelled')
            return path
        def recognize(pipeline, path, title):
            owner.assertTrue(started.wait(2))
            raise KeyboardInterrupt
        with patch.object(Pipeline, 'metadata', metadata), patch.object(Pipeline, 'download_audio', download), \
             patch.object(Pipeline, 'transcribe', recognize), self.assertRaises(KeyboardInterrupt):
            self.run_cli(*URLS)
        self.assertTrue(stopped.is_set())
        self.assertEqual(len(temporary), 2)
        self.assertTrue(all(not directory.exists() for directory in temporary))
        self.assertFalse(list(self.project.rglob('*.md')))

    def test_inference_failure_leaves_remaining_items_runnable(self):
        def metadata(pipeline, url, **kwargs):
            return {'title': str(URLS.index(url)), 'uploader': 'fixture'}
        def download(pipeline, url):
            path = pipeline.temp / 'clip.m4a'
            path.write_bytes(b'clip')
            return path
        def recognize(pipeline, path, title):
            if title == '1':
                raise Failure('ASR failed')
            return Document(title, 'ASR', [Cue(1, 100, 400, 'text')], audio=path)
        def archive(pipeline, source, dest, key):
            dest.write_bytes(source.read_bytes())
        with patch.object(Pipeline, 'metadata', metadata), patch.object(Pipeline, 'download_audio', download), \
             patch.object(Pipeline, 'transcribe', recognize), patch.object(Pipeline, 'archive', archive):
            results = self.run_cli(*URLS, status=1)
        self.assertEqual([r['source'] for r in results], URLS)
        self.assertIn('ASR failed', results[1]['error'])
        self.assertEqual(len(list(self.project.rglob('*.md'))), 2)
        self.assertEqual(len(list(self.project.rglob('*.m4a'))), 2)
