import Foundation

let usage = """
    用法
      read-video --file 音视频或字幕 [--link 原视频地址] [选项]
      read-video --link 视频地址 [选项]
      read-video --check [--model 模型路径]

    --file 始终离线，支持 SRT、VTT、TXT、JSON 字幕和本地音视频。
    --link 支持 B 站和 YouTube 单条视频。先查本机文稿和字幕，未命中才联网。
    默认优先尝试平台字幕，向标准输出写入 JSON，进度和错误写入标准错误。

    选项
      --agent        只向标准输出写 TXT 路径，质量警告写标准错误，联网时直接取音轨。兼容 --dot。
      --offline      禁止联网
      --transcribe   跳过文稿和字幕，优先用归档音频重新听写
      --folder 目录   本地字幕搜索目录（默认当前目录）
      --output 目录   文稿库（默认 ~/Movies/VideoTranscript）
      --lang 语言     auto（默认）、zh、en、ja、ko
      --model 路径    指定本地 Whisper GGML 模型
      --check        检查本地字幕、音视频和在线音轨转写所需的依赖
      --help, -h     查看用法
    """
let defaultModel = userHome.appendingPathComponent(".cache/whisper/ggml-small.bin")

func log(_ text: String) { FileHandle.standardError.write(Data((text + "\n").utf8)) }

func checkDependencies(_ model: URL) throws {
    var missing = [String]()
    for name in ["yt-dlp", "ffmpeg", "whisper-cli"] {
        if let exe = tool(name) {
            print("✓ \(exe.path)")
        } else {
            print("缺少 \(name)")
            missing.append(name)
        }
    }
    if readableModel(model) {
        print("✓ \(model.path)")
    } else {
        print("模型不可用 \(model.path)")
        missing.append("Whisper 模型")
    }
    func status(_ required: [String]) -> String {
        required.isEmpty ? "可用" : "缺少 " + required.joined(separator: "、")
    }
    let missingLocal = missing.filter { $0 != "yt-dlp" }
    print("本地字幕导入　可用")
    print("本地音视频转写　\(status(missingLocal))")
    print("在线音轨转写　\(status(missing))")
    if !missingLocal.isEmpty { throw Failure("依赖未齐，仍可导入本地字幕。") }
    if !missing.isEmpty { throw Failure("缺少 yt-dlp，仍可导入字幕和转写本地音视频。") }
}

func escaped(_ string: String) -> String {
    string.split(whereSeparator: \.isNewline).joined(separator: " ")
        .replacingOccurrences(of: "&", with: "&amp;").replacingOccurrences(of: "<", with: "&lt;")
        .replacingOccurrences(of: #"[\\*\x60_\[\]~|]"#, with: #"\\$0"#, options: .regularExpression)
}

func save(_ doc: Document, to root: URL, source: URL?, since start: Date, key: String, pipeline: Pipeline) throws
    -> (path: String, json: Data, warning: String?)
{
    var warnings = [doc.audioWarning].compactMap { $0 }
    var cues = doc.cues
    if let limit = doc.decodedSeconds, limit > 0, cues.contains(where: { $0.end > limit }) {
        // Whisper can extend a final segment beyond the decoded audio.
        cues = cues.compactMap {
            guard $0.start < limit else { return nil }
            return Cue(id: $0.id, start: $0.start, end: min($0.end, limit), text: $0.text)
        }
        guard let last = cues.last else { throw Failure("没有位于音轨时间范围内的有效文字。") }
        warnings.append("识别时间超出音轨，已按音频时长截断。请回听核对 \(last.label) 附近的末句。")
    }
    let title = doc.title.split(whereSeparator: \.isNewline).joined(separator: " ")
    let stem = String(String.UnicodeScalarView(title.unicodeScalars.prefix(32))).components(
        separatedBy: CharacterSet(charactersIn: "/:").union(.controlCharacters)
    )
    .joined(separator: "-").trimmingCharacters(in: .whitespaces.union(CharacterSet(charactersIn: ".")))
    let name = stem.isEmpty ? "视频" : stem
    var dir = root.appendingPathComponent(name, isDirectory: true)
    if fm.fileExists(atPath: dir.path) {
        dir = root.appendingPathComponent(name + "-" + UUID().uuidString.prefix(8), isDirectory: true)
    }
    let txt = dir.appendingPathComponent("transcript.txt")
    let md = dir.appendingPathComponent("transcript.md")
    let srt = dir.appendingPathComponent("transcript.srt")
    var info: [String: Any] = [
        "title": title, "method": doc.method, "segments": cues.count,
        "txt": txt.path, "md": md.path,
    ]
    info["source"] = source?.absoluteString
    info["mediaSeconds"] = doc.duration
    info["decodedSeconds"] = doc.decodedSeconds
    var content = "# \(escaped(title))\n\n\(doc.method) · \(cues.count) 段"
    if let source { content += " · [原视频](\(source.absoluteString))" }
    if let total = doc.duration, let actual = doc.decodedSeconds, total - actual > max(3, total * 0.01) {
        warnings.append("解码音轨短于视频，文稿可能不完整。")
    }
    // Preserve repeated speech verbatim, but flag possible decoder loops for the reader.
    for i in cues.indices where i >= 3 {
        let first = cues[i - 3]
        if cues[(i - 2)...i].allSatisfy({ $0.text == first.text }) {
            warnings.append("\(first.label) 附近有连续重复，可能是识别错误，请回听核实。")
            break
        }
    }
    let warning = warnings.isEmpty ? nil : warnings.joined(separator: "；")
    if let warning {
        info["warning"] = warning
        content += "\n\n> " + warning
    }
    content += "\n\n"
    var plain = ""
    var subtitle = ""
    for cue in cues {
        try checkStop()
        let body = cue.text.split(whereSeparator: \.isNewline).joined(separator: " ")
        plain += "[\(cue.label)] \(body)\n"
        var label = "**\(cue.label)**"
        if let source, cue.timed {
            label = "[\(cue.label)](\(Subtitles.jump(source,seconds:cue.start).absoluteString))"
        }
        content += "\(label)　\(escaped(body))\n\n"
        if cue.timed {
            subtitle += "\(cue.id)\n\(timestamp(cue.start,srt:true)) --> \(timestamp(cue.end,srt:true))\n\(body)\n\n"
        }
    }
    try fm.createDirectory(at: root, withIntermediateDirectories: true)
    try fm.createDirectory(at: dir, withIntermediateDirectories: false, attributes: [.posixPermissions: 0o700])
    do {
        if let input = doc.audio {
            let audio = dir.appendingPathComponent("audio.m4a")
            try pipeline.archive(input, to: audio)
            info["audio"] = audio.path
        }
        try plain.write(to: txt, atomically: true, encoding: .utf8)
        try content.write(to: md, atomically: true, encoding: .utf8)
        if cues.allSatisfy(\.timed) {
            try subtitle.write(to: srt, atomically: true, encoding: .utf8)
            info["srt"] = srt.path
            info["firstStart"] = cues.map(\.start).min()
            info["lastEnd"] = cues.map(\.end).max()
        }
        try checkStop()
        info["key"] = key
        info["saved"] = Date().timeIntervalSince1970
        info["cached"] = false
        info["elapsedSeconds"] = (Date().timeIntervalSince(start) * 100).rounded() / 100
        let json = try JSONSerialization.data(
            withJSONObject: info, options: [.prettyPrinted, .sortedKeys, .withoutEscapingSlashes])
        try json.write(to: dir.appendingPathComponent(".record.json"), options: .atomic)
        return (txt.path, json, warning)
    } catch {
        try? fm.removeItem(at: dir)
        throw error
    }
}

func main() throws {
    let start = Date()
    var options: [String: String] = [:]
    var args = CommandLine.arguments.dropFirst()
    while let argument = args.popFirst() {
        let key = argument == "--dot" ? "--agent" : argument
        guard options[key] == nil else { throw Failure("重复参数 \(key)") }
        switch key {
        case "--help", "-h":
            print(usage)
            return
        case "--agent", "--offline", "--authorized-online", "--transcribe", "--check": options[key] = "yes"
        case "--link", "--file", "--lang", "--model", "--output", "--folder":
            guard let value = args.popFirst(), !value.isEmpty, !value.hasPrefix("--") else {
                throw Failure("\(key) 缺少参数")
            }
            options[key] = value
        default:
            guard key.hasPrefix("-") else { throw Failure("请在链接前加 --link，在本地文件前加 --file。") }
            throw Failure("未知参数 \(key)。请运行 read-video --help 查看用法。")
        }
    }
    func path(_ key: String) -> URL? { options[key].map { URL(fileURLWithPath: $0).standardizedFileURL } }
    let model = path("--model") ?? defaultModel
    if options["--check"] != nil {
        return try checkDependencies(model)
    }
    let link = options["--link"].flatMap(Subtitles.source)
    if options["--link"] != nil && link == nil { throw Failure("请提供 B 站或 YouTube 单条视频的完整地址。") }
    let language = options["--lang"] ?? "auto"
    guard ["auto", "zh", "en", "ja", "ko"].contains(language) else {
        throw Failure("--lang 仅支持 auto、zh、en、ja、ko。")
    }
    // standardizedFileURL strips /private only after the directory exists.
    // Use a stable absolute path before and after the first write.
    let root = options["--output"].map { URL(fileURLWithPath: $0, isDirectory: true).absoluteURL } ?? library
    let file = path("--file")
    let key = try identity(link, file)
    let agent = options["--agent"] != nil
    let forceAudio = options["--transcribe"] != nil
    // Legacy callers may still pass --authorized-online. Offline always wins.
    let offline = options["--offline"] != nil || file != nil
    // An explicit file paired with a link is an import, even if that link is already cached.
    let explicitImport = link != nil && file != nil
    let folder = path("--folder") ?? URL(fileURLWithPath: fm.currentDirectoryPath)
    let offlineMiss = Failure(forceAudio
        ? "离线模式下没有匹配的归档音频。请指定本地音视频。"
        : "离线模式下未找到匹配文稿或有效字幕。未联网。")

    func returnCached() throws -> Bool {
        guard !forceAudio, !explicitImport, fm.fileExists(atPath: root.path),
            var hit = try existing(key, in: root) else { return false }
        if agent, let path = hit["txt"] as? String {
            if let warning = hit["warning"] as? String, !warning.isEmpty { log("警告：\(warning)") }
            print(path)
            return true
        }
        hit["cached"] = true
        hit["elapsedSeconds"] = Date().timeIntervalSince(start)
        let data = try JSONSerialization.data(
            withJSONObject: hit, options: [.prettyPrinted, .withoutEscapingSlashes])
        print(String(decoding: data, as: UTF8.self))
        return true
    }

    // .record.json is committed atomically after the files. Readers need no write permission.
    if try returnCached() { return }
    if offline, file == nil, let link, !forceAudio, Subtitles.matching(link, folder: folder) == nil {
        throw offlineMiss
    }
    try fm.createDirectory(at: root, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
    let lock = open(root.appendingPathComponent(".lock").path, O_CREAT | O_RDWR | O_NOFOLLOW, 0o600)
    guard lock >= 0 else { throw Failure("无法写入文稿目录 \(root.path)，请允许本地任务访问此目录后重试。") }
    defer { close(lock) }
    while flock(lock, LOCK_EX | LOCK_NB) != 0 {
        guard errno == EWOULDBLOCK else { throw Failure("无法锁定文稿目录。") }
        try checkStop()
        Thread.sleep(forTimeInterval: 0.2)
    }
    // Another invocation may have finished the same video while this one was waiting.
    if try returnCached() { return }
    let tmp = fm.temporaryDirectory.appendingPathComponent("video-transcript-" + UUID().uuidString)
    try fm.createDirectory(at: tmp, withIntermediateDirectories: false, attributes: [.posixPermissions: 0o700])
    defer { try? fm.removeItem(at: tmp) }
    let pipeline = Pipeline(temp: tmp, language: language, model: model, forceAudio: forceAudio, report: agent ? nil : log)
    let doc: Document
    if let file {
        doc = try pipeline.local(file)
    } else if forceAudio || (agent && !offline), let prior = try existing(key, in: root, requireAudio: true),
        let audio = prior["audio"] as? String
    {
        pipeline.report?("Whisper · 复用归档音频，重新听写")
        doc = try pipeline.local(URL(fileURLWithPath: audio), title: prior["title"] as? String)
    } else if let link {
        let local = pipeline.forceAudio ? nil : Subtitles.matching(link, folder: folder)
        if let local, let found = try? pipeline.local(local) {
            doc = found
        } else if offline {
            throw offlineMiss
        } else {
            doc = try pipeline.online(link, directAudio: agent)
        }
    } else {
        throw Failure(usage)
    }
    try checkStop()
    let result = try save(doc, to: root, source: link, since: start, key: key, pipeline: pipeline)
    if agent, let warning = result.warning { log("警告：\(warning)") }
    print(agent ? result.path : String(decoding: result.json, as: UTF8.self))
}

handleStop()
do { try main() } catch {
    log(error.localizedDescription)
    exit(1)
}
