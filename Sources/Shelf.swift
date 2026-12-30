import AppKit

/// A picture on a page, before anything is saved.
struct ShelfPicture: Hashable {
    /// What capture.js says about it, and save.py takes: <file>#<as shown>#<what the page says about it>.
    let entry: String
    /// The largest size the page tells of. nil when it doesn't.
    var width: Int?, height: Int?
}

/// The page the pictures are on, for as long as the window is open. Everything is called, and calls back, on the main queue.
protocol ShelfSource: AnyObject {
    /// Small copies of these, one by one as they come, in any order. nil for one that can't be shown.
    func small(_ entries: [String], each: @escaping (_ entry: String, _ picture: CGImage?) -> Void)
    /// Whether the page can be scrolled from here.
    var canScroll: Bool { get }
    /// The rabbit goes through the whole page, for those that load more on the way down. found: new pictures only, in the order
    /// the page has them.
    func scroll(found: @escaping ([ShelfPicture]) -> Void, done: @escaping (ShelfEnd) -> Void)
    func stopScrolling()
    /// The window is closed. Nothing more is wanted.
    func close()
}

/// Why the rabbit comes back from the page.
enum ShelfEnd {
    case bottom
    /// It was told to, or someone scrolled the page, or it has been at it for long.
    case stopped
    /// Another tab is in front, or this window covers all of the page. Then a browser shows nothing new there.
    case hidden
    case gone

    /// When it found nothing.
    var says: String {
        switch self {
        case .bottom: return "That’s the bottom of the page"
        case .stopped: return "No more so far"
        case .hidden: return "Let the page show behind this window"
        case .gone: return "The page isn’t open any more"
        }
    }
}

extension ShelfPicture {
    var size: CGSize? {
        guard let width, let height, width > 0, height > 0 else { return nil }
        return CGSize(width: width, height: height)
    }
    /// Under this on its longest side, it counts as small. One that doesn't say isn't.
    static let least: CGFloat = 500
    var isSmall: Bool { size.map { max($0.width, $0.height) < ShelfPicture.least } ?? false }
    /// The name of its file, for one that can't be shown.
    var name: String {
        let link = entry.prefix { $0 != "#" && $0 != "?" }
        let last = link.split(separator: "/").last.map(String.init) ?? ""
        return last.removingPercentEncoding ?? last
    }
    /// What the page says is in it.
    var caption: String? {
        entry.components(separatedBy: "&grabbit-caption=").dropFirst().first?.prefix { $0 != "&" }.removingPercentEncoding
    }
}

/// Save All Pictures: every picture on the page, standing on shelves, to pick from before anything is saved. With none
/// picked, Return saves them all. A click picks a picture or puts it back. From the keyboard: arrows move, Space picks, ⌘A picks
/// all, and Escape puts them back, or closes when there are none.
final class ShelfWindow: NSObject, NSWindowDelegate {
    /// save.py takes no more at a time.
    static let most = 500

    private(set) var window: NSWindow?
    private(set) var grid = ShelfGrid(copies: ShelfCopies(nil))
    private let scroll = NSScrollView()
    private(set) lazy var saveButton = InkButton(title: "", target: self, action: #selector(save))
    private(set) lazy var smallButton = NSButton(checkboxWithTitle: "", target: self, action: #selector(refill))
    private(set) lazy var lookButton = NSButton(title: "", target: self, action: #selector(look))
    let told = NSTextField.label("", .monospacedDigitSystemFont(ofSize: 12, weight: .regular), .secondaryLabelColor)
    private let rabbit = PeekView(rabbitHeight: 70, peek: ShelfWindow.idle, cornerRadius: 10)
    private static let idle: CGFloat = 0.56
    /// The part of the screen it can use. Set by the previews, to try a small one.
    var room: NSRect?
    private var placed = NSSize.zero

    private(set) var source: ShelfSource?
    private var done: (([String]?) -> Void)?
    private var all: [ShelfPicture] = [], known = Set<String>()
    /// The rabbit is on its way down the page, and how many new pictures it has found there.
    private(set) var looking = false
    private var more = 0, stopped = false

    override init() {
        super.init()
        NotificationCenter.default.addObserver(forName: NSApplication.willTerminateNotification, object: nil, queue: nil) { [weak self] _ in
            self?.answer(nil)
        }
    }

    /// Whether it waits for an answer. It can be behind the browser.
    var isOpen: Bool { done != nil }

    /// done: the entries to save, in the order the page has them, or nil when nothing was wanted. Called once.
    func show(_ page: BrowserBridge.Page, from source: ShelfSource?, folder: String, done: @escaping ([String]?) -> Void) {
        prepare(page, from: source, folder: folder, done: done)
        comeForward()
    }

    func comeForward() {
        NSApp.activate(ignoringOtherApps: true)
        window?.makeKeyAndOrderFront(nil)
    }

    /// Everything but showing it. One that is open already is answered with nothing.
    func prepare(_ page: BrowserBridge.Page, from source: ShelfSource?, folder: String, done: @escaping ([String]?) -> Void) {
        answer(nil)
        (self.source, self.done) = (source, done)
        (all, known, looking) = ([], [], false)
        for picture in page.pictures where known.insert(picture.entry).inserted { all.append(picture) }
        if window == nil { build() }
        let host = URL(string: page.address)?.host.map { $0.hasPrefix("www.") ? String($0.dropFirst(4)) : $0 } ?? "This page"
        let title = page.title.split(whereSeparator: \.isWhitespace).joined(separator: " ")
        window?.title = title.isEmpty ? host : title
        window?.subtitle = (title.isEmpty ? "" : host + "  ·  ") + (all.count == 1 ? "It goes" : "They go") + " in a new folder in \(folder)"
        // An extension from before 1.0 doesn't say whether there is more. Aside always does.
        let old = source == nil && page.more == nil
        told.stringValue = source != nil ? "" : old ? "Reload Grabbit’s extension to see them" : "Only their names can be shown here"
        told.toolTip = old ? "Click the round arrow on Grabbit on the browser’s extensions page." : nil
        smallButton.state = .off
        place()
        grid = ShelfGrid(copies: ShelfCopies(source))
        grid.changed = { [weak self] in self?.count() }
        grid.save = { [weak self] in self?.save() }
        grid.leave = { [weak self] in self?.window?.performClose(nil) }
        scroll.documentView = grid
        window?.initialFirstResponder = grid
        window?.makeFirstResponder(grid)
        window?.contentView?.layoutSubtreeIfNeeded()
        refill()
    }

    // MARK: Layout

    private func build() {
        let window = QuietWindow(contentRect: NSRect(x: 0, y: 0, width: 900, height: 640),
                                 styleMask: [.titled, .closable, .resizable], backing: .buffered, defer: false)
        window.isReleasedWhenClosed = false
        window.delegate = self
        window.minSize = NSSize(width: 560, height: 380)
        window.tabbingMode = .disallowed
        // Also where the browser fills the screen.
        window.collectionBehavior = [.moveToActiveSpace, .fullScreenAuxiliary]
        // Empty. It makes room for both lines of the title.
        window.toolbarStyle = .unified
        window.toolbar = NSToolbar(identifier: "GrabbitShelf")
        window.toolbar?.allowsUserCustomization = false

        scroll.hasVerticalScroller = true
        // One that takes up room does it from the start, so nothing moves when more pictures come.
        scroll.autohidesScrollers = false
        scroll.backgroundColor = .textBackgroundColor
        saveButton.keyEquivalent = "\r"
        lookButton.bezelStyle = .rounded
        lookButton.toolTip = "Goes down the whole page, for those that load more pictures on the way."
        smallButton.toolTip = "Less than \(Int(ShelfPicture.least)) pixels on the longest side."
        told.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
        told.allowsExpansionToolTips = true  // In a small window there isn’t room for all of it.
        let edge = NSBox(), space = NSView(), root = ShelfRoot()
        edge.boxType = .separator
        space.setContentHuggingPriority(.init(1), for: .horizontal)
        root.press = { [weak self] in self?.grid.press($0) ?? false }
        let bar = NSStackView(.horizontal, spacing: 12, alignment: .centerY, [rabbit, lookButton, told, space, smallButton, saveButton])
        bar.setCustomSpacing(20, after: smallButton)
        for view in [scroll, edge, bar] {
            view.translatesAutoresizingMaskIntoConstraints = false
            root.addSubview(view)
        }
        NSLayoutConstraint.activate([
            scroll.topAnchor.constraint(equalTo: root.topAnchor),
            scroll.leadingAnchor.constraint(equalTo: root.leadingAnchor),
            scroll.trailingAnchor.constraint(equalTo: root.trailingAnchor),
            scroll.bottomAnchor.constraint(equalTo: edge.topAnchor),
            edge.leadingAnchor.constraint(equalTo: root.leadingAnchor),
            edge.trailingAnchor.constraint(equalTo: root.trailingAnchor),
            edge.bottomAnchor.constraint(equalTo: root.bottomAnchor, constant: -64),
            bar.leadingAnchor.constraint(equalTo: root.leadingAnchor, constant: 14),
            bar.trailingAnchor.constraint(equalTo: root.trailingAnchor, constant: -20),
            bar.topAnchor.constraint(equalTo: edge.bottomAnchor),
            bar.bottomAnchor.constraint(equalTo: root.bottomAnchor),
            rabbit.widthAnchor.constraint(equalToConstant: 72),
            rabbit.heightAnchor.constraint(equalToConstant: 48),
        ])
        window.contentView = root
        self.window = window
    }

    /// As large as it was made the last time, in the middle of the screen with the pointer. That's where the menu was.
    private func place() {
        guard let window, let room = room ?? (NSScreen.screens.first { $0.frame.contains(NSEvent.mouseLocation) } ?? NSScreen.main)?.visibleFrame else { return }
        window.setContentSize(NSSize(width: 900, height: 640))
        window.setFrameUsingName("GrabbitShelf")
        let size = NSSize(width: min(window.frame.width, room.width), height: min(window.frame.height, room.height))
        window.setFrame(NSRect(x: (room.midX - size.width / 2).rounded(), y: (room.midY - size.height / 2).rounded(),
                               width: size.width, height: size.height), display: false)
        placed = window.frame.size
    }

    // MARK: Content

    /// The pictures to pick from now.
    @objc private func refill() {
        let small = all.filter(\.isSmall).count
        smallButton.title = "Hide \(small) small"
        // Only where it makes a difference.
        smallButton.isHidden = small == 0 || small == all.count
        grid.show(smallButton.state == .on && !smallButton.isHidden ? all.filter { !$0.isSmall } : all)
        lookButton.isHidden = source?.canScroll != true
        lookButton.title = looking ? "Stop" : "Look for More"
        lookButton.isEnabled = !(looking && stopped)
        count()
    }

    /// What Save takes now: those that are picked, or else all that can be seen here.
    var toSave: [String] {
        let shown = grid.pictures.map(\.entry), some = shown.filter(grid.picked.contains)
        return Array((some.isEmpty ? shown : some).prefix(ShelfWindow.most))
    }

    private func count() {
        let number = toSave.count
        saveButton.title = (number == ShelfWindow.most && all.count > number ? "Save First " : number > 1 && number == all.count ? "Save All " : "Save ") + "\(number)"
    }

    @objc func save() { answer(toSave) }

    /// ⌘A, also when a button has the keyboard. It comes from the menu, through the window's delegate.
    @objc func selectAll(_ sender: Any?) { grid.pickAll() }

    // MARK: More on the page

    @objc func look() {
        guard let source else { return }
        if looking {
            stopped = true
            refill()
            return source.stopScrolling()
        }
        (looking, stopped, more) = (true, false, 0)
        rabbit.move(to: 0.68, pop: true)
        told.stringValue = "Looking…"
        grid.makeRoom()
        refill()
        source.scroll { [weak self, weak source] pictures in
            guard let self, let source, self.source === source else { return }
            let new = pictures.filter { self.known.insert($0.entry).inserted }
            guard !new.isEmpty else { return }
            all += new
            more += new.count
            told.stringValue = "Looking… \(more) more"
            rabbit.move(to: rabbit.peek == 0.68 ? 0.63 : 0.68, pop: true)
            refill()
        } done: { [weak self, weak source] end in
            guard let self, let source, self.source === source, looking else { return }
            looking = false
            rabbit.move(to: ShelfWindow.idle)
            told.stringValue = more > 0 ? "Found \(more) more" : stopped && end == .stopped ? "" : end.says
            if !told.stringValue.isEmpty { SettingsWindow.shared.announce(told.stringValue) }
            grid.copies.askAgain()
            refill()
        }
    }

    // MARK: The answer

    private func answer(_ entries: [String]?) {
        guard let done else { return }
        self.done = nil
        if looking { source?.stopScrolling() }
        source?.close()
        source = nil
        if let window, window.frame.size != placed { window.saveFrame(usingName: "GrabbitShelf") }
        window?.orderOut(nil)
        // The small copies take up room.
        grid = ShelfGrid(copies: ShelfCopies(nil))
        scroll.documentView = grid
        done(entries)
    }

    /// Escape, ⌘W and the red button.
    func windowShouldClose(_ sender: NSWindow) -> Bool {
        answer(nil)
        return false  // It's put away already, and used again the next time.
    }
}

/// Gives the keys no button wanted to the shelves.
private final class ShelfRoot: NSView {
    var press: (NSEvent) -> Bool = { _ in false }
    override func keyDown(with event: NSEvent) { if !press(event) { super.keyDown(with: event) } }
}

/// The small copies, as they come. Asks for what is needed now, and for little at a time, so what someone scrolls to doesn't wait
/// for all that is on the way there.
final class ShelfCopies {
    final class Copy {
        let image: CGImage
        /// What it needs behind it, when it can be seen through.
        let behind: CGColor?
        var size: Int { image.bytesPerRow * image.height }
        init(_ image: CGImage, behind: CGColor?) { (self.image, self.behind) = (image, behind) }
    }

    private weak var source: ShelfSource?
    private var kept: [String: Copy] = [:], order: [String] = [], near = Set<String>()
    /// How much of what isn't near is kept, in bytes.
    private static let limit = 64 << 20
    /// failed: the page doesn't have it. late: it hasn't come yet, but still can.
    private var asked = Set<String>(), failed = Set<String>(), late = Set<String>()
    private let queue = DispatchQueue(label: "no.wiltrus.grabbit.shelf", qos: .userInitiated)
    /// One came, or won't.
    var came: (String) -> Void = { _ in }
    static var patience: TimeInterval = 12

    init(_ source: ShelfSource?) {
        self.source = source
    }

    func copy(_ entry: String) -> Copy? { kept[entry] }
    func cannot(_ entry: String) -> Bool { source == nil || failed.contains(entry) || late.contains(entry) }
    /// The page had other things to do.
    func askAgain() { late = [] }

    /// Those that matter most come first. The rest can go.
    func want(_ entries: [String], pixels: CGFloat) {
        near = Set(entries)
        guard let source, asked.count < 12 else { return }
        let new = Array(entries.filter { !asked.contains($0) && !cannot($0) && copy($0) == nil }.prefix(40))
        guard !new.isEmpty else { return }
        asked.formUnion(new)
        source.small(new) { [weak self] entry, picture in
            guard let self else { return }
            late.remove(entry)
            guard let picture else {
                failed.insert(entry)
                return settle(entry)
            }
            queue.async {
                let copy = ShelfCopies.unpack(picture, most: max(480, pixels))
                DispatchQueue.main.async {
                    if let copy { self.keep(copy, entry) } else { self.failed.insert(entry) }
                    self.settle(entry)
                }
            }
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + ShelfCopies.patience) { [weak self] in
            guard let self else { return }
            for entry in new where asked.contains(entry) {
                late.insert(entry)
                settle(entry)
            }
        }
    }

    private func keep(_ copy: Copy, _ entry: String) {
        kept[entry] = copy
        order.append(entry)
        var size = kept.values.reduce(0) { $0 + $1.size }
        guard size > ShelfCopies.limit else { return }
        order.removeAll { old in
            guard size > ShelfCopies.limit, !near.contains(old), let gone = kept.removeValue(forKey: old) else { return false }
            size -= gone.size
            return true
        }
    }

    private func settle(_ entry: String) {
        asked.remove(entry)
        came(entry)
    }

    /// Ready to be shown, and no larger than it needs to be, so scrolling never waits for it.
    private static func unpack(_ image: CGImage, most: CGFloat) -> Copy? {
        let scale = min(1, most / CGFloat(max(image.width, image.height)))
        let width = max(1, Int(CGFloat(image.width) * scale)), height = max(1, Int(CGFloat(image.height) * scale))
        guard let space = CGColorSpace(name: CGColorSpace.sRGB),
              let context = CGContext(data: nil, width: width, height: height, bitsPerComponent: 8, bytesPerRow: 0, space: space,
                                      bitmapInfo: CGImageAlphaInfo.premultipliedFirst.rawValue | CGBitmapInfo.byteOrder32Little.rawValue)
        else { return nil }
        context.interpolationQuality = .high
        context.draw(image, in: CGRect(x: 0, y: 0, width: width, height: height))
        return context.makeImage().map { Copy($0, behind: behind(context)) }
    }

    /// Something dark behind a white logo, and something light behind the others. nil when nothing shows through.
    private static func behind(_ context: CGContext) -> CGColor? {
        guard let bytes = context.data?.assumingMemoryBound(to: UInt8.self) else { return nil }
        var light = 0, solid = 0, all = 0
        for y in stride(from: 0, to: context.height, by: 3) {
            for x in stride(from: 0, to: context.width, by: 3) {
                let dot = bytes + y * context.bytesPerRow + x * 4
                light += (Int(dot[0]) + Int(dot[1]) + Int(dot[2])) / 3
                solid += Int(dot[3])
                all += 255
            }
        }
        return solid > all * 99 / 100 ? nil : CGColor(gray: light * 10 > solid * 6 ? 0.22 : 0.96, alpha: 1)
    }
}

/// The shelves. A click picks a picture or puts it back, and leaves the others as they are. ⇧ does the same to all from the last
/// one, and dragging to all the frame touches.
final class ShelfGrid: NSView {
    /// cell: all that can be clicked. box: where the picture stands, on the lower edge.
    struct Slot { var cell: CGRect, box: CGRect, row: Int }
    /// boards: the upper edge of each shelf.
    struct Plan { var slots: [Slot] = [], boards: [CGFloat] = [], tall: [CGFloat] = [], height: CGFloat = 0 }
    private struct Measure { var columns: Int, column: CGFloat, tall: CGFloat }

    private static let side: CGFloat = 26, gap: CGFloat = 18, top: CGFloat = 22, between: CGFloat = 46
    /// What a picture that is picked is lifted off the shelf.
    private static let lift: CGFloat = 8

    let copies: ShelfCopies
    var changed: () -> Void = {}, save: () -> Void = {}, leave: () -> Void = {}
    private(set) var pictures: [ShelfPicture] = []
    private var places: [String: Int] = [:]
    private(set) var picked = Set<String>()
    private(set) var plan = Plan()
    private var measure: Measure?
    /// Few pictures are shown larger, until the rabbit goes to look for more.
    private var roomy = true
    private(set) var tiles: [String: ShelfTile] = [:]
    private var spare: [ShelfTile] = [], boards: [Int: CALayer] = [:]
    private var elements: [String: ShelfElement] = [:]

    init(copies: ShelfCopies) {
        self.copies = copies
        super.init(frame: .zero)
        wantsLayer = true
        frameLayer.zPosition = 1
        frameLayer.isHidden = true
        layer?.addSublayer(frameLayer)
        addTrackingArea(NSTrackingArea(rect: .zero, options: [.mouseMoved, .mouseEnteredAndExited, .activeInKeyWindow, .inVisibleRect], owner: self))
        copies.came = { [weak self] entry in
            guard let self else { return }
            if let tile = tiles[entry], let place = places[entry] { fill(tile, place, fade: true) }
            ask()
        }
    }

    required init?(coder: NSCoder) { fatalError("not used") }

    override var isFlipped: Bool { true }
    override var acceptsFirstResponder: Bool { true }

    override func viewDidMoveToSuperview() {
        super.viewDidMoveToSuperview()
        guard let clip = superview as? NSClipView else { return NotificationCenter.default.removeObserver(self) }
        (clip.postsBoundsChangedNotifications, clip.postsFrameChangedNotifications) = (true, true)
        for (name, action) in [(NSView.boundsDidChangeNotification, #selector(scrolled)), (NSView.frameDidChangeNotification, #selector(resized))] {
            NotificationCenter.default.addObserver(self, selector: action, name: name, object: clip)
        }
    }

    @objc private func scrolled() {
        hovered = nil
        putUp()
    }

    @objc private func resized() {
        guard let clip = superview, clip.bounds.width != bounds.width || roomy else { return putUp() }
        arrange(fresh: true, staying: seen())
    }

    // MARK: Where everything stands

    /// Shows these. New ones after those that are there already move nothing.
    func show(_ list: [ShelfPicture]) {
        guard list != pictures else { return }
        let grown = !pictures.isEmpty && list.starts(with: pictures), staying = seen()
        pictures = list
        places = Dictionary(uniqueKeysWithValues: list.enumerated().map { ($1.entry, $0) })
        arrange(fresh: !grown, staying: staying)
    }

    /// The rabbit goes to look for more, so the few pictures there are make room now, and not when the others come.
    func makeRoom() {
        roomy = false
        arrange(fresh: true, staying: seen())
    }

    /// The pictures that can be seen, and how far down in the window.
    private func seen() -> [(entry: String, y: CGFloat)] {
        let seen = visibleRect
        guard seen.minY > 0 else { return [] }
        return plan.slots.indices.filter { plan.slots[$0].cell.maxY > seen.minY && plan.slots[$0].cell.minY < seen.maxY }
            .map { (pictures[$0].entry, plan.slots[$0].cell.minY - seen.minY) }
    }

    /// The whole picture. A small one looks small: no larger than it is on a Retina screen, but large enough to be seen.
    static func fit(_ size: CGSize?, in box: CGSize) -> CGSize {
        guard let size else { return CGSize(width: box.width, height: min(box.height, (box.width * 0.75).rounded())) }
        let scale = min(box.width / size.width, box.height / size.height, max(0.5, 80 / max(size.width, size.height)))
        return CGSize(width: max(1, (size.width * scale).rounded()), height: max(1, (size.height * scale).rounded()))
    }

    /// The largest where all can be seen at once, when they are few. Otherwise four or so side by side in a window of the usual size.
    private func measured(_ width: CGFloat, _ height: CGFloat) -> Measure {
        let wide = width - 2 * ShelfGrid.side + ShelfGrid.gap, most = max(1, Int(wide / (180 + ShelfGrid.gap)))
        func with(_ columns: Int) -> Measure {
            let column = (wide / CGFloat(columns)).rounded(.down) - ShelfGrid.gap
            return Measure(columns: columns, column: column, tall: min((column * 0.86).rounded(), max(150, height - ShelfGrid.top - ShelfGrid.between)))
        }
        return (roomy ? (1..<max(2, most)).map(with).first { lay($0, width).height <= height } : nil) ?? with(most)
    }

    /// The shelves that are there already keep their height, whatever comes on the last one.
    private func lay(_ measure: Measure, _ width: CGFloat, keeping tall: [CGFloat] = []) -> Plan {
        let side = ShelfGrid.side, gap = ShelfGrid.gap
        var plan = Plan(), row: [(picture: Int, column: Int, span: Int)] = [], y = ShelfGrid.top, column = 0
        func box(_ span: Int) -> CGSize {
            // A wide one gets two places, and isn't much larger than the others all the same.
            CGSize(width: min(680, CGFloat(span) * (measure.column + gap) - gap), height: span == 1 ? measure.tall : (measure.column * 0.62).rounded())
        }
        func board() {
            let number = plan.boards.count
            let height = number < tall.count ? tall[number]
                : row.map { ShelfGrid.fit(pictures[$0.picture].size, in: box($0.span)).height }.max().map { max($0, 60) } ?? 0
            for (_, column, span) in row {
                let place = CGRect(x: side + CGFloat(column) * (measure.column + gap), y: y,
                                   width: CGFloat(span) * (measure.column + gap) - gap, height: height)
                let tall = min(height, box(span).height), wide = box(span).width
                plan.slots.append(Slot(cell: CGRect(x: place.minX - gap / 2, y: y - 18, width: place.width + gap, height: height + 44),
                                       box: CGRect(x: place.midX - wide / 2, y: place.maxY - tall, width: wide, height: tall), row: number))
            }
            y += height
            plan.boards.append(y)
            plan.tall.append(height)
            y += ShelfGrid.between
            (row, column) = ([], 0)
        }
        for (index, picture) in pictures.enumerated() {
            if column == measure.columns { board() }
            let wide = picture.size.map { $0.width > $0.height * 2.2 && $0.width > measure.column * 2 } ?? false
            let span = wide && measure.columns > 2 && column + 2 <= measure.columns ? 2 : 1
            row.append((index, column, span))
            column += span
        }
        if !row.isEmpty { board() }
        plan.height = y - 8
        return plan
    }

    private func arrange(fresh: Bool, staying: [(entry: String, y: CGFloat)]) {
        guard let clip = superview as? NSClipView, clip.bounds.width > 0 else { return }
        let size = clip.bounds.size
        if fresh || measure == nil { measure = measured(size.width, size.height) }
        guard let measure else { return }
        plan = lay(measure, size.width, keeping: fresh ? [] : plan.tall)
        // The few stand in the middle.
        if roomy, plan.height < size.height {
            let down = ((size.height - plan.height) / 2).rounded()
            plan.boards = plan.boards.map { $0 + down }
            for index in plan.slots.indices {
                plan.slots[index].cell.origin.y += down
                plan.slots[index].box.origin.y += down
            }
        }
        setFrameSize(NSSize(width: size.width, height: max(plan.height, size.height)))
        if fresh, let stay = staying.first(where: { places[$0.entry] != nil }) {
            scroll(NSPoint(x: 0, y: plan.slots[places[stay.entry]!].cell.minY - stay.y))
        }
        putUp()
    }

    // MARK: What can be seen

    /// Puts up what can be seen and a little more, and takes down the rest.
    private func putUp() {
        let up = visibleRect.insetBy(dx: 0, dy: -visibleRect.height / 2)
        let now = plan.slots.indices.filter { plan.slots[$0].cell.intersects(up) }, entries = Set(now.map { pictures[$0].entry })
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        for (entry, tile) in tiles where !entries.contains(entry) {
            tile.isHidden = true
            spare.append(tile)
            tiles[entry] = nil
        }
        for place in now {
            let entry = pictures[place].entry
            if let tile = tiles[entry], tile.frame == plan.slots[place].cell { continue }
            let tile = tiles[entry] ?? spare.popLast() ?? ShelfTile()
            if tile.superview == nil { addSubview(tile) }
            tile.isHidden = false
            tiles[entry] = tile
            fill(tile, place, fade: false)
        }
        let rows = Set(now.map { plan.slots[$0].row })
        for (row, board) in boards where !rows.contains(row) {
            board.removeFromSuperlayer()
            boards[row] = nil
        }
        effectiveAppearance.performAsCurrentDrawingAppearance {
            for row in rows {
                let board = boards[row] ?? CALayer()
                if boards.updateValue(board, forKey: row) == nil { layer?.addSublayer(board) }
                board.zPosition = -1
                board.frame = CGRect(x: ShelfGrid.side - 12, y: plan.boards[row], width: bounds.width - 2 * ShelfGrid.side + 24, height: 5)
                board.cornerRadius = 2.5
                board.backgroundColor = NSColor.labelColor.withAlphaComponent(Look.highContrast ? 0.6 : 0.14).cgColor
            }
        }
        CATransaction.commit()
        ask()
    }

    /// For small copies of what can be seen, and then of what is a screen away.
    private func ask() {
        let seen = visibleRect, near = seen.insetBy(dx: 0, dy: -seen.height)
        let wanted = plan.slots.indices.filter { plan.slots[$0].cell.intersects(near) }
            .map { (place: $0, away: max(0, plan.slots[$0].cell.minY - seen.maxY, seen.minY - plan.slots[$0].cell.maxY)) }
            .sorted { ($0.away, $0.place) < ($1.away, $1.place) }
        copies.want(wanted.map { pictures[$0.place].entry }, pixels: (plan.slots.map(\.box.width).max() ?? 0) * (window?.backingScaleFactor ?? 2))
    }

    /// Where the picture itself is.
    private func spot(_ place: Int) -> CGRect {
        let picture = pictures[place], box = plan.slots[place].box
        var size = picture.size
        // Once it's here, it knows its own shape best.
        if let copy = copies.copy(picture.entry)?.image {
            let larger = size.map { max($0.width, $0.height) / CGFloat(max(copy.width, copy.height)) } ?? 100
            size = CGSize(width: CGFloat(copy.width) * larger, height: CGFloat(copy.height) * larger)
        }
        let fit = ShelfGrid.fit(size, in: box.size)
        return CGRect(x: (box.midX - fit.width / 2).rounded(), y: box.maxY - fit.height, width: fit.width, height: fit.height)
    }

    private func fill(_ tile: ShelfTile, _ place: Int, fade: Bool) {
        let picture = pictures[place], cell = plan.slots[place].cell, copy = copies.copy(picture.entry)
        tile.frame = cell
        tile.show(picture, copy, cannot: copies.cannot(picture.entry), at: spot(place).offsetBy(dx: -cell.minX, dy: -cell.minY), lift: ShelfGrid.lift)
        tile.state = state(picture.entry)
        if fade, copy != nil { tile.fadeIn() }
    }

    private func state(_ entry: String) -> ShelfTile.State {
        .init(picked: picked.contains(entry), hovered: hovered == entry, current: usesKeys && cursor == entry)
    }

    private func restyle() { for (entry, tile) in tiles { tile.change(to: state(entry)) } }

    override func viewDidChangeEffectiveAppearance() {
        super.viewDidChangeEffectiveAppearance()
        putUp()
    }

    // MARK: Picking

    /// The last one that was clicked, and what was picked then. ⇧ goes from there.
    private var anchor: String?, settled = Set<String>()

    private func pick(_ entries: Set<String>) {
        guard entries != picked else { return }
        let old = picked
        picked = entries
        restyle()
        changed()
        for entry in old.symmetricDifference(picked) { elements[entry].map { NSAccessibility.post(element: $0, notification: .valueChanged) } }
    }

    func toggle(_ entry: String) {
        pick(picked.symmetricDifference([entry]))
        (anchor, settled, cursor) = (entry, picked, entry)
    }

    func pickAll() {
        pick(picked.union(places.keys))
        (anchor, settled) = (nil, picked)
    }

    private func putBack() {
        pick([])
        (anchor, settled) = (nil, [])
    }

    /// All from the last one to this get what the last one got. A new try with ⇧ starts over from there.
    private func reach(_ entry: String) {
        guard let from = anchor.flatMap({ places[$0] }), let to = places[entry] else { return toggle(entry) }
        let between = pictures[min(from, to)...max(from, to)].map(\.entry)
        pick(settled.contains(anchor!) ? settled.union(between) : settled.subtracting(between))
        cursor = entry
    }

    // MARK: Mouse

    private var hovered: String? { didSet { if hovered != oldValue { restyle() } } }
    /// Where the drag began, what was picked then, and whether it picks or puts back.
    private var start: (at: NSPoint, picked: Set<String>, picks: Bool)?
    private let frameLayer = CALayer()
    private var last: NSEvent?, roller: Timer?

    /// The tiles only show.
    override func hitTest(_ point: NSPoint) -> NSView? { super.hitTest(point) == nil ? nil : self }

    func entry(at point: NSPoint) -> String? { plan.slots.firstIndex { $0.cell.contains(point) }.map { pictures[$0].entry } }

    override func mouseMoved(with event: NSEvent) { hovered = entry(at: convert(event.locationInWindow, from: nil)) }
    override func mouseExited(with event: NSEvent) { hovered = nil }

    override func mouseDown(with event: NSEvent) {
        window?.makeFirstResponder(self)
        usesKeys = false
        let at = convert(event.locationInWindow, from: nil), hit = entry(at: at)
        if event.modifierFlags.contains(.shift) { return hit.map(reach) ?? () }
        start = (at, picked, hit.map { !picked.contains($0) } ?? true)
        if let hit { toggle(hit) }
    }

    override func mouseDragged(with event: NSEvent) {
        guard let start else { return }
        let at = convert(event.locationInWindow, from: nil)
        guard !frameLayer.isHidden || hypot(at.x - start.at.x, at.y - start.at.y) > 4 else { return }
        last = event
        stretch(to: at)
        // It goes on past the edge for as long as the pointer is there.
        guard roller == nil else { return }
        let roller = Timer(timeInterval: 1 / 60, repeats: true) { [weak self] timer in
            guard let self else { return timer.invalidate() }
            guard let last, autoscroll(with: last) else { return }
            stretch(to: convert(last.locationInWindow, from: nil))
        }
        RunLoop.main.add(roller, forMode: .common)
        self.roller = roller
    }

    private func stretch(to at: NSPoint) {
        guard let start else { return }
        let area = CGRect(x: min(start.at.x, at.x), y: min(start.at.y, at.y), width: abs(at.x - start.at.x), height: abs(at.y - start.at.y))
        var touched = Set(plan.slots.indices.filter { plan.slots[$0].cell.intersects(area) && spot($0).intersects(area) }.map { pictures[$0].entry })
        if let first = entry(at: start.at) { touched.insert(first) }
        pick(start.picks ? start.picked.union(touched) : start.picked.subtracting(touched))
        (anchor, settled) = (nil, picked)
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        effectiveAppearance.performAsCurrentDrawingAppearance {
            frameLayer.backgroundColor = Look.ink.withAlphaComponent(0.08).cgColor
            frameLayer.borderColor = Look.ink.withAlphaComponent(0.5).cgColor
        }
        frameLayer.borderWidth = 1
        frameLayer.frame = area
        frameLayer.isHidden = false
        CATransaction.commit()
    }

    override func mouseUp(with event: NSEvent) {
        roller?.invalidate()
        (start, last, roller) = (nil, nil, nil)
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        frameLayer.isHidden = true
        CATransaction.commit()
    }

    // MARK: Keys

    /// Where the arrows are. It only shows when they are used.
    private var cursor: String? {
        didSet {
            guard cursor != oldValue else { return }
            restyle()
            if usesKeys, let cursor { NSAccessibility.post(element: element(cursor), notification: .focusedUIElementChanged) }
        }
    }
    private var usesKeys = false { didSet { if usesKeys != oldValue { restyle() } } }

    override func keyDown(with event: NSEvent) { if !press(event) { super.keyDown(with: event) } }

    /// False for a key that means nothing here.
    func press(_ event: NSEvent) -> Bool {
        guard event.modifierFlags.isDisjoint(with: [.command, .control, .option]) else { return false }
        switch Int(event.keyCode) {
        case 36, 76: if !event.isARepeat { save() }                                     // Return, Enter
        case 53: if pictures.contains(where: { picked.contains($0.entry) }) { putBack() } else { leave() }  // Escape
        case 49: if usesKeys, let cursor, places[cursor] != nil { toggle(cursor) } else { move(0, 0) }      // Space
        case 123: move(-1, 0, reaching: event.modifierFlags.contains(.shift))
        case 124: move(1, 0, reaching: event.modifierFlags.contains(.shift))
        case 125: move(0, 1, reaching: event.modifierFlags.contains(.shift))
        case 126: move(0, -1, reaching: event.modifierFlags.contains(.shift))
        default: return false
        }
        return true
    }

    private func move(_ across: Int, _ down: Int, reaching: Bool = false) {
        guard !pictures.isEmpty else { return }
        let seen = visibleRect
        var place = cursor.flatMap { places[$0] }
        if let now = place, usesKeys || reaching {
            let slot = plan.slots[now]
            if across != 0 { place = min(max(now + across, 0), pictures.count - 1) } else {
                // The nearest one on the shelf below or above.
                place = plan.slots.indices.filter { plan.slots[$0].row == slot.row + down }
                    .min { abs(plan.slots[$0].box.midX - slot.box.midX) < abs(plan.slots[$1].box.midX - slot.box.midX) } ?? now
            }
            if reaching, anchor == nil { (anchor, settled) = (pictures[now].entry, picked.union([pictures[now].entry])) }
        }
        // The first press only shows where it is.
        let to = place ?? plan.slots.firstIndex { $0.box.minY >= seen.minY } ?? 0
        usesKeys = true
        go(to: pictures[to].entry)
        if reaching { reach(pictures[to].entry) } else { anchor = nil }
    }

    private func go(to entry: String) {
        cursor = entry
        if let place = places[entry] { scrollToVisible(plan.slots[place].cell.insetBy(dx: 0, dy: -12)) }
    }

    // MARK: VoiceOver

    override func isAccessibilityElement() -> Bool { true }
    override func accessibilityRole() -> NSAccessibility.Role? { .list }
    override func accessibilityLabel() -> String? { pictures.count == 1 ? "1 picture" : "\(pictures.count) pictures" }
    /// All of them, also those too far down to be seen.
    override func accessibilityChildren() -> [Any]? { pictures.map { element($0.entry) } }
    override func accessibilityVisibleChildren() -> [Any]? { pictures.filter { tiles[$0.entry] != nil }.map { element($0.entry) } }
    override var accessibilityFocusedUIElement: Any? { usesKeys ? cursor.map(element) ?? self : self }
    override func accessibilityHitTest(_ point: NSPoint) -> Any? {
        guard let window else { return self }
        return entry(at: convert(window.convertPoint(fromScreen: point), from: nil)).map(element) ?? self
    }

    func element(_ entry: String) -> ShelfElement {
        if let element = elements[entry] { return element }
        let element = ShelfElement(entry, in: self)
        elements[entry] = element
        return element
    }

    fileprivate func says(_ entry: String) -> String? {
        guard let place = places[entry] else { return nil }
        let picture = pictures[place]
        return ["Picture \(place + 1) of \(pictures.count)", picture.size.map { "\(Int($0.width)) by \(Int($0.height)) pixels" },
                picture.caption.map { String($0.prefix(200)) } ?? picture.name].compactMap { $0 }.joined(separator: ", ")
    }

    fileprivate func frame(of entry: String) -> NSRect { places[entry].map { NSAccessibility.screenRect(fromView: self, rect: spot($0)) } ?? .zero }
    fileprivate func isCurrent(_ entry: String) -> Bool { usesKeys && cursor == entry && window?.firstResponder === self }
    fileprivate func focus(_ entry: String) {
        window?.makeFirstResponder(self)
        usesKeys = true
        go(to: entry)
    }
}

/// What VoiceOver knows a picture as: something to tick.
final class ShelfElement: NSAccessibilityElement {
    private let entry: String
    private weak var grid: ShelfGrid?

    init(_ entry: String, in grid: ShelfGrid) {
        (self.entry, self.grid) = (entry, grid)
        super.init()
    }

    override func accessibilityRole() -> NSAccessibility.Role? { .checkBox }
    override func accessibilityParent() -> Any? { grid }
    override func accessibilityLabel() -> String? { grid?.says(entry) }
    override func accessibilityValue() -> Any? { NSNumber(value: grid?.picked.contains(entry) ?? false) }
    override func accessibilityFrame() -> NSRect { grid?.frame(of: entry) ?? .zero }
    override func isAccessibilityEnabled() -> Bool { true }
    override func isAccessibilityFocused() -> Bool { grid?.isCurrent(entry) ?? false }
    override func setAccessibilityFocused(_ focused: Bool) { if focused { grid?.focus(entry) } }
    override func accessibilityPerformPress() -> Bool {
        grid?.toggle(entry)
        return grid != nil
    }
}

/// One picture on the shelf, with its size under the edge like a price.
final class ShelfTile: NSView {
    struct State: Equatable { var picked = false, hovered = false, current = false }

    private let print = CALayer(), ring = CALayer(), focus = CALayer(), mark = CALayer(), check = CAShapeLayer()
    private let label = NSTextField.label("", .monospacedDigitSystemFont(ofSize: 11, weight: .regular), .secondaryLabelColor)
    private let gone = NSImageView(), name = NSTextField.label("", .systemFont(ofSize: 11), .secondaryLabelColor)
    private var spot = CGRect.zero, lift: CGFloat = 0, behind: CGColor?, isEmpty = true
    var state = State() { didSet { if state != oldValue { needsDisplay = true } } }
    var isGone: Bool { !gone.isHidden }
    var isWaiting: Bool { isEmpty && gone.isHidden }
    var shows: CGImage? { print.contents.map { $0 as! CGImage } }

    init() {
        super.init(frame: .zero)
        wantsLayer = true
        for part in [focus, ring, print, mark] {
            part.cornerCurve = part === mark ? .circular : .continuous
            layer?.addSublayer(part)
        }
        (print.cornerRadius, ring.cornerRadius, focus.cornerRadius, mark.cornerRadius) = (4, 8, 11.5, 11)
        print.masksToBounds = true
        print.minificationFilter = .trilinear
        mark.bounds = CGRect(x: 0, y: 0, width: 22, height: 22)
        mark.addSublayer(check)
        let path = CGMutablePath()
        path.addLines(between: [CGPoint(x: 6.5, y: 11.5), CGPoint(x: 9.8, y: 14.8), CGPoint(x: 15.7, y: 7.6)])
        (check.path, check.fillColor, check.lineWidth, check.lineCap, check.lineJoin) = (path, nil, 2.2, .round, .round)
        gone.image = NSImage(systemSymbolName: "photo", accessibilityDescription: nil)
        gone.symbolConfiguration = .init(pointSize: 20, weight: .light)
        gone.contentTintColor = .tertiaryLabelColor
        gone.unregisterDraggedTypes()
        (label.alignment, name.alignment, name.lineBreakMode) = (.center, .center, .byTruncatingMiddle)
        for view in [gone, name, label] { addSubview(view) }
    }

    required init?(coder: NSCoder) { fatalError("not used") }

    override var isFlipped: Bool { true }
    override var wantsUpdateLayer: Bool { true }

    func show(_ picture: ShelfPicture, _ copy: ShelfCopies.Copy?, cannot: Bool, at spot: CGRect, lift: CGFloat) {
        (self.spot, self.lift, behind, isEmpty) = (spot, lift, copy?.behind, copy == nil)
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        print.contents = copy?.image
        CATransaction.commit()
        label.stringValue = picture.size.map { "\(Int($0.width)) × \(Int($0.height))" } ?? ""
        label.frame = CGRect(x: 0, y: spot.maxY + 9, width: bounds.width, height: 15)
        toolTip = picture.caption ?? picture.name
        (gone.isHidden, name.isHidden) = (copy != nil || !cannot, copy != nil || !cannot || spot.height < 60)
        name.stringValue = picture.name
        needsDisplay = true
    }

    /// With a little movement.
    func change(to state: State) {
        guard state != self.state else { return }
        let old = print.position
        self.state = state
        CATransaction.begin()
        CATransaction.setAnimationDuration(Motion.quick)
        effectiveAppearance.performAsCurrentDrawingAppearance { style() }
        CATransaction.commit()
        guard !Motion.reduced, print.position.y != old.y else { return }
        for part in [print, ring, focus, mark] {
            Motion.from(part.position.y + old.y - print.position.y, "position.y", on: part, duration: 0.2, timing: Motion.pop)
        }
    }

    override func updateLayer() {
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        style()
        CATransaction.commit()
    }

    private func style() {
        let at = state.picked ? spot.offsetBy(dx: 0, dy: -lift) : spot, strong = Look.highContrast
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        print.frame = at
        ring.frame = at.insetBy(dx: -4.5, dy: -4.5)
        focus.frame = at.insetBy(dx: -8, dy: -8)
        // In the corner, or in the middle of one that is too small for that.
        mark.position = CGPoint(x: at.width < 34 ? at.midX : at.maxX - 17, y: at.height < 34 ? at.midY : at.maxY - 17)
        gone.frame = CGRect(x: at.minX, y: at.midY - (name.isHidden ? 14 : 24), width: at.width, height: 28)
        name.frame = CGRect(x: at.minX + 8, y: at.midY + 6, width: max(0, at.width - 16), height: 15)
        CATransaction.commit()
        print.backgroundColor = isEmpty ? Look.plate.cgColor : behind
        print.borderWidth = 1 / max(window?.backingScaleFactor ?? 2, 1)
        print.borderColor = Look.hairline.cgColor
        (ring.borderWidth, focus.borderWidth) = (strong ? 3.5 : 2.5, 2.5)
        ring.borderColor = state.picked ? Look.ink.cgColor : NSColor.clear.cgColor
        focus.borderColor = state.current ? NSColor.systemBlue.cgColor : NSColor.clear.cgColor
        // An empty ring under the pointer says that a click picks.
        mark.opacity = state.picked || state.hovered ? 1 : 0
        mark.backgroundColor = state.picked ? Look.ink.cgColor : CGColor(gray: 0, alpha: 0.25)
        mark.borderWidth = state.picked ? 1 : 2
        mark.borderColor = state.picked ? Look.onInk.cgColor : .white
        check.strokeColor = state.picked ? Look.onInk.cgColor : NSColor.clear.cgColor
    }

    func fadeIn() { Motion.from(0, "opacity", on: print, duration: 0.18) }
}
