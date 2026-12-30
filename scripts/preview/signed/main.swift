// Checks who the app and grabbit-host listen to: only each other. Starts the real helper, as a browser would, and asks
// it like the app, an older app and somebody else. Every question names this helper, so those of the browsers that are
// open on this Mac stay out of it.
import Foundation

func check(_ right: Bool, _ what: String) {
    print(right ? "ok   \(what)" : "FAIL \(what)")
    if !right { exit(1) }
}
func wait(_ seconds: Double) { RunLoop.main.run(until: Date().addingTimeInterval(seconds)) }

guard SignedCenter.keyFile.path.contains("signed-home") else { print("FAIL needs a home folder of its own"); exit(1) }
let everyone = DistributedNotificationCenter.default()

// MARK: The signature

let center = SignedCenter { _, _, _, seal in seal == .right }
check(center.signed("a", ["id": "1"]).count == 1 && center.seal("a", ["id": "1"]) == .missing, "no signature without a key")
center.renewKey()
let first = try! Data(contentsOf: SignedCenter.keyFile)
let mode = (try? FileManager.default.attributesOfItem(atPath: SignedCenter.keyFile.path))?[.posixPermissions] as? Int
check(first.count == 32 && mode == 0o600, "a key, only for this user")

let fields: [String: Any] = ["id": "é ✓", "at": [1.0, 0.1 + 0.2, -1512.5], "all": 2, "focused": true, "links": ["https://a.example/1", ""], "tab": 1 << 40]
let message = center.signed("a", fields)
// The way a notification goes: out of one program as a property list, and into another.
func sent(_ info: [String: Any], _ format: PropertyListSerialization.PropertyListFormat) -> [AnyHashable: Any] {
    try! PropertyListSerialization.propertyList(from: PropertyListSerialization.data(fromPropertyList: info, format: format, options: 0), format: nil) as! [String: Any]
}
check(center.seal("a", sent(message, .xml)) == .right && center.seal("a", sent(message, .binary)) == .right, "the signature survives the way there")
check(center.seal("b", message) == .wrong, "it is for that question only")
for name in message.keys where name != "signature" {
    check(center.seal("a", message.merging([name: "x"]) { $1 }) == .wrong && center.seal("a", message.filter { $0.key != name }) == .wrong, "nothing changed or left out: \(name)")
}
check(center.seal("a", message.merging(["more": 1]) { $1 }) == .wrong, "nothing added")
check(center.seal("a", center.signed("a", fields, at: SignedCenter.now - 31)) == .wrong, "not an old one")
center.renewKey()
check(try! Data(contentsOf: SignedCenter.keyFile) != first && center.seal("a", message) == .wrong, "a new key each time Grabbit starts")
for (what, spoil) in [("is empty", { try! Data().write(to: SignedCenter.keyFile) }),
                      ("can't be read", { try! FileManager.default.setAttributes([.posixPermissions: 0], ofItemAtPath: SignedCenter.keyFile.path) })] {
    spoil()
    check(!center.hasKey && center.seal("a", center.signed("a", fields)) == .right, "a new key also when the file \(what)")
}
let many = center.signed("a", ["links": (0..<500).map { "https://example.com/pictures/\($0)/" + String(repeating: "x", count: 150) }])
let began = Date()
for _ in 0..<20 { _ = center.seal("a", many) }
check(Date().timeIntervalSince(began) < 0.4, "no time to speak of, also for a page with 500 pictures")
try! FileManager.default.removeItem(at: SignedCenter.keyFile)

// MARK: grabbit-host

let host = Process(), questions = Pipe(), answers = Pipe()
host.executableURL = URL(fileURLWithPath: CommandLine.arguments[1])
host.standardOutput = questions
host.standardInput = answers
var asked: [[String: Any]] = []
Thread.detachNewThread {
    let from = questions.fileHandleForReading
    while case let header = from.readData(ofLength: 4), header.count == 4 {
        let body = from.readData(ofLength: Int(header.withUnsafeBytes { $0.loadUnaligned(as: UInt32.self) }))
        if let one = try? JSONSerialization.jsonObject(with: body) as? [String: Any] { DispatchQueue.main.async { asked.append(one) } }
    }
}
func say(_ message: [String: Any]) { say(try! JSONSerialization.data(withJSONObject: message)) }
func say(_ body: Data) {
    var length = UInt32(body.count)
    answers.fileHandleForWriting.write(Data(bytes: &length, count: 4) + body)
}
try! host.run()
defer { host.terminate() }
say(["type": "hello", "code": "1"])
// macOS looks through a program the first time it runs, and takes a second or more when the Mac is busy.
for _ in 0..<200 where !asked.contains(where: { $0["type"] as? String == "hello" }) { wait(0.05) }
check(asked.contains { $0["type"] as? String == "hello" }, "the helper runs")

func question(_ id: String?) -> [String: Any] {
    var info: [String: Any] = ["pull": "p", "host": Int(host.processIdentifier), "tab": 7]
    info["id"] = id
    return info
}
func post(_ info: [String: Any]) {
    everyone.postNotificationName(.init("no.wiltrus.grabbit.grab"), object: nil, userInfo: info, deliverImmediately: true)
}
func heard(_ id: String) -> Int { asked.filter { $0["type"] as? String == "grab" && $0["id"] as? String == id }.count }

post(question("older"))
wait(0.4)
check(heard("older") == 1, "an app from before still gets its answer, as long as no newer one has run")

center.renewKey()
let name = "no.wiltrus.grabbit.grab", right = center.signed(name, question("right"))
post(right)
wait(0.4)
check(heard("right") == 1, "the app's question")
post(right)
post(question("plain"))
post(question(nil))
post(right.merging(["id": "changed"]) { $1 })
post(center.signed(name, question("late"), at: SignedCenter.now - 60))
post(center.signed("no.wiltrus.grabbit.askMoment", question("other")))
wait(0.6)
check(heard("right") == 1, "not the same one again")
check(["plain", "", "changed", "late", "other"].allSatisfy { heard($0) == 0 }, "nobody else's")

var results: [[AnyHashable: Any]] = [], pongs = 0
let tokens = [everyone.addObserver(forName: .init("no.wiltrus.grabbit.result"), object: nil, queue: .main) { note in
    if note.userInfo?["host"] as? Int == Int(host.processIdentifier) { results.append(note.userInfo ?? [:]) }
}, everyone.addObserver(forName: .init("no.wiltrus.grabbit.pong"), object: nil, queue: .main) { note in
    if center.seal("no.wiltrus.grabbit.pong", note.userInfo ?? [:]) == .right { pongs += 1 }
}]
say(["type": "result", "id": "right", "link": "https://example.com/1.jpg", "focused": true])
everyone.postNotificationName(.init("no.wiltrus.grabbit.ping"), object: nil, userInfo: nil, deliverImmediately: true)
wait(0.5)
check(results.count == 1 && center.seal("no.wiltrus.grabbit.result", results[0]) == .right && results[0]["link"] as? String == "https://example.com/1.jpg",
      "the answer is signed, and has what an older app reads")
check(pongs == 1, "an older app can still see who is there")
// The way a browser writes a text that was cut in the middle of an emoji. The others are whole.
say(Data(#"{"type":"result","id":"half","link":"https://example.com/4.jpg","page":"\ud83d\ude00 \\ud83d","seen":"a \ud83d","error":"\ude00 b"}"#.utf8))
wait(0.4)
let half = results.last ?? [:]
check(host.isRunning && half["link"] as? String == "https://example.com/4.jpg" && half["page"] as? String == "😀 \\ud83d"
      && half["seen"] as? String == "a " && half["error"] as? String == " b", "half an emoji doesn't stop the helper")
for token in tokens { everyone.removeObserver(token) }

// MARK: The app

let current = UpdateFiles.current, pong = "no.wiltrus.grabbit.pong", result = "no.wiltrus.grabbit.result", file = "no.wiltrus.grabbit.file"
UserDefaults.standard.removeObject(forKey: "helpersSignSince")  // Left when this stopped halfway.
var told = 0
BrowserBridge.tellToReload = { told += 1 }
let chrome: [AnyHashable: Any] = ["browser": "com.google.Chrome", "extension": "0.9.0"], brave: [AnyHashable: Any] = ["browser": "com.brave.Browser"]
check(!BrowserBridge.accepts(result, chrome, .missing) && !BrowserBridge.accepts(file, [:], .missing), "nothing unsigned from a browser that hasn't said it's old")
check(BrowserBridge.accepts(pong, chrome, .missing) && BrowserBridge.accepts(result, chrome, .missing) && BrowserBridge.accepts(file, [:], .missing),
      "a browser that was open during the update still works")
check(!BrowserBridge.accepts(result, brave, .missing) && !BrowserBridge.accepts(result, chrome, .wrong), "only that one, and nothing with a wrong signature")
BrowserBridge.noneLeft()
check(BrowserBridge.accepts(result, chrome, .missing), "and goes on until its extension is new")
check(BrowserBridge.accepts(pong, chrome, .right) && !BrowserBridge.accepts(result, chrome, .missing) && BrowserBridge.accepts(result, chrome, .right),
      "from then on it has to sign")
BrowserBridge.noneLeft()
check(!BrowserBridge.accepts(pong, brave.merging(["extension": current]) { $1 }, .missing) && !BrowserBridge.accepts(file, [:], .missing) && told == 0, "and so do all others")
check(BrowserBridge.accepts(pong, brave.merging(["extension": "0.9.0"]) { $1 }, .missing) && told == 1 && !BrowserBridge.accepts(result, brave, .missing),
      "one that turns up late is told to read the new extension")
let late: [AnyHashable: Any] = ["browser": "com.vivaldi.Vivaldi", "extension": "0.10.0"]
BrowserBridge.grace = 0.1
check(BrowserBridge.accepts(pong, late, .right) && told == 1, "also when it signs, but not in the middle of a grab")
wait(0.3)
check(told == 2 && BrowserBridge.accepts(pong, late, .right) && BrowserBridge.accepts(pong, late.merging(["extension": current]) { $1 }, .right), "right after")
wait(0.3)
check(told == 2, "once, and not one that is new")
let mine: [AnyHashable: Any] = ["browser": "com.example.browser", "host": 1]
check(BrowserBridge.counts(mine, browser: "com.example.browser") && !BrowserBridge.counts(mine, browser: "com.google.Chrome"),
      "the browser that was asked answers, also when another app has come in front since")
check(BrowserBridge.counts(mine, browser: "com.google.Chrome", host: 1) && !BrowserBridge.counts(mine, browser: "com.example.browser", host: 2), "and for the rabbit that one helper")
// Someone can clean up the folder while Grabbit runs. take() names this helper too.
BrowserBridge.center.renewKey()
try! FileManager.default.removeItem(at: SignedCenter.keyFile)
asked = []
var link = "", page = Lookout.Page(browser: "com.google.Chrome", host: Int(host.processIdentifier), tab: 7)
var hidden = false
BrowserBridge.take(page, pull: "p") { if case .link(let found, _, let secret) = $0 { (link, hidden) = (found, secret) } }
wait(0.4)
let id = asked.first { $0["type"] as? String == "grab" }?["id"] as? String ?? ""
say(["type": "result", "id": id, "link": "https://example.com/2.jpg", "focused": true, "hidden": true])
wait(0.4)
check(link == "https://example.com/2.jpg", "the shortcut works also when the key has been cleaned away")
check(hidden, "and says that it was in a private window")
// The site turned Grabbit away, and the browser has to fetch the file. Two profiles can both have found something for that
// press, and one that hasn't got the file says so before the other has fetched it.
for mine in [false, true] {
    var grab = "", got: String?? = nil
    asked = []
    BrowserBridge.take(page, pull: "p") { if case .link(_, let one, _) = $0 { grab = one } }
    wait(0.4)
    let id = asked.first { $0["type"] as? String == "grab" }?["id"] as? String ?? ""
    say(["type": "result", "id": id, "link": "https://example.com/2.jpg", "focused": true])
    wait(0.4)
    if !mine { grab = grab.replacingOccurrences(of: "\(host.processIdentifier)", with: "1") }
    BrowserBridge.file(["https://example.com/2.jpg"], grab: grab) { got = $0 }
    wait(0.4)
    let question = asked.first { $0["type"] as? String == "file" }
    check((question != nil) == mine && (!mine || question?["grab"] as? String == id), mine ? "the browser that found it is asked for the file" : "and no other one")
    guard mine else { continue }
    say(["type": "file", "id": question?["id"] ?? "", "link": "data:image/png;base64,AA"])
    wait(0.4)
    check(got == "data:image/png;base64,AA", "and hands it over")
}
// The extension goes on with a new helper if the one it had has stopped, and still knows what it found.
asked = []
BrowserBridge.file(["https://example.com/2.jpg"], grab: "p@99999999") { _ in }
wait(0.4)
check(asked.contains { $0["type"] as? String == "file" && $0["grab"] as? String == "p" }, "a helper that has stopped is replaced by the one that is there")
// Save All Pictures with two profiles open. The one behind says at once that it isn't in front, and the other can have a long
// page to go through. Nothing is wrong with its window, and it gets the time it needs.
for (what, both, right) in [("a slow page isn't called a private window when another profile is open", false, "page"), ("but it is when none of them has it in front", true, "hidden")] {
    let chrome = "com.google.Chrome", began = Date()
    var got = "", took = 0.0
    let browser = [BrowserBridge.listen("ping") { _ in for one in [1, 2] { BrowserBridge.post("pong", ["browser": chrome, "extension": current, "host": one]) } },
                   BrowserBridge.listen("askPictures") { asked in
        let answer = { (info: [String: Any]) in BrowserBridge.post("pictures", info.merging(["id": asked["id"]!, "browser": chrome]) { $1 }) }
        answer(["error": "not-in-front"])
        if both { return answer(["error": "not-in-front"]) }
        DispatchQueue.main.asyncAfter(deadline: .now() + 5) { answer(["links": ["https://example.com/1.jpg"], "page": "https://example.com/", "focused": true]) }
    }]
    BrowserBridge.pictures(from: chrome) { (got, took) = ("\($0)", Date().timeIntervalSince(began)) }
    for _ in 0..<90 where got.isEmpty { wait(0.1) }
    check(got.hasPrefix(right) && took < (both ? 4.5 : 6), "\(what): \(got.prefix(8)) after \(took)")
    for token in browser { BrowserBridge.center.removeObserver(token) }
}
let folder = SignedCenter.keyFile.deletingLastPathComponent()
try! FileManager.default.removeItem(at: SignedCenter.keyFile)
try! FileManager.default.setAttributes([.posixPermissions: 0o500], ofItemAtPath: folder.path)
(asked, link) = ([], "")
BrowserBridge.take(page, pull: "p") { if case .link(let found, _, _) = $0 { link = found } }
wait(0.4)
let next = asked.first { $0["type"] as? String == "grab" }?["id"] as? String ?? ""
say(["type": "result", "id": next, "link": "https://example.com/3.jpg", "focused": true])
wait(0.4)
let right3 = link == "https://example.com/3.jpg"
try! FileManager.default.setAttributes([.posixPermissions: 0o700], ofItemAtPath: folder.path)
check(right3, "and when no new one can be written")
UserDefaults.standard.removeObject(forKey: "helpersSignSince")
print("ok   signed messages")
host.terminate()
exit(0)
