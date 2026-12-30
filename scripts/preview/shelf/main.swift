// Checks and draws the window for Save All Pictures, with a made-up page. Built and run by scripts/check-shelf.sh, with
// CFFIXED_USER_HOME set to an empty folder. Never shows a window.
//
//   shelf-check check | draw <output folder>
import AppKit

let part = CommandLine.arguments[1], out = URL(fileURLWithPath: CommandLine.arguments[2])
guard ProcessInfo.processInfo.environment["CFFIXED_USER_HOME"] != nil else { fatalError("Set CFFIXED_USER_HOME to an empty folder first.") }
NSApplication.shared.setActivationPolicy(.prohibited)
Rabbit.logo = { NSImage(contentsOfFile: "assets/appicon-1024.png") }
var said: [String] = []
SettingsWindow.shared.announce = { said.append($0) }

setvbuf(stdout, nil, _IOLBF, 0)
var failures = 0
func check(_ ok: Bool, _ what: String) {
    print((ok ? "ok    " : "FAIL  ") + what)
    if !ok { failures += 1 }
}
func wait(_ seconds: TimeInterval, until done: () -> Bool = { false }) {
    let end = Date().addingTimeInterval(seconds)
    while !done(), Date() < end { RunLoop.main.run(mode: .default, before: Date().addingTimeInterval(0.01)) }
}

// MARK: A made-up page

/// A hill, a sky and a sun. Or a word that can be seen through, or a thing in a shop.
func draw(_ width: Int, _ height: Int, _ number: Int, _ kind: String = "photo") -> CGImage {
    let context = CGContext(data: nil, width: width, height: height, bitsPerComponent: 8, bytesPerRow: 0, space: CGColorSpace(name: CGColorSpace.sRGB)!,
                            bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
    NSGraphicsContext.saveGraphicsState()
    defer { NSGraphicsContext.restoreGraphicsState() }
    NSGraphicsContext.current = NSGraphicsContext(cgContext: context, flipped: false)
    let w = CGFloat(width), h = CGFloat(height), hue = CGFloat(number * 37 % 100) / 100, all = NSRect(x: 0, y: 0, width: w, height: h)
    func colour(_ turn: CGFloat, _ s: CGFloat, _ b: CGFloat) -> NSColor {
        NSColor(hue: (hue + turn).truncatingRemainder(dividingBy: 1), saturation: s, brightness: b, alpha: 1)
    }
    if kind.hasSuffix("word") {
        let font = NSFont.systemFont(ofSize: h * 0.5, weight: .heavy)
        NSAttributedString(string: "Paper", attributes: [.font: font, .foregroundColor: kind == "white word" ? NSColor.white : .black]).draw(at: NSPoint(x: h * 0.2, y: h * 0.18))
    } else if kind == "thing" {
        NSColor.white.setFill()
        all.fill()
        let wide = 0.16 + CGFloat(number * 7 % 10) / 100, tall = 0.5 + CGFloat(number * 13 % 30) / 100
        let vase = NSBezierPath()
        vase.move(to: NSPoint(x: w * (0.5 - wide * 0.6), y: h * 0.12))
        vase.curve(to: NSPoint(x: w * 0.44, y: h * (0.12 + tall)), controlPoint1: NSPoint(x: w * (0.5 - wide * 1.8), y: h * 0.4), controlPoint2: NSPoint(x: w * 0.44, y: h * 0.5))
        vase.line(to: NSPoint(x: w * 0.56, y: h * (0.12 + tall)))
        vase.curve(to: NSPoint(x: w * (0.5 + wide * 0.6), y: h * 0.12), controlPoint1: NSPoint(x: w * 0.56, y: h * 0.5), controlPoint2: NSPoint(x: w * (0.5 + wide * 1.8), y: h * 0.4))
        NSGradient(colors: [colour(0, 0.45, 0.85), colour(0, 0.6, 0.5)])!.draw(in: vase, angle: 0)
    } else {
        NSGradient(colors: [colour(0, 0.5, 0.95), colour(0.12, 0.7, 0.45)])!.draw(in: all, angle: -90)
        colour(0.08, 0.3, 1).setFill()
        let sun = min(w, h) * 0.22
        NSBezierPath(ovalIn: NSRect(x: w * 0.62, y: h * 0.45, width: sun, height: sun)).fill()
        colour(0.5, 0.5, 0.25).setFill()
        let hill = NSBezierPath()
        hill.move(to: .zero)
        hill.line(to: NSPoint(x: 0, y: h * 0.3))
        hill.curve(to: NSPoint(x: w, y: h * 0.26), controlPoint1: NSPoint(x: w * 0.3, y: h * 0.5), controlPoint2: NSPoint(x: w * 0.6, y: h * 0.1))
        hill.line(to: NSPoint(x: w, y: 0))
        hill.fill()
    }
    return context.makeImage()!
}

final class Page: ShelfSource {
    enum Way { case now, late, backwards, none, never }
    var canScroll = true, way = Way.now
    private(set) var asked: [String] = [], closed = 0, stops = 0, scrolls = 0
    private(set) var held: [() -> Void] = []
    private var found: (([ShelfPicture]) -> Void)?, done: ((ShelfEnd) -> Void)?
    var image: (String) -> CGImage? = { entry in
        let size = entry.split(separator: "/").last!.split(separator: ".")[0].split(separator: "-").map(String.init)
        guard size.count > 2, let number = Int(size[0]), let w = Double(size[1]), let h = Double(size[2]) else { return nil }
        let scale = min(1, 420 / max(w, h))
        return draw(max(1, Int(w * scale)), max(1, Int(h * scale)), number, size.count > 3 ? size[3].replacingOccurrences(of: "_", with: " ") : "photo")
    }
    func small(_ entries: [String], each: @escaping (String, CGImage?) -> Void) {
        asked += entries
        let all = entries.map { entry in { [image] in each(entry, self.way == .none ? nil : image(entry)) } }
        switch way {
        case .now, .none: all.forEach { DispatchQueue.main.async(execute: $0) }
        case .late, .never: held += all
        case .backwards: all.reversed().forEach { DispatchQueue.main.async(execute: $0) }
        }
    }
    func letGo() {
        let all = held
        held = []
        all.forEach { $0() }
    }
    func scroll(found: @escaping ([ShelfPicture]) -> Void, done: @escaping (ShelfEnd) -> Void) {
        scrolls += 1
        (self.found, self.done) = (found, done)
    }
    func find(_ pictures: [ShelfPicture]) { found?(pictures) }
    func end(_ why: ShelfEnd = .bottom) {
        canScroll = why == .stopped || why == .hidden
        done?(why)
    }
    func stopScrolling() { stops += 1; done?(.stopped) }
    func close() { closed += 1 }
}

func picture(_ number: Int, _ width: Int, _ height: Int, _ kind: String = "photo", known: Bool = true, says: String = "") -> ShelfPicture {
    ShelfPicture(entry: "https://example.com/pictures/\(number)-\(width)-\(height)-\(kind.replacingOccurrences(of: " ", with: "_")).jpg" + says,
                 width: known ? width : nil, height: known ? height : nil)
}
let sizes = [(1600, 1200), (1200, 800), (800, 1200), (1080, 1080), (320, 240), (2400, 700), (1200, 675), (240, 240), (900, 1350), (1920, 1080), (1400, 1050)]
func many(_ count: Int, from first: Int = 0) -> [ShelfPicture] {
    (first..<first + count).map { let size = sizes[$0 % sizes.count]; return picture($0, size.0, size.1, known: $0 % 13 != 6) }
}

let shelf = ShelfWindow()
let laptop = NSRect(x: 0, y: 65, width: 1280, height: 710)
shelf.room = NSRect(x: 0, y: 0, width: 1512, height: 900)
var answers: [[String]?] = [], opened = 0
@discardableResult
func open(_ pictures: [ShelfPicture], _ page: Page? = Page(), title: String = "The Paper – News from all over", address: String = "https://www.thepaper.example/front") -> Page? {
    opened += 1
    answers = []
    let own = opened
    shelf.prepare(BrowserBridge.Page(address: address, title: title, pictures: pictures), from: page, folder: "Grabbit") { if own == opened { answers.append($0) } }
    return page
}
var grid: ShelfGrid { shelf.grid }
var window: NSWindow { shelf.window! }
func entries(_ places: [Int]) -> [String] { places.map { grid.pictures[$0].entry } }
/// The places that are picked.
var picked: [Int] { grid.pictures.indices.filter { grid.picked.contains(grid.pictures[$0].entry) } }
/// The number on the button, and whether it says all.
var number: Int { Int(shelf.saveButton.title.split(separator: " ").last!)! }

func mouse(_ type: NSEvent.EventType, _ at: NSPoint, _ flags: NSEvent.ModifierFlags = []) {
    let event = NSEvent.mouseEvent(with: type, location: grid.convert(at, to: nil), modifierFlags: flags, timestamp: 0, windowNumber: window.windowNumber,
                                   context: nil, eventNumber: 0, clickCount: 1, pressure: 1)!
    switch type {
    case .leftMouseDown:
        // Whatever is there gets it, as when someone clicks.
        let hit = window.contentView!.hitTest(window.contentView!.convert(event.locationInWindow, from: nil))
        if hit !== grid { check(false, "a click at \(at) goes to the shelves, not \(String(describing: hit))") }
        grid.mouseDown(with: event)
    case .leftMouseDragged: grid.mouseDragged(with: event)
    case .mouseMoved: grid.mouseMoved(with: event)
    default: grid.mouseUp(with: event)
    }
}
func middle(_ place: Int) -> NSPoint { let box = grid.plan.slots[place].box; return NSPoint(x: box.midX, y: box.maxY - 20) }
func click(_ place: Int, _ flags: NSEvent.ModifierFlags = []) {
    if !grid.visibleRect.contains(middle(place)) { grid.scrollToVisible(grid.plan.slots[place].cell) }
    mouse(.leftMouseDown, middle(place), flags)
    mouse(.leftMouseUp, middle(place), flags)
}
func drag(_ points: [NSPoint]) {
    mouse(.leftMouseDown, points[0])
    points.dropFirst().forEach { mouse(.leftMouseDragged, $0) }
    mouse(.leftMouseUp, points.last!)
}
enum Key: UInt16 { case enter = 76, home = 115, back = 36, escape = 53, space = 49, left = 123, right = 124, down = 125, up = 126 }
func press(_ key: Key, _ flags: NSEvent.ModifierFlags = [], again: Bool = false) {
    let event = NSEvent.keyEvent(with: .keyDown, location: .zero, modifierFlags: flags, timestamp: 0, windowNumber: window.windowNumber, context: nil,
                                 characters: "", charactersIgnoringModifiers: "", isARepeat: again, keyCode: key.rawValue)!
    (window.firstResponder ?? window).keyDown(with: event)
}
func scroll(to y: CGFloat) {
    grid.scroll(NSPoint(x: 0, y: y))
    wait(0.001)
}

if part == "draw" { drawAll() } else { checkAll() }
exit(failures == 0 ? 0 : 1)

// MARK: Checks

func checkAll() {
    // All, with one press.
    open(many(43))
    check(shelf.saveButton.title == "Save All 43" && picked.isEmpty, "nothing is picked to begin with, and the button says \(shelf.saveButton.title)")
    check(window.title == "The Paper – News from all over" && window.subtitle == "thepaper.example  ·  They go in a new folder in Grabbit", "it says where they are from, and where they go: \(window.subtitle)")
    check(!window.isVisible && NSApp.windows.allSatisfy { !$0.isVisible }, "nothing is shown while this runs")
    let every = grid.pictures.map(\.entry)
    press(.back)
    check(answers == [every], "Return saves all 43, in the order of the page")
    press(.back)
    check(answers.count == 1, "and only once")

    // Three of 43, with four clicks.
    let page = open(many(43))!
    for place in [7, 2, 4] { click(place) }
    check(picked == [2, 4, 7] && shelf.saveButton.title == "Save 3", "three clicks pick three: \(picked), \(shelf.saveButton.title)")
    let three = entries([2, 4, 7])
    shelf.saveButton.performClick(nil)
    check(answers == [three] && page.closed == 1, "the fourth saves them in the order of the page, and lets go of the page")

    // Clicks.
    open(many(43))
    click(3); click(5); click(3)
    check(picked == [5], "a second click puts one back and leaves the others")
    press(.escape)
    click(3); click(10, .shift)
    check(picked == Array(3...10), "from one to another with ⇧: \(picked)")
    click(6, .shift)
    check(picked == Array(3...6), "too far, and ⇧ again: \(picked)")
    click(1, .shift)
    check(picked == Array(1...3), "and to the other side: \(picked)")
    NSApp.sendAction(#selector(NSResponder.selectAll(_:)), to: window.delegate, from: nil)
    check(picked.count == 43 && shelf.saveButton.title == "Save All 43", "⌘A picks all: \(shelf.saveButton.title)")
    click(4); click(8, .shift)
    check(picked.count == 38 && !picked.contains(6), "after one that was put back, ⇧ puts back too: \(picked.count)")
    press(.escape)
    check(picked.isEmpty && shelf.saveButton.title == "Save All 43" && shelf.isOpen, "Escape puts all back")
    let beside = NSPoint(x: 4, y: grid.visibleRect.minY + 4)
    mouse(.leftMouseDown, beside); mouse(.leftMouseUp, beside)
    check(picked.isEmpty, "a click beside them does nothing")
    press(.escape)
    check(answers == [nil] && !shelf.isOpen, "and once more closes it, with nothing")

    // Dragging.
    open(many(43))
    let slots = grid.plan.slots
    let last = slots.lastIndex { $0.row == 1 }!
    drag([NSPoint(x: 2, y: 2), NSPoint(x: 300, y: 90), NSPoint(x: slots[last].box.maxX, y: slots[last].box.maxY)])
    check(picked == Array(0...last), "a frame over two shelves takes all on them: \(picked)")
    drag([NSPoint(x: slots[1].box.midX, y: slots[1].box.maxY - 10), NSPoint(x: slots[2].box.midX, y: slots[2].box.maxY - 12)])
    check(!picked.contains(1) && !picked.contains(2) && picked.contains(0), "from one that is picked, it puts back: \(picked)")
    press(.escape)
    mouse(.leftMouseDown, middle(0)); mouse(.leftMouseDragged, middle(3)); mouse(.leftMouseDragged, middle(1)); mouse(.leftMouseUp, middle(1))
    check(picked == [0, 1], "a frame made smaller again lets go: \(picked)")
    press(.escape)
    let bottom = grid.visibleRect.maxY
    mouse(.leftMouseDown, NSPoint(x: 2, y: 2)); mouse(.leftMouseDragged, NSPoint(x: 500, y: bottom + 60))
    wait(5) { grid.visibleRect.maxY >= grid.bounds.maxY - 1 }
    check(grid.visibleRect.minY > 300, "it goes on past the edge: \(Int(grid.visibleRect.minY))")
    mouse(.leftMouseUp, NSPoint(x: 500, y: grid.visibleRect.maxY))
    check(picked.count > 25 && number == picked.count, "and takes those that come: \(picked.count)")
    let still = grid.visibleRect
    wait(0.2)
    check(grid.visibleRect == still, "and stops when it's let go")

    // Keys.
    open(many(43))
    press(.space)
    check(picked.isEmpty, "the first press only shows where it is")
    press(.space); press(.right); press(.right); press(.space)
    check(picked == [0, 2], "arrows and Space: \(picked)")
    press(.right, .shift); press(.right, .shift)
    check(picked == [0, 2, 3, 4], "⇧ and arrows: \(picked)")
    press(.left, .shift)
    check(picked == [0, 2, 3], "and back again: \(picked)")
    press(.escape)
    for _ in 0..<30 { press(.down) }
    press(.space)
    check(picked.first.map { grid.plan.slots[$0].row == grid.plan.boards.count - 1 } == true && grid.visibleRect.contains(grid.plan.slots[picked[0]].box), "down to the last shelf, in sight: \(picked)")
    for _ in 0..<30 { press(.up) }
    press(.space)
    check(picked.first.map { grid.plan.slots[$0].row == 0 } == true && grid.visibleRect.minY < 30, "and up to the first")
    window.makeFirstResponder(shelf.lookButton)
    press(.escape)
    check(shelf.isOpen && picked.isEmpty, "Escape puts back also when a button has the keyboard")
    window.makeFirstResponder(grid)
    press(.back, again: true)
    check(shelf.isOpen, "a Return that is held down from before saves nothing")
    press(.enter)
    check(answers.count == 1 && answers[0]?.count == 43, "Enter saves as well: \(answers.map { $0?.count ?? 0 })")

    // Small ones.
    open(many(43))
    let small = grid.pictures.filter(\.isSmall).count, unknown = grid.pictures.filter { $0.size == nil }.count
    check(shelf.smallButton.title == "Hide \(small) small" && !shelf.smallButton.isHidden && unknown > 0, "it says how many are small: \(shelf.smallButton.title)")
    let tiny = grid.pictures.firstIndex(where: \.isSmall)!
    click(tiny); click(0)
    shelf.smallButton.performClick(nil)
    check(grid.pictures.count == 43 - small && grid.pictures.filter { $0.size == nil }.count == unknown, "they are gone, and the ones nobody knows the size of are still there")
    check(shelf.saveButton.title == "Save 1" && shelf.toSave == entries([0]), "a small one that was picked isn't saved unseen: \(shelf.saveButton.title)")
    press(.escape)
    check(shelf.saveButton.title == "Save \(43 - small)", "without them: \(shelf.saveButton.title)")
    shelf.smallButton.performClick(nil)
    check(shelf.saveButton.title == "Save All 43", "and with them again: \(shelf.saveButton.title)")
    shelf.smallButton.performClick(nil)
    open(many(43))
    check(shelf.smallButton.state == .off && shelf.saveButton.title == "Save All 43", "the next page begins with all")
    open((0..<9).map { picture($0, 300, 200) })
    check(shelf.smallButton.isHidden, "nothing to hide where all are small")

    // More on the way down.
    for scrolled in [0, 700] as [CGFloat] {
        let page = open(many(43))!
        scroll(to: scrolled)
        let on = grid.plan.slots.firstIndex { $0.box.minY > scrolled }!
        click(on); click(on + 2)
        shelf.look()
        check(shelf.looking && shelf.lookButton.title == "Stop" && page.scrolls == 1, "the rabbit goes down the page")
        let before = grid.plan, seen = grid.visibleRect, chosen = grid.picked
        page.find(many(9, from: 43) + many(4))
        check(shelf.told.stringValue == "Looking… 9 more" && grid.pictures.count == 52, "new ones are counted, and those it had aren't: \(shelf.told.stringValue)")
        for number in 0..<20 { page.find([picture(100 + number, 500, 2000 - number * 90)]) }
        check(zip(before.slots, grid.plan.slots).allSatisfy { $0.cell == $1.cell && $0.box == $1.box } && grid.visibleRect == seen, "nothing that was there moves, from \(Int(scrolled))")
        check(grid.picked == chosen && shelf.saveButton.title == "Save 2", "and what is picked stays")
        press(.escape)
        check(shelf.saveButton.title == "Save All 72", "all are the new ones too: \(shelf.saveButton.title)")
        shelf.look()
        check(page.stops == 1 && !shelf.looking && shelf.lookButton.title == "Look for More" && shelf.told.stringValue == "Found 29 more", "it can be stopped: \(shelf.told.stringValue)")
        shelf.look()
        page.end()
        check(shelf.lookButton.isHidden && shelf.told.stringValue == "That’s the bottom of the page", "and when there is no more, it says so and is done")
        shelf.save()
        check(answers.count == 1 && answers[0]?.count == 72, "all are sent: \(answers.map { $0?.count ?? 0 })")
    }
    // It comes back with nothing. Only at the bottom that means that there is no more.
    for (why, says) in [(ShelfEnd.bottom, "That’s the bottom of the page"), (.gone, "The page isn’t open any more"), (.hidden, "Let the page show behind this window"), (.stopped, "No more so far")] {
        let page = open(many(9))!
        shelf.look(); page.end(why)
        check(shelf.told.stringValue == says && shelf.lookButton.isHidden != page.canScroll, "\(why): \(shelf.told.stringValue)")
        guard page.canScroll else { continue }
        shelf.look(); shelf.look()
        check(shelf.told.stringValue == "" && !shelf.lookButton.isHidden, "and someone who stops it knows that")
    }
    let few = open(many(2))!
    let large = grid.plan.slots[0].box.width
    shelf.look()
    let normal = grid.plan
    few.find(many(30, from: 2))
    check(large > normal.slots[0].box.width * 1.5 && grid.plan.slots[1].box == normal.slots[1].box, "few are large, and make room before more come: \(Int(large)) and \(Int(normal.slots[0].box.width))")
    shelf.save()
    few.find(many(5, from: 60)); few.end()
    check(answers.count == 1 && answers[0]?.count == 32 && few.stops == 1 && few.closed == 1, "saving while it looks stops it, and what comes after that is nothing")
    let quiet = Page()
    quiet.canScroll = false
    open(many(5), quiet)
    check(shelf.lookButton.isHidden, "no such button when the page can't be scrolled")

    // Small copies.
    let long = open(many(500))!
    wait(1) { grid.tiles.values.contains { $0.isWaiting } == false }
    check(long.asked.count < 60 && Set(long.asked).isSuperset(of: entries(Array(0..<8))), "only what is near is asked for: \(long.asked.count) of 500")
    check(long.asked.first == grid.pictures[0].entry, "and what can be seen first")
    scroll(to: grid.bounds.maxY - grid.visibleRect.height)
    wait(2) { long.asked.contains(grid.pictures[499].entry) }
    wait(2) { grid.tiles.values.contains { $0.isWaiting } == false }
    check(long.asked.count < 120 && !grid.tiles.values.contains { $0.isWaiting }, "at the end at once, without those on the way: \(long.asked.count)")
    let started = memory()
    var slowest = 0.0, most = 0, y: CGFloat = 0
    let flat = draw(420, 280, 3)
    long.image = { _ in flat }
    while y < grid.bounds.maxY {
        autoreleasepool {
            // Not by the clock on the wall, which also counts what other programs do.
            let now = clock_gettime_nsec_np(CLOCK_THREAD_CPUTIME_ID)
            grid.scroll(NSPoint(x: 0, y: y))
            grid.displayIfNeeded()
            slowest = max(slowest, Double(clock_gettime_nsec_np(CLOCK_THREAD_CPUTIME_ID) - now) / 1e9)
            most = max(most, grid.tiles.count)
            wait(0.004)
        }
        y += 60
    }
    wait(1)
    check(most < 60 && grid.subviews.count < 80, "never more than \(most) of them put up, with \(grid.subviews.count) views")
    check(slowest < 0.016, String(format: "the slowest step of scrolling through 500 took %.1f ms", slowest * 1000))
    check(memory() - started < 220, "and memory grew by \(memory() - started) MB")
    shelf.room = NSRect(x: 0, y: 0, width: 5120, height: 2800)
    let huge = open(many(500))!
    huge.image = { _ in flat }
    window.setContentSize(NSSize(width: 5000, height: 2700))
    for _ in 0..<10 where huge.asked.count <= 250 || grid.tiles.values.contains(where: { $0.isWaiting }) { wait(1) }
    wait(0.5)
    check(huge.asked.count == Set(huge.asked).count && huge.asked.count > 250 && !grid.tiles.values.contains { $0.isWaiting },
          "on a huge screen nothing is asked for twice, with \(grid.tiles.count) up and \(huge.asked.count) asked for")
    shelf.room = NSRect(x: 0, y: 0, width: 1512, height: 900)
    window.setContentSize(NSSize(width: 900, height: 640))
    UserDefaults.standard.removeObject(forKey: "NSWindow Frame GrabbitShelf")
    for way in [Page.Way.late, .backwards, .none, .never] {
        ShelfCopies.patience = way == .never ? 0.2 : 12
        let page = Page()
        page.way = way
        open(many(20), page)
        wait(0.3)
        if way == .late {
            check(grid.tiles.values.allSatisfy { $0.isWaiting && !$0.isGone }, "an empty place until it comes")
            page.letGo()
        }
        if way == .none || way == .never {
            check(grid.tiles.values.allSatisfy(\.isGone), "\(way == .none ? "one that can't be shown" : "one that never comes") says so")
            click(3)
            check(shelf.saveButton.title == "Save 1" && shelf.toSave == entries([3]), "and can be picked")
        }
        if way == .never { page.letGo(); wait(0.3) }
        if way != .none {
            wait(2) { !grid.tiles.values.contains { $0.isWaiting } }
            check(grid.tiles.allSatisfy { !$1.isWaiting && !$1.isGone && $1.shows == grid.copies.copy($0)?.image }, "each gets its own picture, \(way)")
        }
    }
    ShelfCopies.patience = 12

    // Every way out.
    let ways: [(String, () -> Void)] = [
        ("Escape", { press(.escape) }), ("⌘W and the red button", { window.performClose(nil) }), ("Save", { shelf.save() }),
        ("quitting Grabbit", { NotificationCenter.default.post(name: NSApplication.willTerminateNotification, object: NSApp) }),
        ("another page", { shelf.prepare(BrowserBridge.Page(address: "", title: "", pictures: many(3)), from: nil, folder: "Grabbit") { _ in } }),
    ]
    for (name, close) in ways {
        for looks in [false, true] {
            let page = Page()
            weak var old: ShelfGrid?
            autoreleasepool {
                open(many(43), page)
                old = grid
                if looks { shelf.look() }
                close()
            }
            check(answers.count == 1 && (answers[0] == nil) == (name != "Save") && page.closed == 1 && page.stops == (looks ? 1 : 0), "\(name) answers once\(looks ? " and stops the rabbit" : "")")
            page.find(many(5, from: 50)); page.end()
            NotificationCenter.default.post(name: NSApplication.willTerminateNotification, object: NSApp)
            window.performClose(nil)
            wait(0.02)
            check(answers.count == 1 && page.closed == 1 && old == nil, "and never again, and nothing is kept")
        }
    }
    check(window.title == "This page", "a page without a name or an address")
    open(many(4), nil)
    check(grid.tiles.values.allSatisfy(\.isGone) && shelf.lookButton.isHidden && shelf.saveButton.title == "Save All 4", "without a page to ask, they have their names")
    check(shelf.told.stringValue == "Reload Grabbit’s extension to see them" && shelf.told.toolTip != nil, "and it says what to do about that")
    press(.back)
    check(answers.count == 1 && answers[0]?.count == 4, "and can be saved")
    open(many(1))
    check(shelf.saveButton.title == "Save 1" && window.subtitle.contains("It goes in"), "one picture: \(shelf.saveButton.title)")
    open(many(520))
    check(shelf.saveButton.title == "Save First 500" && shelf.toSave.count == 500, "save.py takes 500, and the button says so: \(shelf.saveButton.title)")
    click(3)
    check(shelf.saveButton.title == "Save 1", "but one can be picked")
    open(many(3) + many(3))
    check(shelf.saveButton.title == "Save All 3", "the same one twice counts once")

    // Screens.
    shelf.room = laptop
    open(many(43))
    check(laptop.contains(window.frame) && window.frame.size == NSSize(width: 900, height: window.frame.height), "it fits on 1280 × 800: \(window.frame)")
    shelf.room = NSRect(x: 0, y: 0, width: 700, height: 420)
    open(many(43))
    check(shelf.room!.contains(window.frame), "and on a much smaller one: \(window.frame)")
    shelf.room = NSRect(x: 100, y: 100, width: 1920, height: 1080)
    open(many(43))
    check(window.frame.width == 900 && shelf.room!.contains(window.frame), "without that being remembered: \(window.frame)")
    window.setFrame(NSRect(x: 0, y: 0, width: 1300, height: 900), display: false)
    shelf.save()
    shelf.room = laptop
    open(many(43))
    check(laptop.contains(window.frame) && window.frame.width == 1280, "one made larger still fits: \(window.frame)")
    shelf.room = NSRect(x: 100, y: 100, width: 1920, height: 1080)
    open(many(43))
    check(window.frame.size == NSSize(width: 1300, height: 900), "and is as large as it was made, where there is room: \(window.frame)")
    let columns = grid.plan.slots.filter { $0.row == 1 }.count
    scroll(to: 800)
    let top = grid.plan.slots.firstIndex { $0.cell.maxY > grid.visibleRect.minY }!
    window.setContentSize(NSSize(width: 620, height: 500))
    window.contentView!.layoutSubtreeIfNeeded()
    check(grid.plan.slots.filter { $0.row == 1 }.count < columns && grid.plan.slots[top].cell.intersects(grid.visibleRect), "in a narrower window there are fewer side by side, and the same ones in sight")
    check(grid.plan.slots.allSatisfy { $0.box.minX >= 0 && $0.box.maxX <= grid.bounds.width }, "and none stick out")
    UserDefaults.standard.removeObject(forKey: "NSWindow Frame GrabbitShelf")

    // Shapes.
    for size in [(100, 4000), (13000, 1486), (40, 40), (1200, 1200), (1, 1)] {
        let fit = ShelfGrid.fit(CGSize(width: size.0, height: size.1), in: CGSize(width: 195, height: 168))
        check(fit.width <= 195 && fit.height <= 168 && fit.width >= 1 && fit.height >= 1, "\(size) is shown whole: \(fit)")
    }

    // VoiceOver.
    open([picture(1, 1600, 1200, says: "##&grabbit-caption=A%20rabbit%2C%20running&grabbit-credit=Kari"), picture(2, 800, 600, known: false)] + many(41, from: 2))
    let read = grid.accessibilityChildren() as! [ShelfElement]
    check(read.count == 43 && read[0].accessibilityLabel() == "Picture 1 of 43, 1600 by 1200 pixels, A rabbit, running", "it reads \(read[0].accessibilityLabel() ?? "")")
    check(read[1].accessibilityLabel() == "Picture 2 of 43, 2-800-600-photo.jpg", "and without a size: \(read[1].accessibilityLabel() ?? "")")
    check(read[0].accessibilityRole() == .checkBox && read[0].accessibilityValue() as? Bool == false, "none is ticked")
    check(read[0].accessibilityPerformPress() && read[0].accessibilityValue() as? Bool == true && picked == [0], "it can be ticked")
    read[40].setAccessibilityFocused(true)
    check(read[40].isAccessibilityFocused() && grid.visibleRect.intersects(grid.plan.slots[40].box), "one further down comes in sight")
    said = []
    let spoken = grid
    shelf.look(); (shelf.source as! Page).find(many(3, from: 80)); (shelf.source as! Page).end()
    check(said == ["Found 3 more"] && spoken === grid, "it's told when the rabbit is back: \(said)")

    // Anything at all, many times: what the button says is what is sent.
    var seed: UInt64 = 20261229
    func random(_ most: Int) -> Int {
        seed = seed &* 6364136223846793005 &+ 1442695040888963407
        return Int((seed >> 33) % UInt64(most))
    }
    var wrong = 0
    for round in 0..<12 {
        let page = open(many(20 + random(60)))!
        var next = 200
        for _ in 0..<40 {
            let place = random(grid.pictures.count)
            grid.scrollToVisible(grid.plan.slots[place].cell)
            switch random(9) {
            case 0, 1, 2: click(place)
            case 3: click(place, .shift)
            case 4: shelf.smallButton.performClick(nil)
            case 5: shelf.look()
            case 6: page.find(many(3, from: next)); next += 3
            case 7: press([.left, .right, .up, .down, .space][random(5)], random(2) == 0 ? .shift : [])
            default: if random(3) == 0 { grid.pickAll() } else { drag([middle(place), NSPoint(x: middle(place).x + 150, y: middle(place).y - 90)]) }
            }
            let some = picked
            if number != shelf.toSave.count || shelf.toSave != (some.isEmpty ? grid.pictures.map(\.entry) : entries(some)) { wrong += 1 }
        }
        let promised = number, sent = shelf.toSave
        round % 2 == 0 ? shelf.save() : press(.back)
        if answers.count != 1 || answers[0] != sent || sent.count != promised { wrong += 1 }
    }
    check(wrong == 0, "480 steps in any order: the number is what is sent")
    print(failures == 0 ? "All right." : "\(failures) failed.")
}

/// What the program uses, in MB.
func memory() -> Int {
    var info = task_vm_info_data_t(), count = mach_msg_type_number_t(MemoryLayout<task_vm_info_data_t>.size / MemoryLayout<natural_t>.size)
    _ = withUnsafeMutablePointer(to: &info) { $0.withMemoryRebound(to: integer_t.self, capacity: Int(count)) { task_info(mach_task_self_, task_flavor_t(TASK_VM_INFO), $0, &count) } }
    return Int(info.phys_footprint >> 20)
}

// MARK: Pictures

func snap(_ name: String, _ first: () -> Void = {}) {
    for dark in [false, true] {
        window.appearance = NSAppearance(named: dark ? .darkAqua : .aqua)
        first()
        window.contentView?.layoutSubtreeIfNeeded()
        wait(0.25)
        guard let view = window.contentView?.superview, let rep = view.bitmapImageRepForCachingDisplay(in: view.bounds) else { return }
        view.cacheDisplay(in: view.bounds, to: rep)
        let file = out.appendingPathComponent("shelf-\(name)-\(dark ? "dark" : "light").png")
        try? rep.representation(using: .png, properties: [:])?.write(to: file)
        print(file.path)
    }
}

func drawAll() {
    func ready() { wait(2) { !grid.tiles.values.contains { $0.isWaiting } } }
    var front = many(41)
    front.insert(picture(60, 600, 240, "white word"), at: 1)
    front.insert(picture(61, 700, 280, "black word"), at: 6)
    let page = open(front)!
    ready()
    snap("all")
    for place in [2, 4, 7] { click(place) }
    mouse(.mouseMoved, middle(5))
    snap("picked")
    press(.right)
    snap("keys")
    press(.escape)
    scroll(to: 0)
    snap("frame") {
        mouse(.leftMouseUp, .zero)
        mouse(.leftMouseDown, NSPoint(x: 8, y: 30)); mouse(.leftMouseDragged, middle(5))
    }
    mouse(.leftMouseUp, .zero)
    press(.escape)
    scroll(to: 0)
    shelf.smallButton.performClick(nil)
    ready()
    snap("no-small")
    shelf.smallButton.performClick(nil)
    shelf.look()
    page.find(many(14, from: 50))
    ready()
    snap("looking")
    page.end()
    shelf.look(); page.end()
    snap("found-all")
    let waiting = Page()
    waiting.way = .late
    waiting.image = { entry in Int(entry.split(separator: "/").last!.split(separator: "-")[0])! % 4 == 1 ? nil : Page().image(entry) }
    open(front, waiting)
    snap("waiting")
    waiting.letGo()
    wait(0.5)
    snap("some-missing")
    open(front, nil)
    snap("no-page")
    open((0..<60).map { picture($0, 1200, 1200, "thing") }, title: "Vases and Pots | The Shop", address: "https://shop.example/vases")
    ready()
    snap("shop")
    open((0..<40).map { let size = [(6000, 1500), (2000, 3000), (3000, 2000), (1800, 3200), (5000, 1000), (2400, 1600)][$0 % 6]; return picture($0, size.0, size.1) }, title: "Selected Work", address: "https://studio.example/work")
    ready()
    snap("portfolio")
    open([picture(4, 2400, 1600)], title: "Mountain at Dawn", address: "https://photos.example/p/1")
    ready()
    snap("one")
    open(many(5), title: "Five of Them", address: "https://photos.example/p/5")
    ready()
    snap("few")
    shelf.room = NSRect(x: 0, y: 0, width: 560, height: 420)
    open(front, title: "A very long title that goes on and on, as they do on the front page of a newspaper when something has happened")
    shelf.look()
    ready()
    snap("small-window")
}
