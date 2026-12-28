# Dot Video Transcript · Local video Q&A for Dot

[Download the latest release](https://github.com/09w09/dot-video-transcript/releases/latest) · [Automated tests](https://github.com/09w09/dot-video-transcript/actions)

A macOS Agent Skill designed for ChatGPT Dot. Send a Bilibili or YouTube video link to Dot, transcribe speech with Whisper on your Mac, then ask questions about the transcript in the same conversation. Local recordings and subtitle files are supported too.

[中文](README.md) · [CLI guide in Chinese](docs/cli.md) · [Contributing](CONTRIBUTING.md) · [MIT](LICENSE)

## Why this project?

When I watch technical videos, I want to ask Dot about something I don't understand without manually downloading audio, transcribing it, uploading the text, or opening a separate Codex task each time.

```text
Video URL → Dot calls the local Skill → yt-dlp / FFmpeg / Whisper
          → saved transcript (reusable cache) → Dot reads relevant passages
```

- **Stay in Dot:** no separate Codex coding task for each video.
- **Local transcription:** no paid transcription API, third-party credits, or rented server required.
- **Transcribe once, ask repeatedly:** reuse saved transcripts and cite timestamps.
- **Read on demand:** prepare a transcript without loading its entire contents into the conversation.

The goal is to reduce repeated work and unnecessary model context. Dot's local execution and AI answers remain subject to applicable platform permissions and usage limits; this project does not guarantee exemption from any usage quota.

## Get started with Dot

### 1. Install on your Mac

1. Download the ZIP from Assets on the [latest release page](https://github.com/09w09/dot-video-transcript/releases/latest), extract it and double-click `install.command`. Alternatively, type `zsh ` in Terminal, drag the file into the window and press Return.
2. Choose **1** for Codex (a compatible local skill directory; Dot can use it if it has local access, without opening a Codex conversation). Type `y` for full setup.
3. Look for `✓ 离线示例通过` and `✓ 已安装` and note the displayed installation path. Installer prompts, CLI diagnostics and skill instructions are in Chinese.

You need macOS and Swift. If missing, run `xcode-select --install`, wait for Apple's command line tools to finish installing, then rerun the installer.

An offline build can import SRT, VTT, TXT and supported JSON files with no model or Homebrew. It can also use existing speech tools. Full setup uses [Homebrew](https://brew.sh/) for missing tools (yt-dlp, FFmpeg and whisper.cpp) and downloads the [multilingual small model](https://huggingface.co/ggerganov/whisper.cpp/blob/main/ggml-small.bin) if missing (about 465 MiB). It verifies SHA-256 and preserves any existing file that fails verification.

### 2. Connect Dot to your Mac

Follow the [Dot computer access guide](https://learn.chatgpt.com/docs/dots/computers-and-apps). In a supported ChatGPT desktop setup, connect Dot to your Mac and allow it to run local commands and read the installed skill and transcript folder. If local execution is unavailable for your account or client, installing this project alone will not make your Mac accessible to Dot.

In the Dot conversation, send this instruction:

> Use my installed video-transcript skill on my Mac. When I send only a Bilibili or YouTube video link, prepare the transcript with timestamps and confirm when ready. Wait for my question, then read relevant passages and cite timestamps. Reuse existing transcripts and do not create a separate Codex task.

If Dot cannot discover the skill, provide the absolute path to the installed `SKILL.md` shown by the installer (normally under `~/.agents/skills/video-transcript/`, or `~/.codex/skills/video-transcript/` for legacy installations).

### 3. Send a link and ask questions

Send a video URL you have permission to process. Once Dot confirms the transcript is ready, ask questions such as:

- What are the key points?
- Why did the speaker reach that conclusion? Quote the relevant passage and timestamp.
- Explain the technical concept mentioned at 03:25.

Keep `?p=2` for a specific Bilibili episode. Playback timestamps and sharing parameters do not affect cache reuse; individual episodes are saved separately.

For a first offline test, ask Dot to process the extracted [sample subtitle](examples/demo.srt) and explain why the departure time changed. The expected answer cites **[00:04]**: afternoon thunderstorms prompted a 7 a.m. start. No video download or Whisper model is needed for this test.

## Other assistants and the standalone CLI

Codex, Claude Code and other compatible assistants with local execution can use the same skill. Install from Terminal:

From the extracted folder, choose one command. For an offline build replace `--setup` with `--offline`. Use `zsh install.command --check` for a read-only preflight.

| Target | Command |
| --- | --- |
| [Codex](https://developers.openai.com/codex/skills/) | `zsh install.command --target codex --setup` |
| [Claude Code](https://code.claude.com/docs/en/skills) | `zsh install.command --target claude --setup` |
| Standalone CLI | `zsh install.command --target cli --setup` |
| Other [Agent Skills](https://agentskills.io/specification) hosts | `zsh install.command --skills-dir "$HOME/other-host/skills" --setup` (replace the parent directory) |

For the standalone CLI, run `~/.local/bin/read-video --file examples/demo.srt`. The default output is JSON. For online videos it tries platform captions first. Use `--agent` (legacy alias `--dot`) to print only the TXT path on stdout and fetch audio directly when a download is needed. Transcript quality warnings are printed to stderr, including on cache hits; a warning does not itself mean transcription failed. All modes share the cache. For more options use `~/.local/bin/read-video --help`.

- **Codex** — `Use $video-transcript to summarize this video with timestamps.`
- **Claude Code** — `/video-transcript Summarize this video with timestamps.`

## Privacy and limitations

The archive under `~/Movies/VideoTranscript/` contains TXT, Markdown, a hidden cache record, timed SRT when available and audio when obtained. The CLI processes speech locally. Reading transcripts through an assistant may send text to its model. The Mac must stay accessible for local follow-ups. For private offline use, run the CLI with `--offline` and keep the files out of the assistant.

Only process content you have permission to use. Platform restrictions, login requirements, missing audio tracks and live streams may prevent downloads. Try a local file with `--file`. Transcription may contain errors and cannot describe silent visuals.

## Update or remove

Run the installer again for the same target to upgrade. To uninstall, move the installed files below to the Trash. Your transcripts, model, shared dependencies and backups remain.

- Codex installs in `~/.agents/skills/video-transcript`. An explicit `CODEX_HOME` takes priority. Existing `~/.codex/skills/video-transcript` installs are upgraded in place if the new location is absent.
- Claude Code uses `${CLAUDE_CONFIG_DIR:-$HOME/.claude}/skills/video-transcript`. Each skill backup goes into `skill-backups` next to its skills parent directory.
- The CLI uses `~/.local/bin/read-video` and `~/.local/libexec/video-transcript/`. Backups go to `~/.local/video-transcript-backups/`. The installer leaves shell startup files unchanged.

The [MIT license](LICENSE) covers this project's code. Tools, models and media retain their respective licenses.
