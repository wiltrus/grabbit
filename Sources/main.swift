import Cocoa
import Carbon
import ServiceManagement

// The updater calls this after the app has quit. Exchanging the two copies in one step means there is
// always an app in place. If macOS looks for the icon in between, it remembers a blank one, and
// notifications keep showing it.
if CommandLine.arguments.count == 4, CommandLine.arguments[1] == "--swap" {
    exit(renamex_np(CommandLine.arguments[2], CommandLine.arguments[3], UInt32(RENAME_SWAP)) == 0 ? 0 : 1)
}

// Writing to save.py's input after it has quit (say, Python failed to start) would otherwise kill
// Grabbit with SIGPIPE. Ignored, the write fails with an error that runEngine already handles.
signal(SIGPIPE, SIG_IGN)

// macOS 26 puts a gear on Settings alone, and moves the items next to it out of line.
UserDefaults.standard.register(defaults: ["NSMenuEnableActionImages": false])

let app = NSApplication.shared
app.setActivationPolicy(.accessory)

// Only one Grabbit at a time. A second copy would fight over the menu bar and the shortcut.
if let id = Bundle.main.bundleIdentifier,
   let other = NSRunningApplication.runningApplications(withBundleIdentifier: id).first(where: { $0 != .current }) {
    // A new version that was opened from somewhere else. Without a word, it would look broken.
    if let place = other.bundleURL, place.standardizedFileURL != Bundle.main.bundleURL.standardizedFileURL {
        let version = Bundle(url: place)?.infoDictionary?["CFBundleShortVersionString"] as? String
        let alert = NSAlert()
        alert.messageText = "Grabbit \(version.map { $0 + " " } ?? "")is already running"
        alert.informativeText = "Quit it from the rabbit's menu first, then open this one."
        app.activate(ignoringOtherApps: true)
        alert.runModal()
    }
    exit(0)
}

// Set up browser helpers and login only from a location that survives ejecting the DMG. Someone who
// already uses Grabbit from Downloads can go on: an update must not lock them out.
let location = Bundle.main.bundleURL
let downloads = FileManager.default.urls(for: .downloadsDirectory, in: .userDomainMask).first
let readOnly = (try? location.resourceValues(forKeys: [.volumeIsReadOnlyKey]))?.volumeIsReadOnly == true
if Runtime.bundled && (readOnly || location.pathComponents.contains("AppTranslocation")
    || (!Config.shared.setupDone && downloads.map({ location.path.hasPrefix($0.path + "/") }) == true)) {
    let alert = NSAlert()
    alert.messageText = "Move Grabbit to Applications first"
    alert.informativeText = "Quit Grabbit, drag it to Applications in Finder, then open it from there. This keeps your browser connected."
    alert.addButton(withTitle: "Quit Grabbit")
    app.activate(ignoringOtherApps: true)
    alert.runModal()
    exit(0)
}

let item = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
let menu = NSMenu()  // Opened by Pull.swift, since the rabbit can also be pulled out.
let resources = Bundle.main.resourcePath!
var topLine = TopLine()
var updateProgress: String?
let statusLine = menu.addItem(withTitle: "", action: nil, keyEquivalent: "")

/// What the top line of the menu says, or nil for the hint about the shortcut.
var status: String?
/// An app update in progress goes first, and what was there comes back after it.
func refreshStatus() { Menus.setStatus(statusLine, updateProgress ?? status ?? idleTitle()) }

func idleTitle() -> String { "Point and press \(Config.shared.shortcut.display)" }

// The rabbit from the app icon, in its own black and white, so it matches the logo.
let rabbit = MenuBarRabbit(button: item.button, rabbit: NSImage(named: "MenuBarIcon")
    ?? NSImage(systemSymbolName: "bookmark.fill", accessibilityDescription: nil)!)
item.button?.setAccessibilityLabel("Grabbit")

/// The running downloads, on the icon's badge: how much has arrived, or just that it works.
func busyMark() -> MenuBarRabbit.Mark { .busy(actions.queue.share) }

/// A check mark or a warning stays on the icon this long, also when the next download is running.
var markHeldUntil = Date.distantPast

/// Shows the progress of the running downloads in the menu bar and the menu.
func showProgress() {
    guard !actions.jobs.isEmpty else { return }
    if Date() >= markHeldUntil { rabbit.show(busyMark()) }
    let message = actions.queue.message
    status = message
    refreshStatus()
    item.button?.toolTip = message
    item.button?.setAccessibilityValue(message)
    Onboarding.shared.status(message)
}

/// Shows a message in the menu and a mark on the icon.
/// keep: it stays in the menu until it has been read, as failures do. seen: nobody needs a bubble under the rabbit for it, but VoiceOver says it.
func show(_ message: String, _ mark: MenuBarRabbit.Mark, keep: Bool = false, seen: Bool = false) {
    let id = topLine.say()
    status = message
    refreshStatus()
    item.button?.toolTip = message
    item.button?.setAccessibilityValue(message)
    if seen || [.saved, .failed, .note("!")].contains(mark) {
        NSAccessibility.post(element: NSApp as Any, notification: .announcementRequested, userInfo: [
            .announcement: message, .priority: NSAccessibilityPriorityLevel.high.rawValue])
        if !seen { Notifier.shared.unheard(message) }
        // Two in a row should both move.
        rabbit.show(.none)
    }
    rabbit.show(mark)
    Onboarding.shared.status(message, mark)
    // Whatever is being worked on says so itself when it's done.
    if case .busy = mark { return }
    markHeldUntil = Date().addingTimeInterval(1.2)
    if !actions.jobs.isEmpty {
        DispatchQueue.main.asyncAfter(deadline: .now() + 1.2) {
            if topLine.said == id && !actions.jobs.isEmpty { rabbit.show(busyMark()) }
        }
    }
    // Long enough to open the menu and read why it didn't work.
    DispatchQueue.main.asyncAfter(deadline: .now() + (mark == .failed ? 10 : 5)) {
        guard topLine.said == id else { return }
        if actions.jobs.isEmpty { rabbit.show(.none) }
        if topLine.timeUp(id, keep: keep || mark == .failed) { moveOn() }
    }
}

/// What was said has been there for long enough. Now it's about what is on its way again, if anything is. A film that is
/// converted says so only once, and that can take minutes.
func moveOn() {
    if actions.jobs.isEmpty { clearStatus() } else { showProgress() }
}

func clearStatus() {
    item.button?.toolTip = nil
    item.button?.setAccessibilityValue(nil)
    status = nil
    refreshStatus()
}

func linkData(_ clip: NSPasteboard) -> Data? {
    guard let s = clip.string(forType: .URL) ?? clip.string(forType: .string),
          s.utf8.count < 65536, s.contains("https://") || s.contains("http://") else { return nil }
    return Data(s.utf8)
}

/// The download tools are being updated, and Grabbit shouldn't restart.
var updatingTools = 0
func updateTools(done: @escaping ([String: Any]?) -> Void) {
    updatingTools += 1
    runEngine("update", timeout: 600, on: updater) { updatingTools -= 1; done($0) }
}

/// Runs save.py. Calls back on the main queue with its JSON answer, or nil if it could not run.
/// progress is called on the main queue for each progress line. Tool updates run on their own
/// queue, so a slow update never holds up a download.
let updater = DispatchQueue(label: "grabbit-update")
/// save.py ready to run, which half of its start goes to otherwise. Only made for the Python inside the app.
let engine = resources + (Runtime.bundled && FileManager.default.fileExists(atPath: resources + "/save.pyc") ? "/save.pyc" : "/save.py")
func runEngine(_ mode: String, input: Data = Data(), timeout: TimeInterval = 600,
               on queue: DispatchQueue = .global(qos: .userInitiated),
               job: EngineJob? = nil, progress: ((EngineProgress) -> Void)? = nil,
               done: @escaping ([String: Any]?) -> Void) {
    runScript(python: Runtime.python, script: engine, mode, input: input, timeout: timeout,
              on: queue, job: job, progress: progress, done: done)
}

/// The capture script with the site files filled in. Sites in Application Support override bundled ones.
/// wholePage: the pictures on the whole page instead of what is under the pointer.
/// moment: the picture the video under the pointer shows right now.
/// files: fetch the first of these that is a file, instead of looking at the page.
/// pull: a name for the rabbit that is out of the menu bar. Then it stays, and tells what that is over.
/// shelf: the address of the page that the window to pick pictures from is open for. See AsideShelf.
func captureText(wholePage: Bool = false, moment: Bool = false, files: [String]? = nil, pull: String? = nil, shelf: String? = nil) -> String? {
    var sites: [String: Any] = [:]
    for folder in [resources + "/sites", Config.supportFolder.appendingPathComponent("sites").path] {
        for name in ((try? FileManager.default.contentsOfDirectory(atPath: folder)) ?? []).sorted() where name.hasSuffix(".json") {
            if let data = FileManager.default.contents(atPath: folder + "/" + name),
               let json = try? JSONSerialization.jsonObject(with: data) {
                // Then the ring on the page goes around the one picture, and not around its post.
                sites[name] = Config.shared.wholePosts ? json : (json as? [String: Any])?.merging(["alone": true]) { $1 } ?? json
            }
        }
    }
    guard var source = try? String(contentsOfFile: resources + "/capture.js", encoding: .utf8),
          let json = try? JSONSerialization.data(withJSONObject: sites.keys.sorted().map { sites[$0]! }),
          let text = String(data: json, encoding: .utf8) else { return nil }
    if wholePage { source = source.replacingOccurrences(of: "/*WHOLE PAGE*/false", with: "true") }
    if moment { source = source.replacingOccurrences(of: "/*MOMENT*/false", with: "true") }
    if let files, let links = try? JSONSerialization.data(withJSONObject: files) {
        source = source.replacingOccurrences(of: "/*FILES*/null", with: String(decoding: links, as: UTF8.self))
    }
    // Each / in it is written as \/, so an address can't have one of these in it and become a part of the script.
    if let shelf, let page = try? JSONEncoder().encode(shelf) {
        source = source.replacingOccurrences(of: "/*SHELF*/null", with: String(decoding: page, as: UTF8.self))
    }
    if let pull { source = source.replacingOccurrences(of: "/*PULL*/null", with: "\"\(pull)\"") }
    else if files == nil, let window = Lookout.window(of: Lookout.aside) {
        source = source.replacingOccurrences(of: "/*WINDOW*/null", with: "[\(Lookout.numbers(window.frame)), \(Lookout.count(window))]")
    }
    return source.replacingOccurrences(of: "/*SITES*/[]", with: text)
}

/// The same, as a file for Aside's command line tool.
func captureScript(wholePage: Bool = false, moment: Bool = false, files: [String]? = nil) -> URL? {
    // Several downloads can ask for a file at the same time, so each of them has a script of its own.
    let file = files != nil ? FileManager.default.temporaryDirectory.appendingPathComponent("grabbit-aside-\(UUID().uuidString).js")
        : Config.supportFolder.appendingPathComponent(wholePage ? "capture-page.js" : moment ? "capture-moment.js" : "capture-run.js")
    try? FileManager.default.createDirectory(at: Config.supportFolder, withIntermediateDirectories: true)
    guard let text = captureText(wholePage: wholePage, moment: moment, files: files),
          (try? text.write(to: file, atomically: true, encoding: .utf8)) != nil else { return nil }
    return file
}

let asideCLI = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent(".local/bin/aside")
private let asideSilent = "Aside isn't answering. Quit it, open it again, and try once more."

class Actions: NSObject {
    var capturing = false

    @objc func openFolder() {
        let folder = Config.shared.saveFolder
        // The suggested folder isn't there before the first grab.
        Disk.when([folder], { try? FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true) }) {
            if $0 == nil || !NSWorkspace.shared.open(folder) { NSSound.beep() }
        }
    }
    @objc func openSettings() { SettingsWindow.shared.show() }
    @objc func quit() { app.terminate(nil) }

    /// What to take of the thing under the pointer. Each has its own shortcut.
    enum Part: String {
        case all = "shortcut"
        /// Save Video Frame: only the picture that the video shows right now.
        case moment = "video frame"
        /// Save Sound. The browser is asked the same as for the video, and save.py leaves out the picture.
        case sound = "sound"

        /// What save.py is asked to do with the link.
        var mode: String { self == .sound ? "sound" : "url" }
    }

    @objc func saveMoment() { capture(.moment) }
    @objc func saveSound() { capture(.sound) }

    /// When the browser found nothing to give.
    private func nothing(_ part: Part) -> String {
        switch part {
        case .all: return Quips.say("nothing", "Point right at the picture or video.")
        case .moment: return Quips.say("nothing", "Press play on a video first. Grabbit saves the picture it shows.")
        case .sound: return Quips.say("nothing", "Point right at the video" + (Hotkey.sound.held.map { ", and press \($0.display)." } ?? "."))
        }
    }

    func capture(_ part: Part = .all) {
        let front = NSWorkspace.shared.frontmostApplication?.bundleIdentifier
        if let front, BrowserBridge.browser(front) != nil {
            captureFromBrowser(front, part)
            return
        }
        guard front == Lookout.aside else {
            Misses.note(part.rawValue, "not a browser", app: front)
            show(BrowserBridge.noWay(into: NSWorkspace.shared.frontmostApplication?.bundleURL, video: part != .all)
                 // Often Grabbit's own window, right after the welcome, with the page beside it and the pointer on the picture.
                 ?? (part != .all ? "Click the page with the video in your browser, then press again."
                        : "Click the page in your browser, then press again. Or copy a link and choose Save from Clipboard."), .failed)
            NSSound.beep()
            return
        }
        guard FileManager.default.isExecutableFile(atPath: asideCLI.path), let script = captureScript(moment: part == .moment) else {
            Misses.note(part.rawValue, "no connection", app: "Aside")
            show("Grabbit can’t connect to Aside. Copy the link and choose Save from Clipboard.", .failed)
            NSSound.beep()
            return
        }
        guard !capturing else { return stillLooking(part) }
        capturing = true
        asked = Date()
        show("Looking in Aside…", .busy(nil))
        // Read the pointer right away, even while the previous download is running.
        askAside(script, for: part == .moment ? 10 : 6) { answer in
            self.capturing = false
            let outcome: BrowserBridge.Outcome
            switch answer {
            case .lines: outcome = answer.link.map { BrowserBridge.found($0, grab: "") } ?? .nothing(page: answer.seen["page"], seen: answer.seen["seen"])
            case .unreadable: outcome = .unreadable
            case .hidden: outcome = .hidden
            case .busy: outcome = .busy(nil)
            case .silent: outcome = .noAnswer
            }
            self.received(outcome, from: Lookout.aside, part)
        }
    }

    /// When the browser was asked.
    private var asked: Date?

    /// Pressed again before the browser has answered.
    private func stillLooking(_ part: Part) {
        Misses.note(part.rawValue, "pressed again while looking", since: asked)
        NSSound.beep()
    }

    private func askAsideForFile(_ links: [String], done: @escaping (String?) -> Void) {
        guard let script = captureScript(files: links) else { return done(nil) }
        askAside(script, for: 30) { answer in
            try? FileManager.default.removeItem(at: script)
            done(answer.link)
        }
    }

    /// What Aside answered: the lines capture.js printed, or why there are none.
    enum Answer {
        case lines([String])
        /// A page Aside keeps to itself.
        case unreadable
        /// A private window.
        case hidden
        /// Nothing in time. The page keeps the script waiting.
        case busy
        /// Something is wrong between Aside and its command line tool.
        case silent

        /// The page, and what the pointer was on there, when there was no link.
        var seen: [String: String] {
            guard case .lines(let lines) = self, let line = lines.first(where: { $0.hasPrefix("GRABBIT-SEEN:") }) else { return [:] }
            return (try? JSONSerialization.jsonObject(with: Data(line.dropFirst(13).utf8))) as? [String: String] ?? [:]
        }

        /// The link among the lines.
        var link: String? {
            guard case .lines(let lines) = self else { return nil }
            return lines.first { $0.hasPrefix("GRABBIT:https://") || $0.hasPrefix("GRABBIT:" + BrowserBridge.itself) }
                .map { String($0.dropFirst(8)) }
        }
    }

    /// Runs a script in Aside's page in front. Calls back on the main queue.
    func askAside(_ script: URL, for seconds: TimeInterval, done: @escaping (Answer) -> Void) {
        DispatchQueue.global(qos: .userInitiated).async {
            // A file, not a pipe: a process the tool leaves behind would keep a pipe open, and the
            // shortcut busy.
            let cli = Process(), files = FileManager.default
            let answer = files.temporaryDirectory.appendingPathComponent("grabbit-aside-\(UUID().uuidString)")
            files.createFile(atPath: answer.path, contents: nil)
            defer { try? files.removeItem(at: answer) }
            cli.executableURL = asideCLI
            cli.arguments = ["repl", "--host", "local", "--agent", "other", "--title", "Grabbit", "--file", script.path]
            cli.standardError = FileHandle.nullDevice
            cli.standardInput = FileHandle.nullDevice
            var result = Answer.silent
            do {
                cli.standardOutput = try FileHandle(forWritingTo: answer)
                try cli.run()
                let start = Date()
                DispatchQueue.global().asyncAfter(deadline: .now() + seconds) {
                    if cli.isRunning { cli.terminate() }
                }
                DispatchQueue.global().asyncAfter(deadline: .now() + seconds + 1) {
                    if cli.isRunning { kill(cli.processIdentifier, SIGKILL) }
                }
                cli.waitUntilExit()
                let late = Date().timeIntervalSince(start) >= seconds
                let lines = String(decoding: try Data(contentsOf: answer), as: UTF8.self)
                    .split(whereSeparator: { $0.isNewline }).map(String.init)
                if cli.terminationStatus == 0 { result = .lines(lines) }
                else if lines.contains("GRABBIT-HIDDEN") { result = .hidden }
                else if lines.contains("GRABBIT-UNREADABLE") { result = .unreadable }
                else if late { result = .busy }
            } catch {}
            let answered = result
            DispatchQueue.main.async { done(answered) }
        }
    }

    /// Chrome, Arc, Brave, Edge and others through the extension. Safari gives the page in front.
    func captureFromBrowser(_ bundleID: String, _ part: Part = .all) {
        guard !capturing else { return stillLooking(part) }
        let name = BrowserBridge.browser(bundleID)?.name ?? "the browser"
        if part == .moment, BrowserBridge.browser(bundleID)?.family == .safari {
            Misses.note(part.rawValue, "not in Safari", app: name)
            show(Quips.say("noAnswer", "Safari only tells Grabbit which page is open. Open the video in Chrome, Firefox or another "
                + "browser with Grabbit’s extension."), .failed)
            NSSound.beep()
            return
        }
        capturing = true
        asked = Date()
        show("Looking in \(name)…", .busy(nil))
        BrowserBridge.grab(from: bundleID, moment: part == .moment) { outcome in
            self.capturing = false
            self.received(outcome, from: bundleID, part)
        }
    }

    /// What a browser answered, about what the pointer was on, or (pulled) what the rabbit was let go on.
    func received(_ outcome: BrowserBridge.Outcome, from bundleID: String, _ part: Part = .all, pulled: Bool = false) {
        let aside = bundleID == Lookout.aside, name = aside ? "Aside" : BrowserBridge.browser(bundleID)?.name ?? "the browser"
        // tip: what the rabbit says when it's back, for those who watched it go.
        func fail(_ reason: String, _ message: String, tip: String, page: String? = nil, seen: String? = nil) {
            Misses.note(pulled ? "rabbit" : part.rawValue, reason, app: name, page: page, seen: seen, since: pulled ? nil : asked)
            show(message, .failed)
            NSSound.beep()
            if pulled { pull.say(tip) }
        }
        switch outcome {
        case .link(let link, let grab, let hidden):
            // Only the extension and Aside can fetch a file. Without them there's nobody to wait for.
            enqueue(Data(link.utf8), mode: part.mode, link: link, hidden: hidden, ask: aside ? askAsideForFile : grab.isEmpty ? nil : { BrowserBridge.file($0, grab: grab, done: $1) })
        case .page(let page):
            // save.py knows this ending, and explains it when there was nothing to save on the page.
            let hasExtension = BrowserBridge.browser(bundleID)?.family != .safari
            let address = String(page.prefix { $0 != "#" }) + "#grabbit-page" + (hasExtension ? "=extension" : "")
            enqueue(Data(address.utf8), mode: part.mode, link: page)
        case .noPage:
            let why = BrowserBridge.openFirst(bundleID)
            fail("no page", pulled ? emptyHanded + " " + why : Quips.say("nothing", why), tip: emptyHanded)
        case .nothing(let page, let seen):
            fail("nothing", pulled ? emptyHanded + " Drop it right on a picture or video." : nothing(part), tip: emptyHanded, page: page, seen: seen)
        case .asksFirst(let page):
            fail("cookie box", Quips.say("consent", "A cookie box is in the way. Answer it first, then try again."),
                tip: "A cookie box is in the way. Answer it first.", page: page)
        case .unreadable:
            let why = "\(name) doesn't let \(aside ? "Grabbit" : "extensions") read this page. Try on another one."
            fail("unreadable", Quips.say("unreadable", why), tip: why)
        case .hidden:
            fail("hidden window", Quips.say("unreadable", BrowserBridge.hiddenWindow(aside: aside)),
                tip: "Grabbit can't see this window. Click me to read why.")
        case .closed(let tab):
            let what = tab ? "The tab" : name
            fail("closed", Quips.say("missing", "\(what) was closed before Grabbit got it. Open it again, and try once more."),
                tip: "\(what) was closed too soon.")
        case .needsExtension:
            Misses.note(pulled ? "rabbit" : part.rawValue, "no extension", app: name)
            show("\(name) needs the Grabbit extension first.", .note("!"), seen: true)  // So does the window that opens.
            Onboarding.shared.setUp(bundleID)
        case .noAnswer:
            let help = aside ? asideSilent : BrowserBridge.browser(bundleID)?.family == .safari
                ? "Allow Grabbit to read Safari in System Settings → Privacy & Security → Automation, or use Save from Clipboard."
                : "Open Grabbit Settings and click Set Up next to Browser, or use Save from Clipboard."
            fail("no answer", Quips.say("noAnswer", help), tip: "\(name) didn't answer. Click me to read why.")
        case .busy(let page?):
            // save.py goes by the address if that is a post, and says that the page is busy if not.
            enqueue(Data((String(page.prefix { $0 != "#" }) + "#grabbit-page=busy").utf8), mode: part.mode, link: page)
        case .busy:
            let why = "The page is busy. Give it a moment, and try again."
            fail("busy", Quips.say("timeout", why), tip: why)
        }
    }

    /// It was let go where there is no page.
    func droppedOutside(_ app: String) {
        Misses.note("rabbit", "not on a page")
        show(emptyHanded + " " + (BrowserBridge.noWay(into: NSWorkspace.shared.urlForApplication(withBundleIdentifier: app))
                                  ?? "Drop it on a picture or video in your browser."), .failed)
        NSSound.beep()
        pull.say(emptyHanded)
    }
    private let emptyHanded = "The rabbit came back empty-handed."

    // MARK: All pictures on the page

    /// The menu's Save All Pictures. Never reached from the shortcut, and never downloads
    /// anything before the user has seen how many there are and said yes.
    @objc func savePage() {
        if shelf.isOpen { return shelf.comeForward() }  // It can be behind the browser.
        guard !capturing, !question else { NSSound.beep(); return }
        let browser = NSWorkspace.shared.frontmostApplication
        let id = browser?.bundleIdentifier ?? ""
        func fail(_ reason: String, _ message: String) {
            Misses.note("all pictures", reason, app: BrowserBridge.browser(id)?.name ?? id, message: message)
            show(Quips.say(reason, message), .failed)
            NSSound.beep()
        }
        let received = { (outcome: BrowserBridge.PageOutcome) in
            self.capturing = false
            let name = BrowserBridge.browser(id)?.name ?? "Aside"
            switch outcome {
            case .page(let page): self.confirm(page, from: browser)
            case .unreadable: fail("unreadable", "\(name) doesn't let \(name == "Aside" ? "Grabbit" : "extensions") read this page. Try on another one.")
            case .hidden: fail("unreadable", BrowserBridge.hiddenWindow(aside: name == "Aside"))
            case .noAnswer: fail("noAnswer", name == "Aside" ? asideSilent : "Open Grabbit Settings and click Set Up next to Browser.")
            case .busy: fail("timeout", "The page is busy. Give it a moment, and try again.")
            }
        }
        if id == "at.studio.AsideBrowser" {
            guard FileManager.default.isExecutableFile(atPath: asideCLI.path),
                  let script = captureScript(wholePage: true) else { return received(.noAnswer) }
            capturing = true
            show("Looking for pictures in Aside…", .busy(nil))
            let shelf = AsideShelf(asideCLI)
            askAside(script, for: 8) { answer in
                switch answer {
                case .lines(let lines):
                    guard var page = BrowserBridge.Page(lines: lines) else { return received(.unreadable) }
                    if let more = page.more, let script = captureText(shelf: page.address) {
                        page.source = shelf?.source(page.pictures, more: more, script: script)
                    }
                    received(.page(page))
                case .unreadable: received(.unreadable)
                case .hidden: received(.hidden)
                case .busy: received(.busy)
                case .silent: received(.noAnswer)
                }
            }
        } else if let known = BrowserBridge.browser(id) {
            guard known.family != .safari else {
                return fail("noAnswer", "Safari only tells Grabbit which page is open. Open it in Chrome, Firefox or another browser with Grabbit’s extension.")
            }
            capturing = true
            show("Looking for pictures in \(known.name)…", .busy(nil))
            BrowserBridge.pictures(from: id, done: received)
        } else {
            fail("nothing", "Click the page in your browser first, then try again.")
        }
    }

    private func confirm(_ page: BrowserBridge.Page, from browser: NSRunningApplication?) {
        guard !page.links.isEmpty else {
            Misses.note("all pictures", "nothing", app: browser?.localizedName, page: page.address)
            show(Quips.say("nothing", "Found no pictures on this page. Scroll down first if they show up on the way."), .failed)
            NSSound.beep()
            return
        }
        show("Found \(page.links.count == 1 ? "1 picture" : "\(page.links.count) pictures")", .note("?"))
        shelf.show(page, from: page.source, folder: Config.shared.folder(for: "pictures").lastPathComponent) { [self] picked in
            browser?.activate()  // Back to the page.
            guard let picked, !picked.isEmpty, let input = try? JSONSerialization.data(withJSONObject: [
                "page": page.address, "title": page.title, "links": picked]) else { return show("Nothing saved.", .note("×")) }
            enqueue(input, mode: "page", link: page.address, hidden: page.hidden)
        }
    }
    private let shelf = ShelfWindow()
    /// The question about a report is open.
    private var question = false
    /// Someone is about to answer something, so Grabbit shouldn't restart.
    var asking: Bool { question || shelf.isOpen }

    // MARK: Cancel

    /// Stops the running downloads and the ones waiting.
    @objc func cancel() {
        guard !jobs.isEmpty else { return }
        status = "Cancelling…"
        refreshStatus()
        queue.cancel()
    }

    func updateCancelItem() {
        cancelItem.isHidden = jobs.isEmpty
        cancelItem.title = jobs.count > 1 ? "Cancel \(jobs.count) Downloads" : "Cancel Download"
    }

    // MARK: History and folders

    @objc func showHistory() {
        HistoryWindow.shared.shortcut = Config.shared.shortcut.display
        HistoryWindow.shared.show()
    }

    @objc func revealGrab(_ sender: NSMenuItem) {
        Disk.find(sender.representedObject as? [URL] ?? []) { files in
            if files.isEmpty { NSSound.beep() } else { NSWorkspace.shared.activateFileViewerSelecting(files) }
        }
    }

    @objc func pickFolder(_ sender: NSMenuItem) {
        guard let folder = sender.representedObject as? URL else { return }
        useFolder(folder)
    }

    @objc func chooseFolder() {
        let panel = NSOpenPanel.forSaveFolder()
        NSApp.activate(ignoringOtherApps: true)
        if panel.runModal() == .OK, let url = panel.url { useFolder(url) }
    }

    /// The next grab uses the new folder. Waiting ones keep theirs.
    func useFolder(_ folder: URL) {
        Config.shared.folder = folder
        let saved = Config.shared.save()
        SettingsWindow.shared.reload()
        if saved { show("Saving to \(folder.lastPathComponent)", .note("→")) }
    }

    // MARK: Help

    @objc func showNews() { NewsWindow.shared.show(News.since(nil), asked: true) }
    @objc func openGuide() { NSWorkspace.shared.open(Help.guide) }
    @objc func reportBug() { help(bug: true) }
    @objc func suggestIdea() {
        // Nothing to ask about. Whoever isn't logged in hears it from GitHub.
        if Help.email.isEmpty { NSWorkspace.shared.open(Help.idea) } else { help(bug: false) }
    }

    /// Asks where to write, and what to take along. Nothing leaves this Mac before the form is sent.
    private func help(bug: Bool) {
        guard !question else { NSSound.beep(); return }
        let front = NSWorkspace.shared.frontmostApplication
        let usual = URL(string: "https://example.com").flatMap { NSWorkspace.shared.urlForApplication(toOpen: $0) }
        var report = Help.Report(browser: Help.browser([front?.bundleURL, usual]))
        let form = Help.Question(bug: bug, miss: bug ? Misses.recent().map { Help.shareable($0) } : nil)
        question = true
        app.activate(ignoringOtherApps: true)
        ask(form.alert) { [self] answer in
            question = false
            report.miss = form.included
            let text = bug ? report.text : ""
            switch answer {
            case .alertFirstButtonReturn:
                NSWorkspace.shared.open(bug ? report.link : Help.idea)
            case .alertSecondButtonReturn:
                if !Help.email.isEmpty, let mail = Help.mail(bug ? "Grabbit: a bug" : "Grabbit: an idea", text),
                   NSWorkspace.shared.open(mail) { return }
                // Also when there is no app for email.
                NSPasteboard.general.clearContents()
                NSPasteboard.general.setString(Help.email.isEmpty ? text : Help.email + "\n\n" + text, forType: .string)
                show(Help.email.isEmpty ? "Report copied." : "No email app opened, so the address is copied.", .note("✓"))
                front?.activate()
            default:
                front?.activate()
            }
        }
    }

    /// Saves the copied link, or the copied picture when there is no link.
    @objc func save() {
        let clip = NSPasteboard.general
        if let data = linkData(clip) {
            enqueue(data, mode: "url", link: nil)
        } else if let png = clip.data(forType: .png) ?? clip.data(forType: .tiff).flatMap({
            NSBitmapImageRep(data: $0)?.representation(using: .png, properties: [:])
        }) {
            enqueue(png, mode: "png", link: nil)
        } else {
            show("Copy a link or a picture first.", .failed)
            NSSound.beep()
        }
    }

    /// Everything that was grabbed since the last pause, for ⌘V.
    func copyHaul() {
        // While the browser is asked, there is one more on its way.
        Haul.copy(waiting: jobs.map(\.since) + (capturing ? [Date()] : [])) { message, mark in
            show(message, mark, keep: mark != .note("✓"), seen: mark == .note("✓"))  // Nothing else says what is missing.
            if mark != .note("✓") { NSSound.beep() }
        }
    }

    /// Downloads running or waiting, for Cancel.
    var jobs: [EngineJob] { queue.jobs }
    let queue = EngineQueue()

    /// hidden: from a private window. ask: how to get the file from the browser, if the site doesn't give it to Grabbit.
    func enqueue(_ data: Data, mode: String, link: String?, hidden: Bool = false,
                 ask: (([String], @escaping (String?) -> Void) -> Void)? = nil) {
        // Save To applies to new grabs. Waiting ones keep the folder chosen for them.
        let job = EngineJob(folder: Config.shared.saveFolder, hidden: hidden)
        job.ask = ask
        // A drawing from the page is its own link. The notification and the history want the page.
        let link = link?.hasPrefix(BrowserBridge.itself) == true ? nil : link
        queue.add(job) { self.run(job, data, mode: mode, link: link) }
        updateCancelItem()
        show(queue.message, busyMark())
    }

    /// before: what save.py answered the first time, when this is the file the browser handed over.
    private func run(_ job: EngineJob, _ data: Data, mode: String, link: String?, before: [String: Any]? = nil) {
        // save.py stops a stalled download itself, so a long limit here
        // only catches a stuck engine. Big files that keep coming in may take their time.
        runEngine(mode, input: data, timeout: 3 * 3600, job: job, progress: { event in
            // Not after it finished or was cancelled.
            guard !job.isCancelled, self.jobs.contains(where: { $0 === job }) else { return }
            switch event {
            case .percent(let value): job.percent = value; job.stage = nil
            case .stage(let stage): job.stage = stage
            }
            showProgress()
        }) { answer in
            if answer?["ok"] as? Bool == false, !job.isCancelled, let ask = job.ask, let link,
               let links = answer?["ask"] as? [String] {
                job.ask = nil
                job.goOn()
                job.stage = "ask"
                showProgress()
                var answered = false
                let done = { (file: String?) in
                    guard !answered else { return }  // Cancel was first.
                    answered = true
                    job.onCancel = nil
                    job.stage = nil
                    guard let file, !job.isCancelled else { return self.finish(job, answer, mode: mode, link: link) }
                    let name = link.addingPercentEncoding(withAllowedCharacters: .alphanumerics) ?? ""
                    self.run(job, Data((file + "#grabbit-link=" + name).utf8), mode: mode, link: link, before: answer)
                }
                job.onCancel = { DispatchQueue.main.async { done(nil) } }  // When all of them are cancelled.
                ask(links, done)
                return
            }
            self.finish(job, wiser(answer, than: before), mode: mode, link: link)
        }
    }

    /// Says how it went.
    private func finish(_ job: EngineJob, _ answer: [String: Any]?, mode: String, link: String?) {
        queue.finished(job)
        updateCancelItem()
        defer { showMissed() }
        if job.isCancelled && answer?["ok"] as? Bool != true {
            // The user asked for it. No joke, no sound, no notification.
            show("Download cancelled.", .note("×"))
            return
        }
        // Where the picture was, not the picture itself, which has just said no.
        let page = answer?["page"] as? String ?? pageBehind(link)
        guard let answer else {
            let message = Runtime.stopped
            let joke = Quips.line("crash")
            Misses.note("download", "crash", page: page, message: message)
            queue.failures.append(message)
            show([joke, message].compactMap { $0 }.joined(separator: " "), .failed)
            Notifier.shared.failed(message, link: page, title: joke)
            NSSound.beep()
            return
        }
        let ok = answer["ok"] as? Bool ?? false
        let message = answer["message"] as? String ?? "Done"
        let files = answer["files"] as? [String] ?? []
        let reason = answer["reason"] as? String ?? (message.hasPrefix("Already in") ? "already" : nil)
        let joke = (ok && reason != "already") ? nil : Quips.line(ok ? reason : reason ?? "failed")
        show([joke, message].compactMap { $0 }.joined(separator: " "),
             !ok ? .failed : ["partial", "first", "still", "original"].contains(reason) ? .note("!") : .saved)
        if ok {
            History.shared.record(files: files,
                                  picked: answer["picked"] as? [String],
                                  page: page,
                                  site: answer["site"] as? String ?? (mode == "png" ? "Copied image" : nil),
                                  account: answer["account"] as? String,
                                  by: answer["credit"] as? String,
                                  asked: job.since)
            Notifier.shared.saved(message, files: files, title: joke)
        } else {
            Misses.note("download", reason ?? "failed", page: page, message: message)
            queue.failures.append(message)
            Notifier.shared.failed(message, link: page, title: joke)
            NSSound.beep()
        }
    }

    /// When the last of several downloads is done: the ones that failed on the way, which the others hid.
    private func showMissed() {
        let failures = queue.failures
        guard jobs.isEmpty, let last = failures.last else { return }
        queue.failures = []
        // A single failure that came last is already showing.
        if failures.count == 1, status?.hasSuffix(last) == true { return }
        show(failures.count == 1 ? "One download failed. \(last)" : "\(failures.count) downloads failed. \(last)",
             .note("!"), keep: true)
    }
}

extension Actions: NSApplicationDelegate {
    /// Opening Grabbit again while it runs. The way in when the rabbit doesn't fit in the menu bar.
    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows: Bool) -> Bool {
        // A click on a notification comes here too, before or after the notification itself is heard about.
        // Then it's the file or the post that was wanted, and Settings would cover it.
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.4) {
            guard Date().timeIntervalSince(Notifier.shared.clicked) > 2 else { return }
            if let welcome = Onboarding.shared.window, welcome.isVisible {
                app.activate(ignoringOtherApps: true)
                welcome.makeKeyAndOrderFront(nil)
            } else {
                self.openSettings()
            }
        }
        return false
    }
}

let actions = Actions()
app.delegate = actions
app.mainMenu = Menus.windowKeys(settings: #selector(Actions.openSettings), target: actions)
func add(_ title: String, _ selector: Selector, key: String = "") -> NSMenuItem {
    let entry = menu.addItem(withTitle: title, action: selector, keyEquivalent: key)
    entry.target = actions
    return entry
}
let cancelItem = add("Cancel Download", #selector(Actions.cancel), key: ".")
cancelItem.isHidden = true
/// Only here when there is something to update to. Looking for it is under Help.
let updateItem = menu.addItem(withTitle: "", action: #selector(Updater.performUpdate), keyEquivalent: "")
updateItem.isHidden = true
menu.addItem(.separator())
menu.addItem(Menus.heading("Save"))
/// One of the ways to save, under the heading.
func addWay(_ title: String, _ symbol: String, _ selector: Selector) -> NSMenuItem {
    let entry = add(title, selector)
    entry.image = NSImage(systemSymbolName: symbol, accessibilityDescription: nil)
    return entry
}
_ = addWay("All Pictures…", "square.grid.2x2", #selector(Actions.savePage))
let momentItem = addWay("Video Frame", "film", #selector(Actions.saveMoment))
let soundItem = addWay("Sound", "waveform", #selector(Actions.saveSound))
_ = addWay("From Clipboard", "doc.on.clipboard", #selector(Actions.save))
menu.addItem(.separator())

/// When macOS says no to one of them, or it's turned off, the menu is still there, without the keys.
func registerOthers() {
    Hotkey.registerOthers()
    Menus.setKeys(momentItem, Hotkey.moment.held)
    Menus.setKeys(soundItem, Hotkey.sound.held)
}

/// Fills the Save To and Recent submenus each time one opens.
final class SubmenuFiller: NSObject, NSMenuDelegate {
    let saveTo = NSMenu(title: "Save To")
    let recent = NSMenu(title: "Recent")

    func menuNeedsUpdate(_ menu: NSMenu) {
        if menu === saveTo {
            Menus.fillSaveTo(menu, folders: Config.shared.recentFolders, current: Config.shared.saveFolder,
                             target: actions, pick: #selector(Actions.pickFolder(_:)),
                             choose: #selector(Actions.chooseFolder), open: #selector(Actions.openFolder))
        } else if menu === recent {
            Menus.fillRecent(menu, grabs: History.shared.recent(5), target: actions,
                             reveal: #selector(Actions.revealGrab(_:)), showAll: #selector(Actions.showHistory))
        }
    }

    func menuWillOpen(_ opened: NSMenu) {
        if opened === statusLine.menu { topLine.opened() }
    }

    func menuDidClose(_ closed: NSMenu) {
        if closed === statusLine.menu, topLine.closed() { moveOn() }
    }
}
let submenus = SubmenuFiller()
menu.delegate = submenus
func addSubmenu(_ submenu: NSMenu) {
    submenu.delegate = submenus
    submenu.autoenablesItems = false
    let entry = menu.addItem(withTitle: submenu.title, action: nil, keyEquivalent: "")
    entry.submenu = submenu
}
addSubmenu(submenus.recent)
addSubmenu(submenus.saveTo)
menu.addItem(.separator())
_ = add("Settings…", #selector(Actions.openSettings), key: ",")
let helpMenu = NSMenu(title: "Help")
let checkItem = Menus.fillHelp(helpMenu, target: actions, news: #selector(Actions.showNews), guide: #selector(Actions.openGuide),
               bug: #selector(Actions.reportBug), idea: #selector(Actions.suggestIdea),
                               update: #selector(Updater.performUpdate))
addSubmenu(helpMenu)
_ = add("Quit", #selector(Actions.quit), key: "q")
refreshStatus()

// MARK: Settings window wiring

let settings = SettingsWindow.shared
settings.tryShortcut = { shortcut in
    // Someone can want one of those for this.
    Hotkey.releaseOthers()
    let status = Hotkey.grab.register(shortcut)
    if status == noErr { return nil }
    registerOthers()
    return status == OSStatus(eventHotKeyExistsErr)
        ? "\(shortcut.display) is already used. Pick another."
        : "That shortcut can't be used (error \(status))."
}
settings.onChange = { refreshStatus(); registerOthers() }
Config.shared.onFailure = { show("Couldn't save the settings. Is the disk full?", .failed) }
settings.notificationsBlocked = Notifier.shared.blocked
settings.runDoctor = { done in runEngine("doctor", timeout: 60, on: .global()) { done(($0?["checks"] as? [[String: Any]]) ?? []) } }
settings.onUpdateTools = { done in
    show("Updating download tools…", .busy(nil))
    updateTools { answer in
        let message = answer?["message"] as? String ?? Runtime.reinstall
        show(message, (answer?["ok"] as? Bool ?? false) ? .note("✓") : .failed)
        done()
    }
}

// MARK: Start

// Downloaded copies carry macOS's quarantine mark on every file inside, which can stop Python,
// ffmpeg and the browser helper from running even after the user chose Open Anyway for Grabbit.
// The user has trusted the app by opening it, so clear the mark from its own files.
if getxattr(Bundle.main.bundlePath, "com.apple.quarantine", nil, 0, 0, 0) >= 0 {
    updater.async {
        let clear = Process()
        clear.executableURL = URL(fileURLWithPath: "/usr/bin/xattr")
        clear.arguments = ["-dr", "com.apple.quarantine", Bundle.main.bundlePath]
        try? clear.run()
        clear.waitUntilExit()
    }
}
// macOS looks through Python and the download tools the first time they run, and the first grab waited many seconds for that.
// So they run once now, in each new version. Asked before the updater writes down which version this is.
if Runtime.bundled, UserDefaults.standard.string(forKey: "lastRunVersion") != UpdateFiles.current {
    DispatchQueue.main.asyncAfter(deadline: .now() + 2) { runEngine("doctor", timeout: 60, on: updater) { _ in } }
}
DispatchQueue.main.async {
    updateItem.target = Updater.shared
    checkItem.target = Updater.shared
    settings.appUpdateButton.target = Updater.shared
    settings.appUpdateButton.action = #selector(Updater.performUpdate)
    Updater.shared.changed = { title, progress in
        for item in [updateItem, checkItem] { item.title = progress ?? title + "…" }
        updateItem.isHidden = Updater.shared.release == nil || progress != nil
        settings.appUpdateButton.title = progress ?? title
        settings.appUpdateButton.isEnabled = progress == nil
        if updateProgress != progress {
            updateProgress = progress
            refreshStatus()
        }
    }
    // A grab is a download only when the browser has answered, and it isn't over before the rabbit is home.
    Updater.shared.busy = { !actions.jobs.isEmpty || actions.capturing || actions.asking || updatingTools > 0 || pull.isAway }
    Updater.shared.start()
    Count.shared.start()
}
BrowserBridge.center.renewKey()
// Keep the browser extension and its helper in step with this version of the app.
BrowserBridge.copyExtension()
BrowserBridge.installHosts()
// An open browser still runs the extension from before the update. Told about once per version.
DispatchQueue.main.asyncAfter(deadline: .now() + 3) {
    let version = UpdateFiles.current, told = "toldToReload"
    BrowserBridge.refreshExtensions(to: version) { old in
        guard !old.isEmpty, UserDefaults.standard.string(forKey: told) != version else { return }
        UserDefaults.standard.set(version, forKey: told)
        Notifier.shared.reload(old)
        // Also in the menu, for those who have notifications turned off.
        show(Notifier.reloadAdvice(old), .note("!"), keep: true)
    }
}
// The rabbit out of the menu bar, for those who find a shortcut too much.
let pull = Pull(item: item, menu: menu, icon: rabbit, aside: asideCLI) { captureText(pull: $0) }
pull.asking = { browser in
    actions.capturing = true
    show("Looking in \(browser == Lookout.aside ? "Aside" : BrowserBridge.browser(browser)?.name ?? "the browser")…", .busy(nil))
}
pull.answered = { browser, outcome in
    actions.capturing = false
    actions.received(outcome, from: browser, pulled: true)
}
pull.lost = actions.droppedOutside
// The question sounds like more than it is, and is about nothing else.
BrowserBridge.question = {
    show($1 ? "Your Mac asks if Grabbit may control \($0). Say yes. It only reads the address of the page." : "Looking in \($0)…", .busy(nil))
}
// The last page of the welcome says it itself until something is grabbed.
Notifier.shared.instead = { if !Onboarding.shared.says($0) { pull.say($0) } }
Hotkey.grab.onPress = { if !settings.keptShortcut(Config.shared.shortcut) { actions.capture() } }
Hotkey.moment.onPress = { if !settings.keptShortcut(Config.shared.shortcut.withOneMore) { actions.capture(.moment) } }
Hotkey.sound.onPress = { if !settings.keptShortcut(Config.shared.shortcut.forSound) { actions.capture(.sound) } }
Hotkey.copy.onPress = { if !settings.keptShortcut(Config.shared.shortcut.forCopy) { actions.copyHaul() } }
// With its last window closed, Grabbit would still be the app in use, and the shortcut would find no browser before someone
// clicks it. So the one that was in use before is again. Not the lock screen or a question from macOS, which are in use too.
var before = NSWorkspace.shared.frontmostApplication
NSWorkspace.shared.notificationCenter.addObserver(forName: NSWorkspace.didActivateApplicationNotification, object: nil, queue: .main) {
    guard let one = $0.userInfo?[NSWorkspace.applicationUserInfoKey] as? NSRunningApplication, one.activationPolicy == .regular else { return }
    before = one
}
// A message with an OK button is never closed. It just stops being the one with the keys.
for left in [NSWindow.willCloseNotification, NSWindow.didResignKeyNotification] {
    NotificationCenter.default.addObserver(forName: left, object: nil, queue: .main) {
        guard ($0.object as? NSWindow)?.styleMask.contains(.titled) == true else { return }
        // Something the window opens on its way out, like a page in the browser, gets to come first.
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.2) {
            if NSApp.isActive, before?.isHidden == false, !NSApp.windows.contains(where: { $0.isVisible && $0.styleMask.contains(.titled) }) { before?.activate() }
        }
    }
}
// Otherwise save.py goes on without Grabbit, and saves files the history never hears about.
NotificationCenter.default.addObserver(forName: NSApplication.willTerminateNotification, object: nil, queue: nil) { _ in
    Onboarding.shared.quitting = true
    actions.jobs.forEach { $0.cancel() }
    pull.stop()
}
let registered = Hotkey.grab.register(Config.shared.shortcut)
registerOthers()
if registered != noErr {
    show("\(Config.shared.shortcut.display) is taken. Open Settings to pick another.", .failed)
}

// First launch: a short welcome that picks the folder and connects the browser.
Onboarding.shared.onFinish = {
    refreshStatus()
    Notifier.shared.setup()
}
Onboarding.shared.startAtLogin = { wanted in
    do { try LoginItem.set(wanted) } catch { SettingsWindow.showLoginHelp() }
}
if Onboarding.isNeeded {
    DispatchQueue.main.async { Onboarding.shared.show() }
} else {
    Notifier.shared.setup()
}

// Keep the download tools fresh. Sites change often, and so do the downloaders.
var nextLook = Date.distantPast
func updateIfStale() {
    // Once a day by the clock on the wall, as in the Updater. Further ahead means that the clock was wrong when it was set.
    guard Date() >= nextLook || nextLook.timeIntervalSinceNow > 90000 else { return }
    nextLook = Date().addingTimeInterval(86400)
    let stamp = Config.supportFolder.appendingPathComponent("last-update")
    let last = (try? FileManager.default.attributesOfItem(atPath: stamp.path))?[.modificationDate] as? Date
    if Runtime.isStale(last) { updateTools { _ in } }
}
DispatchQueue.main.asyncAfter(deadline: .now() + 30) { updateIfStale() }
Timer.scheduledTimer(withTimeInterval: 1800, repeats: true) { _ in updateIfStale() }

app.run()
