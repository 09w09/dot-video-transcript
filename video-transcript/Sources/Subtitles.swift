import Foundation

struct Cue {
    let id: Int
    let start: Double
    let end: Double
    let text: String
    var timed: Bool { end > start }
    var label: String { timed ? timestamp(start) : "第 \(id) 段" }
}

func timestamp(_ value: Double, srt: Bool = false) -> String {
    let ms = Int((value * 1000).rounded())
    let seconds = ms / 1000
    let hours = seconds / 3600
    let clock = String(format: "%02d:%02d", seconds / 60 % 60, seconds % 60)
    let prefix = hours > 0 || srt ? String(format: "%02d:", hours) : ""
    return prefix + clock + (srt ? String(format: ",%03d", ms % 1000) : "")
}

enum Subtitles {
    private static let trim = CharacterSet.whitespacesAndNewlines
    private static let clock = #"(?:[0-9]{1,3}:)?[0-9]{1,3}:[0-5][0-9](?:[.,][0-9]{1,3})?"#
    private static let interval = try! NSRegularExpression(pattern: #"^(\#(clock))\s*-->\s*(\#(clock))(?:\s|$)"#)
    private static let stamp = try! NSRegularExpression(
        pattern: #"^[\[（(]?(?:\s*)(\#(clock))(?=$|\s|[\]）)]|[\p{Han}])[\]）)]?\s*(.*)$"#)

    private static func fields(_ expr: NSRegularExpression, _ line: String) -> [String]? {
        guard let match = expr.firstMatch(in: line, range: NSRange(line.startIndex..., in: line)) else { return nil }
        return (1..<match.numberOfRanges).map { (line as NSString).substring(with: match.range(at: $0)) }
    }

    private static func seconds(_ timestamp: String) -> Double {
        timestamp.replacingOccurrences(of: ",", with: ".").split(separator: ":")
            .reduce(0) { $0 * 60 + (Double($1) ?? 0) }
    }

    private static func parse(_ text: String, ext: String, speechLanguage: String?) throws -> [Cue] {
        try checkStop()
        let input = text.trimmingCharacters(in: trim.union(CharacterSet(charactersIn: "\u{feff}")))
        let empty = Failure("没有读到有效的字幕或文字，请检查文件内容。")
        guard !input.isEmpty else { throw empty }
        var result: [Cue] = []
        func append(_ text: String, _ start: Double = 0, _ end: Double = 0) {
            let body = text.trimmingCharacters(in: trim)
            guard !body.isEmpty, start >= 0, end > start || (start == 0 && end == 0), end < 1e8 else { return }
            result.append(Cue(id: result.count + 1, start: start, end: end, text: body))
        }
        if ext == "json",
            let root = try? JSONSerialization.jsonObject(with: Data(input.utf8))
        {
            // Bilibili, Python Whisper, whisper.cpp (millisecond offsets).
            let dict = root as? [String: Any]
            let detected = (dict?["result"] as? [String: Any])?["language"] as? String
            let simplify = speechLanguage == "zh" || (speechLanguage == "auto" && detected == "zh")
            let items = dict?["body"] ?? dict?["segments"] ?? dict?["transcription"] ?? root
            guard let rows = items as? [[String: Any]] else { throw empty }
            for row in rows {
                try checkStop()
                guard var text = (row["content"] ?? row["text"]) as? String else { continue }
                if simplify { text = text.applyingTransform(StringTransform("Hant-Hans"), reverse: false) ?? text }
                if let a = (row["from"] ?? row["start"]) as? Double,
                    let b = (row["to"] ?? row["end"]) as? Double
                {
                    append(text, a, b)
                } else if let ms = row["offsets"] as? [String: Double], let a = ms["from"], let b = ms["to"] {
                    append(text, a / 1000, b / 1000)
                } else if let times = row["timestamps"] as? [String: String],
                    let a = times["from"], let b = times["to"]
                {
                    append(text, seconds(a), seconds(b))
                }
            }
        } else if ext == "json" {
            throw Failure("请检查 JSON 字幕格式。")
        } else {
            let lines = input.split(omittingEmptySubsequences: false, whereSeparator: \.isNewline)
                .map { $0.trimmingCharacters(in: trim) }
            if ext == "srt" || ext == "vtt" || input.hasPrefix("WEBVTT")
                || lines.contains(where: { fields(interval, $0) != nil })
            {
                let badTiming = Failure("字幕时间码无效。")
                if lines.contains(where: { $0.contains("-->") && fields(interval, $0) == nil }) { throw badTiming }
                var i = 0
                while i < lines.count {
                    try checkStop()
                    defer { i += 1 }
                    guard let pair = fields(interval, lines[i]) else { continue }
                    let start = seconds(pair[0])
                    let end = seconds(pair[1])
                    guard end > start else { throw badTiming }
                    var body: [String] = []
                    while i + 1 < lines.count, !lines[i + 1].isEmpty, fields(interval, lines[i + 1]) == nil {
                        if Int(lines[i + 1]) != nil, i + 2 < lines.count, fields(interval, lines[i + 2]) != nil {
                            break
                        }
                        i += 1
                        let row = lines[i].replacingOccurrences(
                            of: #"</?(?:[a-zA-Z][^>]*|[0-9][0-9:.,]*)>"#, with: "", options: .regularExpression
                        )
                        .replacingOccurrences(of: "&lt;", with: "<").replacingOccurrences(of: "&gt;", with: ">")
                        .replacingOccurrences(of: "&nbsp;", with: " ").replacingOccurrences(of: "&amp;", with: "&")
                        .trimmingCharacters(in: trim)
                        // YouTube rolling WebVTT often repeats the previous caption on its first line.
                        if body.isEmpty, input.hasPrefix("WEBVTT"), let last = result.last,
                            start <= last.end + 0.05, row == last.text
                        {
                            continue
                        }
                        if !row.isEmpty { body.append(row) }
                    }
                    append(body.joined(separator: " "), start, end)
                }
            } else {
                // Pasted transcript timestamps may be on their own line. Without timestamps,
                // keep short paragraphs and use zero bounds when no timing was supplied.
                var start: Double?
                var body: [String] = []
                for line in lines where !line.isEmpty {
                    try checkStop()
                    if let parts = fields(stamp, line) {
                        let time = seconds(parts[0])
                        if let previous = start {
                            append(body.joined(separator: " "), previous, time > previous ? time : previous + 1)
                        } else {
                            // Preserve an untimed introduction, omitting only known player headings.
                            let headings = ["transcript", "search in video", "文稿", "转写文稿", "视频字幕", "在视频中搜索"]
                            while let last = result.last, headings.contains(last.text.lowercased()) {
                                result.removeLast()
                            }
                        }
                        start = time
                        body = parts[1].isEmpty ? [] : [parts[1]]
                    } else if start != nil {
                        body.append(line)
                    } else {
                        var chunk = ""
                        var length = 0
                        for char in line {
                            chunk.append(char)
                            length += 1
                            if length >= 200 || (length >= 90 && "。！？.!? ".contains(char)) {
                                append(chunk)
                                chunk = ""
                                length = 0
                            }
                        }
                        append(chunk)
                    }
                }
                if let start { append(body.joined(separator: " "), start, start + 3) }
            }
        }
        guard !result.isEmpty else { throw empty }
        return result
    }

    // MARK: - Video identity and local matches

    private static let bilibiliID = #"^(?:BV[0-9a-zA-Z]{10}|av[0-9]{1,18})$"#
    private static let youtubeID = #"^[0-9a-zA-Z_-]{11}$"#
    private static let link = try! NSRegularExpression(
        pattern:
            #"(?i)^((?:https?://)?(?:(?:www\.|m\.|music\.)?(?:bilibili\.com|youtube\.com)|youtu\.be)/[a-z0-9_./?&=%+#-]+)"#
    )

    static func source(_ text: String) -> URL? {
        let input = text.trimmingCharacters(in: trim)
        let bRoot = "https://www.bilibili.com/video/"
        if input.range(of: bilibiliID, options: .regularExpression) != nil { return URL(string: bRoot + input) }
        guard var candidate = fields(link, input)?.first, candidate == input else { return nil }
        if !candidate.contains("://") { candidate = "https://" + candidate }
        guard let parts = URLComponents(string: candidate), let host = parts.host?.lowercased() else { return nil }
        let path = parts.path.split(separator: "/").map(String.init)
        func query(_ name: String) -> String? { parts.queryItems?.first { $0.name == name }?.value }
        if ["bilibili.com", "www.bilibili.com", "m.bilibili.com"].contains(host) {
            guard path.count == 2, path[0] == "video",
                path[1].range(of: bilibiliID, options: .regularExpression) != nil
            else { return nil }
            if let p = query("p") {
                guard let page = Int(p), page > 0 else { return nil }
                return URL(string: bRoot + path[1] + "?p=\(page)")
            }
            return URL(string: bRoot + path[1])
        }
        let id: String?
        if host == "youtu.be", path.count == 1 {
            id = path[0]
        } else if ["youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"].contains(host) {
            if path == ["watch"] {
                id = query("v")
            } else if path.count == 2, ["shorts", "embed", "live"].contains(path[0]) {
                id = path[1]
            } else {
                return nil
            }
        } else {
            return nil
        }
        guard let id, id.range(of: youtubeID, options: .regularExpression) != nil else { return nil }
        return URL(string: "https://www.youtube.com/watch?v=" + id)
    }

    static func jump(_ url: URL, seconds: Double) -> URL {
        guard var parts = URLComponents(url: url, resolvingAgainstBaseURL: false) else { return url }
        let offset = seconds.isFinite ? Int(max(0, min(1e8, seconds))) : 0
        parts.queryItems = (parts.queryItems ?? []) + [URLQueryItem(name: "t", value: String(offset))]
        return parts.url ?? url
    }

    static func matching(_ url: URL, folder: URL) -> URL? {
        guard let safe = source(url.absoluteString),
            let parts = URLComponents(url: safe, resolvingAgainstBaseURL: false),
            let files = try? FileManager.default.contentsOfDirectory(
                at: folder, includingPropertiesForKeys: nil, options: [.skipsHiddenFiles])
        else { return nil }
        let id = parts.queryItems?.first(where: { $0.name == "v" })?.value ?? safe.lastPathComponent
        let page = parts.queryItems?.first(where: { $0.name == "p" })?.value ?? "1"
        // Avoid matching a partial ID, a different page, or a metadata file such as .info.json.
        let ranked = ["srt", "vtt", "json", "txt"]
        let tagged = #"(?:^\#(id)|\[\#(id)\])[_ .-][Pp]0*\#(page)$|\[\#(id)_[Pp]0*\#(page)\]$"#
        let matches = files.filter { file in
            guard ranked.contains(file.pathExtension.lowercased()) else { return false }
            guard let meta = try? file.resourceValues(forKeys: [.isRegularFileKey, .isSymbolicLinkKey]),
                meta.isRegularFile == true, meta.isSymbolicLink == false
            else { return false }
            let base = file.deletingPathExtension().lastPathComponent
            if base.range(of: tagged, options: .regularExpression) != nil { return true }
            if base == id { return page == "1" }
            guard base.hasSuffix("[\(id)]") else { return false }
            let prefix = String(base.dropLast(id.count + 2))
            if let marker = prefix.range(
                of: #"(?:^|[\s_–.\[-])[Pp][0-9]+(?:[\] ._–-]|$)"#, options: .regularExpression)
            {
                return Int(prefix[marker].filter(\.isNumber)) == Int(page)
            }
            return page == "1"
        }
        return matches.min { a, b in
            let aRank = ranked.firstIndex(of: a.pathExtension.lowercased()) ?? ranked.count
            let bRank = ranked.firstIndex(of: b.pathExtension.lowercased()) ?? ranked.count
            return aRank == bRank ? a.lastPathComponent < b.lastPathComponent : aRank < bRank
        }
    }

    // MARK: - Local files and speech recognition

    static func read(_ file: URL, speechLanguage: String? = nil) throws -> [Cue] {
        guard let size = try file.resourceValues(forKeys: [.fileSizeKey]).fileSize, size <= 32 * 1024 * 1024 else {
            throw Failure("请导入小于 32 MB 的字幕文件。")
        }
        let data = try Data(contentsOf: file)
        let encoding: String.Encoding =
            data.starts(with: [0xfe, 0xff]) || data.starts(with: [0xff, 0xfe]) ? .utf16 : .utf8
        guard let text = String(data: data, encoding: encoding) else { throw Failure("请将字幕另存为 UTF-8 编码后导入。") }
        return try parse(text, ext: file.pathExtension.lowercased(), speechLanguage: speechLanguage)
    }

}
