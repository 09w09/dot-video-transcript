# Video Transcript

为 ChatGPT Dot 提供视频逐字稿和按时间码问答的 Skill。使用本机 Whisper，无需付费转写 API。

支持 B 站、YouTube、本地音视频和字幕；抖音为实验性支持。Mac、Linux（含 Dot 云电脑）已实测，Windows 待验证。

[English](README.en.md) · [命令行](docs/cli.md) · [开发测试](CONTRIBUTING.md)

## 安装

安装 Python 3.10+，下载或克隆本仓库。视频转录需要 [yt-dlp](https://github.com/yt-dlp/yt-dlp#installation)、[FFmpeg](https://ffmpeg.org/download.html) 和 [whisper.cpp](https://github.com/ggml-org/whisper.cpp/releases)，确保可执行文件在 PATH 中。

Mac 可使用 Homebrew：

```sh
brew install python yt-dlp ffmpeg whisper-cpp
```

在项目目录运行：

```sh
python3 install.py --setup
```

Windows 使用 `python install.py --setup`。安装器检查依赖，下载并校验 Whisper small 多语言模型（约 465 MiB），安装 Skill。

- 只导入已有字幕：`python3 install.py --offline`，无需额外工具或模型。
- 检查依赖：`python3 install.py --check`。
- 默认位置：`~/.agents/skills/video-transcript`。可用 `--skills-dir` 指定 Dot 可访问的技能父目录。

云端无管理员权限时，可在用户空间安装依赖并配置绝对路径，见[命令行](docs/cli.md)。

默认自动选择线程数。使用支持 GPU 的 whisper.cpp 时，程序会优先尝试显卡加速。运行 `python3 install.py --check` 查看计划配置，实际后端见转写结果中的 `whisperBackend`。[调整设备和线程数](docs/cli.md#转写性能)

## 使用

第一次告诉 Dot：

> 使用 video-transcript Skill 处理我发送的视频链接，准备带时间码的逐字稿，完成后告诉我可以提问。优先复用缓存，不创建 Codex 任务。

之后直接发送视频链接，例如：

https://www.bilibili.com/video/BV1qp4y137jL

可以要求 Dot 在自己的云电脑或已连接的个人电脑上运行。首次使用可先测试 [示例字幕](examples/demo.srt)。

文稿默认保存在执行电脑的 `~/Movies/VideoTranscript/`，包括 TXT、Markdown、SRT 和可用的音轨。再次发送同一链接会优先复用缓存。不同设备之间不自动同步，Dot 云电脑的文件保存取决于环境。转录发生在选定电脑，Dot 阅读的文本可能由 ChatGPT 模型处理；平台用量和权限规则仍然适用。

## 实测

[使用QtC++如何实现拖拽缩放的功能](https://www.bilibili.com/video/BV1qp4y137jL)（79.968 秒，Whisper small 中文转写）：

| 平台 | 总耗时 | 字幕段数 | 缓存读取 |
|---|---:|---:|---:|
| Mac ARM64 | 10.19 s | 24 | 0.0006 s |
| Dot Linux CPU | 55.84 s | 23 | 0.0012 s |

均处理完整可用音轨并生成音频、TXT、MD 和 SRT。实际耗时随环境而异。

仅处理获准使用的内容，不读取浏览器 Cookie、不绕过平台限制。无法在线获取时，可使用获准处理的本机文件。语音转录可能有误。

[MIT License](LICENSE)

归档 Markdown 和音频到独立的 Transcript 仓库，见 [项目归档说明](docs/cli.md#归档到-transcript)。
