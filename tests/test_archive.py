"""Archive routing without requiring FFmpeg or ffprobe."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "video-transcript/scripts"))
from core import Failure
from pipeline import Pipeline
from runtime import Spec


class Archive(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.pipeline = Pipeline(self.root, Spec("whisper", "small"))

    def test_optional_audio_key(self):
        audio = self.root / "sample.m4a"
        out = self.root / "ffprobe.out"
        key = "sha256:" + "a" * 64
        out.write_text(key + "\n", encoding="utf-8")
        with patch.object(self.pipeline, "run", return_value=out) as run:
            self.assertEqual(self.pipeline.audio_key(audio), key)
            name, args = run.call_args.args
            self.assertEqual(name, "ffprobe")
            self.assertEqual(args[args.index("-protocol_whitelist") + 1], "file")
            self.assertEqual(args[args.index("-i") + 1], audio)
            self.assertIn("format_tags=comment", args)
            out.write_bytes(b"")
            self.assertIsNone(self.pipeline.audio_key(audio))
            run.side_effect = Failure("missing ffprobe")
            self.assertIsNone(self.pipeline.audio_key(audio))

    def test_existing_audio_is_never_overwritten(self):
        audio = self.root / "original.m4a"
        audio.write_bytes(b"original")
        with patch.object(self.pipeline, "run", side_effect=AssertionError), self.assertRaises(Failure):
            self.pipeline.archive(self.root / "new.mp4", audio, "id")
        self.assertEqual(audio.read_bytes(), b"original")

    def test_first_audio_stream_and_fallbacks(self):
        key = "https://www.bilibili.com/video/BV1aBC23De45?p=2"
        cases = [
            (".m4a", None, ["copy"]),
            (".MP4", b"aac\r\n", ["probe", "copy"]),
            (".mkv", b"opus\n", ["probe", "aac"]),
            (".mov", None, ["probe", "aac"]),
            (".mp4", b"aac\n", ["probe", "copy", "aac"]),
        ]
        for ext, codec, expected in cases:
            with self.subTest(ext=ext, expected=expected):
                src = self.root / ("source" + ext)
                dest = self.root / "audio.m4a"
                calls = []

                def run(name, args, timeout=None):
                    self.assertEqual(args[args.index("-protocol_whitelist") + 1], "file")
                    self.assertEqual(args[args.index("-i") + 1], src)
                    if name == "ffprobe":
                        self.assertEqual(args[args.index("-select_streams") + 1], "a:0")
                        calls.append("probe")
                        if codec is None:
                            raise Failure("missing ffprobe")
                        probe = self.root / "probe"
                        probe.write_bytes(codec)
                        return probe
                    self.assertEqual(name, "ffmpeg")
                    self.assertEqual(args[args.index("-map") + 1], "0:a:0")
                    self.assertEqual(args[args.index("-metadata") + 1], "comment=" + key)
                    self.assertFalse(dest.exists())
                    calls.append(args[args.index("-c:a") + 1])
                    if calls[-1] == "copy" and expected[-1] == "aac":
                        dest.write_bytes(b"partial")
                        raise Failure("remux failed")

                with patch.object(self.pipeline, "run", side_effect=run):
                    self.pipeline.archive(src, dest, key)
                self.assertEqual(calls, expected)
