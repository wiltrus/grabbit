// Checks how the app runs save.py: progress lines arrive while it runs, the JSON answer at the end,
// and Cancel stops it with SIGTERM. Built and run by scripts/check-engine.sh, with a stand-in for
// save.py that prints like the real one, so nothing is downloaded.
import Carbon
import Foundation
import IOKit.pwr_mgt

let python = CommandLine.arguments[1], script = CommandLine.arguments[2]
let queue = DispatchQueue(label: "check")
var failures = 0
func check(_ ok: Bool, _ what: String) {
    print((ok ? "ok    " : "FAIL  ") + what)
    if !ok { failures += 1 }
}
func wait(_ seconds: TimeInterval, until done: () -> Bool) {
    let end = Date().addingTimeInterval(seconds)
    while !done() && Date() < end { RunLoop.main.run(mode: .default, before: Date().addingTimeInterval(0.02)) }
}

// Started by a check further down, as an app of its own that is moved while it's open.
if CommandLine.arguments.count > 3 {
    let app = Bundle.main.bundleURL, before = Runtime.stopped
    try FileManager.default.moveItem(at: app, to: app.deletingLastPathComponent().appendingPathComponent("Moved.app"))
    print(before + "\n" + Runtime.stopped)
    exit(0)
}

// 1. Progress, then the answer.
var events: [String] = []
var answer: [String: Any]?
var finished = false
runScript(python: python, script: script, "progress", input: Data("https://example.com/x".utf8), timeout: 30,
          on: queue, progress: { event in
    switch event {
    case .percent(let value): events.append("\(value)")
    case .stage(let stage): events.append(stage)
    }
}) { answer = $0; finished = true }
wait(20) { finished }
check(events == ["0.0", "42.5", "100.0", "convert"], "progress lines arrive in order: \(events)")
check(answer?["ok"] as? Bool == true && answer?["account"] as? String == "@someone", "the JSON answer comes through")

var logins: [String?] = []
for hidden in [false, true] {
    runScript(python: python, script: script, "login", input: Data(), timeout: 30, on: queue, job: EngineJob(hidden: hidden)) { logins.append($0?["login"] as? String) }
}
wait(10) { logins.count == 2 }
check(logins == ["used", "not used"], "the login stays out of what comes from a private window: \(logins)")

// 2. Cancel while it runs: SIGTERM, and save.py answers that it stopped.
let job = EngineJob()
var cancelled: [String: Any]?
finished = false
var sawProgress = false
let started = Date()
runScript(python: python, script: script, "slow", input: Data(), timeout: 60, on: queue, job: job,
          progress: { _ in sawProgress = true }) { cancelled = $0; finished = true }
wait(10) { sawProgress }
job.cancel()
wait(10) { finished }
check(finished && Date().timeIntervalSince(started) < 8, "Cancel stops a running engine quickly")
check(cancelled?["reason"] as? String == "stopped", "the engine stopped cleanly after SIGTERM: \(String(describing: cancelled))")

// 3. Cancel before its turn: it never starts.
let blocker = EngineJob(), waiting = EngineJob()
var waited = false
runScript(python: python, script: script, "slow", input: Data(), timeout: 60, on: queue, job: blocker) { _ in }
runScript(python: python, script: script, "progress", input: Data(), timeout: 60, on: queue, job: waiting) { waited = $0 == nil }
waiting.cancel()
blocker.cancel()
wait(10) { waited }
check(waited, "a waiting download that was cancelled never runs")

// When the browser had to fetch the file, and that didn't help either.
let refused: [String: Any] = ["ok": false, "reason": "refused"]
let told = [["ok": true], ["ok": false, "reason": "nosound"], ["ok": false, "reason": "unsupported"], nil].map { wiser($0, than: refused)?["reason"] as? String }
check(told == [nil, "nosound", "refused", "refused"] && wiser(refused, than: nil) != nil, "a film without sound is said to be that, also when the browser fetched it: \(told)")

// 4. Without Python, as when an antivirus program took it.
var missing = 0
runScript(python: nil, script: script, "progress", input: Data(), timeout: 30, on: queue) { missing = $0 == nil ? 1 : 2 }
check(missing == 0, "a part that is missing isn't told about before the download has begun")
wait(5) { missing != 0 }
check(missing == 1, "but right after")

let asking = EngineJob()
var heard = 0
asking.onCancel = { heard += 1 }
asking.goOn()
asking.cancel()
asking.cancel()
check(heard == 1 && asking.isCancelled, "Cancel doesn't wait for a browser that was asked for the file")

// The engine may have finished while the menu was open and its callback was waiting.
let completed = EngineJob()
var delivered = false
runScript(python: python, script: script, "progress", input: Data(), timeout: 30, on: queue, job: completed) {
    delivered = $0?["ok"] as? Bool == true
}
queue.sync {}
completed.cancel()
wait(5) { delivered }
check(delivered && !completed.isCancelled, "a late Cancel keeps a successful result")

/// What this program asks macOS not to do meanwhile.
func awake() -> [String] {
    var all: Unmanaged<CFDictionary>?
    guard IOPMCopyAssertionsByProcess(&all) == kIOReturnSuccess else { return ["?"] }
    let mine = (all?.takeRetainedValue() as? [NSNumber: [[String: Any]]])?[NSNumber(value: getpid())] ?? []
    return mine.compactMap { $0[kIOPMAssertionTypeKey] as? String }
}
let sleep = [kIOPMAssertPreventUserIdleSystemSleep as String]  // And not the screen.

// The Mac stays awake while something is on its way, however it ends.
let long = EngineQueue()
check(awake().isEmpty, "nothing keeps the Mac awake when nothing is downloaded: \(awake())")
let four = (0..<4).map { _ in EngineJob() }
for job in four { long.add(job) {} }
wait(2) { awake() == sleep }
check(awake() == sleep, "a download keeps the Mac awake, and not the screen: \(awake())")
for job in four.dropLast() { long.finished(job) }
check(awake() == sleep, "also the last one of them: \(awake())")
long.finished(four[3])
wait(2) { awake().isEmpty }
check(awake().isEmpty, "when they are done, it may sleep: \(awake())")
var ended = 0
for how in ["progress", "slow", "crash"] {  // It went well, it was cancelled, and there was no answer.
    let job = EngineJob()
    long.add(job) {
        runScript(python: how == "crash" ? "/usr/bin/false" : python, script: script, how, input: Data(), timeout: 30, on: queue, job: job) { _ in
            DispatchQueue.main.async { long.finished(job); ended += 1 }
        }
    }
}
wait(2) { awake() == sleep }
let during = awake()
wait(10) { ended == 2 }
let left = awake()
long.cancel()
wait(10) { ended == 3 && awake().isEmpty }
check(during == sleep && left == sleep && ended == 3 && awake().isEmpty, "also after a failure and Cancel: \(during) \(left) \(ended) \(awake())")

// 4. Three at once. The rest wait, and one that is done lets the next in.
let line = EngineQueue()
let five = (0..<5).map { _ in EngineJob() }
var began: [Int] = []
for (i, job) in five.enumerated() { line.add(job) { began.append(i) } }
check(began == [0, 1, 2] && line.jobs.count == 5, "three downloads run at once: \(began)")
check(line.message == "3 downloads running, 2 more waiting" && line.share == nil, "the menu counts them: \(line.message)")
five[0].percent = 20
five[1].percent = 60
five[2].percent = 100; five[2].stage = "convert"
check(line.message == "3 downloads… 40%, 2 more waiting", "their progress is shown as one: \(line.message)")
line.failures = ["Kept"]
line.finished(five[1])
check(began == [0, 1, 2, 3] && line.waiting.count == 1 && line.failures == ["Kept"], "the next one starts when one is done")
line.cancel()
check(began.count == 5 && five[4].isCancelled && line.waiting.isEmpty && !five[1].isCancelled, "Cancel also reaches the waiting ones")
for job in five { line.finished(job) }
check(line.jobs.isEmpty, "nothing is left")
let single = EngineJob()
line.add(single) {}
check(line.failures.isEmpty && line.message == "Saving…", "a new round forgets old failures")
single.percent = 7
check(line.message == "Downloading… 7%", "a single download says how far it is: \(line.message)")
single.stage = "browser"
check(line.message.hasPrefix("Waiting for the page"), "it says when it waits for the browser")

// Two runs side by side.
let pair = [EngineJob(), EngineJob()]
var answered = 0
let begun = Date()
for job in pair {
    line.finished(single)
    line.add(job) {
        runScript(python: python, script: script, "progress", input: Data(), timeout: 30,
                  on: .global(qos: .userInitiated), job: job, progress: { _ in }) { if $0 != nil { answered += 1 }; line.finished(job) }
    }
}
check(line.running.count == 2, "both run")
wait(10) { answered == 2 }
check(answered == 2 && line.jobs.isEmpty, "both answer")

// Only temporary files. Never read or write the app's own config or history.
func checkStorage() throws {
    let files = FileManager.default
    let root = files.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    try files.createDirectory(at: root, withIntermediateDirectories: true)
    defer { try? files.removeItem(at: root) }
    let configFile = root.appendingPathComponent("config.json")
    try Data(#"{"folder":"/a","shortcut":{"keyCode":-1,"modifiers":0,"label":"A"}}"#.utf8).write(to: configFile)
    let config = Config(file: configFile)
    check(config.shortcut == .standard, "invalid shortcut uses the default")
    try Data(#"{"folder":"/b","extra":"keep"}"#.utf8).write(to: configFile)
    config.notifications = false
    config.save()
    let json = try JSONSerialization.jsonObject(with: Data(contentsOf: configFile)) as? [String: Any]
    check(json?["extra"] as? String == "keep" && json?["folder"] as? String == "/b",
          "changing notifications preserves an external folder change and unknown keys")
    config.folder = root
    config.save()
    check(Config(file: configFile).saveFolder.path == root.path, "an explicit Save To wins")

    let file = root.appendingPathComponent("history.json")
    let initial = History(file: file)
    initial.record(files: [configFile.path], page: nil, site: nil, account: "a")
    var rows = try JSONSerialization.jsonObject(with: Data(contentsOf: file)) as! [[String: Any]]
    rows.append(["date": "broken"])
    let damaged = try JSONSerialization.data(withJSONObject: rows)
    try damaged.write(to: file)
    let history = History(file: file)
    history.record(files: [root.appendingPathComponent("gone.jpg").path], page: nil, site: nil, account: "b")
    let backup = try files.contentsOfDirectory(at: root, includingPropertiesForKeys: nil)
        .first { $0.lastPathComponent.hasPrefix("history.json.invalid-") }
    check(History(file: file).grabs.count == 2 && backup.flatMap { try? Data(contentsOf: $0) } == damaged,
          "a damaged row keeps the good rows and a copy of the original")
    var scanned = false
    history.prune { scanned = true }
    wait(5) { scanned }
    check(scanned && history.listed.map(\.account) == ["a"], "only missing files are pruned")

    // The folder has another name now. The pictures of a whole page have one in it, and that one can be deleted.
    let moved = History(file: root.appendingPathComponent("moved.json"), grabs: [])
    moved.record(files: [root.path + "/Old name/2026-12-27_Web_a_01.jpg"], page: nil, site: nil, account: "stays")
    moved.record(files: [root.path + "/Old name/2026-12-27_example.com/001_a.jpg"], page: nil, site: nil, account: "stays too")
    moved.record(files: [root.path + "/2026-12-27_example.com/001_a.jpg"], page: nil, site: nil, account: "goes")
    scanned = false
    moved.prune { scanned = true }
    wait(5) { scanned }
    check(scanned && moved.listed.map(\.account) == ["stays too", "stays"], "a folder with another name doesn't empty the history")

    // The rest of a post that only partly came through replaces its entry, and leaves other posts.
    let posts = History(file: root.appendingPathComponent("posts.json"), grabs: [])
    posts.record(files: ["/x/other.jpg"], page: nil, site: nil, account: nil)
    posts.record(files: ["/x/1.jpg", "/x/2.jpg"], page: "https://example.com/p", site: "Example", account: nil)
    let id = posts.grabs[0].id
    posts.record(files: ["/x/1.jpg", "/x/2.jpg", "/x/3.jpg"], page: nil, site: nil, account: nil)
    check(posts.grabs.map(\.files.count) == [3, 1] && posts.grabs[0].id == id && posts.grabs[0].site == "Example",
          "a post that is completed later has one entry")
    // save.py answers "Already in" with the files that are left.
    posts.record(files: ["/x/1.jpg", "/x/3.jpg"], page: nil, site: nil, account: nil)
    check(posts.grabs.map(\.files.count) == [2, 1] && posts.grabs[0].id == id,
          "a post grabbed again after one of its files was deleted is listed once")
    // With whole posts off, the answer about a post that is here has only the picture that was pointed at.
    let all = (1...3).map { root.appendingPathComponent("post_0\($0).jpg") }
    for file in all { try Data().write(to: file) }
    posts.record(files: all.map(\.path), page: nil, site: nil, account: nil)
    try FileManager.default.removeItem(at: all[2])
    posts.record(files: [all[1].path], page: nil, site: nil, account: nil)
    check(posts.grabs[0].files == all.prefix(2).map(\.path) && posts.grabs.count == 3, "one picture of a post that is here leaves the others in its entry")

    // Some pictures of a page were thrown away, and came back with other names when it was saved again. But a post in two
    // projects, with a folder for films in common, is listed for each of them.
    let page = (1...5).map { root.appendingPathComponent("00\($0)_a.jpg").path }, listed = { posts.grabs.map(\.files).filter { $0.contains(page[0]) } }
    for file in page where file != page[1] { try Data().write(to: URL(fileURLWithPath: file)) }
    posts.record(files: Array(page[0...2]), page: nil, site: nil, account: nil)
    posts.record(files: [page[0], page[2], page[3]], page: nil, site: nil, account: nil)
    check(listed() == [[page[0], page[2], page[3]]], "a page that is saved again is listed once")
    posts.record(files: [page[0], page[4]], page: nil, site: nil, account: nil)
    check(listed().count == 2, "a post in two projects is listed twice")

    // What came since the last pause, for the shortcut that copies it all.
    do {
        let file = root.appendingPathComponent("haul.json"), start = Date(timeIntervalSince1970: 1_800_000_000)
        var haul = History(file: file)
        func grab(_ names: String..., picked: [String]? = nil, asked: Double? = nil, at minute: Double) {
            haul.record(files: names.map { "/y/" + $0 }, picked: picked?.map { "/y/" + $0 }, page: nil, site: nil, account: nil,
                        asked: asked.map { start.addingTimeInterval($0 * 60) }, date: start.addingTimeInterval(minute * 60))
        }
        var names: String { haul.haul.map(\.lastPathComponent).joined(separator: " ") }
        check(names.isEmpty && haul.isAfterPause(start), "nothing grabbed, nothing to copy")
        grab("old", at: 0)
        for (n, name) in ["1", "2", "3", "4", "5"].enumerated() { grab(name, at: 11 + Double(n) * 0.6) }
        check(names == "1 2 3 4 5", "five after a pause are copied, and not the one before it: \(names)")
        grab("6", at: 23)
        grab("7", at: 32.5)
        check(names == "1 2 3 4 5 6 7", "it goes on for as long as the pauses are short: \(names)")
        grab("1", at: 41)
        check(names == "2 3 4 5 6 7 1", "one that is grabbed again comes once: \(names)")
        haul = History(file: file)
        check(names == "2 3 4 5 6 7 1", "it's the same after a restart: \(names)")
        grab("8", at: 42)
        check(names == "2 3 4 5 6 7 1 8", "and goes on after it: \(names)")
        haul.remove(ids: [haul.grabs[1].id])
        check(names == "2 3 4 5 6 7 8", "what is taken out of the history isn't copied: \(names)")
        grab("small", asked: 45.1, at: 45.2)
        grab("film", asked: 45, at: 70)
        check(names == "2 3 4 5 6 7 8 film small" && History(file: file).haul == haul.haul, "the one that was asked for first comes first, also when it's done last: \(names)")
        haul.remove(ids: [haul.grabs[1].id])
        check(names == "2 3 4 5 6 7 8 film", "a long download belongs to when it was asked for: \(names)")
        grab("9", at: 75)
        check(names.hasSuffix("film 9"), "and the pause is counted from when it was done: \(names)")
        grab("a", "b", at: 100)
        grab("c", at: 120)
        grab("a", at: 121)
        check(names == "c a", "of a post from before, only the picture that was taken now: \(names)")
        grab("b", at: 122)
        check(names == "c a b", "and then the next one of it: \(names)")
        grab("p1", "p2", "p3", at: 140)
        grab("p1", "p2", "p3", "p4", picked: ["p2", "p4"], at: 160)
        check(names == "p2 p4", "of a page from before, those that were picked now: \(names)")
        grab("p1", "p2", "p3", "p4", "p5", picked: ["p5"], at: 161)
        check(names == "p2 p4 p5", "and what comes a moment later is added: \(names)")
        grab("p1", "p2", "p3", "p4", "p5", picked: [], at: 180)
        check(names.isEmpty, "and nothing when none of them came: \(names)")
        // Moved to a project, and then someone opens the history.
        let here = root.appendingPathComponent("moved to a project.jpg").path
        haul = History(file: root.appendingPathComponent("haul-moved.json"), grabs: [])
        haul.record(files: [root.path], page: nil, site: nil, account: nil, date: start)
        haul.record(files: [here], page: nil, site: nil, account: nil, date: start.addingTimeInterval(3600))
        var looked = false
        haul.prune { looked = true }
        wait(5) { looked }
        check(haul.haul.map(\.path) == [here] && haul.listed.count == 1, "what is gone is still what was grabbed last, and an older haul isn't copied instead")
        haul.record(files: [root.path + "/b"], page: nil, site: nil, account: nil, date: start.addingTimeInterval(7200))
        looked = false
        haul.prune { looked = true }
        wait(5) { looked }
        check(haul.grabs.count == 2, "it goes when there is a new haul")
        // History from before there was such a thing.
        try Data(#"[{"id":"1","date":"2026-12-29T10:01:00Z","files":["/y/x"]},{"id":"2","date":"2026-12-29T10:00:00Z","files":["/y/w"]}]"#.utf8).write(to: file)
        haul = History(file: file)
        check(names == "x", "with a history from an older Grabbit, it's the last grab: \(names)")
    }

    // save.py reads these names from config.json.
    let shared = root.appendingPathComponent("shared.json")
    let written = Config(file: shared)
    written.folder = root
    written.naming = "account-date"
    written.quality = "best"
    written.cookiesFrom = "firefox"
    check(written.counted, "a Mac is counted unless someone turns it off")
    written.counted = false
    check(written.momentShortcut && written.soundShortcut && written.copyShortcut && config.momentShortcut && config.soundShortcut, "the shortcuts for videos are on, also with settings from before they could be turned off")
    (written.soundShortcut, written.copyShortcut) = (false, false)
    check(written.details && written.commonPictures, "what the page says is written in the file, and WebP becomes JPEG, unless someone turns it off")
    (written.details, written.commonPictures) = (false, false)
    written.save()
    let keys = try JSONSerialization.jsonObject(with: Data(contentsOf: shared)) as? [String: Any]
    check(keys?["folder"] as? String == root.path && keys?["naming"] as? String == "account-date"
          && keys?["quality"] as? String == "best" && keys?["cookiesFrom"] as? String == "firefox"
          && keys?["details"] as? Bool == false && keys?["commonPictures"] as? Bool == false,
          "settings are saved under the names save.py reads")
    let read = Config(file: shared)
    check(read.naming == "account-date" && read.quality == "best" && read.cookiesFrom == "firefox" && !read.counted
          && !read.details && !read.commonPictures && read.momentShortcut && !read.soundShortcut && !read.copyShortcut,
          "settings come back after a restart")
}
try checkStorage()

// The shortcut for the picture a video shows: the other one, with a key more.
func keys(_ held: Int...) -> Shortcut { Shortcut(keyCode: 1, modifiers: held.reduce(0) { $0 | UInt32($1) }, label: "S") }
let more = [Shortcut.standard, keys(cmdKey, shiftKey), keys(cmdKey, optionKey), keys(cmdKey), keys(), keys(controlKey, optionKey, shiftKey),
            keys(controlKey, optionKey, shiftKey, cmdKey)].map { $0.withOneMore?.display ?? "none" }
check(more == ["⌃⌥⇧S", "⌃⇧⌘S", "⌃⌥⌘S", "⌃⇧⌘S", "⌃⌥⇧S", "⌃⌥⇧⌘S", "none"], "the shortcut for a video's picture: \(more)")
check(Shortcut.standard.withOneMore?.flags == [.control, .option, .shift], "the menu shows the same keys")

// And the one for its sound, which is never the same as either of the others.
let held = [Shortcut.standard, keys(cmdKey, shiftKey), keys(cmdKey, optionKey), keys(cmdKey), keys(), keys(controlKey), keys(controlKey, cmdKey),
            keys(controlKey, optionKey, shiftKey), keys(controlKey, optionKey, shiftKey, cmdKey)]
let sounds = held.map { $0.forSound?.display ?? "none" }
check(sounds == ["⌃⌥⌘S", "⌃⌥⇧⌘S", "⌃⌥⇧⌘S", "⌃⌥⌘S", "⌃⌥⌘S", "⌃⌥⌘S", "⌃⌥⌘S", "none", "none"], "the shortcut for a video's sound: \(sounds)")
check(held.allSatisfy { $0.forSound == nil || $0.forSound != $0.withOneMore && $0.forSound != $0 }, "every shortcut does one thing")

// And the one that copies. ⌘C stays what it is, and ⌃ is always there.
let copies = (held + [Shortcut(keyCode: 8, modifiers: UInt32(controlKey | optionKey), label: "C")]).map { $0.forCopy?.display ?? "none" }
check(copies == ["⌃⌥C", "⌃⇧⌘C", "⌃⌥⌘C", "⌃⌘C", "⌃⌥C", "⌃⌥C", "⌃⌘C", "⌃⌥⇧C", "⌃⌥⇧⌘C", "⌃⌥⇧⌘C"], "the shortcut that copies: \(copies)")
check(Shortcut(keyCode: .max, modifiers: .max, label: "?").forCopy?.display == "⌃⌥⇧⌘C", "also with settings that make no sense")

// S is what people are told to press, wherever it is on their keyboard.
let places = ["US", "Norwegian", "French", "German", "Dvorak", "Colemak", "Turkish"].map { name -> Int in
    let all = TISCreateInputSourceList([kTISPropertyInputSourceID: "com.apple.keylayout." + name] as CFDictionary, true)?.takeRetainedValue() as? [TISInputSource]
    return all?.first.flatMap { Shortcut.key(for: "S", on: $0) } ?? -1
}
check(places == [1, 1, 1, 1, 41, 2, 46], "the key with an S: \(places)")
check(Shortcut.key(for: "S", on: nil) == nil && Shortcut.name(of: Int(Shortcut.standard.keyCode)) ?? "S" == "S", "the shortcut is the key it says")

// A failure leads to the page the file was on, not to the file that said no.
let behind = ["https://cdn.example.com/a.jpg#grabbit-from=https%3A%2F%2Fexample.com%2Fpost%3Fid%3D1&grabbit-frame", "https://example.com/post"].map { pageBehind($0) }
check(behind == ["https://example.com/post?id=1", "https://example.com/post"] && pageBehind(nil) == nil, "Open Post opens the page: \(behind)")

// The download tools' weekly update.
let day = 86400.0, today = Date()
check([-8 * day, -1 * day, 365 * day].map { Runtime.isStale(today.addingTimeInterval($0), now: today) } == [true, false, true] && Runtime.isStale(nil),
      "the tools are updated after a week, and after a clock that was wrong")

// Someone who moves Grabbit while it's open has nothing to download again.
let apps = FileManager.default.temporaryDirectory.appendingPathComponent("grabbit-moved-" + UUID().uuidString)
let contents = apps.appendingPathComponent("Grabbit.app/Contents"), program = contents.appendingPathComponent("MacOS/check")
try FileManager.default.createDirectory(at: program.deletingLastPathComponent(), withIntermediateDirectories: true)
try FileManager.default.copyItem(at: URL(fileURLWithPath: CommandLine.arguments[0]), to: program)
try PropertyListSerialization.data(fromPropertyList: ["CFBundleExecutable": "check", "GrabbitBundledTools": true], format: .xml, options: 0)
    .write(to: contents.appendingPathComponent("Info.plist"))
let mover = Process(), said = Pipe()
mover.executableURL = program
mover.arguments = [python, script, "move"]
mover.standardOutput = said
try mover.run()
let advice = String(decoding: said.fileHandleForReading.readDataToEndOfFile(), as: UTF8.self).split(separator: "\n")
check(advice.count == 2 && advice[0].hasPrefix("Part of Grabbit is missing") && advice[1].hasPrefix("Grabbit was moved"),
      "a Grabbit that was moved while it was open asks to be opened again: \(advice)")
try FileManager.default.removeItem(at: apps)

// Settings that couldn't be saved aren't what save.py reads, so someone has to hear about it.
let shut = FileManager.default.temporaryDirectory.appendingPathComponent("grabbit-shut-" + UUID().uuidString)
try FileManager.default.createDirectory(at: shut, withIntermediateDirectories: false)
// What Settings writes about sorting is what save.py reads. An empty or odd one is as if nobody had chosen.
let sorting = shut.appendingPathComponent("sorting.json")
try Data(#"{"sort": true, "sortFolders": {"videos": "~/Films", "sounds": "", "pictures": 7, "rockets": "/x"}}"#.utf8).write(to: sorting)
let sorted = Config(file: sorting)
check(sorted.sort && sorted.sortFolders["videos"]?.path == NSHomeDirectory() + "/Films" && sorted.sortFolders["sounds"] == nil
      && sorted.sortFolders["pictures"] == nil, "a folder for each kind is read")
sorted.sortFolders["graphics"] = URL(fileURLWithPath: "/tmp/Logos", isDirectory: true)
sorted.save()
let written = try JSONSerialization.jsonObject(with: Data(contentsOf: sorting)) as! [String: Any]
check(written["sort"] as? Bool == true && (written["sortFolders"] as? [String: String])?["graphics"] == "/tmp/Logos", "and written")
try Data(#"{"sort": "yes", "sortFolders": ["/x"]}"#.utf8).write(to: sorting)
check(!Config(file: sorting).sort && Config(file: sorting).sortFolders.isEmpty, "nonsense there sorts nothing")
// The folders someone had before are kept, so save.py finds what is in them. Nothing is, for those who never sorted.
try FileManager.default.removeItem(at: sorting)
func before(_ change: (Config) -> Void) throws -> [String]? {
    let config = Config(file: sorting)
    change(config)
    config.save()
    return (try JSONSerialization.jsonObject(with: Data(contentsOf: sorting)) as! [String: Any])["sortedBefore"] as? [String]
}
do {
    let one = URL(fileURLWithPath: "/tmp/One", isDirectory: true), two = URL(fileURLWithPath: "/tmp/Two", isDirectory: true)
    let never = try before { _ in }, began = try before { $0.sort = true }, chose = try before { $0.sortFolders["videos"] = one }
    let changed = try before { $0.sortFolders["videos"] = two }
    let back = try before { $0.sortFolders["videos"] = one; $0.sortFolders["videos"] = nil }, ended = try before { $0.sort = false }
    check(never == nil && began == [] && chose == [] && changed == ["/tmp/One"] && back == ["/tmp/One", "/tmp/Two"] && ended == back,
          "the folders from before are kept: \([never, began, chose, changed, back, ended])")
}
try FileManager.default.removeItem(at: sorting)
var complaints = 0
let kept = Config(file: shut.appendingPathComponent("config.json"))
kept.onFailure = { complaints += 1 }
let first = kept.save()
try FileManager.default.setAttributes([.posixPermissions: 0o500], ofItemAtPath: shut.path)
let second = kept.save()
check(first && !second && complaints == 1, "settings that can't be saved are told about, and nothing says it went well: \(complaints)")
try FileManager.default.setAttributes([.posixPermissions: 0o700], ofItemAtPath: shut.path)
try FileManager.default.removeItem(at: shut)

// What the credit line calls each kind of file, and which ones are heard.
for (name, kind, heard) in [("a.jpg", "Photo", false), ("a.PSD", "Photo", false), ("a.svg", "Illustration", false), ("a.ai", "Illustration", false), ("a.eps", "Illustration", false),
                            ("a.pdf", "Document", false), ("a.mp4", "Video", false), ("a.mp3", "Sound", true), ("a.mid", "Sound", true), ("a.caf", "Sound", true), ("a.wma", "Sound", true)] {
    let grab = Grab(id: "1", date: Date(), files: ["/" + name], page: nil, site: "example.com")
    check(grab.credit == "\(kind): example.com" && grab.isSound == heard, "\(name) is credited as \(kind): \(grab.credit)")
}

exit(failures == 0 ? 0 : 1)
