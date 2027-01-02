"""Exercise CLI settings, Whisper diagnostics and cache hits without real tools."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "video-transcript/scripts"
sys.path.insert(0, str(SCRIPTS))
import read_video
from pipeline import Pipeline, available_threads, whisper_backend, whisper_config
from subtitles import Failure


class PerformanceOptions(unittest.TestCase):
    def test_available_threads(self):
        with patch("pipeline.sys.platform", "linux"), patch("os.cpu_count", return_value=20), \
             patch("os.process_cpu_count", return_value=20, create=True), \
             patch("os.sched_getaffinity", return_value={0, 1, 4, 5}, create=True), \
             patch.object(Path, "read_text", side_effect=["max 100000", "150000 100000", OSError()]):
            self.assertEqual(available_threads(), 4)
            self.assertEqual(available_threads(), 2)
            self.assertEqual(available_threads(), 4)

    def test_auto_backend_selection(self):
        with patch.dict(os.environ, {"VIDEO_TRANSCRIPT_WHISPER_CLI": ""}), \
             patch("pipeline.available_threads", return_value=20), \
             patch("pipeline.gpu_visible", return_value=False) as visible, \
             patch("pipeline.tool", return_value="fixture") as tool:
            self.assertEqual(whisper_config("auto", None), ("whisper-cli-cpu", 16, False))
            visible.return_value = True
            self.assertEqual(whisper_config("auto", None), ("whisper-cli-gpu", 8, True))
            self.assertEqual(whisper_config("cpu", 4), ("whisper-cli-cpu", 4, False))
            tool.side_effect = lambda name: "fixture" if name == "whisper-cli" else None
            self.assertEqual(whisper_config("auto", 3), ("whisper-cli", 3, True))
            self.assertEqual(whisper_config("cpu", 3), ("whisper-cli", 3, False))
            tool.side_effect = lambda name: "fixture" if name == "whisper-cli-cpu" else None
            self.assertEqual(whisper_config("auto", 3), ("whisper-cli-cpu", 3, False))
            tool.side_effect = lambda name: "fixture" if name == "whisper-cli-gpu" else None
            self.assertEqual(whisper_config("cpu", 3), ("whisper-cli-gpu", 3, False))

    def test_backend_initialization_failure_overrides_early_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "whisper-cli.err"
            log.write_text("whisper_backend_init_gpu: using Vulkan0 backend\n"
                           "whisper_backend_init_gpu: failed to initialize Vulkan0 backend\n")
            self.assertEqual(whisper_backend(log), "CPU")

    def test_gpu_retry_reuses_audio_only_in_auto_mode(self):
        with tempfile.TemporaryDirectory() as tmp, patch("pipeline.gpu_visible", return_value=True), \
             patch("pipeline.available_threads", return_value=20), \
             patch.dict(os.environ, {"VIDEO_TRANSCRIPT_WHISPER_CLI": sys.executable}):
            root = Path(tmp)
            model = root / "model"
            model.write_bytes(b"lmggfixture")
            pipeline = Pipeline(root, "zh", model, False, lambda _: None)
            output = root / "speech.json"
            calls = []

            def run(name, args):
                calls.append(name)
                if name == "ffmpeg":
                    stats = root / "stats"
                    stats.write_text("out_time_us=1000000")
                    return stats
                if "-ng" not in args:
                    output.write_text("partial")
                    raise Failure("Vulkan initialization failed")
                self.assertFalse(output.exists())
                self.assertEqual(args[args.index("-t") + 1], "16")
                output.write_text('[{"text":"retry","start":0,"end":1}]')

            with patch.object(pipeline, "run", run):
                doc = pipeline.transcribe(root / "input", "sample")
                self.assertEqual(calls, ["ffmpeg", "whisper-cli", "whisper-cli"])
                self.assertEqual((doc.whisper_backend, doc.whisper_threads), ("CPU", 16))
                self.assertEqual(doc.cues[0].text, "retry")
                calls.clear()
                pipeline.device = "gpu"
                with self.assertRaisesRegex(Failure, "Vulkan"):
                    pipeline.transcribe(root / "input", "sample")
                self.assertEqual(calls, ["ffmpeg", "whisper-cli"])

    def test_invalid_options(self):
        for option, value in (("--device", "typo"), ("--threads", "0"),
                              ("--threads", "-1"), ("--threads", "513"), ("--threads", "many")):
            with self.subTest(option=option, value=value), redirect_stderr(StringIO()) as errors:
                with patch.object(sys, "argv", ["read_video.py", option, value]):
                    with self.assertRaises(SystemExit) as caught:
                        read_video.main()
                    self.assertEqual(caught.exception.code, 2)
                    self.assertIn(option, errors.getvalue())

    def test_cli_overrides_environment_and_cache_keeps_original_record(self):
        settings = {"VIDEO_TRANSCRIPT_DEVICE": "gpu", "VIDEO_TRANSCRIPT_THREADS": "1",
                    "VIDEO_TRANSCRIPT_WHISPER_CLI": sys.executable}
        for options, backend, threads in (([], "Vulkan0", 1),
                                           (["--device", "cpu", "--threads", "2"], "CPU", 2)):
            with self.subTest(backend=backend), tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, settings):
                root = Path(tmp)
                model, source = root / "model.bin", root / "sample.wav"
                model.write_bytes(b"lmggfixture")
                source.write_bytes(b"fixture")
                argv = ["read_video.py", "--file", str(source), "--model", str(model),
                        "--output", str(root / "library"), "--agent"]
                calls = []

                def run(pipeline, name, args, timeout=None):
                    out = pipeline.temp / (name + ".out")
                    if name == "ffmpeg":
                        Path(args[-1]).write_bytes(b"audio")
                        out.write_text("out_time_us=1000000\n")
                    else:
                        calls.append(args)
                        stem = Path(args[args.index("-of") + 1])
                        stem.with_suffix(".json").write_text('[{"text":"fixture","start":0,"end":1}]')
                        log = "using Vulkan0 backend" if "-ng" not in args else "no GPU found"
                        out.with_suffix(".err").write_text("whisper_backend_init_gpu: " + log + "\n")
                    return out

                with patch.object(Pipeline, "run", run), redirect_stdout(StringIO()) as stdout:
                    with patch.object(sys, "argv", argv + options):
                        read_video.main()
                    with patch.object(sys, "argv", argv + ["--offline"]):
                        read_video.main()
                path, cached = stdout.getvalue().splitlines()
                self.assertEqual(path, cached)
                self.assertTrue(Path(path).is_absolute() and Path(path).is_file())
                self.assertEqual(len(calls), 1)
                args = calls[0]
                self.assertEqual("-ng" in args, backend == "CPU")
                self.assertEqual(int(args[args.index("-t") + 1]), threads)
                record = json.loads((Path(path).parent / ".record.json").read_text(encoding="utf-8"))
                self.assertEqual(record["whisperBackend"], backend)
                self.assertIs(type(record["whisperThreads"]), int)
                self.assertEqual(record["whisperThreads"], threads)
