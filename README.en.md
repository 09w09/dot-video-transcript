# Video Transcript for macOS

[中文](README.md) · [Contributing](CONTRIBUTING.md) · [MIT](LICENSE)

Turn a Bilibili or YouTube link, local recording or subtitle file into a searchable transcript. Ask Dot or Codex follow-up questions with timestamps, or use the command line on its own.

## Quick start

Download and extract the repository ZIP. Open Terminal in the extracted folder. Install Apple's command line tools with `xcode-select --install` if Swift is missing.

For video and audio, install [Homebrew](https://brew.sh/) if needed and run

```sh
zsh install.command --setup
```

This installs missing dependencies (yt-dlp, FFmpeg and [whisper.cpp](https://formulae.brew.sh/formula/whisper.cpp)) and downloads the [multilingual small model](https://huggingface.co/ggerganov/whisper.cpp/blob/main/ggml-small.bin) into `~/.cache/whisper/` if missing. It verifies the model's SHA-256 checksum. Allow about 465 MiB for the model.

For an offline build, run `zsh install.command` without the flag. Local subtitle import works even if the speech tools are missing. Try the sample twice to verify the returned path stays the same.

```sh
CLI="${CODEX_HOME:-$HOME/.codex}/skills/video-transcript/scripts/read-video"
demo=$(mktemp -d)
"$CLI" --dot --offline --file examples/demo.srt --output "$demo"
```

## Ask about a video

Connect Dot or Codex to the Mac and allow it to run the installed tool and read the transcript directory. Start a new conversation if needed. Try this instruction, then send a single video URL.

> When I send a Bilibili or YouTube link, use video-transcript in --dot mode. Keep the transcript as a source for this conversation. Just confirm when ready. Wait for my question, then read the relevant passages and cite timestamps. Don't send me attachments or a summary unless I ask.

The CLI prints only the path in `--dot` mode. It reuses cached transcripts, ignoring playback position but keeping Bilibili parts separate. On a cache miss requiring network access it requests a separate audio track and transcribes it on the Mac. Without `--dot` the CLI tries platform captions first and returns JSON. Run `"$CLI" --help` for options. CLI messages and the skill instructions are in Chinese.

## Privacy and limitations

The archive under `~/Movies/VideoTranscript/` contains TXT, Markdown, a hidden cache record, timed SRT when available and audio when obtained. The CLI does not upload transcripts to Dot. Reading them through an assistant may send text to its model. The Mac must stay accessible for local follow-ups. For private offline use, run the CLI with `--offline` and keep the files out of the assistant.

Only process content you have permission to use. Platform restrictions, login requirements, missing audio tracks and live streams may prevent downloads. Try a local file with `--file`. Transcription may contain errors and cannot describe silent visuals.

Re-run the installer to upgrade. Previous versions go to `${CODEX_HOME:-$HOME/.codex}/skill-backups/`. To uninstall, move the installed `skills/video-transcript` folder to the Trash. Your archive, model, dependencies and backups remain.

The [MIT license](LICENSE) covers this project's code. Tools, models and media retain their respective licenses.
