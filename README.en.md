# Video Transcript

A Skill for ChatGPT Dot that generates timestamped video transcripts using local Whisper and answers follow-up questions from the transcript.

Supports Bilibili, YouTube, local audio, video and subtitles; Douyin is experimental. Verified on macOS and Dot Linux; Windows testing is pending.

[简体中文](README.md) · [CLI](docs/cli.md) · [Development](CONTRIBUTING.md)

## Install

Install Python 3.10+, [yt-dlp](https://github.com/yt-dlp/yt-dlp#installation), [FFmpeg](https://ffmpeg.org/download.html) and [whisper.cpp](https://github.com/ggml-org/whisper.cpp/releases). Add the tools to PATH. On macOS, use `brew install python yt-dlp ffmpeg whisper-cpp`.

From the project directory:

```sh
python3 install.py --setup
```

Use `python` on Windows. Setup checks the tools, downloads and verifies the multilingual small Whisper model (~465 MiB), and installs the Skill. Use `--offline` for subtitle-only installation, `--check` for diagnostics, or `--skills-dir` to select a discoverable directory. Default: `~/.agents/skills/video-transcript`.

The default configuration chooses a thread count automatically and allows GPU acceleration with a GPU-enabled whisper.cpp build. Run `python3 install.py --check` to inspect the plan. The transcript record reports `whisperBackend` when the backend is known. Use `--device cpu` or `--threads N` with `read_video.py` to override the defaults.

## Use

Ask Dot to call video-transcript on its cloud computer or your connected computer whenever you send a video URL. Prepare the transcript, confirm when ready, and answer later questions with timestamps. Prefer cached transcripts and do not create a Codex task.

Example: https://www.bilibili.com/video/BV1qp4y137jL

Outputs are stored at `~/Movies/VideoTranscript` on the selected computer: TXT, Markdown, SRT and available audio. Files are not automatically synced. ChatGPT access and usage limits still apply.

## Benchmark

[Qt C++ drag-and-resize tutorial](https://www.bilibili.com/video/BV1qp4y137jL), 79.968 seconds, multilingual Whisper small:

| Platform | End-to-end | Segments | Cache |
|---|---:|---:|---:|
| Mac ARM64 | 10.19 s | 24 | 0.0006 s |
| Dot Linux CPU | 55.84 s | 23 | 0.0012 s |

Both generated audio, TXT, Markdown and SRT. Results depend on hardware, network and model. Only process authorized media; no browser cookies or access circumvention. Text read by Dot may be processed by ChatGPT, and machine transcription can contain errors.

[MIT License](LICENSE)
