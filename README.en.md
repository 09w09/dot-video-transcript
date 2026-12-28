# Dot Video Transcript

A single ChatGPT Dot skill for macOS, Linux (including Dot cloud computers), and Windows. Python 3.10+ coordinates yt-dlp, FFmpeg and local whisper.cpp. No paid speech API. Dot access and usage limits still apply.

Install with `python3 install.py --offline` on macOS/Linux or `python install.py --offline` on Windows. It installs the skill without external dependencies; local subtitle import works immediately. The installer keeps a backup of an existing skill, including legacy ~/.codex/skills installations. Use --skills-dir to specify another discoverable parent directory. Follow the [Chinese README](README.md) dependency instructions for full media transcription, then use install.py --setup to download and verify the default model. No Swift compiler needed.

Ask Dot to use video-transcript on its authorized execution computer when receiving a single video URL, prepare the transcript without reading it, and answer follow-ups from the original text and timestamps. Bilibili and YouTube are supported; Douyin support is experimental and anonymous retrieval may fail. Only process authorized media; no browser cookies or access circumvention. Local files always work offline when dependencies are available.

The default library is ~/Movies/VideoTranscript on every OS. Only versioned schemaVersion: 1 cache indexes are reused; older archives remain intact. Files and cache indexes stay on the selected computer; no automatic cross-device sync. See [CLI](docs/cli.md), [tests](CONTRIBUTING.md), and [MIT license](LICENSE).
