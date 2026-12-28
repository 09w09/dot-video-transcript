# 参与开发 · Contributing

感谢帮忙测试。报告问题时请提供 macOS 版本、处理模式、期望行为和脱敏后的错误。请勿附上个人文稿、真实账号路径、Cookie、令牌或私人媒体。

Please include macOS version, mode, expected behavior and a redacted error. Use synthetic examples and omit private media, credentials, local paths and transcripts.

## 目录 · Layout

- `video-transcript/SKILL.md` — 助手调用约定 / assistant instructions
- `video-transcript/Sources/` — Swift CLI, cache, pipeline and subtitle parser
- `video-transcript/scripts/build.zsh` — 本机编译 / local compiler entry point
- `install.command` — 编译、备份和安装 / staged installation with backup
- `setup.zsh` — 可选依赖与模型校验 / opt-in dependencies and model verification

## 测试 · Tests

在项目根目录运行。离线测试在临时目录安装，不修改已有技能或文稿库。GitHub Actions 每次提交和 PR 都运行离线安装测试和下方的语音路由测试。

Run from the project root. The offline suite uses temporary directories and needs only macOS with the Swift toolchain.

```sh
zsh tests/install.zsh
```

语音路由测试使用模拟的 yt-dlp、真实 FFmpeg、whisper-cli 和本地 small 模型。需要 whisper.cpp 的 jfk.wav 测试样本，可将样本路径作为第一个参数传入。

The speech routing suite uses a stub downloader, real FFmpeg, whisper-cli and the default local small model. Pass the path to whisper.cpp's jfk.wav fixture if automatic discovery fails.

```sh
zsh tests/routing.zsh
```

真实在线端到端测试为按需运行：在 GitHub Actions 的 macOS transcript tests 页面手动运行，分别输入两条你有权处理、最好少于两分钟的公开 B 站和 YouTube 视频链接。也可以在本机执行：

The real platform smoke test is opt-in. In Actions, manually run macOS transcript tests with two short, public videos you are authorized to process, or run locally:

```sh
zsh tests/online.zsh "$BILIBILI_URL" "$YOUTUBE_URL"
```

此测试验证下载、FFmpeg、Whisper、文稿文件及离线缓存。它不会发布音频或逐字稿；平台可能限制 GitHub runner IP，如实报告失败，不绕过访问限制。

This exercises the real downloader, FFmpeg, Whisper, saved artifacts and offline cache. No transcript or audio is uploaded; platform access restrictions may cause a genuine failure.

## 发布检查 · Release checks

从已审阅的提交导出源码。确认没有提交可执行二进制、模型、个人文件或凭据。解压后运行离线测试并试用首页示例。

Export a reviewed commit. Check for binaries, models, private files and credentials, then test the extracted archive and the README example.

```sh
mkdir -p dist
git archive --format=zip --prefix=video-transcript/ -o dist/video-transcript.zip HEAD
shasum -a 256 dist/video-transcript.zip
```

## 技能与接口 · Skill and CLI contracts

技能元数据遵循 [Agent Skills Specification](https://agentskills.io/specification)。改动元数据时可用官方 [skills-ref](https://github.com/agentskills/agentskills/tree/main/skills-ref) 运行 `skills-ref validate video-transcript`，无需为普通用户安装校验器。

The Swift program is independent of the assistant. To build and test it without installing a skill, run the following from the repository root.

```sh
zsh video-transcript/scripts/build.zsh
video-transcript/scripts/read-video --offline --file examples/demo.srt --output "$(mktemp -d)"
```

Keep host-specific paths in the installer. The default interface returns JSON on stdout. Both `--agent` and the legacy `--dot` return a single TXT path on stdout, report quality warnings on stderr even on cache hits, and skip platform captions when going online. All modes reuse the same archive. The offline suite checks fresh and legacy discovery, multiple targets, a custom home directory, conflict handling and shared transcripts.
