"""Opt-in integration test. Downloads official weights and the public JFK clip."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="small")
    parser.add_argument("--device", default="cpu", choices=("cpu", "auto", "gpu"))
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="speech-test-") as tmp:
        root = Path(tmp).resolve()
        home = root / "runtime"
        project = root / "archive"
        env = {**os.environ, "VIDEO_TRANSCRIPT_HOME": str(home)}
        env.pop("VIDEO_TRANSCRIPT_PROJECT", None)
        cli = root / "skills/video-transcript/scripts/read_video.py"

        def call(script, *options):
            raw = subprocess.check_output([sys.executable, script, *options], env=env, cwd=root)
            return json.loads(raw)

        deployed = call(ROOT / "install.py", "--skills-dir", root / "skills", "--project", project,
                        "--model", args.model, "--device", args.device)
        print(json.dumps(deployed, ensure_ascii=False), flush=True)
        assert deployed["model"] == args.model and deployed["segments"]
        assert call(cli, "--check")["ready"]
        url = "https://www.bilibili.com/video/BV1aBC23De45?p=2"
        video = ("--link", url, "--offline", "--lang", "en")
        data = call(cli, *video, "--file", home / "samples/jfk.wav")
        md, audio = Path(data["md"]), Path(data["audio"])
        assert md.is_relative_to(project) and audio.stat().st_size > 0
        assert "country" in md.read_text(encoding="utf-8").lower()
        assert data["backend"] == deployed["backend"] and data["model"] == deployed["model"]
        assert data["device"] == deployed["device"] and 10000 < data["duration_ms"] < 12000
        assert data["last_end_ms"] > data["first_start_ms"] >= 0
        original = audio.stat().st_mtime_ns
        other = "0.6b" if data["backend"] == "whisper" else "small"
        hit = call(cli, *video, "--model", other)
        assert hit["reused"] and hit["model"] == data["model"]
        replaced = call(cli, "--all", "--retranscribe", "--lang", "en")
        assert len(replaced) == 1 and replaced[0]["md"] == str(md) and not replaced[0]["reused"]
        assert call(cli, "--all", "--retranscribe", "--lang", "en", "--resume")[0]["resumed"]
        md.unlink()
        repaired = call(cli, *video)
        assert repaired["md"] == str(md) and repaired["audio"] == str(audio)
        assert "country" in md.read_text(encoding="utf-8").lower()
        assert audio.stat().st_mtime_ns == original
        print("Real speech, archive reuse, replacement, resume and recovery passed.")


if __name__ == "__main__":
    main()
