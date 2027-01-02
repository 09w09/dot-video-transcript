"""Exercise both inference protocols without installing GPU libraries."""
from pathlib import Path
from subprocess import CompletedProcess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "video-transcript/scripts"))
import asr
from core import Cue, Failure
import qwen_worker
from runtime import Spec


class Inference(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.wav = Path(temp.name) / "audio.wav"
        self.wav.touch()
        for name, value in (("select_device", "cpu"), ("model_path", self.wav),
                            ("aligner_path", self.wav.parent), ("whisper_cli", "whisper-cli"),
                            ("qwen_python", "isolated-python")):
            mock = patch.object(asr.runtime, name, return_value=value)
            self.addCleanup(mock.stop)
            setattr(self, name, mock.start())

    @staticmethod
    def whisper_run(cmd, raw=None, log="", code=0):
        output = Path(cmd[cmd.index("-of") + 1]).with_suffix(".json")
        if raw is None:
            raw = b'{"transcription":[{"text":" hello","offsets":{"from":120,"to":860}}]}'
        output.write_bytes(raw)
        return CompletedProcess(cmd, code, stderr=log.encode())

    def test_whisper_preserves_offsets_and_recovers_bad_token_bytes(self):
        raw = b'{"transcription":[{"text":" A\xffB","offsets":{"from":120,"to":860}}]}'
        with patch("asr.subprocess.run", side_effect=lambda cmd, **kw: self.whisper_run(cmd, raw)) as run:
            data = asr.transcribe(self.wav, Spec("whisper", "large-v3", "cpu"), "zh")
        cmd = run.call_args.args[0]
        self.assertIn("-ng", cmd)
        self.assertEqual(cmd[cmd.index("-l") + 1], "zh")
        self.assertEqual((data.backend, data.model, data.device), ("whisper", "large-v3", "cpu"))
        self.assertEqual(data.cues, [Cue(1, 120, 860, "A�B")])
        self.assertIn("UTF-8", data.warning)

    def test_thread_count_observes_affinity_and_linux_quotas(self):
        with patch("os.cpu_count", return_value=20), patch("os.process_cpu_count", return_value=20, create=True), \
             patch("os.sched_getaffinity", return_value={0, 1, 4, 5}, create=True), \
             patch.object(Path, "read_text", side_effect=["max 100000", "150000 100000", OSError()]):
            self.assertEqual(asr._threads("cpu"), 4)
            self.assertEqual(asr._threads("cpu"), 2)
            self.assertEqual(asr._threads("cuda"), 4)

    def test_incomplete_asr_output_fails_instead_of_overwriting(self):
        for raw in (b'{"transcription":[', b'{"transcription":[]}',
                    b'{"transcription":[{"text":"x","offsets":{"from":0}}]}',
                    b'{"transcription":[{"text":"x","offsets":{"from":3,"to":2}}]}'):
            with self.subTest(raw=raw), patch("asr.subprocess.run",
                    side_effect=lambda cmd, **kw: self.whisper_run(cmd, raw)):
                with self.assertRaises(Failure):
                    asr.transcribe(self.wav, Spec("whisper", "small"))

    def test_whisper_device_is_observed_and_requested_gpu_is_enforced(self):
        self.select_device.return_value = "cuda"
        log = "whisper_backend_init_gpu: using Vulkan0 backend\n"
        with patch("asr.subprocess.run", side_effect=lambda cmd, **kw: self.whisper_run(cmd, log=log)):
            spec = Spec("whisper", "large-v3-turbo", "gpu")
            self.assertEqual(asr.transcribe(self.wav, spec).device, "vulkan")
            log += "whisper_backend_init_gpu: failed to initialize Vulkan0 backend\n"
            with self.assertRaisesRegex(Failure, "GPU"):
                asr.transcribe(self.wav, spec)

    def test_auto_cpu_retry_uses_same_audio_and_fresh_output(self):
        self.select_device.return_value = "cuda"

        def run(cmd, **kwargs):
            self.assertEqual(Path(cmd[cmd.index("-f") + 1]), self.wav)
            if "-ng" not in cmd:
                return self.whisper_run(cmd, b"partial", "GPU error", 1)
            self.assertFalse(Path(cmd[cmd.index("-of") + 1]).with_suffix(".json").exists())
            return self.whisper_run(cmd)

        with patch("asr.subprocess.run", side_effect=run) as process:
            result = asr.transcribe(self.wav, Spec("whisper", "small"))
            self.assertEqual(result.device, "cpu")
            self.assertIn("CPU", result.warning)
            self.assertEqual(process.call_count, 2)
            self.assertEqual(self.whisper_cli.call_args_list, [call("cuda"), call("cpu")])
            with self.assertRaisesRegex(Failure, "GPU error"):
                asr.transcribe(self.wav, Spec("whisper", "small", "gpu"))
            self.assertEqual(process.call_count, 3)

    def test_auto_uses_cpu_if_the_gpu_command_cannot_start(self):
        self.select_device.return_value = "cuda"

        def run(cmd, **kwargs):
            if "-ng" not in cmd:
                raise FileNotFoundError("missing GPU executable")
            return self.whisper_run(cmd)

        with patch("asr.subprocess.run", side_effect=run):
            self.assertEqual(asr.transcribe(self.wav, Spec("whisper", "small")).device, "cpu")

    def test_qwen_worker_api_and_forced_alignment(self):
        self.select_device.return_value = "cuda"
        items = [SimpleNamespace(text=s, start_time=a, end_time=b)
                 for s, a, b in [("你", .003, .104), ("好", .104, .272),
                                 ("Its", 300.103, 300.214),
                                 ("Qwen3", 300.214, 300.977)]]
        result = SimpleNamespace(text="你好！ It’s Qwen-3.", time_stamps=SimpleNamespace(items=items))
        torch = SimpleNamespace(float32="fp32", float16="fp16", bfloat16="bf16",
                                cuda=SimpleNamespace(is_bf16_supported=lambda: True))
        with patch.dict(sys.modules, {"torch": torch, "qwen_asr": Mock()}) as modules:
            load = modules["qwen_asr"].Qwen3ASRModel.from_pretrained
            model = load.return_value
            model.device.type = "cuda"
            model.transcribe.return_value = [result]

            def run(cmd, **kwargs):
                self.assertEqual(cmd[0], "isolated-python")
                self.assertEqual(kwargs["env"]["HF_HUB_OFFLINE"], "1")
                qwen_worker.main(*map(str, cmd[cmd.index("-I") + 2:]))
                return CompletedProcess(cmd, 0, stderr=b"")

            with patch("asr.subprocess.run", side_effect=run):
                spec = Spec("qwen3-asr", "1.7b", "gpu")
                data = asr.transcribe(self.wav, spec, "zh")
                self.assertEqual(load.call_args.kwargs["forced_aligner"], str(self.wav.parent))
                self.assertEqual(load.call_args.kwargs["forced_aligner_kwargs"]["device_map"], "cuda:0")
                model.transcribe.assert_called_once_with(audio=str(self.wav), language="Chinese",
                                                        return_time_stamps=True)
                self.assertEqual((data.backend, data.model, data.device), ("qwen3-asr", "1.7b", "cuda"))
                self.assertEqual(data.text, result.text)
                self.assertEqual(data.cues, [Cue(1, 3, 272, "你好！"), Cue(2, 300103, 300977, "It’s Qwen-3.")])
                result.time_stamps = None
                with self.assertRaises(Failure):
                    asr.transcribe(self.wav, spec)

    def test_alignment_preserves_original_text_and_real_endpoints(self):
        words = [("你", .011, .011), ("好", .033, .200), ("Ｑｗｅｎ", .204, .980),
                 ("好", 1.800, 1.950), ("好", 1.962, 1.962)]
        self.assertEqual(asr._aligned_cues("你好，Qwen！好好。", words),
                         [Cue(1, 11, 980, "你好，Qwen！"), Cue(2, 1800, 1962, "好好。")])
        for text, words in [("ab", [("a", 0, 1)]), ("a", [("b", 0, 1)]),
                            ("a", [("a", 1, 0)]), ("a", [])]:
            with self.subTest(text=text, words=words), self.assertRaises(Failure):
                asr._aligned_cues(text, words)
