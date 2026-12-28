# Video Transcript for macOS

[Download the latest release](https://github.com/09w09/video-transcript/releases/latest) · [Automated tests](https://github.com/09w09/video-transcript/actions)

[中文](README.md) · [CLI guide in Chinese](docs/cli.md) · [Contributing](CONTRIBUTING.md) · [MIT](LICENSE)

Turn a single Bilibili or YouTube link, a local recording or a subtitle file into a searchable transcript. Ask Codex or Claude Code questions with timestamps, or use the command line independently.

## First run

1. Download and extract the repository ZIP. Double-click `install.command`. Alternatively, type `zsh ` in Terminal, drag the file into the window and press Return.
2. Choose **1** for Codex, **2** for Claude Code or **3** for the standalone CLI. Press Return for an offline build, or type `y` for full setup.
3. The installer imports [a sample subtitle](examples/demo.srt) in a temporary folder and prints a line starting with `[00:04]`. Look for `✓ 已安装` and the installed path. Prompts, CLI diagnostics and skill instructions are in Chinese.

You need macOS and Swift. If missing, run `xcode-select --install`, wait for Apple's command line tools to finish installing, then rerun the installer.

An offline build can import SRT, VTT, TXT and supported JSON files with no model or Homebrew. It can also use existing speech tools. Full setup uses [Homebrew](https://brew.sh/) for missing tools (yt-dlp, FFmpeg and whisper.cpp) and downloads the [multilingual small model](https://huggingface.co/ggerganov/whisper.cpp/blob/main/ggml-small.bin) if missing (about 465 MiB). It verifies SHA-256 and preserves any existing file that fails verification.

## Ask your first question

Give the assistant access to local commands and the transcript folder on your Mac. Start a new conversation and include the absolute path to `examples/demo.srt` with one of these prompts.

- **Codex** — `Use $video-transcript to tell me why the departure time changed. Cite the timestamp.`
- **Claude Code** — `/video-transcript Why did the departure time change? Cite the timestamp.`

The answer should mention **[00:04]** and the afternoon thunderstorms that prompted a 7 a.m. start. For a real video, include the URL and your question. Keep the `?p=2` part for a specific Bilibili episode. To prepare transcripts without a summary, tell Dot or your assistant once per conversation:

> When I send just a Bilibili or YouTube link, use video-transcript and confirm when ready. Wait for my question, then read the relevant passages and cite timestamps.

## Install from Terminal

From the extracted folder, choose one command. For an offline build replace `--setup` with `--offline`. Use `zsh install.command --check` for a read-only preflight.

| Target | Command |
| --- | --- |
| [Codex](https://developers.openai.com/codex/skills/) | `zsh install.command --target codex --setup` |
| [Claude Code](https://code.claude.com/docs/en/skills) | `zsh install.command --target claude --setup` |
| Standalone CLI | `zsh install.command --target cli --setup` |
| Other [Agent Skills](https://agentskills.io/specification) hosts | `zsh install.command --skills-dir "$HOME/other-host/skills" --setup` (replace the parent directory) |

For the standalone CLI, run `~/.local/bin/read-video --file examples/demo.srt`. The default output is JSON. For online videos it tries platform captions first. Use `--agent` (legacy alias `--dot`) to print only the TXT path on stdout and fetch audio directly when a download is needed. Transcript quality warnings are printed to stderr, including on cache hits; a warning does not itself mean transcription failed. All modes share the cache. For more options use `~/.local/bin/read-video --help`.

## Privacy and limitations

The archive under `~/Movies/VideoTranscript/` contains TXT, Markdown, a hidden cache record, timed SRT when available and audio when obtained. The CLI processes speech locally. Reading transcripts through an assistant may send text to its model. The Mac must stay accessible for local follow-ups. For private offline use, run the CLI with `--offline` and keep the files out of the assistant.

Only process content you have permission to use. Platform restrictions, login requirements, missing audio tracks and live streams may prevent downloads. Try a local file with `--file`. Transcription may contain errors and cannot describe silent visuals.

## Update or remove

Run the installer again for the same target to upgrade. To uninstall, move the installed files below to the Trash. Your transcripts, model, shared dependencies and backups remain.

- Codex installs in `~/.agents/skills/video-transcript`. An explicit `CODEX_HOME` takes priority. Existing `~/.codex/skills/video-transcript` installs are upgraded in place if the new location is absent.
- Claude Code uses `${CLAUDE_CONFIG_DIR:-$HOME/.claude}/skills/video-transcript`. Each skill backup goes into `skill-backups` next to its skills parent directory.
- The CLI uses `~/.local/bin/read-video` and `~/.local/libexec/video-transcript/`. Backups go to `~/.local/video-transcript-backups/`. The installer leaves shell startup files unchanged.

The [MIT license](LICENSE) covers this project's code. Tools, models and media retain their respective licenses.
