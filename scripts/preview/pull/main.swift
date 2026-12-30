// Pulls the rabbit down and lets it go, without a mouse, a screen or a browser. The app's own Pull, Heist and Lookout
// run, with Fake in place of what they ask macOS for (see scripts/check-engine.sh). Nothing shows, and the icon isn't in
// the menu bar. What the browser tells is posted as grabbit-host would, under a name of its own.
import AppKit

func check(_ right: Bool, _ what: String) {
    print(right ? "ok   \(what)" : "FAIL \(what)")
    if !right { exit(1) }
}
func wait(_ seconds: Double) { RunLoop.main.run(until: Date().addingTimeInterval(seconds)) }
func wait(_ most: Double, until done: () -> Bool) { let end = Date().addingTimeInterval(most); while !done(), Date() < end { wait(0.004) } }

final class FakeScreen: Equatable {
    static let screens = [FakeScreen()], screensHaveSeparateSpaces = true
    static var main: FakeScreen? { screens[0] }
    let frame = NSRect(x: 0, y: 0, width: 1500, height: 1000), visibleFrame = NSRect(x: 0, y: 0, width: 1500, height: 970), backingScaleFactor: CGFloat = 2
    static func == (a: FakeScreen, b: FakeScreen) -> Bool { a === b }
    @available(macOS 14, *) func displayLink(target: Any, selector: Selector) -> CADisplayLink? { nil }
}
final class FakeItem {
    let window = NSWindow(contentRect: NSRect(x: 1200, y: 973, width: 30, height: 24), styleMask: .borderless, backing: .buffered, defer: true)
    let button: NSButton? = NSButton(frame: NSRect(x: 0, y: 0, width: 30, height: 24))
    var menu: NSMenu?
    init() { window.isReleasedWhenClosed = false; window.contentView = button }
}
enum Fake {
    static var mouse = NSPoint(x: 1215, y: 985), buttons = 0, keys: NSEvent.ModifierFlags = [], drag: Pull?
    /// The front one first: the layer, whose it is, and where, from the top.
    static var windows: [(layer: Int, app: String, frame: CGRect)] = []
    static func list(_: CGWindowListOption) -> CFArray? {
        windows.enumerated().map { [kCGWindowLayer as String: $1.layer, kCGWindowAlpha as String: 1.0, kCGWindowOwnerPID as String: pid_t(90000 + $0),
                                    kCGWindowBounds as String: $1.frame.dictionaryRepresentation] as [String: Any] } as CFArray
    }
    static func app(_ pid: pid_t) -> String? { windows[Int(pid) - 90000].app }
    @discardableResult static func monitor(matching: NSEvent.EventTypeMask, handler: (NSEvent) -> Void) -> Any? { nil }
    static var draws = 0
    static func nothing() { draws += 1 }
}

guard SignedCenter.keyFile.path.contains("signed-home") else { print("FAIL needs a home folder of its own"); exit(1) }
_ = NSApplication.shared
BrowserBridge.center.renewKey()
let chrome = "com.google.Chrome", item = FakeItem()
let icon = MenuBarRabbit(button: item.button, rabbit: NSImage(size: NSSize(width: 20, height: 20)))
let pull = Pull(item: item, menu: NSMenu(), icon: icon,
                aside: URL(fileURLWithPath: "/none")) { _ in nil }
// Nothing else that an update waits for is going on.
let actions = (jobs: [Int](), capturing: false, asking: false), updatingTools = 0
var links = 0, lost = 0, asked = 0, id = "", awake = true, outcomes: [String] = [], isOpen = true
pull.answered = { _, outcome in
    outcomes.append("\(outcome)")
    if case .link = outcome { links += 1 }
}
BrowserBridge.runs = { _ in isOpen }
pull.lost = { _ in lost += 1 }

// MARK: The browser

func tell(_ name: String, _ info: [String: Any]) { BrowserBridge.post(name, info.merging(["browser": chrome, "host": 1]) { $1 }) }
/// The page begins at 100, 200, and the picture fills it.
func sight(_ x: Double, _ y: Double, dropped: Bool) {
    let told: [String: Any] = ["tab": 7, "at": [x - 100, y - 200], "screen": [x, y], "ratio": 2, "dropped": dropped, "free": false,
                               "thing": ["key": "one", "kind": "picture", "box": [0, 0, 600, 500], "round": 0, "behind": ""]]
    tell("sight", ["id": id, "sight": String(decoding: try! JSONSerialization.data(withJSONObject: told), as: UTF8.self)])
}
func hello() { tell("pong", ["extension": UpdateFiles.current]) }
/// What the browser does when it's asked for the link.
var grabbed = { (id: Any) in tell("result", ["id": id, "link": "https://example.com/one.jpg", "focused": true]) }
var tokens = [
    BrowserBridge.listen("askPull") { if awake { asked += 1; id = $0["id"] as? String ?? "" } },
    BrowserBridge.listen("ping") { _ in if awake { hello() } },
    BrowserBridge.listen("grab") { grabbed($0["id"]!) },
]
let photo = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: 60, pixelsHigh: 50, bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
                             colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!.representation(using: .png, properties: [:])!
func loot() { tell("loot", ["id": id, "tab": 7, "key": "one", "link": "data:image/png;base64," + photo.base64EncodedString()]) }

// MARK: The hand

func move(_ x: Double, _ y: Double) { Fake.mouse = NSPoint(x: x, y: 1000 - y) }
func pullDown(to x: Double, _ y: Double) {
    move(1215, 15)
    Fake.buttons = 1
    item.button!.subviews.first { "\(type(of: $0))".contains("Grip") }!.mouseDown(with: NSEvent.mouseEvent(with: .leftMouseDown, location: .zero, modifierFlags: [],
        timestamp: ProcessInfo.processInfo.systemUptime, windowNumber: 0, context: nil, eventNumber: 0, clickCount: 1, pressure: 1)!)
    wait(0.03)
    move(1100, 100)
    wait(1) { Fake.drag != nil }
    move(x, y)
    wait(0.1)
}
func letGo(taken: Bool) {
    Fake.buttons = 0
    Fake.drag?.draggingSession(nil, endedAt: Fake.mouse, operation: taken ? .move : [])
    Fake.drag = nil
}

// The first thing someone new sees. The pointer can stay on the rabbit for as long as they like.
let grip = item.button!.subviews.first { "\(type(of: $0))".contains("Grip") }!
let moved = NSEvent.mouseEvent(with: .mouseMoved, location: .zero, modifierFlags: [], timestamp: 0, windowNumber: 0, context: nil, eventNumber: 0, clickCount: 0, pressure: 0)!
grip.mouseEntered(with: moved)
wait(5) { pull.clock != nil }  // A Mac with a lot to do takes its time.
wait(0.3)
Fake.draws = 0
wait(0.5)
check(pull.clock != nil && Fake.draws < 6, "«Pull me down» isn't drawn again and again while it stands still: \(Fake.draws)")
grip.mouseExited(with: moved)
wait(0.4) { pull.clock == nil }
check(pull.clock == nil, "and goes as soon as the pointer leaves")
item.button!.toolTip = "Saved to Downloads"
grip.mouseEntered(with: moved)
wait(0.3)
check(pull.clock == nil, "and it isn't said on top of what the Mac tells there")
grip.mouseExited(with: moved)
item.button!.toolTip = nil
// Those who haven't said yes to notifications get every message this way, for as long as Grabbit is open.
for n in 0..<100 {
    pull.heist.tip("Message \(n)", icon: CGPoint(x: 1215, y: 15), bar: 30)
    pull.heist.step(0.02)
    pull.heist.draw()
}
check((1...30).contains(pull.heist.stages[0].drawn.count), "what has been said isn't kept: \(pull.heist.stages[0].drawn.count)")
pull.heist.tip(nil)

// The link comes at once, and the picture of it a little later: the browser has to make one first.
Fake.windows = [(0, chrome, CGRect(x: 100, y: 100, width: 600, height: 600))]
pullDown(to: 400, 450)
check(asked == 1, "the browser is asked what the rabbit is over")
check(busy(), "an update someone asked for waits while the rabbit is out")
sight(400, 450, dropped: true)
wait(0.02)
letGo(taken: true)
wait(1) { links == 1 }
check(links == 1 && pull.heist.act == .stealing, "let go on a picture, it's taken")
check(pull.isAway, "and the rabbit is on its way home with it")
wait(0.15)
loot()
wait(0.15)
check(pull.heist.carries, "and the rabbit runs off with the picture, also when that comes after the link")
wait(5) { pull.clock == nil }
check(pull.clock == nil && pull.heist.act == .home && !pull.isAway && !busy(), "nothing runs when it's home")

// An app can have a window over everything that can't be seen. The page under it is asked all the same.
Fake.windows.insert((3, "com.example.draws", CGRect(x: 0, y: 0, width: 1500, height: 1000)), at: 0)
pullDown(to: 400, 450)
check(asked == 2, "a browser under a window that floats over everything is asked too")
sight(400, 450, dropped: true)
wait(0.02)
letGo(taken: true)
wait(1) { links == 2 }
check(links == 2 && lost == 0, "and it's taken from there")
wait(5) { pull.clock == nil }

// But not one behind an ordinary window.
Fake.windows[0].layer = 0
pullDown(to: 400, 450)
check(asked == 2, "the pages behind another window are left alone")
letGo(taken: false)
wait(5) { lost == 1 }
check(lost == 1, "and nothing is taken from them")
wait(5) { pull.clock == nil }

// A browser that was just opened shows its window before the extension is there. That says hello when it is.
Fake.windows.removeFirst()
awake = false
pullDown(to: 400, 450)
wait(0.5)
(awake, asked) = (true, 0)
hello()
wait(1) { asked > 0 }
check(asked == 1, "an extension that comes while the rabbit is out is asked too")
sight(400, 450, dropped: false)
wait(1) { pull.heist.lit != nil }
check(pull.heist.lit?.key == "one", "and what the rabbit is over lights up")
wait(1)
check(asked == 1, "it's asked once")
letGo(taken: false)
wait(5) { pull.clock == nil }

// It's let go, and the tab is closed before the page has given the link. Or the whole browser, which says nothing. Then
// that is what's said, and nobody waits for a page that is gone.
var questions = 0
grabbed = {
    questions += 1
    if isOpen { tell("result", ["id": $0, "error": "closed", "focused": true]) }
}
for (what, seen, still) in [("the tab", true, true), ("the browser", true, false), ("the browser that hasn't said anything yet", false, false)] {
    (outcomes, questions, asked) = ([], 0, 0)
    pullDown(to: 400, 450)
    wait(1) { asked > 0 }
    if seen { sight(400, 450, dropped: true) }
    wait(0.02)
    let began = Date()
    letGo(taken: true)
    (isOpen, awake) = (still, still)
    wait(8) { !outcomes.isEmpty }
    let took = Date().timeIntervalSince(began)
    check(outcomes == ["closed(tab: \(still))"], "\(what) was closed: \(outcomes)")
    check(questions == (seen ? 1 : 0) && took < (seen ? 1 : 2), "and that is said \(seen ? "at once" : "when the rabbit is home"): \(took)")
    wait(5) { pull.clock == nil }
    (isOpen, awake) = (true, true)
    hello()
}
// One that quits a moment later, and one that isn't among the open programs, as when it shows no window: nobody knows about that.
grabbed = { _ in }
for (after, left, most) in [(0.5, true, 1.5), (0, false, 7)] {
    var outcome = ""
    let began = Date(), lookout = Lookout(aside: URL(fileURLWithPath: "/none")) { _ in nil }
    isOpen = left
    lookout.take(Lookout.Page(browser: chrome, host: 1, tab: 7)) { outcome = "\($0)" }
    DispatchQueue.main.asyncAfter(deadline: .now() + after) { isOpen = false }
    wait(8) { !outcome.isEmpty }
    let took = Date().timeIntervalSince(began)
    check(left ? outcome == "closed(tab: false)" && took < most : !outcome.hasPrefix("closed") && took > 5, "\(left ? "it quits while it looks" : "without a sign of it, it isn't called closed"): \(outcome) \(took)")
}
// Aside is asked through its own tool, which says that it didn't work when Aside is on its way out.
let tool = FileManager.default.temporaryDirectory.appendingPathComponent("aside-\(getpid())")
try! Data("""
    #!/usr/bin/python3 -u
    import json, sys, time
    for line in sys.stdin:
        asked = json.loads(line)
        code = asked["params"].get("arguments", {}).get("code", "") if "id" in asked else None
        if code is None: continue
        if "hear" in code: time.sleep(0.05)
        print(json.dumps({"id": asked["id"], "result": {"isError": "grab(0)" in code, "content": [{"type": "text",
            "text": 'GRABBIT-LINK:{"length":0,"closed":true}' if "grab(1)" in code else "GRABBIT-WATCHING"}]}}), flush=True)
    """.utf8).write(to: tool)
chmod(tool.path, 0o700)
Fake.windows = [(0, Lookout.aside, CGRect(x: 100, y: 100, width: 600, height: 600))]
for quits in [true, false] {
    isOpen = true
    var outcome = ""
    let lookout = Lookout(aside: tool) { _ in "watch" }
    lookout.begin()
    wait(1)
    let began = Date()
    lookout.take(Lookout.Page(browser: Lookout.aside, host: 0, tab: 0)) { outcome = "\($0)" }
    if quits { DispatchQueue.main.asyncAfter(deadline: .now() + 0.4) { isOpen = false } }
    wait(4) { !outcome.isEmpty }
    check(outcome == (quits ? "closed(tab: false)" : "noAnswer") && Date().timeIntervalSince(began) < 1.6, quits ? "Aside was closed: \(outcome)" : "and one that is still there didn't answer: \(outcome)")
    if !quits {
        outcome = ""
        lookout.take(Lookout.Page(browser: Lookout.aside, host: 0, tab: 1)) { outcome = "\($0)" }
        wait(2) { !outcome.isEmpty }
        check(outcome == "closed(tab: true)", "and one whose tab was closed says so: \(outcome)")
    }
    lookout.end()
}
wait(1.2)
try? FileManager.default.removeItem(at: tool)
isOpen = true
tokens.removeAll()

// Something was saved while the rabbit was away, and the pointer is back for more before it stands still.
for (what, next) in [("looked at", { icon.peek(true) }), ("pulled down", { icon.leave(); icon.comeHome(hop: false) })] {
    icon.leave()
    icon.show(.saved)
    icon.comeHome(hop: true)
    wait(0.1)
    next()
    wait(0.6)
    check(icon.mark == .saved, "the check mark isn't lost when the rabbit is \(what) again at once")
    icon.peek(false)
    icon.show(.none)
}
icon.leave()
icon.show(.saved)
icon.comeHome(hop: true)
icon.show(.none)
wait(0.6)
check(icon.mark == .none, "and doesn't come back after it's cleared")
