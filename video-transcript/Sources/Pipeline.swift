import Foundation
import Metal

struct Failure: LocalizedError {
    let errorDescription: String?
    init(_ message: String) { errorDescription = message }
}

func log(_ text: String) { FileHandle.standardError.write(Data((text + "\n").utf8)) }

private var interrupted: sig_atomic_t = 0
func handleStop() {
    signal(SIGINT) { _ in interrupted = 1 }
    signal(SIGTERM) { _ in interrupted = 1 }
}
func checkStop() throws {
    if interrupted != 0 { throw Failure("任务已停止。") }
}

let fm = FileManager.default

// Reject empty downloads, directories, devices and HTTP error pages before fetching audio.
// This is a header check only. setup.zsh verifies the whole default model by SHA-256.
func readableModel(_ url: URL) -> Bool {
    let file = url.resolvingSymlinksInPath()
    guard let meta = try? file.resourceValues(forKeys: [.isRegularFileKey, .fileSizeKey]),
        meta.isRegularFile == true, (meta.fileSize ?? 0) > 4,
        let handle = try? FileHandle(forReadingFrom: file)
    else { return false }
    defer { try? handle.close() }
    return (try? handle.read(upToCount: 4)) == Data("lmgg".utf8)
}

func tool(_ name: String) -> URL? {
    ["/opt/homebrew/bin", "/usr/local/bin", "/usr/bin"].map { URL(fileURLWithPath: $0).appendingPathComponent(name) }
        .first { fm.isExecutableFile(atPath: $0.path) }
}

struct Document {
    let title: String
    let method: String
    let cues: [Cue]
    var duration: Double? = nil
    var decodedSeconds: Double? = nil
    var audio: URL? = nil
    var audioWarning: String? = nil
}

// All intermediate files and tool logs live under one private, per-run directory.
struct Pipeline {
    let temp: URL
    let language: String
    let model: URL
    let forceAudio: Bool
    let dot: Bool

    private func report(_ line: String) {
        if !dot { log(line) }
    }

    private func run(_ name: String, _ args: [String], timeout: Double = 0) throws -> URL {
        try checkStop()
        guard let exe = tool(name) else { throw Failure("未找到 \(name)，请先检查安装。") }
        let p = Process()
        p.executableURL = exe
        p.arguments = args
        p.currentDirectoryURL = temp
        p.standardInput = FileHandle.nullDevice
        if name == "yt-dlp" {
            p.environment = [
                "HOME": temp.path, "TMPDIR": temp.path, "PATH": "/usr/bin:/bin",
                "LANG": "en_US.UTF-8", "PYTHONNOUSERSITE": "1",
            ]
        }
        let out = temp.appendingPathComponent(name + ".out")
        let err = temp.appendingPathComponent(name + ".err")
        try Data().write(to: out)
        try Data().write(to: err)
        let stdout = try FileHandle(forWritingTo: out)
        let stderr = try FileHandle(forWritingTo: err)
        defer {
            try? stdout.close()
            try? stderr.close()
        }
        p.standardOutput = stdout
        p.standardError = stderr
        try p.run()
        let start = ProcessInfo.processInfo.systemUptime
        let progress = try? FileHandle(forReadingFrom: err)
        defer { try? progress?.close() }
        while p.isRunning {
            if interrupted != 0 || (timeout > 0 && ProcessInfo.processInfo.systemUptime - start > timeout) {
                p.terminate()
                for _ in 0..<10 where p.isRunning { Thread.sleep(forTimeInterval: 0.05) }
                if p.isRunning { kill(p.processIdentifier, SIGKILL) }
                p.waitUntilExit()
                try checkStop()
                throw Failure("\(name) 超时，请检查网络或改用本地文件。")
            }
            if !dot, name == "whisper-cli", let data = try? progress?.read(upToCount: 8192),
                let line = String(decoding: data, as: UTF8.self).split(separator: "\n").last(where: {
                    $0.contains("progress = ")
                }),
                let percent = line.split(separator: " ").last
            {
                log("Whisper \(percent)")
            }
            Thread.sleep(forTimeInterval: 0.12)
        }
        try checkStop()
        guard p.terminationStatus == 0 else {
            let lines = (try? String(contentsOf: err, encoding: .utf8))?.split(separator: "\n") ?? []
            let reason = String((lines.last(where: { $0.contains("ERROR") }) ?? lines.last ?? "").prefix(260))
                .replacingOccurrences(of: #"https?://\S+"#, with: "[链接]", options: .regularExpression)
            throw Failure("\(name) 失败（\(p.terminationStatus)）。\(reason)")
        }
        return out
    }

    func archive(_ input: URL, to output: URL) throws {
        let codec = input.pathExtension.lowercased() == "m4a" ? ["-c:a", "copy"] : ["-c:a", "aac", "-b:a", "128k"]
        _ = try run(
            "ffmpeg",
            [
                "-nostdin", "-v", "error", "-protocol_whitelist", "file", "-i", input.path,
                "-map", "0:a:0", "-vn",
            ] + codec + [output.path])
    }

    func local(_ url: URL, title originalTitle: String? = nil) throws -> Document {
        guard (try? url.resourceValues(forKeys: [.isRegularFileKey]).isRegularFile) == true else {
            throw Failure("找不到本地文件。")
        }
        let base = url.deletingPathExtension()
        let title = originalTitle ?? base.lastPathComponent
        if ["srt", "vtt", "txt", "json"].contains(url.pathExtension.lowercased()) {
            guard !forceAudio else { throw Failure("强制听写需要音频或视频文件。") }
            return try Document(title: title, method: "本地文稿", cues: Subtitles.read(url))
        }
        if !forceAudio {
            for ext in ["srt", "vtt", "json"] {
                let sub = base.appendingPathExtension(ext)
                guard
                    (try? sub.resourceValues(forKeys: [.isRegularFileKey, .isSymbolicLinkKey])).map({
                        $0.isRegularFile == true && $0.isSymbolicLink == false
                    }) == true
                else { continue }
                if let rows = try? Subtitles.read(sub) {
                    return Document(title: title, method: "同名字幕", cues: rows, audio: url)
                }
            }
        }
        return try transcribe(url, title: title, streamed: false)
    }

    private func transcribe(_ input: URL, title: String, streamed: Bool, duration: Double? = nil) throws -> Document
    {
        guard readableModel(model) else {
            throw Failure("Whisper 模型不可用 \(model.path)。请用 --model 指定 ggml 模型。")
        }
        report("FFmpeg · 提取单声道 16 kHz 音频")
        let wav = temp.appendingPathComponent("speech.wav")
        let stats = try run(
            "ffmpeg",
            [
                "-nostdin", "-v", "error", "-nostats", "-progress", "pipe:1", "-protocol_whitelist", "file",
                "-i", input.path, "-map", "0:a:0", "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", wav.path,
            ])
        let us = try String(contentsOf: stats, encoding: .utf8).split(separator: "\n").last {
            $0.hasPrefix("out_time_us=")
        }
        let seconds = us.flatMap { Double($0.dropFirst("out_time_us=".count)) }.map { $0 / 1e6 }
        report("Whisper · 本机转写 \(model.lastPathComponent)")
        let stem = temp.appendingPathComponent("speech")
        var args = [
            "-m", model.path, "-f", wav.path, "-l", language, "-t", "4", "-mc", "96",
            "-nth", "0.35", "-lpt", "-0.6", "-oj", "-pp", "-of", stem.path,
        ]
        if MTLCreateSystemDefaultDevice() == nil { args += ["-ng"] }
        _ = try run("whisper-cli", args)
        let rows = try Subtitles.read(stem.appendingPathExtension("json"), speechLanguage: language)
        return Document(
            title: title, method: streamed ? "在线音轨 · Whisper" : "本地音视频 · Whisper",
            cues: rows, duration: duration ?? seconds, decodedSeconds: seconds, audio: input)
    }

    func online(_ url: URL) throws -> Document {
        let site = url.host == "www.youtube.com" ? "youtube" : "bilibili"
        let standard = [
            "--ignore-config", "--no-plugin-dirs", "--no-cookies", "--no-cookies-from-browser",
            "--no-cache-dir", "--no-remote-components", "--no-js-runtimes", "--xff", "never", "--proxy", "",
            "--use-extractors", site, "--no-playlist", "--playlist-items", "1", "--match-filters", "!is_live",
            "--extractor-args", "youtube:skip=translated_subs", "--quiet", "--no-progress", "--socket-timeout", "15",
            "--retries", "1", "--fragment-retries", "1", "--extractor-retries", "1",
            "--abort-on-unavailable-fragments", "--fixup", "never", "--output", "clip.%(ext)s",
        ]
        func fetch(_ args: [String], timeout: Double = 75) throws -> URL {
            try run("yt-dlp", standard + args + ["--", url.absoluteString], timeout: timeout)
        }
        let audioArgs = ["--format", "bestaudio[ext=m4a]/bestaudio", "--max-filesize", "512M"]
        func metadata(_ file: URL) throws -> Metadata {
            guard let meta = try? JSONDecoder().decode(Metadata.self, from: Data(contentsOf: file)) else {
                throw Failure("未取得单条视频信息，请检查链接或提供本地文件。")
            }
            return meta
        }
        func downloadedAudio() throws -> URL {
            let formats = ["m4a", "webm", "opus", "mp3", "aac", "ogg", "flac", "wav", "mka", "mp4"]
            guard let audio = formats.map({ temp.appendingPathComponent("clip." + $0) })
                .first(where: { fm.isReadableFile(atPath: $0.path) })
            else { throw Failure("未取得可用独立音轨，可能超出 512 MB 上限。") }
            return audio
        }
        func download() throws -> URL {
            report("yt-dlp · 获取独立音轨")
            _ = try fetch(audioArgs, timeout: 600)
            return try downloadedAudio()
        }
        func checkTools() throws {
            guard readableModel(model), tool("ffmpeg") != nil, tool("whisper-cli") != nil else {
                throw Failure("需要 FFmpeg、whisper-cli 和本地 ggml 模型，请运行 --check。")
            }
        }
        if dot {
            // Get title and duration in the same request as the audio. No subtitle probe.
            try checkTools()
            let info = try fetch(audioArgs + ["--no-simulate", "--print", "after_move:%(.{title,duration})j"], timeout: 600)
            let audio = try downloadedAudio()
            let meta = try metadata(info)
            return try transcribe(audio, title: meta.title, streamed: true, duration: meta.duration)
        }

        log("yt-dlp · 读取单条视频信息")
        let info = try fetch([
            "--simulate", "--write-subs", "--write-auto-subs", "--print",
            "%(.{title,duration,language,subtitles,automatic_captions})j",
        ])
        let meta = try metadata(info)
        if !forceAudio, let track = meta.track(for: language) {
            do {
                log("yt-dlp · 读取 \(track.code) 字幕")
                _ = try fetch([
                    "--skip-download", track.auto ? "--write-auto-subs" : "--write-subs",
                    "--sub-langs", "^\(track.code)$", "--sub-format", "srt/vtt/json",
                ])
                let files = subtitleTypes.map { temp.appendingPathComponent("clip.\(track.code).\($0)") }
                guard let sub = files.first(where: { fm.isReadableFile(atPath: $0.path) }) else {
                    throw Failure("未收到字幕文件。")
                }
                let rows = try Subtitles.read(sub)
                var doc = Document(
                    title: meta.title, method: "平台字幕 · \(track.code)", cues: rows, duration: meta.duration)
                do { doc.audio = try download() } catch {
                    try checkStop()
                    doc.audioWarning = "已取得字幕，但无法保存音轨。" + error.localizedDescription
                }
                return doc
            } catch {
                try checkStop()
                log("字幕不可用，改试独立音轨。\(error.localizedDescription)")
            }
        }
        try checkTools()
        let audio = try download()
        return try transcribe(audio, title: meta.title, streamed: true, duration: meta.duration)
    }
}

private let subtitleTypes = ["srt", "vtt", "json"]
private struct Metadata: Decodable {
    struct Format: Decodable { let ext: String? }
    let title: String
    let duration: Double?
    let language: String?
    let subtitles: [String: [Format]]?
    let automatic_captions: [String: [Format]]?

    func track(for lang: String) -> (code: String, auto: Bool)? {
        func available(_ tracks: [String: [Format]]?) -> [String] {
            (tracks ?? [:]).compactMap { code, formats in
                guard code.range(of: #"^[a-zA-Z]{2,3}(-[a-zA-Z0-9]{1,12})*$"#, options: .regularExpression) != nil,
                    formats.contains(where: { subtitleTypes.contains($0.ext ?? "") })
                else { return nil }
                return code
            }.sorted()
        }
        func base(_ code: String) -> String {
            let tag = code.hasPrefix("ai-") ? String(code.dropFirst(3)) : code
            return String(tag.prefix { $0 != "-" }).lowercased()
        }
        // YouTube marks its unmodified speech track with -orig. Bilibili
        // reports its ai-xx tracks alongside manually uploaded captions.
        let manual = available(subtitles)
        let originals = available(automatic_captions).filter { $0.hasSuffix("-orig") }
        let tracks = manual.filter { !$0.hasPrefix("ai-") } + originals + manual.filter { $0.hasPrefix("ai-") }
        let detected = originals.first ?? language ?? (Set(manual.map(base)).count == 1 ? manual.first : nil)
        guard let wanted = lang == "auto" ? detected : lang,
            let code = tracks.first(where: { base($0) == base(wanted) })
        else { return nil }
        return (code, originals.contains(code))
    }
}
