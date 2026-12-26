import AppKit
import QuartzCore

/// The rabbit can be pulled out of the menu bar and let go on a picture or a video in the browser. Then it runs off with
/// it. This is the grip, and what happens when. Heist draws it, and Lookout hears from the browsers what it is over.
///
/// A press on the icon is only the start. From macOS 27 the menu bar keeps the mouse to itself after that: the app never
/// hears that the pointer moves, or that the button is let go. But where the pointer is and whether the button is down
/// can always be read, so that decides. Let go in the same place is a click, and opens the menu. Once the rabbit is out
/// it's a real drag, as with a file, so the browser and the page hear about it all the way.
final class Pull: NSObject, NSDraggingSource {
    /// This browser is being asked for the link.
    var asking: (_ browser: String) -> Void = { _ in }
    /// What came of it, as when the shortcut was pressed.
    var answered: (_ browser: String, BrowserBridge.Outcome) -> Void = { _, _ in }
    /// It was let go where there is no page.
    var lost: () -> Void = {}

    /// loose: out of the menu bar, but not a drag yet. letGo: until the page has said what is there.
    private enum Phase { case idle, pressed, loose, dragging, letGo }
    private var phase = Phase.idle
    private let item: NSStatusItem, menu: NSMenu, icon: MenuBarRabbit, aside: URL, script: (String) -> String?
    private let heist = Heist()

    /// Where and when the icon was pressed, and the last time something came of a press.
    private var start = NSPoint.zero, pressedAt = 0.0, lastAt = -1.0
    /// Where the menu bar ends on that screen. On the screen, as AppKit counts, from the bottom.
    private var top: CGFloat = 0
    private var clock: Timer?, screenClock: AnyObject?, drawn = 0.0

    init(item: NSStatusItem, menu: NSMenu, icon: MenuBarRabbit, aside: URL, script: @escaping (_ pull: String) -> String?) {
        (self.item, self.menu, self.icon, self.aside, self.script) = (item, menu, icon, aside, script)
        super.init()
        // The menu isn't the item's own, since that would open it already when the icon is pressed.
        item.button?.target = self
        item.button?.action = #selector(performed)
        if let button = item.button {
            let grip = Grip(frame: button.bounds)
            grip.pull = self
            grip.autoresizingMask = [.width, .height]
            button.addSubview(grip)
        }
        heist.landed = { [weak self] full in self?.landed(full) }
        let center = NotificationCenter.default
        center.addObserver(forName: NSMenu.didEndTrackingNotification, object: menu, queue: nil) { [weak self] _ in self?.menuClosed() }
        center.addObserver(forName: NSApplication.didChangeScreenParametersNotification, object: nil, queue: nil) { [weak self] _ in self?.screensChanged() }
        // In macOS 27 the menu bar belongs to someone else, so a press there is only heard as one in another app. This needs
        // no permission.
        if ProcessInfo.processInfo.isOperatingSystemAtLeast(OperatingSystemVersion(majorVersion: 27, minorVersion: 0, patchVersion: 0)) {
            NSEvent.addGlobalMonitorForEvents(matching: [.leftMouseDown, .rightMouseDown]) { [weak self] event in self?.pressedElsewhere(event) }
        }
    }

    // MARK: The icon

    /// The icon's place on the screen.
    private var frame: NSRect {
        guard let button = item.button, let window = button.window else { return .zero }
        return window.convertToScreen(button.convert(button.bounds, to: nil))
    }

    /// The middle of the rabbit in the menu bar. With several screens it's in each of their menu bars, and the item only
    /// knows about one. Then the press tells.
    private func middle(near point: NSPoint?) -> CGPoint {
        let middle = NSPoint(x: frame.midX, y: frame.midY)
        guard let point, frame.isEmpty || abs(middle.x - point.x) > 30 || abs(middle.y - point.y) > 30 else { return NSScreen.place(middle) }
        return NSScreen.place(point)
    }

    private func screen(at point: NSPoint) -> NSScreen? {
        NSScreen.screens.first { NSMouseInRect(point, $0.frame, false) } ?? item.button?.window?.screen ?? NSScreen.main
    }

    /// With the keyboard, or by VoiceOver.
    @objc private func performed() {
        if phase == .idle, NSEvent.pressedMouseButtons & 1 == 0, CACurrentMediaTime() - lastAt > 0.5 { openMenu() }
    }

    private func pressedElsewhere(_ event: NSEvent) {
        let at = NSEvent.mouseLocation
        guard phase == .idle, frame.insetBy(dx: -2, dy: -4).contains(at), Lookout.menuBar(at: NSScreen.place(at)) else { return }
        if event.type == .rightMouseDown { openMenu() } else { press(event, feeding: true) }
    }

    fileprivate func press(_ event: NSEvent, feeding: Bool = false) {
        let now = CACurrentMediaTime(), held = NSEvent.pressedMouseButtons & 1 != 0
        // ⌘ is macOS's own way to move the icons.
        guard phase == .idle, !NSEvent.modifierFlags.contains(.command) else { return }
        // The one that closed the menu, or one that macOS hands over long after.
        guard event.timestamp > menuClosedAt, held || now - lastAt > 0.5 else { return }
        if NSEvent.modifierFlags.contains(.control) { return openMenu() }
        phase = .pressed
        (start, pressedAt, self.feeding) = (NSEvent.mouseLocation, now, feeding)
        lookout = Lookout(aside: aside, script: script)
        item.button?.highlight(true)
        run()
    }

    private func click() {
        phase = .idle
        lookout?.end()
        lookout = nil
        openMenu()
    }

    private var menuClosedAt = 0.0
    fileprivate func openMenu() {
        lastAt = CACurrentMediaTime()
        item.button?.highlight(false)
        icon.peek(false)
        hint(nil)
        // It stays here until the menu is closed. In a timer or on the main queue, that would hold up the others there.
        RunLoop.main.perform(inModes: [.common]) { [self] in
            item.menu = menu
            item.button?.performClick(nil)
            item.menu = nil
        }
    }
    private func menuClosed() { (menuClosedAt, lastAt) = (ProcessInfo.processInfo.systemUptime, CACurrentMediaTime()) }

    // MARK: Hints

    /// How often something has been taken this way. After a few times nobody needs to be told.
    private static let times = "pulls"
    private var isNew: Bool { UserDefaults.standard.integer(forKey: Pull.times) < 3 }

    fileprivate func hover(_ on: Bool) {
        guard phase == .idle, heist.act == .home else { return }
        icon.peek(on)
        if isNew { hint(on ? "Pull me down" : nil) }
    }

    private func hint(_ text: String?, for seconds: Double = .infinity) {
        guard let screen = screen(at: NSPoint(x: frame.midX, y: frame.midY)) else { return }
        heist.tip(text, icon: middle(near: nil), bar: screen.bar)
        hintUntil = text == nil ? 0 : CACurrentMediaTime() + seconds
        if text != nil { run() }
    }
    private var hintUntil = 0.0

    // MARK: The clock

    /// Runs from the icon is pressed until there is nothing left to see.
    private func run() {
        guard clock == nil else { return }
        if heist.stages.isEmpty {
            let picture = Bundle.main.image(forResource: "Rabbit")?.representations.first?.cgImage(forProposedRect: nil, context: nil, hints: nil)
            heist.stages = NSScreen.screens.map { Stage(screen: $0, rabbit: picture) }
        }
        drawn = CACurrentMediaTime()
        let timer = Timer(timeInterval: 1 / 120, repeats: true) { [weak self] _ in self?.tick() }
        timer.tolerance = 0
        RunLoop.main.add(timer, forMode: .common)
        clock = timer
        // In step with the screen, where macOS can do that. The timer goes on if it stops.
        if #available(macOS 14, *), let link = screen(at: NSEvent.mouseLocation)?.displayLink(target: self, selector: #selector(draw)) {
            link.add(to: .main, forMode: .common)
            screenClock = link
        }
    }

    private func rest() {
        clock?.invalidate()
        clock = nil
        if #available(macOS 14, *) { (screenClock as? CADisplayLink)?.invalidate() }
        screenClock = nil
        for stage in heist.stages { stage.panel?.orderOut(nil) }
        if stale { (stale, heist.stages) = (false, []) }
        quiet.map(NSEvent.removeMonitor)
        quiet = nil
    }

    private var stale = false
    private func screensChanged() {
        stale = clock != nil
        if !stale { heist.stages = [] }
    }

    @objc private func draw() {
        let now = CACurrentMediaTime()
        if phase == .loose || phase == .dragging, releasedAt == nil { heist.pointer = NSScreen.place(NSEvent.mouseLocation) }
        heist.step(now - drawn)
        drawn = now
        for stage in heist.stages where stage.panel?.isVisible == false && !heist.done { stage.panel?.orderFrontRegardless() }
        heist.draw()
    }

    private func tick() {
        let now = CACurrentMediaTime(), at = NSEvent.mouseLocation, held = NSEvent.pressedMouseButtons & 1 != 0
        switch phase {
        case .idle: break
        case .pressed:
            if !held { click() }
            else if start.y - at.y >= 4 || abs(at.x - start.x) > 14 { comeLoose(at) }
            else if now - pressedAt > 0.3, hintUntil == 0 { icon.peek(true); hint("Pull me down") }
        case .loose:
            follow(at, now)
            if !held { letGo(at, taken: false) }
            // Not before it's well out of the menu bar: macOS can open Mission Control for a drag along the top.
            else if at.y < top - 30 { beginDrag(at) }
        case .dragging:
            if held { follow(at, now); releasedAt = nil }
            drag(at, held, now)
        case .letGo: settle(now)
        }
        if hintUntil > 0, now > hintUntil { hint(nil) }
        if now - drawn > 0.025 { draw() }
        if phase == .idle, heist.done { rest() }
    }

    // MARK: Out of the menu bar

    private var lookout: Lookout?
    /// What the rabbit is over, and the page that told something last and when.
    private var over: (page: Lookout.Page, thing: Lookout.Thing)?, told: Lookout.Page?, toldAt = 0.0
    /// The pages that have told anything at all. The others aren't there yet, or can't be read.
    private var telling: Set<Lookout.Page> = []
    private var pictures: [String: CGImage] = [:]
    /// It has been over something it can take.
    private var seen = false, lookedAt = 0.0
    /// Where the menu bar ends on the icon's screen, counted from the top.
    private var bar: CGFloat = 0

    private func comeLoose(_ at: NSPoint) {
        guard let screen = screen(at: start), let lookout else { return click() }
        phase = .loose
        (over, telling, pictures, seen, release, verdict, early) = (nil, [], [:], false, nil, nil, nil)
        (unreadable, silent) = ([], [])
        (releasedAt, goingUp, lookedAt, hintUntil) = (nil, false, CACurrentMediaTime(), 0)
        top = screen.frame.maxY - max(24, screen.frame.maxY - screen.visibleFrame.maxY)
        bar = screen.bar
        item.button?.highlight(false)
        icon.leave()
        heist.begin(icon: middle(near: start), bar: bar, pointer: NSScreen.place(at))
        lookout.heard = { [weak self, weak lookout] page, news in
            guard let self, self.lookout === lookout else { return }
            self.hear(page, news)
        }
        lookout.begin()
    }

    private func follow(_ at: NSPoint, _ now: Double) {
        let place = NSScreen.place(at)
        lookout?.pointer(place)
        if now - lookedAt > 0.4 {
            lookedAt = now
            lookout?.look()
        }
        // The pages tell at least every 60 ms. One that doesn't is busy, or the pointer has left it.
        if let thing = over?.thing, !thing.box.contains(place), now - toldAt > 0.12 { put(nil) }
        speak(place)
    }

    private func speak(_ place: CGPoint) {
        guard place.y > bar + 30 else { return heist.say(nil) }
        if let thing = over?.thing { return heist.say("Let go to grab the \(thing.kind)") }
        let window = lookout?.window(at: place), page = safari(window)
        heist.light(page)
        if page != nil {
            seen = true
            return heist.say("Let go to grab this page")
        }
        if let app = window?.app, let browser = needsExtension(app) { return heist.say("Let go to set up \(browser.name)") }
        heist.say(seen ? "Nothing to grab here" : "Drop me on a picture or video", quiet: seen)
    }

    /// Safari doesn't say what the rabbit is over, only which page it shows. So it's all of the window in front.
    private func safari(_ window: Lookout.Window?) -> Heist.Target? {
        guard let window, BrowserBridge.browser(window.app)?.family == .safari,
              lookout?.windows.first(where: { $0.app == window.app })?.frame == window.frame else { return nil }
        return Heist.Target(key: "safari", box: window.frame, round: 12, note: "IOU 1 page", symbol: "safari")
    }

    private func needsExtension(_ app: String) -> BrowserBridge.Browser? {
        guard let browser = BrowserBridge.browser(app), browser.family != .safari, BrowserBridge.connected(app) == false,
              !telling.contains(where: { $0.browser == app }) else { return nil }
        return browser
    }

    private func put(_ now: (Lookout.Page, Lookout.Thing)?) {
        over = now
        if now != nil { seen = true }
        heist.light(now.map { target($0.1) })
    }

    /// A page is full of small signs, and the rabbit goes over many of them on its way. They light up when it stops there.
    private func passing(_ thing: Lookout.Thing) -> Bool {
        min(thing.box.width, thing.box.height) < 48 && lookout?.speed ?? 0 > 200
    }

    private func target(_ thing: Lookout.Thing) -> Heist.Target {
        let symbols = ["video": "play.fill", "sound": "waveform", "post": "text.below.photo"]
        return Heist.Target(key: thing.key, box: thing.box, round: thing.round, behind: thing.behind, note: "IOU 1 \(thing.kind)",
                            symbol: symbols[thing.kind] ?? "photo")
    }

    private func hear(_ page: Lookout.Page, _ news: Lookout.News) {
        switch news {
        case .here: telling.insert(page)
        case .picture(let key, let picture):
            pictures[key] = picture
            if taken == key { heist.give(picture) }
        case .out: if over?.page == page, phase != .letGo { put(nil) }
        case .over(let thing, let final):
            telling.insert(page)
            if phase == .letGo {
                if final { decide(page, thing) }
            } else if phase != .idle {
                (told, toldAt) = (page, CACurrentMediaTime())
                if final { early = (page, thing) }
                let thing = thing.flatMap { passing($0) ? nil : $0 }
                if thing != nil || over?.page == page { put(thing.map { (page, $0) }) }
            }
        case .unreadable(let frame):
            unreadable.append((page.browser, frame))
        case .noAccess:
            silent.insert(page.browser)
        }
    }
    /// The windows with a page nobody may read, and the browsers that can't be asked.
    private var unreadable: [(browser: String, frame: CGRect?)] = [], silent: Set<String> = []

    // MARK: The drag

    /// A real drag has to start in a window of our own, with a press in it. The icon's isn't in macOS 27, so a small one
    /// that can't be seen is put under the pointer, and told that the pointer moved there.
    private func beginDrag(_ at: NSPoint) {
        let box = NSPanel(contentRect: NSRect(x: at.x - 20, y: at.y - 20, width: 40, height: 40),
                          styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
        box.level = .popUpMenu
        box.isOpaque = false
        box.backgroundColor = NSColor(white: 0, alpha: 0.01)
        box.hasShadow = false
        box.isReleasedWhenClosed = false
        box.hidesOnDeactivate = false
        box.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .ignoresCycle]
        let view = NSView(frame: NSRect(x: 0, y: 0, width: 40, height: 40))
        box.contentView = view
        box.orderFrontRegardless()
        source = box
        guard let event = mouse(.leftMouseDragged, at) else { return }
        // A kind of its own, with nothing in it, so nothing else takes it. Each browser has its name for what a page may
        // see. Aside has given it another one than Chromium's, and Firefox looks at nothing else that is empty.
        let data = NSPasteboardItem()
        for owner in ["org.chromium", "at.studio.AsideBrowser"] {
            data.setData(Pull.chromium("application/x-grabbit", "1"), forType: .init(owner + ".web-custom-data"))
        }
        data.setData(Data(), forType: .init("org.mozilla.MozillaWildcard"))
        let thing = NSDraggingItem(pasteboardWriter: data)
        // The rabbit on the rope is what is seen.
        thing.setDraggingFrame(NSRect(x: 20, y: 20, width: 1, height: 1), contents: NSImage(size: NSSize(width: 1, height: 1)))
        phase = .dragging
        (releasedAt, lastY) = (nil, at.y)
        view.beginDraggingSession(with: [thing], event: event, source: self).animatesToStartingPositionsOnCancelOrFail = false
    }
    private var source: NSPanel?, releasedAt: Double?, lastY: CGFloat = 0
    /// macOS doesn't tell the drag where the pointer is, so it's told here. And the rabbit is on its way up again.
    private var feeding = false, goingUp = false

    /// What Chromium keeps a page's own kinds of data in: how many, then each kind and its text as UTF-16, padded to 4 bytes.
    static func chromium(_ kind: String, _ value: String) -> Data {
        var body = Data()
        func number(_ n: Int) { withUnsafeBytes(of: UInt32(n).littleEndian) { body.append(contentsOf: $0) } }
        number(1)
        for text in [kind, value] {
            let units = Array(text.utf16)
            number(units.count)
            for unit in units { withUnsafeBytes(of: unit.littleEndian) { body.append(contentsOf: $0) } }
            while body.count % 4 != 0 { body.append(0) }
        }
        return withUnsafeBytes(of: UInt32(body.count).littleEndian) { Data($0) } + body
    }

    private func mouse(_ type: NSEvent.EventType, _ at: NSPoint) -> NSEvent? {
        guard let source else { return nil }
        return NSEvent.mouseEvent(with: type, location: NSPoint(x: at.x - source.frame.minX, y: at.y - source.frame.minY), modifierFlags: [],
                                  timestamp: ProcessInfo.processInfo.systemUptime, windowNumber: source.windowNumber, context: nil,
                                  eventNumber: 0, clickCount: 1, pressure: type == .leftMouseUp ? 0 : 1)
    }

    /// The drag listens to the app's own queue, so that is where it hears this.
    private func feed(_ type: NSEvent.EventType, _ at: NSPoint) { mouse(type, at).map { NSApp.postEvent($0, atStart: false) } }

    private func drag(_ at: NSPoint, _ held: Bool, _ now: Double) {
        if feeding {
            // Esc goes to the app in front, so it's looked up. And in macOS 27 a drag that comes up to the menu bar opens
            // Mission Control, so it's over before that. The rabbit still hangs there, and can go down again.
            let soon = at.y + max(0, at.y - lastY) * 14  // In a tenth of a second.
            let escape = CGEventSource.keyState(.combinedSessionState, key: 53)
            if escape || soon > top - 12 {
                (feeding, goingUp) = (false, !escape)
                let far = NSPoint(x: (NSScreen.screens.map(\.frame.minX).min() ?? 0) - 9000, y: -9000)
                feed(.leftMouseDragged, far)
                feed(.leftMouseUp, far)
            } else { feed(held ? .leftMouseDragged : .leftMouseUp, at) }
        }
        lastY = at.y
        // macOS says when the drag is over. If it doesn't, the rabbit mustn't be left hanging.
        guard !held else { return }
        if releasedAt == nil { releasedAt = now } else if now - releasedAt! > 2 { ended(at, taken: false) }
    }

    /// Not a copy, since macOS puts a green plus on the pointer for that, right in the rabbit's face. Firefox answers
    /// generic for a move.
    func draggingSession(_ session: NSDraggingSession, sourceOperationMaskFor context: NSDraggingContext) -> NSDragOperation { [.move, .generic] }
    func ignoreModifierKeys(for session: NSDraggingSession) -> Bool { true }
    /// Otherwise it would be let go in there.
    func draggingSession(_ session: NSDraggingSession, willBeginAt screenPoint: NSPoint) { source?.ignoresMouseEvents = true }
    func draggingSession(_ session: NSDraggingSession, endedAt screenPoint: NSPoint, operation: NSDragOperation) {
        guard phase == .dragging else { return }
        if goingUp {
            (goingUp, feeding, releasedAt) = (false, true, nil)
            source?.orderOut(nil)
            source = nil
            phase = .loose
            return
        }
        let now = NSEvent.mouseLocation
        ended(hypot(now.x - screenPoint.x, now.y - screenPoint.y) < 200 ? screenPoint : now, taken: operation != [])
    }

    private func ended(_ at: NSPoint, taken: Bool) {
        source?.orderOut(nil)
        source = nil
        // Esc, while the button is still down.
        if NSEvent.pressedMouseButtons & 1 != 0 { giveUp() } else { letGo(at, taken: taken) }
    }

    // MARK: Let go

    /// Where, over which window and when. taken: the page has it, and tells where that was. If not, it has been asked.
    private var release: (at: CGPoint, window: Lookout.Window?, since: Double, taken: Bool, asked: Bool)?
    /// What to say when it's back without anything.
    private var verdict: (() -> Void)?
    /// The page can say what it got before macOS has said that the drag is over.
    private var early: (page: Lookout.Page, thing: Lookout.Thing?)?
    /// The key of what it is running off with.
    private var taken = ""

    private func letGo(_ at: NSPoint, taken: Bool) {
        let place = NSScreen.place(at), now = CACurrentMediaTime()
        lastAt = now
        // A click that slipped a little.
        if frame.contains(at), now - pressedAt < 0.4 { giveUp(); return openMenu() }
        guard place.y > bar + (over == nil ? 30 : 8) else { return giveUp() }
        phase = .letGo
        self.taken = ""
        heist.pointer = place
        heist.say(nil)
        heist.wait()
        lookout?.look()
        var window = lookout?.window(at: place)
        // Other apps can have something over everything that can't be seen. The page knows better.
        if let told, now - toldAt < 0.3, told.browser != window?.app {
            window = lookout?.windows.first { $0.app == told.browser && $0.frame.contains(place) } ?? window
        }
        release = (place, window, now, taken, false)
        if let early { decide(early.page, early.thing) } else { settle(now) }
    }

    /// Up again. Nothing happened.
    private func giveUp() {
        phase = .idle
        lastAt = CACurrentMediaTime()
        lookout?.end()
        lookout = nil
        heist.up()
    }

    /// Waits for the page to say what is there, and gives up when it can't.
    private func settle(_ now: Double) {
        guard let it = release, let lookout else { return giveUp() }
        let long = now - it.since, app = it.window?.app ?? ""
        if let page = safari(it.window) { return steal(page, nil) { app } }
        if app == Lookout.aside || BrowserBridge.browser(app)?.family == .chromium || BrowserBridge.browser(app)?.family == .firefox, let window = it.window {
            if !it.asked, !it.taken || long > 0.08 {
                release?.asked = true
                lookout.place(it.at, in: window, dots: NSScreen.screens.first { NSScreen.place($0.frame).contains(it.at) }?.backingScaleFactor ?? 2)
            }
            if silent.contains(app), !telling.contains(where: { $0.browser == app }) { return empty { [answered] in answered(app, .noAnswer) } }
            if unreadable.contains(where: { $0.browser == app && ($0.frame.map { near($0, window.frame) } ?? !telling.contains { $0.browser == app }) }) {
                return empty { [answered] in answered(app, .unreadable) }
            }
            if needsExtension(app) != nil {
                // Nothing went wrong, so it doesn't shake its head.
                verdict = { [answered] in answered(app, .needsExtension) }
                return giveUp()
            }
            if long > 2.5 { empty { [answered] in answered(app, .busy(nil)) } }
        } else if !it.taken || long > 0.3 {
            empty(lost)
        }
    }

    private func near(_ a: CGRect, _ b: CGRect) -> Bool {
        abs(a.minX - b.minX) < 4 && abs(a.minY - b.minY) < 4 && abs(a.width - b.width) < 4 && abs(a.height - b.height) < 4
    }

    /// The page has said what is there.
    private func decide(_ page: Lookout.Page, _ thing: Lookout.Thing?) {
        guard let it = release, it.taken || page.browser == it.window?.app else { return }
        guard let thing, let lookout else { return empty { [answered] in answered(page.browser, .nothing) } }
        steal(target(thing), pictures[thing.key]) { page.browser }
        lookout.take(page) { [answered] outcome in
            lookout.end()
            answered(page.browser, outcome)
        }
    }

    private func steal(_ target: Heist.Target, _ picture: CGImage?, _ browser: () -> String) {
        phase = .idle
        (release, taken) = (nil, target.key)
        lastAt = CACurrentMediaTime()
        heist.steal(target, picture: picture, patience: target.key == "safari" ? 0 : 0.35)
        UserDefaults.standard.set(UserDefaults.standard.integer(forKey: Pull.times) + 1, forKey: Pull.times)
        asking(browser())
        // The empty place is only where it was until someone moves the page.
        quiet = quiet ?? NSEvent.addGlobalMonitorForEvents(matching: [.scrollWheel, .leftMouseDown, .rightMouseDown, .magnify, .swipe]) { [weak self] _ in
            self?.heist.forget()
        }
        guard target.key == "safari" else { return }
        let app = browser()
        lookout?.end()
        lookout = nil
        // Everything stands still while Safari is asked, so not before the rabbit is home.
        DispatchQueue.main.asyncAfter(deadline: .now() + 1.5) { [answered] in
            answered(app, BrowserBridge.pageAddress(of: app).map { .page($0) } ?? .noAnswer)
        }
    }
    private var quiet: Any?

    private func empty(_ verdict: @escaping () -> Void) {
        phase = .idle
        (release, lastAt) = (nil, CACurrentMediaTime())
        lookout?.end()
        lookout = nil
        self.verdict = verdict
        heist.comeBackEmpty()
    }

    /// The rabbit is in the menu bar again.
    private func landed(_ full: Bool) {
        icon.comeHome(hop: full)
        let verdict = verdict
        self.verdict = nil
        verdict?()
    }

    /// A few words by the icon, about how it went. Long enough to read them.
    func say(_ text: String) { hint(text, for: max(2.4, Double(text.count) / 14)) }

    /// Before Grabbit quits.
    func stop() {
        lookout?.end()
        lookout = nil
    }
}

/// Lies over the icon and takes the press, before the button starts to follow the mouse on its own.
private final class Grip: NSView {
    weak var pull: Pull?
    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }
    override func mouseDown(with event: NSEvent) { pull?.press(event) }
    override func rightMouseDown(with event: NSEvent) { pull?.openMenu() }
    override func mouseEntered(with event: NSEvent) { pull?.hover(true) }
    override func mouseExited(with event: NSEvent) { pull?.hover(false) }
    override func updateTrackingAreas() {
        super.updateTrackingAreas()
        trackingAreas.forEach(removeTrackingArea)
        addTrackingArea(NSTrackingArea(rect: .zero, options: [.mouseEnteredAndExited, .activeAlways, .inVisibleRect], owner: self))
    }
}
