// Draws Grabbit's windows and menu-bar icon offscreen with made-up grabs, so they can be looked at
// without starting Grabbit, and checks the keys. Built and run by scripts/render-previews.sh, from
// the repo's folder and with CFFIXED_USER_HOME set to an empty folder, so Grabbit's own settings and
// history are never read or written.
//
//   preview <output folder> <sample folder> [video file]
//
// Writes welcome-*.png, screen-*.png, news-*.png, menubar-*.png, menu-*.png, history-*.png and settings-*.png in light and dark,
// report-*.png, and menus.txt. Never shows a window.
import AppKit
import AVFoundation
import Carbon

let arguments = CommandLine.arguments
guard arguments.count >= 3 else {
    FileHandle.standardError.write("usage: preview <output folder> <sample folder> [video]\n".data(using: .utf8)!)
    exit(2)
}
let out = URL(fileURLWithPath: arguments[1])
let samples = URL(fileURLWithPath: arguments[2])
let video = arguments.count > 3 ? URL(fileURLWithPath: arguments[3]) : nil
let home = FileManager.default.homeDirectoryForCurrentUser
guard ProcessInfo.processInfo.environment["CFFIXED_USER_HOME"].map({ home.resolvingSymlinksInPath() == URL(fileURLWithPath: $0, isDirectory: true).resolvingSymlinksInPath() }) == true else {
    FileHandle.standardError.write("Set CFFIXED_USER_HOME to an empty folder first.\n".data(using: .utf8)!)
    exit(2)
}
let app = NSApplication.shared
app.setActivationPolicy(.prohibited)
try? FileManager.default.createDirectory(at: out, withIntermediateDirectories: true)
try? FileManager.default.createDirectory(at: samples, withIntermediateDirectories: true)

Rabbit.logo = { NSImage(contentsOfFile: "assets/appicon-1024.png") }

var failures = 0
func check(_ ok: Bool, _ what: String) {
    print((ok ? "ok    " : "FAIL  ") + what)
    if !ok { failures += 1 }
}

func wait(_ seconds: TimeInterval) {
    let until = Date().addingTimeInterval(seconds)
    while Date() < until { RunLoop.main.run(mode: .default, before: Date().addingTimeInterval(0.05)) }
}

func write(_ rep: NSBitmapImageRep, _ name: String) {
    let file = out.appendingPathComponent(name)
    try? rep.representation(using: .png, properties: [:])?.write(to: file)
    print(file.path)
}

/// The glass behind toolbar items is made by the window server from what's on screen. Offscreen it
/// comes out as a white blob, also in a plain window with Apple's own search item. So it's hidden
/// while drawing, and a flat pill stands in for it.
func replaceGlass(in view: NSView) {
    if String(describing: type(of: view)) == "NSGlassEffectView", !view.isHidden, let parent = view.superview {
        let pill = NSBox(frame: view.frame)
        pill.boxType = .custom
        pill.cornerRadius = view.frame.height / 2
        pill.borderColor = .separatorColor
        pill.fillColor = .quaternaryLabelColor.withAlphaComponent(0.06)
        view.isHidden = true
        parent.addSubview(pill, positioned: .below, relativeTo: view)
    }
    view.subviews.forEach(replaceGlass)
}

/// Draws a window with its title bar and toolbar, in light and dark.
/// An alert has its own background, which stays white offscreen, so it's only drawn in light.
func snap(_ window: NSWindow, _ name: String, alert: Bool = false) {
    for dark in alert ? [false] : [false, true] {
        window.appearance = NSAppearance(named: dark ? .darkAqua : .aqua)
        window.contentView?.layoutSubtreeIfNeeded()
        wait(0.4)
        guard let view = window.contentView?.superview else { return }
        replaceGlass(in: view)
        view.layoutSubtreeIfNeeded()
        guard let rep = view.bitmapImageRepForCachingDisplay(in: view.bounds) else { return }
        view.cacheDisplay(in: view.bounds, to: rep)
        write(rep, "\(name)-\(dark ? "dark" : "light").png")
    }
}

func press(_ code: UInt16, _ text: String = "", in window: NSWindow) {
    let event = NSEvent.keyEvent(with: .keyDown, location: .zero, modifierFlags: [], timestamp: 0,
                                 windowNumber: window.windowNumber, context: nil, characters: text,
                                 charactersIgnoringModifiers: text, isARepeat: false, keyCode: code)!
    (window.firstResponder ?? window).keyDown(with: event)
}

/// A made-up photo: a soft gradient sky, a horizon and a sun, in the given size.
func samplePicture(_ name: String, width: Int, height: Int, hue: CGFloat) -> String {
    let url = samples.appendingPathComponent(name)
    let rep = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: width, pixelsHigh: height, bitsPerSample: 8,
                               samplesPerPixel: 4, hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB,
                               bytesPerRow: 0, bitsPerPixel: 0)!
    NSGraphicsContext.saveGraphicsState()
    NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: rep)
    let bounds = NSRect(x: 0, y: 0, width: width, height: height)
    NSGradient(colors: [NSColor(hue: hue, saturation: 0.55, brightness: 0.95, alpha: 1),
                        NSColor(hue: (hue + 0.12).truncatingRemainder(dividingBy: 1), saturation: 0.7, brightness: 0.45, alpha: 1)])!
        .draw(in: bounds, angle: -90)
    NSColor(hue: (hue + 0.08).truncatingRemainder(dividingBy: 1), saturation: 0.35, brightness: 1, alpha: 0.9).setFill()
    let sun = CGFloat(min(width, height)) * 0.22
    NSBezierPath(ovalIn: NSRect(x: CGFloat(width) * 0.62, y: CGFloat(height) * 0.45, width: sun, height: sun)).fill()
    NSColor(hue: (hue + 0.5).truncatingRemainder(dividingBy: 1), saturation: 0.5, brightness: 0.25, alpha: 1).setFill()
    let ground = NSBezierPath()
    ground.move(to: .zero)
    ground.line(to: NSPoint(x: 0, y: CGFloat(height) * 0.32))
    ground.curve(to: NSPoint(x: CGFloat(width), y: CGFloat(height) * 0.26),
                 controlPoint1: NSPoint(x: CGFloat(width) * 0.3, y: CGFloat(height) * 0.48),
                 controlPoint2: NSPoint(x: CGFloat(width) * 0.6, y: CGFloat(height) * 0.12))
    ground.line(to: NSPoint(x: CGFloat(width), y: 0))
    ground.fill()
    NSGraphicsContext.restoreGraphicsState()
    try? rep.representation(using: .jpeg, properties: [.compressionFactor: 0.85])!.write(to: url)
    return url.path
}

let now = Date()
func ago(_ hours: Double) -> Date { now.addingTimeInterval(-hours * 3600) }
var grabs: [Grab] = []
func add(_ files: [String], _ page: String, _ site: String, _ account: String?, _ date: Date) {
    grabs.append(Grab(id: UUID().uuidString, date: date, files: files, page: page, site: site, account: account))
}
add([samplePicture("2026-12-21_@fjordfilm_Instagram_C0ffee_01.jpg", width: 1080, height: 1350, hue: 0.58),
     samplePicture("2026-12-21_@fjordfilm_Instagram_C0ffee_02.jpg", width: 1080, height: 1350, hue: 0.62),
     samplePicture("2026-12-21_@fjordfilm_Instagram_C0ffee_03.jpg", width: 1080, height: 1350, hue: 0.66)],
    "https://www.instagram.com/p/C0ffee/", "Instagram", "fjordfilm", ago(0.2))
if let video {
    let copy = samples.appendingPathComponent("2026-12-21_YouTube_Sample123_01.mp4")
    try? FileManager.default.removeItem(at: copy)
    try? FileManager.default.copyItem(at: video, to: copy)
    add([copy.path], "https://www.youtube.com/watch?v=Sample123", "YouTube", "@paperboat", ago(1.5))
}
add([samplePicture("2026-12-21_X_1871_01.jpg", width: 1600, height: 900, hue: 0.08)],
    "https://x.com/lanternco/status/1871", "X (Twitter)", "lanternco", ago(3))
add([samplePicture("2026-12-20_Pinterest_9876_01.jpg", width: 736, height: 1104, hue: 0.92)],
    "https://www.pinterest.com/pin/9876/", "Pinterest", "mossandpine", ago(26))
add([samplePicture("2026-12-20_Reddit_abc123_01.jpg", width: 1200, height: 1200, hue: 0.33)],
    "https://www.reddit.com/comments/abc123/", "Reddit", "quietharbor", ago(30))
add([samplePicture("2026-12-19_Web_8f2a_01.jpg", width: 2048, height: 1365, hue: 0.12)],
    "https://unsplash.com/photos/mountain", "unsplash.com", nil, ago(50))
add([samplePicture("2026-12-18_Behance_999_01.jpg", width: 1400, height: 1050, hue: 0.75),
     samplePicture("2026-12-18_Behance_999_02.jpg", width: 1400, height: 1050, hue: 0.8)],
    "https://www.behance.net/gallery/999", "Behance", "studio_nord", ago(75))
add([samplePicture("2026-12-17_Vimeo_7697_01.jpg", width: 1920, height: 800, hue: 0.5)],
    "https://vimeo.com/7697", "Vimeo", "Lumen Films", ago(98))

// One on a drive that isn't connected, and one whose file was deleted.
add(["/Volumes/GrabbitPreviewDrive/2026-12-16_Instagram_B0b_01.jpg"],
    "https://www.instagram.com/p/B0b/", "Instagram", "tidepool", ago(120))
add([samples.appendingPathComponent("deleted.jpg").path], "https://example.com/", "example.com", nil, ago(130))

let history = History(file: samples.appendingPathComponent("history.json"), grabs: grabs)
let before = history.grabs.count
var scanned = false
history.prune { scanned = true }
while !scanned { RunLoop.main.run(until: Date().addingTimeInterval(0.02)) }
let pruned = "Pruning kept \(history.listed.count) of \(before) grabs (the deleted file's grab goes, the missing drive's stays)."
let controller = HistoryWindow(history: history)
controller.build()
let window = controller.window!
window.setFrameAutosaveName("")
window.setContentSize(NSSize(width: 880, height: 600))

controller.reload()
wait(3)  // Quick Look thumbnails are made in the background.
window.makeFirstResponder(controller.collection)
controller.collection.selectItems(at: [IndexPath(item: 1, section: 0)], scrollPosition: [])
(controller.collection.item(at: 2)?.view as? CellView)?.hovered = true
snap(window, "history")
(controller.collection.item(at: 2)?.view as? CellView)?.hovered = false
controller.search("insta")
snap(window, "history-search")
controller.search("cat videos")
snap(window, "history-nomatch")

// The keys.
var selection: [Int] { controller.collection.selectionIndexPaths.map(\.item).sorted() }
press(53, "\u{1b}", in: window)
check(controller.shown.count == history.grabs.count, "Escape shows everything again after a search")
controller.collection.deselectAll(nil)
press(124, "\u{f703}", in: window)
check(selection == [0], "an arrow starts at the first grab")
press(124, "\u{f703}", in: window)
check(selection == [1], "right arrow moves on: \(selection)")
press(125, "\u{f701}", in: window)
check(selection == [5], "down arrow goes a row down: \(selection)")
let second = history.grabs[5].id
let total = history.grabs.count
press(51, "\u{7f}", in: window)
check(history.grabs.count == total - 1 && !history.grabs.contains { $0.id == second } && selection == [5],
      "Delete removes the grab from the history and selects the next")
window.undoManager?.undo()
check(history.grabs.count == total && history.grabs[5].id == second && selection == [5], "undo puts it back in its place")
history.record(files: history.grabs[2].files, page: nil, site: nil, account: nil)
controller.reload()
check(controller.selected.map(\.id) == [second], "a new grab keeps the selection")
press(53, "\u{1b}", in: window)
check(selection.isEmpty, "Escape clears the selection")
controller.find(nil)
check(window.firstResponder is NSTextView, "⌘F goes to the search field")
(window.firstResponder as? NSTextView)?.insertText("insta", replacementRange: NSRange(location: 0, length: 0))
wait(0.1)
check(controller.shown.count == 2, "typing filters the grid")
controller.search("")
_ = controller.control(controller.searchField!, textView: NSTextView(), doCommandBy: #selector(NSResponder.moveDown))
check(window.firstResponder === controller.collection && selection == [0], "down arrow leaves the search for the grid")
let again = controller.selected[0]
press(51, "\u{7f}", in: window)
history.record(files: again.files, page: again.page, site: again.site, account: again.account)
window.undoManager?.undo()
check(history.grabs.count == total && Set(history.grabs.map(\.files)).count == total,
      "undo leaves one of a grab that was removed and then grabbed again")

// Dragging the Instagram post puts all three files on the pasteboard, as file URLs.
let carousel = history.grabs.firstIndex { $0.files.count == 3 }!
let drag = NSPasteboard(name: NSPasteboard.Name("GrabbitPreviewDrag"))
controller.search("")
_ = controller.collectionView(controller.collection, writeItemsAt: [IndexPath(item: carousel, section: 0)], to: drag)
let dragged = (drag.readObjects(forClasses: [NSURL.self], options: [.urlReadingFileURLsOnly: true]) as? [URL]) ?? []
drag.releaseGlobally()

// The window can stay open while a drive is connected, and while the day changes.
do {
    let folder = samples.appendingPathComponent("Drive"), file = folder.appendingPathComponent("a.jpg").path
    try? FileManager.default.removeItem(at: folder)
    let open = HistoryWindow(history: History(file: samples.appendingPathComponent("open.json"), grabs: [
        Grab(id: "1", date: Date(), files: [file], page: nil, site: "Drive")]))
    open.build()
    open.window!.setFrameAutosaveName("")
    open.reload()
    wait(0.1)
    var cell: CellView? { open.collection.item(at: 0)?.view as? CellView }
    let away = cell?.missing != nil
    try? FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
    try? FileManager.default.copyItem(atPath: samplePicture("drive.jpg", width: 400, height: 300, hue: 0.2), toPath: file)
    NSWorkspace.shared.notificationCenter.post(name: NSWorkspace.didMountNotification, object: nil)
    wait(0.1)
    let back = cell.map { $0.missing == nil } ?? false
    try? FileManager.default.removeItem(at: folder)
    NotificationCenter.default.post(name: .NSCalendarDayChanged, object: nil)
    wait(0.1)
    check(away && back && cell?.missing != nil, "a history that is open notices a drive and a new day")
    let full = CellView(frame: .zero)
    full.picture = NSImage(size: NSSize(width: 40, height: 40))
    open.collection.addSubview(full)
    HistoryWindow.linger = 0.1
    open.window!.close()
    let kept = full.picture != nil
    wait(0.3)
    check(kept && full.picture == nil, "one that is closed lets go of its pictures, but not at once")
}

// The search follows the Mac's language, and the names of the sites are English in all of them.
do {
    let turkish = Locale(identifier: "tr_TR"), norwegian = Locale(identifier: "nb_NO")
    check(["instagram", "INSTAGRAM", "imdb"].allSatisfy { Grab.finds($0, in: "Instagram IMDb", turkish) } && Grab.finds("ışık", in: "IŞIK", turkish),
          "a Mac in Turkish finds Instagram too, and Turkish names")
    check(["blåbær", "BJØRN", "ærlig", "bla\u{30a}bær"].allSatisfy { Grab.finds($0, in: "Bjørn Blåbær Ærlig", norwegian) }
          && !Grab.finds("bær", in: "bar", norwegian), "and one in Norwegian finds æ, ø and å")
}

// Someone crops a picture and saves it in the same place.
do {
    let file = URL(fileURLWithPath: samplePicture("cropped.jpg", width: 400, height: 300, hue: 0.1)), size = CGSize(width: 280, height: 280)
    func shape() -> CGFloat {
        var shape: CGFloat = 0
        Thumbnails.shared.load(file, size: size, scale: 1) { shape = $0.size.width / $0.size.height }
        for _ in 0..<100 where shape == 0 { wait(0.05) }
        return shape
    }
    let before = shape()
    _ = samplePicture("cropped.jpg", width: 300, height: 400, hue: 0.6)
    check(before > 1.2 && shape() < 0.8, "a picture that was changed after it was saved is shown as it is now")
}

let empty = HistoryWindow(history: History(file: samples.appendingPathComponent("empty.json"), grabs: []))
empty.build()
empty.window!.setFrameAutosaveName("")
empty.window!.setContentSize(NSSize(width: 640, height: 420))
empty.reload()
snap(empty.window!, "history-empty")

// The settings window, with the settings of a first run.
let settings = SettingsWindow.shared
settings.runDoctor = { $0([["ok": true]]) }
settings.connections = { $0([:]) }
settings.build()
settings.refresh()
settings.checkTools()
settings.newsButton.isHidden = false  // The previews have no version, and so nothing new.
wait(1)
for pane in SettingsWindow.Pane.allCases {
    settings.open(pane)
    snap(settings.window!, "settings-\(pane.rawValue.lowercased())")
}
settings.open(.files)
func button(_ title: String, in view: NSView?) -> NSButton? {
    (view as? NSButton).flatMap { $0.title == title ? $0 : nil } ?? view?.subviews.lazy.compactMap { button(title, in: $0) }.first
}
func shows(_ text: String, in view: NSView?) -> Bool {
    (view as? NSTextField)?.stringValue.hasPrefix(text) == true || view?.subviews.contains { shows(text, in: $0) } == true
}
/// What VoiceOver calls a button, for those who don't see the line it's on.
func spoken(_ title: String) -> String? { button(title, in: settings.window!.contentView)?.accessibilityLabel() }
check(spoken("⌃⌥S") == "Shortcut: Control-Option-S" && spoken("Choose…") == "Choose the folder to save to" && spoken("Set Up…") == "Set up a browser",
      "VoiceOver says what the buttons in Settings are for")
var heard: [String] = []
(settings.announce, settings.tryShortcut) = ({ heard.append($0) }, { _ in "Another app has it." })
settings.apply(.standard)
check(heard == ["Another app has it."] && shows("Another app has it.", in: settings.window!.contentView), "and why new keys can't be used")
settings.tryShortcut = { _ in nil }
settings.notificationsBlocked = { $0(true) }
settings.connections = { $0(["Chrome": "", "Arc": UpdateFiles.current]) }
settings.refresh()
check(spoken("Open Page") == "Open the page with the browser’s extensions", "and when one of them does something else")
let signs = { settings.window!.toolbar!.items.filter { $0.toolTip != nil }.map(\.label) }
check(signs() == ["General", "Browser"], "and from the others, there's a sign on the button that leads there: \(signs())")
for pane in [SettingsWindow.Pane.browser, .general] {
    settings.open(pane)
    snap(settings.window!, "settings-attention-\(pane.rawValue.lowercased())")
}
settings.open(.files)
// macOS answers the same when someone said no and when they haven't answered yet.
check(shows("Not allowed for Grabbit in System Settings.", in: settings.window!.contentView), "Settings says when macOS holds back notifications")
check(shows(Notifier.reloadAdvice(["Chrome"]), in: settings.window!.contentView),
      "Settings says when a browser has an old extension")
settings.notificationsBlocked = { $0(false) }
settings.connections = { $0([:]) }
settings.refresh()
check(signs().isEmpty, "and none when it's put right")
do {
    let doctor = settings.runDoctor
    var answers: [([[String: Any]]) -> Void] = []
    settings.runDoctor = { answers.append($0) }
    settings.checkTools()
    answers[0]([["ok": false]])
    check(signs() == ["General"], "there's a sign when the download tools don't run")
    settings.checkTools()
    settings.checkTools()
    answers[2]([["ok": true]])
    answers[1]([])
    check(signs().isEmpty, "and none when they do, also when an older answer comes last")
    settings.runDoctor = doctor
    settings.checkTools()
    // Plugged in again while Settings is open.
    let config = Config.shared, drive = samples.appendingPathComponent("Drive", isDirectory: true)
    try? FileManager.default.removeItem(at: drive)
    (config.sort, config.sortFolders) = (true, ["videos": drive])
    settings.refresh()
    check(signs() == ["Files"], "there's a sign when a folder is gone")
    try! FileManager.default.createDirectory(at: drive, withIntermediateDirectories: true)
    settings.windowDidBecomeKey(Notification(name: NSWindow.didBecomeKeyNotification))
    check(signs().isEmpty && !shows("Can’t find", in: settings.window!.contentView), "and none when it's back, without opening Settings again")
    (config.sort, config.sortFolders) = (false, [:])
    settings.refresh()
}
// Sorted into folders, with one on a drive that has been taken out.
do {
    let config = Config.shared, picker = { (view: NSView?) -> NSPopUpButton? in
        func find(_ view: NSView?) -> NSPopUpButton? {
            (view as? NSPopUpButton).flatMap { $0.pullsDown ? $0 : nil } ?? view?.subviews.lazy.compactMap { find($0) }.first
        }
        return find(view)
    }(settings.window!.contentView)!
    let low = settings.window!.contentView!.frame.height
    check(!config.sort && picker.isHidden && config.folder(for: "videos") == config.saveFolder, "nothing is sorted before someone asks")
    config.sort = true
    settings.refresh()
    check(!picker.isHidden && picker.menu!.items.dropFirst().map(\.title) == ["Pictures", "Videos", "Sounds", "Graphics"], "then there are four folders")
    check(config.folder(for: "graphics").path == config.saveFolder.path + "/Graphics", "in the save folder")
    snap(settings.window!, "settings-sorted")
    let films = samples.appendingPathComponent("Films", isDirectory: true)
    try! FileManager.default.createDirectory(at: films, withIntermediateDirectories: true)
    config.sortFolders = ["videos": films, "sounds": URL(fileURLWithPath: "/Volumes/Not here/Sounds", isDirectory: true)]
    settings.refresh()
    check(picker.menu!.items.dropFirst().map(\.title) == ["Pictures", "Videos → Films", "Sounds → Sounds", "Graphics"], "a folder of one's own has its name there")
    let states = picker.menu!.items.dropFirst().map { $0.submenu!.items.filter { $0.state == .on }.map(\.title) }
    check(states == [["In the Save To Folder"], ["Films"], ["Sounds"], ["In the Save To Folder"]], "and the mark")
    check(config.folder(for: "videos").path == films.path && config.folder(for: "sounds").path == config.saveFolder.path + "/Sounds", "one that isn't there isn't used")
    check(shows("Can’t find Sounds. Sounds go to ", in: settings.window!.contentView), "and Settings says so")
    snap(settings.window!, "settings-sorted-gone")
    try! FileManager.default.setAttributes([.posixPermissions: 0o500], ofItemAtPath: films.path)
    config.sortFolders["sounds"] = nil
    settings.refresh()
    let locked = shows("Can’t save in Films. Videos go to ", in: settings.window!.contentView) && config.folder(for: "videos").path == config.saveFolder.path + "/Videos"
    try! FileManager.default.setAttributes([.posixPermissions: 0o700], ofItemAtPath: films.path)
    check(locked, "one that can't be written in isn't used either, and Settings says so")
    config.sortFolders["sounds"] = URL(fileURLWithPath: "/Volumes/Not here/Sounds", isDirectory: true)
    settings.refresh()
    let back = picker.menu!.items[3].submenu!.items[0]
    NSApp.sendAction(back.action!, to: back.target, from: back)
    check(config.sortFolders.keys.sorted() == ["videos"] && !shows("Can’t find", in: settings.window!.contentView), "it can go back to the save folder")
    (config.sort, config.sortFolders) = (false, [:])
    settings.refresh()
    check(settings.window!.contentView!.frame.height == low, "and nothing is left of it when it's off")
}
// Each part of it is seen whole on the smallest screen a Mac has had: 1280 × 800 has 640 left in the window with a large Dock.
let tallest = { settings.window!.contentLayoutRect.height }
settings.room = 2000
for pane in SettingsWindow.Pane.allCases {
    settings.open(pane)
    settings.refresh()
    let paper = (settings.window!.contentView as? NSScrollView)?.documentView
    check(tallest() < 480 && paper?.frame.height == tallest(), "\(pane.rawValue) is seen without scrolling: \(tallest())")
    check(paper?.enclosingScrollView?.hasVerticalScroller == false, "and no scroll bar blinks when the window grows")
}
// Also with everything there is to say in them.
do {
    let config = Config.shared, doctor = settings.runDoctor
    (config.sort, config.sortFolders) = (true, ["graphics": URL(fileURLWithPath: "/Volumes/Not here/Everything I have drawn", isDirectory: true)])
    settings.notificationsBlocked = { $0(true) }
    settings.connections = { $0(["Brave": "", "Chrome": "", "Edge": "", "Vivaldi": ""]) }
    settings.runDoctor = { $0([]) }
    settings.checkTools()
    for pane in SettingsWindow.Pane.allCases {
        settings.open(pane)
        settings.refresh()
        check(tallest() < 480, "\(pane.rawValue) also when something is wrong: \(tallest())")
    }
    settings.notificationsBlocked = { $0(false) }
    settings.connections = { $0([:]) }
    settings.runDoctor = doctor
    settings.checkTools()
    (config.sort, config.sortFolders) = (false, [:])
    settings.refresh()
}
settings.open(.files)
let whole = tallest()
settings.room = 260
settings.refresh()
check(tallest() == 260, "Settings is no taller than a small screen has room for")
check((settings.window!.contentView as? NSScrollView)?.hasVerticalScroller == true, "with a scroll bar then")
let paper = (settings.window!.contentView as? NSScrollView)?.documentView
check(paper?.visibleRect.minY == 0 && paper?.frame.height == whole, "begins at the top, and the rest can be scrolled to")
snap(settings.window!, "settings-small")
settings.room = 2000
settings.refresh()
check(tallest() == whole, "and is all there again on a larger one")
let top = settings.window!.frame.maxY
settings.open(.browser)
check(settings.window!.frame.maxY == top && tallest() < whole, "the top stays where it is when another part is shown")
settings.open(.files)
settings.room = nil
settings.refresh()
// Use login lists the browsers that are on this Mac, also those that came while Grabbit was open.
func logins(in view: NSView?) -> [String]? {
    if let popup = view as? NSPopUpButton, popup.accessibilityLabel() == "Use login" { return popup.itemTitles }
    return view?.subviews.lazy.compactMap { logins(in: $0) }.first
}
do {
    let support = home.appendingPathComponent("Library/Application Support")
    let before = logins(in: settings.window!.contentView)
    try? FileManager.default.createDirectory(at: support.appendingPathComponent("Firefox/Profiles"), withIntermediateDirectories: true)
    settings.refresh()
    check(before == ["Off", "Safari"] && logins(in: settings.window!.contentView) == ["Off", "Safari", "Firefox"], "Use login has a browser that came after Grabbit was opened")
    // Opera's setup makes a folder for Chrome, also without Chrome.
    for path in ["Google/Chrome/NativeMessagingHosts", "Microsoft Edge/Profile 2"] {
        try? FileManager.default.createDirectory(at: support.appendingPathComponent(path), withIntermediateDirectories: true)
    }
    settings.refresh()
    check(logins(in: settings.window!.contentView) == ["Off", "Safari", "Firefox", "Edge"], "and one where the first profile is deleted, but not one that isn't there")
}
func toggle(_ label: String, in view: NSView?) -> NSSwitch? {
    (view as? NSSwitch).flatMap { $0.accessibilityLabel() == label ? $0 : nil } ?? view?.subviews.lazy.compactMap { toggle(label, in: $0) }.first
}
let counted = toggle("Count this Mac", in: settings.window!.contentView)
let atFirst = counted?.state
counted?.performClick(nil)
check(atFirst == .on && !Config.shared.counted, "a Mac is counted until someone turns it off")
counted?.performClick(nil)
check(Config.shared.counted, "and can be turned on again")
for (label, setting) in [("Update Grabbit automatically", \Config.autoUpdate), ("Save every picture in a post", \Config.wholePosts), ("Save WebP as JPEG or PNG", \Config.commonPictures), ("Save caption and credit in the file", \Config.details)] {
    let control = toggle(label, in: settings.window!.contentView)
    let atFirst = control?.state
    control?.performClick(nil)
    check(atFirst == .on && !Config.shared[keyPath: setting], "“\(label)” is on until someone turns it off")
    control?.performClick(nil)
    check(Config.shared[keyPath: setting], "and can be turned on again")
}

// All of the last haul for ⌘V, on a clipboard of its own.
do {
    let clip = NSPasteboard.withUniqueName(), home = samples.appendingPathComponent("haul"), now = Date()
    defer { clip.releaseGlobally() }
    try? FileManager.default.createDirectory(at: home, withIntermediateDirectories: true)
    let files = ["one.jpg", "æ ø.png", "three.mp4"].map { home.appendingPathComponent($0) }
    files.forEach { try? Data("x".utf8).write(to: $0) }
    let haul = History(file: home.appendingPathComponent("haul.json"), grabs: [])
    var said = "", mark = MenuBarRabbit.Mark.none
    func copy(_ waiting: [Date] = []) -> [String] {
        (said, mark) = ("", .none)
        Haul.copy(haul, waiting: waiting, to: clip) { (said, mark) = ($0, $1) }
        return (clip.readObjects(forClasses: [NSURL.self]) as? [URL] ?? []).map(\.lastPathComponent)
    }
    clip.setString("mine", forType: .string)
    check(copy().isEmpty && mark == .failed && clip.string(forType: .string) == "mine", "with nothing grabbed, what was copied stays")
    for file in files { haul.record(files: [file.path], page: nil, site: nil, account: nil, date: now) }
    check(copy() == ["one.jpg", "æ ø.png", "three.mp4"] && mark == .note("✓") && said == "Copied 3 files. Paste with ⌘V.", "everything is copied, the first one first: \(said)")
    check(copy([now.addingTimeInterval(5)]).count == 3 && mark == .note("!") && said == "Copied 3 files. 1 more on the way.", "it says when one is still on its way: \(said)")
    clip.clearContents()
    check(copy([now.addingTimeInterval(1200)]).isEmpty && mark == .failed, "the first of a new haul is waited for, and the old one isn't copied instead")
    try? FileManager.default.removeItem(at: files[0])
    check(copy() == ["æ ø.png", "three.mp4"] && mark == .note("!") && said == "Copied 2 of 3 files. 1 can’t be found.", "and when one is gone: \(said)")
    haul.record(files: ["/Volumes/Taken out/four.jpg"], page: nil, site: nil, account: nil, date: now)
    check(copy().count == 2 && said == "Copied 2 of 4 files. 2 can’t be found.", "the same words for a drive that was taken out, where nothing is moved or deleted: \(said)")
    try? FileManager.default.removeItem(at: home)
    clip.clearContents()
    clip.setString("mine", forType: .string)
    check(copy().isEmpty && mark == .failed && clip.string(forType: .string) == "mine", "with all of them gone, what was copied stays")
}

// The other shortcuts can be left to other apps, one at a time. Tried on keys nobody uses.
do {
    let config = Config.shared, usual = config.shortcut
    config.shortcut = Shortcut(keyCode: UInt32(kVK_F20), modifiers: UInt32(controlKey | optionKey), label: "F20")
    settings.onChange = { Hotkey.registerOthers() }
    settings.refresh()
    settings.onChange()
    let more = config.shortcut.withOneMore!, sound = config.shortcut.forSound!, copy = config.shortcut.forCopy!
    check(Hotkey.moment.held == more && Hotkey.sound.held == sound && Hotkey.copy.held == copy, "all are on until someone turns them off")
    let last = toggle("Shortcut that copies what you just grabbed", in: settings.window!.contentView)
    last?.performClick(nil)
    check(!config.copyShortcut && config.soundShortcut && Hotkey.copy.held == nil && Hotkey.sound.held == sound, "the one that copies can be turned off alone")
    check(News.all[0].text.hasPrefix("Turn on the shortcut"), "and then the news says so")
    last?.performClick(nil)
    check(config.copyShortcut && Hotkey.copy.held == copy && shows("⌃⌥C", in: settings.window!.contentView), "and on again")
    check(News.all.contains { $0.text.contains("press \(sound.display).") }, "the news names the keys this Mac has for the sound")
    check(Hotkey.grab.register(more) == OSStatus(eventHotKeyExistsErr), "and then the keys are taken")
    let first = toggle("Shortcut for the picture a video shows", in: settings.window!.contentView)
    let second = toggle("Shortcut for the sound of a video", in: settings.window!.contentView)
    first?.performClick(nil)
    check(!config.momentShortcut && config.soundShortcut && Hotkey.moment.held == nil && Hotkey.sound.held == sound, "one can be turned off alone")
    check(Hotkey.grab.register(more) == noErr, "and its keys are free right away")
    Hotkey.grab.release()
    first?.performClick(nil)
    second?.performClick(nil)
    check(config.momentShortcut && !config.soundShortcut && Hotkey.moment.held == more && Hotkey.sound.held == nil, "and the other one")
    check(!News.all.contains { $0.text.contains("⌘") } && News.all.contains { $0.text.contains("Save Sound") }, "and then the news names the menu instead")
    config.shortcut = Shortcut(keyCode: UInt32(kVK_F19), modifiers: UInt32(cmdKey), label: "F19")
    settings.onChange()
    settings.refresh()
    check(Hotkey.moment.held == config.shortcut.withOneMore && Hotkey.sound.held == nil && second?.state == .off, "they follow the main one, and stay off")
    check(shows("⌃⇧⌘F19", in: settings.window!.contentView) && shows("⌃⌥⌘F19", in: settings.window!.contentView), "Settings names their keys")
    config.shortcut = Shortcut(keyCode: UInt32(kVK_F20), modifiers: UInt32(controlKey | optionKey | shiftKey | cmdKey), label: "F20")
    settings.refresh()
    check(first?.isEnabled == false && shows("No keys left", in: settings.window!.contentView), "and says when there are none left")
    Hotkey.releaseOthers()
    config.shortcut = usual
    settings.refresh()
    settings.open(.shortcuts)
    snap(settings.window!, "settings-shortcut-off")
    let entry = NSMenuItem()
    Menus.setKeys(entry, config.shortcut.forSound)
    let with = entry.keyEquivalent
    Menus.setKeys(entry, nil)
    check(with == "s" && entry.keyEquivalent.isEmpty, "the menu shows no keys for one that is off")
    second?.performClick(nil)
    check(config.soundShortcut, "and it can be turned on again")
    Hotkey.releaseOthers()
    settings.onChange = {}
}
let pageGrab = Grab(id: "1", date: Date(), files: ["/a.jpg"], page: "https://www.vg.no/a", site: "vg.no", by: "Kari Nordmann / NTB")
check(pageGrab.credit == "Photo: Kari Nordmann / NTB", "the credit is the page's own, when it has one")
let shortcutButton = button(Config.shared.shortcut.display, in: settings.window!.contentView)
shortcutButton?.performClick(nil)
check(shows("Hold ⌃, ⌥ or ⌘ and press a key. Escape cancels.", in: settings.window!.contentView), "a click on the shortcut waits for keys")
check(spoken("Press Keys…") == "Press the new keys", "and VoiceOver says so")
shortcutButton?.performClick(nil)
check(shows("Click the keys to change them.", in: settings.window!.contentView), "another click cancels")
shortcutButton?.performClick(nil)
settings.open(.files)
check(shows("Click the keys to change them.", in: settings.window!.contentView), "and so does leaving for another part of Settings")
settings.open(.shortcuts)
do {
    // While it waits, someone can go to another of Grabbit's windows and close it with ⌘W. Without the last monitor, it would beep.
    var passed = false
    shortcutButton?.performClick(nil)
    let last = NSEvent.addLocalMonitorForEvents(matching: .keyDown) { _ in passed = true; return nil }!
    NSApp.sendEvent(NSEvent.keyEvent(with: .keyDown, location: .zero, modifierFlags: .command, timestamp: 0, windowNumber: empty.window!.windowNumber, context: nil,
                                     characters: "w", charactersIgnoringModifiers: "w", isARepeat: false, keyCode: UInt16(kVK_ANSI_W))!)
    check(passed && Config.shared.shortcut == .standard, "keys pressed in another window meanwhile are for that one")
    shortcutButton?.performClick(nil)
    NSEvent.removeMonitor(last)
}
// With Control held, a key can arrive as a control character. ⇧ makes another character of it.
func label(_ characters: String, _ flags: NSEvent.ModifierFlags) -> String? {
    NSEvent.keyEvent(with: .keyDown, location: .zero, modifierFlags: flags, timestamp: 0, windowNumber: 0, context: nil,
                     characters: characters, charactersIgnoringModifiers: characters, isARepeat: false, keyCode: 1)
        .flatMap(SettingsWindow.shortcut)?.label
}
let plain = label("s", [.option])
check(plain?.count == 1 && label("\u{13}", [.control, .option]) == plain && label("!", [.control, .shift]) == plain,
      "a shortcut shows the key's own letter, also with Control and Shift")

// The names of the buttons come from the browser's own language files. These are made up, in Chrome's format.
func pack(_ texts: [(Int, String)], edge: Bool = false) -> Data {
    func bytes(_ value: Int, _ size: Int) -> [UInt8] { (0..<size).map { UInt8(value >> (8 * $0) & 255) } }
    let size = edge ? 4 : 2
    var data = Data(bytes(5, 4) + bytes(1, 4) + bytes(texts.count, size) + bytes(0, size))
    var place = data.count + (texts.count + 1) * (size + 4)
    for (number, text) in texts { data += bytes(number, size) + bytes(place, 4); place += text.utf8.count }
    data += bytes(0, size) + bytes(place, 4)
    return texts.reduce(data) { $0 + Data($1.1.utf8) }
}
func put(_ data: Data, _ path: String) {
    let file = samples.appendingPathComponent(path)
    try? FileManager.default.createDirectory(at: file.deletingLastPathComponent(), withIntermediateDirectories: true)
    try? data.write(to: file)
}
let framework = "Browser.app/Contents/Frameworks/Browser Framework.framework/", resources = framework + "Versions/1/Resources/"
put(pack([(7, "Cancel"), (40, "Developer mode"), (41, "Load unpacked")]), resources + "en.lproj/locale.pak")
put(pack([(7, "Abbrechen"), (40, "Entwicklermodus "), (41, "Entpackte Erweiterung laden")]), resources + "de.lproj/locale.pak")
put(pack([(7, "Abbrechen")]), resources + "de_FEMININE.lproj/locale.pak")
put(Data("broken".utf8), resources + "fr.lproj/locale.pak")
try? FileManager.default.createSymbolicLink(atPath: samples.appendingPathComponent(framework + "Resources").path, withDestinationPath: "Versions/1/Resources")
let edges = "Edge.app/Contents/Frameworks/Edge Framework.framework/Resources/"
put(pack([(70001, "Developer mode"), (70002, "Load Unpacked")], edge: true), edges + "en.lproj/locale.pak")
put(pack([(70001, "Utviklermodus"), (70002, "Last inn utpakket")], edge: true), edges + "nb.lproj/locale.pak")
let button = "\nabout-debugging-tmp-extension-install-button = "
put(Data("x\(button)Load Temporary Add-on…\nx\(button)Temporäres Add-on laden…\ny".utf8), "Fox.app/Contents/Resources/browser/omni.ja")
put(pack([(7, "إلغاء"), (40, "وضع مطوّر البرامج"), (41, "تحميل إضافة تم فك حزمتها")]), resources + "ar.lproj/locale.pak")
put(pack([(70001, "وضع المطور"), (70002, "تحميل غير مضغوط")], edge: true), edges + "ar.lproj/locale.pak")
put(Data("x\(button)Load Temporary Add-on…\nx\(button)حمّل إضافة مؤقتة…\ny".utf8), "Arabic Fox.app/Contents/Resources/browser/omni.ja")
let arabic = ["Chrome": "Browser.app", "Edge": "Edge.app", "Firefox": "Arabic Fox.app"].mapValues(samples.appendingPathComponent)
/// The Mac's language, for this run only.
func speak(_ language: String) { UserDefaults.standard.setVolatileDomain(["AppleLanguages": [language]], forName: UserDefaults.argumentDomain) }
let made = samples.appendingPathComponent("Browser.app"), fox = samples.appendingPathComponent("Fox.app")
check(BrowserWords.chromium(made, languages: ["de-AT", "en"]).map { [$0.mode, $0.load] } == ["Entwicklermodus", "Entpackte Erweiterung laden"],
      "the setup names Chrome's buttons in the Mac's language")
check(BrowserWords.chromium(samples.appendingPathComponent("Edge.app"), languages: ["nb-NO"])?.load == "Last inn utpakket", "and Edge's, which has its own kind of file")
check(BrowserWords.chromium(made, languages: ["xh"])?.mode == "Developer mode", "a language the browser doesn't have gives the English names")
check(BrowserWords.chromium(made, languages: ["fr"]) == nil && BrowserWords.chromium(fox) == nil, "a language file it can't read gives none")
check(BrowserWords.firefox(fox) == "Temporäres Add-on laden…" && BrowserWords.firefox(made) == nil, "and Firefox's button in Firefox's own")
check(["وضع مطوّر البرامج", "מצב פיתוח", "حالت برنامه‌نویس", "ڈویلپر وضع"].allSatisfy(BrowserWords.rightToLeft)
      && !["Developer mode", "Entwicklermodus", "デベロッパー モード", "Режим разработчика"].contains(where: BrowserWords.rightToLeft), "Arabic, Hebrew, Persian and Urdu go from right to left, and nothing else")

// The welcome window, step by step. The browsers are made up, so it looks the same on every Mac.
let welcome = Onboarding.shared
let globe = NSImage(systemSymbolName: "globe", accessibilityDescription: nil)!
let chrome = NSWorkspace.shared.urlForApplication(withBundleIdentifier: "com.google.Chrome")
    .map { NSWorkspace.shared.icon(forFile: $0.path) } ?? globe
welcome.browsersToSetUp = { [.init(name: "Chrome", icon: chrome, isDefault: true), .init(name: "Firefox", icon: globe, family: .firefox)] }
// Without this, the browsers that are really connected on this Mac would count, and take over the steps.
var connected: [String] = []
welcome.findConnected = { $0(connected) }
welcome.hasAside = { false }
welcome.usual = { "com.google.Chrome" }
var area = NSRect(x: 0, y: 70, width: 1440, height: 797)
welcome.area = { _ in area }
var logins = 0
welcome.startAtLogin = { if $0 { logins += 1 } else { logins -= 1 } }
func connect(_ names: [String]) { connected = names; welcome.connected(names) }
let first = History(file: samples.appendingPathComponent("first.json"), grabs: [])
/// The buttons Tab goes to, in that order, for those who have turned on Keyboard navigation in System Settings.
func tabs(_ window: NSWindow?) -> [String] {
    guard let window, var at = window.initialFirstResponder ?? window.contentView else { return [] }
    window.selectNextKeyView(nil)
    var ring: [NSView] = []
    while let next = at.nextKeyView, !ring.contains(next) { ring.append(next); at = next }
    return ring.compactMap { ($0 as? NSButton)?.isHidden == false ? ($0 as? NSButton)?.title : nil }
}
/// All the views in a window, and what VoiceOver finds there.
func inside(_ view: NSView) -> [NSView] { [view] + view.subviews.flatMap(inside) }
func heard(_ element: Any) -> [NSAccessibilityProtocol] {
    guard let element = element as? NSObject & NSAccessibilityProtocol else { return [] }
    return (element.isAccessibilityElement() ? [element] : []) + (element.accessibilityChildren() ?? []).flatMap(heard)
}
func unnamed() -> Int { heard(welcome.window!.contentView!).filter { $0.accessibilityRole() == .image && ($0.accessibilityLabel() ?? "").isEmpty }.count }
welcome.prepare(history: first)
check(welcome.steps == [.hello, .folder, .browser, .grab], "four steps with a browser that needs the extension")
welcome.window?.recalculateKeyViewLoop()  // AppKit does this when a window is shown, and then never again by itself.
check(shows("Point at a picture or video", in: welcome.window!.contentView), "the welcome says to point, with a browser that can have the extension")
snap(welcome.window!, "welcome-1-hello")
welcome.goNext()
check(tabs(welcome.window) == ["Change…", "Start Grabbit when I log in", "Back", "Continue"], "Tab reaches the buttons of the next step: \(tabs(welcome.window))")
check(unnamed() == 0, "VoiceOver doesn't stop at a picture without a name, next to the folder")
snap(welcome.window!, "welcome-2-folder")
welcome.goNext()
snap(welcome.window!, "welcome-3-browser")
check(unnamed() == 0, "nor at the icons of the browsers")
welcome.goNext()
check(welcome.steps[welcome.index] == .browser, "the big button sets up the default browser")
check(tabs(welcome.window) == ["Open Page", "Back", "Not Now", "Waiting for Chrome…"], "and those of the browser's: \(tabs(welcome.window))")
do {
    // The folder to drag is the only thing there that isn't a button from AppKit.
    let tile = inside(welcome.window!.contentView!).compactMap { $0 as? DragTile }.first!
    var ring: [NSView] = [], at: NSView = welcome.window!.contentView!, shown = 0
    while let next = at.nextKeyView, !ring.contains(next) { ring.append(next); at = next }
    tile.reveal = { _ in shown += 1 }
    check(ring.contains(tile) && tile.acceptsFirstResponder && welcome.window!.makeFirstResponder(tile), "Tab reaches the folder with the extension too")
    press(49, " ", in: welcome.window!)
    check(shown == 1, "and Space shows it in Finder")
    welcome.window!.makeFirstResponder(nil)
}
snap(welcome.window!, "welcome-3-guide")
func side(_ window: NSWindow?) -> String {
    guard let window else { return "no window" }
    return window.frame.midX < area.midX ? "left" : "right"
}
/// The window where it waits on the screen, over a sketch of Chrome's extensions page with the bookmarks showing.
func onScreen(_ window: NSWindow, _ name: String, mirrored: Bool = false) {
    window.appearance = NSAppearance(named: .aqua)
    guard let view = window.contentView?.superview, let rep = view.bitmapImageRepForCachingDisplay(in: view.bounds) else { return }
    view.cacheDisplay(in: view.bounds, to: rep)
    let picture = NSImage(size: NSSize(width: area.maxX, height: area.maxY + 30), flipped: false) { screen in
        func box(_ x: CGFloat, _ top: CGFloat, _ width: CGFloat, _ height: CGFloat, _ color: NSColor, _ radius: CGFloat = 0) {
            color.setFill()
            NSBezierPath(roundedRect: NSRect(x: mirrored ? area.maxX - x - width : area.minX + x, y: area.maxY - top - height, width: width, height: height), xRadius: radius, yRadius: radius).fill()
        }
        NSColor.gray.setFill()
        screen.fill()
        box(0, 0, area.width, area.height, .white)
        box(0, 0, area.width, 120, NSColor(white: 0.85, alpha: 1))
        box(24, 186, 128, 36, .systemTeal, 18)  // Load unpacked
        box(area.width - 153, 138, 99, 20, .systemOrange)  // Developer mode
        box(area.width - 38, 140, 26, 16, .systemOrange, 8)
        for card in 0..<Int((area.width - 48) / 400) { box(24 + CGFloat(card) * 400, 260, 380, 180, NSColor(white: 0.93, alpha: 1), 8) }
        NSColor.black.setStroke()
        rep.draw(in: window.frame)
        NSBezierPath(rect: window.frame).stroke()
        return true
    }
    if let data = picture.tiffRepresentation, let flat = NSBitmapImageRep(data: data) { write(flat, name + ".png") }
}
onScreen(welcome.window!, "screen-usual")
check(side(welcome.window) == "right", "the setup waits at the right, away from the buttons of the extensions page")
check(welcome.restartHint?.isHidden == true, "no advice to restart the browser right away")
welcome.restartHint?.isHidden = false
snap(welcome.window!, "welcome-3-guide-late")
// Chrome opens the folder in a tab when it's dropped with the switch off. Seen in 159.
check(shows("Nothing happens? Click Load unpacked, drag the folder into the window that opens, and confirm. "
            + "Move this window if it hides the button. A list of files opens? Close it, turn on Developer mode, press ⌘R and drag again.", in: welcome.window!.contentView), "someone who missed the switch is told why a list of files opened")
check(welcome.restartHint.map { $0.convert($0.bounds, to: nil).minY > button("Back", in: welcome.window!.contentView)!.frame.maxY } == true, "and all of it fits above the buttons")
check(BrowserBridge.browser("at.studio.AsideBrowser") == nil, "Aside is asked directly, without the extension")
connect(["Chrome"])
wait(2)  // Longer than the window waits between looks.
snap(welcome.window!, "welcome-3-done")
welcome.goBack()
welcome.begin(.init(name: "Firefox", icon: globe, family: .firefox))
snap(welcome.window!, "welcome-3-guide-firefox")
// The window that Load Temporary Add-on opens has Open at the bottom right. Under Grabbit's own, nobody finds it.
check(side(welcome.window) == "left", "and at the left in Firefox, away from Open")
welcome.goBack()
welcome.begin(.init(name: "Edge", icon: globe))
snap(welcome.window!, "welcome-3-guide-edge")
check(side(welcome.window) == "right", "and at the right again in Edge, where the switch is at the left")
welcome.goBack()
// Small screens, and large ones with everything made larger. What the guide asks for has to be free on all of them:
// Chrome's switch and its name, measured in 159 with the bookmarks showing, Load Temporary Add-on in Firefox, and
// Open in the window that opens in the middle of the browser. The Dock can be at the left too.
do {
    let usual = area
    connect([])
    let sizes = [(1024, 640), (1152, 720), (1280, 800), (1440, 900), (1512, 982), (1920, 1080), (2560, 1440)]
    var covered: [String] = []
    for (width, height) in sizes { for mirrored in [false, true] {
        speak(mirrored ? "ar" : "en")
        for dock in [NSRect(x: 0, y: 75, width: width, height: height - 75 - 30), NSRect(x: 75, y: 0, width: width - 75, height: height - 30)] {
            area = dock
            func look(_ name: String, _ family: BrowserBridge.Family, _ spots: [NSRect]) {
                welcome.begin(.init(name: name, icon: globe, app: mirrored ? arabic[name] : nil, family: family))
                let there = spots.map { mirrored ? NSRect(x: area.minX + area.maxX - $0.maxX, y: $0.minY, width: $0.width, height: $0.height) : $0 }
                if there.contains(where: welcome.window!.frame.intersects) { covered.append("\(name) \(width)×\(height)" + (mirrored ? " mirrored" : "")) }
                welcome.goBack()
            }
            look("Chrome", .chromium, [NSRect(x: area.maxX - 160, y: area.maxY - 160, width: 160, height: 24)])
            look("Edge", .chromium, [NSRect(x: area.minX, y: area.minY, width: 280, height: area.height)])
            look("Firefox", .firefox, [NSRect(x: area.minX + min(984, area.width - 32) - 200, y: area.minY, width: 200, height: area.height),
                                       NSRect(x: area.midX + 200, y: area.minY, width: 180, height: area.height)])
        }
    } }
    speak("en")
    check(covered.isEmpty, "the guide never covers what it asks for, on small screens too \(covered)")
    area = NSRect(x: 0, y: 75, width: 1152, height: 615)
    welcome.begin(.init(name: "Chrome", icon: chrome))
    check(side(welcome.window) == "left", "on a low screen it waits at the left, away from Chrome's switch")
    onScreen(welcome.window!, "screen-low")
    welcome.goBack()
    // The browser in Arabic, and its pages the other way round. The rabbit and the English around them stay as they are.
    speak("ar")
    welcome.begin(.init(name: "Chrome", icon: chrome, app: arabic["Chrome"]))
    check(side(welcome.window) == "right", "and at the right when the switch is at the left")
    onScreen(welcome.window!, "screen-low-mirrored", mirrored: true)
    welcome.goBack()
    area = usual
    welcome.begin(.init(name: "Chrome", icon: chrome, app: arabic["Chrome"]))
    check(shows("Turn on وضع مطوّر البرامج, the switch at the top left of the page.", in: welcome.window!.contentView), "in Arabic the switch is at the top left")
    check(side(welcome.window) == "left", "and the setup waits at the left, below it")
    snap(welcome.window!, "welcome-3-guide-mirrored")
    onScreen(welcome.window!, "screen-usual-mirrored", mirrored: true)
    welcome.goBack()
    welcome.begin(.init(name: "Edge", icon: globe, app: arabic["Edge"]))
    check(shows("Turn on وضع المطور, the switch on the right of the page.", in: welcome.window!.contentView), "and on the right in Edge")
    snap(welcome.window!, "welcome-3-guide-edge-mirrored")
    welcome.goBack()
    welcome.begin(.init(name: "Firefox", icon: globe, app: arabic["Firefox"], family: .firefox))
    snap(welcome.window!, "welcome-3-guide-firefox-mirrored")
    welcome.goBack()
    speak("en")
}
connect(["Chrome", "Firefox"])
snap(welcome.window!, "welcome-3-connected")
welcome.goNext()
check(welcome.steps[welcome.index] == .grab, "with the browser connected, Continue goes to the first grab")
// The extensions page is still in front then, and nothing can be taken there.
check(shows("Go to a page with a picture or video, point at it and press", in: welcome.window!.contentView) && !shows("control Safari", in: welcome.window!.contentView),
      "which starts with a page that has one")
snap(welcome.window!, "welcome-4-grab")
welcome.status(Quips.say("nothing", "Point right at the picture or video."), .failed)
snap(welcome.window!, "welcome-4-missed")
first.record(files: [grabs[2].files[0]], page: grabs[2].page, site: grabs[2].site, account: grabs[2].account)
wait(0.6)
check(welcome.window?.level == .floating, "the last step stays above the browser")
snap(welcome.window!, "welcome-5-caught")
/// Whether all of the page is above the buttons.
func fits() -> Bool {
    welcome.window!.contentView!.layoutSubtreeIfNeeded()
    return inside(welcome.window!.contentView!).compactMap { $0 as? NSStackView }.allSatisfy { $0.convert($0.bounds, to: nil).minY >= button("Done", in: welcome.window!.contentView)!.frame.maxY }
}
check(shows("It’s in the \(samples.lastPathComponent) folder.\nClick", in: welcome.window!.contentView) && fits(), "it says where the first grab is")
first.record(files: [grabs[0].files[0]], page: grabs[0].page, site: grabs[0].site, account: grabs[0].account)
welcome.goBack()
press(53, "\u{1b}", in: welcome.window!)
wait(0.2)
check(welcome.window == nil && Config.shared.setupDone, "Escape closes the welcome window and keeps the suggested folder")
check(logins == 1, "closing the window keeps the choice to start at login")
welcome.prepare(history: first)
welcome.window?.close()
wait(0.2)
check(logins == 1, "closing it before being asked doesn't start Grabbit at login")
// Safari is the usual browser, and Chrome is there too, not set up.
connect([])
welcome.browsersToSetUp = { [.init(name: "Chrome", icon: chrome)] }
welcome.usual = { "com.apple.Safari" }
welcome.prepare(history: first)
check(shows("Open a post or video in your browser\nand press", in: welcome.window!.contentView), "with Safari as the usual browser, the welcome says to open something first, also with Chrome there")
snap(welcome.window!, "welcome-1-hello-safari-and-chrome")
for _ in 0..<3 { welcome.goNext() }
check(shows("Open a post or video in your browser and press", in: welcome.window!.contentView), "just like the last step")
welcome.window?.close()
wait(0.2)
welcome.browsersToSetUp = { [] }
welcome.prepare(history: first)
check(welcome.steps == [.hello, .folder, .grab], "three steps when Safari is the only browser")
check(shows("Open a post or video in your browser\nand press", in: welcome.window!.contentView), "and no word about pointing, which Safari doesn't tell about")
snap(welcome.window!, "welcome-1-hello-safari")
welcome.goNext()
welcome.goNext()
check(shows("Open a post or video in your browser and press", in: welcome.window!.contentView), "nor in the last one")
check(shows("The first time, your Mac asks if Grabbit may control Safari. Say yes.", in: welcome.window!.contentView), "where the Mac's question about Safari doesn't come as a surprise")
snap(welcome.window!, "welcome-4-grab-safari")
welcome.status("Saved 3 of 4 from Instagram to Grabbit. Grab it again to try the rest.", .note("!"))
first.record(files: [grabs[1].files[0]], page: grabs[1].page, site: grabs[1].site, account: grabs[1].account)
wait(0.6)
check(shows("Not bad for a first try!", in: welcome.window!.contentView) && shows("Saved 3 of 4", in: welcome.window!.contentView), "no cheering when some of the first grab is missing")
snap(welcome.window!, "welcome-5-some")
// What the window doesn't say, is in a bubble under the rabbit for those who haven't said yes to notifications yet.
check(welcome.says("Saved 3 of 4 from Instagram to Grabbit. Grab it again to try the rest."), "that isn't said by the rabbit as well")
welcome.status("Saved 3 of 4 from Instagram to Grabbit. Grab it again to try the rest.", .note("!"))
check(!welcome.says("Saved 3 of 4 from Instagram to Grabbit. Grab it again to try the rest."), "but how the second grab went is")
welcome.window?.close()
wait(0.2)
welcome.prepare(history: first)
welcome.status("Point right at the picture or video.", .failed)
check(!welcome.says("Point right at the picture or video."), "and why it didn't work for someone who is still on the first page")
for _ in 0..<2 { welcome.goNext() }
welcome.status("Saved 3 of 5 from Instagram to Grabbit. There isn't room for this on the disk. Free up some space, or choose another folder under Save To in the menu bar.", .note("!"))
first.record(files: [grabs[2].files[0]], page: grabs[2].page, site: grabs[2].site, account: grabs[2].account)
wait(0.6)
check(fits(), "also with the longest text there is")
snap(welcome.window!, "welcome-5-long")
welcome.window?.close()
wait(0.2)
// Quitting Grabbit and restarting the Mac close the window too. Nobody has said they're done then.
do {
    let config = Config.shared, before = logins, empty = History(file: samples.appendingPathComponent("quit.json"), grabs: [])
    config.setupDone = false
    welcome.prepare(history: empty)
    welcome.goNext()
    welcome.quitting = true
    welcome.window?.close()
    wait(0.2)
    check(!config.setupDone && logins == before, "whoever restarts the Mac in the middle of the welcome sees it again")
    welcome.quitting = false
    welcome.prepare(history: empty)
    settings.windowWillClose(Notification(name: NSWindow.willCloseNotification))
    check(!config.setupDone, "also when they have had a look in Settings meanwhile")
    welcome.quitting = true
    welcome.window?.close()
    wait(0.2)
    welcome.quitting = false
    // The first page says which keys to press. Someone who does that right away comes to the browser before the folder.
    let two = welcome.browsersToSetUp
    welcome.browsersToSetUp = { [.init(name: "Chrome", icon: chrome, isDefault: true)] }
    connected = []
    welcome.prepare(history: empty)
    welcome.turnToSetup("com.google.Chrome")
    check(shows("Add Grabbit to Chrome", in: welcome.window!.contentView), "the shortcut on the first page of the welcome sets up the browser")
    connect(["Chrome"])
    welcome.goNext()
    check(button("Start Grabbit when I log in", in: welcome.window!.contentView) != nil, "and then asks about the folder and starting at login, which were passed by")
    welcome.goNext()
    check(welcome.steps[welcome.index] == .grab, "and goes on to the first grab")
    welcome.window?.close()
    wait(0.2)
    check(logins == before + 1, "so Grabbit is there after a restart")
    connect([])
    welcome.prepare(history: empty)
    welcome.turnToSetup("com.google.Chrome")
    for _ in 0..<2 { welcome.goBack() }
    check(welcome.steps[welcome.index] == .folder, "back from there comes to the folder")
    welcome.goNext()
    check(welcome.steps[welcome.index] == .browser, "and the browser that still has to be set up comes after it again")
    welcome.goNext()
    welcome.window?.close()
    wait(0.2)
    logins = before
    config.setupDone = false
    connect([])
    welcome.browsersToSetUp = two
    welcome.quitting = false
    welcome.loginWait = 1.5
    welcome.prepare(history: empty)
    for _ in 0..<2 { welcome.goNext() }
    empty.record(files: [grabs[1].files[0]], page: grabs[1].page, site: grabs[1].site, account: grabs[1].account)
    wait(0.2)
    check(logins == before, "the Mac's note about starting at login leaves the rabbit alone at first")
    wait(2)
    check(logins == before + 1, "after the first grab Grabbit starts at login, also when the window is left open")
    var finished = 0
    let usual = welcome.onFinish
    welcome.onFinish = { finished += 1 }
    welcome.quitting = true
    welcome.window?.close()
    wait(0.2)
    check(config.setupDone && logins == before + 1 && finished == 0, "and then the welcome is over, without a question about notifications on the way out")
    (welcome.quitting, welcome.onFinish) = (false, usual)
    welcome.prepare(history: empty)
    welcome.goNext()
    (button("Start Grabbit when I log in", in: welcome.window!.contentView))?.performClick(nil)
    welcome.window?.close()
    wait(0.2)
    check(logins == before, "and someone who takes the check mark away gets that")
}
// A browser that Grabbit has no way into.
put(Data(#"<plist version="1.0"><dict><key>CFBundleIdentifier</key><string>app.zen-browser.zen</string></dict></plist>"#.utf8), "Zen.app/Contents/Info.plist")
let zen = samples.appendingPathComponent("Zen.app"), safari = NSWorkspace.shared.urlForApplication(withBundleIdentifier: "com.apple.Safari")!
check(BrowserBridge.noWay(into: zen, among: [safari, zen]) == "Grabbit can't see into Zen. Copy a picture or link there, and choose Save from Clipboard.",
      "someone who presses the shortcut in Zen isn't told to do it in their browser")
check(BrowserBridge.noWay(into: zen, among: [safari]) == nil && BrowserBridge.noWay(into: safari, among: [safari]) == nil && BrowserBridge.noWay(into: nil) == nil,
      "only in a browser, and not in one that works")
// A new tab, where Grabbit only knows which page is open.
if case .noPage = BrowserBridge.opened("favorites://"), case .page = BrowserBridge.opened("https://example.com/") { check(true, "a new tab is no page to save") } else { check(false, "a new tab is no page to save") }
check(BrowserBridge.openFirst("com.apple.Safari") == "Open the post, picture or video first, then try again."
      && BrowserBridge.openFirst("com.google.Chrome").hasSuffix("Or add the extension: Grabbit Settings → Browser → Set Up."), "and nobody is told to point better where the pointer isn't seen")
connect([])
welcome.usual = { "app.zen-browser.zen" }
welcome.prepare(history: first)
check(shows("Open a post or video in Safari\nand press", in: welcome.window!.contentView), "with Zen as the usual browser, the welcome says where the shortcut works")
for _ in 0..<2 { welcome.goNext() }
check(shows("Open a post or video in Safari and press", in: welcome.window!.contentView), "also in the last step")
welcome.window?.close()
wait(0.2)

// Set Up in Settings, with the extension in another profile of the same browser.
func holds(_ kind: NSView.Type, in view: NSView?) -> Bool { view?.isKind(of: kind) == true || view?.subviews.contains { holds(kind, in: $0) } == true }
connect([])
welcome.browsersToSetUp = { [.init(name: "Chrome", icon: chrome, isDefault: true)] }
welcome.prepare(history: first, onlySetup: true)
welcome.begin(.init(name: "Chrome", icon: chrome))
connect(["Chrome"])
wait(0.6)
check(shows("Chrome is connected", in: welcome.window!.contentView) && holds(DragTile.self, in: welcome.window!.contentView), "the folder is there for another profile too")
snap(welcome.window!, "welcome-setup-connected")
welcome.window?.close()
wait(0.2)
// With more than one browser, and all of them connected. The folder has to be there then too.
welcome.browsersToSetUp = { [.init(name: "Chrome", icon: chrome, isDefault: true), .init(name: "Edge", icon: globe)] }
connected = ["Chrome", "Edge"]
welcome.prepare(history: first, onlySetup: true)
connect(connected)
check(["Set Up…", "Choose…"].contains { title in button(title, in: welcome.window!.contentView).map { !$0.isHiddenOrHasHiddenAncestor } == true }, "and with two browsers that are both connected, one can still be chosen")
snap(welcome.window!, "welcome-setup-all-connected")
welcome.window?.close()
wait(0.2)
check(BrowserBridge.hiddenWindow(aside: false).contains("another profile"), "a window the extension can't see can be another profile's")

// The names of the browsers, the longest too.
connect([])
var cut: Set<String> = []
for browser in BrowserBridge.browsers.values where browser.family != .safari {
    welcome.browsersToSetUp = { [.init(name: browser.name, icon: globe, family: browser.family, isDefault: true)] }
    welcome.prepare(history: first)
    for _ in 0..<3 {
        welcome.goNext()
        let root = welcome.window!.contentView!
        root.layoutSubtreeIfNeeded()
        let all = inside(root).filter { !$0.isHiddenOrHasHiddenAncestor }
        if all.contains(where: { $0 is NSTextField && !root.bounds.contains($0.convert($0.bounds, to: root)) })
            || button("Back", in: root)!.frame.intersects(all.first { $0 is StepDots }!.frame) { cut.insert(browser.name) }
    }
    welcome.window?.close()
}
wait(0.2)
check(cut.isEmpty, "every browser's name fits in the welcome \(cut.sorted())")

// What is new after an update. The version on the shelf doesn't matter here, only that the newest thing looks right.
do {
    let made = ["1.0", "0.9.2", "0.9", "0.8.10", "0.8.2"].map { News(version: $0, title: $0, text: "", film: "", still: 0) }
    func told(_ old: String?, _ now: String) -> [String] { News.since(old, now: now, of: made).map(\.version) }
    check(told("0.8.2", "0.8.10") == ["0.8.10"], "an update tells what came with it")
    check(told("0.8.2", "0.9.2") == ["0.9.2", "0.9", "0.8.10"], "an update past several versions tells about all of them")
    check(told("0.8", "1.0") == ["1.0", "0.9.2", "0.9"], "never more than the three newest")
    check(told("0.9.2", "0.9.3").isEmpty && !NewsWindow.shared.show([]), "an update with only small fixes has no window")
    check(told(nil, "0.9") == ["0.9", "0.8.10", "0.8.2"], "Settings shows the newest that this version has")
    for one in News.all {
        check(FileManager.default.fileExists(atPath: "assets/news/\(one.film).mp4"), "there is a film for “\(one.title)”")
    }
    do {
        let config = Config.shared, usual = config.shortcut
        let told = { News.all.first { $0.film == "sound" }!.text }
        config.shortcut = Shortcut(keyCode: UInt32(kVK_ANSI_G), modifiers: UInt32(controlKey | optionKey), label: "G")
        check(told().contains("press ⌃⌥⌘G.") && News.all[0].text.contains("Press ⌃⌥C to copy"), "the news has the keys someone chose")
        config.soundShortcut = false
        check(told().contains("Save Sound") && !told().contains("⌘"), "and the menu when they are turned off")
        (config.shortcut, config.soundShortcut) = (usual, true)
    }
    let shelf = NewsWindow.shared
    (shelf.films, shelf.still) = (URL(fileURLWithPath: "assets/news"), true)
    shelf.prepare([News.all[0]])
    snap(shelf.window!, "news")
    press(53, "\u{1b}", in: shelf.window!)
    wait(0.2)
    check(shelf.window == nil, "Escape closes the news")
    shelf.prepare([News.all[0], made[1], made[2]])
    shelf.goNext()
    shelf.goBack()
    check(shelf.index == 0, "Back goes to the one before")
    snap(shelf.window!, "news-several")
    shelf.goNext()
    shelf.goNext()
    check(shelf.index == 2 && shelf.window != nil, "Next goes through all of them")
    shelf.goNext()
    wait(0.2)
    check(shelf.window == nil, "the last button closes it")
    // The film plays only while the window can be seen. What the window says about that is made up here.
    var seen = false
    let asked = class_getInstanceMethod(NSWindow.self, #selector(getter: NSWindow.occlusionState))!
    let real = method_setImplementation(asked, imp_implementationWithBlock({ _ in seen ? NSWindow.OcclusionState.visible.rawValue : 0 } as @convention(block) (AnyObject) -> UInt))
    func plays(in view: NSView) -> Bool {
        view.layer?.sublayers?.contains { ($0 as? AVPlayerLayer)?.player.map { $0.rate > 0 } ?? false } == true || view.subviews.contains(where: plays)
    }
    func turn(_ on: Bool) -> Bool {
        seen = on
        NotificationCenter.default.post(name: NSWindow.didChangeOcclusionStateNotification, object: shelf.window)
        return plays(in: shelf.window!.contentView!)
    }
    shelf.still = false
    shelf.prepare([News.all[0], News.all[1]])
    let covered = plays(in: shelf.window!.contentView!), shown = turn(true)
    shelf.goNext()
    check(!covered && shown && plays(in: shelf.window!.contentView!) && !turn(false) && turn(true), "the film rests while its window can't be seen, also when it came that way")
    shelf.window!.close()
    wait(0.2)
    method_setImplementation(asked, real)
}

// The menu-bar icon: every state on light, dark and coloured menu bars, then each frame of the
// movement. Four times as large as on screen, with the real size (@2x) at the end of each row.
do {
    let icon = NSImage(contentsOfFile: "assets/menubar@2x.png")!
    icon.size = NSSize(width: 17, height: 20)
    typealias Frame = (mark: MenuBarRabbit.Mark, progress: Double)
    let states: [Frame] = [(.none, 1), (.busy(0.08), 1), (.busy(0.42), 1), (.busy(0.9), 1), (.saved, 1), (.failed, 1), (.note("→"), 1), (.note("×"), 1)]
    let moves = { (mark: MenuBarRabbit.Mark) -> [Frame] in (0...7).map { (mark, Double($0) / 7) } }
    let bars: [NSColor] = [NSColor(white: 0.93, alpha: 1), NSColor(white: 0.13, alpha: 1), NSColor(srgbRed: 0.36, green: 0.5, blue: 0.72, alpha: 1)]
    func strip(_ rows: [(NSColor, [Frame])], _ name: String) {
        let cell = NSSize(width: 34, height: 28), scale: CGFloat = 8
        let columns = rows.map { $0.1.count }.max()!
        let size = NSSize(width: cell.width * CGFloat(columns) + 8 * CGFloat(columns) + 20, height: (cell.height + 1) * CGFloat(rows.count))
        let rep = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: Int(size.width * scale), pixelsHigh: Int(size.height * scale),
                                   bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
                                   colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
        rep.size = size
        NSGraphicsContext.saveGraphicsState()
        NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: rep)
        for (index, (bar, frames)) in rows.enumerated() {
            let y = size.height - CGFloat(index + 1) * (cell.height + 1)
            bar.setFill()
            NSRect(x: 0, y: y, width: size.width, height: cell.height).fill()
            for (column, frame) in frames.enumerated() {
                let image = MenuBarRabbit.image(icon, frame.mark, progress: frame.progress)
                image.draw(in: NSRect(origin: NSPoint(x: 6 + CGFloat(column) * cell.width, y: y + 3), size: MenuBarRabbit.size))
                let small = NSSize(width: MenuBarRabbit.size.width / 4, height: MenuBarRabbit.size.height / 4)
                image.draw(in: NSRect(origin: NSPoint(x: 10 + cell.width * CGFloat(columns) + CGFloat(column) * 8, y: y + 11), size: small))
            }
        }
        NSGraphicsContext.restoreGraphicsState()
        write(rep, name)
    }
    strip(bars.map { ($0, states) }, "menubar-states.png")
    strip([(bars[0], moves(.saved)), (bars[1], moves(.saved)), (bars[0], moves(.failed))], "menubar-movement.png")
    check(Set((states + moves(.saved)).map { MenuBarRabbit.image(icon, $0.mark, progress: $0.progress).size.width }) == [MenuBarRabbit.size.width],
          "the menu-bar icon has the same width in every state")

    func wait(_ seconds: Double) { RunLoop.main.run(until: Date().addingTimeInterval(seconds)) }
    let rabbit = MenuBarRabbit(button: nil, rabbit: icon)
    rabbit.show(.busy(nil)); wait(1)
    let early = rabbit.wheel
    rabbit.show(.busy(0.01)); wait(0.3)
    let held = rabbit.wheel
    rabbit.show(.busy(0.6)); wait(1.5)
    let far = rabbit.wheel
    rabbit.show(.busy(nil)); wait(0.3)  // Converting.
    check(early > 0.02 && early < 0.25 && held == early && abs(far - 0.6) < 0.01 && rabbit.wheel == far,
          "the wheel turns before the first percentage and never goes back")
    rabbit.show(.saved)
    check(rabbit.wheel == 0, "the next download starts a new wheel")
}

// The weekly count, with its own clock and file, and nobody to call.
do {
    let hour: TimeInterval = 3600, day = 24 * hour, start = Date(timeIntervalSince1970: 1_800_000_000)
    /// How often a Mac is counted in a year, when it looks every half hour that it is on.
    func year(_ on: (_ day: Int, _ hour: Double) -> Bool) -> Int {
        var due: Date?, times = 0
        for half in 0..<(364 * 48) where on(half / 48, Double(half % 48) / 2) {
            let now = start.addingTimeInterval(Double(half) * 1800)
            if Count.isDue(due, now) { due = Count.next(after: due, now); times += 1 }
        }
        return times
    }
    let always = year { _, _ in true }, office = year { day, hour in day % 7 < 5 && hour >= 9 && hour < 17 }
    let evenings = year { _, hour in hour >= 20 && hour < 21 }, monthly = year { day, _ in day % 28 == 0 }
    check([always, office, evenings, monthly] == [52, 52, 52, 13],
          "a Mac in use is counted once a week, one that is on once a month only then: \([always, office, evenings, monthly])")
    check(Count.isDue(start.addingTimeInterval(400 * day), start), "a clock that was wrong doesn't stop the count for good")

    MainActor.assumeIsolated {
        let suite = "grabbit-count-check", file = UserDefaults(suiteName: suite)!
        file.removePersistentDomain(forName: suite)
        var clock = start, on = true, works = true, calls = 0
        let count = Count(defaults: file, allowed: { on }, now: { clock }, delay: { 0.05 }, fetch: {
            calls += 1
            if !works { throw URLError(.notConnectedToInternet) }
        })
        @MainActor func look(after time: TimeInterval) -> Int { clock += time; count.check(); count.check(); wait(0.2); return calls }
        on = false
        check(look(after: 0) == 0, "turned off, nothing is fetched")
        (on, works) = (true, false)
        check([look(after: 0), look(after: hour), look(after: 6 * hour)] == [1, 1, 2], "without an answer it waits six hours")
        works = true
        check([look(after: 6 * hour), look(after: day), look(after: 5 * day), look(after: day)] == [3, 3, 3, 4], "then once a week")
        clock += 7 * day
        count.check(); on = false; wait(0.2)
        check(calls == 4, "turned off while it waits, nothing is fetched")
        file.removePersistentDomain(forName: suite)
    }
}

// The menus, as text.
final class Target: NSObject {
    @objc func pick(_ sender: Any?) {}
    @objc func choose(_ sender: Any?) {}
    @objc func open(_ sender: Any?) {}
    @objc func reveal(_ sender: Any?) {}
    @objc func all(_ sender: Any?) {}
}
let target = Target()
for name in ["Documents/Grabbit", "Desktop", "Documents/Grabbit Refs 2", "Pictures"] {
    try? FileManager.default.createDirectory(at: home.appendingPathComponent(name), withIntermediateDirectories: true)
}
let folders = ["Documents/Grabbit", "Desktop", "Documents/Grabbit Refs 2", "Pictures"].map { home.appendingPathComponent($0) }
    + [samples, samples.deletingLastPathComponent().appendingPathComponent("Grabbit")]
let saveTo = NSMenu()
Menus.fillSaveTo(saveTo, folders: folders, current: samples, target: target,
                 pick: #selector(Target.pick), choose: #selector(Target.choose), open: #selector(Target.open))
let recent = NSMenu()
Menus.fillRecent(recent, grabs: Array(history.grabs.prefix(5)), target: target,
                 reveal: #selector(Target.reveal), showAll: #selector(Target.all))
let help = NSMenu(title: "Help")
Menus.fillHelp(help, target: target, news: #selector(Target.open), guide: #selector(Target.open), bug: #selector(Target.open), idea: #selector(Target.open), update: #selector(Target.open)).target = target
check(help.items.first?.isEnabled == false && help.items.dropFirst(2).allSatisfy { $0.isSeparatorItem || $0.action != nil && $0.target != nil }, "everything under Help but the version can be clicked")
/// About how a menu looks. macOS draws the real one, and only on screen.
func draw(_ menu: NSMenu, _ name: String) {
    for dark in [false, true] {
        let size = NSSize(width: 250, height: menu.items.reduce(12) { $0 + ($1.isSeparatorItem ? 11 : 24) })
        let picture = NSImage(size: size, flipped: true) { _ in
            NSColor(white: dark ? 0.17 : 0.96, alpha: 1).setFill()
            NSBezierPath(roundedRect: NSRect(origin: .zero, size: size), xRadius: 12, yRadius: 12).fill()
            var y: CGFloat = 6
            for item in menu.items {
                if item.isSeparatorItem {
                    NSColor(white: 0.5, alpha: 0.35).setFill()
                    NSRect(x: 16, y: y + 5, width: size.width - 32, height: 1).fill()
                    y += 11
                    continue
                }
                let style: [NSAttributedString.Key: Any] = [.font: NSFont.menuFont(ofSize: 0),
                    .foregroundColor: NSColor(white: dark ? 1 : 0, alpha: item.action != nil || item.hasSubmenu ? 0.85 : 0.3)]
                (item.title as NSString).draw(at: NSPoint(x: 16, y: y + 4), withAttributes: style)
                let flags: [(NSEvent.ModifierFlags, String)] = [(.control, "⌃"), (.option, "⌥"), (.shift, "⇧"), (.command, "⌘")]
                let keys = item.keyEquivalent.isEmpty ? "" : flags.filter { item.keyEquivalentModifierMask.contains($0.0) }.map(\.1).joined() + item.keyEquivalent.uppercased()
                (keys as NSString).draw(at: NSPoint(x: size.width - 16 - (keys as NSString).size(withAttributes: style).width, y: y + 4), withAttributes: style)
                y += 24
            }
            return true
        }
        let rep = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: Int(size.width * 2), pixelsHigh: Int(size.height * 2), bitsPerSample: 8,
                                   samplesPerPixel: 4, hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
        rep.size = size
        NSGraphicsContext.saveGraphicsState()
        NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: rep)
        picture.draw(in: NSRect(origin: .zero, size: size))
        NSGraphicsContext.restoreGraphicsState()
        write(rep, "\(name)-\(dark ? "dark" : "light").png")
    }
}
draw(help, "menu-help")
let videos = NSMenu()
for (title, keys) in [("Video Frame", Shortcut.standard.withOneMore), ("Sound", nil)] {
    Menus.setKeys(videos.addItem(withTitle: title, action: #selector(Target.open), keyEquivalent: ""), keys)
}
draw(videos, "menu-sound-shortcut-off")

// The question before a bug report, with and without something in the log.
let missed = Misses.line("shortcut", "nothing", app: "Chrome", page: "https://news.example.com/article/the-storm-reached-the-coast?key=1", seen: "640x360 div")
for (question, name) in [(Help.Question(miss: missed), "report-missed"), (Help.Question(), "report"), (Help.Question(miss: missed, email: "someone@example.com"), "report-email")] {
    question.alert.icon = Rabbit.logo()
    question.alert.layout()
    snap(question.alert.window, name, alert: true)
}
let endless = Help.Question(miss: Help.shareable(String(repeating: "https://news.example.com/a ", count: 200)))
endless.alert.layout()
check(endless.alert.window.frame.height < 600, "a long line scrolls: \(endless.alert.window.frame.height)")
let asked = Help.Question(miss: missed)
let tick = button("Include this from Grabbit’s log on your Mac:", in: asked.alert.accessoryView)
check(asked.included == nil && tick?.state == .off, "the log stays out of a report")
check(shows(missed, in: asked.alert.accessoryView), "it shows what it says, word for word")
tick?.performClick(nil)
check(asked.included == missed, "and is there when someone says yes")
check(Help.Question().included == nil && Help.Question().alert.accessoryView == nil, "nobody is asked about nothing")

// A network drive that is still in Finder, but doesn't answer. Whoever asks it something waits, see scripts/preview/disk/dead.m.
do {
    let environment = ProcessInfo.processInfo.environment, place = environment["DEAD_DRIVE"]!, usual = Disk.drives
    let project = URL(fileURLWithPath: place + "/Project", isDirectory: true), films = URL(fileURLWithPath: place + "/Films", isDirectory: true)
    let film = films.appendingPathComponent("film.mp4", isDirectory: false), pictures = (1...30).map { project.appendingPathComponent("\($0).png", isDirectory: false) }
    check(Disk.drive(of: home.path) == nil && Disk.drive(of: "/") == nil && usual().isDisjoint(with: ["/", "/System/Volumes/Data"]), "the Mac's own drive is asked at once")
    Disk.drives = { [place] }
    // Beside it, one over there and back, and one that never ends.
    let near = samples.appendingPathComponent("links", isDirectory: true)
    try? FileManager.default.removeItem(at: near)
    try! FileManager.default.createDirectory(at: near, withIntermediateDirectories: true)
    for (name, to) in [("away", place), ("up", "../links/away/Films"), ("home", near.path), ("round", "round")] {
        try! FileManager.default.createSymbolicLink(atPath: near.path + "/" + name, withDestinationPath: to)
    }
    check(["/away/a.png", "/up/b.mp4", "/home/away", "/./home/../links/up"].allSatisfy { Disk.drive(of: near.path + $0) == place }
          && ["", "/home/x.png", "/round/x.png", "/none/away"].allSatisfy { Disk.drive(of: near.path + $0) == nil }, "a drive is found through links too")

    let config = Config.shared, before = (config.folder, config.recentFolders, config.sort, config.sortFolders)
    let grabs = [Grab(id: "film", date: Date(), files: [film.path], page: nil, site: "Site", account: nil)]
        + pictures.map { Grab(id: $0.path, date: Date(), files: [$0.path], page: nil, site: "Site", account: nil) }
    let away = History(file: samples.appendingPathComponent("away.json"), grabs: grabs), window = HistoryWindow(history: away)
    let saveTo = NSMenu(), recent = NSMenu(), none = Selector(("none"))
    let start = Date()
    config.folder = project
    config.folder = films
    (config.sort, config.sortFolders) = (true, ["videos": films, "sounds": project])
    Menus.fillSaveTo(saveTo, folders: config.recentFolders, current: config.saveFolder, target: app, pick: none, choose: none, open: none)
    Menus.fillRecent(recent, grabs: away.recent(5), target: app, reveal: none, showAll: none)
    settings.refresh()
    window.build()
    window.reload()
    window.window?.contentView?.layoutSubtreeIfNeeded()
    window.selectFirst()
    let menu = window.contextMenu(), dragged = window.files(at: [[0, 0]])
    away.record(files: [pictures[0].path, pictures[1].path], page: nil, site: "Site", account: nil)
    let folder = config.folder(for: "videos"), took = Date().timeIntervalSince(start)
    let asked = (try? String(contentsOfFile: environment["DEAD_LOG"]!, encoding: .utf8)) ?? ""
    check(asked.isEmpty, "a drive that doesn't answer never holds up Grabbit \(asked.split(separator: "\n").prefix(5))")
    check(took < 2, "or for no more than a moment: \(took) s")
    check(saveTo.items.prefix(2).map(\.title) == ["Films", "Project"] && recent.items.count == 7 && menu != nil && folder == films
          && !shows("Can’t find", in: settings.window!.contentView), "what is on it still shows")
    check(dragged.isEmpty && Disk.ready([film, pictures[0]]).isEmpty, "but nobody is given a file they would wait for")
    check(away.grabs.count == 31 - 1, "and what was grabbed from it is still in the history")
    var found: [URL]?
    let waited = Date()
    Disk.find([film, pictures[0]]) { found = $0 }
    check(found == nil, "one that has to wake up first")
    while found == nil, Date().timeIntervalSince(waited) < 5 { wait(0.05) }
    check(found == [film], "gives what someone opened when it's up")
    wait(1.5)
    // Slow, but there: the time for asking is used up, and still nothing is left out.
    Disk.drives = { [near.path] }
    let many = (0..<400).map { near.appendingPathComponent("\($0).png", isDirectory: false) }
    for file in many { FileManager.default.createFile(atPath: file.path, contents: nil) }
    _ = Disk.ask(many[0]) { usleep(200_000) }
    check(Disk.ready(many) == many, "a slow drive gives all the files that are dragged")
    // One that answers at first, and then not in time. What was gone a moment ago can't be known to be that any more.
    func answers(_ times: Int) {
        var left = times
        Disk.drives = { left -= 1; return left < 0 ? [place] : [] }
    }
    let gone = (0..<30).map { Grab(id: "\($0)", date: Date(), files: ["\(place)/Project/\($0 == 0 ? "one" : "gone \($0)").png"], page: nil, site: "Site", account: nil) }
    answers(20)
    let listed = History(file: samples.appendingPathComponent("away.json"), grabs: gone).recent(5).count
    check(listed == 5, "Recent never has more than the last five: \(listed)")
    config.sortFolders = ["videos": URL(fileURLWithPath: place + "/Gone", isDirectory: true)]
    answers(1)
    settings.refresh()
    check(shows("Can’t find Gone. Videos go to ", in: settings.window!.contentView), "and Settings asks about a folder once")
    Disk.drives = usual
    (config.folder, config.recentFolders, config.sort, config.sortFolders) = before
}

func describe(_ menu: NSMenu) -> String {
    menu.items.map { item in
        if item.isSeparatorItem { return "  ----" }
        let mark = item.state == .on ? "✓" : " "
        let off = item.isEnabled ? "" : "   (disabled)"
        return "  \(mark) \(item.title)\(off)"
    }.joined(separator: "\n")
}
let long = NSMenuItem()
Menus.setStatus(long, "The rabbit can't see in there yet. Open Grabbit Settings → Browser and click Set Up, or use Save from Clipboard.")
let text = """
A long message at the top of the menu
\(((long.view?.subviews.first as? NSTextField)?.stringValue ?? long.title).split(separator: "\n").map { "    " + $0 }.joined(separator: "\n"))

Save To
\(describe(saveTo))

Recent
\(describe(recent))

Help
\(describe(help))

\(pruned)

Dragging the first Instagram grab puts \(dragged.count) file URLs on the pasteboard:
\(dragged.map { "  " + $0.lastPathComponent }.joined(separator: "\n"))

Copy Credit for each grab:
\(history.grabs.map { "  " + $0.credit }.joined(separator: "\n"))
"""
try? text.write(to: out.appendingPathComponent("menus.txt"), atomically: true, encoding: .utf8)
print(out.appendingPathComponent("menus.txt").path)
exit(failures == 0 ? 0 : 1)
