# Video Transcript

用本机 Whisper 或现成字幕为 ChatGPT Dot 准备逐字稿，按时间码回答后续问题。支持 B 站、YouTube、本地音视频和字幕，抖音支持仍在实验中。适用于 macOS、Linux（含 Dot 云电脑）和 Windows，Windows 运行效果待验证。

[English](README.en.md) · [命令行](docs/cli.md) · [开发测试](CONTRIBUTING.md)

## 安装

安装 Python 3.10+ 并下载或克隆本仓库。在线获取视频需要 [yt-dlp](https://github.com/yt-dlp/yt-dlp#installation)，音频归档需要 [FFmpeg](https://ffmpeg.org/download.html)，本机听写还需要 [whisper.cpp](https://github.com/ggml-org/whisper.cpp/releases) 和 GGML 模型。将可执行文件加入 PATH。macOS 可用 Homebrew 安装。

```sh
brew install python yt-dlp ffmpeg whisper-cpp
```

在项目目录运行以下命令。Windows 使用 `python` 替代 `python3`。

```sh
python3 install.py --setup
```

安装器检查依赖，下载并校验 Whisper small 多语言模型（约 465 MiB），将 Skill 安装到 `~/.agents/skills/video-transcript`。用 `--skills-dir` 指定其他技能父目录。只导入字幕可运行 `python3 install.py --offline`，无需额外工具或模型。

程序自动选择线程数，优先尝试可用的 GPU。用 `python3 install.py --check` 查看计划配置，实际后端见转写结果的 `whisperBackend`。[设备与线程设置](docs/cli.md#转写性能)

## 使用

可以这样告诉 Dot。

> 使用 video-transcript Skill 处理我发送的视频链接。先查归档，准备好带时间码的逐字稿后告诉我可以提问。不要创建 Codex 任务。

也可以在项目目录导入[示例字幕](examples/demo.srt)、处理单条链接或批量归档。

```sh
python3 video-transcript/scripts/read_video.py --file examples/demo.srt --offline
python3 video-transcript/scripts/read_video.py --link "https://www.bilibili.com/video/BV1qp4y137jL"
python3 video-transcript/scripts/read_video.py --batch links.txt --project ../Transcript
```

批量文件使用 UTF-8，每行一个链接。也可重复传入 `--link`。单条和批量按同一视频标识去重，B 站不同分 P 分开归档。单独导入的本地文件按内容去重。

## 归档

逐字稿和音频只保存在同一个归档目录。可用 `--project` 或环境变量 `VIDEO_TRANSCRIPT_PROJECT` 指定。安装 Skill 时也可以用 `python3 install.py --offline --project ../Transcript` 指定默认目录。未指定时依次查找名为 `Transcript` 的当前目录、源码仓库旁已有的 `Transcript` 目录，最后使用 `~/Transcript`。

- 逐字稿保存在 `平台/作者/YYYY-MM-DD 标题.md`，音频保存在 `Audio/平台/作者/YYYY-MM-DD 标题.m4a`。归档根目录的 `.gitignore` 忽略 `/Audio/`。
- 归档完整时直接读取，保留人工校对。只缺音频时，允许联网就只补音频。可识别的归档音频也能用来重建缺失的文稿。
- `--offline` 禁止联网。显式使用 `--transcribe` 会重新听写并更新原文稿，可能覆盖人工校对。[归档与批处理详情](docs/cli.md#归档与补齐)

文件保存在执行任务的电脑上，不会自动跨设备同步。仅处理获准使用的内容。程序不读取浏览器 Cookie，也不绕过平台限制。Dot 阅读的文本可能由 ChatGPT 处理。语音转录可能有误。

[MIT License](LICENSE)
