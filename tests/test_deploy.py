"""Offline installation tests. The CI audio job exercises real inference."""
from contextlib import redirect_stderr, redirect_stdout
import hashlib
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import install
import asr
from core import Cue, Failure
import deploy
import runtime as rt


class Hardware(unittest.TestCase):
    def test_visible_nvidia_device_and_memory(self):
        with patch.dict(os.environ, CUDA_VISIBLE_DEVICES="1,0"), \
             patch("platform.system", return_value="Linux"), \
             patch("subprocess.check_output", return_value="NVIDIA Example, 10240\n") as query:
            gpu = rt.detect_gpu()
        self.assertEqual(gpu, dict(kind="cuda", name="NVIDIA Example", vram_mib=10240))
        self.assertIn("--id=1", query.call_args.args[0])

    def test_apple_uses_unified_memory(self):
        with patch("platform.system", return_value="Darwin"), patch("platform.machine", return_value="arm64"), \
             patch("subprocess.check_output", return_value=str(16 * 1024**3)):
            gpu = rt.detect_gpu()
        self.assertTrue(gpu["shared"])
        self.assertEqual(gpu["vram_mib"], 16384)


class Deployment(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.sample = self.base / "speech.wav"
        self.sample.touch()
        for name, value in (("HOME", self.base / "runtime"), ("detect_gpu", lambda: None)):
            mock = patch.object(rt, name, value)
            self.addCleanup(mock.stop)
            mock.start()

    def test_selection_and_config_are_shared(self):
        project = self.base / "中文 归档"
        self.assertEqual(rt.resolve(), rt.Spec("whisper", "small"))
        qwen = rt.resolve(model="1.7B", device="cpu")
        rt.set_default(qwen, project)
        self.assertEqual(rt.resolve(), qwen)
        self.assertEqual(rt.resolve(device="auto"), rt.Spec("qwen3-asr", "1.7b"))
        self.assertEqual(rt.resolve("whisper"), rt.Spec("whisper", "small"))
        self.assertEqual(rt.resolve(model="large-v3-turbo").backend, "whisper")
        self.assertEqual(rt.resolve(), qwen)
        rt.set_default(rt.resolve("whisper", "large-v3"))
        self.assertEqual(rt.default_project(), project)
        with self.assertRaises(Failure):
            rt.resolve("whisper", "0.6b")
        with self.assertRaises(Failure):
            rt.resolve(model="../../model.bin")

    def test_auto_uses_supported_acceleration_and_respects_vram(self):
        gpu = {"kind": "cuda", "vram_mib": 6 * 1024}
        with patch.object(rt, "detect_gpu", return_value=gpu):
            self.assertEqual(rt.select_device(rt.resolve(model="large-v3")), "cuda")
            self.assertEqual(rt.select_device(rt.resolve(model="0.6b")), "cuda")
            self.assertEqual(rt.select_device(rt.resolve(model="1.7b")), "cpu")
            self.assertEqual(rt.select_device(rt.resolve(model="1.7b", device="gpu")), "cuda")
            self.assertEqual(rt.select_device(rt.resolve(device="cpu")), "cpu")
            gpu["kind"] = "metal"
            self.assertEqual(rt.select_device(rt.resolve(model="0.6b")), "mps")
            gpu["kind"] = "vulkan"
            self.assertEqual(rt.select_device(rt.resolve(model="0.6b")), "cpu")
            self.assertEqual(rt.select_device(rt.resolve()), "vulkan")
        with self.assertRaisesRegex(Failure, "GPU"):
            rt.select_device(rt.resolve(device="gpu"))

    def test_check_is_read_only_and_reports_both_qwen_weights(self):
        env = dict(os.environ, VIDEO_TRANSCRIPT_HOME=str(rt.HOME), PYTHONUTF8="1")
        result = subprocess.run([sys.executable, ROOT / "install.py", "--model", "0.6b", "--check"],
                                env=env, capture_output=True, encoding="utf-8", timeout=20)
        self.assertEqual(result.returncode, 1, result.stderr)
        data = json.loads(result.stdout)
        self.assertFalse(data["ready"])
        self.assertIn(str(rt.model_path(rt.resolve(model="0.6b"))), data["missing"])
        self.assertIn(str(rt.aligner_path()), data["missing"])
        self.assertFalse(rt.HOME.exists())

    def test_whisper_prefers_device_specific_binary(self):
        def find(name, *, path):
            return str(self.base / name)

        with patch("shutil.which", side_effect=find):
            self.assertEqual(rt.whisper_cli("cuda"), self.base / "whisper-cli-gpu")
            self.assertEqual(rt.whisper_cli("cpu"), self.base / "whisper-cli-cpu")

    def test_gpu_check_rejects_cpu_only_qwen_install(self):
        gpu = {"kind": "cuda", "vram_mib": 10240}
        with patch.object(rt, "detect_gpu", return_value=gpu), patch.object(rt, "_qwen_devices", return_value={"cpu"}):
            info = rt.check(rt.resolve(model="0.6b", device="gpu"))
            self.assertIn("PyTorch", " ".join(info["missing"]))
            self.assertEqual(rt.check(rt.resolve(model="0.6b"))["selected_device"], "cpu")

    def test_whisper_build_fallback_only_when_automatic(self):
        target = rt.HOME / "whisper" / "whisper-cli"
        rt.HOME.mkdir()

        def simulate(*args):
            if "-DGGML_CUDA=ON" in args:
                raise subprocess.CalledProcessError(1, "cmake")
            if "--build" in args:
                self.assertEqual(args[2].name, "cpu")
                binary = args[2] / "bin" / target.name
                binary.parent.mkdir(parents=True)
                binary.write_bytes(b"cli")

        with patch("runtime.whisper_cli", return_value=target), patch("shutil.which", return_value="installed"), \
             patch.object(deploy, "run", side_effect=simulate), redirect_stderr(StringIO()):
            with self.assertRaises(subprocess.CalledProcessError):
                deploy.build_whisper("cuda", allow_cpu=False)
            self.assertFalse(target.exists())
            deploy.build_whisper("cuda", allow_cpu=True)
            self.assertEqual(target.read_bytes(), b"cli")

    def test_download_or_import_must_pass_hash_before_publication(self):
        path = rt.model_path(rt.resolve())
        payload = b"lmggexample"
        digest = hashlib.sha256(payload).hexdigest()
        self.sample.write_bytes(b"incorrect")
        with self.assertRaisesRegex(Failure, "SHA-256"):
            deploy.verified_file(path, None, digest, self.sample)
        self.assertFalse(path.exists())
        self.sample.write_bytes(payload)
        deploy.verified_file(path, None, digest, self.sample)
        self.assertEqual(path.read_bytes(), payload)
        with patch("urllib.request.urlopen") as network:
            deploy.verified_file(path, None, digest)
            network.assert_not_called()

    def test_qwen_managed_environment_and_shared_aligner(self):
        qwen = rt.resolve(model="1.7b")
        with patch.object(deploy, "run") as run, patch("shutil.which", return_value=sys.executable), \
             patch.object(sys, "platform", "linux"):
            deploy.install_qwen(qwen, "cuda")
        create, install_deps, model, aligner = [c.args for c in run.call_args_list]
        self.assertEqual(create[-1], rt.HOME / "qwen3-asr")
        self.assertIn(rt.qwen_python(), install_deps)
        self.assertIn("cu128", install_deps)
        self.assertIn("torch==2.8.0+cu128", install_deps)
        self.assertEqual(model[0], rt.qwen_python())
        self.assertEqual(model[-1], rt.model_path(qwen))
        self.assertIn("Qwen/Qwen3-ASR-1.7B", model)
        self.assertEqual(aligner[-1], rt.aligner_path())
        self.assertIn("Qwen/Qwen3-ForcedAligner-0.6B", aligner)
        self.assertNotEqual(rt.env_bin("media"), rt.qwen_python().parent)
        self.assertFalse(rt.model_path(rt.resolve()).exists())

    def test_real_inference_gate_then_default_and_skill_update(self):
        skills = self.base / "skills"
        project = self.base / "archive"
        argv = ["install.py", "--skills-dir", str(skills), "--project", str(project),
                "--sample", str(self.sample), "--model", "small"]
        original = rt.resolve()
        with patch.object(deploy, "media_tools"), patch.object(deploy, "build_whisper"), \
             patch.object(deploy, "verified_file"), patch.object(deploy, "install_qwen"), \
             patch("asr.transcribe") as infer, patch.object(sys, "argv", argv), \
             redirect_stderr(StringIO()), redirect_stdout(StringIO()) as out:
            infer.return_value = asr.Recognition([Cue(1, 3, 451, "hello")], "whisper", "small", "cpu")
            self.assertEqual(deploy.cli(install.install_skill), 0)
            infer.assert_called_once_with(self.sample.absolute(), original, "auto")
            data = json.loads(out.getvalue())
            self.assertEqual(data["device"], "cpu")
            self.assertEqual(rt.default_project(), project)
            script = Path(data["skill"]) / "scripts" / "deploy.py"
            self.assertTrue(script.is_file())
            self.assertFalse(project.exists())
            argv[-1] = "0.6b"
            infer.return_value = asr.Recognition([Cue(1, 0, 750, "hello")], "qwen3-asr", "0.6b", "cpu")
            self.assertEqual(deploy.cli(install.install_skill), 0)
            self.assertEqual(rt.resolve(), original)
            argv.append("--set-default")
            infer.return_value.cues.clear()
            self.assertEqual(deploy.cli(install.install_skill), 1)
            self.assertEqual(rt.resolve(), original)
            self.assertTrue(script.is_file())
            infer.return_value.cues.append(Cue(1, 0, 750, "hello"))
            self.assertEqual(deploy.cli(install.install_skill), 0)
            self.assertEqual(rt.resolve(), rt.Spec("qwen3-asr", "0.6b"))
