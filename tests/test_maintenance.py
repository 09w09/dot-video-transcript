"""Archive operations cannot download media, mislabel hits or overwrite on failure."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "video-transcript/scripts"))
from core import Cue, Failure, milliseconds, timestamp
import migrate
from pipeline import Acquired, Document, Pipeline
from project import Archive, header, published
import read_video
import runtime


URL = "https://www.bilibili.com/video/BV1EF1ZztEWh"
OTHER = "https://www.youtube.com/watch?v=01234567890"


class Maintenance(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve() / "archive"
        self.archive = Archive(self.root)
        for mock in (patch.object(runtime, "HOME", self.root.parent / "runtime"),
                     patch.object(Pipeline, "run", side_effect=AssertionError("unexpected subprocess")),
                     patch.object(read_video, "resolve_short", side_effect=AssertionError("network"))):
            mock.start()
            self.addCleanup(mock.stop)

    def add(self, url=URL, name="one", author="人/物", **meta):
        doc = Document(name, "ASR", [Cue(1, 321, 4567, "原文")], metadata=dict(uploader=author, **meta),
                       model="small", backend="whisper", device="vulkan")
        entry = self.archive.new(url, doc)
        entry.save_text(doc)
        entry.audio.parent.mkdir(parents=True, exist_ok=True)
        entry.audio.write_bytes(b"original")
        return entry

    def command(self, *args, status=0):
        argv = ["read_video.py", "--project", str(self.root), *args]
        with patch.object(sys, "argv", argv), redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
            self.assertEqual(read_video.main(), status, err.getvalue())
        return json.loads(out.getvalue())

    @staticmethod
    def heard(_audio, title):
        return Document(title, "ASR", [Cue(1, 170, 3002, "重新转写")],
                        backend="qwen3-asr", model="0.6b", device="cpu")

    def test_cli_default_and_one_off_choice_apply_only_on_a_miss(self):
        with patch.object(runtime, "check", return_value={"ready": True}):
            self.command("--set-default", "--model", "1.7B", "--device", "cpu")
        with patch.object(runtime, "check", return_value={"ready": False}):
            self.command("--set-default", "--model", "large-v3", status=1)
        specs = []

        def recognize(pipeline, url, *, prefer_subtitles):
            self.assertFalse(prefer_subtitles)
            spec = pipeline.spec
            specs.append(spec)
            doc = Document("new", "ASR", [Cue(1, 30, 743, "word")], model=spec.model,
                           backend=spec.backend, device="vulkan" if spec.device == "gpu" else "cpu")
            return Acquired(doc.title, document=doc)

        with patch.object(Pipeline, "fetch_online", recognize):
            first = self.command("--link", URL)
            other = self.command("--link", OTHER, "--model", "large-v3-turbo", "--device", "gpu")
            hit = self.command("--link", OTHER)
        self.assertEqual(specs, [runtime.Spec("qwen3-asr", "1.7b", "cpu"),
                                 runtime.Spec("whisper", "large-v3-turbo", "gpu")])
        self.assertEqual(runtime.resolve(), specs[0])
        self.assertEqual((first["model"], first["device"]), ("1.7b", "cpu"))
        self.assertEqual((other["model"], other["device"]), ("large-v3-turbo", "vulkan"))
        self.assertTrue(hit["reused"])
        self.assertEqual((hit["model"], hit["device"]), ("large-v3-turbo", "vulkan"))

    def test_author_partial_failure_resume_and_default(self):
        first = self.add()
        second = self.add(URL + "?p=2", "two")
        third = self.add(OTHER, "three", "人-物")  # Same sanitized folder name, different author.
        second.audio.unlink()
        original = second.md.read_bytes()
        third_before = third.md.read_bytes()
        opts = ["--retranscribe", "--author", "人/物", "--model", "0.6b", "--device", "cpu"]
        with patch.object(Pipeline, "transcribe", side_effect=self.heard) as infer:
            results = self.command(*opts, status=1)
            self.assertEqual(len(results), 2)
            self.assertIn("缺少归档音频", results[1]["error"])
            self.assertEqual(results[0]["model"], "0.6b")
            infer.assert_called_once_with(first.audio, "one")
            self.assertEqual(second.md.read_bytes(), original)
            checkpoint, = (self.root / ".video-transcript").glob("*.json")
            state = json.loads(checkpoint.read_text(encoding="utf-8"))
            self.assertEqual(list(state["failed"]), [URL + "?p=2"])
            self.assertEqual(state["completed"], [URL])
            second.audio.write_bytes(b"restored")
            infer.reset_mock()
            edited = first.md.read_bytes() + b"\nCorrection\n"
            first.md.write_bytes(edited)
            resumed = self.command(*opts, "--resume")
            self.assertTrue(resumed[0]["resumed"])
            infer.assert_called_once_with(second.audio, "two")
            self.assertEqual(first.md.read_bytes(), edited)
            self.assertEqual(third.md.read_bytes(), third_before)
            self.assertEqual(json.loads(checkpoint.read_text(encoding="utf-8"))["failed"], {})
            self.assertEqual(runtime.resolve().model, "small")
        self.assertEqual(first.audio.read_bytes(), b"original")
        self.assertEqual(len(list(self.root.rglob("*.md"))), 3)
        self.assertEqual(len(list(self.root.rglob("*.m4a"))), 3)

    def test_interrupted_all_preserves_completed_and_retries_pending(self):
        one = self.add()
        two = self.add(OTHER, "two")
        original = two.md.read_bytes()
        args = ["--retranscribe", "--all", "--model", "0.6b"]
        with patch.object(Pipeline, "transcribe", side_effect=[self.heard(one.audio, "one"), KeyboardInterrupt]):
            with self.assertRaises(KeyboardInterrupt):
                self.command(*args)
        self.assertEqual(two.md.read_bytes(), original)
        extra = self.add(URL + "?p=3", "extra")
        edited = extra.md.read_bytes()

        with self.assertRaisesRegex(Failure, "断点"):
            self.command("--retranscribe", "--all", "--resume", "--model", "1.7b")
        with patch.object(Pipeline, "transcribe", side_effect=self.heard) as infer:
            result = self.command(*args, "--resume")
            infer.assert_called_once_with(two.audio, "two")
            self.assertEqual([item["reused"] for item in result], [True, False])
            self.assertEqual(extra.md.read_bytes(), edited)
            self.command(*args)
            self.assertEqual(infer.call_count, 4)  # Explicit new run, even with the same model.

    def test_video_selection_deduplicates_aliases_and_never_downloads(self):
        entry = self.add()
        with patch.object(Pipeline, "transcribe", side_effect=self.heard) as infer:
            result = self.command("--retranscribe", "--link", URL, "--link", "av117863398510543",
                                  "--link", "https://v.douyin.com/unknown/", "--model", "0.6b", status=1)
        self.assertEqual(len(result), 2)
        self.assertIn("error", result[1])
        infer.assert_called_once_with(entry.audio, "one")

    def test_atomic_failure_during_replace_and_empty_recognition(self):
        entry = self.add()
        original = entry.md.read_bytes()
        replace = os.replace

        def fail(src, dest):
            if dest == entry.md:
                raise OSError("disk full")
            return replace(src, dest)

        with patch("project.os.replace", side_effect=fail), patch.object(Pipeline, "transcribe", side_effect=self.heard):
            result = self.command("--retranscribe", "--link", URL, status=1)
            self.assertEqual(result["error"], "disk full")
        with patch.object(Pipeline, "transcribe", return_value=Document("one", "ASR", [])):
            self.command("--retranscribe", "--link", URL, status=1)
        self.assertEqual(entry.md.read_bytes(), original)
        self.assertEqual(list(self.root.rglob(".writing-*")), [])

    def test_ambiguous_identity_cannot_overwrite_another_author(self):
        original = self.add(author="A")
        duplicate = self.add(URL, "two", "B")
        before = [original.md.read_bytes(), duplicate.md.read_bytes()]
        result = self.command("--retranscribe", "--author", "B", status=1)
        self.assertIn("重复归档", result[0]["error"])
        self.assertEqual(before, [original.md.read_bytes(), duplicate.md.read_bytes()])

    def test_reimport_mirrored_track_without_document_restores_identity(self):
        entry = self.add(upload_date="20231231")
        entry.md.unlink()
        with patch.object(Pipeline, "audio_key", return_value=URL), \
             patch.object(Pipeline, "transcribe", side_effect=self.heard):
            result = self.command("--file", str(entry.audio))
        self.assertEqual(result["md"], str(entry.md))
        self.assertEqual(result["audio"], str(entry.audio))
        self.assertEqual(result["source"], URL)
        self.assertFalse((self.root / "Local").exists())

    def test_timestamp_precision_and_date_fallback(self):
        self.assertEqual(milliseconds(1.001), 1001)
        self.assertEqual(timestamp(3600123), "01:00:00.123")
        self.assertEqual(timestamp(360000123), "100:00:00.123")
        self.assertEqual(published({"timestamp": 57601, "upload_date": "19700101"}),
                         "1970-01-02T00:00:01+08:00")
        self.assertEqual(published({"timestamp": None, "upload_date": "20240229"}), "2024-02-29")
        self.assertIsNone(published({"upload_date": "20250229"}))
        self.assertEqual(published({"release_timestamp": 57601, "timestamp": 1}), "1970-01-02T00:00:01+08:00")
        self.assertEqual(published({"release_date": "20250405", "upload_date": "20250404"}), "2025-04-05")
        entry = self.add(timestamp=57601)
        self.assertEqual(entry.md.name, "1970-01-02 one.md")
        self.assertEqual(entry.audio.stem, entry.md.stem)
        self.assertEqual(self.command("--link", URL)["published_at"], "1970-01-02T00:00:01+08:00")

    def test_publication_only_updates_header_without_changing_body_or_audio(self):
        entry = self.add(upload_date="19700102")
        self.add(OTHER, "two", timestamp=57601)
        self.add("sha256:" + "0" * 64)
        original = entry.md.read_bytes().replace(b"\n", b"\r\n") + b"\r\npublished_at: note"
        entry.md.write_bytes(original)
        with patch.object(Pipeline, "metadata", return_value={"timestamp": 57601}) as fetch:
            results = self.command("--update-published", "--all")
            fetch.assert_called_once_with(URL)
            self.assertEqual([item["updated"] for item in results], [True, False, False])
            self.command("--update-published", "--all")
            self.assertEqual(fetch.call_count, 1)
        self.assertEqual(entry.md.read_bytes(), original.replace(b"1970-01-02", b"1970-01-02T00:00:01+08:00"))
        self.assertEqual(entry.audio.read_bytes(), b"original")

    def test_date_only_and_unavailable_metadata(self):
        entry = self.add()
        with patch.object(Pipeline, "metadata", return_value={"upload_date": "20260630"}):
            result = self.command("--update-published", "--link", URL)
        self.assertEqual(result["published_at"], "2026-06-30")
        before = entry.md.read_bytes()
        with patch.object(Pipeline, "metadata", return_value={}):
            self.command("--update-published", "--link", URL, status=1)
        self.assertEqual(entry.md.read_bytes(), before)

    def test_migration_does_not_invent_missing_times_or_model(self):
        entry = self.add()
        old = ('---\r\nurl: "' + URL + '"\r\ndate: "2024-04-05"\r\nsource: "Whisper"\r\n'
               'whisper_backend: "Vulkan0"\r\nproofread: true\r\n---\r\n\r\n# Original\r\n'
               '## 逐字稿\r\n\r\n[02:30] hello\r\n[01:24:59] 校对\r\n')
        entry.md.write_bytes(old.encode())
        with redirect_stdout(StringIO()):
            migrate.migrate(self.root, True)
            self.assertEqual(entry.md.read_bytes(), old.encode())
            migrate.migrate(self.root, False)
            once = entry.md.read_bytes()
            migrate.migrate(self.root, False)
        self.assertEqual(once, entry.md.read_bytes())
        self.assertEqual(entry.audio.read_bytes(), b"original")
        self.assertIn("[02:30][t001] hello\r\n[01:24:59][t002] 校对", once.decode())
        self.assertIn('[t001]: ' + URL + '?t=150.000 "00:02:30.000"', once.decode())
        fields = header(StringIO(once.decode()))
        self.assertNotIn("date", fields)
        self.assertTrue(fields["proofread"])
        result = self.command("--link", URL)
        self.assertEqual(result["published_at"], "2024-04-05")
        self.assertEqual((result["backend"], result["model"], result["device"]), ("whisper", None, "Vulkan0"))
