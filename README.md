# Video Transcript

把 B 站、YouTube、本地音视频或字幕整理成带时间码的 Markdown，用于 ChatGPT Dot 后续检索与问答。抖音支持仍在实验中。每个视频只维护一篇文稿和一份可用音频，切换模型不会改写已有文稿。

[English](README.en.md) · [命令行与归档格式](docs/cli.md) · [开发测试](CONTRIBUTING.md)

## 部署

在仓库根目录用 Python 3.10+ 运行以下任一命令。Windows 可把 `python3` 换成 `python`。

```sh
python3 install.py --backend whisper --model small --project ../Transcript
python3 install.py --backend qwen3-asr --model 0.6b
python3 install.py --check
```

| 后端 | 可选模型 | 时间来源 |
|---|---|---|
| [whisper.cpp](https://github.com/ggml-org/whisper.cpp) · `whisper` | `small`、`large-v3`、`large-v3-turbo` | whisper-cli 的原始毫秒偏移 |
| [Qwen3-ASR](https://github.com/QwenLM/Qwen3-ASR) · `qwen3-asr` | `0.6b`、`1.7b` | 共享的 Qwen3-ForcedAligner-0.6B |

安装器检测平台、GPU 和显存，按需准备 yt-dlp、FFmpeg、ffprobe 和选定模型。Whisper 使用独立可执行文件，Qwen 在单独的 Python 3.12 环境中运行。首次部署需要网络和足够磁盘空间。若没有 uv，需 Python 的 venv 和 pip 以引导安装。没有 whisper-cli 时需要 Git、CMake 和 C++ 编译器，GPU 构建还需要对应工具链。

安装器用真实语音验证文本和时间戳，通过后把 Skill 安装到 `~/.agents/skills/video-transcript`。用 `--skills-dir ~/.codex/skills` 可指定其他父目录。首个成功部署的模型成为默认值，之后部署新模型加 `--set-default` 才会切换。只读取已有文稿或导入字幕可以直接用源码脚本，无需部署模型。

**旧归档只迁移一次。** 脚本离线更新 Markdown 元数据和时间码格式，保留正文与音频。旧数据缺少的结束时间或具体型号不会推测。可先加 `--dry-run` 预览。

```sh
python3 video-transcript/scripts/migrate.py --project ../Transcript
```

## 使用

单条与批量复用同一个流水线：一个采集线程最多预取下一条音轨，一个消费者串行推理并原子归档。下载与推理可以重叠，不同时启动两条 ASR，也不并发发起多条下载。

可以直接给 Dot 发视频链接，或说“以后默认用 Qwen3-ASR 0.6B”“这次用 Large-v3-Turbo 和 GPU 处理这个新视频”“用 Small 重新转录作者某某的全部文稿并覆盖”。脚本一次处理整批，逐项记录结果。

```sh
python3 video-transcript/scripts/read_video.py --set-default --model 0.6b --device auto
python3 video-transcript/scripts/read_video.py --link "https://www.bilibili.com/video/BV1qp4y137jL"
python3 video-transcript/scripts/read_video.py --file recording.mp4 --model small --device cpu
python3 video-transcript/scripts/read_video.py --file examples/demo.srt
python3 video-transcript/scripts/read_video.py --batch links.txt
```

已有文稿直接读取，即使指定了其他模型也会返回原模型与设备。新链接默认用所选 ASR 听写。加 `--prefer-subtitles` 可优先采用平台或同名字幕。默认 `auto` 优先 GPU，显式 `gpu` 不接受静默回退。JSON 和 Markdown 中的 `backend`、`model`、`device` 表示实际来源，未知值为 `null`。

## 维护归档

**`--retranscribe` 会覆盖人工校对。** 只读取归档 M4A，不下载媒体、不使用字幕。逐篇成功后原子替换 Markdown，不留副本。失败保留原稿，记录原因后继续。原命令追加 `--resume` 只重试未完成项。单独补发布时间时只查询平台元数据。

```sh
python3 video-transcript/scripts/read_video.py --retranscribe --link "https://www.bilibili.com/video/BV1qp4y137jL" --model small
python3 video-transcript/scripts/read_video.py --retranscribe --author "作者名" --model 0.6b
python3 video-transcript/scripts/read_video.py --retranscribe --all --model small
python3 video-transcript/scripts/read_video.py --retranscribe --all --model small --resume
python3 video-transcript/scripts/read_video.py --update-published --all
```

文稿保存在 `平台/作者/YYYY-MM-DD 标题.md`，音频镜像到 `Audio/`。有完整时间时 `published_at` 含时区，仅有日期就保留日期。正文显示简短的开始时间（如 `[00:01]`），B 站、YouTube 可点击跳转；文末 Markdown 引用定义保留真实毫秒级起止时间，悬停可查看。抖音仅链接原视频，本地文稿无在线视频跳转。归档位置可用 `--project`、`VIDEO_TRANSCRIPT_PROJECT` 或安装参数指定。

仅处理获准使用的内容。程序不读取浏览器 Cookie，不绕过平台限制。文件保存在执行电脑上，交给 Dot 阅读的文本可能由 ChatGPT 处理。转录可能有误，请按时间码回听核实。

[MIT License](LICENSE)
