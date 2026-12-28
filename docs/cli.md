# 命令行与故障排查

[返回首页](../README.md)

## 安装位置与卸载

从仓库根目录运行 `zsh install.command --help` 查看选项。无参数且连接交互终端时会显示向导。非交互调用默认离线安装到 Codex。指定目标但省略安装模式时也默认离线。

| 目标 | 默认安装位置 |
| --- | --- |
| `--target codex` | `~/.agents/skills/video-transcript/` |
| `--target claude` | `~/.claude/skills/video-transcript/` |
| `--skills-dir DIR` | `DIR/video-transcript/`，DIR 必须为绝对路径 |
| `--target cli` | `~/.local/bin/read-video` 指向 `~/.local/libexec/video-transcript/read-video` |

设置 `CODEX_HOME` 时优先使用其下的 `skills/`。未设置时，如果新位置还没有技能且旧位置 `~/.codex/skills/video-transcript/` 已安装，继续在旧位置升级。Claude Code 可通过 `CLAUDE_CONFIG_DIR` 更改配置根目录。设置这些变量时请使用绝对路径。安装多个目标可分别运行安装器，无需重复下载模型。

在新版本目录用相同选项重新安装即可更新。技能只包含 `SKILL.md` 和 `scripts/read-video`，上一版放在与技能父目录同级的 `skill-backups/`。独立命令行的备份在 `~/.local/video-transcript-backups/`。

卸载时将对应的技能目录移到废纸篓。独立命令行请同时移除上表中的命令链接和 `~/.local/libexec/video-transcript/`。文稿、模型、备份和共享依赖会保留。

## 常用命令

以下示例使用独立命令行。若仅安装了技能，把 `CLI` 设为安装完成时显示的 `scripts/read-video` 绝对路径即可。

```sh
CLI="$HOME/.local/bin/read-video"
"$CLI" --help
"$CLI" --check
"$CLI" --file examples/demo.srt
```

可以直接使用绝对路径。希望在当前终端直接输入 `read-video` 时，可运行 `export PATH="$HOME/.local/bin:$PATH"`。

把 `URL` 替换为有权处理的完整视频地址，`FILE` 替换为本地文件路径。路径和链接都要保留引号。

```sh
"$CLI" --agent --link "$URL"
"$CLI" --link "$URL" --offline
"$CLI" --file "$FILE" --lang zh
"$CLI" --file "$FILE" --link "$URL"
"$CLI" --link "$URL" --transcribe --offline
```

| 选项 | 行为 |
| --- | --- |
| `--agent`（兼容 `--dot`） | 仅向标准输出写入 TXT 绝对路径，警告和错误写入标准错误（有质量警告时仍可能成功）。缓存命中也会重放质量警告。需要上网时直接取音轨转写。省略时优先尝试平台字幕，向标准输出写 JSON，向标准错误写进度。 |
| `--offline` | 禁止联网。找不到对应文稿或本地字幕时以非零状态退出。与旧参数 `--authorized-online` 同用时仍以离线为准。 |
| `--transcribe` | 跳过文稿和字幕，优先复用归档音频。没有音频且允许联网时重新下载。 |
| `--file` | 导入本地音视频或 SRT、VTT、TXT、JSON 字幕，始终离线。与链接并用时优先导入指定文件，建立新的关联，旧稿不覆盖。 |
| `--folder` | 指定本地字幕搜索目录，默认当前目录。可按 `视频ID.srt`、`标题 [视频ID] P2.vtt` 等命名。 |
| `--output` | 指定独立文稿库。下次查询也要指向该目录。 |
| `--lang` | 指定原音语言，支持 auto、zh、en、ja、ko。更改语言后需要重新识别时加 `--transcribe`。 |
| `--model` | 指定 whisper.cpp 可用的本机 GGML 模型。可与 `--check` 一起检查。 |

JSON 中的 `cached` 表示这次命中了文稿，`method` 记录原稿的生成方式。TXT 没有时间信息时按段号引用。只有起点的文本会按下一段起点推算结束时间，末段加 3 秒。Whisper 和 B 站 JSON 均可导入。

## 常见问题

**首次安装前想确认缺什么**

在仓库根目录执行 `zsh install.command --check`，只检查 Swift、工具和默认模型的完整校验值。缺少任何完整安装依赖时返回非零，仍可按提示离线安装。安装后的 `"$CLI" --check` 则按字幕、本地语音和在线音轨三种用途列出依赖情况，不测试视频平台的实际可访问性。

**找不到命令或模型**

工具在 `/opt/homebrew/bin`、`/usr/local/bin`、`/usr/bin` 查找依赖。可运行 `brew install yt-dlp ffmpeg whisper.cpp`。默认模型为 `~/.cache/whisper/ggml-small.bin`。`--check` 检查工具和模型文件头，完整安装使用 [SHA-256](../setup.zsh) 校验默认模型。离线安装不会下载任何模型。

**只有 XML 弹幕或没有可用字幕**

弹幕不能当逐字稿。助手模式直接处理声音。普通模式先尝试平台字幕，取不到时改用独立音轨。遇到平台限制、没有独立音轨或音轨超过 512 MiB 时可传入本地文件。短链接 `b23.tv` 需要先展开。YouTube 支持 watch、youtu.be 和 Shorts 等单视频地址。

**助手找不到技能或不能写入**

确认安装位置与当前助手的技能目录一致。若刚安装，开启新对话并直接指定技能名称。若从 GitHub 仅安装了 `video-transcript/` 子目录，在该目录运行 `zsh scripts/build.zsh` 即可本机编译，依赖另装。需要写入文稿时，允许助手访问对应目录，或用 `--output` 指向有权限的位置。

**想强制重听**

用原链接加 `--transcribe`。仅用已归档音轨时同时加 `--offline`。工具会创建新稿并保留旧文件，后续匹配优先使用最新的有效稿。
