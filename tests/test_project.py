"""The archive itself is sufficient for lookup and partial repairs."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "video-transcript/scripts"
sys.path.insert(0, str(SCRIPTS))
from pipeline import Acquired, Document, Pipeline
from project import project_root
import read_video
from core import Cue, Failure

URL = "https://www.bilibili.com/video/BV1EF1ZztEWh"


def document(audio=None, text="hello"):
    return Document("A/B", "ASR", [Cue(1, 7, 1231, text)], audio=audio,
                    backend="whisper", model="large-v3", device="cpu",
                    metadata=dict(uploader="技术", upload_date="20261228", language="zh"))


def acquired(audio):
    doc = document(audio)
    return Acquired(doc.title, doc.audio, doc, doc.metadata)


def encode(src, dest, key):
    dest.write_bytes(src.read_bytes())


class Project(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "Transcript"
        home = patch("runtime.HOME", self.root.parent / "runtime")
        home.start()
        self.addCleanup(home.stop)
        self.src = Path(tmp.name) / "source.m4a"
        self.src.write_bytes(b"audio")
        self.md = self.root / "Bilibili/技术/2026-12-28 A-B.md"
        self.audio = self.root / "Audio/Bilibili/技术/2026-12-28 A-B.m4a"
        # An accidental network, probe or inference call should fail the test.
        block = patch.object(Pipeline, "run", side_effect=AssertionError("Unexpected external tool"))
        block.start()
        self.addCleanup(block.stop)

    def cli(self, *args, status=0):
        argv = ["read_video.py", "--project", str(self.root), "--link", URL, *args]
        with patch.object(sys, "argv", argv), redirect_stdout(StringIO()) as stdout, redirect_stderr(StringIO()) as err:
            self.assertEqual(read_video.main(), status, err.getvalue())
        return json.loads(stdout.getvalue())

    def existing(self, *, body="[00:00:00.000 --> 00:00:00.990] 人工校对", audio=True):
        self.md.parent.mkdir(parents=True)
        self.md.write_text('---\ntitle: "A/B"\nauthor: "技术"\nplatform: "Bilibili"\n'
                           'url: "https://m.bilibili.com/video/BV1EF1ZztEWh/?p=1&t=31"\n'
                           'published_at: "2026-12-28"\nlanguage: "zh"\ntags: ["自定义"]\n'
                           'source: "ASR"\nbackend: "whisper"\nmodel: "small"\ndevice: "vulkan"\nproofread: true\n---\n\n# A/B\n\n## 逐字稿\n\n'
                           + body + "\n", encoding="utf-8")
        if audio:
            self.audio.parent.mkdir(parents=True)
            self.audio.write_bytes(b"original")

    def test_layout_and_collision(self):
        self.root.mkdir()
        ignore = self.root / ".gitignore"
        ignore.write_text("*.private", encoding="utf-8")
        youtube = "https://www.youtube.com/watch?v=01234567890"
        with patch.object(Pipeline, "fetch_online", return_value=acquired(self.src)) as online, \
             patch.object(Pipeline, "archive", side_effect=encode):
            data = self.cli("--link", URL + "?p=2", "--link", youtube, "--link", URL + "?p=1&t=123")
        self.assertEqual(online.call_count, 3)
        self.assertEqual(len(data), 3)
        self.assertIn("[00:00][t001] hello", self.md.read_text(encoding="utf-8"))
        self.assertEqual(self.audio.read_bytes(), b"audio")
        self.assertEqual(ignore.read_text(encoding="utf-8"), "*.private\n/Audio/\n")
        self.assertNotEqual(data[0]["md"], data[1]["md"])
        self.assertEqual(Path(data[2]["md"]), self.root / "YouTube/技术/2026-12-28 A-B.md")
        for item in data:
            self.assertTrue(Path(item["md"]).is_file())
            self.assertEqual(Path(item["audio"]).read_bytes(), b"audio")

    def test_full_hit_is_read_only_even_with_local_input(self):
        self.existing()
        original = self.md.read_bytes()
        for options in ([], ["--file", str(self.src)], ["--offline", "--model", "1.7b", "--device", "cpu"]):
            result = self.cli(*options)
            self.assertTrue(result["reused"])
            self.assertEqual(result["source"], URL)
            self.assertEqual((result["backend"], result["model"], result["device"]),
                             ("whisper", "small", "vulkan"))
            self.assertEqual(result["audio"], str(self.audio))
        self.assertEqual(self.md.read_bytes(), original)
        self.assertFalse((self.root / ".gitignore").exists())

    def test_renamed_section_and_bilibili_av_alias(self):
        self.existing()
        edited = self.md.read_text(encoding="utf-8").replace("## 逐字稿", "## 校对版")
        self.md.write_text(edited, encoding="utf-8")
        av = "https://www.bilibili.com/video/av117863398510543"
        (self.root.parent / "av117863398510543_P2.txt").write_text("第二部分", encoding="utf-8")
        batch = self.cli("--link", av + "?p=1", "--link", av + "?p=2", "--link", URL + "?p=2",
                         "--offline", "--folder", str(self.root.parent))
        self.assertEqual(len(batch), 2)
        self.assertTrue(batch[0]["reused"])
        self.assertEqual(batch[1]["source"], av + "?p=2")
        self.assertEqual(self.md.read_text(encoding="utf-8"), edited)

    def test_explicit_subtitle_repairs_text_without_inference(self):
        self.existing(body="")
        sub = self.root.parent / "custom.txt"
        sub.write_text("人工字幕", encoding="utf-8")
        data = self.cli("--file", str(sub))
        self.assertEqual(data["md"], str(self.md))
        self.assertIn("人工字幕", self.md.read_text(encoding="utf-8"))
        self.assertEqual(self.audio.read_bytes(), b"original")

    def test_mirrored_audio_is_not_imported_again_as_local(self):
        self.existing()
        argv = ["read_video.py", "--project", str(self.root), "--file", str(self.audio)]
        with patch.object(sys, "argv", argv), redirect_stdout(StringIO()) as stdout:
            self.assertEqual(read_video.main(), 0)
        data = json.loads(stdout.getvalue())
        self.assertTrue(data["reused"])
        self.assertEqual(data["md"], str(self.md))
        self.assertFalse((self.root / "Local").exists())

    def test_no_network_on_text_hit_and_explicit_audio_repair_leaves_edits_intact(self):
        self.existing(audio=False)
        original = self.md.read_bytes()
        with patch.object(Pipeline, "archive", side_effect=encode) as archive:
            self.assertNotIn("audio", self.cli())
            data = self.cli("--file", str(self.src))
            self.assertEqual(archive.call_args.args[-1], URL)
            self.assertEqual(self.cli()["audio"], data["audio"])
            archive.assert_called_once()
        self.assertTrue(data["reused"])
        self.assertEqual(self.md.read_bytes(), original)
        self.assertEqual(self.audio.read_bytes(), b"audio")

    def test_failed_audio_repair_leaves_no_partial_file(self):
        self.existing(audio=False)
        original = self.md.read_bytes()

        def fail(src, out, key):
            out.write_bytes(b"incomplete")
            raise Failure("FFmpeg interrupted")

        with patch.object(Pipeline, "archive", side_effect=fail):
            data = self.cli("--file", str(self.src))
        self.assertIn("FFmpeg interrupted", data["warning"])
        self.assertNotIn("audio", data)
        self.assertEqual(self.md.read_bytes(), original)
        self.assertEqual(list(self.root.rglob("*.m4a")), [])
        self.assertEqual(list(self.root.rglob(".writing-*")), [])

    def test_missing_body_reuses_track_and_original_path(self):
        self.existing(body="")
        with patch.object(Pipeline, "transcribe", return_value=document(self.audio)) as transcribe:
            data = self.cli("--offline")
            transcribe.assert_called_once_with(self.audio, "A/B")
        self.assertFalse(data["reused"])
        self.assertEqual(data["md"], str(self.md))
        self.assertEqual(self.audio.read_bytes(), b"original")
        self.assertIn('tags: ["自定义"]', self.md.read_text(encoding="utf-8"))
        self.assertIn("[00:00][t001] hello", self.md.read_text(encoding="utf-8"))

    def test_force_updates_in_place_only_after_success(self):
        self.existing()
        original = self.md.read_bytes()
        with patch.object(Pipeline, "transcribe", side_effect=Failure("model")):
            self.assertEqual(self.cli("--retranscribe", status=1)["error"], "model")
        self.assertEqual(self.md.read_bytes(), original)
        with patch.object(Pipeline, "transcribe", return_value=document(self.audio, "new")):
            result = self.cli("--retranscribe", "--model", "large-v3")
        self.assertFalse(result["reused"])
        self.assertEqual(list(self.root.rglob("*.md")), [self.md])
        md = self.md.read_text(encoding="utf-8")
        self.assertIn("[00:00][t001] new", md)
        self.assertIn("proofread: false", md)
        self.assertIn('model: "large-v3"', md)
        self.assertEqual(result["device"], "cpu")
        self.assertEqual(result["first_start_ms"], 7)
        self.assertEqual(result["last_end_ms"], 1231)
        self.assertEqual(self.audio.read_bytes(), b"original")

    def test_untagged_orphan_cannot_be_matched_by_title(self):
        self.audio.parent.mkdir(parents=True)
        self.audio.write_bytes(b"unknown")
        with patch.object(Pipeline, "audio_key", return_value=None), \
             patch.object(Pipeline, "fetch_online", return_value=acquired(self.src)), \
             patch.object(Pipeline, "archive", side_effect=encode):
            data = self.cli()
        self.assertNotEqual(data["audio"], str(self.audio))
        self.assertEqual(self.audio.read_bytes(), b"unknown")

    def test_reject_symlinked_archive_paths(self):
        self.existing(audio=False)
        target = self.root.parent / "elsewhere"
        target.mkdir()
        try:
            (self.root / "Audio").symlink_to(target, target_is_directory=True)
        except OSError as exc:
            self.skipTest(str(exc))
        self.assertIn("符号链接", self.cli("--file", str(self.src), status=1)["error"])
        self.assertFalse(list(target.iterdir()))

    def test_default_root_discovery(self):
        fake = self.root.parent / "tool/video-transcript/scripts/project.py"
        home = self.root.parent / "home"
        with patch("project.__file__", str(fake)), patch.object(Path, "home", return_value=home), \
             patch.object(Path, "cwd", return_value=home) as cwd:
            self.assertEqual(project_root(None), home / "Transcript")
            self.root.mkdir()
            self.assertEqual(project_root(None), self.root)
            cwd.return_value = home / "Transcript"
            self.assertEqual(project_root(None), home / "Transcript")
            self.assertEqual(project_root(str(self.root)), self.root)
