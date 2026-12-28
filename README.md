# Dot Video Transcript

**让 ChatGPT Dot 读懂视频，而不必手动下载、转录和上传。**

一个专为 ChatGPT Dot 设计的跨平台 Skill。支持 macOS、Linux（含 Dot 云电脑）和 Windows（待实机验证），统一使用 Python、yt-dlp、FFmpeg 和 whisper.cpp，无需 Swift、Xcode 或付费语音转写 API。

[English](README.en.md) · [命令行与排错](docs/cli.md) · [开发与测试](CONTRIBUTING.md) · [MIT License](LICENSE)

## 它解决什么问题？

看技术视频时，把不懂的内容交给 Dot 解释。你只需要发送视频链接，Dot 在选定电脑上准备带时间码的逐字稿，之后即可按原文提问。

```text
视频链接 → Dot 调用 Skill → 获取音轨 → 本机 Whisper 转录
                         → 保存逐字稿 → Dot 按需检索、回答
```

- 不必每次新建 Codex 编程任务。
- 一次转录，多次问答；同一视频再次发送时，优先复用新版缓存。
- 转录运行在所选电脑上，不调用付费语音识别 API。
- 支持 B 站（含分 P）、YouTube 单条视频、本地音视频与字幕；抖音属于实验性支持。

## 选择在哪里运行

| 运行位置 | 适合场景 | 实测状态 |
|---|---|---|
| macOS 本机 | 已连接 Mac，追求较快转写 | ✅ 真机通过 |
| Dot 云电脑（Linux） | 不想依赖自己的 Mac 在线 | ✅ 真机通过 |
| 其他 Linux 电脑 | 已获准执行命令的 Linux 环境 | Linux 核心已验证 |
| Windows | Windows 本机运行 | 代码已适配，实机未验证 |

云端模式不需要连接自己的 Mac。两种模式都要求 Dot 在目标电脑上拥有执行命令、访问技能和文稿目录的权限。云电脑的文件保存时间取决于 Dot 环境；不同电脑的文稿不会自动同步。**无需新建 Codex 任务不等于保证不消耗任何 ChatGPT 用量**。

### 路径一：在 Dot 云电脑使用（不连接本机）

把本仓库地址发给 Dot，并明确说明：

> 请在你自己的 Linux 云电脑上安装 dot-video-transcript Skill，检查并补齐依赖。不要连接我的 Mac，也不要新建 Codex 任务。安装后直接用此 Skill 处理我发送的视频链接。

Dot 需要在云电脑执行下面的安装流程，并使用该环境可写、可复用的技能和文稿目录。如果运行环境不提供持久目录或必要权限，应明确说明，不应假装安装成功。云电脑无管理员权限时，可以使用用户空间可执行程序，配置其绝对路径（见[命令行指南](docs/cli.md)）。

### 路径二：在个人电脑使用

在你希望执行转录的电脑上安装此 Skill，然后让 Dot 按官方方式连接这台电脑。首次连接需要适用的账号、客户端和用户授权；安装本项目不会自动建立连接。

## 安装 Skill

**要求 Python 3.10 或更高版本。** 从 [main 源码 ZIP](https://github.com/09w09/dot-video-transcript/archive/refs/heads/main.zip) 下载并解压，或运行：

```sh
git clone https://github.com/09w09/dot-video-transcript.git
cd dot-video-transcript
```

先安装外部依赖（如果只导入已有字幕，可跳过）。

| 工具 | 用途 | 安装来源 |
|---|---|---|
| yt-dlp | 获取获准处理的在线视频音轨 | [官方安装方法](https://github.com/yt-dlp/yt-dlp#installation) |
| FFmpeg | 音轨提取、格式转换 | [官方下载](https://ffmpeg.org/download.html) |
| whisper.cpp | 本地语音识别 | [官方项目及 Releases](https://github.com/ggml-org/whisper.cpp/releases) |

**macOS（Homebrew）**

```sh
brew install python yt-dlp ffmpeg whisper-cpp
python3 install.py --setup
```

**Linux**

若已安装 Python，使用适合发行版的软件包管理器安装 FFmpeg、yt-dlp 和 whisper.cpp，或从官方源码构建 whisper-cli。在无 sudo 权限的 Dot 云电脑上，可使用用户空间安装和绝对路径配置，不需要管理员权限。

```sh
python3 install.py --setup
```

**Windows（PowerShell，尚未实机验证）**

安装 Python、yt-dlp、FFmpeg 和 whisper.cpp 的 Windows 版本，把包含可执行文件的目录加入 PATH。

```powershell
python install.py --setup
```

`--setup` **检查已有依赖并下载、校验 Whisper small 多语言模型**（约 465 MiB），不会自动安装缺少的三个外部程序。若已有其他 GGML 模型，选择 `--offline` 安装，配置 `VIDEO_TRANSCRIPT_MODEL` 或使用 `--model`。

| 安装方式 | 行为 |
|---|---|
| `--setup` | 检查工具、下载校验默认模型、安装 Skill |
| `--offline`（默认） | 安装 Skill，并运行内置离线字幕示例；不联网下载依赖 |
| `--check` | 仅检查依赖，不安装 |
| `--skills-dir <绝对路径>` | 指定 Dot 可发现的技能父目录 |

默认安装位置为 `~/.agents/skills/video-transcript`；如果旧技能已装在 `~/.codex/skills/video-transcript`，安装器在原处更新，并备份旧技能。已有文稿不会被删除。

## 在 Dot 对话里使用

第一次发给 Dot：

> 以后我单独发送视频链接时，直接调用 video-transcript Skill。优先新版缓存，只准备逐字稿，完成后告诉我可以提问；不要提前阅读全文，不要新建 Codex 任务。后续回答引用原文和时间码。

随后只需发送链接，例如：

```text
https://www.bilibili.com/video/BV1qp4y137jL
```

等 Dot 确认就绪后，可以直接问：

- 这个视频的核心观点是什么？
- 00:25 提到了什么？解释一下。
- 作者为什么这样说？给出原话和时间码。

如果 Dot 没有自动找到 Skill，提供安装器显示的 `SKILL.md` 位置。先用 [离线示例](examples/demo.srt) 验证也可以。

## 性能：真实视频测试

相同的 B 站视频 [使用QtC++如何实现拖拽缩放的功能](https://www.bilibili.com/video/BV1qp4y137jL)，时长 79.968 秒（约 1 分 20 秒），两端均使用本地 GGML small 多语言模型，中文转写。

| 项目 | Mac ARM64 | Dot Linux x86_64（CPU） |
|---|---:|---:|
| 下载、转录、保存总耗时 | 10.19 s | 55.84 s |
| 字幕段数 | 24 | 23 |
| 二次缓存读取 | 0.0006 s | 0.0012 s |
| 完整音频、TXT、MD、SRT | ✅ | ✅ |

数据来自 2026-12-28 对同一提交的独立实际测试，两边均从 0 秒解码完整可用音轨（79.876 秒）。段数不同是识别结果和分段差异，并非精度排名。实际性能取决于机器、模型、视频和网络；Windows 暂不提供性能结论。

## 文件、缓存和隐私

默认输出到当前执行电脑用户目录的 `Movies/VideoTranscript/`，也可通过 `--output` 或 `VIDEO_TRANSCRIPT_LIBRARY` 自定义。

- `transcript.txt`：用于按需检索和问答
- `transcript.md`：整理后的时间码文稿，支持相应平台跳转链接
- `transcript.srt`：带时间码的字幕
- `audio.m4a`：可用时归档音轨
- `.record.json`：**仅当前版本（schemaVersion: 1）缓存被复用**；旧版索引不再命中，旧文件原样保留

语音转写只使用当前执行电脑上的模型；Dot 阅读原文时，所读文本可能由 ChatGPT 模型处理。只处理有权使用的媒体，不读取浏览器 Cookie、不规避平台限制。在线获取失败可改用获准使用的本地文件。自动转写可能有误，不包含只在画面中出现的信息。

本项目使用 [MIT 许可证](LICENSE)。外部工具、模型和媒体分别适用各自许可证。
