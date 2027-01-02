"""Local ASR adapters. The caller supplies mono, 16 kHz PCM WAV audio."""
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unicodedata

from core import Cue, Failure, milliseconds
import runtime


@dataclass
class Recognition:
    cues: list[Cue]
    backend: str
    model: str
    device: str
    warning: str | None = None

    @property
    def text(self):
        return " ".join(c.text for c in self.cues)


class InferenceFailure(Failure):
    """Only a failed inference process warrants retrying on CPU."""


def _run(cmd, **kwargs):
    try:
        proc = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.PIPE, **kwargs)
    except OSError as exc:
        raise InferenceFailure(f"无法启动 {cmd[0]}，请运行 --check。{exc}") from exc
    log = proc.stderr.decode("utf-8", errors="replace")
    if proc.returncode:
        raise InferenceFailure(f"{Path(cmd[0]).name} 推理失败 ({proc.returncode})。{log.strip()[-1500:]}")
    return log


def _threads(device):
    count = getattr(os, "process_cpu_count", os.cpu_count)() or 1
    try:
        count = min(count, len(os.sched_getaffinity(0)))
    except (AttributeError, OSError):
        pass
    try:
        quota, period = map(int, Path("/sys/fs/cgroup/cpu.max").read_text().split())
        if quota > 0 and period > 0:
            count = min(count, (quota + period - 1) // period)
    except (OSError, ValueError):
        pass
    return max(1, min(count, 16 if device == "cpu" else 8))


def _whisper(wav, spec, lang, device, output):
    cmd = [runtime.whisper_cli(device), "-m", runtime.model_path(spec), "-f", wav, "-l", lang,
           "-t", str(_threads(device)), "-mc", "96", "-nth", "0.35", "-lpt", "-0.6",
           "-oj", "-of", output.with_suffix("")]
    if device == "cpu":
        cmd.append("-ng")
    log = _run(cmd)
    warning = None
    if device != "cpu":
        match = re.search(r"whisper_backend_init_gpu: using (\S+?)\d* backend", log)
        if "whisper_backend_init_gpu: failed to initialize" in log or "no GPU found" in log:
            device = "cpu"
            warning = "whisper.cpp 未能启用 GPU，实际使用 CPU。"
        elif match:
            device = match[1].lower()
        else:
            raise InferenceFailure("无法从 whisper.cpp 日志确认 GPU 设备。")

    raw = output.read_bytes()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = raw.decode("utf-8", errors="replace")
        warning = (warning or "") + "ASR 输出含非法 UTF-8 字节，已用 � 替换，请回听核对。"
    cues = []
    for row in json.loads(text)["transcription"]:
        body = row["text"].strip()
        offsets = row["offsets"]  # whisper-cli emits integer milliseconds.
        if body:
            cues.append(Cue(len(cues) + 1, offsets["from"], offsets["to"], body))
    return Recognition(cues, spec.backend, spec.model, device, warning)


def _aligned_cues(text, words):
    """Group aligned units using their actual endpoints, retaining ASR punctuation."""
    if not words:
        raise Failure("Qwen3 ForcedAligner 未返回时间戳。")
    # Aligner tokens strip punctuation and may join hyphenated words. Map
    # back to the original text in one pass, including repeated words.
    positions = [i for i, ch in enumerate(text) if ch.isalnum()]
    letters = [unicodedata.normalize("NFKC", text[i]) for i in positions]
    positions.append(len(text))
    spans = []
    index = 0
    for token, start, end in words:
        key = [unicodedata.normalize("NFKC", ch) for ch in token if ch.isalnum()]
        if letters[index:index + len(key)] != key:
            raise Failure("Qwen3 ForcedAligner 与转录文本不匹配。")
        index += len(key)
        a, b = milliseconds(start), milliseconds(end)
        if b < a:
            raise Failure("Qwen3 ForcedAligner 返回的区间无效。")
        spans.append((a, b, positions[index]))
    if index != len(letters):
        raise Failure("Qwen3 ForcedAligner 未覆盖全部转录文本。")

    cues = []
    first = begin = 0
    for i, (_, end, stop) in enumerate(spans):
        body = text[begin:stop].strip()
        # A token can have zero width. Keep it with the adjacent phrase.
        if i + 1 < len(spans):
            if not spans[first][0] < end < spans[-1][1]:
                continue
            pause = spans[i + 1][0] - end
            if pause < 800 and len(body) < 90 and not re.search(r"""[。！？.!?]["'”’」』）)]*$""", body):
                continue
        cues.append(Cue(len(cues) + 1, spans[first][0], end, body))
        first, begin = i + 1, stop
    return cues


def _qwen(wav, spec, lang, device, output):
    worker = Path(__file__).with_name("qwen_worker.py")
    env = dict(os.environ, HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1",
               HF_HUB_DISABLE_TELEMETRY="1", OMP_NUM_THREADS=str(_threads(device)))
    _run([runtime.qwen_python(), "-I", worker, runtime.model_path(spec),
          runtime.aligner_path(), wav, lang, device, output], env=env)
    data = json.loads(output.read_text(encoding="utf-8"))
    cues = _aligned_cues(data["text"], data["words"])
    return Recognition(cues, spec.backend, spec.model, data["device"])


BACKENDS = {"whisper": _whisper, "qwen3-asr": _qwen}


def transcribe(wav: Path, spec: runtime.Spec, lang: str = "auto") -> Recognition:
    if spec.backend not in BACKENDS:
        raise Failure(f"未知 ASR 后端：{spec.backend}")
    device = runtime.select_device(spec)

    def infer(target):
        try:
            with tempfile.TemporaryDirectory(prefix="asr-") as tmp:
                result = BACKENDS[spec.backend](wav, spec, lang, target, Path(tmp) / "result.json")
        except (OSError, KeyError, ValueError, AttributeError, TypeError) as exc:
            raise Failure(f"{spec.backend} 运行环境或输出无效，请运行 --check。{exc}") from exc
        if not result.cues or any(not c.timed or not c.text for c in result.cues):
            raise Failure(f"{spec.backend} 没有返回有效的带时间戳文稿。")
        if not result.device:
            raise Failure(f"{spec.backend} 没有报告实际运行设备。")
        if spec.device == "gpu" and result.device == "cpu":
            raise Failure(f"{spec.backend} 未使用请求的 GPU。")
        return result

    try:
        return infer(device)
    except InferenceFailure:
        if spec.device != "auto" or device == "cpu":
            raise
        result = infer("cpu")
        result.warning = "GPU 运行失败，已改用 CPU。" + (result.warning or "")
        return result
