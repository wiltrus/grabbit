import AppKit
import Carbon
import ServiceManagement

/// The settings window: a few settings at a time, behind buttons along the top like in other Mac apps.
final class SettingsWindow: NSObject, NSWindowDelegate, NSToolbarDelegate {
    static let shared = SettingsWindow()

    /// What the buttons along the top show, the most important first.
    enum Pane: String, CaseIterable {
        case general = "General", files = "Files", shortcuts = "Shortcuts", browser = "Browser"
        var symbol: String { [.files: "folder", .shortcuts: "keyboard", .browser: "globe", .general: "gearshape"][self]! }
        var item: NSToolbarItem.Identifier { .init(rawValue) }
    }
    private(set) var pane = Pane.general
    /// Those with something to put right, which would otherwise not be seen from the others.
    private var wrong: Set<Pane> = [] { didSet { if wrong != oldValue { showWrong() } } }

    /// Called after the shortcut, folder or other settings change.
    var onChange: () -> Void = {}
    /// Runs the update (tools) and reports back when it is done.
    var onUpdateTools: (@escaping () -> Void) -> Void = { $0() }
    /// Tries to register a shortcut. Returns an error text, or nil if it worked.
    var tryShortcut: (Shortcut) -> String? = { _ in nil }
    /// Has VoiceOver read what comes up below the button.
    var announce: (String) -> Void = {
        NSAccessibility.post(element: NSApp as Any, notification: .announcementRequested, userInfo: [
            .announcement: $0, .priority: NSAccessibilityPriorityLevel.high.rawValue])
    }
    /// Runs the tool check. Calls back with the results.
    var runDoctor: (@escaping ([[String: Any]]) -> Void) -> Void = { $0([]) }

    /// Tells whether macOS holds back Grabbit's notifications.
    var notificationsBlocked: (@escaping (Bool) -> Void) -> Void = { $0(false) }
    /// The browsers with the extension, and its version in each.
    var connections: (@escaping ([String: String]) -> Void) -> Void = { BrowserBridge.connections(done: $0) }

    private(set) var window: NSWindow?
    private var panes: [Pane: NSStackView] = [:]
    private var page: NSView?
    private lazy var tall = page!.heightAnchor.constraint(equalToConstant: 0)
    /// How tall it can be. Set by the previews, to try a small screen.
    var room: CGFloat?
    private let shortcutButton = NSButton()
    private lazy var resetButton = NSButton(title: "Reset", target: self, action: #selector(resetShortcut))
    private let shortcutNote = SettingsWindow.note(width: 330)
    private let momentKeys = SettingsWindow.keys(), soundKeys = SettingsWindow.keys(), copyKeys = SettingsWindow.keys()
    private let momentSwitch = NSSwitch(), soundSwitch = NSSwitch(), copySwitch = NSSwitch()
    private let folderLabel = SettingsWindow.note()
    private let sortSwitch = NSSwitch(), sortButton = NSPopUpButton(frame: .zero, pullsDown: true)
    private let sortNote = SettingsWindow.note()
    private let qualityPopup = NSPopUpButton()
    private let qualityNote = SettingsWindow.note()
    private let namingPopup = NSPopUpButton()
    private let namingExample = SettingsWindow.note()
    /// Values for namingPopup, in order. save.py knows these names.
    private let namings: [(title: String, value: String)] = [
        ("Date and site", "date"),
        ("Date, account and site", "date-account"),
        ("Account, date and site", "account-date"),
    ]
    private let notifySwitch = NSSwitch()
    private let notifyNote = SettingsWindow.note()
    private lazy var notifyButton = NSButton(title: "Open…", target: self, action: #selector(openNotificationSettings))
    private let loginSwitch = NSSwitch()
    private let countSwitch = NSSwitch()
    private let autoUpdateSwitch = NSSwitch()
    private let detailsSwitch = NSSwitch()
    private let picturesSwitch = NSSwitch()
    private let postsSwitch = NSSwitch()
    private let cookiesPopup = NSPopUpButton()
    private let browsersLabel = SettingsWindow.note(width: 330)
    private lazy var browserButton = NSButton(title: "Set Up…", target: self, action: #selector(setupBrowser))
    /// A browser that runs an old extension.
    private var oldBrowser: String?
    /// Values for cookiesPopup, in order. yt-dlp and gallery-dl know these names.
    /// Only browsers on this Mac, so nobody picks one Grabbit can't read. A choice made earlier stays listed.
    private var cookieChoices: [(title: String, value: String)] = []
    /// Looked for each time Settings opens: a browser can have come since Grabbit started.
    private func findLogins() {
        let all: [(String, String, String)] = [
            ("Aside", "aside", "Aside/Default"), ("Chrome", "chrome", "Google/Chrome/Default"), ("Safari", "safari", ""),
            ("Firefox", "firefox", "Firefox/Profiles"), ("Brave", "brave", "BraveSoftware/Brave-Browser/Default"),
            ("Edge", "edge", "Microsoft Edge/Default"), ("Vivaldi", "vivaldi", "Vivaldi/Default"),
            ("Chromium", "chromium", "Chromium/Default"), ("Opera", "opera", "com.operasoftware.Opera"),
            ("Arc", "arc", "Arc/User Data"), ("Dia", "dia", "Dia/User Data"), ("Comet", "comet", "Comet"),
        ]
        let support = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Application Support")
        /// Chrome and its relatives call the first profile Default and the next ones Profile 1, 2 and so on. Any of them can be deleted.
        func exists(_ folder: URL) -> Bool {
            if FileManager.default.fileExists(atPath: folder.path) { return true }
            guard folder.lastPathComponent == "Default" else { return false }
            let others = try? FileManager.default.contentsOfDirectory(atPath: folder.deletingLastPathComponent().path)
            return others?.contains { $0.hasPrefix("Profile ") } ?? false
        }
        cookieChoices = [("Off", "")] + all.filter { _, value, folder in
            folder.isEmpty || value == Config.shared.cookiesFrom
                || exists(support.appendingPathComponent(folder))
        }.map { ($0.0, $0.1) }
        guard cookiesPopup.itemTitles != cookieChoices.map(\.title) else { return }
        cookiesPopup.removeAllItems()
        cookiesPopup.addItems(withTitles: cookieChoices.map(\.title))
    }
    private let toolsNote = SettingsWindow.note()
    let appUpdateButton = NSButton(title: "Check for Updates", target: nil, action: nil)
    let newsButton = NSButton(title: "What’s New", target: nil, action: nil)
    private let updateButton = NSButton(title: "Update", target: nil, action: nil)
    private var recording = false
    private var monitor: Any?

    func show() {
        if window == nil { build() }
        refresh()
        NSApp.activate(ignoringOtherApps: true)
        window?.makeKeyAndOrderFront(nil)
        checkTools()
    }

    // MARK: Layout

    private static let width: CGFloat = 520

    func build() {
        let window = QuietWindow(contentRect: NSRect(x: 0, y: 0, width: SettingsWindow.width, height: 10),
                                 styleMask: [.titled, .closable], backing: .buffered, defer: false)
        window.title = "Grabbit Settings"
        window.isReleasedWhenClosed = false
        window.delegate = self

        shortcutButton.bezelStyle = .rounded
        shortcutButton.target = self
        shortcutButton.action = #selector(recordShortcut)
        shortcutButton.widthAnchor.constraint(greaterThanOrEqualToConstant: 92).isActive = true
        shortcutButton.toolTip = "Click, then press the keys you want"
        let choose = NSButton(title: "Choose…", target: self, action: #selector(chooseFolder))
        folderLabel.lineBreakMode = .byTruncatingMiddle

        sortSwitch.target = self
        sortSwitch.action = #selector(sortChanged)
        sortButton.addItem(withTitle: "Folders")

        namingPopup.addItems(withTitles: namings.map(\.title))
        namingPopup.target = self
        namingPopup.action = #selector(namingChanged)
        namingExample.lineBreakMode = .byTruncatingMiddle
        qualityPopup.addItems(withTitles: ["Compatible (up to 1080p)", "Best available"])
        qualityPopup.target = self
        qualityPopup.action = #selector(qualityChanged)

        findLogins()
        cookiesPopup.target = self
        cookiesPopup.action = #selector(cookiesChanged)

        notifySwitch.target = self
        notifySwitch.action = #selector(notifyChanged)
        loginSwitch.target = self
        loginSwitch.action = #selector(loginChanged)
        countSwitch.target = self
        countSwitch.action = #selector(countChanged)
        autoUpdateSwitch.target = self
        autoUpdateSwitch.action = #selector(autoUpdateChanged)
        detailsSwitch.target = self
        detailsSwitch.action = #selector(detailsChanged)
        picturesSwitch.target = self
        picturesSwitch.action = #selector(picturesChanged)
        for control in [momentSwitch, soundSwitch, copySwitch] {
            control.target = self
            control.action = #selector(othersChanged)
            control.toolTip = "Turn it off if another app needs the keys"
        }
        postsSwitch.target = self
        postsSwitch.action = #selector(postsChanged)
        for control in [momentSwitch, soundSwitch, copySwitch, sortSwitch, notifySwitch, loginSwitch, countSwitch, autoUpdateSwitch, detailsSwitch, picturesSwitch, postsSwitch] { control.controlSize = .small }

        updateButton.target = self
        updateButton.action = #selector(updateTools)
        updateButton.setAccessibilityLabel("Update download tools")
        let version = SettingsWindow.note()
        version.stringValue = "Version " + UpdateFiles.current
        newsButton.target = self
        newsButton.action = #selector(showNews)
        newsButton.isHidden = News.since(nil).isEmpty

        let groups: [Pane: [NSView]] = [
            .files: [
                group([
                    row("Save to", folderLabel, [choose]),
                    row("Sort into folders", sortNote, [sortButton, sortSwitch]),
                    row("File names", namingExample, [namingPopup]),
                ]),
                group([
                    row("Video quality", qualityNote, [qualityPopup]),
                    row("Save every picture in a post", SettingsWindow.note("Off: only the one you point at.", width: 330), [postsSwitch]),
                    row("Save WebP as JPEG or PNG", SettingsWindow.note("Many programs can’t open WebP.", width: 330), [picturesSwitch]),
                    row("Save caption and credit in the file", SettingsWindow.note("With a link to where it’s from.", width: 330), [detailsSwitch]),
                ]),
            ],
            .shortcuts: [
                group([
                    row("Save what you point at", shortcutNote, [resetButton, shortcutButton]),
                ]),
                group([
                    row("Save the picture a video shows", nil, [momentKeys, momentSwitch]),
                    row("Save only the sound of a video", nil, [soundKeys, soundSwitch]),
                    row("Copy all you just grabbed", SettingsWindow.note("Everything since your last ten-minute break. Paste it with ⌘V.", width: 330), [copyKeys, copySwitch]),
                ]),
            ],
            .browser: [
                group([
                    row("Browser", browsersLabel, [browserButton]),
                    row("Use login", SettingsWindow.note(
                        "For posts that ask you to sign in. Uses that browser’s cookies. Your Mac may ask for Keychain access.", width: 330), [cookiesPopup]),
                ]),
            ],
            .general: [
                group([
                    row("Start Grabbit when I log in", nil, [loginSwitch]),
                    row("Notify me when a grab finishes or fails", notifyNote, [notifyButton, notifySwitch]),
                    row("Count this Mac", SettingsWindow.note(
                        "Once a week, to see how many use Grabbit. Sends no name, no ID and nothing about what you grab.", width: 330), [countSwitch]),
                ]),
                group([
                    row("Grabbit", version, [newsButton, appUpdateButton]),
                    row("Update Grabbit automatically", SettingsWindow.note("While you’re away from your Mac.", width: 330), [autoUpdateSwitch]),
                    row("Download tools", toolsNote, [updateButton]),
                ]),
            ],
        ]
        for (pane, groups) in groups {
            let stack = NSStackView(.vertical, spacing: 12, alignment: .leading, groups)
            stack.edgeInsets = NSEdgeInsets(top: 16, left: 20, bottom: 20, right: 20)
            stack.widthAnchor.constraint(equalToConstant: SettingsWindow.width).isActive = true
            stack.isHidden = pane != self.pane
            panes[pane] = stack
        }
        choose.setAccessibilityLabel("Choose the folder to save to")
        resetButton.setAccessibilityLabel("Reset the shortcut")
        notifyButton.setAccessibilityLabel("Open notification settings")
        momentSwitch.setAccessibilityLabel("Shortcut for the picture a video shows")
        soundSwitch.setAccessibilityLabel("Shortcut for the sound of a video")
        copySwitch.setAccessibilityLabel("Shortcut that copies what you just grabbed")
        sortSwitch.setAccessibilityLabel("Sort into folders")
        sortButton.setAccessibilityLabel("Folders for each kind")
        notifySwitch.setAccessibilityLabel("Notify me when a grab finishes or fails")
        loginSwitch.setAccessibilityLabel("Start Grabbit when I log in")
        countSwitch.setAccessibilityLabel("Count this Mac")
        autoUpdateSwitch.setAccessibilityLabel("Update Grabbit automatically")
        detailsSwitch.setAccessibilityLabel("Save caption and credit in the file")
        picturesSwitch.setAccessibilityLabel("Save WebP as JPEG or PNG")
        postsSwitch.setAccessibilityLabel("Save every picture in a post")
        namingPopup.setAccessibilityLabel("File names")
        qualityPopup.setAccessibilityLabel("Video quality")
        cookiesPopup.setAccessibilityLabel("Use login")

        // On a small screen the window is only as tall as there's room for, and the rest scrolls.
        let page = PageView(), scroll = NSScrollView()
        page.translatesAutoresizingMaskIntoConstraints = false
        scroll.drawsBackground = false
        scroll.scrollerStyle = .overlay  // Always beside the switches otherwise, for those who use a mouse.
        scroll.documentView = page
        for view in Pane.allCases.compactMap({ panes[$0] }) {
            view.translatesAutoresizingMaskIntoConstraints = false
            page.addSubview(view)
            NSLayoutConstraint.activate([view.topAnchor.constraint(equalTo: page.topAnchor), view.leadingAnchor.constraint(equalTo: page.leadingAnchor)])
        }
        page.widthAnchor.constraint(equalToConstant: SettingsWindow.width).isActive = true
        self.page = page
        tall.isActive = true
        let toolbar = NSToolbar(identifier: "settings")
        toolbar.delegate = self
        toolbar.displayMode = .iconAndLabel
        toolbar.allowsUserCustomization = false
        if #available(macOS 15, *) { toolbar.allowsDisplayModeCustomization = false }  // A right-click could take the names away.
        toolbar.selectedItemIdentifier = pane.item
        window.toolbar = toolbar
        window.toolbarStyle = .preference
        window.contentView = scroll
        self.window = window
        fit()
        window.center()
    }

    /// The keys for one of the other shortcuts, beside its switch.
    private static func keys() -> NSTextField {
        let keys = NSTextField.label("", .systemFont(ofSize: 13))
        keys.textColor = .secondaryLabelColor
        return keys
    }

    private static func note(_ text: String = "", width: CGFloat = 250) -> NSTextField {
        let note = NSTextField.wrapping(text, .systemFont(ofSize: 11), .secondaryLabelColor, width: width)
        note.setContentCompressionResistancePriority(.init(200), for: .horizontal)
        return note
    }

    /// A setting: its name, one quiet line about it, and the control to the right.
    private func row(_ title: String, _ note: NSTextField?, _ controls: [NSView]) -> NSView {
        row(NSTextField.label(title, .systemFont(ofSize: 13)), note, controls)
    }

    private func row(_ name: NSTextField, _ note: NSTextField?, _ controls: [NSView]) -> NSView {
        let text = NSStackView(.vertical, spacing: 2, alignment: .leading, [name] + [note].compactMap { $0 })
        text.setHuggingPriority(.init(1), for: .horizontal)
        let control = NSStackView(.horizontal, spacing: 8, alignment: .centerY, controls)
        control.setHuggingPriority(.required, for: .horizontal)
        control.setContentCompressionResistancePriority(.required, for: .horizontal)
        for view in controls { view.setContentCompressionResistancePriority(.required, for: .horizontal) }
        let line = NSStackView(.horizontal, spacing: 14, alignment: .centerY, [text, control])
        line.edgeInsets = NSEdgeInsets(top: 9, left: 14, bottom: 9, right: 12)
        text.heightAnchor.constraint(lessThanOrEqualTo: line.heightAnchor, constant: -15).isActive = true
        line.heightAnchor.constraint(greaterThanOrEqualToConstant: 36).isActive = true
        return line
    }

    /// Settings that belong together, on one panel.
    private func group(_ rows: [NSView]) -> NSView {
        let plate = PlateView(cornerRadius: 12)
        let stack = NSStackView(.vertical, spacing: 0, alignment: .leading, [])
        for (index, row) in rows.enumerated() {
            if index > 0 {
                let line = NSBox()
                line.boxType = .separator
                stack.addArrangedSubview(line)
                line.widthAnchor.constraint(equalTo: stack.widthAnchor, constant: -28).isActive = true
                line.centerXAnchor.constraint(equalTo: stack.centerXAnchor).isActive = true
            }
            stack.addArrangedSubview(row)
            row.widthAnchor.constraint(equalTo: stack.widthAnchor).isActive = true
        }
        stack.translatesAutoresizingMaskIntoConstraints = false
        plate.addSubview(stack)
        NSLayoutConstraint.activate([
            plate.widthAnchor.constraint(equalToConstant: SettingsWindow.width - 40),
            stack.leadingAnchor.constraint(equalTo: plate.leadingAnchor),
            stack.trailingAnchor.constraint(equalTo: plate.trailingAnchor),
            stack.topAnchor.constraint(equalTo: plate.topAnchor),
            stack.bottomAnchor.constraint(equalTo: plate.bottomAnchor),
        ])
        return plate
    }

    /// A note can take another line, so the window follows, as far as the screen goes. Its top stays where it is.
    private func fit(animate: Bool = false) {
        guard let window, let groups = panes[pane], let content = window.contentView else { return }
        groups.layoutSubtreeIfNeeded()
        tall.constant = groups.fittingSize.height
        let screen = window.screen ?? NSScreen.main, bars = window.frame.height - window.contentLayoutRect.height
        let most = room ?? screen.map { $0.visibleFrame.height - bars } ?? .infinity, height = min(tall.constant, most)
        // Only then: it would blink beside the settings each time the window grows.
        (content as? NSScrollView)?.hasVerticalScroller = tall.constant > height
        guard abs(height - window.contentLayoutRect.height) > 0.5 || content.frame.width != SettingsWindow.width else { return }
        var frame = window.frame
        frame.size = NSSize(width: SettingsWindow.width, height: height + bars)
        frame.origin.y = window.frame.maxY - frame.height
        // A taller one can reach below the screen.
        if let least = screen?.visibleFrame.minY, frame.minY < least, room == nil { frame.origin.y = least }
        window.setFrame(frame, display: true, animate: animate && window.isVisible && !Motion.reduced)
    }

    // MARK: Buttons along the top

    func toolbarAllowedItemIdentifiers(_ toolbar: NSToolbar) -> [NSToolbarItem.Identifier] { Pane.allCases.map(\.item) }
    func toolbarDefaultItemIdentifiers(_ toolbar: NSToolbar) -> [NSToolbarItem.Identifier] { Pane.allCases.map(\.item) }
    func toolbarSelectableItemIdentifiers(_ toolbar: NSToolbar) -> [NSToolbarItem.Identifier] { Pane.allCases.map(\.item) }

    func toolbar(_ toolbar: NSToolbar, itemForItemIdentifier id: NSToolbarItem.Identifier, willBeInsertedIntoToolbar: Bool) -> NSToolbarItem? {
        guard let pane = Pane(rawValue: id.rawValue) else { return nil }
        let item = NSToolbarItem(itemIdentifier: id)
        item.label = pane.rawValue
        item.target = self
        item.action = #selector(pick)
        draw(item, pane)
        return item
    }

    /// With "!" when there is something to put right there.
    private func draw(_ item: NSToolbarItem, _ pane: Pane) {
        let off = wrong.contains(pane)
        item.image = NSImage(systemSymbolName: off ? "exclamationmark.circle" : pane.symbol, accessibilityDescription: off ? "Needs attention" : nil)
        item.toolTip = off ? "Something here needs attention" : nil
    }

    private func showWrong() {
        for item in window?.toolbar?.items ?? [] { if let pane = Pane(rawValue: item.itemIdentifier.rawValue) { draw(item, pane) } }
    }

    @objc private func pick(_ item: NSToolbarItem) { Pane(rawValue: item.itemIdentifier.rawValue).map(open) }

    func open(_ pane: Pane) {
        guard window != nil, pane != self.pane else { return }
        if recording { refresh() }  // Nobody sees that it waits for keys any more.
        self.pane = pane
        window?.toolbar?.selectedItemIdentifier = pane.item
        window?.makeFirstResponder(nil)
        for (one, view) in panes { view.isHidden = one != pane }
        page?.scroll(.zero)
        fit(animate: true)
    }

    // MARK: State

    /// Shows the current settings, and asks which browsers have the extension connected.
    func refresh() {
        let config = Config.shared
        stopRecording()
        shortcutButton.title = config.shortcut.display
        shortcutNote.stringValue = "Click the keys to change them. The three below follow."
        // The first two have a key more, and there is none left when all four are in use.
        for (label, control, keys, on) in [
            (momentKeys, momentSwitch, config.shortcut.withOneMore, config.momentShortcut), (soundKeys, soundSwitch, config.shortcut.forSound, config.soundShortcut),
            (copyKeys, copySwitch, config.shortcut.forCopy, config.copyShortcut),
        ] {
            label.stringValue = keys?.display ?? "No keys left"
            control.state = on && keys != nil ? .on : .off
            control.isEnabled = keys != nil
        }
        resetButton.isHidden = config.shortcut == .standard
        folderLabel.stringValue = (config.saveFolder.path as NSString).abbreviatingWithTildeInPath
        showSorting()
        qualityPopup.selectItem(at: config.quality == "best" ? 1 : 0)
        namingPopup.selectItem(at: namings.firstIndex { $0.value == config.naming } ?? 0)
        showNamingExample()
        showQualityNote()
        notifySwitch.state = config.notifications ? .on : .off
        findLogins()
        cookiesPopup.selectItem(at: cookieChoices.firstIndex { $0.value == config.cookiesFrom } ?? 0)
        browsersLabel.stringValue = "Checking…"
        showBrowsers()
        showNotifyNote()
        loginSwitch.state = LoginItem.isOn ? .on : .off
        countSwitch.state = config.counted ? .on : .off
        autoUpdateSwitch.state = config.autoUpdate ? .on : .off
        detailsSwitch.state = config.details ? .on : .off
        picturesSwitch.state = config.commonPictures ? .on : .off
        postsSwitch.state = config.wholePosts ? .on : .off
        fit()
    }

    private func showBrowsers() {
        connections { [weak self] found in
            let old = BrowserBridge.outdated(found, UpdateFiles.current)
            self?.browsersLabel.stringValue = found.isEmpty ? "Not connected. " + (self?.cookieChoices.contains { $0.value == "aside" } == true ? "Aside and Safari need" : "Safari needs") + " no extension."
                : old.isEmpty ? "Connected in " + found.keys.sorted().listed
                : Notifier.reloadAdvice(old)
            self?.oldBrowser = old.first
            self?.mark(.browser, !old.isEmpty)
            self?.browserButton.title = old.isEmpty ? "Set Up…" : "Open Page"
            self?.browserButton.setAccessibilityLabel(old.isEmpty ? "Set up a browser" : "Open the page with the browser’s extensions")
            self?.fit()
        }
    }

    /// Back from System Settings, maybe with notifications turned on, from Set Up, with a browser connected, or from Finder, with
    /// the drive back in.
    func windowDidBecomeKey(_ notification: Notification) {
        showSorting()
        showNotifyNote()
        showBrowsers()
    }

    private func showNotifyNote() {
        notificationsBlocked { [weak self] blocked in
            guard let self else { return }
            let on = Config.shared.notifications, show = blocked && on
            self.notifyNote.stringValue = show ? "Not allowed for Grabbit in System Settings." : ""
            self.notifyNote.isHidden = self.notifyNote.stringValue.isEmpty
            self.notifyButton.isHidden = !show
            self.blocked = show
            self.fit()
        }
    }

    private func mark(_ pane: Pane, _ off: Bool) { if off { wrong.insert(pane) } else { wrong.remove(pane) } }
    /// Notifications that macOS holds back, and download tools that don't run.
    private var blocked = false { didSet { mark(.general, blocked || broken) } }
    private var broken = false { didSet { mark(.general, blocked || broken) } }

    @objc private func openNotificationSettings() {
        let page = "x-apple.systempreferences:com.apple.Notifications-Settings.extension?id=no.wiltrus.grabbit"
        if let url = URL(string: page) { NSWorkspace.shared.open(url) }
    }

    func windowWillClose(_ notification: Notification) {
        stopRecording()
    }

    // MARK: Actions

    @objc private func recordShortcut() {
        if recording { refresh(); return }
        recording = true
        shortcutButton.title = "Press Keys…"
        shortcutButton.setAccessibilityLabel("Press the new keys")
        shortcutNote.stringValue = "Hold ⌃, ⌥ or ⌘ and press a key. Escape cancels."
        monitor = NSEvent.addLocalMonitorForEvents(matching: .keyDown) { [weak self] event in
            // Also hears what is pressed in Grabbit's other windows.
            guard let self, self.recording, event.window === self.window else { return event }
            if event.keyCode == UInt16(kVK_Escape) { self.refresh(); return nil }
            if let shortcut = Self.shortcut(from: event) {
                self.apply(shortcut)
            } else {
                self.shortcutNote.stringValue = "Use ⌃, ⌥ or ⌘ together with a key."
                self.announce(self.shortcutNote.stringValue)
                NSSound.beep()
            }
            return nil
        }
    }

    func apply(_ shortcut: Shortcut) {
        stopRecording()
        if let error = tryShortcut(shortcut) {
            refresh()
            shortcutNote.stringValue = error
            shortcutNote.textColor = .systemRed
            announce(error)
            fit()
            return
        }
        Config.shared.shortcut = shortcut
        Config.shared.save()
        refresh()
        onChange()
    }

    /// Lets go of the keys right away, or takes them back.
    @objc private func othersChanged(_ control: NSSwitch) {
        if control === momentSwitch { Config.shared.momentShortcut = control.state == .on }
        else if control === soundSwitch { Config.shared.soundShortcut = control.state == .on }
        else { Config.shared.copyShortcut = control.state == .on }
        Config.shared.save()
        onChange()
    }

    @objc private func resetShortcut() { apply(.standard) }

    /// True when one of Grabbit's shortcuts was pressed as the new keys. macOS gives it to Grabbit as the
    /// shortcut, so the window never sees the keys.
    func keptShortcut(_ pressed: Shortcut?) -> Bool {
        guard recording, window?.isKeyWindow == true else { return false }
        if let pressed, pressed != Config.shared.shortcut { apply(pressed) } else { refresh() }
        return true
    }

    private func stopRecording() {
        recording = false
        if let monitor { NSEvent.removeMonitor(monitor) }
        monitor = nil
        shortcutNote.textColor = .secondaryLabelColor
        shortcutButton.title = Config.shared.shortcut.display
        shortcutButton.setAccessibilityLabel("Shortcut: " + Onboarding.spoken(Config.shared.shortcut))
    }

    @objc private func chooseFolder() {
        guard let window else { return }
        let panel = NSOpenPanel.forSaveFolder()
        panel.beginSheetModal(for: window) { [weak self] result in
            guard result == .OK, let url = panel.url else { return }
            Config.shared.folder = url
            Config.shared.save()
            self?.refresh()
            self?.onChange()
        }
    }

    private func showSorting() {
        let config = Config.shared
        sortSwitch.state = config.sort ? .on : .off
        sortButton.isHidden = !config.sort
        Menus.fillSort(sortButton.menu!, config: config, target: self, keep: #selector(sortInSaveFolder), choose: #selector(chooseSortFolder))
        // On a drive that was taken out, most likely, or one that can only be read.
        // Not lazy: that asks twice, and a slow drive doesn't have to answer the same, or in time.
        let wrong = config.sort ? Config.kinds.compactMap { kind -> String? in
            guard let own = config.sortFolders[kind.name] else { return nil }
            let state = config.state(of: own), instead = "\(own.lastPathComponent). \(kind.folder) go to \(config.saveFolder.lastPathComponent) until "
            return state == .gone ? "Can’t find \(instead)it’s back." : state == .locked ? "Can’t save in \(instead)that’s allowed." : nil
        }.first : nil
        sortNote.stringValue = wrong ?? "Pictures, videos, sounds and graphics."
        sortNote.toolTip = "Graphics are SVG, AI, EPS and PDF files. Only what you grab from now on is sorted."
        mark(.files, wrong != nil)
    }

    @objc private func sortChanged() {
        Config.shared.sort = sortSwitch.state == .on
        Config.shared.save()
        showSorting()
        fit()
    }

    @objc private func sortInSaveFolder(_ item: NSMenuItem) {
        guard let kind = item.representedObject as? String else { return }
        Config.shared.sortFolders[kind] = nil
        Config.shared.save()
        showSorting()
        fit()
    }

    @objc private func chooseSortFolder(_ item: NSMenuItem) {
        guard let window, let kind = Config.kinds.first(where: { $0.name == item.representedObject as? String }) else { return }
        let panel = NSOpenPanel.forSaveFolder()
        panel.message = "Where should Grabbit save \(kind.folder.lowercased())?"
        panel.directoryURL = Config.shared.sortFolders[kind.name] ?? Config.shared.saveFolder
        panel.beginSheetModal(for: window) { [weak self] result in
            guard result == .OK, let url = panel.url else { return }
            Config.shared.sortFolders[kind.name] = url
            Config.shared.save()
            self?.showSorting()
            self?.fit()
        }
    }

    @objc private func namingChanged() {
        Config.shared.naming = namings[max(0, namingPopup.indexOfSelectedItem)].value
        Config.shared.save()
        showNamingExample()
    }

    /// "2026-12-21_@natgeo_Instagram_C0ffee_01.jpg"
    private func showNamingExample() {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")  // As the file gets it, also where this is the year 2569.
        formatter.dateFormat = "yyyy-MM-dd"
        let date = formatter.string(from: Date())
        switch Config.shared.naming {
        case "date-account": namingExample.stringValue = "\(date)_@natgeo_Instagram_C0ffee_01.jpg"
        case "account-date": namingExample.stringValue = "@natgeo_\(date)_Instagram_C0ffee_01.jpg"
        default: namingExample.stringValue = "\(date)_Instagram_C0ffee_01.jpg"
        }
        namingExample.toolTip = Config.shared.naming == "date" ? nil : "Without the account when the site doesn’t name it."
        fit()
    }

    private func showQualityNote() {
        qualityNote.stringValue = Config.shared.quality == "best"
            ? "Up to 4K, but may need another player." : "Opens in QuickTime and Premiere."
        fit()
    }

    /// Shows changes made elsewhere, like a folder picked in the menu bar.
    func reload() {
        if window?.isVisible == true { refresh() }
    }

    @objc private func qualityChanged() {
        Config.shared.quality = qualityPopup.indexOfSelectedItem == 1 ? "best" : "compatible"
        Config.shared.save()
        showQualityNote()
    }

    @objc private func detailsChanged() {
        Config.shared.details = detailsSwitch.state == .on
        Config.shared.save()
    }

    @objc private func picturesChanged() {
        Config.shared.commonPictures = picturesSwitch.state == .on
        Config.shared.save()
    }

    @objc private func postsChanged() {
        Config.shared.wholePosts = postsSwitch.state == .on
        Config.shared.save()
    }

    @objc private func cookiesChanged() {
        Config.shared.cookiesFrom = cookieChoices[max(0, cookiesPopup.indexOfSelectedItem)].value
        Config.shared.save()
    }

    @objc private func setupBrowser() {
        if let oldBrowser { BrowserBridge.openExtensionsPage(oldBrowser) } else { Onboarding.shared.setUp() }
    }

    @objc private func notifyChanged() {
        Config.shared.notifications = notifySwitch.state == .on
        Config.shared.save()
        showNotifyNote()
    }

    @objc private func countChanged() {
        Config.shared.counted = countSwitch.state == .on
        Config.shared.save()
    }

    @objc private func autoUpdateChanged() {
        Config.shared.autoUpdate = autoUpdateSwitch.state == .on
        Config.shared.save()
    }

    @objc private func loginChanged() {
        do {
            try LoginItem.set(loginSwitch.state == .on)
        } catch {
            loginSwitch.state = LoginItem.isOn ? .on : .off
            Self.showLoginHelp()
        }
    }

    static func showLoginHelp() {
        let alert = NSAlert()
        alert.messageText = "Couldn’t change “Start Grabbit when I log in”"
        alert.informativeText = "Open Grabbit from Applications, then check System Settings → General → Login Items."
        alert.runModal()
    }

    @objc private func showNews() { NewsWindow.shared.show(News.since(nil), asked: true) }

    @objc private func updateTools() {
        updateButton.isEnabled = false
        updateButton.title = "Updating…"
        onUpdateTools { [weak self] in
            self?.updateButton.isEnabled = true
            self?.updateButton.title = "Update"
            self?.checkTools()
        }
    }

    private var toolChecks = 0
    @objc func checkTools() {
        toolChecks += 1
        let this = toolChecks  // An answer from before the tools were updated can come after the new one.
        toolsNote.stringValue = "Checking…"
        toolsNote.textColor = .secondaryLabelColor
        runDoctor { [weak self] checks in
            guard let self, this == self.toolChecks else { return }
            let ready = !checks.isEmpty && checks.allSatisfy { $0["ok"] as? Bool == true }
            self.toolsNote.stringValue = ready ? "Ready to save pictures and videos." : Runtime.reinstall
            self.toolsNote.textColor = ready ? .secondaryLabelColor : .systemRed
            self.broken = !ready
            self.fit()
        }
    }

    // MARK: Recording keys

    static func shortcut(from event: NSEvent) -> Shortcut? {
        var modifiers: UInt32 = 0
        let flags = event.modifierFlags
        if flags.contains(.control) { modifiers |= UInt32(controlKey) }
        if flags.contains(.option) { modifiers |= UInt32(optionKey) }
        if flags.contains(.command) { modifiers |= UInt32(cmdKey) }
        if flags.contains(.shift) { modifiers |= UInt32(shiftKey) }
        // Shift alone, or no modifier, would take over normal typing.
        guard modifiers & UInt32(controlKey | optionKey | cmdKey) != 0 else { return nil }
        let names: [Int: String] = [
            kVK_Space: "Space", kVK_Return: "↩", kVK_Tab: "⇥", kVK_Delete: "⌫",
            kVK_LeftArrow: "←", kVK_RightArrow: "→", kVK_UpArrow: "↑", kVK_DownArrow: "↓",
            kVK_F1: "F1", kVK_F2: "F2", kVK_F3: "F3", kVK_F4: "F4", kVK_F5: "F5", kVK_F6: "F6",
            kVK_F7: "F7", kVK_F8: "F8", kVK_F9: "F9", kVK_F10: "F10", kVK_F11: "F11", kVK_F12: "F12",
            kVK_F13: "F13", kVK_F14: "F14", kVK_F15: "F15", kVK_F16: "F16", kVK_F17: "F17", kVK_F18: "F18",
            kVK_F19: "F19", kVK_F20: "F20",
        ]
        let label = names[Int(event.keyCode)] ?? Shortcut.name(of: Int(event.keyCode)) ?? ""
        guard !label.isEmpty else { return nil }
        return Shortcut(keyCode: UInt32(event.keyCode), modifiers: modifiers, label: label)
    }
}

/// Begins at the top, where a view in a scroll view otherwise begins at the bottom.
private final class PageView: NSView {
    override var isFlipped: Bool { true }
}
