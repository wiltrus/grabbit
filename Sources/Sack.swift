import AppKit
import AVFoundation
import Quartz

/// What was just grabbed hangs in a sack under the rabbit for a few seconds, to be dragged straight into another program.
/// Several grabs fill the same sack. The files stay where they were saved.
///
/// A picture in it is that file, and the sack itself is all of them. That goes for a drag, a click and the menu alike.
final class Sack: NSObject, NSDraggingSource, QLPreviewPanelDataSource, QLPreviewPanelDelegate {
    /// Where the rabbit is in the menu bar, in screen coordinates. nil when it isn't on any screen.
    private let icon: () -> NSRect?
    /// The rabbit is out itself, or its menu is open. Until it's back, the sack is out of sight.
    private let waits: () -> Bool
    init(under icon: @escaping () -> NSRect?, waits: @escaping () -> Bool) { (self.icon, self.waits) = (icon, waits) }
    /// How far below the menu bar the rabbit's words go, when it says something. The sack hangs below them, on a longer rope.
    var saying: () -> CGFloat = { 0 }

    /// Whether it can be seen.
    private(set) var isOut = false
    /// There is something in it, or someone looks at what was. Not the time for Grabbit to restart.
    var isInUse: Bool { clock != nil || looking }

    /// The files of each grab, the first grab first.
    private var grabs: [[URL]] = []
    /// On their way out of it, under the pointer.
    private var dragged: [URL] = []
    /// All of them in the order they were taken, and with the last grab on top.
    private var files: [URL] { grabs.flatMap { $0 } }
    private var pile: [URL] { grabs.reversed().flatMap { $0 }.filter { !dragged.contains($0) } }

    private lazy var view = SackView(sack: self)
    private lazy var panel = SackPanel(view)
    private var clock: Timer?
    /// How long it hangs there, and how long after the pointer has left it.
    private static let stay = 6.0, linger = 2.0
    /// How long the hand is behind the eye.
    private static let moment = 0.35
    private var until = 0.0, waitedAt = -1.0
    /// Where the pointer was when the sack came. One that just lies there isn't pointing at it.
    private var resting: NSPoint?
    private var overSince: Double?, overAt = 0.0, cameAt = 0.0
    /// Where the pictures lay on the screen before each of the last grabs, and until when.
    private var earlier: [(until: Double, pictures: [(file: URL, box: NSRect)])] = []
    fileprivate var menuIsOpen = false

    // MARK: In and out

    /// Something was grabbed, one file or all of a post, a page or a video. False when there's nothing to show, or nowhere.
    @discardableResult
    func add(_ files: [URL]) -> Bool {
        let files = files.filter(Sack.exists)
        guard !files.isEmpty, spot() != nil else { return false }
        // The same file again is only moved to the top.
        grabs = grabs.map { $0.filter { !files.contains($0) } }.filter { !$0.isEmpty } + [files]
        if clock == nil {
            let timer = Timer(timeInterval: 0.05, repeats: true) { [weak self] _ in self?.tick() }
            // Also while a menu is open or something is dragged.
            RunLoop.main.add(timer, forMode: .common)
            clock = timer
        }
        if !mustWait() { hang() }
        return true
    }

    /// The rabbit sits down before the sack comes, and its menu opens a moment after the press.
    private func mustWait() -> Bool {
        let now = CACurrentMediaTime()
        if waits() { waitedAt = now }
        return now - waitedAt < 0.2
    }

    /// Where everyone sees it, with what is in it now.
    private func hang() {
        let now = CACurrentMediaTime(), came = !isOut
        earlier.removeAll { came || now - $0.until > Sack.moment }
        if !came { earlier.append((now, view.pictures.map { ($0, panel.convertToScreen(view.convert(view.box(of: $0) ?? .zero, to: nil))) })) }
        until = now + Sack.stay
        if came {
            (isOut, resting, overSince, cameAt) = (true, NSEvent.mouseLocation, nil, now)
            view.empty()  // The last one can still be on its way up.
            slack = 0
        }
        refresh(added: true)
        if came { view.come() }
        panel.orderFrontRegardless()
    }

    /// Out of the way at once: the rabbit is pressed. It takes what is in the sack along, and hangs it up again when it's back.
    func hide() {
        guard isOut else { return }
        (isOut, waitedAt) = (false, CACurrentMediaTime())
        vanish()
    }

    /// Emptied, and gone at once.
    func putAway() {
        stop()
        vanish()
    }

    /// Up behind the menu bar again.
    private func leave() {
        guard isOut else { return }
        stop()
        view.go { [weak self] in if self?.isOut == false { self?.vanish() } }
    }

    private func vanish() {
        panel.orderOut(nil)
        view.empty()
    }

    private func stop() {
        (isOut, grabs) = (false, [])
        clock?.invalidate()
        clock = nil
    }

    private static func exists(_ file: URL) -> Bool { FileManager.default.fileExists(atPath: file.path) }

    /// Someone can have moved or deleted a file since it was saved.
    private func sort() {
        let there = grabs.map { $0.filter(Sack.exists) }.filter { !$0.isEmpty }
        guard there != grabs else { return }
        grabs = there
        if grabs.isEmpty { leave() } else { refresh() }
    }

    private func refresh(added: Bool = false) {
        guard let (at, screen) = spot() else { return }
        let area = screen.frame
        view.scale = screen.backingScaleFactor
        // The tag hangs out on the right.
        let neck = min(area.maxX - SackView.tagged - SackView.margin, max(area.minX + SackView.rest / 2 + SackView.margin, at.x))
        // It never goes up again while someone may be on the way to it.
        slack = max(slack, saying())
        view.lay(pile.count, room: (neck - area.minX - SackView.margin, area.maxX - neck - SackView.margin), rope: at.x - neck, slack)
        // Larger at once, and smaller when it has stopped moving. In another place, it's a new one.
        let snug = view.reach, was = panel.isVisible && at == hangs ? view.reach(of: panel.frame, neck, at.y) : snug
        hangs = at
        fit(snug.union(was), neck, at.y)
        view.show(pile, added: added)
        fitting += 1
        guard snug.union(was) != snug else { return }
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.25) { [weak self, fitting] in
            if self?.fitting == fitting, self?.isOut == true { self?.fit(snug, neck, at.y) }
        }
    }
    private var hangs = NSPoint.zero, fitting = 0, slack: CGFloat = 0

    /// reach counts from the neck and down.
    private func fit(_ reach: CGRect, _ neck: CGFloat, _ top: CGFloat) {
        view.neck = -reach.minX
        panel.setFrame(NSRect(x: neck + reach.minX, y: top - reach.height, width: reach.width, height: reach.height), display: false)
    }

    // MARK: Where

    /// Where the rope comes out, and the screen that is on.
    private func spot() -> (at: NSPoint, screen: NSScreen)? {
        // The icon is at the top of a screen, or just above it while the menu bar is hidden. With another screen up there,
        // that isn't the one it's on.
        let icon = icon(), far = { (screen: NSScreen) in abs(screen.frame.maxY - (icon?.midY ?? 0)) }
        let its = icon.flatMap { icon in
            NSScreen.screens.filter { (screen: NSScreen) in icon.midX >= screen.frame.minX && icon.midX <= screen.frame.maxX && far(screen) < 60 }
                .min { far($0) < far($1) }
        }
        guard let screen = its ?? NSScreen.main ?? NSScreen.screens.first else { return nil }
        let area = screen.frame, bar = screen.bar - NSScreen.place(area).minY
        let hidden = its == nil ? screen.visibleFrame.maxY >= area.maxY : icon!.midY > area.maxY
        return (NSPoint(x: its == nil ? area.maxX - SackView.tagged - SackView.margin : icon!.midX,
                        y: area.maxY - (hidden ? screen.safeAreaInsets.top : bar)), screen)
    }

    // MARK: The clock

    private func tick() {
        if panel.canLead, !looking { lookedEnough() }
        // Turned off in Settings.
        guard Config.shared.sack else { return isOut ? leave() : stop() }
        guard isOut else {
            if mustWait() { return }
            grabs = grabs.map { $0.filter(Sack.exists) }.filter { !$0.isEmpty }
            return grabs.isEmpty ? stop() : hang()
        }
        let now = CACurrentMediaTime(), was = view.open
        look(at: NSEvent.mouseLocation)
        // Someone on the way past doesn't open it, and what is pressed stays where it is.
        if NSEvent.pressedMouseButtons == 0 {
            if let overSince { if now - overSince > 0.08 { view.open = true } } else if now - overAt > 0.3 { view.open = false }
        }
        if view.open != was {
            if view.open { sort() }
            if isOut { refresh() }
        } else if overSince == nil, pressed == nil, spot().map({ $0.at != hangs }) == true || saying() > slack { refresh() }  // The icon has moved.
        if overSince != nil || !dragged.isEmpty || menuIsOpen || looking || Onboarding.shared.needsSack { until = max(until, now + Sack.linger) }
        if now > until { leave() }
    }

    /// The pointer is here now.
    fileprivate func look(at point: NSPoint) {
        guard isOut else { return }
        if point != resting { resting = nil }
        let part = resting == nil && !menuIsOpen ? view.part(at: panel.convertPoint(fromScreen: point)) : nil
        if part != nil, dragged.isEmpty {
            if overSince == nil { overSince = CACurrentMediaTime() }
            overAt = CACurrentMediaTime()
        } else { overSince = nil }
        view.lit = dragged.isEmpty ? part : nil
    }

    // MARK: The pointer

    /// Where it was pressed, and on what.
    private var pressed: (at: NSPoint, part: SackView.Part)?
    private var click: DispatchWorkItem?

    /// The files behind a part of it. All of them go in the order they were taken.
    private func files(_ part: SackView.Part) -> [URL] {
        switch part {
        case .all: return files.filter(Sack.exists)
        case .one(let file): return [file].filter(Sack.exists)
        }
    }

    fileprivate func press(_ at: NSPoint, clicks: Int) {
        click?.cancel()
        // Someone was about to press what it came down in front of.
        let now = CACurrentMediaTime()
        guard isOut, now - cameAt > Sack.moment, var part = view.part(at: at) else { return }
        // Or was on the way to the picture that lay there until now.
        if case .one = part, let then = earlier.first(where: { now - $0.until < Sack.moment })?.pictures,
           let file = then.first(where: { $0.box.contains(panel.convertPoint(toScreen: at)) })?.file, pile.contains(file) { part = .one(file) }
        pressed = (at, part)
        guard clicks == 2 else { return }
        pressed = nil
        if looking { QLPreviewPanel.shared().orderOut(nil) }
        open(files(part))
    }

    fileprivate func drag(_ event: NSEvent) {
        guard let (start, part) = pressed, dragged.isEmpty else { return }
        let at = event.locationInWindow
        guard hypot(at.x - start.x, at.y - start.y) > 3 else { return }
        pressed = nil
        let files = files(part)
        guard !files.isEmpty else { return sort() }
        view.beginDraggingSession(with: view.drag(files), event: event, source: self).draggingFormation = .pile
        dragged = files
        view.open = false
        refresh()
    }

    fileprivate func letGo() {
        guard let part = pressed?.part else { return }
        pressed = nil
        let files = files(part)
        guard !files.isEmpty else { return sort() }
        // It may be the first half of a double-click.
        let wait = DispatchWorkItem { [weak self] in self?.quickLook(files) }
        click = wait
        DispatchQueue.main.asyncAfter(deadline: .now() + min(0.25, NSEvent.doubleClickInterval), execute: wait)
    }

    // MARK: The drag

    /// Copy, never move: the file stays in the save folder, and in the history.
    func draggingSession(_ session: NSDraggingSession, sourceOperationMaskFor context: NSDraggingContext) -> NSDragOperation { .copy }
    func ignoreModifierKeys(for session: NSDraggingSession) -> Bool { true }

    func draggingSession(_ session: NSDraggingSession, endedAt screenPoint: NSPoint, operation: NSDragOperation) {
        let out = dragged
        dragged = []
        guard isOut else { return }
        until = CACurrentMediaTime() + Sack.stay
        if operation != [] { grabs = grabs.map { $0.filter { !out.contains($0) } }.filter { !$0.isEmpty } }
        // One that slid back is already where it was.
        if grabs.isEmpty { leave() } else { refresh() }
    }

    // MARK: Actions

    fileprivate func menu(_ part: SackView.Part) -> NSMenu? {
        click?.cancel()
        let files = files(part)
        guard !files.isEmpty else { sort(); return nil }
        let menu = NSMenu(), all = files.count > 1 ? " All \(files.count)" : ""
        menu.autoenablesItems = false
        for (title, action) in [("Open" + all, #selector(openFiles)), ("Show\(all) in Finder", #selector(showInFinder)),
                                ("Quick Look", #selector(lookInside)), ("Copy" + all, #selector(copyFiles)),
                                ("", nil), ("Put the Sack Away", #selector(away))] as [(String, Selector?)] {
            guard let action else { menu.addItem(.separator()); continue }
            if action == #selector(openFiles), files.count > Sack.most { continue }
            let item = menu.addItem(withTitle: title, action: action, keyEquivalent: "")
            item.target = self
            item.representedObject = files
        }
        return menu
    }

    /// Nobody wants a hundred windows.
    private static let most = 20
    private func open(_ files: [URL]) {
        if files.isEmpty { sort() } else if files.count > Sack.most { quickLook(files) } else { files.forEach { NSWorkspace.shared.open($0) } }
    }

    @objc private func openFiles(_ item: NSMenuItem) { open(item.representedObject as? [URL] ?? []) }
    @objc private func showInFinder(_ item: NSMenuItem) { NSWorkspace.shared.activateFileViewerSelecting(item.representedObject as? [URL] ?? []) }
    @objc private func lookInside(_ item: NSMenuItem) { quickLook(item.representedObject as? [URL] ?? []) }
    @objc private func copyFiles(_ item: NSMenuItem) { Sack.copy(item.representedObject as? [URL] ?? [], to: .general) }
    @objc private func away() { leave() }

    static func copy(_ files: [URL], to pasteboard: NSPasteboard) {
        pasteboard.clearContents()
        pasteboard.writeObjects(files as [NSURL])
    }

    // MARK: Quick Look

    /// What it shows, also after the sack is gone.
    private var previewed: [URL] = []
    private var before: NSRunningApplication?
    private var looking: Bool { !previewed.isEmpty && QLPreviewPanel.sharedPreviewPanelExists() && QLPreviewPanel.shared().isVisible }

    /// Quick Look asks the window in use who shows what. The sack is that only now, when someone has asked to see something.
    fileprivate func quickLook(_ files: [URL]) {
        guard isOut, !files.isEmpty, let quickLook = QLPreviewPanel.shared() else { return }
        previewed = files
        if !panel.canLead { before = NSWorkspace.shared.frontmostApplication }
        panel.canLead = true
        NSApp.activate(ignoringOtherApps: true)
        panel.makeKeyAndOrderFront(nil)
        panel.makeFirstResponder(view)
        quickLook.updateController()
        quickLook.makeKeyAndOrderFront(nil)
        quickLook.reloadData()
    }

    /// It's closed, and then it's back to what was in front. Or it belongs to another window of Grabbit now, like the history,
    /// since that is in use.
    fileprivate func lookedEnough() {
        guard panel.canLead else { return }
        let used = NSApp.keyWindow, isOurs = used == nil || used === panel || used is QLPreviewPanel
        (previewed, panel.canLead) = ([], false)
        if panel.isKeyWindow {
            panel.orderOut(nil)
            if isOut { panel.orderFrontRegardless() }
        }
        if NSApp.isActive, isOurs { before?.activate() }
        before = nil
    }

    func numberOfPreviewItems(in panel: QLPreviewPanel!) -> Int { previewed.count }
    func previewPanel(_ panel: QLPreviewPanel!, previewItemAt index: Int) -> QLPreviewItem! {
        index < previewed.count ? previewed[index] as NSURL : nil
    }
    func previewPanel(_ panel: QLPreviewPanel!, sourceFrameOnScreenFor item: QLPreviewItem!) -> NSRect {
        guard isOut, let file = item.previewItemURL, let box = view.box(of: file) else { return .zero }
        return self.panel.convertToScreen(view.convert(box, to: nil))
    }
}

/// The window of the sack. It never takes the keyboard from the app in front, except to hand it to Quick Look.
final class SackPanel: NSPanel {
    var canLead = false
    override var canBecomeKey: Bool { canLead }
    override var canBecomeMain: Bool { canLead }

    convenience init(_ view: NSView) {
        self.init(contentRect: NSRect(x: 0, y: 0, width: 100, height: 100), styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
        // Under the dark that comes with the rabbit when it's pulled out.
        level = .statusBar
        isOpaque = false
        backgroundColor = .clear
        hasShadow = false
        isReleasedWhenClosed = false
        hidesOnDeactivate = false
        animationBehavior = .none
        collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary, .ignoresCycle]
        title = "Sack"
        contentView = view
    }

    /// It hangs from the menu bar, also where macOS would have moved a window down.
    override func constrainFrameRect(_ frame: NSRect, to screen: NSScreen?) -> NSRect { frame }
}

/// Draws the sack in the logo's ink, with a white rim that keeps it clear on anything. The last picture is on its belly and
/// never moves. Pointed at, the sack grows downwards, and the others lie there.
final class SackView: NSView {
    /// What the pointer is on: one picture, or the sack with everything.
    enum Part: Equatable { case one(URL), all }

    /// How wide it is when it isn't open, and the room around it for the rim.
    static let rest: CGFloat = 112, margin: CGFloat = 8, tagged: CGFloat = 100
    private static let ink = CGColor(gray: 0.067, alpha: 1), white = CGColor(gray: 1, alpha: 1)
    static let tie: CGFloat = 26, middle: CGFloat = 83
    private static let large = CGSize(width: 88, height: 70), small = CGSize(width: 53, height: 40)
    private static let step = CGSize(width: 58, height: 45), under: CGFloat = 125

    private unowned let sack: Sack
    /// Everything counts from the neck and down. That is at the menu bar, or further down on a longer rope.
    private let root = CALayer(), belly = CALayer()
    private let rope = CAShapeLayer(), stitches = CAShapeLayer(), rim = CAShapeLayer(), cloth = CAShapeLayer(), folds = CAShapeLayer()
    private let cord = CAShapeLayer(), thread = CAShapeLayer(), ticket = CALayer(), grid = CALayer(), bar = CALayer()
    private var cards: [URL: Card] = [:], pile: [URL] = []
    /// Those that can be taken one by one.
    var pictures: [URL] { open ? pile.filter { cards[$0]?.isHidden == false } : Array(pile.prefix(1)) }

    /// How far down it goes, and to each side of the neck.
    private var low: CGFloat = 0, sides: (left: CGFloat, right: CGFloat) = (0, 0), columns = 1, scrolled: CGFloat = 0
    /// The room it needs, from the neck and down. The tag can stick out a little.
    var reach: CGRect {
        let margin = SackView.margin, right = max(sides.right, words.map { $0.size.width + 22 } ?? 0) + margin
        return CGRect(x: -sides.left - margin, y: 0, width: sides.left + margin + right, height: slack + low + margin)
    }
    /// The same for the window it has now.
    func reach(of frame: NSRect, _ neck: CGFloat, _ top: CGFloat) -> CGRect {
        CGRect(x: frame.minX - neck, y: 0, width: frame.width, height: top - frame.minY)
    }
    /// Where the neck is in the window.
    var neck: CGFloat = 0 {
        didSet { still { root.position.x = neck } }
    }
    private var slack: CGFloat = 0 {
        didSet {
            guard slack != oldValue else { return }
            still { root.position.y = slack }
            if !pile.isEmpty, !Motion.reduced { Motion.from(oldValue, "position.y", on: root) }
        }
    }
    private var words: NSImage?

    var open = false, scale: CGFloat = 2
    var lit: Part? { didSet { if lit != oldValue { light() } } }

    init(sack: Sack) {
        self.sack = sack
        super.init(frame: .zero)
        wantsLayer = true
        layer?.addSublayer(root)
        for (line, colour, width) in [(rope, SackView.ink, 4.5), (stitches, SackView.white, 2.1), (folds, SackView.white, 1.5),
                                      (cord, SackView.ink, 6), (thread, SackView.white, 2.6)] as [(CAShapeLayer, CGColor, CGFloat)] {
            (line.fillColor, line.strokeColor, line.lineWidth, line.lineCap) = (nil, colour, width, line === stitches ? .butt : .round)
        }
        stitches.lineDashPattern = [5, 2.2]
        (rim.strokeColor, rim.lineJoin, rim.lineWidth, cloth.fillColor) = (SackView.white, .round, SackView.edge, SackView.ink)
        grid.masksToBounds = true
        bar.backgroundColor = CGColor(gray: 1, alpha: 0.5)
        bar.cornerRadius = 1.5
        for part in [rope, stitches, belly] { root.addSublayer(part) }
        for part in [rim, cloth, folds, cord, thread, grid, bar, ticket] { belly.addSublayer(part) }
        ticket.zPosition = 200
        folds.path = SackView.folds
        cord.path = SackView.ends
        let both = CGMutablePath()
        both.addPath(SackView.ends)
        both.move(to: CGPoint(x: -10, y: SackView.tie))
        both.addQuadCurve(to: CGPoint(x: 10, y: SackView.tie), control: CGPoint(x: 0, y: SackView.tie + 4))
        thread.path = both
        setAccessibilityElement(true)
        setAccessibilityRole(.group)
    }

    required init?(coder: NSCoder) { fatalError("not used") }

    override var isFlipped: Bool { true }

    /// Without the movement macOS adds by itself.
    private func still(_ change: () -> Void) {
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        change()
        CATransaction.commit()
    }

    // MARK: Its shape

    /// Half of it is behind the cloth.
    private static var edge: CGFloat { Look.highContrast ? 7 : 3.8 }

    /// The cloth above the cord.
    private static let ruffle: CGPath = {
        let path = CGMutablePath(), y = tie
        path.move(to: CGPoint(x: -8, y: y + 2))
        for (x, dy, cx, cy) in [(-21, -15, -10, -9), (-10, -15, -14, -21), (1, -17, -4, -22), (11, -15, 6, -22), (21, -14, 16, -21), (8, 2, 10, -8)] as [(CGFloat, CGFloat, CGFloat, CGFloat)] {
            path.addQuadCurve(to: CGPoint(x: x, y: y + dy), control: CGPoint(x: cx, y: y + cy))
        }
        path.closeSubpath()
        return path
    }()
    static let folds: CGPath = {
        let path = CGMutablePath(), y = tie
        for (x, end) in [(-8, -11), (7, 10)] as [(CGFloat, CGFloat)] {
            path.move(to: CGPoint(x: x, y: y - 5))
            path.addLine(to: CGPoint(x: end, y: y - 12))
        }
        return path
    }()
    /// The ends of the cord. The tag hangs in one of them.
    static let ends: CGPath = {
        let path = CGMutablePath(), knot = CGPoint(x: 9, y: tie + 1)
        path.move(to: knot)
        path.addQuadCurve(to: CGPoint(x: 26, y: tie + 8), control: CGPoint(x: 19, y: tie - 2))
        path.move(to: knot)
        path.addQuadCurve(to: CGPoint(x: 14, y: tie + 14), control: CGPoint(x: 15, y: tie + 6))
        return path
    }()

    /// From the neck, over the shoulders and down. The same curves whatever the size, so one can turn into another.
    static func cloth(_ sides: (left: CGFloat, right: CGFloat), _ low: CGFloat) -> CGPath {
        let path = CGMutablePath(), y = tie, more = max(0, low - 133), widest = y + 48 + min(more, 62), shoulder = y + 8 + min(more, 62) * 0.35
        path.move(to: CGPoint(x: -9, y: y))
        path.addLine(to: CGPoint(x: 9, y: y))
        for (side, way) in [(sides.right, 1), (sides.left, -1)] as [(CGFloat, CGFloat)] {
            let out = CGPoint(x: way * side, y: widest), foot = CGPoint(x: way * (side - 25), y: low - 3)
            let neck = CGPoint(x: way * 9, y: y), top = (CGPoint(x: way * (14 + min(more, 62) * 0.25), y: y + 13), CGPoint(x: way * side, y: shoulder))
            let bottom = (CGPoint(x: way * (side + 2), y: low - 24), CGPoint(x: way * (side - 3), y: low - 6.5))
            if way > 0 {
                path.addCurve(to: out, control1: top.0, control2: top.1)
                path.addCurve(to: foot, control1: bottom.0, control2: bottom.1)
                path.addQuadCurve(to: CGPoint(x: -(sides.left - 25), y: low - 3), control: CGPoint(x: (sides.right - sides.left) / 2, y: low + 2))
            } else {
                path.addCurve(to: out, control1: bottom.1, control2: bottom.0)
                path.addCurve(to: neck, control1: top.1, control2: top.0)
            }
        }
        path.closeSubpath()
        path.addPath(ruffle)
        return path
    }

    /// Finds the size for this many files. room is what there is to the left and right of the neck, and rope is where
    /// that comes from, when the sack has to hang a little to the side. slack is how much longer it is than it has to be.
    func lay(_ count: Int, room: (left: CGFloat, right: CGFloat), rope from: CGFloat, _ slack: CGFloat) {
        self.slack = slack
        let others = open ? max(0, count - 1) : 0
        columns = min(4, max(1, others))
        // The longer it is, the further down are its shoulders, and the picture on top has to be inside them.
        let rows = CGFloat((others + columns - 1) / columns), least = others == 0 ? SackView.rest : 140
        let wide = count == 0 ? 90 : max(least, CGFloat(columns) * SackView.step.width + 24)
        // A row that is cut off shows that there are more.
        low = count == 0 ? 104 : others == 0 ? 133 : SackView.under + min(rows, 3.45) * SackView.step.height + 12
        let right = min(room.right, max(wide / 2, wide - room.left))
        sides = (wide - right, right)
        words = count < 2 ? nil : SackView.ticket(open ? "All \(count)" : "\(count)")
        let path = CGMutablePath()
        path.move(to: CGPoint(x: max(-SackView.rest / 2, min(SackView.tagged, from)), y: -4 - slack))
        path.addLine(to: CGPoint(x: 0, y: 12))
        (rope.path, stitches.path) = (path, path)
    }

    // MARK: What is in it

    /// One of the pictures.
    private final class Card: CALayer {
        var picture: NSImage?, asked = false, length: String?
        /// What it was last drawn as.
        var drawn = ""
    }

    /// The first ones on the belly, and the rest in rows under it. added: the first one has just come.
    func show(_ files: [URL], added: Bool = false) {
        let before = (pile: pile, path: cloth.path)
        pile = files
        if !open { scrolled = 0 }
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        for shape in [rim, cloth] { shape.path = SackView.cloth(sides, low) }
        for file in cards.keys where !files.contains(file) { cards.removeValue(forKey: file)?.removeFromSuperlayer() }
        for file in files where cards[file] == nil {
            let card = Card()
            card.minificationFilter = .trilinear
            cards[file] = card
        }
        spread()
        ticket.isHidden = words == nil
        if let words {
            ticket.contents = words.layerContents(forContentsScale: scale)
            ticket.anchorPoint = CGPoint(x: 5 / words.size.width, y: 0.5)
            ticket.bounds = CGRect(origin: .zero, size: words.size)
            ticket.position = CGPoint(x: 26, y: SackView.tie + 8)
            ticket.setAffineTransform(CGAffineTransform(rotationAngle: 6 * .pi / 180))
        }
        func crisp(_ layer: CALayer) { layer.contentsScale = scale; layer.sublayers?.forEach(crisp) }
        crisp(root)
        CATransaction.commit()
        light()
        move(from: before.pile, before.path, added: added)
        setAccessibilityLabel(pile.count == 1 ? "Sack with 1 file" : "Sack with \(pile.count) files")
        NSAccessibility.post(element: self, notification: .layoutChanged)
    }

    /// Nobody sees it now. The small pictures take up memory, and the next sack has its own shape from the start.
    func empty() {
        cards.values.forEach { $0.removeFromSuperlayer() }
        (cards, pile, spoken, open, lit) = ([:], [], [:], false, nil)
        for shape in [rim, cloth] {
            shape.path = nil
            shape.removeAllAnimations()
        }
    }

    /// Puts every picture in its place, and draws those that can be seen.
    private func spread() {
        let shown = open ? pile.count : min(3, pile.count)
        let width = CGFloat(columns) * SackView.step.width, height = low - 12 - SackView.under
        let left = (sides.right - sides.left - width) / 2
        grid.isHidden = !open || pile.count < 2
        grid.frame = CGRect(x: left, y: SackView.under, width: width, height: max(0, height))
        let all = CGFloat((max(0, pile.count - 1) + columns - 1) / columns) * SackView.step.height
        scrolled = min(max(0, all - height), max(0, scrolled))
        bar.isHidden = grid.isHidden || all <= height + 1
        if !bar.isHidden {
            let long = max(18, height * height / all)
            bar.frame = CGRect(x: left + width + 2, y: SackView.under + (height - long) * scrolled / (all - height), width: 3, height: long)
        }
        for (n, file) in pile.enumerated() {
            guard let card = cards[file] else { continue }
            let first = n == 0, inGrid = open && !first
            let row = CGFloat((n - 1) / columns), column = CGFloat((n - 1) % columns)
            let y = row * SackView.step.height - scrolled
            card.isHidden = n >= shown || inGrid && (y > height || y < -SackView.step.height)
            guard !card.isHidden else { continue }
            load(file, card)
            let size = inGrid ? SackView.small : SackView.fit(card.picture)
            draw(card, file, size, edge: inGrid ? 1.5 : 2.2)
            let home = inGrid ? grid : belly
            if card.superlayer !== home { home.addSublayer(card) }
            card.zPosition = inGrid ? 0 : 100 - CGFloat(n)
            card.position = inGrid ? CGPoint(x: (column + 0.5) * SackView.step.width, y: y + SackView.step.height / 2)
                : CGPoint(x: [0, -5, 6][n], y: SackView.middle + [0, -1.5, -2][n])
            let angle: CGFloat = inGrid ? 0 : pile.count == 1 ? -2 : [1, -7, 7][n]
            card.setAffineTransform(CGAffineTransform(rotationAngle: angle * .pi / 180))
        }
    }

    /// The picture in its own shape, but never thinner than one in a frame.
    private static func fit(_ picture: NSImage?) -> CGSize {
        guard let size = picture?.size, size.width > 32 else { return CGSize(width: 84, height: 63) }
        let shape = min(1.78, max(0.7, size.width / max(size.height, 1))), width = min(large.width, large.height * shape)
        return CGSize(width: width, height: width / shape)
    }

    private func load(_ file: URL, _ card: Card) {
        guard !card.asked else { return }
        card.asked = true
        let again = { [weak self, weak card] in
            if let self, let card, self.cards[file] === card { self.still(self.spread) }
        }
        Thumbnails.shared.load(file, size: CGSize(width: 128, height: 128), scale: 2) { [weak card] picture in
            card?.picture = picture
            again()
        }
        guard SackView.symbol(file) != nil else { return }
        Task { [weak card] in
            guard let time = try? await AVURLAsset(url: file).load(.duration), time.isNumeric else { return }
            let seconds = Int(time.seconds.rounded())
            await MainActor.run {
                card?.length = seconds >= 3600 ? String(format: "%d:%02d:%02d", seconds / 3600, seconds / 60 % 60, seconds % 60)
                    : String(format: "%d:%02d", seconds / 60, seconds % 60)
                again()
            }
        }
    }

    private static func symbol(_ file: URL) -> String? {
        let kind = file.pathExtension.lowercased()
        return Grab.videoExtensions.contains(kind) ? "play.fill" : Grab.soundExtensions.contains(kind) ? "music.note" : nil
    }

    private func draw(_ card: Card, _ file: URL, _ size: CGSize, edge: CGFloat) {
        let look = "\(size) \(scale) \(card.picture == nil) \(card.length ?? "")"
        guard card.drawn != look else { return }
        card.drawn = look
        let image = SackView.paper(card.picture, size, edge: edge, symbol: SackView.symbol(file), text: card.length)
        card.contents = image.layerContents(forContentsScale: scale)
        card.bounds = CGRect(origin: .zero, size: image.size)
    }

    /// A print with a white edge. Until its picture is there, it has a sign of what it is.
    static func paper(_ picture: NSImage?, _ size: CGSize, edge: CGFloat, symbol: String?, text: String?) -> NSImage {
        NSImage(size: NSSize(width: size.width + 2 * edge, height: size.height + 2 * edge), flipped: false) { bounds in
            func sign(_ name: String, _ points: CGFloat, _ colour: NSColor) -> NSImage? {
                NSImage(systemSymbolName: name, accessibilityDescription: nil)?
                    .withSymbolConfiguration(.init(pointSize: points, weight: .bold).applying(.init(paletteColors: [colour])))
            }
            NSColor.white.setFill()
            NSBezierPath(roundedRect: bounds, xRadius: 4, yRadius: 4).fill()
            let box = bounds.insetBy(dx: edge, dy: edge)
            NSGraphicsContext.saveGraphicsState()
            NSBezierPath(roundedRect: box, xRadius: 2.5, yRadius: 2.5).addClip()
            NSGraphicsContext.current?.imageInterpolation = .high
            let shown = picture ?? sign(symbol ?? "photo", size.height * 0.36, NSColor(white: 0.72, alpha: 1))
            if let shown {
                // The middle of the picture fills it. A file icon, or a sign, is shown whole.
                let real = picture.map { $0.size.width > 32 } ?? false, w = box.width / shown.size.width, h = box.height / shown.size.height
                let k = real ? max(w, h) : picture == nil ? 1 : min(w, h) * 0.9
                let drawn = NSSize(width: shown.size.width * k, height: shown.size.height * k)
                shown.draw(in: NSRect(x: box.midX - drawn.width / 2, y: box.midY - drawn.height / 2, width: drawn.width, height: drawn.height))
            }
            NSGraphicsContext.restoreGraphicsState()
            guard let symbol, picture != nil, let sign = sign(symbol, size.height > 45 ? 7 : 6, .white) else { return true }
            // As in the history: a dark pill with how long it is.
            let words = NSAttributedString(string: text ?? "", attributes: [.font: NSFont.monospacedDigitSystemFont(ofSize: size.height > 45 ? 9 : 8, weight: .semibold),
                                                                            .foregroundColor: NSColor.white])
            let gap: CGFloat = text == nil ? 0 : 3, high: CGFloat = size.height > 45 ? 15 : 13
            let wide = ceil(sign.size.width + gap + words.size().width) + 9
            let pill = NSRect(x: box.maxX - wide - 3, y: box.minY + 3, width: wide, height: high)
            NSColor.black.withAlphaComponent(0.65).setFill()
            NSBezierPath(roundedRect: pill, xRadius: high / 2, yRadius: high / 2).fill()
            sign.draw(at: NSPoint(x: pill.minX + 4.5, y: pill.midY - sign.size.height / 2), from: .zero, operation: .sourceOver, fraction: 1)
            words.draw(at: NSPoint(x: pill.minX + 4.5 + sign.size.width + gap, y: pill.midY - words.size().height / 2))
            return true
        }
    }

    /// The label on the cord, with how many there are.
    static func ticket(_ text: String) -> NSImage {
        let words = NSAttributedString(string: text, attributes: [.font: Look.rounded(13, .heavy), .foregroundColor: NSColor(white: 0.067, alpha: 1)])
        let wide = ceil(words.size().width) + 25, high: CGFloat = 23
        return NSImage(size: NSSize(width: wide, height: high), flipped: false) { bounds in
            let box = bounds.insetBy(dx: 1.5, dy: 1.5), shape = NSBezierPath()
            shape.move(to: NSPoint(x: box.minX, y: box.midY - 4))
            for (x, y) in [(box.minX + 6, box.minY), (box.maxX, box.minY), (box.maxX, box.maxY), (box.minX + 6, box.maxY), (box.minX, box.midY + 4)] {
                shape.line(to: NSPoint(x: x, y: y))
            }
            shape.close()
            shape.lineJoinStyle = .round
            shape.lineWidth = 3
            NSColor(white: 0.067, alpha: 1).setStroke()
            shape.stroke()
            NSColor.white.setFill()
            shape.fill()
            NSColor(white: 0.067, alpha: 1).setFill()
            NSBezierPath(ovalIn: NSRect(x: box.minX + 3.5, y: box.midY - 2, width: 4, height: 4)).fill()
            words.draw(at: NSPoint(x: box.minX + 13, y: box.midY - words.size().height / 2))
            return true
        }
    }

    // MARK: Movement

    /// Falls out from behind the menu bar, and the rope takes the weight.
    func come() {
        root.removeAllAnimations()
        guard !Motion.reduced else { return Motion.from(0, "opacity", on: root, duration: 0.2) }
        play(root, "transform.translation.y", [-slack - low, 7, -2, 0], [0, 0.55, 0.8, 1], 0.33)
        stretch([1, 1.07, 0.98, 1], [0, 0.6, 0.82, 1], 0.33)
    }

    func go(_ done: @escaping () -> Void) {
        CATransaction.begin()
        CATransaction.setCompletionBlock(done)
        let up = CABasicAnimation(keyPath: Motion.reduced ? "opacity" : "transform.translation.y")
        up.toValue = Motion.reduced ? 0 : -slack - low - SackView.margin
        up.duration = 0.2
        up.timingFunction = CAMediaTimingFunction(name: .easeIn)
        // Stays there until the window is gone.
        up.fillMode = .forwards
        up.isRemovedOnCompletion = false
        root.add(up, forKey: "go")
        CATransaction.commit()
    }

    private func play(_ layer: CALayer, _ key: String, _ values: [Any], _ times: [NSNumber], _ seconds: Double,
                      _ timing: CAMediaTimingFunction = .init(name: .easeInEaseOut)) {
        let move = CAKeyframeAnimation(keyPath: key)
        (move.values, move.keyTimes, move.duration, move.fillMode) = (values, times, seconds, .backwards)
        move.timingFunctions = values.dropLast().map { _ in timing }
        layer.add(move, forKey: key)
    }

    /// Longer and thinner, or shorter and wider, from the neck and down.
    private func stretch(_ values: [CGFloat], _ times: [NSNumber], _ seconds: Double) {
        play(belly, "transform.scale.y", values, times, seconds)
        play(belly, "transform.scale.x", values.map { 2 - $0 }, times, seconds)
    }

    private func move(from before: [URL], _ path: CGPath?, added: Bool) {
        if !Motion.reduced, let path, let now = cloth.path, path != now {
            for shape in [rim, cloth] { play(shape, "path", [path, now], [0, 1], 0.2, Motion.easeOut) }
            // Not before the sack has room for them.
            if open { play(grid, "opacity", [0, 0, 1], [0, 0.4, 1], 0.2) }
        }
        guard added, !before.isEmpty, let first = pile.first, let card = cards[first] else { return }
        // It falls in on top, and the sack feels it.
        Motion.from(0, "opacity", on: card, duration: 0.1)
        guard !Motion.reduced else { return }
        play(card, "transform.translation.y", [-26, 3, 0], [0, 0.65, 1], 0.24)
        stretch([1, 1, 1.05, 0.99, 1], [0, 0.4, 0.65, 0.85, 1], 0.3)
        play(ticket, "transform.scale", [1, 1.18, 1], [0, 0.4, 1], 0.24)
    }

    /// Shows what a drag would take: that picture, with the others in the dark, or the whole sack.
    private func light() {
        CATransaction.begin()
        CATransaction.setAnimationDuration(Motion.quick)
        for (file, card) in cards {
            var dark = false
            if case .one(let one) = lit, one != file { dark = true }
            card.opacity = dark ? 0.4 : 1
        }
        rim.lineWidth = SackView.edge + (lit == .all || lit != nil && pile.count == 1 ? 2.4 : 0)
        CATransaction.commit()
    }

    // MARK: The pointer

    /// What is at a place in the window.
    func part(at point: NSPoint) -> Part? {
        let at = convert(point, from: nil), place = CGPoint(x: at.x - neck, y: at.y - slack)
        if !ticket.isHidden, ticket.frame.contains(place) { return .all }
        if let first = pile.first, let card = cards[first], card.frame.contains(place) { return .one(first) }
        if !grid.isHidden, grid.frame.contains(place), let file = pile.first(where: { $0 != pile.first && cards[$0]?.isHidden == false
            && cards[$0]!.frame.offsetBy(dx: grid.frame.minX, dy: grid.frame.minY).contains(place) }) { return .one(file) }
        return cloth.path?.contains(place) == true ? pile.count == 1 ? .one(pile[0]) : pile.isEmpty ? nil : .all : nil
    }

    /// Where a picture is, in the view.
    func box(of file: URL) -> NSRect? {
        guard let card = cards[file], !card.isHidden, let home = card.superlayer else { return nil }
        return home === grid ? card.frame.offsetBy(dx: neck + grid.frame.minX, dy: slack + grid.frame.minY) : card.frame.offsetBy(dx: neck, dy: slack)
    }

    /// Each file on its own, as file URLs: what Finder, Premiere and Photoshop take. Those that aren't seen come from
    /// behind the others. With a lot of them, only the ones on top have a picture. Nobody sees the rest, and each takes time.
    func drag(_ files: [URL]) -> [NSDraggingItem] {
        let blank = SackView.paper(nil, CGSize(width: 84, height: 63), edge: 2.2, symbol: nil, text: nil)
        let seen = Set(files.count > 20 ? Array(pile.prefix(20)) : files)
        return files.map { file in
            let item = NSDraggingItem(pasteboardWriter: file as NSURL), card = cards[file]
            let image = card.map { SackView.paper($0.picture, SackView.fit($0.picture), edge: 2.2, symbol: SackView.symbol(file), text: $0.length) } ?? blank
            let from = box(of: file) ?? CGRect(x: neck, y: slack + SackView.middle, width: 0, height: 0)
            item.setDraggingFrame(NSRect(x: from.midX - image.size.width / 2, y: from.midY - image.size.height / 2, width: image.size.width, height: image.size.height),
                                  contents: seen.contains(file) ? image : nil)
            return item
        }
    }

    /// Works on the first click, whatever app is in front.
    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }
    override func mouseDown(with event: NSEvent) { sack.press(event.locationInWindow, clicks: event.clickCount) }
    override func mouseDragged(with event: NSEvent) { sack.drag(event) }
    override func mouseUp(with event: NSEvent) { sack.letGo() }
    override func menu(for event: NSEvent) -> NSMenu? { part(at: event.locationInWindow).flatMap(sack.menu) }
    override func willOpenMenu(_ menu: NSMenu, with event: NSEvent) { sack.menuIsOpen = true }
    override func didCloseMenu(_ menu: NSMenu, with event: NSEvent?) { sack.menuIsOpen = false }

    override func scrollWheel(with event: NSEvent) {
        guard !grid.isHidden else { return }
        scrolled -= event.scrollingDeltaY * (event.hasPreciseScrollingDeltas ? 1 : 12)
        let before = pictures
        still(spread)
        if pictures != before { NSAccessibility.post(element: self, notification: .layoutChanged) }
        sack.look(at: NSEvent.mouseLocation)
    }

    // MARK: Quick Look and VoiceOver

    override var acceptsFirstResponder: Bool { true }
    override func acceptsPreviewPanelControl(_ panel: QLPreviewPanel!) -> Bool { true }
    override func beginPreviewPanelControl(_ panel: QLPreviewPanel!) { (panel.dataSource, panel.delegate) = (sack, sack) }
    override func endPreviewPanelControl(_ panel: QLPreviewPanel!) {
        (panel.dataSource, panel.delegate) = (nil, nil)
        sack.lookedEnough()
    }

    /// One for each picture that shows now, and one for all of them. Each is the same one the next time, so VoiceOver stays on it.
    private var spoken: [URL?: Spoken] = [:]
    override func accessibilityChildren() -> [Any]? {
        let files = pile.filter { box(of: $0) != nil }.map { Optional($0) } + (pile.count > 1 ? [nil] : [])
        spoken = Dictionary(uniqueKeysWithValues: files.map { ($0, spoken[$0] ?? Spoken($0, in: self)) })
        return files.compactMap { spoken[$0] }
    }

    /// What VoiceOver finds in the sack: a file, or all of them. Pressing it shows that.
    private final class Spoken: NSAccessibilityElement {
        private var file: URL?
        private weak var view: SackView?
        convenience init(_ file: URL?, in view: SackView) {
            self.init()
            (self.file, self.view) = (file, view)
            setAccessibilityParent(view)
            setAccessibilityRole(.button)
        }
        override func accessibilityLabel() -> String? { file?.lastPathComponent ?? view.map { "All \($0.pile.count) files" } }
        /// Where it is by now. The sack grows and shrinks, and what is in it can be scrolled.
        override func accessibilityFrame() -> NSRect {
            guard let view, let window = view.window, let box = file.map({ view.box(of: $0) }) ?? view.ticket.frame.offsetBy(dx: view.neck, dy: view.slack) else { return .zero }
            return window.convertToScreen(view.convert(box, to: nil))
        }
        override func accessibilityPerformPress() -> Bool {
            guard let view else { return false }
            view.sack.quickLook(file.map { [$0] } ?? view.pile)
            return true
        }
    }
}
