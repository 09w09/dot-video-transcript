# 命令行与故障排查

本项目为 Dot 提供统一 Skill。macOS/Linux 使用 `python3`，Windows 使用 `python`，运行技能目录下的 `scripts/read_video.py`。在仓库根目录直接测试时：

```sh
python3 video-transcript/scripts/read_video.py --file examples/demo.srt --offline
python3 video-transcript/scripts/read_video.py --check
python3 video-transcript/scripts/read_video.py --link "https://www.bilibili.com/video/BV1CzC4zkEi9" --lang zh
```

默认输出 JSON，包含来源、转录方式、耗时、段数、文件路径和缓存命中状态。Dot 使用 `--agent` 时，标准输出只有 TXT 绝对路径，质量警告仍在标准错误。Unix `scripts/read-video` 和 Windows `read-video.cmd` 只是 Python 启动入口；不需要编译 Swift。

## 参数

| 参数 | 用途 |
|---|---|
| --link URL | 单条视频；优先新版缓存。JSON 模式先尝试平台字幕，--agent 未命中直接获取音轨 |
| --file PATH | 导入本机音视频或字幕，始终离线，可配合 --link 关联来源 |
| --offline | 绝不联网，未命中明确失败 |
| --transcribe | 跳过已有文稿与字幕，优先重用归档音轨 |
| --folder PATH | 搜索带视频 ID 和分 P 的本机字幕 |
| --output PATH | 文稿库，默认 ~/Movies/VideoTranscript |
| --lang auto/zh/en/ja/ko | 识别语言，默认 auto |
| --model PATH | 本机 GGML 模型 |
| --check | 检查依赖 |

## 用户空间依赖（包括 Dot 云电脑）

工具已安装但不在 PATH 中时，可设置下列环境变量为**绝对路径**：

| 环境变量 | 值 |
|---|---|
| VIDEO_TRANSCRIPT_YT_DLP | yt-dlp 可执行文件 |
| VIDEO_TRANSCRIPT_FFMPEG | ffmpeg 可执行文件 |
| VIDEO_TRANSCRIPT_WHISPER_CLI | whisper-cli 可执行文件 |
| VIDEO_TRANSCRIPT_MODEL | GGML 模型文件 |
| VIDEO_TRANSCRIPT_LIBRARY | 持久、可写的文稿目录 |
| VIDEO_TRANSCRIPT_DEVICE | cpu 或 gpu（使用已编译的后端） |

macOS 使用 whisper.cpp 默认后端，Linux/Windows 默认 CPU。网络请求保留电脑已配置的网络代理。安装器的 --setup 只检查已有三种外部工具并下载校验默认模型；如果使用自定义模型或工具路径，先 --offline 安装，再配好环境变量。缺少实际执行权限或环境必要依赖时如实报告。

## 缓存与更新

只复用 `schemaVersion: 1` 的当前版索引。旧版 Swift 缓存及无版本号文稿不会命中，也不会删除、覆盖。可通过 --file 手动导入旧字幕或音频以生成新版记录。在同一台电脑使用原视频链接可找回缓存；跨设备可手动复制新版文稿库，但不会自动同步，本地文件键依赖原文件路径。

安装位置默认为 ~/.agents/skills/video-transcript，已存在的 ~/.codex/skills/video-transcript 会原地更新。安装器备份旧技能。卸载只移除技能目录，不要删除文稿库。

## 常见失败

- 未发现 Skill：确认 Dot 选择了正确的电脑，并提供安装器输出的 SKILL.md 位置。
- 无法联网或平台拒绝访问：不使用登录 Cookie，不绕过限制；改用有权处理的本机文件。
- 转录错误或字幕不完整：回听核对，按需使用 --lang、--model、--transcribe。
- 云电脑重新启动后找不到文件：确认环境持久性及文稿目录，不能将临时测试目录当作永久存储。
