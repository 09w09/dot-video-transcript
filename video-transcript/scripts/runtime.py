"""Backend selection, private install paths and read-only diagnostics."""
from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import tempfile

from core import Failure


HOME = Path(os.environ.get("VIDEO_TRANSCRIPT_HOME") or "~/.local/share/video-transcript").expanduser().absolute()
MODELS = {"whisper": ("small", "large-v3", "large-v3-turbo"), "qwen3-asr": ("0.6b", "1.7b")}
DEVICES = ("auto", "cpu", "gpu")
MEDIA = ("ffmpeg", "ffprobe", "yt-dlp")
# Conservative MiB thresholds for automatic placement, including the aligner on Qwen.
VRAM_MIB = {"small": 1024, "large-v3": 4096, "large-v3-turbo": 2560, "0.6b": 5120, "1.7b": 8192}


def add_options(parser):
    parser.add_argument("--backend", choices=MODELS)
    parser.add_argument("--model", type=str.lower, choices=[m for models in MODELS.values() for m in models])
    parser.add_argument("--device", choices=DEVICES)


@dataclass(frozen=True)
class Spec:
    backend: str
    model: str
    device: str = "auto"

    def __post_init__(self):
        if self.model not in MODELS.get(self.backend, ()):
            raise Failure(f"无效的后端与模型组合 {self.backend} / {self.model}")
        if self.device not in DEVICES:
            raise Failure(f"无效设备 {self.device}")


def settings():
    path = HOME / "settings.json"
    if not path.exists():
        return {}
    try:
        config = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(config, dict):
            raise ValueError
        if "default" in config:
            Spec(**config["default"])
        if "project" in config and not Path(config["project"]).is_absolute():
            raise ValueError
        return config
    except (TypeError, ValueError) as exc:
        raise Failure(f"无效配置 {path}") from exc


def set_default(spec, project=None):
    config = settings()
    config["default"] = asdict(spec)
    if project is not None:
        config["project"] = str(Path(project).expanduser().absolute())
    HOME.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=HOME) as tmp:
        path = Path(tmp) / "settings.json"
        path.write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        path.replace(HOME / path.name)


def default_project():
    project = settings().get("project")
    return Path(project) if project else None


def resolve(backend=None, model=None, device=None):
    default = Spec(**settings().get("default", {"backend": "whisper", "model": "small"}))
    if model is not None:
        model = model.lower()
        if backend is None:
            backend = next((name for name, names in MODELS.items() if model in names), None)
    backend = backend or default.backend
    if backend not in MODELS:
        raise Failure(f"未知后端 {backend}")
    if model is None:
        model = default.model if backend == default.backend else MODELS[backend][0]
    return Spec(backend, model, device or (default.device if model == default.model else "auto"))


def env_bin(name):
    return HOME / name / ("Scripts" if os.name == "nt" else "bin")


def tool(name):
    path = os.pathsep.join(map(str, [HOME / "media-bin", env_bin("media"), os.environ.get("PATH", "")]))
    found = shutil.which(name, path=path)
    return str(Path(found).absolute()) if found else None


def whisper_cli(device):
    directory = HOME / "whisper"
    path = os.pathsep.join([str(directory), os.environ.get("PATH", "")])
    names = ("whisper-cli-cpu", "whisper-cli", "whisper-cli-gpu") if device == "cpu" else (
        "whisper-cli-gpu", "whisper-cli")
    for name in names:
        found = shutil.which(name, path=path)
        if found:
            return Path(found).absolute()
    return directory / ("whisper-cli.exe" if os.name == "nt" else "whisper-cli")


def env_python(name):
    return env_bin(name) / ("python.exe" if os.name == "nt" else "python")


def qwen_python():
    return env_python("qwen3-asr")


def model_path(spec):
    name = f"ggml-{spec.model}.bin" if spec.backend == "whisper" else f"Qwen3-ASR-{spec.model.upper()}"
    return HOME / "models" / spec.backend / name


def aligner_path():
    return HOME / "models" / "qwen3-asr" / "Qwen3-ForcedAligner-0.6B"


def detect_gpu():
    if platform.system() == "Darwin" and platform.machine() == "arm64":
        try:
            size = int(subprocess.check_output(["sysctl", "-n", "hw.memsize"], timeout=5)) >> 20
        except (ValueError, OSError, subprocess.SubprocessError):
            size = None
        return dict(kind="metal", name="Apple Silicon", vram_mib=size, shared=True)
    visible = os.environ.get("CUDA_VISIBLE_DEVICES", "0").split(",")[0]
    if visible not in ("", "-1"):
        try:
            raw = subprocess.check_output(
                ["nvidia-smi", "--id=" + visible, "--query-gpu=name,memory.total",
                 "--format=csv,noheader,nounits"], text=True, timeout=5, stderr=subprocess.DEVNULL)
            name, size = raw.strip().rsplit(",", 1)
            return dict(kind="cuda", name=name, vram_mib=int(size))
        except (ValueError, OSError, subprocess.SubprocessError):
            pass
    for node in Path("/dev/dri").glob("renderD*"):
        if os.access(node, os.R_OK | os.W_OK):
            try:
                size = int((Path("/sys/class/drm") / node.name / "device/mem_info_vram_total").read_text()) >> 20
            except (OSError, ValueError):
                size = None
            return dict(kind="vulkan", name=node.name, vram_mib=size)
    return None


def _select(spec, gpu):
    if spec.device == "cpu":
        return "cpu"
    if not gpu or (gpu["kind"] == "vulkan" and spec.backend != "whisper"):
        if spec.device == "gpu":
            raise Failure(f"{spec.backend} 未检测到支持的 GPU")
        return "cpu"
    size = gpu["vram_mib"]
    if spec.device == "auto" and size is not None and size < VRAM_MIB[spec.model]:
        return "cpu"
    if gpu["kind"] == "metal" and spec.backend == "qwen3-asr":
        return "mps"
    return gpu["kind"]


def select_device(spec):
    return _select(spec, detect_gpu() if spec.device != "cpu" else None)


def _qwen_devices():
    """A visible NVIDIA driver may still be paired with a CPU-only PyTorch build."""
    try:
        output = subprocess.check_output(
            [qwen_python(), "-I", "-c", """
import torch, qwen_asr
print("cuda" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu")
"""], timeout=90, stderr=subprocess.DEVNULL, env={**os.environ, "HF_HUB_OFFLINE": "1"})
        return {"cpu", output.decode(errors="replace").strip().splitlines()[-1]}
    except (OSError, subprocess.SubprocessError, IndexError):
        return set()


def check(spec):
    """Inspect the selected environment without loading weights, installing or downloading."""
    gpu = detect_gpu()
    tools = {name: tool(name) for name in MEDIA}
    missing = [name for name, path in tools.items() if not path]
    try:
        selected = _select(spec, gpu)
    except Failure as exc:
        selected = None
        missing.append(str(exc))
    model = model_path(spec)
    if spec.backend == "whisper":
        cli = whisper_cli(selected or "cpu")
        tools["whisper-cli"] = str(cli)
        if not cli.is_file() or not os.access(cli, os.X_OK):
            missing.append("whisper-cli")
        try:
            with model.open("rb") as stream:
                if stream.read(4) != b"lmgg" or model.stat().st_size <= 4:
                    missing.append(str(model))
        except OSError:
            missing.append(str(model))
    else:
        tools["python"] = str(qwen_python())
        devices = _qwen_devices()
        if not devices:
            missing.append("qwen-asr / torch")
        elif selected and selected not in devices:
            if spec.device == "gpu":
                missing.append(f"PyTorch 不支持所选设备 {selected}，请用 --device gpu 重新部署")
            else:
                selected = "cpu"
        for path in (model, aligner_path()):
            files = ["config.json", "preprocessor_config.json", "tokenizer_config.json", "merges.txt",
                     "vocab.json", "chat_template.json"]
            if path == model and spec.model == "1.7b":
                files.extend(["model.safetensors.index.json", "model-00001-of-00002.safetensors",
                              "model-00002-of-00002.safetensors"])
            else:
                files.append("model.safetensors")
            if any(not f.is_file() or not f.stat().st_size for f in (path / name for name in files)):
                missing.append(str(path))
    return dict(**asdict(spec), platform=platform.system(), arch=platform.machine(), gpu=gpu,
                selected_device=selected, tools=tools, model_path=str(model), missing=missing, ready=not missing)
