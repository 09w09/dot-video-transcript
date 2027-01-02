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
| --device auto/cpu/gpu | 选择 Whisper 计算设备，默认 auto |
| --threads N | 指定 Whisper 线程数，范围 1–512 |
| --check | 查看依赖、计划使用的程序、设备策略和线程数 |

## 转写性能

默认 `auto` 允许 whisper.cpp 使用 GPU。Linux 上看不到可访问的显卡设备时，直接走 CPU。自动模式下加速进程失败会用已提取的音频重试一次 CPU。仅支持 CPU 的 whisper.cpp 构建仍可使用。

- `--device cpu` 禁用 GPU。`--device gpu` 请求加速，进程失败时直接报错。whisper.cpp 自身仍可能选择 CPU。
- 自动线程数取决于可用逻辑处理器数，GPU 路径最多 8 个，CPU 路径最多 16 个。线程更多时解码可能变慢。需要给其他程序留出资源时可用 `--threads 4`。
- `--check` 不加载模型。实际转写后查看 JSON 或 `.record.json` 的 `whisperThreads` 和 `whisperBackend`。后端名称来自 Whisper 日志，无法确认时省略。首次 GPU 运行可能需要额外时间编译着色器。
- 设备和线程选项不影响缓存。比较速度时对同一份本地音频加 `--transcribe`，查看 `elapsedSeconds`，每次会保存一份新文稿。

安装支持 Vulkan、CUDA 或 Metal 的 `whisper-cli` 即可使用相应后端。若在 PATH 中另有 `whisper-cli-gpu` 或 `whisper-cli-cpu`，程序会优先使用对应版本。设置 `VIDEO_TRANSCRIPT_WHISPER_CLI` 可固定两条路径使用同一个程序。安装器不会编译或下载这些程序。

对于 MP4、MOV、MKV 等文件，如有 ffprobe 且首音轨为 AAC，归档时直接封装为 M4A。无法探测或封装时改用 AAC 转码。M4A 输入仍直接复制音轨。

## 环境变量

命令行参数优先于环境变量。文件和目录请使用绝对路径。

| 变量 | 用途 |
|---|---|
| VIDEO_TRANSCRIPT_YT_DLP | yt-dlp 可执行文件 |
| VIDEO_TRANSCRIPT_FFMPEG | FFmpeg 可执行文件 |
| VIDEO_TRANSCRIPT_FFPROBE | 可选的 ffprobe 可执行文件 |
| VIDEO_TRANSCRIPT_WHISPER_CLI | whisper-cli 可执行文件 |
| VIDEO_TRANSCRIPT_MODEL | GGML 模型 |
| VIDEO_TRANSCRIPT_LIBRARY | 文稿目录 |
| VIDEO_TRANSCRIPT_DEVICE | auto、cpu 或 gpu |
| VIDEO_TRANSCRIPT_THREADS | Whisper 线程数 |

默认使用 `~/Movies/VideoTranscript` 和 `~/.cache/whisper/ggml-small.bin`。缓存记录为 `.record.json`，保留文件可复用。

如果在线视频获取失败，改用获准使用的本地音视频或字幕；如果识别有误，使用合适模型或语言重新转录。

## 归档到 Transcript

```sh
python3 video-transcript/scripts/read_video.py --project ../Transcript --link "https://www.bilibili.com/video/BV1EF1ZztEWh"
```

B 站和 YouTube 文稿保存到 `平台/作者/YYYY-MM-DD 标题.md`。有音轨时同步保存到
`Audio/平台/作者/YYYY-MM-DD 标题.m4a`，并将 `/Audio/` 加入项目根目录的 .gitignore。
日期优先使用北京时间，缺少时间戳时用平台上传日期。缺失的作者或日期用 Unknown。
同链接保留已有文件（包括重新听写时），不同链接重名时追加链接摘要。
旧缓存可用 `--offline` 导出，不额外联网。JSON 中的 projectMarkdown 和 projectAudio 指向项目副本。

优先使用 `--project`，其次为环境变量 `VIDEO_TRANSCRIPT_PROJECT`。
未指定两者且未传 `--output` 时，依次识别当前目录和源码仓库旁名为 Transcript 的目录，
要求有 .git 和 .gitignore。未找到则仅保留原有缓存。项目副本与缓存独立，音频会占用两份空间。
