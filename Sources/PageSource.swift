import AppKit

/// Where the window to pick pictures from gets them: small copies, and the ones further down the page. The browser makes
/// the copies from what it has already, and Grabbit never opens an address that a page has chosen. shelf() in capture.js
/// is what answers there. It hears a word, and for small which ones: small, browse, stop, leave.
final class PageSource: ShelfSource {
    private let say: (_ what: String, _ entries: [String]) -> Void
    /// How many seconds the browser may be quiet when something was asked for. Those the Mac sleeps don't count.
    private let patience: Double
    /// Whether whoever passes it on is there. It quits with the browser, and nobody says so.
    fileprivate var isThere: () -> Bool = { true }
    private var known: Set<String>, waiting: [String: [(String, CGImage?) -> Void]] = [:]
    private var found: (([ShelfPicture]) -> Void)?, done: ((ShelfEnd) -> Void)?
    private var closed = false, watching = false, quiet = 0.0
    private let darkroom = DispatchQueue(label: "grabbit-shelf", qos: .userInitiated)
    private(set) var canScroll: Bool
    /// The line to the browser, for as long as this is here.
    fileprivate var line: AnyObject?

    init(_ pictures: [ShelfPicture], more: Bool, patience: Double = 20, say: @escaping (_ what: String, _ entries: [String]) -> Void) {
        known = Set(pictures.map(\.entry))
        canScroll = more
        self.patience = patience
        self.say = say
    }

    /// Whether an answer is on its way.
    var waits: Bool { !closed && (!waiting.isEmpty || done != nil) }

    // MARK: ShelfSource

    func small(_ entries: [String], each: @escaping (_ entry: String, _ picture: CGImage?) -> Void) {
        guard !closed else { return }
        let new = entries.filter { waiting[$0] == nil }
        for entry in entries { waiting[entry, default: []].append(each) }
        if !new.isEmpty { ask("small", new) }
    }

    func scroll(found: @escaping ([ShelfPicture]) -> Void, done: @escaping (ShelfEnd) -> Void) {
        guard !closed, self.done == nil else { return }
        (self.found, self.done) = (found, done)
        ask("browse")
    }

    func stopScrolling() { if done != nil, !closed { say("stop", []) } }

    func close() {
        guard !closed else { return }
        closed = true
        say("leave", [])
        (waiting, found, done, line) = ([:], nil, nil, nil)
    }

    deinit { if !closed { say("leave", []) } }

    private func ask(_ what: String, _ entries: [String] = []) {
        quiet = 0
        say(what, entries)
        watch()
    }

    private func watch() {
        guard !watching else { return }
        watching = true
        let pause = min(1, patience / 2)
        DispatchQueue.main.asyncAfter(deadline: .now() + pause) { [weak self] in
            guard let self else { return }
            self.watching = false
            guard self.waits else { return }
            self.quiet += pause
            if self.quiet > self.patience || !self.isThere() { self.gone() } else { self.watch() }
        }
    }

    // MARK: What the page tells

    /// JSON: one answer, or several. In the order they came, and away from the main thread, which has a window to draw.
    func hear(_ data: Data) {
        let all = known.count
        darkroom.async { [weak self] in
            let json = try? JSONSerialization.jsonObject(with: data)
            for told in json as? [[String: Any]] ?? [json as? [String: Any] ?? [:]] {
                // Nobody needs them once the window is closed.
                let copies = (told["small"] as? [[String]] ?? []).filter { $0.count == 2 }.map { ($0[0], self == nil ? nil : PageSource.picture($0[1], of: all)) }
                DispatchQueue.main.async { self?.hear(told, copies) }
            }
        }
    }

    private func hear(_ told: [String: Any], _ copies: [(String, CGImage?)]) {
        guard !closed else { return }
        quiet = 0
        for (entry, picture) in copies { waiting.removeValue(forKey: entry)?.forEach { $0(entry, picture) } }
        if let links = told["links"] as? [String] {
            let room = max(0, ShelfWindow.most - known.count)
            let new = ShelfPicture.list(links, told["sizes"] as? [[Int]] ?? []).filter { !known.contains($0.entry) }.prefix(room).filter { known.insert($0.entry).inserted }
            if !new.isEmpty { found?(new) }
        }
        if told["gone"] != nil { gone() } else if told["end"] != nil {
            canScroll = told["more"] as? Bool ?? false
            ended(told["left"] != nil ? .gone : !canScroll ? .bottom : told["hidden"] != nil ? .hidden : .stopped)
        }
    }

    /// Someone closed the page or went on to another one, or the browser has quit.
    func gone() {
        guard !closed else { return }
        let left = waiting
        waiting = [:]
        for (entry, each) in left { each.forEach { $0(entry, nil) } }
        canScroll = false
        ended(.gone)
    }

    private func ended(_ why: ShelfEnd) {
        let done = done
        (found, self.done) = (nil, nil)
        done?(why)
    }

    /// The browser has made it small already. In Aside, one that the page may not read comes as it is. all: how many there are.
    /// The window shows them larger when they are few, and gives a wide one two places. The same as in shelf() in capture.js.
    private static func picture(_ link: String, of all: Int) -> CGImage? {
        guard let comma = link.firstIndex(of: ","), let data = Data(base64Encoded: String(link[link.index(after: comma)...])),
              let source = CGImageSourceCreateWithData(data as CFData, nil),
              // A small file can be made to take forever to open, and the others wait for it.
              let about = CGImageSourceCopyPropertiesAtIndex(source, 0, nil) as? [CFString: Any], let width = about[kCGImagePropertyPixelWidth] as? Double,
              let height = about[kCGImagePropertyPixelHeight] as? Double, width * height < 150e6 else { return nil }
        let longest = all <= 2 ? 1280 : all <= 6 || width > height * 2 ? 800 : 320
        return CGImageSourceCreateThumbnailAtIndex(source, 0, [kCGImageSourceCreateThumbnailFromImageAlways: true, kCGImageSourceThumbnailMaxPixelSize: longest,
                                                               kCGImageSourceCreateThumbnailWithTransform: true, kCGImageSourceShouldCacheImmediately: true] as CFDictionary)
    }
}

extension ShelfPicture {
    /// sizes: width and height for each, 0 for one that isn't known. Only what a page can have: links to the web, and no more
    /// than capture.js gives.
    static func list(_ entries: [String], _ sizes: [[Int]]) -> [ShelfPicture] {
        entries.prefix(ShelfWindow.most).enumerated().compactMap { n, entry in
            guard entry.hasPrefix("https://") else { return nil }
            guard n < sizes.count, sizes[n].count == 2, sizes[n].allSatisfy({ 1..<1_000_000 ~= $0 }) else { return ShelfPicture(entry: entry) }
            return ShelfPicture(entry: entry, width: sizes[n][0], height: sizes[n][1])
        }
    }
}

// MARK: Through the extension

extension BrowserBridge {
    /// host: the grabbit-host that knows the page, and id: what it was asked for with.
    static func source(_ pictures: [ShelfPicture], more: Bool, id: String, host: Int) -> PageSource {
        var token: NSObjectProtocol?
        let source = PageSource(pictures, more: more) { what, entries in
            post("askShelf", ["id": id, "host": host, "what": what, "links": entries])
            if what == "leave", let heard = token { center.removeObserver(heard); token = nil }
        }
        source.isThere = { pid_t(exactly: host).map { kill($0, 0) == 0 } ?? false }
        token = listen("shelf") { [weak source] info in
            guard info["id"] as? String == id, info["host"] as? Int == host, let text = written(in: info) else { return }
            source?.hear(Data(text.utf8))
        }
        return source
    }
}

// MARK: In Aside

/// The same over a line to Aside that is open as long as the window. It takes one question at a time, and is only asked
/// while an answer is on its way.
final class AsideShelf {
    private let line: AsideLine
    private weak var source: PageSource?
    private var asked: [[Any]] = [], ready = false, busy = false, left = false

    /// Opens the line. That takes a moment, so it's done while Aside looks for the pictures.
    init?(_ tool: URL) {
        guard let line = AsideLine(tool) else { return nil }
        self.line = line
    }

    /// script: capture.js for that page, see captureText().
    func source(_ pictures: [ShelfPicture], more: Bool, script: String) -> PageSource {
        let source = PageSource(pictures, more: more) { what, entries in self.say(what, entries) }
        self.source = source
        source.line = self
        line.ask(script) { [weak self] lines in
            guard let self, !self.left else { return }
            guard lines?.contains("GRABBIT-SHELF") == true else { return self.source?.gone() ?? () }
            self.ready = true
            self.next()
        }
        return source
    }

    private func say(_ what: String, _ entries: [String]) {
        if what == "leave" { return close() }
        asked.append([what, entries])
        next()
    }

    private func next() {
        guard ready, !busy, !left, !asked.isEmpty || source?.waits == true,
              let data = try? JSONSerialization.data(withJSONObject: asked) else { return }
        (asked, busy) = ([], true)
        line.ask("await shelf(\(String(decoding: data, as: UTF8.self)))") { [weak self] lines in
            guard let self, !self.left else { return }
            self.busy = false
            guard let lines else { return self.source?.gone() ?? () }
            for file in lines where file.hasPrefix("GRABBIT-SHELF:") {
                if let data = FileManager.default.contents(atPath: String(file.dropFirst(14))) { self.source?.hear(data) }
            }
            self.next()
        }
    }

    deinit { close() }

    /// Also when it was never used.
    func close() {
        guard !left else { return }
        left = true
        let line = line
        if ready { line.ask("await leave()") { _ in line.close() } }
        DispatchQueue.main.asyncAfter(deadline: .now() + (ready ? 1 : 0)) { line.close() }
    }
}
