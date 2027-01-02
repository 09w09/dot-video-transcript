# Video Transcript

Prepare timestamped transcripts for ChatGPT Dot using local Whisper or existing subtitles, then ask follow-up questions. Supports Bilibili, YouTube, local media and subtitles. Douyin support is experimental. Runs on macOS and Linux, including Dot cloud computers. Windows runtime testing is pending.

[简体中文](README.md) · [CLI in Chinese](docs/cli.md) · [Development](CONTRIBUTING.md)

## Install

Install Python 3.10+ and download or clone this repository. Online retrieval uses [yt-dlp](https://github.com/yt-dlp/yt-dlp#installation), audio archiving uses [FFmpeg](https://ffmpeg.org/download.html), and local speech recognition also needs [whisper.cpp](https://github.com/ggml-org/whisper.cpp/releases) and a GGML model. Add the executables to PATH. On macOS you can use Homebrew.

```sh
brew install python yt-dlp ffmpeg whisper-cpp
```

Run the installer from the repository root. On Windows, use `python` in place of `python3`.

```sh
python3 install.py --setup
```

Setup checks dependencies, downloads and verifies the multilingual Whisper small model (~465 MiB), and installs the Skill in `~/.agents/skills/video-transcript`. Set `--skills-dir` to choose another parent directory. For subtitles alone, run `python3 install.py --offline` without extra tools or models.

The CLI selects the thread count automatically and tries GPU acceleration when available. Run `python3 install.py --check` to inspect the plan. The JSON result reports `whisperBackend` when known. Use `--device cpu` or `--threads N` with `read_video.py` to override the defaults.

## Use

> Use the video-transcript Skill whenever I send a video link. Check the archive first and tell me when the timestamped transcript is ready for questions. Do not create a Codex task.

You can also import the [sample subtitles](examples/demo.srt), process a single URL or archive a batch from the repository root.

```sh
python3 video-transcript/scripts/read_video.py --file examples/demo.srt --offline
python3 video-transcript/scripts/read_video.py --link "https://www.bilibili.com/video/BV1qp4y137jL"
python3 video-transcript/scripts/read_video.py --batch links.txt --project ../Transcript
```

Use one URL per line in a UTF-8 batch file or repeat `--link`. Both modes deduplicate by video ID and treat Bilibili parts separately. Standalone local files are identified by content. Batch results are a JSON array in input order. A failed item includes `error` and the command exits with a nonzero status after processing the remaining items. With `--agent`, stdout contains one absolute Markdown path per successful item.

## Archive

The archive is the only permanent store for transcripts and audio. Set `--project` or `VIDEO_TRANSCRIPT_PROJECT` to choose its location. To configure the installed Skill, run `python3 install.py --offline --project ../Transcript`. Without an explicit setting, the CLI uses the current directory if named `Transcript`, then an existing `Transcript` next to the source repository, then `~/Transcript`.

- Transcripts live at `platform/author/YYYY-MM-DD title.md`. Audio mirrors that path at `Audio/platform/author/YYYY-MM-DD title.m4a`. The archive's `.gitignore` excludes `/Audio/`.
- Complete entries are read directly, preserving manual edits. If only audio is missing, the CLI tries to fetch it when online. Identifiable archived audio can also be used to regenerate missing transcripts.
- Use `--offline` to prohibit network access. Explicitly passing `--transcribe` rewrites the transcript in place and can overwrite manual corrections.

Files stay on the selected computer and do not automatically sync across devices. Only process authorized media. The CLI does not read browser cookies or bypass platform restrictions. ChatGPT may process text read by Dot. Speech recognition can make mistakes.

[MIT License](LICENSE)
