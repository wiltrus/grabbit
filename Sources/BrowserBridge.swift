import AppKit
import Foundation

/// Talks to Grabbit's browser extension in Chrome, Arc, Brave, Edge, Vivaldi and other Chromium
/// browsers, and in Firefox, through the grabbit-host helper (see Host/main.swift). Safari, and
/// Chromium browsers without the extension, run its script if they are set to (see PageScript.swift).
/// If not, they fall back to the address of the page in front, read with AppleScript.
/// Firefox can't be asked with AppleScript, so there it's the extension or nothing.
enum BrowserBridge {
    static let hostName = "no.wiltrus.grabbit"
    /// Fixed by the "key" in extension/manifest.json.
    static let extensionID = "dmhcohnnkblkdpkflpahappaelgnlgpi"
    /// Firefox's id for the extension, GECKO_ID in scripts/build-extension.py.
    static let firefoxExtensionID = "grabbit@wiltrus.no"
    /// What the extension answers when the browser hasn't given it access to websites.
    static let noAccess = "no-host-permission"
    /// What it answers when the pointer isn't on any window it can see.
    private static let notInFront = "not-in-front"
    /// What it answers when the page didn't answer it in time.
    private static let busy = "busy"
    /// The tab the rabbit was let go in has been closed.
    private static let closed = "closed"
    /// The window with the keyboard is there, and its answer comes later.
    private static let working = "working"

    enum Family { case chromium, firefox, safari }

    struct Browser {
        let name: String
        let family: Family
        /// Chromium: the browser's folder under ~/Library/Application Support.
        let profile: String?
        /// The AppleScript expression for the address of the page in front, if the browser has one.
        let urlScript: String?
    }

    private static let chromium = "URL of active tab of front window"
    private static let safari = "URL of current tab of front window"
    static let browsers: [String: Browser] = [
        "com.google.Chrome": Browser(name: "Chrome", family: .chromium, profile: "Google/Chrome", urlScript: chromium),
        "com.google.Chrome.beta": Browser(name: "Chrome Beta", family: .chromium, profile: "Google/Chrome Beta",
                                          urlScript: chromium),
        "com.google.Chrome.canary": Browser(name: "Chrome Canary", family: .chromium, profile: "Google/Chrome Canary",
                                            urlScript: chromium),
        "org.chromium.Chromium": Browser(name: "Chromium", family: .chromium, profile: "Chromium", urlScript: chromium),
        "company.thebrowser.Browser": Browser(name: "Arc", family: .chromium, profile: "Arc/User Data",
                                              urlScript: chromium),
        "com.brave.Browser": Browser(name: "Brave", family: .chromium, profile: "BraveSoftware/Brave-Browser",
                                     urlScript: chromium),
        "com.microsoft.edgemac": Browser(name: "Edge", family: .chromium, profile: "Microsoft Edge", urlScript: chromium),
        "com.vivaldi.Vivaldi": Browser(name: "Vivaldi", family: .chromium, profile: "Vivaldi", urlScript: chromium),
        "com.google.Chrome.dev": Browser(name: "Chrome Dev", family: .chromium, profile: "Google/Chrome Dev",
                                         urlScript: chromium),
        "com.brave.Browser.beta": Browser(name: "Brave Beta", family: .chromium,
                                          profile: "BraveSoftware/Brave-Browser-Beta", urlScript: chromium),
        "com.brave.Browser.nightly": Browser(name: "Brave Nightly", family: .chromium,
                                             profile: "BraveSoftware/Brave-Browser-Nightly", urlScript: chromium),
        "com.microsoft.edgemac.Beta": Browser(name: "Edge Beta", family: .chromium, profile: "Microsoft Edge Beta",
                                              urlScript: chromium),
        "com.microsoft.edgemac.Dev": Browser(name: "Edge Dev", family: .chromium, profile: "Microsoft Edge Dev",
                                             urlScript: chromium),
        "com.operasoftware.Opera": Browser(name: "Opera", family: .chromium, profile: "com.operasoftware.Opera",
                                           urlScript: chromium),
        "com.operasoftware.OperaGX": Browser(name: "Opera GX", family: .chromium, profile: "com.operasoftware.OperaGX",
                                             urlScript: chromium),
        "company.thebrowser.dia": Browser(name: "Dia", family: .chromium, profile: "Dia/User Data", urlScript: chromium),
        "ai.perplexity.comet": Browser(name: "Comet", family: .chromium, profile: "Comet", urlScript: chromium),
        // Aside isn't here on purpose: it needs no extension, and main.swift asks it directly.
        // All Firefox editions share ~/Library/Application Support/Firefox and Mozilla's host folder.
        "org.mozilla.firefox": Browser(name: "Firefox", family: .firefox, profile: nil, urlScript: nil),
        // Its whole name is wider than the welcome.
        "org.mozilla.firefoxdeveloperedition": Browser(name: "Firefox Developer", family: .firefox, profile: nil,
                                                       urlScript: nil),
        "org.mozilla.nightly": Browser(name: "Firefox Nightly", family: .firefox, profile: nil, urlScript: nil),
        "com.apple.Safari": Browser(name: "Safari", family: .safari, profile: nil, urlScript: safari),
        "com.apple.SafariTechnologyPreview": Browser(name: "Safari", family: .safari, profile: nil, urlScript: safari),
    ]

    static func browser(_ bundleID: String?) -> Browser? { bundleID.flatMap { browsers[$0] } }

    /// What to do in a browser that isn't one of those, like Zen or DuckDuckGo. nil in any other app.
    static func noWay(into app: URL?, video: Bool = false,
                      among all: [URL] = NSWorkspace.shared.urlsForApplications(toOpen: URL(string: "https://example.com")!)) -> String? {
        guard let app, let id = Bundle(url: app)?.bundleIdentifier, browser(id) == nil, id != Lookout.aside,
              all.contains(where: { Bundle(url: $0)?.bundleIdentifier == id }) else { return nil }
        return "Grabbit can't see into \(app.deletingPathExtension().lastPathComponent). " + (video
            ? "Open the video in Chrome, Firefox or another browser with Grabbit’s extension."
            : "Copy a picture or link there, and choose Save from Clipboard.")
    }

    /// How a link that is the file itself begins: a drawing that is part of the page, or a picture only the
    /// browser has. Every other link is https.
    static let itself = "data:"

    enum Outcome {
        /// The post under the pointer, and which question that answered and the grabbit-host it came from, for file().
        /// hidden: it was in a private window.
        case link(String, grab: String, hidden: Bool = false)
        /// Only the address of the page in front. Grabbit couldn't see what the pointer was on.
        case page(String)
        /// And that is none on the web, like a new tab.
        case noPage
        /// The extension answered, but found nothing to save. The page, and what the pointer was on there.
        case nothing(page: String? = nil, seen: String? = nil)
        /// A box that asks about cookies is in the way there.
        case asksFirst(page: String)
        /// The page can't be read (for example the browser's own pages).
        case unreadable
        /// The window in front is one the extension can't see: a private one, or one of another profile.
        case hidden
        /// No extension answered and the address couldn't be read either.
        case noAnswer
        /// The extension is there, but the page didn't answer it in time. The page's address, if it said.
        case busy(String?)
        /// The tab where the rabbit was let go is gone, or the whole browser is.
        case closed(tab: Bool)
        /// No extension in this browser, and the user hasn't been offered to add it from here before.
        case needsExtension
    }

    /// What to do about a window the extension can't see. It doesn't know which of the two it is.
    static func hiddenWindow(aside: Bool) -> String {
        "Grabbit can't see this window. " + (aside ? "Private windows in Aside are out of its reach."
            : "If it’s private, allow Grabbit there: the browser’s extensions page, Details on Grabbit. "
                + "If it’s another profile, add the extension there too: Grabbit Settings → Browser → Set Up.")
    }

    // MARK: Asking the extension

    private struct Question {
        let browser: String
        /// The page's address is no help when what a video shows was asked for.
        let moment: Bool
        /// The one grabbit-host that knows the page where the rabbit was let go. nil for the browser in front.
        var host: Int?
        let done: (Outcome) -> Void
        /// An answer from a window without the keyboard. Used if no better one comes.
        var spare: Outcome?
        /// The window with the keyboard has said that it is looking.
        var working = false
    }
    private static var waiting: [String: Question] = [:]
    /// The browsers whose helper has answered the last ping, and the version of the extension there.
    private static var there: [String: String] = [:]
    /// And the helpers in each. Every profile has its own.
    private static var helpers: [String: Set<Int>] = [:]
    private static var observing = false
    static let center = SignedCenter { accepts($1, $2, $3) }

    // MARK: Who may answer

    /// The browsers whose helper signs its answers, and those where it doesn't: a browser that was open during an
    /// update goes on with the old helper until the extension has been reloaded.
    private static var signing: Set<String> = [], old: Set<String> = []
    /// Set to this version once no such helper is left. After that nothing unsigned counts.
    private static let allSign = "helpersSignSince"
    /// Those with an old extension that have been told so after that, and how long they had first.
    private static var late: Set<String> = []
    static var grace = 10.0

    /// Whether an answer counts. Any program can post one, with a link of its own.
    static func accepts(_ name: String, _ info: [AnyHashable: Any], _ seal: SignedCenter.Seal) -> Bool {
        let browser = info["browser"] as? String
        switch seal {
        case .right:
            if let browser { signing.insert(browser); old.remove(browser) }
            // It was too busy to answer when Grabbit started. Not before the grab it may be answering for is over, and once: one
            // that can't read the new extension would else start again and again.
            if name == "no.wiltrus.grabbit.pong", info["extension"] as? String != UpdateFiles.current, let browser,
               UserDefaults.standard.string(forKey: allSign) == UpdateFiles.current, late.insert(browser).inserted {
                DispatchQueue.main.asyncAfter(deadline: .now() + grace) { tellToReload() }
            }
            return true
        case .wrong: return false
        case .missing:
            // Without a key nobody can sign, as when the disk was full. grabbit-host does the same.
            guard center.hasKey else { return true }
            let strict = UserDefaults.standard.string(forKey: allSign) == UpdateFiles.current
            guard name == "no.wiltrus.grabbit.pong", let browser else { return !strict && (browser.map(old.contains) ?? !old.isEmpty) }
            if !strict, !signing.contains(browser) { old.insert(browser); return true }
            guard info["extension"] as? String != UpdateFiles.current else { return false }
            // It was too busy to answer when Grabbit started, and still has to be told.
            if strict { tellToReload() }
            return true
        }
    }

    /// Several browsers can have the extension. Only the one that was asked answers for real, which was in front then.
    /// By now it can be another app: a film or a large picture takes seconds.
    static func counts(_ info: [AnyHashable: Any], browser: String, host: Int? = nil) -> Bool {
        if let host { return info["host"] as? Int == host }
        let from = info["browser"] as? String ?? ""
        return from.isEmpty ? info["focused"] as? Bool ?? false : from == browser
    }

    static var tellToReload = { post("reload", ["version": UpdateFiles.current]) }

    static func noneLeft() { if old.isEmpty { UserDefaults.standard.set(UpdateFiles.current, forKey: allSign) } }

    private static func observe() {
        guard !observing else { return }
        observing = true
        center.addObserver(forName: .init("no.wiltrus.grabbit.pong"), object: nil, queue: .main) { note in
            guard let browser = note.userInfo?["browser"] as? String else { return }
            there[browser] = note.userInfo?["extension"] as? String ?? ""
            if let host = note.userInfo?["host"] as? Int { helpers[browser, default: []].insert(host) }
        }
        center.addObserver(forName: .init("no.wiltrus.grabbit.result"), object: nil, queue: .main) { note in
            let info = note.userInfo ?? [:]
            guard let id = info["id"] as? String, let asked = waiting[id] else { return }
            guard counts(info, browser: asked.browser, host: asked.host) else { return }
            let focused = info["focused"] as? Bool ?? false
            let error = info["error"] as? String ?? ""
            if error == working { waiting[id]?.working = true; return }
            let outcome: Outcome, hidden = info["hidden"] as? Bool ?? false
            if let link = link(in: info) { outcome = found(link, grab: id + "@\(info["host"] as? Int ?? 0)", hidden: hidden) }
            // The extension is there but may not read pages. Same as no extension: set it up.
            else if error == noAccess { outcome = .noAnswer; there[asked.browser] = nil }
            else if error == notInFront { outcome = .hidden }
            else if error == closed { outcome = .closed(tab: true) }
            else if error == busy {
                // The address is no help when what a video shows was asked for, or without the login that a private window may have.
                outcome = .busy((info["page"] as? String).flatMap { !asked.moment && !hidden && $0.hasPrefix("https://") ? $0 : nil })
            }
            else { outcome = error.isEmpty ? .nothing(page: info["page"] as? String, seen: info["seen"] as? String) : .unreadable }
            if focused { return answer(id, outcome) }
            // With two profiles open, both answer, and the one behind can be first. Give the window with
            // the keyboard a moment, or longer if it says that it is looking. If it stays quiet, the pointer decides.
            if asked.spare == nil {
                waiting[id]?.spare = outcome
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.6) {
                    if let asked = waiting[id], !asked.working, let spare = asked.spare { answer(id, spare) }
                }
            } else if case .link = outcome { waiting[id]?.spare = outcome }
        }
    }

    /// What capture.js found. It marks the page's address when a cookie box was in the way.
    static func found(_ link: String, grab: String, hidden: Bool = false) -> Outcome {
        guard !link.hasPrefix(itself), link.hasSuffix("&grabbit-consent") else { return .link(link, grab: grab, hidden: hidden) }
        return .asksFirst(page: String(link.prefix { $0 != "#" }))
    }

    /// The link in an answer. A long one is written down in a file, see Host/main.swift.
    static func link(in info: [AnyHashable: Any]) -> String? {
        let link = info["file"] == nil ? info["link"] as? String : written(in: info)
        return link.flatMap { $0.hasPrefix("https://") || $0.hasPrefix(itself) ? $0 : nil }
    }

    /// What grabbit-host has written down in a file. Read once, and then it's gone.
    static func written(in info: [AnyHashable: Any]) -> String? {
        guard let path = info["file"] as? String else { return nil }
        let file = URL(fileURLWithPath: path).standardizedFileURL
        // Only what grabbit-host makes, and never a file somewhere else.
        guard file.lastPathComponent.hasPrefix("grabbit-link-"),
              file.deletingLastPathComponent().resolvingSymlinksInPath()
                == FileManager.default.temporaryDirectory.resolvingSymlinksInPath() else { return nil }
        defer { try? FileManager.default.removeItem(at: file) }
        return try? String(contentsOf: file, encoding: .utf8)
    }

    private static func answer(_ id: String, _ outcome: Outcome) {
        guard let asked = waiting.removeValue(forKey: id) else { return }
        guard case .noAnswer = outcome else { return asked.done(outcome) }
        if asked.moment || asked.host != nil { asked.done(silence(asked.browser)) } else { fallback(asked.browser, asked.done) }
    }

    /// Why nothing came. The helper answers a ping at once, however long the page takes. An extension from
    /// before 0.7.0 doesn't know every question, so it has to be set up again.
    private static func silence(_ bundleID: String) -> Outcome { there[bundleID] == UpdateFiles.current ? .busy(nil) : .noAnswer }

    /// Asks who is there. Without the extension there is nothing to wait for. With it, a busy page takes a moment,
    /// and so does a picture from a 4K video, or a film that only the page has.
    private static func wait(for bundleID: String, atMost seconds: Double, then stop: @escaping () -> Void) {
        whoIsThere()
        DispatchQueue.main.asyncAfter(deadline: .now() + 1.5) { if there[bundleID] == nil { stop() } }
        DispatchQueue.main.asyncAfter(deadline: .now() + seconds, execute: stop)
    }

    /// See connected().
    static func whoIsThere() {
        observe()
        (there, helpers) = ([:], [:])
        pinged = CACurrentMediaTime()
        post("ping")
    }
    private static var pinged = 0.0

    /// Whether this browser has the extension that belongs to this version of Grabbit. nil in the moment after asking.
    static func connected(_ bundleID: String) -> Bool? {
        if let version = there[bundleID] { return version == UpdateFiles.current }
        return CACurrentMediaTime() - pinged < 0.5 ? nil : false
    }

    static func post(_ name: String, _ info: [String: Any]? = nil) {
        center.postNotificationName(.init("no.wiltrus.grabbit." + name), object: nil, userInfo: info, deliverImmediately: true)
    }

    static func listen(_ name: String, _ heard: @escaping ([AnyHashable: Any]) -> Void) -> NSObjectProtocol {
        center.addObserver(forName: .init("no.wiltrus.grabbit." + name), object: nil, queue: .main) { heard($0.userInfo ?? [:]) }
    }

    /// Asks the browser in front for the post under the pointer. Calls back on the main queue.
    /// moment: for what the video there shows right now instead. An extension from before 0.7.0 doesn't answer that.
    static func grab(from bundleID: String, moment: Bool = false, done: @escaping (Outcome) -> Void) {
        observe()
        let id = UUID().uuidString
        waiting[id] = Question(browser: bundleID, moment: moment, done: done)
        // Before the question: a helper from before an update has to say that it's old, or its answer doesn't count.
        wait(for: bundleID, atMost: 6) { answer(id, waiting[id].flatMap { $0.working ? nil : $0.spare } ?? .noAnswer) }
        center.postNotificationName(.init("no.wiltrus.grabbit." + (moment ? "askMoment" : "grab")), object: nil,
                                    userInfo: Config.shared.wholePosts ? ["id": id] : ["id": id, "alone": true], deliverImmediately: true)
        // Without the extension, the browser may run its script when Grabbit asks. See PageScript. A helper would have
        // answered the ping by now, and Safari has none. Done before wait() gives up, which goes on as if this wasn't here.
        let safari = browsers[bundleID]?.family == .safari
        DispatchQueue.main.asyncAfter(deadline: .now() + (safari ? 0 : 0.5)) {
            guard waiting[id] != nil, there[bundleID] == nil else { return }
            PageScript.ask(bundleID, moment: moment, within: safari ? 1.4 : 0.9) { outcome in
                if let outcome, there[bundleID] == nil { answer(id, outcome) } else if safari { answer(id, .noAnswer) }
            }
        }
    }

    /// Whether a browser is open. Something else in the tests.
    static var runs: (String) -> Bool = { !NSRunningApplication.runningApplications(withBundleIdentifier: $0).isEmpty }

    /// Asks for what the rabbit was let go on, in that page. See Lookout.
    static func take(_ page: Lookout.Page, pull: String, done: @escaping (Outcome) -> Void) {
        observe()
        let id = UUID().uuidString
        waiting[id] = Question(browser: page.browser, moment: false, host: page.host, done: done)
        post("grab", ["id": id, "pull": pull, "host": page.host, "tab": page.tab])
        DispatchQueue.main.asyncAfter(deadline: .now() + 6) { answer(id, .noAnswer) }
    }

    /// A site can keep a file for those who are logged in, and turn Grabbit away. Asks the browser that found it
    /// to fetch it: the first of the links that is a file. Calls back on the main queue with the file as a data:
    /// link, or nil.
    static func file(_ links: [String], grab: String, done: @escaping (String?) -> Void) {
        let id = UUID().uuidString, from = grab.split(separator: "@").map(String.init)
        var token: NSObjectProtocol?
        func finish(_ file: String?) {
            guard let observer = token else { return }
            token = nil
            center.removeObserver(observer)
            done(file)
        }
        token = center.addObserver(forName: .init("no.wiltrus.grabbit.file"), object: nil, queue: .main) { note in
            guard note.userInfo?["id"] as? String == id else { return }
            finish(link(in: note.userInfo ?? [:]).flatMap { $0.hasPrefix(itself) ? $0 : nil })
        }
        // Only the one that found it. Another profile may have found something else, and would say no at once. If it has
        // stopped since, the browser has started a new one that nobody here knows, so then all are asked.
        var host = from.last.flatMap { Int32($0) } ?? 0
        if kill(host, 0) != 0, errno == ESRCH { host = 0 }
        post("askFile", ["id": id, "grab": from.first ?? "", "host": Int(host), "links": links])
        DispatchQueue.main.asyncAfter(deadline: .now() + 30) { finish(nil) }
    }

    // MARK: All pictures on the page

    struct Page {
        let address: String
        let title: String
        let pictures: [ShelfPicture]
        var links: [String] { pictures.map(\.entry) }
        /// Where the small copies and the rest of the page come from. nil with an extension from before 1.0.
        var source: ShelfSource?
        /// It's in a private window.
        var hidden = false
        /// Whether the page goes on further down. nil from capture.js or an extension that didn't say.
        private(set) var more: Bool?

        init(address: String, title: String, pictures: [ShelfPicture]) {
            self.address = address
            self.title = title
            self.pictures = pictures.filter { $0.entry.hasPrefix("https://") }
        }

        init(address: String, title: String, links: [String], sizes: [[Int]] = []) {
            self.init(address: address, title: title, pictures: ShelfPicture.list(links, sizes))
        }

        /// From what capture.js printed in Aside.
        init?(lines: [String]) {
            guard let line = lines.first(where: { $0.hasPrefix("GRABBIT-PAGE:") }),
                  let json = try? JSONSerialization.jsonObject(with: Data(line.dropFirst(13).utf8)) as? [String: Any]
            else { return nil }
            self.init(address: json["page"] as? String ?? "", title: json["title"] as? String ?? "",
                      links: json["links"] as? [String] ?? [], sizes: json["sizes"] as? [[Int]] ?? [])
            more = json["more"] as? Bool
        }
    }
    enum PageOutcome { case page(Page), unreadable, hidden, noAnswer, busy }

    /// Asks the browser in front for every picture on its page, for Save All Pictures. Apart from
    /// grab() on purpose: the shortcut must never get more than what the pointer is on.
    static func pictures(from bundleID: String, done: @escaping (PageOutcome) -> Void) {
        observe()
        let id = UUID().uuidString
        var token: NSObjectProtocol?
        // How many profiles have said that they don't have the window in front. Only when all have, nobody can see it.
        var behind = 0
        var hidden: Bool { behind > 0 && behind >= helpers[bundleID]?.count ?? 0 }
        func finish(_ outcome: PageOutcome) {
            guard let observer = token else { return }
            token = nil
            center.removeObserver(observer)
            done(outcome)
        }
        token = center.addObserver(forName: .init("no.wiltrus.grabbit.pictures"), object: nil, queue: .main) { note in
            let info = note.userInfo ?? [:]
            guard info["id"] as? String == id else { return }
            let from = info["browser"] as? String ?? ""
            guard from.isEmpty || from == bundleID else { return }
            let error = info["error"] as? String ?? ""
            // Another profile of the same browser may still have the window in front.
            if error == notInFront { behind += 1; return }
            if error == noAccess { return finish(.noAnswer) }
            if !error.isEmpty { return finish(.unreadable) }
            let flat = info["sizes"] as? [Int] ?? [], sizes = stride(from: 0, to: flat.count - 1, by: 2).map { [flat[$0], flat[$0 + 1]] }
            var page = Page(address: info["page"] as? String ?? "", title: info["title"] as? String ?? "", links: info["links"] as? [String] ?? [], sizes: sizes)
            page.hidden = info["hidden"] as? Bool ?? false
            // Not one that comes when nobody waits any more.
            if token != nil, let host = info["host"] as? Int, let more = info["more"] as? Bool {
                page.source = source(page.pictures, more: more, id: id, host: host)
            }
            finish(.page(page))
        }
        // A long page takes a moment to go through. Before the question, as in grab().
        wait(for: bundleID, atMost: 8) {
            if hidden { finish(.hidden) } else if case .busy = silence(bundleID) { finish(.busy) } else { finish(.noAnswer) }
        }
        center.postNotificationName(.init("no.wiltrus.grabbit.askPictures"), object: nil, userInfo: ["id": id],
                                    deliverImmediately: true)
        DispatchQueue.main.asyncAfter(deadline: .now() + 4) { if hidden { finish(.hidden) } }
    }

    /// No extension here. The page in front is better than nothing, where the browser can tell.
    private static func fallback(_ bundleID: String, _ done: @escaping (Outcome) -> Void) {
        guard there[bundleID] == nil else { return done(silence(bundleID)) }
        let offered = "offeredSetup." + bundleID
        if browsers[bundleID]?.family != .safari, !UserDefaults.standard.bool(forKey: offered) {
            UserDefaults.standard.set(true, forKey: offered)
            return done(.needsExtension)
        }
        page(of: bundleID, done: done)
    }

    /// The page in front, asked with AppleScript. macOS asks once for permission, and Grabbit goes on meanwhile: a script
    /// of its own would hold up everything. Calls back on the main queue. No answer without permission, or from a browser
    /// without AppleScript, like Firefox.
    static func page(of bundleID: String, done: @escaping (Outcome) -> Void) {
        guard let expression = browsers[bundleID]?.urlScript else { return done(.noAnswer) }
        let ask = Process(), answer = Pipe()
        ask.executableURL = URL(fileURLWithPath: "/usr/bin/osascript")
        // A Safari that hangs would otherwise keep Grabbit waiting for two minutes.
        ask.arguments = ["-e", "with timeout of 20 seconds", "-e", "tell application id \"\(bundleID)\" to get \(expression)", "-e", "end timeout"]
        ask.standardOutput = answer
        ask.standardError = FileHandle.nullDevice
        DispatchQueue.global(qos: .userInitiated).async {
            var outcome = Outcome.noAnswer
            if mayAsk(bundleID), (try? ask.run()) != nil {
                let text = String(decoding: answer.fileHandleForReading.readDataToEndOfFile(), as: UTF8.self)
                ask.waitUntilExit()
                let page = text.trimmingCharacters(in: .whitespacesAndNewlines)
                if ask.terminationStatus == 0 { outcome = opened(page) }
            }
            DispatchQueue.main.async { done(outcome) }
        }
    }

    /// Whether macOS lets Grabbit ask that browser. The first time, macOS puts the question to whoever sits there, in words
    /// that take a while to read, so this waits for as long as that takes. When the script above brought the question, it
    /// went away with the script after twenty seconds, and macOS 13 took that as a no for good. Never on the main queue.
    static func mayAsk(_ bundleID: String) -> Bool {
        if permission(bundleID, false) == OSStatus(errAEEventWouldRequireUserConsent) {
            let name = browsers[bundleID]?.name ?? "the browser"
            DispatchQueue.main.async { question(name, true) }
            defer { DispatchQueue.main.async { question(name, false) } }
            return permission(bundleID, true) != OSStatus(errAEEventNotPermitted)
        }
        return permission(bundleID, false) != OSStatus(errAEEventNotPermitted)
    }

    /// Called when macOS asks, with the name of the browser and true, for telling what the question is about. With false once
    /// someone has answered.
    static var question: (String, Bool) -> Void = { _, _ in }

    /// What macOS says about it, after asking if it may ask. Something else in the tests.
    static var permission: (String, Bool) -> OSStatus = { bundleID, ask in
        guard let browser = NSAppleEventDescriptor(bundleIdentifier: bundleID).aeDesc else { return noErr }
        return AEDeterminePermissionToAutomateTarget(browser, typeWildCard, typeWildCard, ask)
    }

    static func opened(_ page: String) -> Outcome { page.hasPrefix("https://") ? .page(page) : .noPage }

    /// Nobody saw the pointer there, so pointing better is no help. save.py says about the same of a page on the web.
    static func openFirst(_ bundleID: String) -> String {
        "Open the post, picture or video first, then try again."
            + (browsers[bundleID]?.family == .safari ? "" : " Or add the extension: Grabbit Settings → Browser → Set Up.")
    }

    /// The names of the browsers where the extension is connected right now.
    static func connectedBrowsers(done: @escaping ([String]) -> Void) {
        connections { done($0.keys.sorted()) }
    }

    /// Those browsers, and the version of the extension in each. Empty before 0.5.1, which didn't say.
    static func connections(within seconds: Double = 0.8, done: @escaping ([String: String]) -> Void) {
        var found: [String: String] = [:]
        let token = center.addObserver(forName: .init("no.wiltrus.grabbit.pong"), object: nil, queue: .main) { note in
            if let id = note.userInfo?["browser"] as? String {
                found[browsers[id]?.name ?? id] = note.userInfo?["extension"] as? String ?? ""
            }
        }
        center.postNotificationName(.init("no.wiltrus.grabbit.ping"), object: nil, userInfo: nil,
                                    deliverImmediately: true)
        DispatchQueue.main.asyncAfter(deadline: .now() + seconds) {
            center.removeObserver(token)
            done(found)
        }
    }

    /// After an update, an open browser goes on with the old extension. Asks it to read the new one, and
    /// calls back with the browsers that didn't, because their extension is too old to know how.
    static func refreshExtensions(to version: String, done: @escaping ([String]) -> Void) {
        // Plenty of time. When nobody old answers, nothing old counts from then on. See noneLeft().
        connections(within: 3) { before in
            guard before.values.contains(where: { $0 != version }) else { noneLeft(); return done([]) }
            center.postNotificationName(.init("no.wiltrus.grabbit.reload"), object: nil, userInfo: ["version": version],
                                        deliverImmediately: true)
            // Time to start again and say hello.
            DispatchQueue.main.asyncAfter(deadline: .now() + 5) {
                connections(within: 3) { after in noneLeft(); done(outdated(after, version)) }
            }
        }
    }

    /// Not Firefox: it forgets the extension when it quits, and gets the new one the next time it's set up.
    /// Quitting the browser doesn't help: it keeps a copy of the old code. See renew() in background.js.
    static func outdated(_ connections: [String: String], _ version: String) -> [String] {
        connections.filter { $0.value != version && !$0.key.hasPrefix("Firefox") }.keys.sorted()
    }

    /// Opens the page where the extension can be reloaded, in the browser with this name.
    static func openExtensionsPage(_ name: String) {
        guard let id = browsers.first(where: { $0.value.name == name })?.key, let page = URL(string: setupPage(.chromium)),
              let app = NSWorkspace.shared.urlForApplication(withBundleIdentifier: id) else { return }
        NSWorkspace.shared.open([page], withApplicationAt: app, configuration: NSWorkspace.OpenConfiguration())
    }

    // MARK: Setup

    private static let support = FileManager.default.homeDirectoryForCurrentUser
        .appendingPathComponent("Library/Application Support")
    static var hostExecutable: URL { Bundle.main.bundleURL.appendingPathComponent("Contents/MacOS/grabbit-host") }
    static var extensionFolder: URL { Config.supportFolder.appendingPathComponent("Browser Extension") }
    static var firefoxExtensionFolder: URL { Config.supportFolder.appendingPathComponent("Browser Extension (Firefox)") }
    /// The same Firefox extension as one file, for Developer Edition and Nightly.
    static var firefoxPackage: URL { Config.supportFolder.appendingPathComponent("Grabbit for Firefox.xpi") }

    private static func exists(_ url: URL) -> Bool { FileManager.default.fileExists(atPath: url.path) }

    /// Tells every installed Chromium browser, and Firefox, where grabbit-host is. Safe to run at every launch.
    static func installHosts() {
        guard FileManager.default.isExecutableFile(atPath: hostExecutable.path) else { return }
        let base: [String: Any] = [
            "name": hostName,
            "description": "Grabbit",
            "path": hostExecutable.path,
            "type": "stdio",
        ]
        // Arc reads Chrome's folder too on some versions, so both are written when they exist.
        let chromiumProfiles = Set(browsers.values.filter { $0.family == .chromium }.compactMap(\.profile))
        for profile in chromiumProfiles where exists(support.appendingPathComponent(profile)) {
            writeHost(base.merging(["allowed_origins": ["chrome-extension://\(extensionID)/"]]) { $1 },
                      into: support.appendingPathComponent(profile))
        }
        // Opera also looks in Chrome's folder, which isn't there without Chrome. Dia may use either of two.
        let opera = ["com.operasoftware.Opera", "com.operasoftware.OperaGX"]
        for (folder, needs) in [("Google/Chrome", opera), ("Dia", ["Dia"])]
            where needs.contains(where: { exists(support.appendingPathComponent($0)) }) {
            writeHost(base.merging(["allowed_origins": ["chrome-extension://\(extensionID)/"]]) { $1 },
                      into: support.appendingPathComponent(folder))
        }
        // Every Firefox edition reads ~/Library/Application Support/Mozilla/NativeMessagingHosts.
        if exists(support.appendingPathComponent("Firefox")) {
            writeHost(base.merging(["allowed_extensions": [firefoxExtensionID]]) { $1 },
                      into: support.appendingPathComponent("Mozilla"))
        }
    }

    private static func writeHost(_ manifest: [String: Any], into browserFolder: URL) {
        guard let data = try? JSONSerialization.data(withJSONObject: manifest, options: [.prettyPrinted, .sortedKeys])
        else { return }
        let folder = browserFolder.appendingPathComponent("NativeMessagingHosts")
        let file = folder.appendingPathComponent(hostName + ".json")
        if (try? Data(contentsOf: file)) == data { return }
        try? FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        try? data.write(to: file)
    }

    /// Copies the extensions out of the app, to folders the browsers can load and keep.
    static func copyExtension() {
        copy("extension", to: extensionFolder)
        copy("extension-firefox", to: firefoxExtensionFolder)
        copy("extension-firefox.xpi", to: firefoxPackage)
    }

    private static func copy(_ resource: String, to target: URL) {
        guard let bundled = Bundle.main.resourceURL?.appendingPathComponent(resource), exists(bundled) else { return }
        // A folder is compared by the files that matter, a single file (the .xpi) by itself.
        let isFolder = (try? bundled.resourceValues(forKeys: [.isDirectoryKey]))?.isDirectory ?? false
        let parts = isFolder ? ["manifest.json", "background.js", "popup.js", "popup.html", "generated/core.js",
                                "generated/sites.js"] : [""]
        let same = parts.allSatisfy { file in
            let read = { (url: URL) in try? Data(contentsOf: file.isEmpty ? url : url.appendingPathComponent(file)) }
            return read(bundled) == read(target)
        }
        if same && exists(target) { return }
        // The old one stays until all of the new one is there, or a full disk would leave the browser with nothing.
        let files = FileManager.default, new = Config.supportFolder.appendingPathComponent(".new-" + target.lastPathComponent)
        try? files.createDirectory(at: Config.supportFolder, withIntermediateDirectories: true)
        try? files.removeItem(at: new)
        defer { try? files.removeItem(at: new) }
        guard (try? files.copyItem(at: bundled, to: new)) != nil else { return }
        try? files.removeItem(at: target)
        try? files.moveItem(at: new, to: target)
    }

    /// Puts the extension where the browser can load it. false if this copy of Grabbit is incomplete.
    static func prepareSetup() -> Bool {
        copyExtension()
        installHosts()
        return exists(extensionFolder.appendingPathComponent("manifest.json"))
            && exists(firefoxExtensionFolder.appendingPathComponent("manifest.json")) && exists(hostExecutable)
    }

    /// The browser's own page for adding extensions.
    static func setupPage(_ family: Family) -> String {
        family == .firefox ? "about:debugging#/runtime/this-firefox" : "chrome://extensions/"
    }

    /// What the user drags into that page: the folder, or for Firefox the file in it.
    static func setupItem(_ family: Family) -> URL {
        family == .firefox ? firefoxExtensionFolder.appendingPathComponent("manifest.json") : extensionFolder
    }
}
