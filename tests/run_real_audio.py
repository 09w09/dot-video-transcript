"""CI integration: public-domain JFK sample and pinned tiny English model."""
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import urllib.request

root=Path(__file__).resolve().parents[1]
model_url="https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-tiny.en.bin"
sha="921e4cf8686fdd993dcd081a5da5b6c365bfde1162e72b08d75ac75289920b1f"
with tempfile.TemporaryDirectory() as tmp:
    model=Path(tmp)/"ggml-tiny.en.bin"
    urllib.request.urlretrieve(model_url,model)
    if hashlib.sha256(model.read_bytes()).hexdigest()!=sha: raise RuntimeError("Test model SHA256 mismatch")
    cli=next(p for p in (root/"whisper-build/bin").rglob("whisper-cli*") if p.name in ("whisper-cli","whisper-cli.exe") and p.is_file())
    env={**os.environ,"VIDEO_TRANSCRIPT_DEVICE":"cpu","VIDEO_TRANSCRIPT_MODEL":str(model),"VIDEO_TRANSCRIPT_TEST_AUDIO":str(root/"whisper-test/samples/jfk.wav"),"VIDEO_TRANSCRIPT_WHISPER_CLI":str(cli)}
    subprocess.check_call([sys.executable,"-m","unittest","discover","-s","tests","-p","test_*.py","-v"],cwd=root,env=env)
