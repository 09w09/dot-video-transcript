# 命令行

在项目目录运行，Windows 使用 `python` 替代 `python3`。

```sh
python3 video-transcript/scripts/read_video.py --file examples/demo.srt --offline
python3 video-transcript/scripts/read_video.py --link "https://www.bilibili.com/video/BV1qp4y137jL" --lang zh
python3 video-transcript/scripts/read_video.py --project ../Transcript --batch links.txt
python3 video-transcript/scripts/read_video.py --check
```

## 输入与批处理

| 参数 | 用途 |
|---|---|
| `--link URL` | 处理一条视频链接，可重复传入以批量处理 |
| `--batch FILE` | 从 UTF-8 文本读取链接，每行一条，跳过空行和以 `#` 开头的行 |
| `--file PATH` | 导入本地音视频、SRT、VTT、JSON 或 TXT，始终离线。可与一条 `--link` 配合，不能用于批量任务 |
| `--folder PATH` | 按视频标识在指定目录搜索本地字幕，默认搜索当前目录 |
| `--project PATH` | 设置唯一的归档根目录 |
| `--offline` | 禁止联网，使用已有归档或本地文件 |
| `--transcribe` | 强制重新听写，优先使用归档音频，成功后在原路径更新逐字稿 |
| `--agent` | 标准输出只写成功项的 Markdown 绝对路径，每行一条，警告和错误写入标准错误 |
| `--lang auto/zh/en/ja/ko` | 指定识别语言，默认自动检测 |
| `--model PATH` | 指定 GGML 模型 |
| `--device auto/cpu/gpu` | 选择 Whisper 计算设备，默认 `auto` |
| `--threads N` | 指定 Whisper 线程数，范围 1–512 |
| `--check` | 查看依赖、计划使用的程序、设备策略和线程数 |

单条和批量使用相同处理流程。链接按平台和视频标识去重，忽略播放时间和跟踪参数。B 站同一视频的 AV 号和 BV 号共用文稿，`p=1` 与省略分 P 等价，`p=2` 等分 P 各自归档。YouTube 短链接与对应的观看页共用文稿。首次解析抖音短链接需要联网，离线时可使用完整视频地址。

单独使用 `--file` 时，文件按内容的 SHA-256 归入 `Local`，改名或移动后仍可复用。直接传入已有 Markdown 对应的归档音频时，会读取原文稿。同一文件配合 `--link` 导入时按该视频标识归档。这样可以先在本地导入字幕，再用原链接读取文稿。

默认输出 JSON。单条成功时返回一个对象，包含 `md`、`source`、`reused`、`title`、`method` 和 `segments`。其中 `source` 是规范链接或本地内容标识，`reused` 表示是否复用已有文稿。有音频时返回 `audio` 路径，有警告时返回 `warning`。

批量按首次出现顺序去重，输出 JSON 数组。失败项含 `error`，其余项目继续处理。只要有失败项，命令最终以非零状态退出。可修复问题后重跑同一份列表。

## 归档与补齐

按以下顺序选择第一个可用的归档位置。

1. 命令行的 `--project`。
2. 环境变量 `VIDEO_TRANSCRIPT_PROJECT`。
3. 安装时通过 `python3 install.py --offline --project ../Transcript` 指定的默认目录（仅对安装的 Skill 生效）。
4. 名为 `Transcript` 的当前目录。
5. 源码仓库旁已有的 `Transcript` 目录。
6. 执行电脑上的 `~/Transcript`。

安装器把显式指定的目录保存为绝对路径。再次安装时省略 `--project` 会沿用这一设置。

所有文稿和音频都直接保存在这个目录中。Markdown 文件含元数据、标题和带时间码或段号的逐字稿。音频使用相同的相对路径和文件名，归档根目录的 `.gitignore` 忽略 `/Audio/`。

```text
Transcript/
  Bilibili/作者/2026-12-28 视频标题.md
  Audio/Bilibili/作者/2026-12-28 视频标题.m4a
```

日期优先按北京时间计算，缺少时间戳时用平台上传日期。缺失的作者或日期用 `Unknown`。不同视频重名时在文件名后追加标识摘要。

- 文稿与音频齐全时直接读取，无需联网或运行 Whisper。日常读取保留已有文稿和人工校对。
- 仅缺音频时，允许联网的链接任务只补音频。下载失败会发出警告，仍可读取文稿。离线读取已有文稿无需音频。
- 缺少文稿时，可用已有音频听写。新归档的 M4A 在 `comment` 标签中保存规范链接或本地内容标识。整篇 Markdown 丢失时，需要 ffprobe 读取该标识。没有标识的孤立音频无法自动匹配，可用 `--file` 配合对应 `--link` 离线导入。
- **`--transcribe` 会覆盖原逐字稿中的人工修改。** 需要保留校对内容时，请先备份文稿。离线重听需要可用的归档音频或本地音视频。

## 转写性能

默认 `auto` 允许 whisper.cpp 使用 GPU。Linux 上没有可访问的显卡设备时直接使用 CPU。自动模式下加速进程失败会用已提取的音频重试一次 CPU。仅支持 CPU 的 whisper.cpp 构建仍可使用。

- `--device cpu` 禁用 GPU。`--device gpu` 请求加速，进程失败时直接报错。whisper.cpp 自身仍可能选择 CPU。
- 自动线程数取决于可用逻辑处理器数，GPU 路径最多 8 个，CPU 路径最多 16 个。线程更多时解码可能变慢。需要给其他程序留出资源时可用 `--threads 4`。
- `--check` 不加载模型。查看转写 JSON 的 `whisperThreads` 和 `whisperBackend` 可了解实际配置。后端名称来自 Whisper 日志，无法确认时省略。首次 GPU 运行可能需要额外时间编译着色器。
- 设备和线程选项不改变视频标识。比较速度时可指定单独的测试归档，用 `--transcribe` 重新听写同一音轨，并查看 `elapsedSeconds`。

安装支持 Vulkan、CUDA 或 Metal 的 `whisper-cli` 即可使用相应后端。若 PATH 中另有 `whisper-cli-gpu` 或 `whisper-cli-cpu`，程序会优先使用对应版本。设置 `VIDEO_TRANSCRIPT_WHISPER_CLI` 可固定使用同一个程序。安装器不会编译或下载这些程序。

对于 MP4、MOV、MKV 等文件，如有 ffprobe 且首音轨为 AAC，归档时直接封装为 M4A。无法探测或封装时改用 AAC 转码。M4A 输入直接复制音轨。

## 环境变量

命令行参数优先于环境变量。建议为文件和目录设置绝对路径，确保从不同目录调用时使用同一份归档。

| 变量 | 用途 |
|---|---|
| `VIDEO_TRANSCRIPT_PROJECT` | 归档根目录 |
| `VIDEO_TRANSCRIPT_YT_DLP` | yt-dlp 可执行文件 |
| `VIDEO_TRANSCRIPT_FFMPEG` | FFmpeg 可执行文件 |
| `VIDEO_TRANSCRIPT_FFPROBE` | 可选的 ffprobe 可执行文件 |
| `VIDEO_TRANSCRIPT_WHISPER_CLI` | whisper-cli 可执行文件 |
| `VIDEO_TRANSCRIPT_MODEL` | GGML 模型，默认 `~/.cache/whisper/ggml-small.bin` |
| `VIDEO_TRANSCRIPT_DEVICE` | `auto`、`cpu` 或 `gpu` |
| `VIDEO_TRANSCRIPT_THREADS` | Whisper 线程数 |
