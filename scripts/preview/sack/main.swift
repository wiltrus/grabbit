// Fills the sack, points at it, drags from it and lets time go, without a mouse, a screen or a clock. The app's own Sack
// runs, with Fake in place of what it asks macOS for (see scripts/check-sack.sh). Nothing shows. Then draws how it looks and
// moves, on a light and a dark desktop and on a web page.
//
//   check <output folder> <work folder> [<folder with photos> [<picture of a web page>]]
import AppKit
import Metal
import Quartz
import QuartzCore

let arguments = CommandLine.arguments
let out = URL(fileURLWithPath: arguments[1]), work = URL(fileURLWithPath: arguments[2]), saved = work.appendingPathComponent("saved")
guard FileManager.default.homeDirectoryForCurrentUser.resolvingSymlinksInPath().path.hasPrefix(work.resolvingSymlinksInPath().path) else { print("FAIL needs a home folder of its own"); exit(1) }
NSApplication.shared.setActivationPolicy(.prohibited)
try! FileManager.default.createDirectory(at: saved, withIntermediateDirectories: true)

var failures = 0
func check(_ right: Bool, _ what: String) {
    print((right ? "ok   " : "FAIL ") + what)
    if !right { failures += 1 }
}
func wait(_ seconds: Double) { RunLoop.main.run(until: Date().addingTimeInterval(seconds)) }
func wait(_ most: Double, until done: () -> Bool) { let end = Date().addingTimeInterval(most); while !done(), Date() < end { wait(0.01) } }

final class FakeScreen {
    static var screens = [FakeScreen(NSRect(x: 0, y: 0, width: 1512, height: 982), bar: 38, notch: 38)], front = 0
    static var main: FakeScreen? { screens.indices.contains(front) ? screens[front] : screens.first }
    let frame: NSRect, height: CGFloat, safeAreaInsets: NSEdgeInsets, backingScaleFactor: CGFloat
    init(_ frame: NSRect, bar: CGFloat = 24, notch: CGFloat = 0) {
        (self.frame, height, safeAreaInsets, backingScaleFactor) = (frame, bar, NSEdgeInsets(top: notch, left: 0, bottom: 0, right: 0), notch > 0 ? 2 : 1)
    }
    var visibleFrame: NSRect { NSRect(x: frame.minX, y: frame.minY, width: frame.width, height: frame.height - height) }
    /// As in Heist.swift.
    static func place(_ rect: NSRect) -> CGRect { CGRect(x: rect.minX, y: screens[0].frame.maxY - rect.maxY, width: rect.width, height: rect.height) }
    var bar: CGFloat { FakeScreen.place(frame).minY + max(24, frame.maxY - visibleFrame.maxY) }
}
enum Fake {
    static var mouse = NSPoint(x: 300, y: 300), buttons = 0, time = 100.0, shown = false, active = 0, reduced = false, contrast = false
    static var drag: [NSDraggingItem] = [], opened: [URL] = [], revealed: [URL] = []
    /// The window in use, and how often the app that was in front before got its place back.
    static var key: NSWindow?, back = 0
    static var beeps = 0, since = Date(), spoken = false, notifier = Notes()
    /// What went to Notification Center.
    struct Notes {
        var told: [String] = []
        mutating func saved(_ message: String, files: [String], title: String?) { told.append(message) }
        mutating func failed(_ message: String, link: String?, title: String?) { told.append(message) }
    }
    static let quickLook: Panel! = Panel(), clipboard = NSPasteboard(name: .init("GrabbitSackCheck\(getpid())"))
    final class Panel {
        var isVisible = false
        func updateController() {}
        func reloadData() {}
        func makeKeyAndOrderFront(_: Any?) { isVisible = true }
        func orderOut(_: Any?) { isVisible = false }
    }
    static func orderOut() { shown = false }
    static func orderFrontRegardless() { shown = true }
    static func makeKeyAndOrderFront() { shown = true }
    @discardableResult static func open(_ file: URL) -> Bool { opened.append(file); return true }
    static func activateFileViewerSelecting(_ files: [URL]) { revealed = files }
}

// MARK: The loot

/// A made-up photo: a sky, a sun and a hill.
func picture(_ name: String, _ width: Int, _ height: Int, _ hue: CGFloat) -> URL {
    let file = saved.appendingPathComponent(name), size = NSSize(width: width, height: height)
    let rep = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: width, pixelsHigh: height, bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true,
                               isPlanar: false, colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
    func colour(_ more: CGFloat, _ s: CGFloat, _ b: CGFloat) -> NSColor { NSColor(hue: (hue + more).truncatingRemainder(dividingBy: 1), saturation: s, brightness: b, alpha: 1) }
    NSGraphicsContext.saveGraphicsState()
    NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: rep)
    NSGradient(colors: [colour(0, 0.5, 0.95), colour(0.12, 0.7, 0.5)])!.draw(in: NSRect(origin: .zero, size: size), angle: -90)
    colour(0.08, 0.3, 1).setFill()
    let sun = min(size.width, size.height) * 0.24
    NSBezierPath(ovalIn: NSRect(x: size.width * 0.6, y: size.height * 0.45, width: sun, height: sun)).fill()
    colour(0.5, 0.5, 0.25).setFill()
    let hill = NSBezierPath()
    hill.move(to: .zero)
    hill.line(to: NSPoint(x: 0, y: size.height * 0.34))
    hill.curve(to: NSPoint(x: size.width, y: size.height * 0.26), controlPoint1: NSPoint(x: size.width * 0.3, y: size.height * 0.5), controlPoint2: NSPoint(x: size.width * 0.6, y: size.height * 0.1))
    hill.line(to: NSPoint(x: size.width, y: 0))
    hill.fill()
    NSGraphicsContext.restoreGraphicsState()
    try! rep.representation(using: .jpeg, properties: [.compressionFactor: 0.85])!.write(to: file)
    return file
}
let photos: [URL] = {
    let given = arguments.count > 3 ? (try? FileManager.default.contentsOfDirectory(at: URL(fileURLWithPath: arguments[3]), includingPropertiesForKeys: nil)) ?? [] : []
    if !given.isEmpty { return given.sorted { $0.path < $1.path }.enumerated().map { n, file in
        let copy = saved.appendingPathComponent(String(format: "2026-12-29_Instagram_C0ffee_%02d.jpg", n + 1))
        try? FileManager.default.copyItem(at: file, to: copy)
        return copy
    } }
    return [(1600, 1000), (1080, 1350), (1200, 1200), (1600, 900), (800, 1200), (1400, 1050), (2000, 800), (1200, 900), (900, 1200), (1500, 1000), (1200, 800)].enumerated().map { n, size in
        picture(String(format: "2026-12-29_Instagram_C0ffee_%02d.jpg", n + 1), size.0, size.1, CGFloat(n) * 0.61)
    }
}()
let ten = Array(photos.prefix(10))
/// A whole page of small ones.
let hundred: [URL] = (0..<100).map { picture(String(format: "%03d_page.jpg", $0 + 1), 120, 90, CGFloat($0) * 0.037) }
let drawing = saved.appendingPathComponent("logo.svg")
try! Data("<svg xmlns='http://www.w3.org/2000/svg' width='300' height='200'><circle cx='110' cy='100' r='70'/><path d='M170 40h90v120h-90z' fill='#e4572e'/></svg>".utf8).write(to: drawing)
let film = work.appendingPathComponent("clip.mp4"), sound = work.appendingPathComponent("sound.wav")

// MARK: The hand

var rabbit: NSRect? = NSRect(x: 1000, y: 944, width: 30, height: 38)
/// The rabbit is pulled out, or its menu is open.
var away = false
/// How far below the menu bar its words go.
var bubble: CGFloat = 0
var sack = Sack(under: { rabbit }, waits: { away })
func fresh() {
    (away, bubble) = (false, 0)
    sack.putAway()
    (Fake.mouse, Fake.buttons, Fake.drag, Fake.opened, Fake.shown) = (NSPoint(x: 300, y: 300), 0, [], [], false)
    (rabbit, FakeScreen.screens, FakeScreen.front) = (NSRect(x: 1000, y: 944, width: 30, height: 38), [FakeScreen(NSRect(x: 0, y: 0, width: 1512, height: 982), bar: 38, notch: 38)], 0)
    sack = Sack(under: { rabbit }, waits: { away })
    sack.saying = { bubble }
}
/// Lets the sack's own clock run for this long.
func pass(_ seconds: Double) {
    for _ in 0..<max(1, Int(seconds / 0.05)) { Fake.time += 0.05; sack.tick() }
}
func event(_ type: NSEvent.EventType, _ at: NSPoint, clicks: Int = 1) -> NSEvent {
    NSEvent.mouseEvent(with: type, location: at, modifierFlags: [], timestamp: 0, windowNumber: 0, context: nil, eventNumber: 0, clickCount: clicks, pressure: 1)!
}
/// The middle of a picture, or somewhere on the cloth, in the window.
func place(_ part: SackView.Part) -> NSPoint {
    let view = sack.view
    guard case .one(let file) = part, let box = view.box(of: file) else { return view.convert(NSPoint(x: view.neck, y: view.root.position.y + 20), to: nil) }
    return view.convert(NSPoint(x: box.midX, y: box.midY), to: nil)
}
func point(at part: SackView.Part) { Fake.mouse = sack.panel.convertPoint(toScreen: place(part)) }
func pull(_ part: SackView.Part) {
    let at = place(part)
    point(at: part)
    Fake.buttons = 1
    sack.view.mouseDown(with: event(.leftMouseDown, at))
    sack.view.mouseDragged(with: event(.leftMouseDragged, NSPoint(x: at.x - 2, y: at.y)))
    sack.view.mouseDragged(with: event(.leftMouseDragged, NSPoint(x: at.x - 9, y: at.y - 9)))
    Fake.mouse = NSPoint(x: 200, y: 200)
}
/// What another program gets.
func carried() -> [URL] {
    let board = NSPasteboard(name: .init("GrabbitSackDrag\(getpid())"))
    board.clearContents()
    board.writeObjects(Fake.drag.compactMap { $0.item as? NSPasteboardWriting })
    return (board.readObjects(forClasses: [NSURL.self], options: [.urlReadingFileURLsOnly: true]) as? [URL]) ?? []
}
final class Session: NSDraggingSession {}
func letGo(taken: Bool) {
    Fake.buttons = 0
    sack.draggingSession(Session(), endedAt: Fake.mouse, operation: taken ? .copy : [])
    Fake.drag = []
}

/// The end of a grab, as in main.swift.
final class Desk {
    let queue = EngineQueue()
    func updateCancelItem() {}
    func showMissed() {}
}
/// What the menu and the icon say. seen: there's no need for a bubble under the rabbit, for those without notifications.
var shown: (message: String, mark: MenuBarRabbit.Mark, seen: Bool)?
func show(_ message: String, _ mark: MenuBarRabbit.Mark, keep: Bool = false, seen: Bool = false) { shown = (message, mark, seen) }
/// save.py is done after this long. What that says: a sack with so many files, a notification, a bubble.
func done(_ answer: [String: Any]?, _ mode: String = "url", after seconds: Double = 2, cancelled: Bool = false) -> (sack: Int, told: Bool, bubble: Bool) {
    (Fake.notifier.told, shown, Fake.since) = ([], nil, Date() - seconds)
    let job = EngineJob()
    if cancelled { job.cancel() }
    Desk().finish(job, answer, mode: mode, link: "https://example.com/post")
    return (sack.isOut ? sack.pile.count : 0, !Fake.notifier.told.isEmpty, shown?.seen == false)
}
func answer(_ files: [URL], _ message: String = "Saved 1 from Instagram to Grabbit", ok: Bool = true, reason: String? = nil, new: [URL]? = nil) -> [String: Any] {
    let answer: [String: Any] = ["ok": ok, "message": message, "files": files.map(\.path), "reason": reason ?? NSNull(), "page": "https://example.com/post"]
    return new.map { answer.merging(["new": $0.map(\.path)]) { $1 } } ?? answer
}

// MARK: Checks

// In and out.
sack.add([ten[0]])
check(sack.isOut && Fake.shown, "it's out as soon as something is grabbed")
check(!sack.panel.canBecomeKey && !sack.panel.canBecomeMain && sack.panel.styleMask.contains(.nonactivatingPanel) && !sack.panel.hidesOnDeactivate,
      "it can't take the keyboard, or the place of the app in front")
check(sack.panel.collectionBehavior.isSuperset(of: [.canJoinAllSpaces, .fullScreenAuxiliary]), "it shows on every space, and over a program in full screen")
check(sack.panel.frame.maxY == 944 && abs(sack.panel.frame.midX - 1015) < 1, "it hangs right under the rabbit: \(sack.panel.frame)")
check(sack.panel.frame.width < 140 && sack.panel.frame.height < 150, "and doesn't cover much")
pass(5.9)
check(sack.isOut, "it's there for almost six seconds")
pass(0.2)
check(!sack.isOut && sack.clock == nil, "and then it leaves by itself")
wait(5) { !Fake.shown }
check(!Fake.shown, "and is gone when it's up")
fresh()
sack.add([ten[0]])
Fake.mouse = NSPoint(x: 1015, y: 860)
sack.putAway()
sack.add([ten[0]])
pass(6.1)
check(!sack.isOut, "a pointer that happened to lie there doesn't keep it")
fresh()
sack.add([ten[0]])
pass(1)
point(at: .one(ten[0]))
pass(60)
check(sack.isOut, "pointed at, it stays")
Fake.mouse = NSPoint(x: 300, y: 300)
pass(1.8)
let lingers = sack.isOut
pass(0.4)
check(lingers && !sack.isOut, "and a little while after")
fresh()
sack.add([ten[0]])
sack.view.lit = .one(ten[0])
sack.putAway()
check(!sack.isOut && !Fake.shown && sack.clock == nil, "put away, it's gone at once")
sack.add([ten[1]])
check(sack.view.cards[ten[1]]?.opacity == 1, "and what it was pointed at is forgotten the next time")
sack.putAway()
sack.add([saved.appendingPathComponent("nothing.jpg")])
check(!sack.isOut && !Fake.shown, "without a file there's no sack")
FakeScreen.screens = []
sack.add([ten[0]])
check(!sack.isOut, "nor without a screen")

// One file.
fresh()
sack.add([ten[0]])
pass(0.5)
pull(.one(ten[0]))
check(carried() == [ten[0]], "a drag has the file, as a file URL")
check(sack.draggingSession(Session(), sourceOperationMaskFor: .outsideApplication) == .copy && sack.draggingSession(Session(), sourceOperationMaskFor: .withinApplication) == .copy,
      "to copy, never to move")
pass(30)
check(sack.isOut, "the sack waits as long as it takes")
letGo(taken: false)
check(sack.isOut && sack.view.box(of: ten[0]) != nil, "let go in the air, it's back in the sack")
pull(.one(ten[0]))
letGo(taken: true)
check(!sack.isOut, "let go where it was wanted, the sack is empty and leaves")
check(FileManager.default.fileExists(atPath: ten[0].path), "and the file is still where it was saved")

// A post with ten pictures.
fresh()
sack.add(ten)
pass(0.5)
check(sack.pile == ten, "a post keeps its own order, with the first on top")
pull(.all)
check(carried() == ten, "the sack itself is all ten, in their order")
letGo(taken: false)
check(sack.pile == ten, "and all are back if nobody took them")
point(at: .one(ten[0]))
pass(0.3)
check(sack.view.open && sack.view.cards[ten[0]]?.opacity == 1 && sack.view.cards[ten[3]]?.opacity == 0.4, "pointed at, it opens, and one picture stands out")
point(at: .all)
pass(0.1)
check(sack.view.cards[ten[3]]?.opacity == 1 && sack.view.rim.lineWidth > SackView.edge, "or the whole sack does")
pull(.one(ten[0]))
check(carried() == [ten[0]] && sack.pile == Array(ten.dropFirst()), "a picture is only that one")
letGo(taken: true)
check(sack.isOut && sack.pile == Array(ten.dropFirst()), "and the other nine are still there")
let still = place(.one(ten[1])), stood = sack.panel.convertPoint(toScreen: still)
point(at: .all)
pass(0.3)
check(sack.view.open && sack.pile.allSatisfy { sack.view.box(of: $0) != nil }, "pointed at, it shows every one of them")
let moved = sack.panel.convertPoint(toScreen: place(.one(ten[1])))
check(hypot(moved.x - stood.x, moved.y - stood.y) < 3, "and the one on top stays where it was")
pull(.one(ten[6]))
check(carried() == [ten[6]], "so any of them can be taken")
letGo(taken: true)
check(sack.pile == [1, 2, 3, 4, 5, 7, 8, 9].map { ten[$0] }, "from the middle too")

// The one on top is in the sack, and not half outside it.
let outside = [1, 2, 3, 4, 10].filter { count in
    fresh()
    sack.add(Array(ten.prefix(count)))
    pass(0.5)
    point(at: .all)
    pass(0.3)
    wait(2) { sack.view.cards[ten[0]]?.picture != nil }
    let card = sack.view.cards[ten[0]]!, box = card.bounds
    return ![(0, 0), (1, 0), (0, 1), (1, 1)].allSatisfy { x, y in
        sack.view.cloth.path!.contains(card.convert(CGPoint(x: box.width * x, y: box.height * y), to: sack.view.belly))
    }
}
check(outside.isEmpty, "the picture on top is all inside the sack, however many there are \(outside)")

// A whole page.
fresh()
let began = Date()
sack.add(hundred)
let quick = Date().timeIntervalSince(began)
check(quick < 0.15, String(format: "a hundred are there in %.0f ms", quick * 1000))
pass(0.5)
point(at: .all)
pass(0.3)
check(sack.panel.frame.height < 340 && sack.panel.frame.width < 300, "and take no more room than this: \(sack.panel.frame.size)")
check(sack.view.box(of: hundred[99])  == nil && !sack.view.bar.isHidden, "the last ones are further down")
sack.view.scrolled = 9999
sack.view.spread()
point(at: .one(hundred[99]))
check(sack.view.part(at: place(.one(hundred[99]))) == .one(hundred[99]), "and can be scrolled to")
pull(.one(hundred[99]))
check(carried() == [hundred[99]], "and taken")
letGo(taken: false)
pull(.all)
check(carried() == hundred, "or all hundred at once")
/// Makes the pictures that hang under the pointer, as macOS does when a drag begins. How many there are, and how long it took.
func draw(_ items: [NSDraggingItem]) -> (pictures: Int, ms: Double) {
    let began = CACurrentMediaTime()
    let pictures = items.compactMap { $0.imageComponents?.first?.contents as? NSImage }
    for picture in pictures { _ = picture.cgImage(forProposedRect: nil, context: nil, hints: [.ctm: AffineTransform(scale: 2) as NSAffineTransform]) }
    return (pictures.count, (CACurrentMediaTime() - began) * 1000)
}
let load = draw(Fake.drag)
check(load.pictures == 20 && Fake.drag.count == 100, String(format: "with the pictures of those on top only: %d in %.1f ms", load.pictures, load.ms))
letGo(taken: true)
check(!sack.isOut, "and then it's empty")

// Ten grabs in a hurry.
fresh()
for (n, file) in ten.enumerated() { sack.add([file]); Fake.time += 0.1; if n % 3 == 0 { sack.tick() } }
check(sack.pile == ten.reversed(), "of ten grabs, the last one is on top")
pull(.all)
check(carried() == ten, "and a drag has them in the order they were taken")
letGo(taken: false)
sack.add([ten[4]])
check(sack.pile.first == ten[4] && sack.pile.count == 10, "the same one again is only moved to the top")
pass(5.5)
check(sack.isOut, "and it stays six seconds from the last one")

// A new one while something is dragged.
pull(.one(ten[4]))
let before = Fake.drag.count
sack.add([drawing])
check(Fake.drag.count == before && carried() == [ten[4]] && sack.pile.first == drawing && !sack.pile.contains(ten[4]), "a new grab leaves the drag alone")
letGo(taken: true)
check(sack.pile.first == drawing && !sack.pile.contains(ten[4]) && sack.pile.count == 10, "and is there when it's over")
sack.putAway()
letGo(taken: true)
check(!sack.isOut, "a drag that ends after the sack was put away is nothing to it")

// The rabbit comes for more.
fresh()
sack.add([ten[0]])
pass(1)
sack.hide()
away = true
check(!sack.isOut && !Fake.shown, "when the rabbit is pulled out, nothing hangs in its way")
pass(20)
check(sack.add([ten[1]]) && !Fake.shown, "nor when something else is done meanwhile")
check(sack.isInUse, "but Grabbit doesn't restart with that in it")
away = false
pass(0.1)
check(!Fake.shown, "the rabbit sits down first")
pass(0.3)
check(sack.isOut && Fake.shown && sack.pile == [ten[1], ten[0]], "and then the sack is there again, with both: \(sack.pile.count)")
pass(5)
check(sack.isOut, "for as long as a new one")
pass(1.5)
wait(5) { !Fake.shown }
check(!Fake.shown && !sack.isInUse, "and then it leaves")
sack.add([ten[0]])
sack.hide()
away = true
pass(0.5)
sack.putAway()
sack.add([ten[1]])
away = false
pass(0.5)
check(sack.pile == [ten[1]], "after the menu, there is only what came since")
sack.hide()
let short = picture("short.jpg", 90, 60, 0.7)
away = true
sack.putAway()
sack.add([short])
try! FileManager.default.removeItem(at: short)
away = false
pass(0.5)
check(!Fake.shown && !sack.isInUse, "and with that deleted meanwhile, there's no sack")
sack.add([ten[0]])
pass(0.5)
sack.quickLook([ten[0]])
sack.putAway()
check(sack.isInUse, "nor does Grabbit restart under someone who looks at a film from it")
Fake.quickLook!.isVisible = false
pass(0.1)
check(!sack.isInUse, "but it can when that's closed")

// The welcome shows the first grab, and says that it can be dragged from the sack.
fresh()
let welcome = Onboarding.shared, none = History(file: work.appendingPathComponent("first.json"), grabs: [])
(welcome.browsersToSetUp, welcome.usual, welcome.area) = ({ [] }, { nil }, { _ in NSRect(x: 0, y: 70, width: 1512, height: 874) })
welcome.prepare(history: none)
for _ in 0..<2 { welcome.goNext() }
sack.add([ten[0]])
none.record(files: [ten[0].path], page: "https://example.com/post", site: "Example", account: nil)
check(!sack.panel.frame.intersects(welcome.window!.frame), "the sack doesn't cover the welcome")
pass(60)
check(sack.isOut, "and hangs there as long as that tells about it")
welcome.window?.close()
wait(0.2)
pass(1)
let after = sack.isOut
pass(1.5)
check(after && !sack.isOut, "and a little while after")

// The rabbit says something, in a bubble right under it.
/// How far below the menu bar the cloth begins.
func clothTop() -> CGFloat { rabbit!.minY - sack.panel.convertToScreen(sack.view.convert(sack.view.root.convert(sack.view.cloth.path!.boundingBox, to: sack.view.layer), to: nil)).maxY }
fresh()
sack.add([ten[0]])
let usual = clothTop()
bubble = 55
pass(0.05)
check(usual < 10 && clothTop() > 55, "it hangs below what the rabbit says: \(clothTop())")
check(sack.panel.frame.maxY == 944 && sack.view.rope.path!.boundingBox.minY + clothTop() < 5, "on a longer rope, all the way from the menu bar")
bubble = 0
pass(1)
check(clothTop() > 55, "and stays there when the words are gone")
pull(.one(ten[0]))
check(carried() == [ten[0]], "where it can be dragged from")
letGo(taken: false)
point(at: .one(ten[0]))
pass(0.3)
bubble = 90
let under = sack.panel.frame
pass(0.3)
check(sack.panel.frame == under, "what is pointed at doesn't move")
Fake.mouse = NSPoint(x: 300, y: 300)
pass(0.1)
check(clothTop() > 90, "before the pointer is somewhere else")
bubble = 0
pass(6)
sack.add([ten[0]])
check(clothTop() == usual, "and the next one hangs where it used to")
bubble = 40
away = true
sack.hide()
pass(0.5)
away = false
pass(0.5)
check(Fake.shown && clothTop() > 40, "one that comes back with the rabbit leaves room for what it says")

// Files that go away.
fresh()
let doomed = [picture("a.jpg", 90, 60, 0.1), picture("b.jpg", 90, 60, 0.4)]
sack.add(doomed + [ten[0]])
pass(0.5)
try! FileManager.default.removeItem(at: doomed[0])
pull(.one(doomed[0]))
check(Fake.drag.isEmpty && sack.pile == [doomed[1], ten[0]], "one that was deleted in Finder can't be dragged, and is taken out")
Fake.buttons = 0
sack.view.mouseUp(with: event(.leftMouseUp, .zero))
pull(.all)
check(carried() == [doomed[1], ten[0]], "and the others can")
letGo(taken: true)
fresh()
sack.add([doomed[1]])
pass(0.5)
try! FileManager.default.removeItem(at: doomed[1])
point(at: .all)
pass(0.3)
check(!sack.isOut, "and with the last one gone, so is the sack")

// Clicks, and the menu.
fresh()
sack.add(ten)
sack.view.mouseDown(with: event(.leftMouseDown, place(.one(ten[0]))))
sack.view.mouseUp(with: event(.leftMouseUp, .zero))
wait(0.35)
check(!sack.looking, "a click that was on its way when the sack came, does nothing")
pass(0.5)
sack.view.mouseDown(with: event(.leftMouseDown, place(.one(ten[0]))))
sack.view.mouseUp(with: event(.leftMouseUp, .zero))
wait(5) { sack.looking }
check(sack.looking && sack.previewed == [ten[0]] && sack.panel.canBecomeKey, "a click shows it in Quick Look, and only then may the window lead")
pass(20)
check(sack.isOut, "the sack waits for that too")
Fake.quickLook!.isVisible = false
pass(0.1)
check(!sack.panel.canBecomeKey && sack.previewed.isEmpty, "and is quiet again when it's closed")
sack.view.mouseDown(with: event(.leftMouseDown, place(.one(ten[0]))))
sack.view.mouseUp(with: event(.leftMouseUp, .zero))
sack.view.mouseDown(with: event(.leftMouseDown, place(.one(ten[0])), clicks: 2))
sack.view.mouseUp(with: event(.leftMouseUp, .zero, clicks: 2))
wait(0.35)
check(Fake.opened == [ten[0]] && !sack.looking, "a double-click opens it, without Quick Look on the way")
func titles(_ part: SackView.Part) -> [String] { sack.view.menu(for: event(.rightMouseDown, place(part)))?.items.map(\.title) ?? [] }
check(titles(.one(ten[0])) == ["Open", "Show in Finder", "Quick Look", "Copy", "", "Put the Sack Away"], "a right-click has a short menu: \(titles(.one(ten[0])))")
check(titles(.all) == ["Open All 10", "Show All 10 in Finder", "Quick Look", "Copy All 10", "", "Put the Sack Away"], "and says so when it's about all of them")
for (part, wanted) in [(SackView.Part.one(ten[0]), [ten[0]]), (.all, ten)] {
    let item = sack.view.menu(for: event(.rightMouseDown, place(part)))!.items[3]
    _ = (item.target as? NSObject)?.perform(item.action, with: item)
    check(Fake.clipboard.readObjects(forClasses: [NSURL.self], options: [.urlReadingFileURLsOnly: true]) as? [URL] == wanted, "Copy puts \(wanted.count) on the clipboard")
}

// Where it hangs.
fresh()
let main = NSRect(x: 0, y: 0, width: 1512, height: 982)
var wrong: [String] = []
for (name, screens, front, icon, top) in [
    ("in the middle", [FakeScreen(main, bar: 38, notch: 38)], 0, NSRect(x: 1000, y: 944, width: 30, height: 38), 944),
    ("furthest to the right", [FakeScreen(main, bar: 38, notch: 38)], 0, NSRect(x: 1482, y: 944, width: 30, height: 38), 944),
    ("furthest to the left", [FakeScreen(main, bar: 38, notch: 38)], 0, NSRect(x: 0, y: 944, width: 30, height: 38), 944),
    ("behind the notch", [FakeScreen(main, bar: 38, notch: 38)], 0, NSRect(x: 741, y: 944, width: 30, height: 38), 944),
    ("on a small screen", [FakeScreen(NSRect(x: 0, y: 0, width: 1024, height: 640))], 0, NSRect(x: 900, y: 616, width: 30, height: 24), 616),
    ("on a large one", [FakeScreen(NSRect(x: 0, y: 0, width: 6016, height: 3384))], 0, NSRect(x: 5200, y: 3360, width: 30, height: 24), 3360),
    ("on another one to the left", [FakeScreen(main, bar: 38, notch: 38), FakeScreen(NSRect(x: -1920, y: 200, width: 1920, height: 1080))], 0, NSRect(x: -200, y: 1256, width: 30, height: 24), 1256),
    ("on one below", [FakeScreen(main, bar: 38, notch: 38), FakeScreen(NSRect(x: 0, y: -1080, width: 1920, height: 1080))], 0, NSRect(x: 1700, y: -24, width: 30, height: 24), -24),
    ("in full screen, with no menu bar", [FakeScreen(main, bar: 0, notch: 38)], 0, NSRect(x: 1000, y: 984, width: 30, height: 38), 944),
    ("in full screen, with a screen above", [FakeScreen(NSRect(x: 0, y: 0, width: 1920, height: 1080), bar: 0), FakeScreen(NSRect(x: 0, y: 1080, width: 1920, height: 1080))], 0, NSRect(x: 1500, y: 1082, width: 30, height: 24), 1080),
    ("no rabbit", [FakeScreen(main, bar: 38, notch: 38)], 0, nil, 944),
    ("a rabbit that isn't on any screen", [FakeScreen(main, bar: 38, notch: 38)], 0, NSRect(x: -4000, y: -300, width: 30, height: 24), 944),
    ("no rabbit, and another screen in use", [FakeScreen(main, bar: 38, notch: 38), FakeScreen(NSRect(x: 1512, y: 0, width: 1920, height: 1080))], 1, nil, 1056),
] as [(String, [FakeScreen], Int, NSRect?, CGFloat)] {
    (FakeScreen.screens, FakeScreen.front, rabbit) = (screens, front, icon)
    sack = Sack(under: { rabbit }, waits: { away })
    sack.saying = { bubble }
    for (count, open, words) in [(1, false, 0), (10, false, 0), (2, true, 0), (4, true, 0), (100, true, 0), (100, true, 110)] as [(Int, Bool, CGFloat)] {
        sack.putAway()
        bubble = words
        (Fake.mouse, Fake.shown) = (NSPoint(x: -9999, y: -9999), false)
        sack.add(count == 100 ? hundred : Array(ten.prefix(count)))
        if open { pass(0.5); point(at: .all); pass(0.3) }
        let frame = sack.panel.frame, its = screens.first { $0.frame.contains(frame) }
        let neck = frame.minX + sack.view.neck, middle = icon?.midX ?? neck
        if its == nil || frame.maxY != top || sack.view.rim.contentsScale != its!.backingScaleFactor || sack.view.open != open || its.map({ middle > $0.frame.minX + 70 && middle < $0.frame.maxX - 70 }) == true && its!.frame.maxY - (icon?.midY ?? 0) < 60 && neck != middle {
            wrong.append("\(name), \(count)\(open ? " open" : ""): \(frame), neck \(neck)")
        }
    }
}
check(wrong.isEmpty, "it's under the rabbit and inside the screen wherever that is \(wrong)")
fresh()
sack.add([ten[0]])
rabbit!.origin.x -= 60
pass(0.1)
check(abs(sack.panel.frame.minX + sack.view.neck - 955) < 1, "and goes along when the rabbit is moved")

// Movement.
func movements() -> [CAAnimation] { [sack.view.root, sack.view.belly].flatMap { layer in (layer.animationKeys() ?? []).compactMap { layer.animation(forKey: $0) } } }
fresh()
sack.add([ten[0]])
check(!movements().isEmpty && movements().allSatisfy { $0.duration <= 0.35 }, "it's in place within 0.35 seconds")
Fake.reduced = true
fresh()
sack.add([ten[0]])
check(movements().compactMap { ($0 as? CAPropertyAnimation)?.keyPath } == ["opacity"], "with Reduce Motion it only fades")
sack.add([ten[1]])
bubble = 40
pass(0.05)
check(clothTop() > 40 && !movements().contains { let key = ($0 as? CAPropertyAnimation)?.keyPath; return key?.hasPrefix("transform") == true || key == "position.y" }, "also when more comes, or the rabbit says something")
sack.leave()
wait(5) { !Fake.shown }
check(!Fake.shown, "and fades away")
Fake.reduced = false

// The pictures.
fresh()
let slow = picture("slow.jpg", 6000, 4000, 0.3)
sack.add([slow])
pass(0.5)
let early = sack.view.cards[slow]!.picture == nil
pull(.one(slow))
check(early && carried() == [slow] && Fake.drag.first?.imageComponents?.isEmpty == false, "a drag doesn't wait for the small picture")
letGo(taken: false)
for (file, what) in [(film, "0:42"), (sound, "0:07")] where FileManager.default.fileExists(atPath: file.path) {
    sack.add([file])
    wait(5) { sack.view.cards[file]?.length != nil && sack.view.cards[file]?.picture != nil }
    check(sack.view.cards[file]?.length == what, "\(file.pathExtension) says how long it is")
}

// The hand is a little behind the eye.
fresh()
sack.add([ten[0]])
pass(0.5)
sack.add([ten[1]])
Fake.time += 0.1
pull(.one(ten[1]))
check(carried() == [ten[0]], "a new one that lands under a finger on its way down, isn't the one that is taken")
letGo(taken: false)
pass(0.5)
pull(.one(ten[1]))
check(carried() == [ten[1]], "but it is a moment later")
letGo(taken: false)
sack.add(hundred)
pass(0.5)
check(!titles(.all).contains { $0.hasPrefix("Open") }, "and nobody gets a hundred windows")

// The same goes for the ones further down, which all move one step.
fresh()
sack.add(Array(ten.prefix(6)))
pass(0.5)
point(at: .all)
pass(0.5)
let aimed = sack.panel.convertPoint(toScreen: place(.one(ten[3])))
func press(_ screen: NSPoint) -> [URL] {
    let at = sack.panel.convertPoint(fromScreen: screen)
    sack.view.mouseDown(with: event(.leftMouseDown, at))
    sack.view.mouseDragged(with: event(.leftMouseDragged, NSPoint(x: at.x - 9, y: at.y - 9)))
    defer { letGo(taken: false) }
    return carried()
}
sack.add([ten[7]])
Fake.time += 0.1
check(press(aimed) == [ten[3]], "one further down that moves as a new one comes, is still the one that was aimed at")
fresh()
sack.add([ten[0]])
pass(0.5)
for n in 1...5 { sack.add([ten[n]]); Fake.time += 0.2 }
check(press(sack.panel.convertPoint(toScreen: place(.one(ten[5])))) == [ten[4]], "with one after the other, it's the one that lay there a moment ago")

// Two screens. macOS shows a window on only one of them.
fresh()
let next = NSRect(x: 1512, y: -300, width: 1920, height: 1080)
FakeScreen.screens.append(FakeScreen(next))
sack.add(Array(ten.prefix(4)))
pass(0.5)
rabbit = NSRect(x: 3000, y: 756, width: 30, height: 24)
pass(0.05)
check(next.contains(sack.panel.frame), "it's all on the other screen as soon as the rabbit is: \(sack.panel.frame)")

// Nothing stays behind.
fresh()
sack.add(hundred)
pass(0.5)
point(at: .all)
pass(0.3)
Fake.mouse = NSPoint(x: 300, y: 300)
pass(6)
wait(5) { !Fake.shown }
check(!sack.isOut && sack.view.cards.isEmpty && sack.view.accessibilityChildren()?.isEmpty != false, "when it's gone, the small pictures are too")
sack.add([ten[0]])
check(sack.view.cards[ten[0]]!.animationKeys() == nil && sack.view.cloth.animationKeys() == nil, "and the next one doesn't start in the shape of the last")
fresh()
sack.add(ten)
pass(0.5)
point(at: .all)
pass(0.3)
sack.leave()
sack.add([ten[0]])
check(!sack.view.open && sack.view.cards.count == 1 && sack.view.cloth.animationKeys() == nil, "also when it comes while the last one is on its way up")
wait(0.4)
check(sack.isOut && Fake.shown, "and it stays")
sack.putAway()
sack.quickLook([ten[0]])
check(!Fake.shown && !sack.looking, "someone who asks for a picture after it's gone doesn't get an empty sack that never leaves")
Fake.quickLook!.isVisible = false
sack.lookedEnough()

// Quick Look goes over to another window by itself when that is taken into use.
fresh()
sack.add([ten[0]])
Fake.back = 0
sack.quickLook([ten[0]])
let history = NSWindow(contentRect: .zero, styleMask: .titled, backing: .buffered, defer: true)
Fake.key = history
sack.view.endPreviewPanelControl(QLPreviewPanel.shared())
check(Fake.back == 0, "the history doesn't end up behind the browser when it takes over Quick Look")
Fake.key = nil
sack.quickLook([ten[0]])
Fake.quickLook!.isVisible = false
pass(0.1)
check(Fake.back == 1, "but when Quick Look is closed, it's back to the app that was in front")

// What is said, and by whom.
fresh()
func same(_ a: (Int, Bool, Bool), _ b: (Int, Bool, Bool)) -> Bool { a == b }
check(same(done(answer([ten[0]])), (1, false, false)), "a plain grab is only in the sack: no notification, and no bubble in front of it")
check(shown?.mark == .saved, "and the rabbit has its check mark")
for (reason, message) in [("partial", "Saved 3 of 5"), ("first", "This is the first of several"), ("still", "Saved its picture instead"), ("original", "So you got the original"), (nil, "Already in Grabbit")] as [(String?, String)] {
    fresh()
    check(same(done(answer([ten[0]], message, reason: reason)), (1, true, true)), "\(reason ?? "already"): in the sack, and told as well")
}
fresh()
check(same(done(answer([ten[0]]), after: 21), (1, true, false)), "after more than 20 seconds there's a notification too")
fresh()
Fake.spoken = true
check(done(answer([ten[0]])).told, "and for someone who hears the screen")
Fake.spoken = false
fresh()
check(same(done(answer([ten[0]]), "png"), (1, false, false)), "a picture from the clipboard goes the same way")
fresh()
check(same(done(answer([], "No luck", ok: false, reason: "login")), (0, true, true)), "one that failed is told, without a sack")
check(same(done(nil), (0, true, true)), "and so is one that crashed")
check(same(done(nil, cancelled: true), (0, false, true)) && shown?.mark == .note("×"), "one that was cancelled only in the menu")
check(same(done(answer([saved.appendingPathComponent("gone.jpg")])), (0, true, true)), "one that is gone already is told")
sack.add([ten[0]])
check(done(answer([saved.appendingPathComponent("gone.jpg")])).told, "also while the sack is out with another one")
fresh()
Config.shared.sack = false
check(same(done(answer([ten[0]])), (0, true, true)), "without the sack it's told, as before")
Config.shared.sack = true
sack.add([ten[0]])
Config.shared.sack = false
check(done(answer([ten[1]])).told, "also when it was turned off while it's out")
Config.shared.sack = true
fresh()
sack.add([ten[0]])
pass(0.5)
Config.shared.sack = false
pass(0.05)
check(!sack.isOut && !sack.isInUse, "and it goes up as soon as it's turned off")
wait(5) { !Fake.shown }
check(!Fake.shown, "all the way")
Config.shared.sack = true
sack.add([ten[0]])
sack.hide()
away = true
pass(0.5)
Config.shared.sack = false
pass(0.05)
Config.shared.sack = true
away = false
pass(0.5)
check(!Fake.shown && !sack.isInUse, "one that waits for the rabbit doesn't come then")
// A page that was saved from earlier today. The history gets all of it, also when what it had is cleared.
fresh()
_ = done(answer(Array(ten.prefix(8)), "Saved 2 more pictures", new: [ten[6], ten[7]]), "page")
check(sack.files == [ten[6], ten[7]], "with more pictures from the same page, only the new ones are in the sack: \(sack.files.count)")
check(History.shared.grabs.first?.files.count == 8, "and all of them in the history")
fresh()
_ = done(answer(Array(ten.prefix(8)), "Already in Grabbit"), "page")
check(sack.files.count == 8, "with nothing new, it has them all")
fresh()
_ = done(answer(Array(ten.prefix(8)), "Saved 8 from Instagram"))
check(sack.files.count == 8, "and a post always comes whole")

// VoiceOver.
fresh()
sack.add(Array(ten.prefix(3)))
let spoken = (sack.view.accessibilityChildren() as? [NSAccessibilityElement])?.compactMap { $0.accessibilityLabel() } ?? []
check(sack.view.accessibilityLabel() == "Sack with 3 files" && spoken == ten.prefix(3).map(\.lastPathComponent) + ["All 3 files"], "VoiceOver finds each of them, and all: \(spoken)")
check(sack.view.isAccessibilityElement(), "and the sack itself, with how many there are")
/// What it finds now, and which of them it would show in the wrong place.
func found() -> (names: [String], misplaced: [String]) {
    let all = sack.view.accessibilityChildren() as? [NSAccessibilityElement] ?? []
    return (all.compactMap { $0.accessibilityLabel() }, zip(sack.pile.filter { sack.view.box(of: $0) != nil }, all).compactMap { file, one in
        let box = sack.panel.convertToScreen(sack.view.convert(sack.view.box(of: file)!, to: nil)), its = one.accessibilityFrame()
        return abs(box.minX - its.minX) < 1 && abs(box.minY - its.minY) < 1 && abs(box.height - its.height) < 1 ? nil : "\(file.lastPathComponent) \(its) \(box)"
    })
}
func showing() -> [String] { sack.pile.filter { sack.view.box(of: $0) != nil }.map(\.lastPathComponent) + ["All \(sack.pile.count) files"] }
fresh()
sack.add(hundred)
pass(0.5)
point(at: .all)
pass(0.3)
wait(0.4)
check(found().names == showing() && found().misplaced.isEmpty, "opened, it finds those that show, where they are \(found().misplaced.prefix(2))")
let first = (sack.view.accessibilityChildren() as? [NSAccessibilityElement])?.first, top = showing()
sack.view.scrollWheel(with: NSEvent(cgEvent: CGEvent(scrollWheelEvent2Source: nil, units: .pixel, wheelCount: 1, wheel1: -500, wheel2: 0, wheel3: 0)!)!)
check(showing() != top && found().names == showing() && found().misplaced.isEmpty, "scrolled, it finds the ones that came up, and not those that went away: \(found().names.prefix(3)) \(found().misplaced.prefix(2))")
check((sack.view.accessibilityChildren() as? [NSAccessibilityElement])?.first === first, "and stays on the one it was on")
Fake.mouse = NSPoint(x: 300, y: 300)
pass(0.5)
wait(0.4)
check(!sack.view.open && found().names == showing() && found().misplaced.isEmpty, "also when it has closed \(found().misplaced.prefix(2))")
fresh()
sack.add([ten[0], ten[1], ten[0]])
check(found().names.last == "All 3 files", "and a file that is there twice is no problem")
let its = sack.panel.convertToScreen(sack.view.convert(sack.view.box(of: ten[0])!, to: nil))
check((sack.view.accessibilityHitTest(NSPoint(x: its.midX, y: its.midY)) as? NSAccessibilityElement)?.accessibilityLabel() == ten[0].lastPathComponent, "it finds the one under the pointer")
sack.putAway()

// MARK: Pictures

let page = arguments.count > 4 ? NSImage(contentsOfFile: arguments[4])?.representations.first?.cgImage(forProposedRect: nil, context: nil, hints: nil) : nil
let logo = NSImage(contentsOfFile: "assets/menubar@2x.png")!.representations[0].cgImage(forProposedRect: nil, context: nil, hints: nil)!
let device = MTLCreateSystemDefaultDevice()
var cell = CGSize(width: 292, height: 320)

/// Draws a layer as the screen would, this long into its movement.
func render(_ layer: CALayer, _ size: CGSize, at moments: [Double]) -> [CGImage?] {
    guard let device, let queue = device.makeCommandQueue() else { return [] }
    let width = Int(size.width * 2), height = Int(size.height * 2)
    let about = MTLTextureDescriptor.texture2DDescriptor(pixelFormat: .bgra8Unorm, width: width, height: height, mipmapped: false)
    about.usage = [.renderTarget, .shaderRead]
    about.storageMode = .shared
    guard let texture = device.makeTexture(descriptor: about) else { return [] }
    let renderer = CARenderer(mtlTexture: texture, options: [kCARendererColorSpace: CGColorSpace(name: CGColorSpace.sRGB)!, kCARendererMetalCommandQueue: queue])
    let whole = CALayer()
    whole.frame = CGRect(x: 0, y: 0, width: width, height: height)
    layer.setAffineTransform(CGAffineTransform(scaleX: 2, y: 2))
    layer.position = CGPoint(x: width / 2, y: height / 2)
    whole.addSublayer(layer)
    renderer.layer = whole
    renderer.bounds = whole.bounds
    let start = CACurrentMediaTime()
    CATransaction.flush()
    defer { layer.removeFromSuperlayer(); renderer.layer = nil }
    return moments.map { moment in
        renderer.beginFrame(atTime: start + moment, timeStamp: nil)
        renderer.addUpdate(renderer.bounds)
        renderer.render()
        renderer.endFrame()
        if let buffer = queue.makeCommandBuffer() { buffer.commit(); buffer.waitUntilCompleted() }
        var bytes = [UInt8](repeating: 0, count: width * height * 4)
        texture.getBytes(&bytes, bytesPerRow: width * 4, from: MTLRegionMake2D(0, 0, width, height), mipmapLevel: 0)
        return CGContext(data: &bytes, width: width, height: height, bitsPerComponent: 8, bytesPerRow: width * 4, space: CGColorSpace(name: CGColorSpace.sRGB)!,
                         bitmapInfo: CGImageAlphaInfo.premultipliedFirst.rawValue | CGBitmapInfo.byteOrder32Little.rawValue)?.makeImage()
    }
}
/// The sack as it is, on a piece of a screen with a menu bar. ground: 0 light, 1 dark, 2 a web page.
func scene(_ ground: Int, _ column: Int, over: CALayer? = nil, at moments: [Double] = [0]) -> [CGImage?] {
    let screen = CALayer(), bar: CGFloat = 24
    screen.isGeometryFlipped = true
    screen.bounds = CGRect(origin: .zero, size: cell)
    screen.masksToBounds = true
    let back = CAGradientLayer()
    back.frame = screen.bounds
    back.colors = ground == 1 ? [CGColor(srgbRed: 0.05, green: 0.06, blue: 0.1, alpha: 1), CGColor(srgbRed: 0.13, green: 0.12, blue: 0.17, alpha: 1)]
        : [CGColor(srgbRed: 0.86, green: 0.9, blue: 0.95, alpha: 1), CGColor(srgbRed: 0.96, green: 0.93, blue: 0.9, alpha: 1)]
    screen.addSublayer(back)
    if ground == 2, let page {
        let web = CALayer()
        web.contents = page
        web.frame = CGRect(x: -480 - CGFloat(column % 5) * 30, y: bar, width: 900, height: 900 * CGFloat(page.height) / CGFloat(page.width))
        screen.addSublayer(web)
    }
    let below = CALayer(), top = CALayer(), icon = CALayer(), root = sack.view.root, home = root.superlayer, was = root.position
    below.frame = CGRect(x: 0, y: bar, width: cell.width, height: cell.height - bar)
    below.masksToBounds = true
    top.frame = CGRect(x: 0, y: 0, width: cell.width, height: bar)
    top.backgroundColor = CGColor(gray: ground == 1 ? 0.12 : 0.95, alpha: 1)
    icon.contents = logo
    icon.frame = CGRect(x: cell.width / 2 - 8.5, y: 2, width: 17, height: 20)
    for layer in [below, top, icon, over].compactMap({ $0 }) { screen.addSublayer(layer) }
    CATransaction.begin()
    CATransaction.setDisableActions(true)
    below.addSublayer(root)
    root.position.x = cell.width / 2
    CATransaction.commit()
    defer {
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        root.position = was
        home?.addSublayer(root)
        CATransaction.commit()
    }
    return render(screen, cell, at: moments)
}
func sheet(_ name: String, _ rows: [[CGImage?]]) {
    let across = rows.map(\.count).max() ?? 1, size = CGSize(width: cell.width * 2 + 8, height: cell.height * 2 + 8)
    let context = CGContext(data: nil, width: across * Int(size.width), height: rows.count * Int(size.height), bitsPerComponent: 8, bytesPerRow: 0,
                            space: CGColorSpace(name: CGColorSpace.sRGB)!, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
    // The first line of these pictures is the lowest one.
    for (row, images) in rows.enumerated() { for (column, image) in images.enumerated() {
        guard let image else { continue }
        context.saveGState()
        context.translateBy(x: CGFloat(column) * size.width, y: CGFloat(rows.count - 1 - row) * size.height + cell.height * 2)
        context.scaleBy(x: 1, y: -1)
        context.draw(image, in: CGRect(x: 0, y: 0, width: cell.width * 2, height: cell.height * 2))
        context.restoreGState()
    } }
    let file = out.appendingPathComponent(name)
    try? NSBitmapImageRep(cgImage: context.makeImage()!).representation(using: .png, properties: [:])?.write(to: file)
    print(file.path)
}
func ready() { wait(2) { sack.view.cards.values.allSatisfy { $0.isHidden || $0.picture != nil } } }
func still_() { for layer in [sack.view.root, sack.view.belly, sack.view.grid, sack.view.rim, sack.view.cloth, sack.view.ticket] + Array(sack.view.cards.values) { layer.removeAllAnimations() } }

let states: [(String, () -> Void)] = [
    ("one", { sack.add([ten[2]]) }),
    ("tall", { sack.add([ten[1]]) }),
    ("three", { sack.add([ten[4]]); sack.add([ten[0]]); sack.add([ten[2]]) }),
    ("ten", { sack.add(ten) }),
    ("two open", { sack.add(Array(ten.prefix(2))); pass(0.5); point(at: .all); pass(0.3) }),
    ("four open, one lit", { sack.add(Array(ten.prefix(4))); pass(0.5); point(at: .all); pass(0.3); point(at: .one(ten[2])); pass(0.1) }),
    ("ten open, all lit", { sack.add(ten); pass(0.5); point(at: .all); pass(0.3) }),
    ("hundred open", { sack.add(hundred); pass(0.5); point(at: .one(hundred[0])); pass(0.3) }),
    ("kinds", { sack.add([sound]); sack.add([drawing]); sack.add([film]); pass(0.5); point(at: .one(film)); pass(0.3); wait(3) { sack.view.cards[film]?.length != nil && sack.view.cards[sound]?.length != nil } }),
    ("sound", { sack.add([sound]) }),
    ("not ready", { sack.add([ten[2]]); sack.view.cards[ten[2]]!.picture = nil; sack.view.spread() }),
    ("high contrast", { Fake.contrast = true; sack.add(Array(ten.prefix(3))); Fake.contrast = false }),
    ("furthest to the right", { rabbit!.origin.x = 1482; sack.add(Array(ten.prefix(7))); pass(0.5); point(at: .all); pass(0.3) }),
    ("one lit", { sack.add([ten[2]]); pass(0.5); point(at: .all); pass(0.3) }),
    ("empty", { sack.add([ten[2]]); pass(0.5); pull(.one(ten[2])) }),
]
if device == nil { print("No Metal here, so no pictures.") } else {
    try! FileManager.default.createDirectory(at: out, withIntermediateDirectories: true)
    var rows: [[CGImage?]] = [[], [], []]
    for (n, state) in states.enumerated() {
        fresh()
        state.1()
        ready()
        wait(0.05)
        still_()
        for ground in 0..<3 { rows[ground] += scene(ground, n) }
    }
    for (name, row) in zip(["light", "dark", "page"], rows) where name != "page" || page != nil {
        sheet("states-\(name).png", stride(from: 0, to: row.count, by: 5).map { Array(row[$0..<min($0 + 5, row.count)]) })
    }
    // Movement, a few frames of each.
    let frames = [0, 0.05, 0.1, 0.15, 0.2, 0.27, 0.34]
    var film: [[CGImage?]] = []
    fresh()
    sack.add([ten[2]])
    film.append(scene(0, 0, at: frames))
    still_()
    sack.add([ten[0]])
    film.append(scene(0, 0, at: frames))
    sack.add(Array(ten.suffix(5)))
    still_()
    pass(0.5)
    point(at: .all)
    pass(0.2)
    film.append(scene(0, 0, at: frames))
    still_()
    Fake.mouse = .zero
    pass(0.5)
    film.append(scene(0, 0, at: frames))
    still_()
    sack.leave()
    film.append(scene(0, 0, at: frames))
    sheet("movement.png", film)
}
// What the rabbit says, in front of the sack.
let told = ["Saved 3 of 5 from Instagram to Grabbit. Grab it again to try the rest.", "Been there, grabbed that. Already in Grabbit.",
            "This post has a video that only plays in the app. Grabbit saved its picture instead. Open it on the web and try again if you want the video too, or copy the link."]
cell.width = 420
var words: [[CGImage?]] = [[], []]
for (n, text) in told.enumerated() {
    let stage = Stage(area: CGRect(origin: .zero, size: cell), bar: 24, scale: 2, rabbit: nil), heist = Heist()
    heist.stages = [stage]
    stage.root.isGeometryFlipped = false  // The scene is that already.
    heist.tip(text, icon: CGPoint(x: cell.width / 2, y: 12), bar: 24)
    for _ in 0..<10 { heist.step(0.05) }
    heist.draw()
    fresh()
    sack.add(Array(ten.prefix(n + 1)))
    bubble = heist.tipped
    pass(0.05)
    check(bubble > 30 && clothTop() > bubble && clothTop() < bubble + 10, "the sack is right below “\(text.prefix(20))…”: \(bubble), \(clothTop())")
    ready()
    wait(0.05)
    still_()
    for ground in 0..<2 { words[ground] += scene(ground, n, over: stage.root) }
}
if device != nil { sheet("words.png", words) }
sack.putAway()
Fake.clipboard.releaseGlobally()
NSPasteboard(name: .init("GrabbitSackDrag\(getpid())")).releaseGlobally()
print(failures == 0 ? "All right." : "\(failures) wrong.")
exit(failures == 0 ? 0 : 1)
