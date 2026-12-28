# Dot Video Transcript · 让 Dot 直接读视频

[下载稳定版本](https://github.com/09w09/dot-video-transcript/releases/latest) · [自动化测试](https://github.com/09w09/dot-video-transcript/actions)

一个为 ChatGPT Dot 设计的 macOS 本地视频转录 Skill。把 B 站或 YouTube 视频链接发给 Dot，由 Mac 上的 Whisper 完成转录，再在原对话中围绕视频内容提问。也支持导入本地音视频和字幕。

[English](README.en.md) · [命令行与故障排查](docs/cli.md) · [开发与测试](CONTRIBUTING.md) · [MIT](LICENSE)

## 为什么做这个项目？

看技术视频时，遇到不懂的内容，我想直接问 Dot，而不是每次手动下载音频、转写、上传逐字稿，或者另开一个 Codex 任务。

这个项目把这些重复操作封装成本机工具：

```text
视频链接 → Dot 调用本机 Skill → yt-dlp / FFmpeg / Whisper
        → 保存逐字稿（缓存复用）→ Dot 按需读取原文并回答
```

- **直接在 Dot 对话里使用**：不必每次新建 Codex 编程任务。
- **本地转录**：无需为 Whisper 转录购买 API 或第三方积分，也不需要租服务器。
- **一次转录，多次追问**：历史文稿优先复用，回答可引用原文和时间码。
- **按需读取**：仅备稿时不让模型提前阅读整篇逐字稿。

设计目的是减少重复执行与不必要的模型上下文消耗。Dot 的本机工具调用和 AI 问答仍受所在平台的权限与用量规则约束；本项目不保证免除任何平台额度。

## 先安装，再在 Dot 中使用

### 1. 在 Mac 安装

1. 在[最新版本发布页](https://github.com/09w09/dot-video-transcript/releases/latest)的 Assets 中下载 ZIP，解压后双击 `install.command`。若无法双击，在「终端」输入 `zsh `（末尾留空格），将该文件拖进窗口后按回车。
2. 选 **1 Codex**（安装到兼容的本机技能目录，Dot 有本机访问权限时也可调用，不需要启动 Codex 对话），输入 `y` 完整安装。
3. 看到 **✓ 离线示例通过** 和 **✓ 已安装** 后，记下安装器显示的技能目录。

需要 macOS 和 Swift。若提示缺少编译器，运行 `xcode-select --install`，安装完成后重试。

| 选择 | 需要什么 | 可以做什么 |
| --- | --- | --- |
| 离线安装 | 只需 Swift | 导入 SRT、VTT、TXT 或 JSON。也可使用已经装好的语音工具 |
| 完整安装 | 缺少工具时需要 [Homebrew](https://brew.sh/) | 补装 yt-dlp、FFmpeg、whisper.cpp，下载并校验缺少的 [Whisper small 多语言模型](https://huggingface.co/ggerganov/whisper.cpp/blob/main/ggml-small.bin)（约 465 MiB） |

两种方式都在本机编译。安装方式不限制以后联网，处理私密资料时可用 `--offline`。安装器不会修改 shell 配置或覆盖校验失败的模型。

### 2. 让 Dot 连接本机

参照 [Dot 的电脑连接说明](https://learn.chatgpt.com/docs/dots/computers-and-apps)，在支持连接本地电脑的 ChatGPT 桌面端配置 Dot 的 Mac 访问。确保 Dot 能在这台 Mac 上执行本地命令、读取已安装技能及文稿目录。若当前账号、客户端不支持本地执行，则无法仅靠安装本项目让 Dot 使用 Mac。

打开 Dot 对话，第一次发送以下提示：

> 请在我的 Mac 上识别并调用已安装的 video-transcript 本地技能。以后我单独发 B 站或 YouTube 单条视频链接时，只准备带时间码的逐字稿，确认可以提问即可。等我提问，再按需读取原文并引用对应时间码。优先复用历史文稿，不要新建 Codex 任务。

如无法自动识别，提供安装器显示的 `SKILL.md` 绝对路径（默认在 `~/.agents/skills/video-transcript/`，旧版可能位于 `~/.codex/skills/video-transcript/`）。

### 3. 发链接、开始提问

发送你有权处理的视频链接。Dot 确认文稿就绪后，可以继续问：

- 这个视频的核心观点是什么？
- 作者为什么得出这个结论？请引用原话和时间码。
- 解释一下 03:25 提到的技术概念。

B 站分 P 视频请保留 `?p=2`。播放进度和分享参数不影响缓存，不同分 P 分开保存。

首次可用解压目录中的 [示例字幕](examples/demo.srt) 测试：请 Dot 调用技能处理该文件并回答「他们为什么改了出发时间？」预期答案是 **[00:04] 下午有雷雨，所以改到早上七点出发。** 不需要联网下载视频或使用 Whisper 模型。

## 兼容其他助手和独立命令行

也可以在 Codex、Claude Code 或其他具备本机执行能力的兼容助手中使用。以下是终端安装方式：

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

Codex 示例：`用 $video-transcript 处理这条视频，列出三个要点和时间码。`

Claude Code 示例：`/video-transcript 总结这个视频，附时间码。`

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
