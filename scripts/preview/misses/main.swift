// Checks the log of the grabs that didn't work, what a bug report takes from it, and what a mark on a link turns into.
import Foundation

func check(_ right: Bool, _ what: String) {
    print(right ? "ok   \(what)" : "FAIL \(what)")
    if !right { exit(1) }
}

let folder = FileManager.default.temporaryDirectory.appendingPathComponent("grabbit-misses-\(UUID().uuidString)")
defer { try? FileManager.default.removeItem(at: folder) }
Misses.file = folder.appendingPathComponent("misses.log")

let now = Date()
let line = Misses.line("shortcut", "nothing", app: "Aside", page: "https://me:pw@news.example.com/a%20b?key=secret#x", seen: "10x10 div",
                       message: "Two\nlines", since: now.addingTimeInterval(-0.25), now: now)
check(line.hasSuffix("| shortcut | Aside | nothing | https://news.example.com/a%20b | 10x10 div | Two lines | 0.2 s")
      || line.hasSuffix("| shortcut | Aside | nothing | https://news.example.com/a%20b | 10x10 div | Two lines | 0.3 s"), "one line, without what can be a key: \(line)")
check(Misses.address("data:image/png;base64,AAAA") == nil, "never the file itself")
for n in 1...(Misses.limit + 5) { Misses.add("line \(n)") }
let lines = (try? String(contentsOf: Misses.file, encoding: .utf8))?.split(separator: "\n") ?? []
check(lines.count == Misses.limit && lines.first == "line 6" && lines.last == "line \(Misses.limit + 5)", "the oldest are forgotten")
let mode = (try? FileManager.default.attributesOfItem(atPath: Misses.file.path))?[.posixPermissions] as? Int
check(mode == 0o600, "only for this user")

// What a bug report takes from it.
check(Misses.recent() == nil, "a log it can't read says nothing")
Misses.add(Misses.line("shortcut", "busy", now: now.addingTimeInterval(-3600)))
check(Misses.recent() == nil, "an hour ago is long ago")
Misses.add(Misses.line("shortcut", "busy", now: now.addingTimeInterval(3600)))
check(Misses.recent() == nil, "and a clock that was wrong isn't now")
Misses.add(Misses.line("shortcut", "nothing", page: "https://a.example/1", now: now))
check(Misses.recent()?.hasSuffix("| shortcut | nothing | https://a.example/1") == true, "the last one, just now")
let shared = [
    "Couldn't read /Users/kari/My films/a b.mov: no space | 0.2 s": "Couldn't read (a file) | 0.2 s",
    "In ~/Desktop/x or file:///Volumes/T7/y": "In (a file)",
    "https://me:pw@a.example/p/1?key=secret#frag, and http://b.example/Users/tmp/2#x=1 end": "https://a.example/p/1 and http://b.example/Users/tmp/2 end",
    "https://a.example/p;session=1 Is it gone? Yes; try again.": "https://a.example/p Is it gone? Yes; try again.",
    "Kari Nordmann at https://a.example/kari/karins": "(name) at https://a.example/(name)/karins",
    "https://mail.example.com/mail/ola.n+x@post.example.com/inbox, https://a.example/stop/ola%40example.com and Ola@example.com": "https://mail.example.com/mail/(an email)/inbox, https://a.example/stop/(an email) and (an email)",
    "https://mastodon.example/@ola@example.com/1 https://a.example/photos/123@N00/2 https://a.example/logo@2x.png": "https://mastodon.example/@ola@example.com/1 https://a.example/photos/123@N00/2 https://a.example/logo@2x.png",
]
for (line, clean) in shared {
    let got = Help.shareable(line, names: ["kari", "Kari Nordmann", "", "   "])
    check(got == clean, "shared as: \(got)")
}
let site = "https://a.example/", ways = ["bj%C3%B8rn-%C3%A5moe-12", "Bj%C3%B8rn%20%C3%85moe", "bj%c3%b8rn.%c3%a5moe", "personal/bj%C3%B8rn_%C3%A5moe_firm", "Bjørn Åmoe", "bam_1", "bambus"]
check(ways.map { Help.shareable(site + $0, names: ["bam", "Bjørn Åmoe"]) } == ["(name)-12", "(name)", "(name)", "personal/(name)_firm", "(name)", "(name)_1", "bambus"].map { site + $0 },
      "nor the name the way an address has it: \(ways.map { Help.shareable(site + $0, names: ["bam", "Bjørn Åmoe"]) })")

func query(_ link: URL) -> [String: String] {
    Dictionary(uniqueKeysWithValues: (URLComponents(url: link, resolvingAgainstBaseURL: false)?.queryItems ?? []).map { ($0.name, $0.value ?? "") })
}
let odd = "æøå & # + % = ? \" 日本 👩‍👩‍👧\nline 2"
let report = Help.Report(version: "0.9.0", macos: "26.1", mac: "Intel", browser: odd, miss: odd + " `@someone`")
check(query(report.link) == ["template": "bug.yml", "version": "0.9.0", "macos": "26.1", "mac": "Intel", "browser": odd, "log": "```\n\(odd) '@someone'\n```"]
      && report.link.absoluteString.contains("%2B") && !report.link.absoluteString.contains("+"), "every letter comes through: \(report.link)")
let plain = query(Help.Report(version: "0.9.0", macos: "26.1", mac: "Intel").link)
check(plain.keys.sorted() == ["mac", "macos", "template", "version"], "nothing but versions without a yes")
let form = (try? String(contentsOfFile: ".github/ISSUE_TEMPLATE/bug.yml", encoding: .utf8)) ?? ""
check(query(report.link).keys.filter { $0 != "template" }.allSatisfy { form.contains("    id: \($0)\n") }, "the form has all of the fields")
for unit in ["a", "æ", "👩‍👩‍👧", "% "] {
    let long = Help.shareable(String(repeating: unit, count: 4000), names: [])
    let link = Help.Report(browser: String(repeating: "x", count: 60), miss: long).link.absoluteString
    check(link.count <= Help.longest && link.count > 2500 && long.hasSuffix("…") && long.dropLast().allSatisfy { unit.contains($0) }, "a long line is cut for GitHub: \(link.count)")
}
check(Help.mail("A bug", "one & two\nthree", to: "a@b.example")?.absoluteString == "mailto:a@b.example?subject=A%20bug&body=one%20%26%20two%0D%0Athree", "an email")
check(!Help.macos.isEmpty && !Help.mac.isEmpty && Help.browser([nil, URL(fileURLWithPath: "/System/Applications/Calculator.app")]).isEmpty, "only a browser is a browser")
check(Help.browser([URL(fileURLWithPath: "/Applications/Safari.app")]).hasPrefix("Safari "), "with its version: \(Help.browser([URL(fileURLWithPath: "/Applications/Safari.app")]))")

if case .asksFirst("https://news.example.com/1") = BrowserBridge.found("https://news.example.com/1#grabbit-from=x&grabbit-consent", grab: "") {
    check(true, "a cookie box")
} else { check(false, "a cookie box") }
if case .link = BrowserBridge.found("https://news.example.com/1.jpg#grabbit-from=x", grab: "") { check(true, "a picture") } else { check(false, "a picture") }

// A notification about a failure opens the post. A page could have put something else than a web address there.
check(["https://a.example/p?id=1", "http://a.example/p", "HTTPS://a.example/p"].allSatisfy { Notifier.page($0)?.absoluteString == $0 }
      && [nil, "", "/Applications", "file:///System/Applications/Calculator.app", "smb://a.example/share", "shortcuts://run-shortcut?name=x"]
        .allSatisfy { Notifier.page($0) == nil }, "Open Post opens nothing but web pages")

// What a page says about the thing under the rabbit ends up in a bubble. It has no words of its own there.
check(["video", "sound", "post", "picture"].allSatisfy { Lookout.kind($0) == $0 } && Lookout.kind("picture. CALL 555-0100") == "picture" && Lookout.kind(nil) == "picture",
      "a page can't write in the bubble")
check(Lookout.isBox([0, -20, 300, 200]) && !Lookout.isBox([0, 0, 1e300, 1]) && !Lookout.isBox([0, 0, -1, 1]) && !Lookout.isBox([1, 2]), "or make the ring endless")
check(Lookout.isPlace([-1200, 900]) && !Lookout.isPlace([0, 1e300]) && !Lookout.isPlace([.infinity]) && !Lookout.isPlace([.nan]), "or send the rabbit out of this world")
check(Lookout.colour("rgb(9999999, 0, 128)")?.components?.first == 1 && Lookout.colour("red") == nil, "or have a colour of its own")

// What an update that was cut short leaves next to the app is removed the day after. The script that swaps the copies can still be using a new one.
try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
let left = folder.appendingPathComponent(".grabbit-" + UUID().uuidString), other = folder.appendingPathComponent("Grabbit.app")
for made in [left.appendingPathComponent("Grabbit.app"), other] { try FileManager.default.createDirectory(at: made, withIntermediateDirectories: true) }
func there(_ url: URL) -> Bool { FileManager.default.fileExists(atPath: url.path) }
check(!UpdateFiles.clear(left) && there(left), "a new update folder is left alone")
check(UpdateFiles.clear(left, now: now.addingTimeInterval(2 * 86400)) && !there(left), "an old one is removed")
check(UpdateFiles.clear(left), "and it can be gone already")
check(UpdateFiles.clear(other, now: now.addingTimeInterval(2 * 86400)) && there(other), "nothing else is removed")

check((try? UpdateFiles.swap(folder.appendingPathComponent("Moved.app"), staging: left)) == nil, "nor is Grabbit updated where it no longer is")
let ventura = OperatingSystemVersion(majorVersion: 13, minorVersion: 7, patchVersion: 8)
check(UpdateFiles.tooNew(["LSMinimumSystemVersion": "14.0"], here: ventura) == "14.0" && UpdateFiles.tooNew(["LSMinimumSystemVersion": "13.8"], here: ventura) == "13.8",
      "a later Grabbit that needs a later macOS says so, and isn't put in place")
check(["13.0", "13", "13.7.8", "12.4"].allSatisfy { UpdateFiles.tooNew(["LSMinimumSystemVersion": $0], here: ventura) == nil } && UpdateFiles.tooNew(nil) == nil,
      "and one that this Mac can run is")

// What stays at the top of the menu, and for how long.
var top = TopLine()
var number = top.say()
check(top.timeUp(number, keep: false), "what was saved goes away by itself")
number = top.say()
check(!top.timeUp(number, keep: true), "why something failed waits to be read")
top.opened()
check(top.closed(), "and goes when it has been")
number = top.say()
top.opened()
check(!top.timeUp(number, keep: true), "nothing goes away while someone is reading it")
check(top.closed() && !top.closed(), "but afterwards, once")
number = top.say()
top.opened()
check(!top.closed() && top.timeUp(number, keep: true), "read in time, it's gone when its time is up")
top.opened()
number = top.say()
check(!top.timeUp(number, keep: false) && top.closed(), "something new while the menu is open stays there as well")
number = top.say()
_ = top.timeUp(number, keep: true)
_ = top.say()
top.opened()
check(!top.closed(), "and what comes after it isn't taken for read")

// The first time, macOS asks whether Grabbit may read the address in Safari. Nobody has to hurry with the answer.
var asks = [Bool](), told = [String](), outcome: BrowserBridge.Outcome?
let sayNo = DispatchSemaphore(value: 0), permission = BrowserBridge.permission
func turn(_ seconds: TimeInterval) { RunLoop.main.run(until: Date().addingTimeInterval(seconds)) }
BrowserBridge.question = { told.append($0 + ($1 ? " asks" : " is asked")) }
BrowserBridge.permission = { _, ask in
    asks.append(ask)
    if ask { sayNo.wait() }
    return OSStatus(ask ? errAEEventNotPermitted : errAEEventWouldRequireUserConsent)
}
BrowserBridge.page(of: "com.apple.Safari") { outcome = $0 }
turn(0.5)
check(outcome == nil && told == ["Safari asks"] && asks == [false, true], "while macOS asks, Grabbit says what it's about, and waits")
sayNo.signal()
turn(0.5)
if case .noAnswer? = outcome { check(true, "after a no, it doesn't ask Safari") } else { check(false, "after a no, it doesn't ask Safari") }
check(told == ["Safari asks", "Safari is asked"], "and it stops telling people to say yes as soon as they have answered: \(told)")
(told, asks, outcome) = ([], [], nil)
BrowserBridge.permission = { _, ask in asks.append(ask); return OSStatus(errAEEventNotPermitted) }
BrowserBridge.page(of: "com.apple.Safari") { outcome = $0 }
turn(0.5)
if case .noAnswer? = outcome { check(told.isEmpty && !asks.contains(true), "and an old no isn't asked about again") } else { check(false, "and an old no isn't asked about again") }
BrowserBridge.permission = permission

// A browser without the extension, that ran its script. See PageScript.
let answer = { (link: String, moment: Bool) in PageScript.read(#"{"page":"https://news.example.com/1","seen":"10x10 div","link":"\#(link)"}"#, .chromium, moment: moment) }
if case .link("https://a.example.com/1.jpg", grab: "", hidden: false) = answer("https://a.example.com/1.jpg", false) { check(true, "the link from a page script") } else { check(false, "the link from a page script") }
if case .nothing("https://news.example.com/1", "10x10 div") = answer("", false) { check(true, "nothing there") } else { check(false, "nothing there") }
check(answer("", true) == nil && PageScript.read("missing value", .chromium, moment: false) == nil, "no answer leaves it to the others")
check(PageScript.read(#"{"page":"https://news.example.com/1","link":""}"#, .safari, moment: false) == nil, "Safari still gives the page that is open")
if case .nothing = answer("file:///etc/passwd", false) { check(true, "only links from the web") } else { check(false, "only links from the web") }
let page = PageScript.read(#"{"link":"","file":"/tmp/grabbit-link-x"}"#, .chromium, moment: false)
if case .nothing = page { check(true, "a page can't point at a file on the Mac") } else { check(false, "a page can't point at a file on the Mac") }
