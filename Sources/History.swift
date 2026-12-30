import AppKit
import QuickLookThumbnailing

/// One successful grab: the files it saved and where they came from.
struct Grab: Codable, Hashable {
    var id: String
    var date: Date
    var files: [String]
    /// The post or page the files came from.
    var page: String?
    /// "Instagram", or the host on sites Grabbit has no file for.
    var site: String?
    /// Who posted it, when the downloader could tell.
    var account: String?
    /// Whose picture it is, when the page says: "Kari Nordmann / NTB".
    var by: String?
    /// When the haul it belongs to began, and which of the files came in that one, if not all of them.
    var haul: Date?
    var came: [String]?
    /// When someone asked for it. The one that was asked for first can be done last.
    var asked: Date?
    /// Its files were moved or deleted. It's only kept for as long as it's in the last haul, which has to say so.
    var gone: Bool?

    static let videoExtensions: Set<String> = ["mp4", "mov", "m4v", "webm", "mkv"]
    static let soundExtensions: Set<String> = ["mp3", "m4a", "aac", "wav", "aif", "aiff", "flac", "ogg", "opus", "wma", "caf", "mid", "midi"]

    var urls: [URL] { files.map { URL(fileURLWithPath: $0, isDirectory: false) } }
    var existing: [URL] { urls.filter(Disk.has) }
    var isVideo: Bool { first(in: Grab.videoExtensions) }
    var isSound: Bool { first(in: Grab.soundExtensions) }
    private func first(in kinds: Set<String>) -> Bool {
        urls.first.map { kinds.contains($0.pathExtension.lowercased()) } ?? false
    }
    var pageURL: URL? { page.flatMap { URL(string: $0) }.flatMap { ["http", "https"].contains($0.scheme ?? "") ? $0 : nil } }

    /// "Instagram", or the page's host, or nothing.
    var siteName: String? {
        if let site, !site.isEmpty { return site }
        return pageURL?.host.map { $0.hasPrefix("www.") ? String($0.dropFirst(4)) : $0 }
    }

    /// The account as people write it: @natgeo, u/spez, or a display name as it is.
    var handle: String? {
        guard let name = account?.trimmingCharacters(in: .whitespaces), !name.isEmpty else { return nil }
        if name.hasPrefix("@") || name.hasPrefix("u/") || name.contains(" ") { return name }
        return (siteName == "Reddit" ? "u/" : "@") + name
    }

    /// "Instagram · @natgeo"
    var title: String {
        [siteName, handle].compactMap { $0 }.joined(separator: " · ").nonEmpty
            ?? urls.first?.lastPathComponent ?? "Grab"
    }

    /// A credit line for a caption: "Photo: @natgeo / Instagram", or "Photo: Kari Nordmann / NTB".
    var credit: String {
        let kinds = urls.map { $0.pathExtension.lowercased() }
        let videos = kinds.filter(Grab.videoExtensions.contains).count
        let kind = kinds.allSatisfy(Grab.soundExtensions.contains) ? "Sound"
            : kinds.allSatisfy(["svg", "ai", "eps"].contains) ? "Illustration"
            : kinds.allSatisfy { $0 == "pdf" } ? "Document"
            : videos == 0 ? (files.count > 1 ? "Photos" : "Photo")
            : videos == files.count ? (files.count > 1 ? "Videos" : "Video") : "Photos and video"
        // "X (Twitter)" is credited as X.
        let site = siteName?.replacingOccurrences(of: #"\s*\(.*\)$"#, with: "", options: .regularExpression)
        let source = by?.nonEmpty ?? [handle, site].compactMap { $0 }.joined(separator: " / ")
        return source.isEmpty ? kind : "\(kind): \(source)"
    }

    /// Whether a word is in what the search field looks through. In Turkish, i isn't the small letter of I, and "instagram"
    /// wouldn't find Instagram. So the names are also read as in English.
    static func finds(_ word: String, in text: String, _ locale: Locale = .current) -> Bool {
        let ways: [Locale?] = "I".lowercased(with: locale) == "i" ? [locale] : [locale, nil]
        return ways.contains { text.range(of: word, options: [.caseInsensitive, .diacriticInsensitive], locale: $0) != nil }
    }

    /// What the search field looks through.
    var searchText: String {
        ([siteName, account, handle, by, page] + urls.map(\.lastPathComponent)).compactMap { $0 }.joined(separator: " ")
    }
}

private extension String {
    var nonEmpty: String? { isEmpty ? nil : self }
}

/// The grabs, newest first, in ~/Library/Application Support/Grabbit/history.json.
final class History {
    static let shared = History(file: Config.supportFolder.appendingPathComponent("history.json"))
    static let didChange = Notification.Name("GrabbitHistoryDidChange")
    static let limit = 500
    /// So long without a grab, and the next one begins a new haul.
    static let pause: TimeInterval = 10 * 60

    let file: URL
    private(set) var grabs: [Grab] = []
    /// Those to show.
    var listed: [Grab] { grabs.filter { $0.gone != true } }

    private var needsBackup = false

    private struct Entry: Decodable {
        let grab: Grab?
        init(from decoder: Decoder) { grab = try? Grab(from: decoder) }
    }

    init(file: URL, grabs: [Grab]? = nil) {
        self.file = file
        if let grabs {
            self.grabs = grabs
            return
        }
        do {
            let data = try Data(contentsOf: file)
            let decoder = JSONDecoder()
            decoder.dateDecodingStrategy = .iso8601
            let entries = try decoder.decode([Entry].self, from: data)
            self.grabs = entries.compactMap(\.grab)
            needsBackup = entries.count != self.grabs.count
        } catch CocoaError.fileReadNoSuchFile {
            // First run.
        } catch { needsBackup = true }
    }

    /// Adds a grab at the top. The same files again move their entry to the top instead. So do more
    /// files that include them, when the rest of a post came through later, and fewer, when some of
    /// them were deleted in Finder, also if those came again with other names.
    /// picked: those someone took now, when the files are more than that. asked: when someone asked for it.
    func record(files: [String], picked: [String]? = nil, page: String?, site: String?, account: String?, by: String? = nil,
                asked: Date? = nil, date: Date = Date()) {
        guard !files.isEmpty else { return }
        var grab = Grab(id: UUID().uuidString, date: date, files: files, page: page, site: site, account: account, by: by)
        grab.asked = asked
        grab.haul = isAfterPause(asked ?? date) ? date : grabs[0].haul ?? grabs[0].date
        var came = Set(picked ?? files)
        let paths = Set(files)
        let samePost = { (old: Grab) in
            let others = old.files.filter { !paths.contains($0) }
            return others.isEmpty || paths.isSubset(of: old.files) || others.count < old.files.count && others.allSatisfy { path in
                Disk.ask(URL(fileURLWithPath: path, isDirectory: false)) { History.isGone(path) } ?? false
            }
        }
        if let old = grabs.first(where: samePost) {
            grabs.removeAll(where: samePost)
            grab.id = old.id
            if old.haul == grab.haul { came.formUnion(old.came ?? old.files) }
            // One picture of a post that is all here already. The others are still part of it.
            let others = Set(old.files.filter { !paths.contains($0) && Disk.has(URL(fileURLWithPath: $0, isDirectory: false)) })
            if !others.isEmpty { grab.files = old.files.filter { paths.contains($0) || others.contains($0) } }
            grab.page = page ?? old.page
            grab.site = site ?? old.site
            grab.account = account ?? old.account
            grab.by = by ?? old.by
        }
        if !came.isSuperset(of: grab.files) { grab.came = grab.files.filter(came.contains) }
        grabs.insert(grab, at: 0)
        if grabs.count > History.limit { grabs.removeLast(grabs.count - History.limit) }
        changed()
    }

    /// Whether what is asked for now begins a new haul. A download that took long counts from when it was done.
    func isAfterPause(_ asked: Date) -> Bool { grabs.first.map { asked.timeIntervalSince($0.date) > History.pause } ?? true }

    /// All grabs since the last pause.
    private var lately: [Grab] { grabs.filter { $0.id == grabs[0].id || $0.haul != nil && $0.haul == grabs[0].haul } }

    /// Their files, in the order they were asked for.
    var haul: [URL] {
        var seen: Set<String> = []
        return lately.reversed()
            .sorted { ($0.asked ?? $0.date) < ($1.asked ?? $1.date) }.flatMap { $0.came ?? $0.files }
            .filter { seen.insert($0).inserted }.map { URL(fileURLWithPath: $0, isDirectory: false) }
    }

    func remove(ids: Set<String>) {
        let before = grabs.count
        grabs.removeAll { ids.contains($0.id) }
        if grabs.count != before { changed() }
    }

    /// Puts removed grabs back where they were, except those whose files were grabbed again meanwhile.
    func restore(_ removed: [Grab]) {
        let known = Set(grabs.map { Set($0.files) })
        let back = removed.filter { !known.contains(Set($0.files)) }
        guard !back.isEmpty else { return }
        grabs = Array((grabs + back).sorted { $0.date > $1.date }.prefix(History.limit))
        changed()
    }

    /// Drops grabs whose files are all gone. Without those of the last haul, an older one would be copied in its place.
    func prune(completion: @escaping () -> Void = {}) {
        // A scan of 500 grabs can involve thousands of files on a network drive.
        let snapshot = grabs
        DispatchQueue.global(qos: .utility).async {
            let missing = Set(snapshot.filter { $0.files.allSatisfy(History.isGone) })
            DispatchQueue.main.async {
                // A grab saved again during the scan keeps its ID but has a new date.
                let before = self.grabs, lately = Set(self.lately.map(\.id))
                self.grabs.removeAll { missing.contains($0) && !lately.contains($0.id) }
                for i in self.grabs.indices { self.grabs[i].gone = missing.contains(self.grabs[i]) ? true : nil }
                if self.grabs != before { self.changed() }
                completion()
            }
        }
    }

    /// Moved or deleted in Finder. When the folder isn't there either, it may only have another name now, or be on a drive
    /// that isn't connected. But the pictures of a whole page have a folder of their own, and that can be deleted as one.
    private static func isGone(_ path: String) -> Bool {
        guard access(path, F_OK) != 0, errno == ENOENT else { return false }
        let file = URL(fileURLWithPath: path, isDirectory: false)
        var folder = file.deletingLastPathComponent()
        if file.lastPathComponent.range(of: #"^\d+_"#, options: .regularExpression) != nil { folder.deleteLastPathComponent() }
        return access(folder.path, F_OK) == 0
    }

    /// True for a file on an external drive or network share that isn't mounted now.
    static func onMissingDrive(_ url: URL) -> Bool {
        let parts = url.standardized.pathComponents
        guard parts.count > 2, parts[1] == "Volumes" else { return false }
        return !Disk.has(URL(fileURLWithPath: "/Volumes/" + parts[2], isDirectory: true))
    }

    func recent(_ count: Int) -> [Grab] {
        // Each is asked about once. A slow drive can answer now, and not in time a moment later.
        var found: [Grab] = []
        for grab in grabs where grab.urls.contains(where: Disk.has) {
            found.append(grab)
            if found.count == count { break }
        }
        return found
    }

    private func changed() {
        save()
        NotificationCenter.default.post(name: History.didChange, object: self)
    }

    private func save() {
        let encoder = JSONEncoder()
        encoder.dateEncodingStrategy = .iso8601
        encoder.outputFormatting = [.prettyPrinted, .sortedKeys, .withoutEscapingSlashes]
        guard let data = try? encoder.encode(grabs) else { return }
        try? FileManager.default.createDirectory(at: file.deletingLastPathComponent(), withIntermediateDirectories: true)
        if needsBackup {
            do { try preserveInvalidFile(file) } catch { return }
            needsBackup = false
        }
        try? data.write(to: file, options: .atomic)
    }
}

/// Quick Look thumbnails of saved files, pictures and videos alike, made once and kept in memory.
final class Thumbnails {
    static let shared = Thumbnails()
    private let cache = NSCache<NSString, NSImage>()

    init() { cache.totalCostLimit = 60_000_000 }  // bytes of pixels

    func forget() { cache.removeAllObjects() }

    func cached(_ url: URL, size: CGSize) -> NSImage? {
        cache.object(forKey: key(url, size))
    }

    /// Calls back on the main queue. Falls back to the file's Finder icon.
    func load(_ url: URL, size: CGSize, scale: CGFloat, done: @escaping (NSImage) -> Void) {
        let key = key(url, size)
        if let image = cache.object(forKey: key) { done(image); return }
        let request = QLThumbnailGenerator.Request(fileAt: url, size: size, scale: scale, representationTypes: .thumbnail)
        QLThumbnailGenerator.shared.generateBestRepresentation(for: request) { [cache] representation, _ in
            DispatchQueue.main.async {
                let image = representation?.nsImage ?? Disk.icon(url)
                if let pixels = representation?.cgImage {
                    cache.setObject(image, forKey: key, cost: pixels.bytesPerRow * pixels.height)
                }
                done(image)
            }
        }
    }

    private func key(_ url: URL, _ size: CGSize) -> NSString {
        "\(Int(size.width))x\(Int(size.height)):\(Thumbnails.version(url))" as NSString
    }

    /// The file as it is now. Someone can crop a picture or trim a film, and save it in the same place.
    static func version(_ url: URL) -> String {
        Disk.ask(url) {
            var about = stat()
            guard stat(url.path, &about) == 0 else { return url.path }
            return "\(about.st_mtimespec.tv_sec).\(about.st_mtimespec.tv_nsec):\(url.path)"
        } ?? url.path
    }
}
