# 命令行与归档

以下命令从源码根目录运行。可将 `video-transcript` 换成已安装 Skill 的绝对路径。Windows 使用 `python`。

## 安装和模型选择

```sh
python3 install.py --backend whisper --model large-v3-turbo --device auto --project ../Transcript
python3 install.py --backend qwen3-asr --model 1.7b --device cpu --set-default
python3 install.py --check --model 1.7b
python3 video-transcript/scripts/read_video.py --set-default --model large-v3-turbo --device auto
python3 video-transcript/scripts/read_video.py --check
```

| 参数 | 行为 |
|---|---|
| `--backend whisper` | 使用 whisper.cpp，支持 `small`、`large-v3`、`large-v3-turbo` |
| `--backend qwen3-asr` | 支持 `0.6b`、`1.7b`，自动部署共用的 ForcedAligner |
| `--model NAME` | 选定模型，名称不区分大小写，可省略后端。与显式后端不匹配时报错 |
| `--device auto/cpu/gpu` | 自动优先加速、强制 CPU、要求 GPU |
| `--check` | 只检查当前选择的运行环境、权重、加速条件和工具，不下载、不执行推理。检查未通过返回 1 |
| `--set-default` | 安装时在自检通过后保存默认值，使用 read_video.py 时只选择已通过依赖检查的模型 |
| `--skills-dir PATH` | 仅 install.py 可用，指定放置 video-transcript 的父目录 |
| `--model-file PATH` | 部署 Whisper 时用本地官方 GGML 文件代替下载，仍校验 SHA-256 |
| `--sample PATH` | 部署时指定获准处理的 16 kHz 单声道语音 WAV 自检。默认下载并校验公开 JFK 样本，同时检查关键词 |

首次未指定时选用 Whisper Small 和 auto。只指定后端时，若与默认后端相同就沿用默认模型，否则选择该后端表中的第一款。默认设备策略随默认模型保存，单次改用另一模型且未指定设备时采用 auto。安装另一款模型不会自动修改已有默认值。已安装的 Skill 可通过 `scripts/deploy.py` 直接部署额外模型，不需要源码仓库。

运行目录为 `~/.local/share/video-transcript`，可用 `VIDEO_TRANSCRIPT_HOME` 整体变更。源码和已安装 Skill 共用该目录中的 settings.json、models 及工具环境。部署与执行时请使用相同环境变量。部署过程只为选择的后端准备资源。

- 若系统缺少媒体工具，安装器通过 uv 在独立环境中安装 yt-dlp、static-ffmpeg。没有 uv 时使用 Python venv 和 pip 引导安装。
- Whisper 优先使用适合设备的 whisper-cli-gpu 或 whisper-cli-cpu，也支持统一的 whisper-cli。缺少程序时用 Git、CMake、C++ 编译器构建固定版本。Apple Silicon 使用 Metal，NVIDIA 优先 CUDA，其他支持的设备可以使用 Vulkan。相应构建需要 Apple 开发工具、CUDA Toolkit 或 Vulkan SDK。
- Qwen 使用专属 Python 3.12 和 PyTorch 环境，按固定版本下载官方权重和对齐器。支持 CPU、CUDA 和 Apple Silicon 的 MPS。推理子进程强制本地加载权重，每项结束释放模型。CPU 部署后切换到 CUDA 可用 `install.py --model 0.6b --device gpu` 重新部署。
- 自动选择按探测到的总显存估算，Apple Silicon 使用共享内存。Whisper 三档的估算门槛依次为 1024、4096、2560 MiB，Qwen 两档为 5120、8192 MiB。实际可用内存受占用情况影响。auto 下加速进程失败可复用同一 WAV 在 CPU 重试一次。显式 gpu 不接受 CPU 结果。检查输出的 selected_device 表示计划，JSON 转录结果中的 device 才是实际设备。

## 导入和查找

```sh
python3 video-transcript/scripts/read_video.py --file examples/demo.srt
python3 video-transcript/scripts/read_video.py --link "$URL" --model large-v3 --lang zh
python3 video-transcript/scripts/read_video.py --file "$MEDIA" --link "$URL"
python3 video-transcript/scripts/read_video.py --batch links.txt --project ../Transcript --offline
```

| 参数 | 行为 |
|---|---|
| `--link URL` | 单个视频，可重复指定 |
| `--batch FILE` | UTF-8，每行一个链接，忽略空行和以 # 开头的行 |
| `--file PATH` | 导入本地音视频或 SRT、VTT、JSON、TXT，始终离线。可关联一条原链接 |
| `--folder PATH` | 按视频标识搜索本地字幕，离线或优先字幕时默认当前目录 |
| `--prefer-subtitles` | 新任务优先使用平台或同名字幕，缺失时调用 ASR |
| `--project PATH` | 本次归档根目录。安装命令中同名参数保存默认目录 |
| `--lang auto/zh/en/ja/ko` | 字幕和语音识别语言，默认自动 |
| `--offline` | 不访问平台，允许查档、处理本地文件或用归档音频重建 |

按规范视频标识去重。B 站 AV/BV 共用文稿，分 P 保留，省略分 P 等同 p=1。YouTube 短链接和观看页共用文稿。抖音短链接首次解析需要联网。未关联视频的文件按内容 SHA-256 去重。直接传入镜像音频时沿用原视频标识。

命中文稿直接返回，保留校对。仅有字幕的文稿不会因再次发送链接而自动下载音轨。可将获准处理的本地音视频与原链接配对补充音轨。仅有归档音频时，普通链接任务可通过 ffprobe 读取 M4A 的 comment 标识恢复文稿。新链接默认使用 ASR。默认模型和单次参数只影响需要听写的任务。

## 批量重转录和补时间

```sh
python3 video-transcript/scripts/read_video.py --retranscribe --link "$URL" --model 1.7b
python3 video-transcript/scripts/read_video.py --retranscribe --batch links.txt --model small
python3 video-transcript/scripts/read_video.py --retranscribe --author "$AUTHOR" --model large-v3-turbo
python3 video-transcript/scripts/read_video.py --retranscribe --all --model small
python3 video-transcript/scripts/read_video.py --retranscribe --all --model small --resume
python3 video-transcript/scripts/read_video.py --update-published --author "$AUTHOR"
```

两个维护命令必须指定范围。可选一组视频（重复 `--link` 或 `--batch`）、`--author` 精确匹配元数据中的作者名，或 `--all`。本地条目可使用 JSON 的 `source` 值作为 `--link` 标识。维护任务不会解析陌生短链。

- **重新听写会覆盖人工校对。** 只从匹配的归档 M4A 解码并推理，跳过所有字幕和下载。成功后重置 proofread，在原路径原子替换 Markdown，不备份。缺音频、识别失败或写入失败保留原文。音频不改动。
- `--update-published` 只查询缺少完整时间的在线条目。跳过本地和已有完整时间的条目。平台只能提供日期时维持日期精度。只修改元数据中的该字段，不改正文、不重命名文件。
- 进度写入归档下的 `.video-transcript/*.json`，路径显示在标准错误。包含初始范围、目标、成功项和失败原因。相同命令加 `--resume` 会继续首次选中的目标，跳过已成功项，包括之后手工修订的文稿。中断时正在执行的一项可能重试。缺少匹配断点会报错，不会开始新一轮覆盖。改变模型、设备、语言或选择范围需新开重转录任务。普通导入直接重跑即可复用已有文稿。

## 归档与结果格式

归档位置依次采用 `--project`、`VIDEO_TRANSCRIPT_PROJECT`、部署时指定的路径、名为 Transcript 的当前目录、工具仓库旁已有的 Transcript，最后使用 `~/Transcript`。

```text
Transcript/
  Bilibili/作者/2026-12-28 视频标题.md
  Audio/Bilibili/作者/2026-12-28 视频标题.m4a
```

归档根目录的 .gitignore 忽略音频和维护进度。作者或日期未知用 Unknown，重名视频追加标识摘要。元数据遵循 [yt-dlp 的发布时间字段](https://github.com/yt-dlp/yt-dlp/blob/master/yt_dlp/extractor/common.py)，完整时间优先使用 release_timestamp，再使用 timestamp，转换到 UTC+08:00。仅有 release_date 或 upload_date 时保存 YYYY-MM-DD，完全缺失用 null。

```md
---
title: "视频标题"
author: "作者"
platform: "Bilibili"
url: "https://www.bilibili.com/video/BV1qp4y137jL"
published_at: "2026-12-28T15:03:25+08:00"
source: "ASR"
backend: "whisper"
model: "large-v3-turbo"
device: "vulkan"
proofread: false
---

# 视频标题

## 逐字稿

[00:00][t001] 测试片段。

<!-- transcript-timecodes -->
[t001]: https://www.bilibili.com/video/BV1qp4y137jL?t=0.120 "00:00:00.120 → 00:00:03.450"
```

内部采用整数毫秒。保留 Whisper 偏移或 ForcedAligner 对齐单元的真实首尾端点。正文显示 MM:SS，超过一小时显示 HH:MM:SS。精确起止时间保存在文末引用定义的标题中；只有起点时不补结束时间，无时间时写 `[第 1 段]`。B 站链接使用秒数（含毫秒），YouTube 链接使用整数秒（精确时间仍保留）；抖音链接原视频，本地文稿没有在线视频跳转。从旧格式升级时，先运行一次 `python3 video-transcript/scripts/migrate.py --project ../Transcript`，可加 `--dry-run`。迁移不会联网、猜测原型号或根据相邻行推算结束时间。

新视频的单条与批量入口使用同一流水线：一个采集线程最多预取下一条音轨，主线程按顺序转录、写档；已有文稿优先复用。下载或推理失败记录该条并继续，取消任务会停止预取并清理临时文件。批量重转录不下载音频，仍串行使用模型。

单条命令返回 JSON 对象，批量命令返回按处理顺序排列的数组。成功项含 md、source、title、method、segments、reused、backend、model、device、published_at。有音频时含 audio。注意 JSON 的 source 是视频标识，Markdown 的 source 对应 JSON 的 method。新识别可返回 duration_ms、decoded_ms、first_start_ms 和 last_end_ms。读取已有文稿返回原稿的来源和模型，字幕或旧档未知的信息为 null。

失败项含 source 和 error，其他项继续。任一项失败返回 1，参数错误返回 2，用户中断返回 130。进度和诊断写入标准错误，参数或全局错误可能没有 JSON。
