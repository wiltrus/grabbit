import AVFoundation
import AppKit

/// Something new that is worth a look. It's told about once, after the update that brought it.
struct News {
    /// The version that brought it.
    let version: String
    let title: String, text: String
    /// Its name in assets/news. Made by scripts/news.sh.
    let film: String
    /// The second of the film that says the most, for those who don't want things to move.
    let still: Double

    /// The newest first. Only what someone would want to try. An update without any of it gets a notification.
    static var all: [News] { [
        News(version: "1.0.0", title: "Paste the whole haul",
             text: copy + "\nPaste, and they all land where you want them.", film: "copy", still: 4.84),
        News(version: "1.0.0", title: "Pick from the shelf",
             text: "Choose “Save All Pictures” in the menu,\nand take only the ones you want.", film: "shelf", still: 2.75),
        News(version: "1.0.0", title: "A place for everything",
             text: "Turn on “Sort into folders” in Settings → Files.\nPictures, videos, sounds and graphics get one each.", film: "folders", still: 1.74),
        News(version: "0.10.0", title: "All in one trip",
             text: "The pictures of a post come at the same time now,\nand most videos are ready a good deal sooner.", film: "trip", still: 1.38),
        News(version: "0.10.0", title: "Only the sound",
             text: sound + "\nYou get the sound, and the picture stays behind.", film: "sound", still: 3),
        News(version: "0.10.0", title: "Just the one you want",
             text: "Turn off “Save every picture in a post” in\nSettings → Files, and only the one you point at comes.", film: "one", still: 2.65),
        News(version: "0.9.0", title: "The credit comes along",
             text: "The photographer, the caption and a link to the page\nare saved inside the file, when the page has them.", film: "credit", still: 3.6),
        News(version: "0.9.0", title: "No more WebP",
             text: "Pictures are saved as JPEG or PNG,\nso they open in every program.", film: "webp", still: 3.6),
        News(version: "0.8.0", title: "Pull the rabbit down",
             text: "Drag it from the menu bar onto a picture or a video,\nlet go, and it runs off with the loot.", film: "pull", still: 3.1),
    ] }

    /// The keys follow the shortcut someone chose, and can be turned off.
    private static var copy: String {
        let config = Config.shared
        guard config.copyShortcut, let keys = config.shortcut.forCopy else { return "Turn on the shortcut that copies all you just grabbed." }
        return "Grabbed a few in a row? Press \(keys.display) to copy them."
    }
    private static var sound: String {
        let config = Config.shared
        guard config.soundShortcut, let keys = config.shortcut.forSound else { return "Open a video and choose Save Sound in the menu." }
        return "Point at a video and press \(keys.display)."
    }

    /// What came after the old version, up to this one. More than three is a lecture.
    static func since(_ old: String?, now: String = UpdateFiles.current, of all: [News] = News.all) -> [News] {
        func newer(_ a: String, than b: String) -> Bool { a.compare(b, options: .numeric) == .orderedDescending }
        return Array(all.filter { news in !newer(news.version, than: now) && old.map { newer(news.version, than: $0) } ?? true }.prefix(3))
    }
}

/// The window after an update: a short film of each new thing, one sentence and a button.
final class NewsWindow: NSObject, NSWindowDelegate {
    static let shared = NewsWindow()

    private(set) var window: NSWindow?
    private(set) var news: [News] = []
    private(set) var index = 0
    /// Where the films are. Set by the previews, which have no app bundle.
    var films = Bundle.main.resourceURL?.appendingPathComponent("news")
    /// The previews can't draw a film.
    var still = Motion.reduced

    private static let width: CGFloat = 480, textWidth: CGFloat = 372
    private let stage = NSView(), content = NSView()
    private var film: FilmView?, page: NSView?
    private var back: NSButton!, next: InkButton!, dots: StepDots!

    /// asked: someone wants to see it. After an update nobody has, so it doesn't take the keyboard from another app.
    @discardableResult
    func show(_ news: [News], asked: Bool = false) -> Bool {
        guard !news.isEmpty else { return false }
        if window == nil { prepare(news) }
        if asked { NSApp.activate(ignoringOtherApps: true) }
        window?.orderFrontRegardless()
        if NSApp.isActive || asked { window?.makeKey() }
        return true
    }

    /// Builds the window without showing it.
    func prepare(_ news: [News]) {
        (self.news, index) = (news, 0)
        build()
        render()
    }

    private func build() {
        let window = QuietWindow(contentRect: NSRect(x: 0, y: 0, width: NewsWindow.width, height: 472),
                                 styleMask: [.titled, .closable, .fullSizeContentView], backing: .buffered, defer: false)
        window.title = "What’s New in Grabbit"
        window.titleVisibility = .hidden
        window.titlebarAppearsTransparent = true
        window.isMovableByWindowBackground = true
        window.isReleasedWhenClosed = false
        window.delegate = self
        window.goBack = { [weak self] in self?.goBack() }
        // The film goes all the way up. The button at the bottom and Escape close it.
        for button in [NSWindow.ButtonType.closeButton, .miniaturizeButton, .zoomButton] { window.standardWindowButton(button)?.isHidden = true }

        // The same edge as in the welcome window.
        let edge = NSBox()
        edge.boxType = .custom
        edge.borderWidth = 0
        edge.fillColor = .black
        back = NSButton(title: "Back", target: self, action: #selector(goBack))
        back.isBordered = false
        back.font = .systemFont(ofSize: 13)
        back.contentTintColor = .secondaryLabelColor
        next = InkButton(title: "Got It", target: self, action: #selector(goNext))
        next.keyEquivalent = "\r"
        dots = StepDots(count: news.count)
        dots.isHidden = news.count == 1

        let root = NSView()
        for view in [stage, edge, content, dots!, back!, next!] as [NSView] {
            view.translatesAutoresizingMaskIntoConstraints = false
            root.addSubview(view)
        }
        NSLayoutConstraint.activate([
            root.widthAnchor.constraint(equalToConstant: NewsWindow.width),
            root.heightAnchor.constraint(equalToConstant: 472),
            stage.topAnchor.constraint(equalTo: root.topAnchor),
            stage.leadingAnchor.constraint(equalTo: root.leadingAnchor),
            stage.trailingAnchor.constraint(equalTo: root.trailingAnchor),
            stage.heightAnchor.constraint(equalToConstant: NewsWindow.width * 9 / 16),
            edge.topAnchor.constraint(equalTo: stage.bottomAnchor),
            edge.leadingAnchor.constraint(equalTo: root.leadingAnchor),
            edge.trailingAnchor.constraint(equalTo: root.trailingAnchor),
            edge.heightAnchor.constraint(equalToConstant: 4),
            content.topAnchor.constraint(equalTo: edge.bottomAnchor),
            content.leadingAnchor.constraint(equalTo: root.leadingAnchor),
            content.trailingAnchor.constraint(equalTo: root.trailingAnchor),
            content.bottomAnchor.constraint(equalTo: next.topAnchor, constant: -8),
            next.trailingAnchor.constraint(equalTo: root.trailingAnchor, constant: -24),
            next.bottomAnchor.constraint(equalTo: root.bottomAnchor, constant: -22),
            back.trailingAnchor.constraint(equalTo: next.leadingAnchor, constant: -18),
            back.centerYAnchor.constraint(equalTo: next.centerYAnchor),
            dots.leadingAnchor.constraint(equalTo: root.leadingAnchor, constant: 26),
            dots.centerYAnchor.constraint(equalTo: next.centerYAnchor),
        ])
        window.contentView = root
        window.center()
        self.window = window
    }

    private func render(forward: Bool? = nil) {
        let now = news[index]
        film?.stop()
        film?.removeFromSuperview()
        let film = FilmView(films?.appendingPathComponent(now.film + ".mp4"), still: still ? now.still : nil)
        film.setAccessibilityElement(true)
        film.setAccessibilityRole(.image)
        film.setAccessibilityLabel(now.title)
        film.frame = stage.bounds
        film.autoresizingMask = [.width, .height]
        stage.addSubview(film)
        self.film = film
        playIfSeen()

        page?.removeFromSuperview()
        let version = NSTextField.label("New in " + now.version, .systemFont(ofSize: 12, weight: .semibold), .secondaryLabelColor)
        let heading = NSTextField.label(now.title, Look.rounded(26))
        let body = NSTextField.wrapping(now.text, .systemFont(ofSize: 14), .secondaryLabelColor, width: NewsWindow.textWidth)
        body.alignment = .center
        let page = NSStackView(.vertical, spacing: 8, alignment: .centerX, [version, heading, body])
        page.setCustomSpacing(3, after: version)
        page.translatesAutoresizingMaskIntoConstraints = false
        content.addSubview(page)
        NSLayoutConstraint.activate([
            body.widthAnchor.constraint(lessThanOrEqualToConstant: NewsWindow.textWidth),
            page.centerXAnchor.constraint(equalTo: content.centerXAnchor),
            page.topAnchor.constraint(equalTo: content.topAnchor, constant: 20),
        ])
        self.page = page
        back.isHidden = index == 0
        next.title = index == news.count - 1 ? "Got It" : "Next"
        dots.current = index
        if let forward {
            Motion.enter(page, dx: forward ? 28 : -28)
            NSAccessibility.post(element: window as Any, notification: .layoutChanged)
        }
        window?.makeFirstResponder(nil)
    }

    @objc func goNext() {
        guard index < news.count - 1 else { window?.performClose(nil); return }
        index += 1
        render(forward: true)
    }

    @objc func goBack() {
        guard index > 0 else { return }
        index -= 1
        render(forward: false)
    }

    /// It can lie behind other windows for days, and come while the screen is locked.
    func windowDidChangeOcclusionState(_ notification: Notification) { playIfSeen() }
    private func playIfSeen() { film?.play(window?.occlusionState.contains(.visible) == true) }

    func windowWillClose(_ notification: Notification) {
        film?.stop()
        // Once AppKit is done closing it.
        DispatchQueue.main.async {
            self.film?.removeFromSuperview()
            self.page?.removeFromSuperview()
            (self.film, self.page, self.window) = (nil, nil, nil)
        }
    }
}

/// Plays a film over and over once it's told to, or shows one moment of it.
private final class FilmView: NSView {
    private var player: AVQueuePlayer?, loop: AVPlayerLooper?

    init(_ file: URL?, still: Double?) {
        super.init(frame: .zero)
        wantsLayer = true
        layer?.backgroundColor = CGColor(gray: 0.93, alpha: 1)
        layer?.contentsGravity = .resizeAspectFill
        guard let file, FileManager.default.fileExists(atPath: file.path) else { return }
        let asset = AVURLAsset(url: file), painter = AVAssetImageGenerator(asset: asset)
        (painter.requestedTimeToleranceBefore, painter.requestedTimeToleranceAfter) = (.zero, .zero)
        // The first one is there until the film has started, so nothing blinks.
        layer?.contents = try? painter.copyCGImage(at: CMTime(seconds: still ?? 0, preferredTimescale: 600), actualTime: nil)
        guard still == nil else { return }
        let player = AVQueuePlayer()
        player.isMuted = true
        player.allowsExternalPlayback = false
        player.preventsDisplaySleepDuringVideoPlayback = false
        loop = AVPlayerLooper(player: player, templateItem: AVPlayerItem(asset: asset))
        let screen = AVPlayerLayer(player: player)
        screen.frame = bounds
        screen.autoresizingMask = [.layerWidthSizable, .layerHeightSizable]
        screen.videoGravity = .resizeAspectFill
        layer?.addSublayer(screen)
        self.player = player
    }

    required init?(coder: NSCoder) { fatalError("not used") }

    func play(_ on: Bool) { if on { player?.play() } else { player?.pause() } }
    func stop() {
        player?.pause()
        loop?.disableLooping()
        (player, loop) = (nil, nil)
    }
}
