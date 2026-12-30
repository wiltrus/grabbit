import AppKit

/// What the rabbit is over while it's out of the menu bar, as the browsers tell it: Aside over a line that is open only
/// then, and the others through Grabbit's extension. The page itself finds out, see follow() in capture.js.
///
/// Places count from the top left corner of the main screen and down, as in the browsers.
final class Lookout {
    static let aside = "at.studio.AsideBrowser"

    /// A page that tells: the grabbit-host that hears it, and the number the tab has there.
    struct Page: Hashable { let browser: String, host: Int, tab: Int }

    struct Thing {
        /// The same as long as it's the same thing.
        let key: String
        /// picture, video, sound or post.
        let kind: String
        /// On the screen.
        let box: CGRect, round: CGFloat
        /// The page's own colour there.
        let behind: CGColor?
    }

    enum News {
        /// The page is listening.
        case here
        /// What the rabbit is over, or nil when that's nothing to take. Final when it was let go there, or when this
        /// answers place().
        case over(Thing?, final: Bool)
        /// The rabbit has left the page.
        case out
        /// Nobody may read this page, in the window there if the browser said which.
        case unreadable(CGRect?)
        /// The extension isn't allowed to read any page.
        case noAccess
        /// Whether the window it was let go in is one the browser tells about, and then this is the page there. A private
        /// one isn't.
        case window(known: Bool)
        /// How the thing with this key looks right now.
        case picture(String, CGImage)
    }

    /// Everything that is told, on the main queue.
    var heard: (Page, News) -> Void = { _, _ in }

    private let id = UUID().uuidString
    private var asked: Set<String> = []
    /// Those where the extension wasn't there to hear it, and those where it is.
    private var deaf: Set<String> = [], hears: Set<String> = []
    /// Where the pointer has been lately.
    private var trail: [(time: Double, at: CGPoint)] = []
    /// Where each page begins on the screen, and how large its dots are.
    private var corners: [Page: (at: CGPoint, size: CGFloat, count: CGFloat)] = [:]

    // MARK: The windows

    /// floats: over the others, like a video that has been taken out of its page.
    struct Window { let app: String, frame: CGRect, floats: Bool }
    private(set) var windows: [Window] = []

    /// The windows on the screen, the front one first. Only whose they are and where, which needs no permission. Grabbit's
    /// own hide what is behind them too, and are nobody's: "-".
    static func windows(_ which: CGWindowListOption = .optionOnScreenOnly) -> [Window] {
        let list = CGWindowListCopyWindowInfo([which, .excludeDesktopElements], kCGNullWindowID) as? [[String: Any]] ?? []
        var apps: [pid_t: String] = [getpid(): "-"]
        let found = list.compactMap { window -> Window? in
            // Panels lie over the windows. The Dock and the menu bar are over them all, and cover more than they show.
            guard let layer = window[kCGWindowLayer as String] as? Int, 0..<20 ~= layer, window[kCGWindowAlpha as String] as? Double ?? 1 > 0,
                  let pid = window[kCGWindowOwnerPID as String] as? pid_t, let bounds = window[kCGWindowBounds as String] as? NSDictionary,
                  let frame = CGRect(dictionaryRepresentation: bounds), frame.width > 40, frame.height > 40 else { return nil }
            let app = apps[pid] ?? NSRunningApplication(processIdentifier: pid)?.bundleIdentifier ?? ""
            apps[pid] = app
            return Window(app: app, frame: frame, floats: layer > 0)
        }
        // In full screen the toolbar has a window of its own, over the one it belongs to.
        return found.filter { bar in
            bar.frame.height > 130 || !found.contains {
                $0.app == bar.app && $0.frame.height > 130 && abs($0.frame.minX - bar.frame.minX) < 4 && abs($0.frame.width - bar.frame.width) < 4
            }
        }
    }

    /// In full screen the menu bar is away until the pointer is at the top, and then a window has its place.
    static func menuBar(at point: CGPoint) -> Bool {
        let list = CGWindowListCopyWindowInfo([.optionOnScreenOnly, .excludeDesktopElements], kCGNullWindowID) as? [[String: Any]] ?? []
        let layers = list.compactMap { window -> Int? in
            guard let bounds = window[kCGWindowBounds as String] as? NSDictionary, window[kCGWindowAlpha as String] as? Double ?? 1 > 0 else { return nil }
            return CGRect(dictionaryRepresentation: bounds)?.contains(point) == true ? window[kCGWindowLayer as String] as? Int : nil
        }
        return layers.contains { 24...25 ~= $0 } || !layers.contains { 0..<20 ~= $0 }
    }

    /// The browsers someone could let the rabbit go in: those with a window that isn't covered. One that floats over the
    /// others doesn't count: an app can have it over everything, and it can't be seen.
    private var browsers: Set<String> {
        var found: Set<String> = []
        for (n, window) in windows.enumerated() where window.app == Lookout.aside || BrowserBridge.browser(window.app) != nil {
            if !windows[..<n].contains(where: { !$0.floats && $0.frame.contains(window.frame) }) { found.insert(window.app) }
        }
        return found
    }

    func window(at point: CGPoint) -> Window? { windows.first { $0.frame.contains(point) } }

    /// The window under the pointer when it's this app's, or else the front one of those that are.
    static func window(of app: String) -> Window? {
        let all = windows().filter { !$0.floats }, at = NSScreen.place(NSEvent.mouseLocation)
        return all.first { $0.frame.contains(at) }.flatMap { $0.app == app ? $0 : nil } ?? all.first { $0.app == app }
    }

    /// How many the app has in that very place, also those that are put away, since the browser may count those.
    static func count(_ window: Window) -> Int { windows(.optionAll).filter { $0.app == window.app && near($0.frame, window.frame) }.count }

    static func numbers(_ frame: CGRect) -> [Double] { [frame.minX, frame.minY, frame.width, frame.height].map(Double.init) }

    static func near(_ a: CGRect, _ b: CGRect) -> Bool {
        abs(a.minX - b.minX) < 4 && abs(a.minY - b.minY) < 4 && abs(a.width - b.width) < 4 && abs(a.height - b.height) < 4
    }

    // MARK: Asking

    /// The icon has been pressed. Finds the windows and opens the line to Aside, since that takes a moment. Nothing is
    /// asked, and nothing shows, before begin().
    init(aside tool: URL, script: @escaping (_ pull: String) -> String?) {
        self.tool = tool
        self.script = script
        windows = Lookout.windows()
        if browsers.contains(Lookout.aside) { openAside() }
    }

    /// The rabbit is out.
    func begin() { ask(browsers) }

    /// Now and then while it's out: a window may have come up, or another tab.
    func look() {
        windows = Lookout.windows()
        let browsers = browsers
        // One that was just opened shows its window before the extension is there. Then it's asked again, once.
        for browser in browsers.intersection(asked).subtracting(hears) {
            guard BrowserBridge.connected(browser) == true else { deaf.insert(browser); continue }
            hears.insert(browser)
            if deaf.contains(browser) { asked.remove(browser) }
        }
        ask(browsers)
        if let point = trail.last, window(at: point.at)?.app == Lookout.aside, point.time - asideHeard > 0.4 { lookAgain = true }
    }

    private func ask(_ browsers: Set<String>) {
        let new = browsers.subtracting(asked)
        guard !new.isEmpty else { return }
        asked.formUnion(new)
        if new.contains(Lookout.aside) { followAside() }
        let others = new.filter { $0 != Lookout.aside && BrowserBridge.browser($0)?.family != .safari }
        if !others.isEmpty { follow(others) }
    }

    /// The rabbit's place, as often as possible. The pages say where they saw it and when, and that is compared.
    func pointer(_ at: CGPoint) {
        trail.append((Date().timeIntervalSince1970, at))
        if trail.count > 240 { trail.removeFirst(120) }
    }

    /// How fast it goes right now, in points a second.
    var speed: CGFloat {
        guard let now = trail.last, let before = trail.last(where: { now.time - $0.time > 0.04 }) else { return 0 }
        return hypot(now.at.x - before.at.x, now.at.y - before.at.y) / (now.time - before.time)
    }

    /// It was let go there before the page had said that it was over something. The answer is news that is final.
    func place(_ at: CGPoint, in window: Window, dots: CGFloat) {
        let frame = Lookout.numbers(window.frame), place = [Double(at.x), Double(at.y)], all = Lookout.count(window)
        if window.app == Lookout.aside {
            questions.append(("await place(\(place), \(frame), \(Double(dots)), \(all))", nil))
        } else {
            BrowserBridge.post("askPlace", ["id": id, "at": place, "window": frame, "dots": Double(dots), "all": all])
        }
    }

    /// The link for what it was let go on.
    func take(_ page: Page, most: Double = 10, done: @escaping (BrowserBridge.Outcome) -> Void) {
        var answered = false
        let answer = { (outcome: BrowserBridge.Outcome) in
            guard !answered else { return }
            answered = true
            done(outcome)
        }
        // One that quits says nothing, and there's nothing more to wait for.
        func look() {
            guard !answered else { return }
            guard BrowserBridge.runs(page.browser) else { return answer(.closed(tab: false)) }
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.2, execute: look)
        }
        if BrowserBridge.runs(page.browser) { DispatchQueue.main.async(execute: look) }
        guard page.browser == Lookout.aside else { return BrowserBridge.take(page, pull: id, done: answer) }
        guard line != nil else { return answer(.noAnswer) }
        questions.append(("await grab(\(page.tab))", { [weak self] lines in
            // An Aside that quits says that it didn't work, a moment before it's gone.
            guard let lines else { return DispatchQueue.main.asyncAfter(deadline: .now() + 1) { answer(.noAnswer) } }
            guard let (link, length, about) = self?.link(in: lines) else { return answer(.busy(nil)) }
            if about["closed"] as? Bool == true { return answer(.closed(tab: true)) }
            // Everything but the first part takes its time when it's the file itself.
            self?.rest(of: link, length) {
                answer($0.hasPrefix("https://") || $0.hasPrefix(BrowserBridge.itself) ? BrowserBridge.found($0, grab: "")
                    : .nothing(page: about["page"] as? String, seen: about["seen"] as? String))
            }
        }))
        // A file may take longer than that, as long as more of it keeps coming.
        partAt = ProcessInfo.processInfo.systemUptime
        func wait(_ seconds: Double) {
            DispatchQueue.main.asyncAfter(deadline: .now() + seconds) { [weak self] in
                guard !answered else { return }
                let left = most - (ProcessInfo.processInfo.systemUptime - (self?.partAt ?? 0))
                if self?.fetching == true, left > 0 { wait(left) } else { answer(.busy(nil)) }
            }
        }
        wait(most)
    }

    /// It's back, and what it took has been answered.
    func end() {
        heard = { _, _ in }
        for token in tokens { BrowserBridge.center.removeObserver(token) }
        tokens = []
        if asked.contains(where: { $0 != Lookout.aside }) { BrowserBridge.post("endPull", ["id": id]) }
        guard let line else { return }
        self.line = nil
        // The page lets go of it by itself too, when this never comes that far.
        if asked.contains(Lookout.aside) { line.ask("await leave()") { _ in line.close() } }
        DispatchQueue.main.asyncAfter(deadline: .now() + (asked.contains(Lookout.aside) ? 1 : 0)) { line.close() }
    }

    // MARK: The other browsers

    private var tokens: [NSObjectProtocol] = []

    private func follow(_ browsers: Set<String>) {
        if tokens.isEmpty {
            tokens = [
                BrowserBridge.listen("sight") { [weak self] info in
                    guard let self, info["id"] as? String == self.id, let text = info["sight"] as? String,
                          let told = try? JSONSerialization.jsonObject(with: Data(text.utf8)) as? [String: Any] else { return }
                    self.hear(told, Page(browser: info["browser"] as? String ?? "", host: info["host"] as? Int ?? 0, tab: told["tab"] as? Int ?? 0))
                },
                BrowserBridge.listen("loot") { [weak self] info in
                    guard let self, info["id"] as? String == self.id, let link = BrowserBridge.link(in: info) else { return }
                    self.show(link, info["key"] as? String ?? "",
                              Page(browser: info["browser"] as? String ?? "", host: info["host"] as? Int ?? 0, tab: info["tab"] as? Int ?? 0))
                },
            ]
        }
        BrowserBridge.whoIsThere()
        BrowserBridge.post("askPull", ["id": id, "browsers": Array(browsers)])
    }

    // MARK: Aside

    private let tool: URL, script: (String) -> String?
    private var line: AsideLine?
    /// The script for the pages there, once it's ready, and whether it's wanted.
    private var code: String?, wanted = false
    /// What to ask next. While there's nothing else, it's what the rabbit is over.
    private var questions: [(code: String, done: (([String]?) -> Void)?)] = []
    private var lookAgain = false, asideHeard = 0.0
    /// A file is on its way in parts, and when the last one came.
    private var fetching = false, partAt = 0.0

    private func openAside() {
        line = AsideLine(tool)
        DispatchQueue.global(qos: .userInteractive).async { [weak self, script, id] in
            let code = script(id)
            DispatchQueue.main.async {
                self?.code = code ?? ""
                if self?.wanted == true { self?.followAside() }
            }
        }
    }

    private func followAside() {
        wanted = true
        guard line != nil || code != nil else { return openAside() }
        guard let code else { return }
        wanted = false
        asideHeard = Date().timeIntervalSince1970
        let failed = { [weak self] in
            guard let self else { return }
            self.line?.close()
            self.line = nil
            for question in self.questions { question.done?(nil) }
            self.questions = []
            self.heard(Page(browser: Lookout.aside, host: 0, tab: -1), .noAccess)
        }
        guard let line, !code.isEmpty else { return failed() }
        line.ask(code) { [weak self] lines in
            guard let lines, lines.contains("GRABBIT-WATCHING") else { return failed() }
            self?.hear(lines)
            self?.next()
        }
    }

    private func next() {
        guard let line else { return }
        let question = questions.isEmpty ? (code: lookAgain ? "await look()" : "await hear()", done: nil) : questions.removeFirst()
        if question.code == "await look()" { (lookAgain, asideHeard) = (false, Date().timeIntervalSince1970) }
        line.ask(question.code) { [weak self] lines in
            guard let self else { return }
            if let lines { self.hear(lines) }
            question.done?(lines)
            guard line.open else {
                for question in self.questions { question.done?(nil) }
                self.questions = []
                return
            }
            self.next()
        }
    }

    /// What the script printed: a line for each thing it saw, and one for where to find a picture of it.
    private func hear(_ lines: [String]) {
        for line in lines {
            guard let start = ["GRABBIT-HEARD:", "GRABBIT-LOOT:"].first(where: line.hasPrefix),
                  let told = try? JSONSerialization.jsonObject(with: Data(line.dropFirst(start.count).utf8)) as? [String: Any] else { continue }
            let page = Page(browser: Lookout.aside, host: 0, tab: told["tab"] as? Int ?? 0)
            asideHeard = Date().timeIntervalSince1970
            if start == "GRABBIT-LOOT:" { cut(told, page) } else { hear(told, page) }
        }
    }

    /// The last picture Aside took of a page, and where it is worked on: away from the main thread, which has a rabbit to
    /// move.
    private var photo: (file: String, picture: CGImage)?
    private let darkroom = DispatchQueue(label: "grabbit-photo", qos: .userInteractive)

    /// Cuts what the rabbit is over out of that.
    private func cut(_ told: [String: Any], _ page: Page) {
        guard let file = told["file"] as? String, let key = told["key"] as? String, let box = told["box"] as? [Double], box.count == 4 else { return }
        darkroom.async { [weak self] in
            guard let self else { return }
            if photo?.file != file { photo = (try? Data(contentsOf: URL(fileURLWithPath: file))).flatMap(Lookout.picture).map { (file, $0) } }
            guard let piece = photo?.picture.cropping(to: CGRect(x: box[0], y: box[1], width: box[2], height: box[3])) else { return }
            // On its own, so it doesn't keep the whole page. It's on its way to a small rabbit, so it needs no more than this.
            let less = min(1, 1600 / CGFloat(max(piece.width, piece.height))), size = CGSize(width: ceil(CGFloat(piece.width) * less), height: ceil(CGFloat(piece.height) * less))
            guard let paper = CGContext(data: nil, width: Int(size.width), height: Int(size.height), bitsPerComponent: 8, bytesPerRow: 0,
                                        space: piece.colorSpace.flatMap { $0.model == .rgb ? $0 : nil } ?? CGColorSpace(name: CGColorSpace.sRGB)!,
                                        bitmapInfo: CGImageAlphaInfo.noneSkipFirst.rawValue | CGBitmapInfo.byteOrder32Little.rawValue) else { return }
            paper.draw(piece, in: CGRect(origin: .zero, size: size))
            guard let picture = paper.makeImage() else { return }
            DispatchQueue.main.async { self.heard(page, .picture(key, picture)) }
        }
    }

    /// Aside cuts off an answer that is long. Then the first part comes on the line after its length.
    private func link(in lines: [String]) -> (first: String, length: Int, about: [String: Any])? {
        let start = "GRABBIT-LINK:"
        guard let n = lines.firstIndex(where: { $0.hasPrefix(start) }),
              let about = try? JSONSerialization.jsonObject(with: Data(lines[n].dropFirst(start.count).utf8)) as? [String: Any],
              let length = about["length"] as? Int else { return nil }
        return (length > 0 && n + 1 < lines.count ? lines[n + 1] : "", length, about)
    }

    private func rest(of text: String, _ length: Int, done: @escaping (String) -> Void) {
        guard text.count < length, !text.isEmpty else {
            fetching = false
            return done(text)
        }
        (fetching, partAt) = (true, ProcessInfo.processInfo.systemUptime)
        questions.insert(("piece(\(text.count))", { [weak self] lines in
            // Aside can have something to say itself, between brackets.
            guard let self else { return done("") }
            guard let more = lines?.first(where: { !$0.hasPrefix("[") }), !more.isEmpty else {
                self.fetching = false
                return done("")
            }
            self.rest(of: text + more, length, done: done)
        }), at: 0)
    }

    // MARK: What they told

    private func hear(_ told: [String: Any], _ page: Page) {
        if let error = told["error"] as? String {
            let frame = (told["window"] as? [Double]).flatMap { Lookout.isBox($0) && $0[2] > 0 ? CGRect(x: $0[0], y: $0[1], width: $0[2], height: $0[3]) : nil }
            return heard(page, error == BrowserBridge.noAccess ? .noAccess : .unreadable(frame))
        }
        if let known = told["known"] as? Bool { return heard(page, .window(known: known)) }
        if told["here"] != nil { return heard(page, .here) }
        if told["out"] != nil { return heard(page, .out) }
        guard let at = told["at"] as? [Double], at.count == 2, let screen = told["screen"] as? [Double], screen.count == 2,
              let ratio = told["ratio"] as? Double, ratio > 0, ratio < 100, Lookout.isPlace(at + screen) else { return }
        let final = told["dropped"] as? Bool == true || told["free"] as? Bool == true
        guard let thing = told["thing"] as? [String: Any], let key = thing["key"] as? String, let box = thing["box"] as? [Double], Lookout.isBox(box),
              let (corner, size) = corner(page, CGPoint(x: at[0], y: at[1]), CGPoint(x: screen[0], y: screen[1]), ratio, (told["time"] as? Double).map { $0 / 1000 })
        else { return heard(page, .over(nil, final: final)) }
        let place = CGRect(x: corner.x + box[0] * size, y: corner.y + box[1] * size, width: box[2] * size, height: box[3] * size)
        heard(page, .over(Thing(key: key, kind: Lookout.kind(thing["kind"]), box: place, round: min(max(0, thing["round"] as? Double ?? 0), 10000) * size,
                                behind: Lookout.colour(thing["behind"] as? String ?? "")), final: final))
    }

    /// A page can put its own words in what it tells, and these end up in the bubble.
    static func kind(_ told: Any?) -> String {
        ["picture", "video", "sound", "post"].first { $0 == told as? String } ?? "picture"
    }
    /// It can make up numbers as well, and no window can be put at those.
    static func isPlace(_ told: [Double]) -> Bool { told.allSatisfy { abs($0) < 1e6 } }
    static func isBox(_ told: [Double]) -> Bool { told.count == 4 && isPlace(told) && told[2] >= 0 && told[3] >= 0 }

    /// Where the page begins on the screen, and how large its dots are there. at is where the pointer was in the page,
    /// and screen is where that was on the screen. Some browsers make that up, and then Grabbit's own pointer has to do.
    /// Firefox doesn't say when it was, so there it's enough that the pointer has just been there.
    private func corner(_ page: Page, _ at: CGPoint, _ screen: CGPoint, _ ratio: Double, _ time: Double?) -> (CGPoint, CGFloat)? {
        let near = { (point: CGPoint) in hypot(point.x - screen.x, point.y - screen.y) < 30 }
        let seen = pointer(at: time ?? .infinity)
        let real = time == nil ? trail.isEmpty || trail.suffix(24).contains { near($0.at) } : seen.map { near($0.at) } ?? true
        let point = real ? screen : seen?.at ?? screen
        let dots = NSScreen.screens.first { NSScreen.place($0.frame).contains(point) }?.backingScaleFactor ?? 2
        let size = CGFloat(ratio) / dots, old = corners[page]
        let new = CGPoint(x: point.x - at.x * size, y: point.y - at.y * size)
        // The pointer has moved on before its own time is known well enough.
        if !real, let old, old.size == size, seen?.speed ?? 0 > 200 { return (old.at, size) }
        // Places are whole numbers, so a page that is zoomed seems to shake.
        if let old, old.size == size, hypot(old.at.x - new.x, old.at.y - new.y) < 3 {
            let count = min(old.count + 1, 30), at = CGPoint(x: old.at.x + (new.x - old.at.x) / count, y: old.at.y + (new.y - old.at.y) / count)
            corners[page] = (at, size, count)
            return (CGPoint(x: at.x.rounded(), y: at.y.rounded()), size)
        }
        corners[page] = (new, size, 1)
        return (CGPoint(x: new.x.rounded(), y: new.y.rounded()), size)
    }

    /// Where the pointer was at that time, and how fast it went.
    private func pointer(at time: Double) -> (at: CGPoint, speed: CGFloat)? {
        guard let after = trail.firstIndex(where: { $0.time >= time }) ?? (trail.isEmpty ? nil : trail.count - 1) else { return nil }
        let b = trail[after], a = trail[max(0, after - 1)], long = b.time - a.time
        guard long > 0 else { return (b.at, 0) }
        let k = CGFloat(min(1, max(0, (time - a.time) / long)))
        return (CGPoint(x: a.at.x + (b.at.x - a.at.x) * k, y: a.at.y + (b.at.y - a.at.y) * k), hypot(b.at.x - a.at.x, b.at.y - a.at.y) / long)
    }

    /// A colour as the browsers write it: rgb(255, 255, 255) or rgba(0, 0, 0, 0.8).
    static func colour(_ text: String) -> CGColor? {
        guard text.hasPrefix("rgb") else { return nil }
        let parts = text.split(whereSeparator: { !"0123456789.".contains($0) }).compactMap { Double($0) }
        guard parts.count >= 3 else { return nil }
        return CGColor(srgbRed: min(parts[0], 255) / 255, green: min(parts[1], 255) / 255, blue: min(parts[2], 255) / 255, alpha: 1)
    }

    private static func picture(_ data: Data) -> CGImage? {
        CGImageSourceCreateWithData(data as CFData, nil).flatMap { CGImageSourceCreateImageAtIndex($0, 0, [kCGImageSourceShouldCacheImmediately: true] as CFDictionary) }
    }

    private func show(_ link: String, _ key: String, _ page: Page) {
        darkroom.async { [weak self] in
            guard let comma = link.firstIndex(of: ","), let data = Data(base64Encoded: String(link[link.index(after: comma)...])),
                  let picture = Lookout.picture(data) else { return }
            DispatchQueue.main.async { self?.heard(page, .picture(key, picture)) }
        }
    }
}

/// A line to Aside that stays open. Its command line tool then takes one question after another, each on a line of its own,
/// and answers the same way. That is much faster than starting it again each time.
final class AsideLine {
    private let process = Process(), questions = Pipe(), answers = Pipe()
    /// The script is longer than a pipe holds, so writing it waits until the tool has started. The rabbit doesn't.
    private let writing = DispatchQueue(label: "grabbit-aside", qos: .userInteractive)
    private var text = Data(), waiting: [Int: ([String: Any]?) -> Void] = [:], count = 0
    private(set) var open = true

    init?(_ tool: URL) {
        guard FileManager.default.isExecutableFile(atPath: tool.path) else { return nil }
        process.executableURL = tool
        process.arguments = ["mcp", "--host", "local"]
        process.standardInput = questions
        process.standardOutput = answers
        process.standardError = FileHandle.nullDevice
        do { try process.run() } catch { return nil }
        // It keeps itself until it's closed, or the tool has quit.
        answers.fileHandleForReading.readabilityHandler = { handle in
            let new = handle.availableData
            if new.isEmpty { handle.readabilityHandler = nil }
            DispatchQueue.main.async { self.hear(new) }
        }
        send("initialize", ["protocolVersion": "2025-06-18", "capabilities": [String: Any](), "clientInfo": ["name": "grabbit", "version": "1"]]) { _ in }
        write(["jsonrpc": "2.0", "method": "notifications/initialized"])
    }

    /// Runs this in Aside. Calls back on the main queue with the lines it printed, or nil if it didn't work.
    func ask(_ code: String, done: @escaping ([String]?) -> Void) {
        send("tools/call", ["name": "repl", "arguments": ["code": code, "agent": "other", "title": "Grabbit"]]) { answer in
            guard let result = answer?["result"] as? [String: Any], result["isError"] as? Bool != true else { return done(nil) }
            let text = (result["content"] as? [[String: Any]] ?? []).compactMap { $0["text"] as? String }
            done(text.joined(separator: "\n").split(whereSeparator: \.isNewline).map(String.init))
        }
    }

    private func send(_ method: String, _ about: [String: Any], done: @escaping ([String: Any]?) -> Void) {
        guard open else { return done(nil) }
        count += 1
        waiting[count] = done
        write(["jsonrpc": "2.0", "id": count, "method": method, "params": about])
    }

    private func write(_ message: [String: Any]) {
        guard var data = try? JSONSerialization.data(withJSONObject: message) else { return }
        data.append(10)
        writing.async { [questions, data] in try? questions.fileHandleForWriting.write(contentsOf: data) }
    }

    private func hear(_ new: Data) {
        guard open else { return }
        if new.isEmpty { return close() }
        text.append(new)
        while let end = text.firstIndex(of: 10) {
            let line = text[text.startIndex..<end]
            text = Data(text[text.index(after: end)...])
            guard let answer = try? JSONSerialization.jsonObject(with: line) as? [String: Any], let id = answer["id"] as? Int else { continue }
            waiting.removeValue(forKey: id)?(answer)
            guard open else { return }
        }
    }

    func close() {
        guard open else { return }
        open = false
        answers.fileHandleForReading.readabilityHandler = nil
        writing.async { [questions] in try? questions.fileHandleForWriting.close() }  // Then it quits by itself.
        let left = waiting.sorted { $0.key < $1.key }.map(\.value), process = process
        waiting = [:]
        for done in left { done(nil) }
        for (wait, end) in [(0.5, SIGTERM), (1.5, SIGKILL)] {
            DispatchQueue.global().asyncAfter(deadline: .now() + wait) { if process.isRunning { kill(process.processIdentifier, end) } }
        }
    }
}
