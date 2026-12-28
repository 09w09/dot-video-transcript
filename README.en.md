# Dot Video Transcript

**Ask ChatGPT Dot about a video without manually downloading, transcribing, or uploading it.**

A single Dot-focused Skill for macOS, Linux (including the Dot cloud computer), and Windows (not yet verified on Windows). It uses Python 3.10+, yt-dlp, FFmpeg, and local whisper.cpp rather than a paid transcription API. No Swift or Xcode is required.

[简体中文](README.md) · [CLI and troubleshooting](docs/cli.md) · [Development](CONTRIBUTING.md) · [MIT](LICENSE)

## Where to run it

| Environment | Status |
|---|---|
| macOS ARM64 | Verified on a real Mac |
| Dot Linux x86_64 | Verified on a real Dot cloud computer |
| Windows | Portable code; real-device testing deferred |

For cloud-only use, send Dot the repository URL and ask it to install the skill on its own Linux cloud computer, without connecting your Mac or creating a Codex coding task. For local use, install on the authorized computer and grant Dot access through the supported desktop workflow. The selected environment must support command execution and writable storage. Files are not automatically synchronized across computers; cloud persistence depends on the environment. Dot and ChatGPT usage limits still apply.

## Installation

Download the [main branch ZIP](https://github.com/09w09/dot-video-transcript/archive/refs/heads/main.zip) or clone the repository.

Install Python 3.10+ and, for audio transcription, [yt-dlp](https://github.com/yt-dlp/yt-dlp#installation), [FFmpeg](https://ffmpeg.org/download.html), and [whisper.cpp](https://github.com/ggml-org/whisper.cpp/releases). Put the executable tools on PATH, or supply their documented absolute paths. On macOS, Homebrew can install them with `brew install python yt-dlp ffmpeg whisper-cpp`. Linux and Windows use their appropriate packages or builds; without administrator access use user-space installations.

```sh
python3 install.py --setup
```

On Windows PowerShell, use `python install.py --setup`. This checks installed tools and downloads/verifies the default multilingual small GGML model (~465 MiB); it does not install missing executables. `--offline` installs only the Skill (and tests subtitle import without downloading dependencies). `--check` reports dependency status. `--skills-dir` specifies an absolute discoverable parent directory. Existing Skill files are backed up; transcript files are preserved.

## Usage

Tell Dot: “When I send a single video URL, use video-transcript on the authorized computer. Prepare the transcript, confirm when ready, and retrieve only the original text needed to answer later questions with timestamps. Prefer current-version caches; do not create a Codex task.”

Send a Bilibili or YouTube single-video link. Douyin is experimental. You can also import local audio, video, or subtitles. Only process content you are authorized to use; no browser-cookie access or access circumvention. If online retrieval is blocked, use an authorized local file. Try [the offline sample](examples/demo.srt) first.

## Measured results

Same 79.968-second [Qt C++ drag-and-resize tutorial](https://www.bilibili.com/video/BV1qp4y137jL), local multilingual Whisper small, Chinese transcription, tested on 2026-12-28:

| Result | Mac ARM64 | Dot Linux CPU |
|---|---:|---:|
| End-to-end | 10.19 s | 55.84 s |
| Segments | 24 | 23 |
| Cache hit | 0.0006 s | 0.0012 s |

Both decoded the full available 79.876-second audio track and generated TXT, Markdown, and SRT outputs. Segmentation differences are not an accuracy ranking. Results vary by hardware, network, and model.

The default library is `~/Movies/VideoTranscript`. Only current `schemaVersion: 1` cache indexes are used; older archives are left untouched. Audio stays on the selected execution computer during local transcription, but text read by Dot may be processed by the ChatGPT model. Transcription can contain errors or omit visual-only information.
