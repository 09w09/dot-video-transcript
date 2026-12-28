# 命令行与故障排查

[返回首页](../README.md)

## 常用命令

```sh
CLI="${CODEX_HOME:-$HOME/.codex}/skills/video-transcript/scripts/read-video"
"$CLI" --help
"$CLI" --check
```

把 `URL` 替换为有权处理的完整视频地址，`FILE` 替换为本地文件路径。路径和链接都要保留引号。

```sh
"$CLI" --dot --link "$URL"
"$CLI" --link "$URL" --offline
"$CLI" --file "$FILE" --lang zh
"$CLI" --file "$FILE" --link "$URL"
"$CLI" --link "$URL" --transcribe --offline
```

| 选项 | 行为 |
| --- | --- |
| `--dot` | 仅向标准输出写入 TXT 绝对路径，错误写入标准错误。需要上网时直接取音轨转写。省略时优先尝试平台字幕，返回 JSON 和进度信息。 |
| `--offline` | 禁止联网。找不到对应文稿或本地字幕时以非零状态退出。与旧参数 `--authorized-online` 同用时仍以离线为准。 |
| `--transcribe` | 跳过文稿和字幕，优先复用归档音频。没有音频且允许联网时重新下载。 |
| `--file` | 导入本地音视频或 SRT、VTT、TXT、JSON 字幕，始终离线。与链接并用时优先导入指定文件，建立新的关联，旧稿不覆盖。 |
| `--folder` | 指定本地字幕搜索目录，默认当前目录。可按 `视频ID.srt`、`标题 [视频ID] P2.vtt` 等命名。 |
| `--output` | 指定独立文稿库。下次查询也要指向该目录。 |
| `--lang` | 指定原音语言，支持 auto、zh、en、ja、ko。更改语言后需要重新识别时加 `--transcribe`。 |
| `--model` | 指定 whisper.cpp 可用的本机 GGML 模型。可与 `--check` 一起检查。 |

JSON 中的 `cached` 表示这次命中了文稿，`method` 记录原稿的生成方式。TXT 没有时间信息时按段号引用。只有起点的文本会按下一段起点推算结束时间，末段加 3 秒。Whisper 和 B 站 JSON 均可导入。

## 常见问题

**找不到命令或模型**

工具在 `/opt/homebrew/bin`、`/usr/local/bin`、`/usr/bin` 查找依赖。可运行 `brew install yt-dlp ffmpeg whisper.cpp`。默认模型为 `~/.cache/whisper/ggml-small.bin`。`--check` 检查工具和模型文件头，完整安装使用 [SHA-256](../setup.zsh) 校验默认模型。离线安装不会下载任何模型。

**只有 XML 弹幕或没有可用字幕**

弹幕不能当逐字稿。Dot 模式直接处理声音。普通模式先尝试平台字幕，取不到时改用独立音轨。遇到平台限制、没有独立音轨或音轨超过 512 MiB 时可传入本地文件。短链接 `b23.tv` 需要先展开。YouTube 支持 watch、youtu.be 和 Shorts 等单视频地址。

**助手找不到技能或不能写入**

确认安装和运行使用同一个 `CODEX_HOME`。若从 GitHub 仅安装了 `video-transcript/` 子目录，在该目录运行 `zsh scripts/build.zsh` 即可本机编译，依赖另装。需要写入文稿时，允许助手访问对应目录，或用 `--output` 指向有权限的位置。

**想强制重听**

用原链接加 `--transcribe`。仅用已归档音轨时同时加 `--offline`。工具会创建新稿并保留旧文件，后续匹配优先使用最新的有效稿。
