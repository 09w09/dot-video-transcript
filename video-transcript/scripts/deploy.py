#!/usr/bin/env python3
"""Install backend resources and validate real speech before changing defaults."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import urllib.request

from core import Failure
import runtime as rt


WHISPER_REV = "c331e9ca30b539cb5104150cabd654b6d6cd011c"
WHISPER_SHA = {
    "small": "1be3a9b2063867b937e64e2ec7483364a79917e157fa98c5d94b5c1fffea987b",
    "large-v3": "64d182b440b98d5203c4f9bd541544d84c605196c4f7b845dfa11fb23594d1e2",
    "large-v3-turbo": "1fc70f774d38eb169993ac391eea357ef47c88757ef72ee5943879b7e8e2bc69",
}
QWEN_REV = {
    "Qwen3-ASR-0.6B": "5eb144179a02acc5e5ba31e748d22b0cf3e303b0",
    "Qwen3-ASR-1.7B": "7278e1e70fe206f11671096ffdd38061171dd6e5",
    "Qwen3-ForcedAligner-0.6B": "c7cbfc2048c462b0d63a45797104fc9db3ad62b7",
}
SAMPLE_SHA = "59dfb9a4acb36fe2a2affc14bacbee2920ff435cb13cc314a08c13f66ba7860e"


def run(*args):
    subprocess.run(args, stdout=sys.stderr, check=True)


def verified_file(path, url, sha, local=None):
    def verify(file):
        digest = hashlib.sha256()
        with file.open("rb") as source:
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(chunk)
        if digest.hexdigest() != sha:
            raise Failure(f"SHA-256 校验失败，未安装 {path.name}")

    if path.exists():
        verify(path)
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        stage = Path(tmp) / path.name
        with (local.open("rb") if local else urllib.request.urlopen(url, timeout=90)) as source:
            with stage.open("wb") as output:
                shutil.copyfileobj(source, output, length=1024 * 1024)
        verify(stage)
        stage.replace(path)
    return path


def environment(name, *packages):
    """Use uv's managed Python when the host interpreter is too new for ASR wheels."""
    uv = shutil.which("uv") or rt.env_bin("bootstrap") / ("uv.exe" if os.name == "nt" else "uv")
    if not Path(uv).is_file():
        run(sys.executable, "-I", "-m", "venv", rt.HOME / "bootstrap")
        run(rt.env_python("bootstrap"), "-I", "-m", "pip", "install", "uv")
    python = rt.env_python(name)
    if not python.exists():
        run(uv, "venv", "--python", "3.12", rt.HOME / name)
    run(uv, "pip", "install", "--python", python, *packages)
    return python


def media_tools():
    packages = []
    if not rt.tool("yt-dlp"):
        packages.append("yt-dlp")
    if not rt.tool("ffmpeg") or not rt.tool("ffprobe"):
        packages.append("static-ffmpeg")
    if packages:
        python = environment("media", *packages)
        if "static-ffmpeg" in packages:
            run(python, "-I", "-c", """
from static_ffmpeg.run import get_or_fetch_platform_executables_else_raise
from pathlib import Path
import shutil, sys
dest = Path(sys.argv[1])
dest.mkdir(exist_ok=True)
for binary in get_or_fetch_platform_executables_else_raise():
    shutil.copy2(binary, dest)
""", rt.HOME / "media-bin")
    for name in rt.MEDIA:
        path = rt.tool(name)
        if not path:
            raise Failure(f"缺少 {name}")
        version = ["--ignore-config", "--no-plugin-dirs", "--version"] if name == "yt-dlp" else ["-version"]
        subprocess.run([path, *version], check=True, stdout=subprocess.DEVNULL, timeout=30)


def build_whisper(device, allow_cpu):
    target = rt.whisper_cli(device)
    if target.is_file():
        return
    if not shutil.which("git") or not shutil.which("cmake"):
        raise Failure("请先安装 Git、CMake 和 C++ 编译器，或在 PATH 提供 whisper-cli。")
    if device == "cuda" and not shutil.which("nvcc"):
        device = "vulkan" if shutil.which("glslc") else "cpu"
    if device == "vulkan" and not shutil.which("glslc"):
        device = "cpu"
    if device == "cpu" and not allow_cpu:
        raise Failure("GPU 构建需要 CUDA Toolkit 或 Vulkan SDK，亦可在 PATH 提供带 GPU 支持的 whisper-cli。")
    with tempfile.TemporaryDirectory(dir=rt.HOME) as tmp:
        src, build = Path(tmp) / "src", Path(tmp) / "build"
        run("git", "init", "-q", src)
        run("git", "-C", src, "fetch", "--depth=1", "https://github.com/ggml-org/whisper.cpp", WHISPER_REV)
        run("git", "-C", src, "checkout", "--detach", "FETCH_HEAD")
        modes = (device, "cpu") if allow_cpu and device != "cpu" else (device,)
        for mode in modes:
            flags = [f"-DGGML_{name.upper()}={'ON' if name == mode else 'OFF'}"
                     for name in ("metal", "cuda", "vulkan")]
            try:
                run("cmake", "-S", src, "-B", build / mode, "-DCMAKE_BUILD_TYPE=Release",
                    "-DBUILD_SHARED_LIBS=OFF", "-DWHISPER_BUILD_TESTS=OFF", *flags)
                run("cmake", "--build", build / mode, "--config", "Release", "--target", "whisper-cli",
                    "--parallel", "4")
                break
            except subprocess.CalledProcessError:
                if mode == "cpu" or not allow_cpu:
                    raise
                print("GPU 构建失败，改用 CPU。", file=sys.stderr)
        binary = next((build / mode / "bin").rglob(target.name), None)
        if not binary:
            raise Failure("编译后找不到 whisper-cli。")
        target.parent.mkdir(exist_ok=True)
        binary.replace(target)


def install_qwen(spec, device):
    torch = [] if sys.platform == "darwin" else ["--torch-backend", "cu128" if device == "cuda" else "cpu"]
    # A generic 2.8.0 pin also matches an existing 2.8.0+cpu installation.
    wheel = "torch==2.8.0+cu128" if device == "cuda" else "torch==2.8.0"
    python = environment(spec.backend, *torch, wheel, "qwen-asr==0.0.6")
    for path in (rt.model_path(spec), rt.aligner_path()):
        run(python, "-I", "-c", """
from huggingface_hub import snapshot_download
import sys
repo, rev, path = sys.argv[1:]
snapshot_download(repo, revision=rev, local_dir=path, allow_patterns=["*.json", "*.txt", "*.safetensors"])
""", f"Qwen/{path.name}", QWEN_REV[path.name], path)


def self_test(spec, sample):
    import asr

    wav = sample or verified_file(
        rt.HOME / "samples/jfk.wav",
        f"https://raw.githubusercontent.com/ggml-org/whisper.cpp/{WHISPER_REV}/samples/jfk.wav", SAMPLE_SHA)
    result = asr.transcribe(wav.absolute(), spec, "auto" if sample else "en")
    text = result.text
    if not text or not all(c.timed for c in result.cues) or (not sample and "country" not in text.lower()):
        raise Failure("真实语音自检未通过，请检查识别文本和时间戳。")
    return dict(backend=result.backend, model=result.model, device=result.device,
                segments=len(result.cues), text=text[:200], warning=result.warning)


def deploy(args, spec):
    device = rt.select_device(spec)
    print(f"{platform.system()} {platform.machine()} · GPU {rt.detect_gpu()} · {spec.model} · {device}",
          file=sys.stderr)
    rt.HOME.mkdir(parents=True, exist_ok=True)
    media_tools()
    if spec.backend == "whisper":
        build_whisper(device, allow_cpu=spec.device != "gpu")
        path = rt.model_path(spec)
        verified_file(path, f"https://huggingface.co/ggerganov/whisper.cpp/resolve/main/{path.name}",
                      WHISPER_SHA[spec.model], args.model_file)
    else:
        install_qwen(spec, device)
    return self_test(spec, args.sample)


def main(install_skill=None):
    parser = argparse.ArgumentParser(description="部署视频逐字稿后端", allow_abbrev=False)
    rt.add_options(parser)
    parser.add_argument("--project", type=Path, help="默认归档根目录")
    parser.add_argument("--sample", type=Path, help="使用本地 16 kHz 单声道语音 WAV 自检")
    parser.add_argument("--model-file", type=Path, help="从本地导入官方 GGML 模型")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="只检查依赖和设备")
    mode.add_argument("--set-default", action="store_true", help="自检通过后设为默认")
    if install_skill:
        parser.add_argument("--skills-dir", type=Path, default=Path.home() / ".agents/skills")
    args = parser.parse_args()
    spec = rt.resolve(args.backend, args.model, args.device)
    if args.check:
        status = rt.check(spec)
        print(json.dumps(status, ensure_ascii=False, indent=2))
        return 0 if status["ready"] else 1
    if args.model_file and spec.backend != "whisper":
        parser.error("--model-file 仅支持 whisper")
    for path in (args.sample, args.model_file):
        if path is not None and not path.is_file():
            parser.error(f"找不到 {path}")
    result = deploy(args, spec)
    if install_skill:
        result["skill"] = str(install_skill(args.skills_dir.expanduser().absolute()))
    if args.set_default or "default" not in rt.settings():
        rt.set_default(spec, args.project)
    elif args.project:
        rt.set_default(rt.resolve(), args.project)
    result["default"] = rt.settings()["default"]
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def cli(install_skill=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    try:
        return main(install_skill)
    except (OSError, ValueError, Failure, subprocess.SubprocessError) as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(cli())
