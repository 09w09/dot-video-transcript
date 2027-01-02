"""Controlled downloads, local media routing, and source-level caption precision."""
from concurrent.futures import ThreadPoolExecutor
from email.message import Message
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

SCRIPTS = Path(__file__).resolve().parents[1] / "video-transcript/scripts"
sys.path.insert(0, str(SCRIPTS))
from asr import Recognition
from core import Cue, Failure
from pipeline import Pipeline, select_track
from runtime import Spec
from sources import resolve_short
from subtitles import read

URL = "https://www.bilibili.com/video/BV1aBC23De45?p=2"


class Routing(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.pipeline = Pipeline(self.root, Spec("qwen3-asr", "0.6b"), lang="zh")
        self.audio = self.root / "clip.m4a"
        self.out = self.root / "out"

    def test_multiline_error_retains_download_details_and_redacts_urls(self):
        message = "ERROR: \n[download] Got error: 1024 bytes read, 2584951 more expected.\nhttps://example.com/?token=private"
        code = "import sys; sys.stderr.write(" + repr(message) + "); sys.exit(1)"
        with patch("pipeline.tool", return_value=sys.executable), self.assertRaises(Failure) as caught:
            self.pipeline.run("fixture", ["-c", code])
        error = str(caught.exception)
        self.assertIn("ERROR:", error)
        self.assertIn("1024 bytes read, 2584951 more expected", error)
        self.assertIn("[链接]", error)
        self.assertNotIn("token=private", error)

    def test_cancel_inflight_fetch_process(self):
        marker = self.root / "started"
        code = "from pathlib import Path; import time; Path('started').touch(); time.sleep(30)"
        with patch("pipeline.tool", return_value=sys.executable), ThreadPoolExecutor(1) as executor:
            task = executor.submit(self.pipeline.run, "fixture", ["-c", code])
            deadline = time.monotonic() + 3
            while not marker.exists() and time.monotonic() < deadline:
                time.sleep(.01)
            self.assertTrue(marker.exists())
            self.pipeline.cancel.set()
            with self.assertRaisesRegex(Failure, "任务已停止"):
                task.result(timeout=3)

    def test_audio_only_download_skips_inference_and_subtitles(self):
        self.audio.write_bytes(b"fixture")
        with patch.object(self.pipeline, "run") as run:
            self.assertEqual(self.pipeline.download_audio(URL), self.audio)
        run.assert_called_once()
        name, args = run.call_args.args
        self.assertEqual(name, "yt-dlp")
        self.assertEqual(run.call_args.kwargs["timeout"], 600)
        self.assertEqual(args[-2:], ["--", URL])
        for option, value in (("--retries", "4"), ("--fragment-retries", "4"), ("--max-filesize", "512M")):
            self.assertEqual(args[args.index(option) + 1], value)
        for flag in ("--ignore-config", "--no-cookies", "--no-cookies-from-browser", "--no-cache-dir",
                     "--no-playlist", "--abort-on-unavailable-fragments", "http:exp=1:8", "fragment:exp=1:8"):
            self.assertIn(flag, args)
        for flag in ("--simulate", "--write-subs", "--write-auto-subs", "--print"):
            self.assertNotIn(flag, args)

    def test_publication_lookup_never_requests_subtitles_or_audio(self):
        meta = {"timestamp": 1762000010, "upload_date": "20251101"}
        self.out.write_text(json.dumps(meta))
        with patch.object(self.pipeline, "run", return_value=self.out) as run:
            self.assertEqual(self.pipeline.metadata(URL), meta)
        run.assert_called_once()
        name, args = run.call_args.args
        self.assertEqual(name, "yt-dlp")
        self.assertIn("--simulate", args)
        for flag in ("--write-subs", "--write-auto-subs", "--format"):
            self.assertNotIn(flag, args)
        template = args[args.index("--print") + 1]
        for field in ("timestamp", "release_timestamp", "upload_date", "release_date"):
            self.assertIn(field, template)

    def test_track(self):
        meta = {"subtitles": {"danmaku": [{"ext": "xml"}], "zh": [{"ext": "srt"}]},
                "automatic_captions": {"en-orig": [{"ext": "vtt"}], "zh": [{"ext": "vtt"}]}}
        self.assertEqual(select_track(meta, "auto"), ("en-orig", True))
        self.assertEqual(select_track(meta, "zh"), ("zh", False))
        self.assertIsNone(select_track(meta, "ko"))

    def test_platform_captions_bypass_asr_and_keep_publication(self):
        meta = {"title": "video", "release_timestamp": 1762000010, "duration": 1.999,
                "subtitles": {"zh": [{"ext": "srt"}]}}
        self.out.write_text(json.dumps(meta))
        (self.root / "clip.zh.srt").write_text("00:00:00,001 --> 00:00:01,023\n原文", encoding="utf-8")
        self.audio.write_bytes(b"fixture")
        with patch.object(self.pipeline, "run", return_value=self.out) as run, \
             patch("pipeline.asr.transcribe", side_effect=AssertionError):
            doc = self.pipeline.finish(self.pipeline.fetch_online(URL, prefer_subtitles=True))
        self.assertEqual(run.call_count, 3)
        self.assertIn("--simulate", run.call_args_list[0].args[1])
        self.assertIn("--skip-download", run.call_args_list[1].args[1])
        self.assertIn("--format", run.call_args_list[2].args[1])
        self.assertEqual(doc.cues, [Cue(1, 1, 1023, "原文")])
        self.assertEqual(doc.duration, 1999)
        self.assertEqual(doc.metadata["release_timestamp"], 1762000010)
        self.assertEqual(doc.audio, self.audio)
        self.assertIsNone(doc.model)

    def test_inference_uses_normalized_audio_and_returns_actual_device(self):
        self.audio.write_bytes(b"fixture")
        self.out.write_text("out_time_us=0\nout_time_us=3024500\n")
        result = Recognition([Cue(1, 33, 1056, "a")], "qwen3-asr", "0.6b", "cpu", "fallback")
        meta = {"title": "video", "duration": 3.1, "upload_date": "20251101"}
        with patch.object(self.pipeline, "metadata", return_value=meta), \
             patch.object(self.pipeline, "download_audio", return_value=self.audio), \
             patch.object(self.pipeline, "run", return_value=self.out) as run, \
             patch("pipeline.asr.transcribe", return_value=result) as infer:
            doc = self.pipeline.finish(self.pipeline.fetch_online(URL))
        run.assert_called_once()
        name, args = run.call_args.args
        self.assertEqual(name, "ffmpeg")
        for option, value in (("-map", "0:a:0"), ("-ac", "1"), ("-ar", "16000"),
                              ("-c:a", "pcm_s16le"), ("-protocol_whitelist", "file"), ("-i", self.audio)):
            self.assertEqual(args[args.index(option) + 1], value)
        self.assertEqual(args[-1].suffix, ".wav")
        infer.assert_called_once_with(args[-1], self.pipeline.spec, "zh")
        self.assertEqual((doc.backend, doc.model, doc.device), ("qwen3-asr", "0.6b", "cpu"))
        self.assertEqual((doc.duration, doc.decoded), (3100, 3025))
        self.assertEqual(doc.cues, result.cues)
        self.assertEqual(doc.warning, "fallback")

    def test_new_link_uses_asr_even_if_platform_subtitles_exist(self):
        meta = {"title": "video", "subtitles": {"zh": [{"ext": "srt"}]}}
        self.out.write_text(json.dumps(meta))
        self.audio.write_bytes(b"audio")
        with patch.object(self.pipeline, "run", return_value=self.out) as run, \
             patch.object(self.pipeline, "transcribe") as transcribe:
            acquired = self.pipeline.fetch_online(URL)
            transcribe.assert_not_called()
            self.pipeline.finish(acquired)
        transcribe.assert_called_once_with(self.audio, "video")
        self.assertEqual(run.call_count, 2)
        self.assertNotIn("--write-subs", run.call_args_list[0].args[1])

    def test_local_companion_needs_no_model(self):
        self.audio.write_bytes(b"fixture")
        self.audio.with_suffix(".srt").write_text("00:01.101 --> 00:02.207\ntext")
        with patch.object(self.pipeline, "run", side_effect=AssertionError):
            doc = self.pipeline.finish(self.pipeline.fetch_local(self.audio, prefer_subtitles=True))
        self.assertEqual(doc.cues, [Cue(1, 1101, 2207, "text")])
        self.assertEqual(doc.audio, self.audio)
        self.assertIsNone(doc.model)

    def test_douyin_redirect_rejects_foreign(self):
        url = "https://v.douyin.com/test/"
        for target, expected in [
            ("https://www.iesdouyin.com/share/video/7722064203745479972", "https://www.douyin.com/video/7722064203745479972"),
            ("https://evil.example/video/7722064203745479972", None),
        ]:
            headers = Message()
            headers["Location"] = target
            with patch("sources.build_opener") as opener:
                opener.return_value.open.side_effect = HTTPError(url, 302, "redirect", headers, None)
                if expected:
                    self.assertEqual(resolve_short(url), expected)
                else:
                    with self.assertRaises(Failure):
                        resolve_short(url)


class Captions(unittest.TestCase):
    def parse(self, suffix, data):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / ("captions." + suffix)
            path.write_bytes(data if isinstance(data, bytes) else data.encode())
            return read(path)

    def test_timestamp_units_are_preserved(self):
        cues = self.parse("json", '''{"body":[
            {"content":"x","from":1.005,"to":1.009},
            {"text":"y","offsets":{"from":1009,"to":1010}},
            {"text":"z","timestamps":{"from":"01:02:03,4","to":"01:02:03.405"}}
        ]}''')
        self.assertEqual(cues, [Cue(1, 1005, 1009, "x"), Cue(2, 1009, 1010, "y"), Cue(3, 3723400, 3723405, "z")])
        for cue in cues:
            self.assertIs(type(cue.start), int)
            self.assertIs(type(cue.end), int)
        self.assertEqual(cues[2].label, "01:02:03.400 --> 01:02:03.405")

    def test_missing_times_are_never_invented(self):
        text = "Transcript\n00:01.111 First\n00:01.111 Second\n00:05 Third"
        self.assertEqual(self.parse("txt", text), [
            Cue(1, 1111, None, "First"), Cue(2, 1111, None, "Second"), Cue(3, 5000, None, "Third")])
        self.assertEqual(self.parse("txt", "plain"), [Cue(1, None, None, "plain")])
        self.assertEqual(self.parse("json", '[{"text":"x","start":3.4}]'), [Cue(1, 3400, None, "x")])

    def test_invalid_data_not_silently_accepted(self):
        for data in (b'[{"text":"A\xffB"}]', '[{"text":"x","start":NaN}]',
                     '[{"text":"x","offsets":{"from":5,"to":4}}]'):
            with self.assertRaises(Failure):
                self.parse("json", data)
        with self.assertRaises(Failure):
            self.parse("srt", "00:62:01,001 --> 01:00:01,003\ntext")
