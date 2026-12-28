# Video Transcript

在 Mac 上把 B 站、YouTube 视频或本地音视频转成逐字稿，交给 Dot 或 Codex 按时间码回答问题。可以独立使用命令行。

[English](README.en.md) · [命令行与故障排查](docs/cli.md) · [开发与测试](CONTRIBUTING.md) · [MIT](LICENSE)

> **你**　发一条视频链接
>
> **Dot**　本机文稿已就绪，可以提问了。
>
> **你**　他们为什么改了出发时间？
>
> **Dot**　[00:04] 下午有雷雨，所以改到早上七点出发。

这是用仓库里的[虚构字幕](examples/demo.srt)演示的问答。你可以先用它试跑，无需下载模型。

## 它会做什么

- **首次取稿**　优先找本机资料。Dot 模式需要联网时，yt-dlp 一次获取独立音轨和标题，FFmpeg 处理音频，whisper.cpp 在本机听写。
- **再发同一条链接**　直接复用文稿。播放进度和分享参数不影响命中，B 站不同分 P 分开保存。
- **继续追问**　命令只向助手返回 TXT 路径。助手按需读相关段落，取稿时不会主动发附件或总结。全文总结、全文翻译仍需阅读整篇。

## 安装

需要 macOS 和 Swift 编译器。没有 Apple 命令行工具时，先运行 `xcode-select --install` 并等安装完成。完整语音转写还需要 [Homebrew](https://brew.sh/) 或已安装的命令行依赖。

下载仓库 ZIP 并解压。在终端输入 `cd `，把解压后的文件夹拖到终端，回车。下面两种方式选一种。

**完整安装**，适合视频链接和本地音视频

```sh
zsh install.command --setup
```

这会通过 Homebrew 补装缺少的 yt-dlp、FFmpeg 和 [whisper.cpp](https://formulae.brew.sh/formula/whisper.cpp)，下载并校验 [Whisper small 多语言模型](https://huggingface.co/ggerganov/whisper.cpp/blob/main/ggml-small.bin)（约 465 MiB）。已有模型通过校验即可复用，校验失败时保留原文件。

**离线安装**，适合先试用字幕，或已自行准备好依赖的用户

```sh
zsh install.command
```

只编译和安装技能。缺少转写依赖时会列出提示，仍能导入本地字幕。两种方式都支持 `CODEX_HOME`，默认只在 `~/.codex/skills/video-transcript/` 中安装 `SKILL.md` 和 `scripts/read-video`。

## 先试一条

在解压后的目录中运行以下命令。测试只读取示例字幕，在临时目录生成文稿。

```sh
CLI="${CODEX_HOME:-$HOME/.codex}/skills/video-transcript/scripts/read-video"
demo=$(mktemp -d)
"$CLI" --dot --offline --file examples/demo.srt --output "$demo"
```

成功后终端只打印一行以 `transcript.txt` 结尾的路径。重复执行最后一行，应该得到同一路径。

## 在 Dot 或 Codex 中提问

让助手连接安装了技能的 Mac，允许其运行本地命令并访问文稿目录。若没有发现新技能，重新打开应用或新建对话。把这段约定发给助手一次。

> 以后我单独发 B 站或 YouTube 视频链接时，请用 video-transcript 技能的 --dot 模式取稿，把文稿作为本对话的问答资料。取稿时只确认是否就绪，不发文件、路径或总结。等我提问再按需查原文，回答时附上时间码。如果我要求导入 Dot，只有确认导入的副本可读后才说已导入。

接着发送你有权处理的单条视频链接。B 站请用完整视频地址，分 P 保留 `?p=2`。可以继续问「他在 03:20 前后说了什么？」或「列出每个建议，附上时间码」。

## 文件与隐私

默认保存在 `~/Movies/VideoTranscript/视频标题/`，同名新稿会另建目录。

| 文件 | 用途 |
| --- | --- |
| `transcript.txt` | 按时间或段号检索的原文 |
| `transcript.md` | 有来源链接和时间码时可以跳回原视频 |
| `transcript.srt` | 带时间的稿件可用于字幕编辑 |
| `audio.m4a` | 有可用音轨时保留，方便回听和重新听写 |
| `.record.json` | 本地缓存索引，含来源及路径，建议保留 |

Swift 工具不会把音频或文稿上传到 Dot。联网取稿会访问视频平台。通过助手阅读文稿会把所读内容交给相应模型处理，具体取决于宿主服务。只保留本机引用时，追问需要 Mac 在线且助手仍有访问权限。处理敏感材料可只在终端使用 `--offline`。

仅处理有权使用的内容。工具不读取浏览器 Cookie，不支持受限视频、直播或整套播放列表。平台可能限制下载，尤其是需要登录或额外脚本环境的 YouTube 视频。可改用本地文件。自动转录可能有错漏，无法识别仅在画面中出现的信息。

## 更新与卸载

在新版本目录重复安装即可。上一版技能自动备份到 `${CODEX_HOME:-$HOME/.codex}/skill-backups/`。卸载时将技能目录移到废纸篓即可。文稿、模型、备份和共享的命令行工具会保留。

本仓库的代码使用 [MIT 许可证](LICENSE)。外部程序、模型和用户提供的内容各自适用其原有许可。
