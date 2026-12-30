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
    var lost: (_ app: String) -> Void = { _ in }
    /// The icon is pressed: the rabbit comes out, or the menu opens.
    var pressed: () -> Void = {}

    /// loose: out of the menu bar, but not a drag yet. letGo: until the page has said what is there.
    private enum Phase { case idle, pressed, loose, dragging, letGo }
    private var phase = Phase.idle
    private let item: NSStatusItem, menu: NSMenu, icon: MenuBarRabbit, aside: URL, script: (String) -> String?
    private let heist = Heist()

    /// Where and when the icon was pressed, and the last time something came of a press.
    private var start = NSPoint.zero, pressedAt = 0.0, lastAt = -1.0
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
        // There a press is also heard as one in another app, and sooner. This needs no permission.
        if Pull.keptByMacOS {
            NSEvent.addGlobalMonitorForEvents(matching: [.leftMouseDown, .rightMouseDown]) { [weak self] event in self?.pressedElsewhere(event) }
        }
    }

    /// In macOS 27 the menu bar belongs to someone else.
    private static let keptByMacOS = ProcessInfo.processInfo.isOperatingSystemAtLeast(OperatingSystemVersion(majorVersion: 27, minorVersion: 0, patchVersion: 0))

    // MARK: The icon

    /// The icon's place on the screen. With several screens it's in each of their menu bars, and macOS only tells about the
    /// one in use. Mostly a press in another one takes that into use, a moment later.
    var frame: NSRect {
        guard let button = item.button, let window = button.window else { return .zero }
        return window.convertToScreen(button.convert(button.bounds, to: nil))
    }

    /// The rabbit is out of the menu bar, or on its way.
    var isAway: Bool { phase != .idle || heist.act != .home }

    /// The one that was pressed there. They are all as far from the right.
    private func frame(near point: NSPoint?) -> NSRect {
        var frame = frame
        guard let point, let there = screen(at: point), let here = screen(at: NSPoint(x: frame.midX, y: frame.midY)) else { return frame }
        let near = { abs(frame.midX - point.x) <= 30 }
        if here.frame == there.frame, near(), abs(frame.midY - point.y) <= 30 { return frame }
        frame.origin.x += there.frame.maxX - here.frame.maxX
        if !near() { frame.origin.x = point.x - frame.width / 2 }
        let bar = there.bar - NSScreen.place(there.frame).minY
        frame.origin.y = there.frame.maxY - (bar + frame.height) / 2
        return frame
    }

    /// The middle of the rabbit there.
    private func middle(near point: NSPoint?) -> CGPoint {
        let frame = frame(near: point)
        return NSScreen.place(NSPoint(x: frame.midX, y: frame.midY))
    }

    private func screen(at point: NSPoint) -> NSScreen? {
        NSScreen.screens.first { NSMouseInRect(point, $0.frame, false) } ?? item.button?.window?.screen ?? NSScreen.main
    }

    /// With the keyboard, or by VoiceOver.
    @objc private func performed() {
        if phase == .idle, NSEvent.pressedMouseButtons & 1 == 0, CACurrentMediaTime() - lastAt > 0.5 { openMenu() }
    }

    private func pressedElsewhere(_ event: NSEvent) {
        moveOn(event)
        let at = NSEvent.mouseLocation
        guard phase == .idle, frame.insetBy(dx: -2, dy: -4).contains(at), Lookout.menuBar(at: NSScreen.place(at)) else { return }
        if event.type == .rightMouseDown { openMenu(at) } else { press(event) }
    }

    /// Whoever presses something else isn't waiting for a page that is busy any more.
    private func moveOn(_ event: NSEvent) {
        if phase == .letGo, let release, event.timestamp > release.since { giveUp() }
    }

    fileprivate func press(_ event: NSEvent) {
        moveOn(event)
        let now = CACurrentMediaTime(), held = NSEvent.pressedMouseButtons & 1 != 0
        // ⌘ is macOS's own way to move the icons.
        guard phase == .idle, !NSEvent.modifierFlags.contains(.command) else { return }
        // The one that closed the menu, or one that macOS hands over long after.
        guard event.timestamp > menuClosedAt, held || now - lastAt > 0.5 else { return }
        if NSEvent.modifierFlags.contains(.control) { return openMenu(NSEvent.mouseLocation) }
        phase = .pressed
        pressed()
        (start, pressedAt, feeding) = (NSEvent.mouseLocation, now, Pull.keptByMacOS)
        lookout = Lookout(aside: aside, script: script)
        item.button?.highlight(true)
        run()
    }

    private func click() {
        phase = .idle
        lookout?.end()
        lookout = nil
        openMenu(start)
    }

    private var menuClosedAt = 0.0
    /// point is where the icon was pressed.
    fileprivate func openMenu(_ point: NSPoint? = nil) {
        lastAt = CACurrentMediaTime()
        pressed()
        item.button?.highlight(false)
        icon.peek(false)
        hint(nil)
        whenThere(point) { [self] there in
            // It stays here until the menu is closed. In a timer or on the main queue, that would hold up the others there.
            RunLoop.main.perform(inModes: [.common]) { [self] in
                if there {
                    item.menu = menu
                    item.button?.performClick(nil)
                    item.menu = nil
                } else if let point, let bar = screen(at: point)?.bar {
                    // In the same place as the item would have put it.
                    let corner = NSScreen.place(NSPoint(x: frame(near: point).minX - 4, y: bar + 5))
                    item.button?.highlight(true)
                    menu.popUp(positioning: nil, at: corner, in: nil)
                    item.button?.highlight(false)
                }
            }
        }
    }

    /// The item opens the menu where it is. A press on another screen has yet to bring it there, and now and then macOS takes
    /// it back at once.
    private func whenThere(_ point: NSPoint?, tries: Int = 8, _ act: @escaping (Bool) -> Void) {
        guard let point, screen(at: point)?.frame != screen(at: NSPoint(x: frame.midX, y: frame.midY))?.frame else { return act(true) }
        guard tries > 0 else { return act(false) }
        let timer = Timer(timeInterval: 0.01, repeats: false) { [weak self] _ in self?.whenThere(point, tries: tries - 1, act) }
        RunLoop.main.add(timer, forMode: .common)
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
        if text != nil || clock != nil { run() }
    }
    private var hintUntil = 0.0

    // MARK: The clock

    /// Runs from the icon is pressed until there is nothing left to see.
    private func run() {
        guard clock == nil else { clock?.fireDate = Date(); return }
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
            // Up is only possible with another screen above.
            else if start.y - at.y >= 4 || abs(at.x - start.x) > 14 || at.y - start.y > 40 { comeLoose(at) }
            else if now - pressedAt > 0.3, hintUntil == 0 { icon.peek(true); hint("Pull me down") }
        case .loose:
            follow(at, now)
            if !held { letGo(at, taken: false) }
            // Not before it's well out of the menu bar: macOS can open Mission Control for a drag along the top.
            else if below(NSScreen.place(at)) > 30 { beginDrag(at) }
        case .dragging:
            if held { follow(at, now); releasedAt = nil }
            drag(at, held, now)
        case .letGo: settle(now)
        }
        if hintUntil > 0, now > hintUntil { hint(nil) }
        if now - drawn > 0.025 { draw() }
        if phase == .idle, heist.done { return rest() }
        // Words can stay for as long as the pointer does. A look now and then is enough for them.
        let still = phase == .idle && heist.still
        if still { clock?.fireDate = Date().addingTimeInterval(0.25) }
        if #available(macOS 14, *) { (screenClock as? CADisplayLink)?.isPaused = still }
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

    /// How far below the menu bar that is, on the screen it's on.
    private func below(_ place: CGPoint) -> CGFloat { place.y - (heist.stages.first { $0.area.contains(place) }?.bar ?? bar) }

    private func comeLoose(_ at: NSPoint) {
        guard let screen = screen(at: start), let lookout else { return click() }
        phase = .loose
        (over, telling, pictures, seen, release, verdict, early) = (nil, [], [:], false, nil, nil, nil)
        (told, toldAt, unreadable, silent, knows) = (nil, 0, [:], [], [:])
        (releasedAt, goingUp, lookedAt, hintUntil) = (nil, false, CACurrentMediaTime(), 0)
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
        guard below(place) > 30 else { return heist.say(nil) }
        if let thing = over?.thing { return heist.say("Let go to grab " + (alone(thing) ? "this one" : "the \(thing.kind)")) }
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

    /// With "Save every picture in a post" off, it only takes the one it's over.
    private func alone(_ thing: Lookout.Thing) -> Bool { thing.kind == "post" && !Config.shared.wholePosts }

    private func target(_ thing: Lookout.Thing) -> Heist.Target {
        let symbols = ["video": "play.fill", "sound": "waveform", "post": "text.below.photo"]
        return Heist.Target(key: thing.key, box: thing.box, round: thing.round, behind: thing.behind, note: alone(thing) ? "IOU 1" : "IOU 1 \(thing.kind)",
                            symbol: symbols[thing.kind] ?? "photo")
    }

    private func hear(_ page: Lookout.Page, _ news: Lookout.News) {
        switch news {
        case .here:
            telling.insert(page)
            unreadable[page] = nil
        case .picture(let key, let picture):
            pictures[key] = picture
            if taken == key { heist.give(picture) }
        case .out:
            if told == page { told = nil }
            if over?.page == page, phase != .letGo { put(nil) }
        case .over(let thing, let final):
            telling.insert(page)
            if phase == .letGo {
                if final { release?.last == true ? early = (page, thing) : decide(page, thing) }
            } else if phase != .idle {
                (told, toldAt) = (page, CACurrentMediaTime())
                // Another page has the pointer now, so it wasn't let go in the first one.
                if final { (early, earlyAt) = ((page, thing), toldAt) } else if early?.page != page { early = nil }
                let thing = thing.flatMap { passing($0) ? nil : $0 }
                if thing != nil || over?.page == page { put(thing.map { (page, $0) }) }
            }
        case .unreadable(let frame):
            unreadable.updateValue(frame, forKey: page)
        case .noAccess:
            silent.insert(page.browser)
        case .window(let known):
            // The last answer from each extension is the one that counts.
            knows = knows.filter { ($0.key.browser, $0.key.host) != (page.browser, page.host) }
            knows[page] = known
        }
    }
    /// The pages nobody may read, and their windows if the browser said which, and the browsers that can't be asked.
    private var unreadable: [Lookout.Page: CGRect?] = [:], silent: Set<String> = []
    /// Whether the window it was let go in is one of theirs, as each profile's extension says, and then the page there.
    private var knows: [Lookout.Page: Bool] = [:]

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
        // By now macOS may have told where the icon is.
        heist.tie(to: middle(near: start))
        // The rabbit on the rope is what is seen.
        thing.setDraggingFrame(NSRect(x: 20, y: 20, width: 1, height: 1), contents: NSImage(size: NSSize(width: 1, height: 1)))
        phase = .dragging
        (releasedAt, lastY) = (nil, NSScreen.place(at).y)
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
            let place = NSScreen.place(at), soon = below(place) - max(0, lastY - place.y) * 14  // In a tenth of a second.
            let escape = CGEventSource.keyState(.combinedSessionState, key: 53)
            if escape || soon < 12 {
                (feeding, goingUp) = (false, !escape)
                let far = NSPoint(x: (NSScreen.screens.map(\.frame.minX).min() ?? 0) - 9000, y: -9000)
                feed(.leftMouseDragged, far)
                feed(.leftMouseUp, far)
            } else { feed(held ? .leftMouseDragged : .leftMouseUp, at) }
        }
        lastY = NSScreen.place(at).y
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
    private var release: (at: CGPoint, window: Lookout.Window?, since: Double, taken: Bool, asked: Bool, last: Bool)?
    /// What to say when it's back without anything.
    private var verdict: (() -> Void)?
    /// The page can say what it got before macOS has said that the drag is over.
    private var early: (page: Lookout.Page, thing: Lookout.Thing?)?, earlyAt = 0.0
    /// The key of what it is running off with.
    private var taken = ""

    private func letGo(_ at: NSPoint, taken: Bool) {
        let place = NSScreen.place(at), now = CACurrentMediaTime()
        lastAt = now
        // A click that slipped a little.
        if frame.contains(at), now - pressedAt < 0.4 { giveUp(); return openMenu(at) }
        guard below(place) > (over == nil ? 30 : 8) else { return giveUp() }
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
        release = (place, window, now, taken, false, false)
        quiet = quiet ?? NSEvent.addGlobalMonitorForEvents(matching: [.scrollWheel, .leftMouseDown, .rightMouseDown, .magnify, .swipe]) { [weak self] event in
            if event.type == .leftMouseDown || event.type == .rightMouseDown { self?.moveOn(event) }
            // The empty place is only where it was until someone moves the page.
            self?.heist.forget()
        }
        // It comes at the same moment, if it's true.
        if let early, now - earlyAt < 1 { decide(early.page, early.thing) } else { settle(now) }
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
        if it.last { return }
        let long = now - it.since, app = it.window?.app ?? ""
        if let page = safari(it.window) { return steal(page, nil) { app } }
        if app == Lookout.aside || BrowserBridge.browser(app)?.family == .chromium || BrowserBridge.browser(app)?.family == .firefox, let window = it.window {
            if !it.asked, !it.taken || long > 0.08 {
                release?.asked = true
                lookout.place(it.at, in: window, dots: NSScreen.screens.first { NSScreen.place($0.frame).contains(it.at) }?.backingScaleFactor ?? 2)
            }
            if long > 0.3, !BrowserBridge.runs(app) { return empty { [answered] in answered(app, .closed(tab: false)) } }
            if silent.contains(app), !telling.contains(where: { $0.browser == app }) { return empty { [answered] in answered(app, .noAnswer) } }
            let theirs = knows.filter { $0.key.browser == app }, there = theirs.first { $0.value }?.key
            // Nobody may read the page there. Another window can be in the very same place, so what counts is the page that
            // told last, or else the one the browser says is there. Only when it says nothing, the place has to do.
            let shut = (told?.browser == app ? told : there).map { unreadable.keys.contains($0) } ?? (long > 0.3 && unreadable.contains { page, frame in
                page.browser == app && (frame.map { Lookout.near($0, window.frame) } ?? !telling.contains { $0.browser == app })
            })
            if shut { return empty { [answered] in answered(app, .unreadable) } }
            // A private window. There can be one the browser does tell about right behind it, and that isn't what was meant.
            // taken says nothing here: Chrome says so in a private window too, where nobody took it.
            if long > 0.3, told?.browser != app, !theirs.isEmpty, there == nil {
                return empty { [answered, lost] in window.floats ? lost(app) : answered(app, .hidden) }
            }
            if needsExtension(app) != nil {
                // Nothing went wrong, so it doesn't shake its head.
                verdict = { [answered] in answered(app, .needsExtension) }
                return giveUp()
            }
            // The page is busy. The browser can wait for it, and otherwise knows the address, as with the shortcut. With more
            // windows, the only page that has told anything can be in another one.
            let alone = lookout.windows.filter { $0.app == app }.count == 1, pages = telling.filter { $0.browser == app }
            if long > 1, let page = told?.browser == app ? told : there ?? (alone && pages.count == 1 ? pages.first : nil) {
                return askAnyway(page, most: 5)
            }
            if long > 5 { empty { [answered] in answered(app, .busy(nil)) } }
        } else if !it.taken || long > 0.3 {
            empty { [lost] in lost(app) }
        }
    }

    /// The page has said what is there.
    private func decide(_ page: Lookout.Page, _ thing: Lookout.Thing?) {
        guard let it = release, let lookout, it.taken || page.browser == it.window?.app else { return }
        guard let thing else { return askAnyway(page) }
        steal(target(thing), pictures[thing.key]) { page.browser }
        lookout.take(page) { [weak self, answered] outcome in
            self?.hangUp(lookout, thing.key)
            answered(page.browser, outcome)
        }
    }

    /// The link is here. The browser can still be making the picture of it, and the rabbit waits a moment for that.
    private func hangUp(_ lookout: Lookout, _ key: String) {
        let left = pictures[key] == nil ? lastAt + Pull.patience - CACurrentMediaTime() : 0
        if left > 0 { DispatchQueue.main.asyncAfter(deadline: .now() + left) { lookout.end() } } else { lookout.end() }
    }
    private static let patience = 0.35

    /// What lights up is only a guess. The link is what counts, so that is asked for all the same: what the shortcut takes
    /// in a place, the rabbit takes too.
    private func askAnyway(_ page: Lookout.Page, most: Double = 10) {
        guard let at = release?.at, let lookout else { return giveUp() }
        release?.last = true
        early = nil
        lookout.take(page, most: most) { [weak self, weak lookout] outcome in
            guard let self, let lookout, self.lookout === lookout, phase == .letGo else { return }
            switch outcome {
            case .link:
                // By now the page may have said what it is. If not, it's a card from where the pointer was.
                let thing = early?.thing ?? over?.thing
                let card = Heist.Target(key: "anyway", box: CGRect(x: at.x - 60, y: at.y - 40, width: 120, height: 80), round: 6)
                steal(thing.map(target) ?? card, thing.flatMap { self.pictures[$0.key] }) { page.browser }
                thing.map { self.hangUp(lookout, $0.key) } ?? lookout.end()
                answered(page.browser, outcome)
            case .busy(.some):
                verdict = { [answered] in answered(page.browser, outcome) }
                giveUp()
            default: empty { [answered] in answered(page.browser, outcome) }
            }
        }
    }

    private func steal(_ target: Heist.Target, _ picture: CGImage?, _ browser: () -> String) {
        phase = .idle
        (release, taken) = (nil, target.key)
        lastAt = CACurrentMediaTime()
        heist.steal(target, picture: picture, patience: target.key == "safari" ? 0 : Pull.patience)
        UserDefaults.standard.set(UserDefaults.standard.integer(forKey: Pull.times) + 1, forKey: Pull.times)
        asking(browser())
        guard target.key == "safari" else { return }
        let app = browser()
        lookout?.end()
        lookout = nil
        // Asked at once, since there may be another page in a moment. What came of it is told when the rabbit is home.
        let home = DispatchTime.now() + 1.5
        BrowserBridge.page(of: app) { [answered] outcome in
            DispatchQueue.main.asyncAfter(deadline: home) { answered(app, outcome) }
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

    /// How far below the menu bar they go, as long as they are there. "Pull me down" comes and goes with the pointer, and doesn't count.
    var said: CGFloat { hintUntil > 0 && hintUntil < .infinity ? heist.tipped : 0 }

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
    override func rightMouseDown(with event: NSEvent) { pull?.openMenu(NSEvent.mouseLocation) }
    override func mouseEntered(with event: NSEvent) { pull?.hover(true) }
    override func mouseExited(with event: NSEvent) { pull?.hover(false) }
    override func updateTrackingAreas() {
        super.updateTrackingAreas()
        trackingAreas.forEach(removeTrackingArea)
        addTrackingArea(NSTrackingArea(rect: .zero, options: [.mouseEnteredAndExited, .activeAlways, .inVisibleRect], owner: self))
    }
}
