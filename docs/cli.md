# 命令行

在项目目录运行，Windows 使用 `python` 替代 `python3`。

```sh
python3 video-transcript/scripts/read_video.py --file examples/demo.srt --offline
python3 video-transcript/scripts/read_video.py --link "https://www.bilibili.com/video/BV1qp4y137jL" --lang zh
python3 video-transcript/scripts/read_video.py --check
```

默认输出 JSON；`--agent` 只输出 TXT 绝对路径，警告写标准错误。

| 参数 | 用途 |
|---|---|
| --link URL | 在线视频，缓存优先 |
| --file PATH | 本地音视频或字幕，始终离线 |
| --offline | 禁止联网 |
| --transcribe | 重新听写，优先使用归档音频 |
| --folder PATH | 搜索同视频 ID 的本地字幕 |
| --output PATH | 文稿输出目录 |
| --lang auto/zh/en/ja/ko | 识别语言 |
| --model PATH | 指定 GGML 模型 |
| --check | 检查依赖 |

## 自定义路径

可设置环境变量（绝对路径）：

| 变量 | 用途 |
|---|---|
| VIDEO_TRANSCRIPT_YT_DLP | yt-dlp 可执行文件 |
| VIDEO_TRANSCRIPT_FFMPEG | FFmpeg 可执行文件 |
| VIDEO_TRANSCRIPT_WHISPER_CLI | whisper-cli 可执行文件 |
| VIDEO_TRANSCRIPT_MODEL | GGML 模型 |
| VIDEO_TRANSCRIPT_LIBRARY | 文稿目录 |
| VIDEO_TRANSCRIPT_DEVICE | cpu 或 gpu |

默认使用 `~/Movies/VideoTranscript` 和 `~/.cache/whisper/ggml-small.bin`。缓存记录为 `.record.json`，保留文件可复用。macOS 使用 whisper.cpp 默认后端，Linux/Windows 默认 CPU。

如果在线视频获取失败，改用获准使用的本地音视频或字幕；如果识别有误，使用合适模型或语言重新转录。
