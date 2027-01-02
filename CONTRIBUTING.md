# Development

Use Python 3.10+ for the standard-library orchestrator. Run from the repository root.

```sh
python3 -m unittest discover -s tests -p 'test_*.py'
python3 tests/run_real_audio.py --model small --device cpu
python3 tests/run_real_audio.py --model 0.6b --device cpu
```

The first command is offline. The other commands each deploy a real model, download an authorized public speech sample and exercise the installed skill. They use temporary runtime, skill and archive directories. Plan for multiple GB of downloads, RAM and disk space. Use `--device auto` to exercise acceleration. CI runs the offline suite on Linux, macOS and Windows, and Whisper speech checks on Linux and macOS. Manual workflow runs also test Qwen on Linux.

Keep personal archives, credentials and model weights out of commits. For manual experiments, set both `VIDEO_TRANSCRIPT_HOME` and `--project` to temporary locations. Never run a destructive test against the user's archive.

## Extension points

- `sources.py` owns canonical URLs. `subtitles.py` imports captions. Both transcript sources use the millisecond `Cue` in `core.py`.
- `pipeline.py` handles remote acquisition, media normalization and packaging. It passes a 16 kHz mono WAV to `asr.transcribe`. Adapters return `Recognition` with text, real endpoints, model and observed device. Reject incomplete recognition before publishing. Keep framework imports inside isolated workers.
- Register model names and device selection in `runtime.py`, add deployment and real self-test support in `deploy.py`, then register the adapter in `asr.BACKENDS`. Test both the requested device and the one actually used.
- `project.py` owns Markdown, mirrored media and atomic writes. `jobs.py` handles explicit maintenance and checkpoints. Model identity must never enter a video's archive key. Keep old-format conversion confined to the standalone `migrate.py`.
