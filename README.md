# Video Transcript · Mac 视频逐字稿

[下载稳定版本](https://github.com/09w09/video-transcript/releases/latest) · [自动化测试](https://github.com/09w09/video-transcript/actions)

把 B 站、YouTube 单条视频、本地录音或字幕转成可检索的逐字稿。可以在 Codex、Claude Code 等助手里按时间码追问，也可以单独在终端使用。

[English](README.en.md) · [命令行与故障排查](docs/cli.md) · [开发与测试](CONTRIBUTING.md) · [MIT](LICENSE)

## 第一次使用

1. 下载仓库 ZIP，解压后双击 `install.command`。若无法双击启动，在「终端」输入 `zsh `（末尾留空格），把 `install.command` 拖进去，按回车。
2. 选 **1 Codex**、**2 Claude Code** 或 **3 独立命令行**。想先试用就按回车选择离线安装。要转写视频或录音，输入 `y` 完整安装。
3. 看到 **✓ 离线示例通过** 和 **✓ 已安装** 就可以开始了。安装器会用[示例字幕](examples/demo.srt)实际生成文稿，检查后清理临时文件。

需要 macOS 和 Swift。若提示缺少编译器，在终端运行 `xcode-select --install`，等安装完成后重新打开安装器。

| 选择 | 需要什么 | 可以做什么 |
| --- | --- | --- |
| 离线安装 | 只需 Swift | 导入 SRT、VTT、TXT 或 JSON。也可使用已经装好的语音工具 |
| 完整安装 | 缺少工具时需要 [Homebrew](https://brew.sh/) | 补装 yt-dlp、FFmpeg、whisper.cpp，下载并校验缺少的 [Whisper small 多语言模型](https://huggingface.co/ggerganov/whisper.cpp/blob/main/ggml-small.bin)（约 465 MiB） |

两种方式都在本机编译。安装方式不限制以后联网，处理私密资料时可用 `--offline`。安装器不会修改 shell 配置或覆盖校验失败的模型。

## 试试第一条提问

在助手里新建对话，把解压目录中的 `examples/demo.srt` 拖进去，或提供本机绝对路径。让助手在这台 Mac 上运行工具并读取文稿。

- **Codex**　`用 $video-transcript 处理这份字幕。他们为什么改了出发时间？请附时间码。`
- **Claude Code**　`/video-transcript 他们为什么改了出发时间？请附时间码。`（附上文件路径）

示例中的答案是 **[00:04] 下午有雷雨，所以改到早上七点出发。** 这一步不需要模型、视频平台账号或下载音频。

完整安装后，可以直接发「用 video-transcript 总结这段视频，列出三个要点和时间码」，附上你有权处理的视频链接。B 站分 P 请保留 `?p=2`。再次提问会复用文稿，播放进度和分享参数不影响缓存，不同分 P 分开保存。

如果你想让 Dot 或其他助手收到单条链接时只备稿，可以先在对话中约定：

> 以后我单独发 B 站或 YouTube 链接时，请用 video-transcript 取稿，只确认是否就绪。等我提问再按原文回答并引用时间码。

## 用终端安装

在仓库根目录按需选择一条命令。想先检查环境可运行 `zsh install.command --check`。把 `--setup` 换成 `--offline` 即可跳过依赖安装和下载。

| 目标 | 完整安装命令 |
| --- | --- |
| [Codex](https://developers.openai.com/codex/skills/) | `zsh install.command --target codex --setup` |
| [Claude Code](https://code.claude.com/docs/en/skills) | `zsh install.command --target claude --setup` |
| 独立命令行 | `zsh install.command --target cli --setup` |
| 其他兼容 [Agent Skills](https://agentskills.io/specification) 的助手 | `zsh install.command --skills-dir "$HOME/其他助手/skills" --setup`，替换为实际技能父目录 |

**独立命令行**无需安装任何助手。在仓库根目录试试：

```sh
~/.local/bin/read-video --file examples/demo.srt
```

默认返回 JSON，`txt` 是逐字稿路径。加 `--agent` 只向标准输出写 TXT 绝对路径，质量警告写标准错误，兼容原来的 `--dot`。更多示例见[命令行指南](docs/cli.md)。

## 文件与隐私

默认保存在 `~/Movies/VideoTranscript/视频标题/`，同名新稿会另建目录。各助手与独立命令行共享本机文稿库和默认模型。

| 文件 | 用途 |
| --- | --- |
| `transcript.txt` | 按时间或段号检索的原文 |
| `transcript.md` | 有来源链接和时间码时可以跳回原视频 |
| `transcript.srt` | 带时间的稿件可用于字幕编辑 |
| `audio.m4a` | 有可用音轨时保留，方便回听和重新听写 |
| `.record.json` | 本地缓存索引，含来源及路径，建议保留 |

Swift 工具在本机处理语音，不向助手上传音频或文稿。联网取稿会访问视频平台。使用助手阅读文稿时，所读内容可能交给相应模型处理。本机文稿需要 Mac 在线且助手仍有访问权限。敏感材料可以单独在终端用 `--offline` 处理。

仅处理有权使用的内容。工具不读取浏览器 Cookie，不支持受限视频、直播或整套播放列表。平台可能限制下载，尤其是需要登录或额外脚本环境的 YouTube 视频。可改用本地文件。自动转录可能有错漏，无法识别仅在画面中出现的信息。

## 更新与卸载

在新版本目录选择同一目标重新安装即可。安装器会备份上一版，保留已有文稿。各平台目录、卸载和排错方式见[安装位置与卸载](docs/cli.md#安装位置与卸载)。

本仓库的代码使用 [MIT 许可证](LICENSE)。外部程序、模型和用户提供的内容各自适用其原有许可。
