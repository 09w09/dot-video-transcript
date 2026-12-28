import Foundation

// Match the installer's $HOME even when Foundation resolves the login account's home.
let userHome: URL = {
    if let home = ProcessInfo.processInfo.environment["HOME"], home.hasPrefix("/") {
        return URL(fileURLWithPath: home, isDirectory: true)
    }
    return fm.homeDirectoryForCurrentUser
}()
let library = userHome.appendingPathComponent("Movies/VideoTranscript")

func identity(_ link: URL?, _ file: URL?) throws -> String {
    if let link {
        let url = link.absoluteString
        return url.hasSuffix("?p=1") ? String(url.dropLast(4)) : url
    }
    guard let file else { throw Failure(usage) }
    let values = try file.resourceValues(forKeys: [.fileSizeKey, .contentModificationDateKey])
    return [
        file.resolvingSymlinksInPath().path, String(values.fileSize ?? 0),
        String(values.contentModificationDate?.timeIntervalSince1970 ?? 0),
    ].joined(separator: "|")
}

func existing(_ key: String, in root: URL, requireAudio: Bool = false) throws -> [String: Any]? {
    let dirs = try fm.contentsOfDirectory(
        at: root, includingPropertiesForKeys: [.isSymbolicLinkKey, .isDirectoryKey],
        options: [.skipsHiddenFiles])
    var newest = -Double.infinity
    var result: [String: Any]?
    for dir in dirs {
        try checkStop()
        guard let meta = try? dir.resourceValues(forKeys: [.isSymbolicLinkKey, .isDirectoryKey]),
            meta.isDirectory == true, meta.isSymbolicLink == false
        else { continue }
        func usable(_ url: URL) -> Bool {
            guard let v = try? url.resourceValues(forKeys: [.isRegularFileKey, .isSymbolicLinkKey, .fileSizeKey])
            else { return false }
            return v.isRegularFile == true && v.isSymbolicLink == false && (v.fileSize ?? 0) > 0
        }
        let record = dir.appendingPathComponent(".record.json")
        guard usable(record), let data = try? Data(contentsOf: record),
            var info = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
            info["key"] as? String == key, let saved = info["saved"] as? Double, saved > newest
        else { continue }
        // Directory enumeration can expand /var to /private/var. Keep the same
        // spelling as the caller's output root, just like the initial save.
        let entry = root.appendingPathComponent(dir.lastPathComponent, isDirectory: true)
        for ext in ["txt", "md", "srt", "audio"] {
            let url = entry.appendingPathComponent(ext == "audio" ? "audio.m4a" : "transcript." + ext)
            info[ext] = usable(url) ? url.path : nil
        }
        guard info[requireAudio ? "audio" : "txt"] != nil else { continue }
        newest = saved
        result = info
    }
    return result
}
