# Dot 技能命令与故障排查

运行技能目录中的 scripts/read_video.py；macOS/Linux 使用 python3，Windows 使用 python。旧版 scripts/read-video Unix 入口和 --dot 参数仍兼容；Windows 也有 read-video.cmd。默认 JSON 输出，--agent 只输出 TXT 绝对路径，警告写 stderr。

| 参数 | 用途 |
|---|---|
| --link URL | 单条视频，缓存优先；默认 JSON 模式先试字幕，--agent 未命中直接取音轨 |
| --file PATH | 本机音视频/字幕，始终离线，可与 --link 关联来源 |
| --offline | 禁止联网；未命中明确报错 |
| --transcribe | 跳过已有文稿与字幕，优先重用音轨 |
| --folder PATH | 搜索带视频 ID 和分 P 的本机字幕 |
| --output PATH | 文稿库，默认 ~/Movies/VideoTranscript |
| --lang auto/zh/en/ja/ko | 识别语言，默认 auto |
| --model PATH | 本机 GGML 模型 |
| --check | 检查依赖 |

用户空间工具可配置 VIDEO_TRANSCRIPT_YT_DLP、VIDEO_TRANSCRIPT_FFMPEG、VIDEO_TRANSCRIPT_WHISPER_CLI 为可执行文件绝对路径，VIDEO_TRANSCRIPT_MODEL 和 VIDEO_TRANSCRIPT_LIBRARY 为绝对文件/目录。VIDEO_TRANSCRIPT_DEVICE=cpu 强制 CPU，gpu 使用已安装 whisper.cpp 支持的 GPU 后端。默认 Mac 使用 whisper.cpp 默认后端，Linux 和 Windows CPU。

仅复用当前脚本生成的 schemaVersion: 1 缓存索引。旧版 Swift 与无版本号文稿不再自动命中，但不会删除或覆盖历史文件。可手动导入旧 TXT/SRT 生成新格式文稿。跨设备可复制新版文稿库，读取时重建绝对路径；本地文件缓存键依赖原始文件路径。

安装位置为 ~/.agents/skills/video-transcript 或现有 ~/.codex/skills/video-transcript。卸载只需移除安装的技能文件夹，不要删除文稿库。若平台拒绝匿名下载，改用有权处理的本机文件；本工具不使用登录 Cookie。若语音识别错误，换模型或语言参数执行 --transcribe。Python 版本需 3.10+。
