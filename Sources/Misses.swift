import Foundation

/// A short log on this Mac of the grabs that didn't work, so it's possible to find out why afterwards. One line each,
/// the newest last, in ~/Library/Application Support/Grabbit/misses.log. Nothing is sent anywhere.
enum Misses {
    static let limit = 200
    static var file = Config.supportFolder.appendingPathComponent("misses.log")
    private static let desk = DispatchQueue(label: "grabbit-misses", qos: .utility)
    private static let clock: DateFormatter = {
        let clock = DateFormatter()
        clock.locale = Locale(identifier: "en_US_POSIX")
        clock.dateFormat = "yyyy-MM-dd HH:mm:ss"
        return clock
    }()

    /// how: "shortcut", "rabbit", "download" and so on. app: the browser, or what else was in front. seen: what the
    /// pointer was on. since: when it was asked for.
    static func note(_ how: String, _ reason: String, app: String? = nil, page: String? = nil, seen: String? = nil,
                     message: String? = nil, since: Date? = nil) {
        let line = self.line(how, reason, app: app, page: page, seen: seen, message: message, since: since)
        desk.async { add(line) }
    }

    static func line(_ how: String, _ reason: String, app: String? = nil, page: String? = nil, seen: String? = nil,
                     message: String? = nil, since: Date? = nil, now: Date = Date()) -> String {
        let took = since.map { String(format: "%.1f s", locale: clock.locale, now.timeIntervalSince($0)) }
        return [clock.string(from: now), UpdateFiles.current, how, app, reason, page.flatMap(address), seen, message, took]
            .compactMap { $0?.split(whereSeparator: \.isNewline).joined(separator: " ").prefix(400) }
            .filter { !$0.isEmpty }.joined(separator: " | ")
    }

    /// The page without what comes after the ?, which can be a key to something. nil for what isn't on the web.
    static func address(_ page: String) -> String? {
        guard var parts = URLComponents(string: String(page.prefix(4096))), ["http", "https"].contains(parts.scheme ?? "") else { return nil }
        (parts.query, parts.fragment, parts.user, parts.password) = (nil, nil, nil, nil)
        return parts.string
    }

    /// The last one, if it was in the last few minutes. For a bug report, when someone wants it there.
    static func recent(_ minutes: Double = 10, now: Date = Date()) -> String? {
        let text = desk.sync { try? String(contentsOf: file, encoding: .utf8) }
        guard let line = text?.split(separator: "\n").last, let date = clock.date(from: String(line.prefix(19))),
              (0...minutes * 60).contains(now.timeIntervalSince(date)) else { return nil }
        return String(line)
    }

    /// Writes the line and forgets the oldest ones.
    static func add(_ line: String) {
        let old = (try? String(contentsOf: file, encoding: .utf8)) ?? ""
        let lines = (old.split(separator: "\n") + [Substring(line)]).suffix(limit)
        try? FileManager.default.createDirectory(at: file.deletingLastPathComponent(), withIntermediateDirectories: true)
        try? Data((lines.joined(separator: "\n") + "\n").utf8).write(to: file, options: .atomic)
        // Which pages someone was on is nobody else's business.
        try? FileManager.default.setAttributes([.posixPermissions: 0o600], ofItemAtPath: file.path)
    }
}
