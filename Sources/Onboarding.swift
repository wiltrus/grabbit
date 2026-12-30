import AppKit

/// The first-launch window: what Grabbit does, where it saves, the browser, and a first real grab.
/// The rabbit ducks further behind the edge with each step, and jumps up when something is saved.
final class Onboarding: NSObject, NSWindowDelegate {
    static let shared = Onboarding()

    enum Step { case hello, folder, browser, grab }
    struct InstalledBrowser {
        let name: String, icon: NSImage
        var app: URL?
        var family = BrowserBridge.Family.chromium
        /// The one links open in, so most likely the one they use.
        var isDefault = false
    }

    /// Nobody has been through it on this Mac.
    static var isNeeded: Bool { !Config.shared.setupDone || Config.shared.folder == nil }

    /// Called when the user finishes or closes the window.
    var onFinish: () -> Void = {}
    /// Browsers on this Mac that need the extension.
    var browsersToSetUp: () -> [InstalledBrowser] = Onboarding.installedBrowsers

    /// Which browsers have the extension right now.
    var findConnected: (@escaping ([String]) -> Void) -> Void = BrowserBridge.connectedBrowsers
    /// The browser links open in.
    var usual = Onboarding.usualBrowser
    /// Aside needs no extension.
    var hasAside = { NSWorkspace.shared.urlForApplication(withBundleIdentifier: Lookout.aside) != nil }
    /// The part of the screen between the menu bar and the Dock.
    var area: (NSWindow) -> NSRect? = { ($0.screen ?? NSScreen.main)?.visibleFrame }
    /// Makes Grabbit start at login, or not.
    var startAtLogin: (Bool) -> Void = { _ in }
    /// The user has been on the step with "Start Grabbit when I log in", so its check mark counts.
    private var askedAboutLogin = false
    /// How long after the first grab the check mark counts. The Mac's own note about it would cover the rabbit and the sack before.
    var loginWait: TimeInterval = 20
    private var settling: Timer?
    /// Grabbit is quitting, or the Mac is shutting down. That closes the window too, but nobody is done with it.
    var quitting = false

    private(set) var window: NSWindow?
    private(set) var steps: [Step] = []
    private(set) var index = 0
    private var browsers: [InstalledBrowser] = []
    private var history = History.shared
    private var startedAt = Date()
    private var observer: NSObjectProtocol?
    private var celebrated: Grab?
    /// The page about the first grab says that it can be dragged from the sack. So that hangs there until the window is closed.
    private var sack = false
    var needsSack: Bool { window != nil && sack }
    /// What Grabbit said when not all of the first grab came the way it should.
    private var remark: String?
    private var poll: Timer?

    private var poster: PeekView!
    private var page = NSView()
    private let content = NSView()
    private var back: NSButton!
    private var later: NSButton!
    private var posterHeight: NSLayoutConstraint!
    private var backEdge: NSLayoutConstraint?
    private var next: InkButton!
    private var dots: StepDots!
    private let folderName = NSTextField.label("", .systemFont(ofSize: 13, weight: .semibold))
    private let folderPath = NSTextField.label("", .systemFont(ofSize: 11), .secondaryLabelColor)
    private let browserStatus = NSTextField.label("", .systemFont(ofSize: 11), .secondaryLabelColor)
    private var browserButton: NSButton?
    private var browserCheck: NSView?
    /// The browser being set up, step by step, and the browsers that have the extension.
    private var guide: InstalledBrowser?
    private var linked: [String] = []
    private(set) var restartHint: NSTextField?
    /// The shortcut was pressed in a browser before the step with the folder. That one comes after the browser then.
    private var passedBy = false
    /// Opened from Settings or the shortcut, only to set up a browser.
    private var onlySetup = false
    private let loginCheck = NSButton(checkboxWithTitle: "Start Grabbit when I log in", target: nil, action: nil)
    private let hint = NSTextField.wrapping("", .systemFont(ofSize: 12), .secondaryLabelColor, width: Onboarding.textWidth)

    private static let size = NSSize(width: 480, height: 528)
    private static let posterHeight: CGFloat = 212
    private static let textWidth: CGFloat = 372

    private var step: Step { steps[index] }

    func show(history: History = .shared) {
        guard window == nil else {
            NSApp.activate(ignoringOtherApps: true)
            window?.makeKeyAndOrderFront(nil)
            return
        }
        prepare(history: history)
        NSApp.activate(ignoringOtherApps: true)
        window?.makeKeyAndOrderFront(nil)
    }

    /// Shows how to add the extension: to the browser with this bundle id, or to the one the user picks.
    func setUp(_ bundleID: String? = nil) {
        turnToSetup(bundleID)
        NSApp.activate(ignoringOtherApps: true)
        window?.makeKeyAndOrderFront(nil)
        checkBrowsers()
    }

    /// The same, without showing the window.
    func turnToSetup(_ bundleID: String? = nil) {
        let name = BrowserBridge.browser(bundleID)?.name
        if window == nil {
            prepare(onlySetup: true)
        } else if let index = steps.firstIndex(of: .browser) {
            passedBy = !onlySetup && !askedAboutLogin && celebrated == nil
            self.index = index
        }
        guide = browsers.first { $0.name == name }
        // With one browser there's nothing to pick.
        if guide == nil, onlySetup, browsers.count == 1 { guide = browsers[0] }
        render()
    }

    /// Builds the window without showing it.
    func prepare(history: History = .shared, onlySetup: Bool = false) {
        self.history = history
        self.onlySetup = onlySetup
        browsers = browsersToSetUp()
        guide = nil
        linked = []
        (askedAboutLogin, passedBy) = (false, false)
        // Safari needs nothing, so without another browser there's nothing to ask about.
        steps = onlySetup ? [.browser] : browsers.isEmpty ? [.hello, .folder, .grab] : [.hello, .folder, .browser, .grab]
        index = 0
        (celebrated, remark, sack) = (nil, nil, false)
        startedAt = Date()
        build()
        render()
        observer = NotificationCenter.default.addObserver(forName: History.didChange, object: history, queue: .main) {
            [weak self] _ in self?.celebrateIfGrabbed()
        }
    }

    // MARK: Layout

    private func build() {
        let window = QuietWindow(contentRect: NSRect(origin: .zero, size: Onboarding.size),
                                 styleMask: [.titled, .closable, .fullSizeContentView], backing: .buffered, defer: false)
        window.title = "Welcome to Grabbit"
        window.titleVisibility = .hidden
        window.titlebarAppearsTransparent = true
        window.isMovableByWindowBackground = true
        window.isReleasedWhenClosed = false
        window.delegate = self
        window.goBack = { [weak self] in self?.goBack() }
        // Or Tab only knows the buttons that were there when it opened, not those of the steps after.
        window.autorecalculatesKeyViewLoop = true

        poster = PeekView(rabbitHeight: 186, peek: 0)
        // The edge the rabbit hides behind, as thick as the lines it's drawn with.
        let edge = NSBox()
        edge.boxType = .custom
        edge.borderWidth = 0
        edge.fillColor = .black
        back = NSButton(title: "Back", target: self, action: #selector(goBack))
        back.isBordered = false
        back.font = .systemFont(ofSize: 13)
        back.contentTintColor = .secondaryLabelColor
        later = NSButton(title: "Not Now", target: self, action: #selector(skip))
        later.isBordered = false
        later.font = .systemFont(ofSize: 13)
        later.contentTintColor = .secondaryLabelColor
        next = InkButton(title: "Continue", target: self, action: #selector(goNext))
        next.keyEquivalent = "\r"
        dots = StepDots(count: steps.count)
        loginCheck.state = .on
        hint.alignment = .center

        let root = NSView()
        for view in [poster!, edge, content, dots!, back!, later!, next!] as [NSView] {
            view.translatesAutoresizingMaskIntoConstraints = false
            root.addSubview(view)
        }
        posterHeight = poster.heightAnchor.constraint(equalToConstant: Onboarding.posterHeight)
        dots.isHidden = steps.count == 1
        NSLayoutConstraint.activate([
            root.widthAnchor.constraint(equalToConstant: Onboarding.size.width),
            root.heightAnchor.constraint(equalToConstant: Onboarding.size.height),
            poster.topAnchor.constraint(equalTo: root.topAnchor),
            poster.leadingAnchor.constraint(equalTo: root.leadingAnchor),
            poster.trailingAnchor.constraint(equalTo: root.trailingAnchor),
            posterHeight,
            edge.topAnchor.constraint(equalTo: poster.bottomAnchor),
            edge.leadingAnchor.constraint(equalTo: root.leadingAnchor),
            edge.trailingAnchor.constraint(equalTo: root.trailingAnchor),
            edge.heightAnchor.constraint(equalToConstant: 4),
            content.topAnchor.constraint(equalTo: edge.bottomAnchor),
            content.leadingAnchor.constraint(equalTo: root.leadingAnchor),
            content.trailingAnchor.constraint(equalTo: root.trailingAnchor),
            content.bottomAnchor.constraint(equalTo: next.topAnchor, constant: -8),
            next.trailingAnchor.constraint(equalTo: root.trailingAnchor, constant: -24),
            next.bottomAnchor.constraint(equalTo: root.bottomAnchor, constant: -22),
            later.trailingAnchor.constraint(equalTo: next.leadingAnchor, constant: -18),
            later.centerYAnchor.constraint(equalTo: next.centerYAnchor),
            back.centerYAnchor.constraint(equalTo: next.centerYAnchor),
            dots.leadingAnchor.constraint(equalTo: root.leadingAnchor, constant: 26),
            dots.centerYAnchor.constraint(equalTo: next.centerYAnchor),
        ])
        window.contentView = root
        // Only the close button is of use here, and it always sits on the light backdrop.
        window.standardWindowButton(.miniaturizeButton)?.isHidden = true
        window.standardWindowButton(.zoomButton)?.isHidden = true
        window.standardWindowButton(.closeButton)?.superview?.appearance = NSAppearance(named: .aqua)
        window.center()
        self.window = window
    }

    /// Shows the current step. forward is nil for the first one, which doesn't move.
    private func render(forward: Bool? = nil) {
        poll?.invalidate()
        poll = nil
        page.removeFromSuperview()
        page = NSView()
        let guiding = step == .browser && guide != nil && !guideDone
        posterHeight.constant = guiding ? 86 : Onboarding.posterHeight
        let stack: NSStackView
        switch step {
        case .hello: stack = hello()
        case .folder: stack = folder()
        case .browser: stack = guide.map { guideDone ? connectedPage($0) : steps(for: $0) } ?? browser()
        case .grab: stack = celebrated.map(grabbed) ?? firstGrab()
        }
        for view in [page, stack] { view.translatesAutoresizingMaskIntoConstraints = false }
        content.addSubview(page)
        page.addSubview(stack)
        NSLayoutConstraint.activate([
            page.topAnchor.constraint(equalTo: content.topAnchor),
            page.bottomAnchor.constraint(equalTo: content.bottomAnchor),
            page.leadingAnchor.constraint(equalTo: content.leadingAnchor),
            page.trailingAnchor.constraint(equalTo: content.trailingAnchor),
            stack.centerXAnchor.constraint(equalTo: page.centerXAnchor),
            stack.topAnchor.constraint(equalTo: page.topAnchor, constant: step == .hello ? 34 : 24),
        ])
        let peeks: [Step: CGFloat] = [.hello: 0.95, .folder: 0.74, .browser: 0.56, .grab: 0.36]
        let happy = step == .grab ? celebrated != nil : step == .browser && guideDone
        poster.move(to: happy ? 0.95 : guiding ? 0.4 : peeks[step]!, pop: happy)
        poster.cheering = happy && (step != .grab || remark == nil)
        showButtons()
        dots.current = index
        if let forward {
            Motion.enter(page, dx: forward ? 28 : -28)
            NSAccessibility.post(element: window as Any, notification: .layoutChanged)
        }
        window?.makeFirstResponder(nil)
        stayInView(step == .grab ? .top : step == .browser ? guide.map(corner) : nil)
    }

    private var guideDone: Bool { guide.map { linked.contains($0.name) } ?? false }

    /// The browser links open in, when it still needs the extension. The big button sets that one up.
    private var suggested: InstalledBrowser? {
        browsers.first { $0.isDefault && !linked.contains($0.name) }
    }

    private func showButtons() {
        let suggested = step == .browser && guide == nil ? suggested : nil
        let guiding = step == .browser && guide != nil && !guideDone
        let last = index == steps.count - 1
        back.isHidden = index == 0 && guide == nil
        later.isHidden = suggested == nil && !guiding
        // Goes on by itself when the extension connects.
        next.isEnabled = !guiding
        next.alphaValue = guiding ? 0.35 : 1
        next.title = suggested.map { "Set Up " + $0.name } ?? (step == .hello ? "Let’s Go" : guiding ? "Waiting for \(guide!.name)…" : last ? "Done" : "Continue")
        // Back sits next to whatever is to its right.
        backEdge?.isActive = false
        backEdge = back.trailingAnchor.constraint(equalTo: later.isHidden ? next.leadingAnchor : later.leadingAnchor, constant: -18)
        backEdge?.isActive = true
    }

    private enum Corner { case top, right, left }
    private var corner: Corner?

    /// Waits above the browser while the user does something there: by the menu bar for the first grab,
    /// and in a lower corner during setup.
    private func stayInView(_ corner: Corner?) {
        guard let window, corner != self.corner else { return }
        self.corner = corner
        window.level = corner == nil ? .normal : .floating
        window.collectionBehavior = corner == nil ? [] : [.canJoinAllSpaces, .fullScreenAuxiliary]
        guard let corner, let area = area(window) else { return }
        // What is grabbed hangs in the sack under the rabbit, in front of everything. The window is below that, or on a low
        // screen at the left, since the rabbit is at the right.
        let room = corner == .top && Config.shared.sack, low = room && area.height < window.frame.height + 148
        let origin = NSPoint(x: corner == .left || low ? area.minX + 20 : area.maxX - window.frame.width - 20,
                             y: corner == .top ? area.maxY - window.frame.height - (room && !low ? 148 : 12) : area.minY + 20)
        guard window.isVisible else { window.setFrameOrigin(origin); return }
        if Motion.reduced { window.setFrameOrigin(origin); return }
        NSAnimationContext.runAnimationGroup { context in
            context.duration = 0.28
            context.timingFunction = Motion.easeOut
            window.animator().setFrame(NSRect(origin: origin, size: window.frame.size), display: true)
        }
    }

    /// To the right, where it doesn't cover the buttons of the extensions page. To the left when the screen is so low
    /// that it would cover the switch at the top right, and in Firefox, where Open is at the right in the window
    /// the file is dragged into. The other way round when the browser is.
    private func corner(for browser: InstalledBrowser) -> Corner {
        let mirrored = mirrored(browser)
        if browser.family == .firefox { return mirrored ? .right : .left }
        // Tabs, address, bookmarks and the top of the page are 176 points in Chrome 159, and there is some to spare.
        let low = window.flatMap(area).map { $0.height < 20 + Onboarding.size.height + 200 } ?? false
        return (low && !isEdge(browser)) != mirrored ? .left : .right
    }

    /// Edge has the switch in the list at the left of the page, the others at the top right.
    private func isEdge(_ browser: InstalledBrowser) -> Bool { browser.name.hasPrefix("Edge") }

    /// The browser's language goes from right to left.
    private func mirrored(_ browser: InstalledBrowser) -> Bool {
        BrowserWords.rightToLeft(browser.family == .firefox ? browser.app.flatMap(BrowserWords.firefox) ?? "" : Onboarding.chromeWords(browser).mode)
    }

    private func column(_ title: String, _ text: String, _ rest: [NSView] = [], big: Bool = false) -> NSStackView {
        let heading = NSTextField.label(title, Look.rounded(big ? 36 : 26))
        heading.alignment = .center
        let body = NSTextField.wrapping(text, .systemFont(ofSize: big ? 15.5 : 14), .secondaryLabelColor, width: Onboarding.textWidth)
        body.alignment = .center
        let stack = NSStackView(.vertical, spacing: 20, alignment: .centerX, [heading, body] + rest)
        stack.setCustomSpacing(8, after: heading)
        body.widthAnchor.constraint(lessThanOrEqualToConstant: Onboarding.textWidth).isActive = true
        return stack
    }

    /// An icon, two lines of text and something to do, on a panel.
    private func row(_ icons: [NSImage], _ title: NSTextField, _ detail: NSTextField, _ trailing: NSView) -> NSView {
        let pictures = icons.prefix(3).map { icon -> NSView in
            let view = NSImageView(image: icon)
            view.imageScaling = .scaleProportionallyUpOrDown
            view.widthAnchor.constraint(equalToConstant: 30).isActive = true
            view.heightAnchor.constraint(equalToConstant: 30).isActive = true
            // The cell is what VoiceOver finds, and it has no name. The text next to it says what this is.
            view.cell?.setAccessibilityElement(false)
            return view
        }
        let text = NSStackView(.vertical, spacing: 2, alignment: .leading, [title, detail])
        for label in [title, detail] { label.setContentCompressionResistancePriority(.init(200), for: .horizontal) }
        text.setHuggingPriority(.init(1), for: .horizontal)
        (trailing as? NSStackView)?.setHuggingPriority(.required, for: .horizontal)
        trailing.setContentHuggingPriority(.required, for: .horizontal)
        let group = NSStackView(.horizontal, spacing: -8, alignment: .centerY, pictures)
        group.setHuggingPriority(.required, for: .horizontal)
        let line = NSStackView(.horizontal, spacing: 12, alignment: .centerY, [group, text, trailing])
        line.distribution = .fill
        line.translatesAutoresizingMaskIntoConstraints = false
        let plate = PlateView()
        plate.addSubview(line)
        NSLayoutConstraint.activate([
            plate.widthAnchor.constraint(equalToConstant: 420),
            plate.heightAnchor.constraint(equalToConstant: 56),
            line.leadingAnchor.constraint(equalTo: plate.leadingAnchor, constant: 13),
            line.trailingAnchor.constraint(equalTo: plate.trailingAnchor, constant: -13),
            line.centerYAnchor.constraint(equalTo: plate.centerYAnchor),
        ])
        return plate
    }

    private func check(_ label: String) -> NSImageView {
        let view = NSImageView(image: NSImage(systemSymbolName: "checkmark", accessibilityDescription: label) ?? NSImage())
        view.symbolConfiguration = .init(pointSize: 13, weight: .bold)
        view.contentTintColor = .labelColor
        return view
    }

    // MARK: Steps

    /// "Control-Option-S", for people who don't read ⌃⌥.
    static func spoken(_ shortcut: Shortcut) -> String {
        shortcut.keys.map { ($0.name ?? $0.symbol).capitalized }.joined(separator: "-")
    }

    private func hello() -> NSStackView {
        // Safari doesn't say what the pointer is on, also when there's another browser to set up.
        column("Meet Grabbit",
               ((browsers.isEmpty || usesSafari) && !points ? "Open a post or video in \(place)" : "Point at a picture or video in your browser") + "\nand press \(Onboarding.spoken(Config.shared.shortcut)), or pull the rabbit\n" +
               "down from the menu bar and drop it there.\nIt runs off with the original.", big: true)
    }

    private func folder() -> NSStackView {
        askedAboutLogin = true
        refreshFolder()
        let icon = NSWorkspace.shared.icon(for: .folder)
        let change = NSButton(title: "Change…", target: self, action: #selector(chooseFolder))
        return column("Where should the loot go?",
                      "Every grab lands in this folder. If your Mac asks for permission to save here, say yes.",
                      [row([icon], folderName, folderPath, change), loginCheck])
    }

    private func browser() -> NSStackView {
        let safari = NSWorkspace.shared.urlForApplication(withBundleIdentifier: "com.apple.Safari")
            .map { NSWorkspace.shared.icon(forFile: $0.path) }
        let button = NSButton(title: suggested == nil ? "Set Up…" : "Choose…", target: self, action: #selector(setupBrowser))
        // The big button does it, unless there's another browser to choose.
        button.isHidden = suggested != nil && browsers.count == 1
        let done = check("Connected")
        done.isHidden = true
        browserButton = button
        browserCheck = done
        let forgetful = browsers.filter { $0.family == .firefox }.count
        browserStatus.stringValue = forgetful == 0 ? "Needs a small extension, once"
            : forgetful == browsers.count ? "Needs a small extension each time it opens" : "Needs a small extension"
        let own = browsers.isEmpty ? [] : [
            row(browsers.map(\.icon), .label(browsers.map(\.name).listed,
                                             .systemFont(ofSize: 13, weight: .semibold)), browserStatus,
                NSStackView(.horizontal, spacing: 0, alignment: .centerY, [button, done]))]
        let rows = NSStackView(.vertical, spacing: 8, alignment: .centerX, own + [
            row([safari].compactMap { $0 }, .label("Safari", .systemFont(ofSize: 13, weight: .semibold)),
                .label("No setup needed. Open the post or video first.", .systemFont(ofSize: 11), .secondaryLabelColor),
                check("Ready")),
        ])
        showLinked()
        watchBrowsers()
        return column("Give the rabbit eyes",
                      "An extension lets it see what you’re pointing at. It looks only when you ask it to.",
                      [rows])
    }

    /// Notices by itself when the extension connects.
    private func watchBrowsers() {
        checkBrowsers()
        poll = Timer.scheduledTimer(withTimeInterval: 1.5, repeats: true) { [weak self] _ in self?.checkBrowsers() }
    }

    /// What to do in the browser, one line each. Stays above the browser until it's done.
    private func steps(for browser: InstalledBrowser) -> NSStackView {
        watchBrowsers()
        let firefox = browser.family == .firefox
        let words = Onboarding.chromeWords(browser), edge = isEdge(browser), mirrored = mirrored(browser)
        let item = DragTile(file: BrowserBridge.setupItem(browser.family),
                            name: firefox ? "manifest.json" : "Grabbit extension")
        let open = NSButton(title: firefox ? "Copy Address" : "Open Page", target: self, action: #selector(openSetupPage))
        let list = firefox ? [
            line(1, "Copy the address, and paste it into Firefox’s address bar.", open),
            line(2, "Click **\(browser.app.flatMap(BrowserWords.firefox) ?? "Load Temporary Add-on…")**", nil),
            line(3, "Drag this file into the window that opens, and click **Open**.", item),
        ] : [
            line(1, "Open the extensions page in \(browser.name).", open),
            line(2, "Turn on **\(words.mode)**, the switch \(edge ? "on the" : "at the top") \(edge != mirrored ? "left" : "right") of the page.",
                 SwitchPicture(edge: edge, mirrored: mirrored)),
            line(3, "Drag this folder onto the page and let go.", item),
        ]
        let note = NSTextField.wrapping(firefox
            ? "Firefox forgets the extension when it quits, so this is needed again each time."
            : "Nothing happens? Click **\(words.load)**, drag the folder into the window that opens, and confirm. "
                + "Move this window if it hides the button. A list of files opens? Close it, turn on **\(words.mode)**, press **⌘R** and drag again.",
            .systemFont(ofSize: 11), .secondaryLabelColor, width: 420)
        note.attributedStringValue = Onboarding.bold(note.stringValue, note.font!, .secondaryLabelColor)
        note.widthAnchor.constraint(equalToConstant: 420).isActive = true
        let heading = NSTextField.label("Add Grabbit to \(browser.name)", Look.rounded(26))
        let why = NSTextField.label("It’s not from the Chrome Web Store, so one switch has to be on.",
                                    .systemFont(ofSize: 13), .secondaryLabelColor)
        // Only if it takes longer than it should.
        let restart = NSTextField.wrapping("Added it, and still waiting? Quit \(browser.name) and open it again.",
                                           .systemFont(ofSize: 11, weight: .semibold), width: 420)
        restart.widthAnchor.constraint(equalToConstant: 420).isActive = true
        restart.isHidden = true
        restartHint = firefox ? nil : restart
        let stack = NSStackView(.vertical, spacing: 8, alignment: .centerX, [heading] + (firefox ? [] : [why]) + list + [note, restart])
        stack.setCustomSpacing(firefox ? 16 : 6, after: heading)
        if !firefox { stack.setCustomSpacing(14, after: why) }
        stack.setCustomSpacing(12, after: list[2])
        return stack
    }

    /// What the browser calls these two. It follows the Mac's language, and Grabbit is in English.
    private static func chromeWords(_ browser: InstalledBrowser) -> (mode: String, load: String) {
        browser.app.flatMap { BrowserWords.chromium($0) } ?? ("Developer mode", "Load unpacked")
    }

    private func connectedPage(_ browser: InstalledBrowser) -> NSStackView {
        let keys = Onboarding.spoken(Config.shared.shortcut)
        let keep = browser.family == .firefox ? "Firefox forgets the extension when it quits. Set it up again from Settings."
            : "Leave \(Onboarding.chromeWords(browser).mode) on. Without it, \(browser.name) turns the extension off."
        // Each profile has its own extensions, and here it takes only one of them to be connected.
        let other = !onlySetup || browser.family == .firefox ? [] : [
            line(nil, "Another profile? Open its extensions page, turn on **\(Onboarding.chromeWords(browser).mode)** there and drag this folder onto it.",
                 DragTile(file: BrowserBridge.setupItem(browser.family), name: "Grabbit extension"))]
        return column("\(browser.name) is connected",
                      (onlySetup ? "Point at a picture or video and press \(keys).\n" : "") + keep, other)
    }

    /// A numbered instruction on a panel, with what it's about to the right.
    private func line(_ number: Int?, _ text: String, _ trailing: NSView?) -> NSView {
        let circle = number.map(NumberView.init)
        let label = NSTextField.wrapping("", .systemFont(ofSize: 13), width: 230)
        label.attributedStringValue = Onboarding.bold(text, .systemFont(ofSize: 13), .labelColor)
        label.setContentHuggingPriority(.init(1), for: .horizontal)
        label.setContentCompressionResistancePriority(.init(200), for: .horizontal)
        trailing?.setContentHuggingPriority(.required, for: .horizontal)
        let line = NSStackView(.horizontal, spacing: 12, alignment: .centerY, [circle, label, trailing].compactMap { $0 })
        line.distribution = .fill
        line.translatesAutoresizingMaskIntoConstraints = false
        let plate = PlateView()
        plate.addSubview(line)
        NSLayoutConstraint.activate([
            plate.widthAnchor.constraint(equalToConstant: 420),
            plate.heightAnchor.constraint(equalToConstant: trailing is DragTile ? 70 : trailing is SwitchPicture ? 62 : 52),
            line.leadingAnchor.constraint(equalTo: plate.leadingAnchor, constant: 13),
            line.trailingAnchor.constraint(equalTo: plate.trailingAnchor, constant: -13),
            line.centerYAnchor.constraint(equalTo: plate.centerYAnchor),
        ])
        return plate
    }

    /// **bold** in a line of text.
    private static func bold(_ text: String, _ font: NSFont, _ color: NSColor) -> NSAttributedString {
        let result = NSMutableAttributedString()
        for (index, part) in text.components(separatedBy: "**").enumerated() {
            let weight = index % 2 == 1 ? NSFont.systemFont(ofSize: font.pointSize, weight: .semibold) : font
            result.append(NSAttributedString(string: part, attributes: [
                .font: weight, .foregroundColor: index % 2 == 1 ? NSColor.labelColor : color]))
        }
        return result
    }

    private func firstGrab() -> NSStackView {
        let keys = NSStackView(.horizontal, spacing: 8, alignment: .centerY,
                               Config.shared.shortcut.keys.map { KeyCap(symbol: $0.symbol, name: $0.name) })
        keys.setAccessibilityElement(true)
        keys.setAccessibilityRole(.staticText)
        keys.setAccessibilityLabel(Onboarding.spoken(Config.shared.shortcut))
        showHint()
        let stack = column("Your first heist", points ? "Go to a page with a picture or video, point at it and press"
                                                      : "Open a post or video in \(place) and press", [keys, hint])
        stack.setCustomSpacing(14, after: stack.arrangedSubviews[1])
        stack.setCustomSpacing(16, after: keys)
        return stack
    }

    /// Without the extension, Grabbit only knows which page is open.
    private var points: Bool { !linked.isEmpty || hasAside() }

    /// Where that works. Firefox doesn't say which page it is, and nor does a browser Grabbit doesn't know.
    private var place: String {
        usual().map { BrowserBridge.browser($0)?.urlScript != nil } ?? true ? "your browser" : "Safari"
    }

    /// The first press there makes macOS ask, in words that sound like more than it is.
    private var safari: Bool { place == "Safari" || usesSafari }

    private var usesSafari: Bool { BrowserBridge.browser(usual() ?? "com.apple.Safari")?.family == .safari }

    private func showHint() {
        hint.stringValue = points ? "Or pull the rabbit down from the menu bar at the top of your screen, and drop it on the picture or video."
            : (safari ? "The first time, your Mac asks if Grabbit may control Safari. Say yes. It only reads the address of the page.\n\n" : "")
                + "Or copy a picture or link, click the rabbit in the menu bar at the top of your screen and choose Save from Clipboard."
        hint.textColor = .secondaryLabelColor
    }

    private func grabbed(_ grab: Grab) -> NSStackView {
        let picture = CaughtView()
        picture.setAccessibilityLabel(grab.title)
        let folder = grab.urls.first?.deletingLastPathComponent().lastPathComponent ?? "Grabbit"
        picture.whole = remark == nil
        let drag = "ou can drag it from the sack under the rabbit into another program."
        let stack = column(remark == nil ? "Clean getaway!" : "Not bad for a first try!",
                           remark.map { $0 + (sack ? "\nY" + drag : "") }
                               ?? "It’s in the \(folder) folder" + (sack ? ", and y" + drag : ".") + "\nClick the rabbit and choose Recent to find it again.", [picture])
        stack.setCustomSpacing(16, after: stack.arrangedSubviews[1])
        if let file = grab.existing.first {
            // Smaller below a long text, or it would come down among the buttons.
            let size = CGSize(width: 280, height: min(118, 210 - stack.fittingSize.height + picture.fittingSize.height))
            Thumbnails.shared.load(file, size: size, scale: window?.backingScaleFactor ?? 2) { image in
                picture.show(image, within: size)
            }
        }
        return stack
    }

    /// The first grab since the window opened, however it was made.
    private func celebrateIfGrabbed() {
        guard celebrated == nil, let grab = history.grabs.first, grab.date >= startedAt else { return }
        celebrated = grab
        // Not first when the window closes. Restarting the Mac closes it too, and a login item is lost by then:
        // the Mac says yes, but has already put its list away.
        settling = Timer.scheduledTimer(withTimeInterval: loginWait, repeats: false) { [weak self] _ in self?.settleLogin() }
        guard step == .grab else { return }
        sack = Config.shared.sack
        render()
        Motion.enter(page, dy: Motion.reduced ? 0 : -10)
    }

    /// Whether the window says this itself. It does on the last page, until something is grabbed.
    func says(_ message: String) -> Bool { window != nil && step == .grab && hint.stringValue == message }

    /// What Grabbit is doing, or why a grab didn't work, while the last step waits for one.
    func status(_ message: String, _ mark: MenuBarRabbit.Mark = .none) {
        guard window != nil, celebrated == nil else { return hint.stringValue = "" }
        remark = mark == .note("!") ? message : nil
        guard step == .grab else { return }
        hint.stringValue = message
        hint.textColor = mark == .failed ? .labelColor : .secondaryLabelColor
    }

    private func refreshFolder() {
        let folder = Config.shared.saveFolder
        folderName.stringValue = folder.lastPathComponent
        folderPath.stringValue = (folder.path as NSString).abbreviatingWithTildeInPath
        folderPath.lineBreakMode = .byTruncatingMiddle
    }

    private func checkBrowsers() {
        // Someone who finds the way to the extensions page without these steps gets connected too, also in a browser that
        // was opened for the first time while this window is.
        BrowserBridge.installHosts()
        findConnected { [weak self] names in self?.connected(names) }
    }

    func connected(_ names: [String]) {
        guard window != nil, names != linked else { return }
        let before = guideDone
        linked = names
        guard step == .browser else { return }
        if guideDone != before {
            render()
            if guideDone { NSAccessibility.post(element: window as Any, notification: .layoutChanged) }
        } else if guide == nil {
            showLinked()
        }
    }

    private func showLinked() {
        let mine = browsers.map(\.name).filter(linked.contains)
        let all = mine.count == browsers.count
        if !mine.isEmpty { browserStatus.stringValue = all ? "Connected" : "Connected in " + mine.listed }
        // From Settings it can be about another profile, which needs the folder. The button leads there.
        if all { browserButton?.isHidden = !onlySetup }
        browserCheck?.isHidden = !all || onlySetup && !browsers.isEmpty
        showButtons()
    }

    private static func usualBrowser() -> String? {
        NSWorkspace.shared.urlForApplication(toOpen: URL(string: "https://example.com")!)
            .flatMap { Bundle(url: $0)?.bundleIdentifier }
    }

    static func installedBrowsers() -> [InstalledBrowser] {
        let main = usualBrowser()
        let found = ["com.google.Chrome", "company.thebrowser.Browser", "com.brave.Browser", "com.microsoft.edgemac",
                     "com.vivaldi.Vivaldi", "org.chromium.Chromium", "org.mozilla.firefox", "com.google.Chrome.beta",
                     "com.google.Chrome.dev", "com.google.Chrome.canary", "com.operasoftware.Opera", "com.operasoftware.OperaGX",
                     "company.thebrowser.dia", "ai.perplexity.comet", "com.brave.Browser.beta", "com.brave.Browser.nightly",
                     "com.microsoft.edgemac.Beta", "com.microsoft.edgemac.Dev", "org.mozilla.firefoxdeveloperedition", "org.mozilla.nightly"]
            .compactMap { id -> InstalledBrowser? in
                guard let app = NSWorkspace.shared.urlForApplication(withBundleIdentifier: id),
                      let browser = BrowserBridge.browser(id) else { return nil }
                return InstalledBrowser(name: browser.name, icon: NSWorkspace.shared.icon(forFile: app.path), app: app,
                                        family: browser.family, isDefault: id == main)
            }
        return found.filter(\.isDefault) + found.filter { !$0.isDefault }
    }

    // MARK: Actions

    @objc func goBack() {
        if step == .browser, guide != nil {
            guide = nil
            render(forward: false)
            return
        }
        guard index > 0 else { return }
        // The browser comes after the folder again then.
        if step == .browser { passedBy = false }
        index -= 1
        guide = nil
        render(forward: false)
    }

    @objc func goNext() {
        if step == .browser, guide == nil, let suggested { return begin(suggested) }
        advance()
    }

    /// On to the next step without setting up the browser.
    @objc private func skip() { advance() }

    private func advance() {
        if step == .folder, Config.shared.folder == nil {
            // Keep the suggested folder, so it doesn't ask again.
            Config.shared.folder = Config.shared.saveFolder
            Config.shared.save()
        }
        if index < steps.count - 1 {
            index = !passedBy ? index + 1 : step == .browser ? steps.firstIndex(of: .folder)! : step == .folder ? steps.count - 1 : index + 1
            if step == .grab { passedBy = false }
            guide = nil
            render(forward: true)
            return
        }
        window?.close()
    }

    @objc private func chooseFolder() {
        guard let window else { return }
        let panel = NSOpenPanel.forSaveFolder()
        panel.beginSheetModal(for: window) { [weak self] result in
            guard result == .OK, let url = panel.url else { return }
            Config.shared.folder = url
            Config.shared.save()
            self?.refreshFolder()
        }
    }

    /// Sets up the only browser, or lets the user choose one.
    @objc private func setupBrowser(_ sender: NSButton) {
        guard browsers.count > 1 else { browsers.first.map(begin); return }
        let menu = NSMenu()
        for (index, browser) in browsers.enumerated() {
            let item = menu.addItem(withTitle: browser.name, action: #selector(pickBrowser), keyEquivalent: "")
            item.target = self
            item.tag = index
            item.state = linked.contains(browser.name) ? .on : .off
        }
        menu.popUp(positioning: nil, at: NSPoint(x: 0, y: sender.isFlipped ? sender.bounds.maxY + 4 : -4), in: sender)
    }

    @objc private func pickBrowser(_ sender: NSMenuItem) { begin(browsers[sender.tag]) }

    func begin(_ browser: InstalledBrowser) {
        guide = browser
        render(forward: true)
    }

    @objc private func openSetupPage(_ sender: NSButton) {
        guard let guide else { return }
        guard BrowserBridge.prepareSetup() else {
            let alert = NSAlert()
            alert.messageText = Runtime.reinstall
            alert.runModal()
            return
        }
        let hint = restartHint
        DispatchQueue.main.asyncAfter(deadline: .now() + 40) { hint?.isHidden = false }
        let page = BrowserBridge.setupPage(guide.family)
        // Firefox doesn't take its own pages from other apps.
        if guide.family == .chromium, let app = guide.app, let url = URL(string: page) {
            NSWorkspace.shared.open([url], withApplicationAt: app, configuration: NSWorkspace.OpenConfiguration())
            return
        }
        NSPasteboard.general.clearContents()
        NSPasteboard.general.setString(page, forType: .string)
        sender.title = "Copied"
    }

    private func settleLogin() {
        settling?.invalidate()
        settling = nil
        if askedAboutLogin { startAtLogin(loginCheck.state == .on) }
        askedAboutLogin = false
    }

    func windowWillClose(_ notification: Notification) {
        poll?.invalidate()
        poll = nil
        corner = nil
        guide = nil
        if let observer { NotificationCenter.default.removeObserver(observer) }
        observer = nil
        // Whoever was in the middle of it sees it again next time.
        if quitting, celebrated == nil { return }
        let config = Config.shared
        if config.folder == nil { config.folder = config.saveFolder }
        config.setupDone = true
        config.save()
        // The big rabbit isn't needed again. Let go of it once AppKit is done closing the window.
        DispatchQueue.main.async {
            self.page.removeFromSuperview()
            self.window = nil
            self.poster = nil
            self.page = NSView()
        }
        // Quitting is no time to ask about notifications.
        if !quitting { onFinish() }
        // However the window was closed: someone who grabbed something and clicked the red button is done too.
        settleLogin()
    }
}

/// Where you are: a dot for each step, a longer one for this step.
final class StepDots: NSView {
    private let count: Int
    var current = 0 {
        didSet {
            needsDisplay = true
            setAccessibilityLabel("Step \(current + 1) of \(count)")
        }
    }

    init(count: Int) {
        self.count = count
        super.init(frame: .zero)
        setAccessibilityElement(true)
        setAccessibilityRole(.staticText)
    }

    required init?(coder: NSCoder) { fatalError("not used") }

    override var intrinsicContentSize: NSSize { NSSize(width: CGFloat(count) * 13 + 12, height: 7) }

    override func draw(_ dirtyRect: NSRect) {
        var x: CGFloat = 0
        for index in 0..<count {
            let width: CGFloat = index == current ? 19 : 7
            (index == current ? Look.ink : NSColor.tertiaryLabelColor).setFill()
            NSBezierPath(roundedRect: NSRect(x: x, y: 0, width: width, height: 7), xRadius: 3.5, yRadius: 3.5).fill()
            x += width + 6
        }
    }
}

/// The number of an instruction.
private final class NumberView: NSView {
    private let number: Int

    init(_ number: Int) {
        self.number = number
        super.init(frame: .zero)
        setContentHuggingPriority(.required, for: .horizontal)
        setAccessibilityElement(true)
        setAccessibilityRole(.staticText)
        setAccessibilityLabel("Step \(number)")
    }

    required init?(coder: NSCoder) { fatalError("not used") }

    override var intrinsicContentSize: NSSize { NSSize(width: 24, height: 24) }

    override func draw(_ dirtyRect: NSRect) {
        Look.ink.setFill()
        NSBezierPath(ovalIn: bounds).fill()
        let text = NSAttributedString(string: "\(number)", attributes: [.font: Look.rounded(13), .foregroundColor: Look.onInk])
        let size = text.size()
        text.draw(at: NSPoint(x: (bounds.width - size.width) / 2, y: (bounds.height - size.height) / 2))
    }
}

/// The extensions page in small, with the switch where it is there.
private final class SwitchPicture: NSView {
    private let edge: Bool, mirrored: Bool

    init(edge: Bool, mirrored: Bool) {
        (self.edge, self.mirrored) = (edge, mirrored)
        super.init(frame: .zero)
        setAccessibilityElement(false)
    }

    required init?(coder: NSCoder) { fatalError("not used") }

    override var intrinsicContentSize: NSSize { NSSize(width: 124, height: 48) }
    override var isFlipped: Bool { true }

    override func draw(_ dirtyRect: NSRect) {
        let page = NSRect(x: 16, y: 0.5, width: 92, height: 47)
        let shape = NSBezierPath(roundedRect: page, xRadius: 6, yRadius: 6)
        NSColor.textBackgroundColor.setFill()
        shape.fill()
        Look.hairline.setStroke()
        shape.stroke()
        func bar(_ x: CGFloat, _ y: CGFloat, _ width: CGFloat, _ height: CGFloat = 4, _ radius: CGFloat = 2) {
            NSBezierPath(roundedRect: NSRect(x: mirrored ? page.maxX - x - width : page.minX + x, y: page.minY + y, width: width, height: height),
                         xRadius: radius, yRadius: radius).fill()
        }
        NSColor.quaternaryLabelColor.setFill()
        // The heading, and the extensions as cards.
        bar(edge ? 38 : 8, 10, 22)
        for column in 0..<(edge ? 2 : 3) { bar((edge ? 38 : 8) + CGFloat(column) * 26, 25, 23, 14, 3) }
        // The switch, on, larger than it is there.
        let place = edge ? NSPoint(x: 6, y: 25) : NSPoint(x: 62, y: 5)
        Look.ink.setFill()
        bar(place.x, place.y, 24, 14, 7)
        Look.onInk.setFill()
        bar(place.x + 12, place.y + 2, 10, 10, 5)
    }
}

/// The file or folder itself, to drag into the browser. A click shows it in Finder.
final class DragTile: NSView, NSDraggingSource {
    private let file: URL
    private let icon: NSImage
    private let name: String
    /// Something else in the previews.
    var reveal: (URL) -> Void = { NSWorkspace.shared.activateFileViewerSelecting([$0]) }

    init(file: URL, name: String) {
        self.file = file
        self.name = name
        icon = NSWorkspace.shared.icon(for: file.pathExtension == "json" ? .json : .folder)
        super.init(frame: .zero)
        toolTip = "Drag this into your browser, or click to show it in Finder"
        setAccessibilityElement(true)
        setAccessibilityRole(.button)
        setAccessibilityLabel("\(name). Show in Finder")
    }

    required init?(coder: NSCoder) { fatalError("not used") }

    override var intrinsicContentSize: NSSize { NSSize(width: 124, height: 64) }
    override var mouseDownCanMoveWindow: Bool { false }
    /// Like a button: Tab goes here for those who have turned that on, and Space clicks it. A mouse leaves no ring around it.
    override var acceptsFirstResponder: Bool { NSApp.currentEvent?.type != .leftMouseDown }
    override var canBecomeKeyView: Bool { super.canBecomeKeyView && NSApp.isFullKeyboardAccessEnabled }
    override var focusRingMaskBounds: NSRect { bounds }
    override func drawFocusRingMask() { NSBezierPath(roundedRect: bounds, xRadius: 8, yRadius: 8).fill() }
    override func keyDown(with event: NSEvent) {
        if event.charactersIgnoringModifiers == " " { accessibilityPerformPress() } else { super.keyDown(with: event) }
    }
    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }
    override func resetCursorRects() { addCursorRect(bounds, cursor: .openHand) }

    private var iconBox: NSRect { NSRect(x: (bounds.width - 44) / 2, y: 19, width: 44, height: 44) }

    override func draw(_ dirtyRect: NSRect) {
        icon.draw(in: iconBox)
        let text = NSAttributedString(string: name, attributes: [
            .font: NSFont.systemFont(ofSize: 11, weight: .medium), .foregroundColor: NSColor.labelColor])
        text.draw(at: NSPoint(x: (bounds.width - text.size().width) / 2, y: 3))
    }

    override func mouseDown(with event: NSEvent) {}

    override func mouseUp(with event: NSEvent) { accessibilityPerformPress() }

    @discardableResult
    override func accessibilityPerformPress() -> Bool {
        _ = BrowserBridge.prepareSetup()
        reveal(file)
        return true
    }

    override func mouseDragged(with event: NSEvent) {
        _ = BrowserBridge.prepareSetup()
        let item = NSDraggingItem(pasteboardWriter: file as NSURL)
        item.setDraggingFrame(iconBox, contents: icon)
        beginDraggingSession(with: [item], event: event, source: self)
    }

    func draggingSession(_ session: NSDraggingSession, sourceOperationMaskFor context: NSDraggingContext) -> NSDragOperation {
        // Never .move, so dropping it in Finder can't take it away.
        [.copy, .link, .generic]
    }
}

/// A key as it looks on the keyboard, drawn with the logo's thick line.
private final class KeyCap: NSView {
    private let symbol: String
    private let name: String?

    init(symbol: String, name: String?) {
        self.symbol = symbol
        self.name = name
        super.init(frame: .zero)
        setAccessibilityElement(false)
    }

    required init?(coder: NSCoder) { fatalError("not used") }

    override var intrinsicContentSize: NSSize { NSSize(width: name == nil ? 50 : 66, height: 50) }

    override func draw(_ dirtyRect: NSRect) {
        let shape = NSBezierPath(roundedRect: bounds.insetBy(dx: 1.25, dy: 1.25), xRadius: 10, yRadius: 10)
        Look.plate.setFill()
        shape.fill()
        Look.ink.setStroke()
        shape.lineWidth = 2.5
        shape.stroke()
        func centre(_ text: String, _ font: NSFont, y: CGFloat) {
            let string = NSAttributedString(string: text, attributes: [.font: font, .foregroundColor: Look.ink])
            string.draw(at: NSPoint(x: (bounds.width - string.size().width) / 2, y: y))
        }
        if let name {
            centre(symbol, .systemFont(ofSize: 16, weight: .semibold), y: 22)
            centre(name, Look.rounded(10.5, .semibold), y: 8)
        } else {
            let font = Look.rounded(20)
            centre(symbol, font, y: (bounds.height - (symbol as NSString).size(withAttributes: [.font: font]).height) / 2)
        }
    }
}

/// The first grab: its picture, with a check mark on the corner.
private final class CaughtView: NSView {
    private let picture = CALayer()
    private let mark = NSImageView()
    var whole = true { didSet { mark.isHidden = !whole } }
    private var fitted = NSSize(width: 144, height: 108) { didSet { invalidateIntrinsicContentSize(); needsLayout = true } }

    init() {
        super.init(frame: .zero)
        wantsLayer = true
        picture.cornerRadius = 8
        picture.cornerCurve = .continuous
        picture.masksToBounds = true
        layer?.addSublayer(picture)
        clipsToBounds = false  // As it already is from macOS 14 on. The mark sticks out.
        mark.image = CaughtView.check
        addSubview(mark)
        setAccessibilityElement(true)
        setAccessibilityRole(.image)
    }

    required init?(coder: NSCoder) { fatalError("not used") }

    override var intrinsicContentSize: NSSize { fitted }

    func show(_ image: NSImage, within box: CGSize) {
        let scale = min(box.width / max(image.size.width, 1), box.height / max(image.size.height, 1))
        fitted = NSSize(width: (image.size.width * scale).rounded(), height: (image.size.height * scale).rounded())
        picture.contents = image.layerContents(forContentsScale: window?.backingScaleFactor ?? 2)
        if !Motion.reduced {
            Motion.from(0.82, "transform.scale", on: picture, duration: 0.28, timing: Motion.pop)
        }
    }

    override func layout() {
        super.layout()
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        picture.frame = bounds
        CATransaction.commit()
        mark.frame = NSRect(x: bounds.maxX - 17, y: -9, width: 28, height: 28)
    }

    override func updateLayer() {
        picture.backgroundColor = Look.plate.cgColor
        picture.borderWidth = 1
        picture.borderColor = Look.hairline.cgColor
    }

    override var wantsUpdateLayer: Bool { true }

    static let check = NSImage(size: NSSize(width: 28, height: 28), flipped: false) { rect in
        Look.caught.setFill()
        NSColor.white.setStroke()
        let disc = NSBezierPath(ovalIn: rect.insetBy(dx: 1.5, dy: 1.5))
        disc.lineWidth = 3
        disc.fill()
        disc.stroke()
        let tick = NSBezierPath.tick(in: rect.insetBy(dx: 8.5, dy: 8.5))
        tick.lineWidth = 3
        tick.stroke()
        return true
    }
}

extension NSBezierPath {
    static func tick(in rect: NSRect) -> NSBezierPath {
        let path = NSBezierPath()
        path.lineCapStyle = .round
        path.lineJoinStyle = .round
        path.move(to: NSPoint(x: rect.minX, y: rect.minY + rect.height * 0.48))
        path.line(to: NSPoint(x: rect.minX + rect.width * 0.36, y: rect.minY + rect.height * 0.12))
        path.line(to: NSPoint(x: rect.maxX, y: rect.minY + rect.height * 0.88))
        return path
    }
}

extension NSOpenPanel {
    /// Asks for the folder grabs are saved in.
    static func forSaveFolder() -> NSOpenPanel {
        let panel = NSOpenPanel()
        panel.canChooseFiles = false
        panel.canChooseDirectories = true
        panel.canCreateDirectories = true
        panel.prompt = "Save Here"
        panel.message = "Where should Grabbit save your grabs?"
        panel.directoryURL = Config.shared.saveFolder
        return panel
    }
}
