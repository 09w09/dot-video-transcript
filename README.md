# Dot Video Transcript

专为 ChatGPT Dot 设计的跨平台视频逐字稿 Skill。macOS、Linux（包括 Dot 云电脑）、Windows 使用同一份 Python 核心。把视频链接发给 Dot，使用执行电脑上的 Whisper 转录，再在对话内按原文和时间码提问。无需付费转写 API，也无需为每次转录创建 Codex 编程任务；Dot 运行与问答仍受平台权限及用量规则约束。

[English](README.en.md) · [命令行](docs/cli.md) · [开发测试](CONTRIBUTING.md) · [MIT](LICENSE)

## 安装

先安装 Python 3.10 或以上，从本项目下载或克隆源码并进入项目目录。

| 系统 | 安装 Skill | 检查依赖 |
|---|---|---|
| macOS | `python3 install.py --offline`（也可双击 install.command） | `python3 install.py --check` |
| Linux / Dot 云电脑 | `python3 install.py --offline` | `python3 install.py --check` |
| Windows (PowerShell) | `python install.py --offline` | `python install.py --check` |

没有 Python 以外依赖也可以导入已有 SRT/VTT/TXT/JSON。默认安装到 ~/.agents/skills/video-transcript（已有 ~/.codex/skills 旧版时在原处更新；CODEX_HOME 环境变量可覆盖）。如 Dot 使用其他可发现目录，用 `--skills-dir` 指定绝对父目录。更新时备份旧版本，文稿不变。

### 完整视频转录

安装以下三个程序（在执行 Dot 工具的电脑上，加入 PATH）：

- [yt-dlp](https://github.com/yt-dlp/yt-dlp#installation)：`python -m pip install -U yt-dlp`（macOS/Linux 用 python3，建议独立 venv 或 pipx）。
- [FFmpeg](https://ffmpeg.org/download.html)：macOS 可用 `brew install ffmpeg`；Debian/Ubuntu 可用 `sudo apt install ffmpeg`；Windows 从官网下载对应构建，解压并将包含 ffmpeg.exe 的 bin 目录加入 PATH。
- [whisper.cpp](https://github.com/ggml-org/whisper.cpp)：macOS 可用 `brew install whisper-cpp`；Linux / Windows 可从[官方 Releases](https://github.com/ggml-org/whisper.cpp/releases)获取适用版本，或使用 CMake 源码构建（`cmake -S . -B build`、`cmake --build build --config Release --target whisper-cli`），将 whisper-cli 或 whisper-cli.exe 加入 PATH。无管理员权限的环境可用用户目录安装，或指定绝对路径。

依赖齐全后运行 `python3 install.py --setup`（Windows 用 `python`），自动下载并 SHA-256 校验官方 Whisper small 多语言模型（约 465 MiB）。若已拥有其他 GGML 模型，则离线安装并配置 `VIDEO_TRANSCRIPT_MODEL`，无需重复下载。macOS 自动使用 whisper.cpp 的默认加速后端；Linux/Windows 默认 CPU，可使用 `VIDEO_TRANSCRIPT_DEVICE=gpu` 启用已编译好的 GPU 后端。无 GPU 也能工作。

### Dot 使用

第一次告诉 Dot：「以后发送单条视频链接时，在已获准执行命令的电脑使用 video-transcript，只准备逐字稿并确认可提问，不提前全文阅读，不创建 Codex 任务。优先历史缓存。」如未能自动发现，提供安装器报告的 SKILL.md 位置。必须获得所选电脑的访问权限；安装 Skill 不会自动开通设备连接。

可先让 Dot 导入 [examples/demo.srt](examples/demo.srt) 验证。已有文稿默认留在该电脑，后续对话可按需检索。跨设备不自动同步。云电脑的持久性由 Dot 环境决定。

支持 B 站单条视频（保留分 P）、YouTube 单条视频，以及抖音实验性支持（可能因平台访问限制失败）。只处理有权使用的内容；不读取浏览器 Cookie、不绕过限制；不支持受限视频、直播或整套播放列表。可导入获准使用的本地音视频和字幕替代。自动转写可能存在误识别。

## 数据

默认目录：各平台用户目录下的 `Movies/VideoTranscript/`（旧文件保留，但不读取旧缓存）。可通过 `--output` 或 VIDEO_TRANSCRIPT_LIBRARY 指定其他位置。

每条文稿含 transcript.txt、transcript.md、带时间信息时的 transcript.srt、可用时 audio.m4a 以及 .record.json 缓存索引。只复用当前版本索引（schemaVersion: 1），旧版索引不会命中或被删除；单独读取缓存不需要转写依赖。转写发生在所选设备，不向第三方转写 API 上传音频；Dot 阅读文稿时，所读文本仍可能传给模型。
