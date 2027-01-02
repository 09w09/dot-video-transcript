# Video Transcript

Prepare timestamped Markdown transcripts for search and follow-up questions in ChatGPT Dot. Import Bilibili, YouTube, local media or captions. Douyin support is experimental. Each video has one transcript and, when available, one archived audio track. Changing models leaves existing transcripts intact.

[中文](README.md) · [CLI and archive format in Chinese](docs/cli.md) · [Development](CONTRIBUTING.md)

## Deploy

Run either installation command from the repository root with Python 3.10+. On Windows, use `python` in place of `python3`.

```sh
python3 install.py --backend whisper --model small --project ../Transcript
python3 install.py --backend qwen3-asr --model 0.6b
python3 install.py --check
```

| Backend | Models | Timing source |
|---|---|---|
| [whisper.cpp](https://github.com/ggml-org/whisper.cpp) · `whisper` | `small`, `large-v3`, `large-v3-turbo` | Original millisecond offsets from whisper-cli |
| [Qwen3-ASR](https://github.com/QwenLM/Qwen3-ASR) · `qwen3-asr` | `0.6b`, `1.7b` | Shared Qwen3-ForcedAligner-0.6B |

The installer detects the platform, GPU and VRAM. It provisions missing yt-dlp, FFmpeg and ffprobe tools and downloads the selected weights. Whisper runs as a native executable. Qwen uses a separate Python 3.12 environment. Allow network access and several GB of free disk space for a fresh install. Without uv, Python needs venv and pip to bootstrap it. Building a missing whisper-cli requires Git, CMake and a C++ compiler, plus the appropriate GPU toolchain for acceleration.

A real speech test verifies text and timestamps before publishing the skill to `~/.agents/skills/video-transcript`. Choose a different parent with `--skills-dir ~/.codex/skills`. The first successful deployment sets the default. Subsequent installations change it only with `--set-default`. Reading existing transcripts and importing captions work directly from the source tree without models.

**Migrate older archives once.** This offline operation converts Markdown metadata and timestamp labels, preserving the original text and audio. Unknown end times and model variants remain unknown. Add `--dry-run` for a preview.

```sh
python3 video-transcript/scripts/migrate.py --project ../Transcript
```

## Use

Send Dot a video link or ask it to “Set Qwen3-ASR 0.6B as my default”, “Use Large-v3-Turbo on the GPU for this new video”, or “Retranscribe and replace all transcripts by this author with Small”. The script handles the entire batch. Single-video and batch commands share one pipeline: one acquisition worker prefetches at most the next audio track while a single consumer recognizes and archives the current item. Downloads and recognition overlap without concurrent ASR or parallel video downloads.

```sh
python3 video-transcript/scripts/read_video.py --set-default --model 0.6b --device auto
python3 video-transcript/scripts/read_video.py --link "https://www.bilibili.com/video/BV1qp4y137jL"
python3 video-transcript/scripts/read_video.py --file recording.mp4 --model small --device cpu
python3 video-transcript/scripts/read_video.py --file examples/demo.srt
python3 video-transcript/scripts/read_video.py --batch links.txt
```

A hit returns the original model and device even when a different model was requested. New links use the selected ASR. Add `--prefer-subtitles` to try platform or companion captions first. The default `auto` prefers GPU acceleration. Explicit `gpu` fails if acceleration is unavailable. JSON results and Markdown record the actual `backend`, `model` and `device`, with `null` for unknown values. Use `--offline` to prohibit network access. Local imports are always offline.

## Maintain the archive

**`--retranscribe` overwrites manual edits.** It reads only archived M4A audio and skips downloads and subtitles. Each successful transcription atomically replaces the original Markdown without a backup. Failures preserve the original and are recorded while the batch continues. Append `--resume` to the same command to retry unfinished items. Publication updates only request platform metadata.

```sh
python3 video-transcript/scripts/read_video.py --retranscribe --link "https://www.bilibili.com/video/BV1qp4y137jL" --model small
python3 video-transcript/scripts/read_video.py --retranscribe --author "Author name" --model 0.6b
python3 video-transcript/scripts/read_video.py --retranscribe --all --model small
python3 video-transcript/scripts/read_video.py --retranscribe --all --model small --resume
python3 video-transcript/scripts/read_video.py --update-published --all
```

Transcripts live at `Platform/Author/YYYY-MM-DD Title.md` with matching tracks under `Audio/`. Set the archive root with `--project`, `VIDEO_TRANSCRIPT_PROJECT` or the installer's `--project`. Checkpoints and failures go under `.video-transcript/` in the archive. Batch input is UTF-8 with one link per line. A nonzero exit code indicates failures. If a transcript lacks audio, pair an authorized media file with the original URL using `--file MEDIA --link URL` before resuming.

The `published_at` field stores an ISO 8601 timestamp with UTC+08:00 offset when available, or just the published date. Segments display compact start times (e.g. `[00:01]`) with seek links for Bilibili and YouTube. Markdown reference definitions at the end retain the exact observed millisecond endpoints in link titles. Douyin links open the original video, and local entries have no online seek target. Plain text without timing uses paragraph numbers.

Process only authorized content. The program does not read browser cookies or bypass platform restrictions. Files stay on the execution host. ChatGPT may process text read by Dot. Check important statements against the original audio.

[MIT License](LICENSE)
