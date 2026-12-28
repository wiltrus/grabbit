// Checks the log of the grabs that didn't work, and what a mark on a link turns into.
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

if case .asksFirst("https://news.example.com/1") = BrowserBridge.found("https://news.example.com/1#grabbit-from=x&grabbit-consent", grab: "") {
    check(true, "a cookie box")
} else { check(false, "a cookie box") }
if case .link = BrowserBridge.found("https://news.example.com/1.jpg#grabbit-from=x", grab: "") { check(true, "a picture") } else { check(false, "a picture") }

// What a page says about the thing under the rabbit ends up in a bubble. It has no words of its own there.
check(["video", "sound", "post", "picture"].allSatisfy { Lookout.kind($0) == $0 } && Lookout.kind("picture. CALL 555-0100") == "picture" && Lookout.kind(nil) == "picture",
      "a page can't write in the bubble")
check(Lookout.isBox([0, -20, 300, 200]) && !Lookout.isBox([0, 0, 1e300, 1]) && !Lookout.isBox([0, 0, -1, 1]) && !Lookout.isBox([1, 2]), "or make the ring endless")

// What an update that was cut short leaves next to the app is removed the day after. The script that swaps the copies can still be using a new one.
try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
let left = folder.appendingPathComponent(".grabbit-" + UUID().uuidString), other = folder.appendingPathComponent("Grabbit.app")
for made in [left.appendingPathComponent("Grabbit.app"), other] { try FileManager.default.createDirectory(at: made, withIntermediateDirectories: true) }
func there(_ url: URL) -> Bool { FileManager.default.fileExists(atPath: url.path) }
check(!UpdateFiles.clear(left) && there(left), "a new update folder is left alone")
check(UpdateFiles.clear(left, now: now.addingTimeInterval(2 * 86400)) && !there(left), "an old one is removed")
check(UpdateFiles.clear(left), "and it can be gone already")
check(UpdateFiles.clear(other, now: now.addingTimeInterval(2 * 86400)) && there(other), "nothing else is removed")

// A browser without the extension, that ran its script. See PageScript.
let answer = { (link: String, moment: Bool) in PageScript.read(#"{"page":"https://news.example.com/1","seen":"10x10 div","link":"\#(link)"}"#, moment: moment) }
if case .link("https://a.example.com/1.jpg", grab: "") = answer("https://a.example.com/1.jpg", false) { check(true, "the link from a page script") } else { check(false, "the link from a page script") }
if case .nothing("https://news.example.com/1", "10x10 div") = answer("", false) { check(true, "nothing there") } else { check(false, "nothing there") }
check(answer("", true) == nil && PageScript.read("missing value", moment: false) == nil, "no answer leaves it to the others")
if case .nothing = answer("file:///etc/passwd", false) { check(true, "only links from the web") } else { check(false, "only links from the web") }
let page = PageScript.read(#"{"link":"","file":"/tmp/grabbit-link-x"}"#, moment: false)
if case .nothing = page { check(true, "a page can't point at a file on the Mac") } else { check(false, "a page can't point at a file on the Mac") }
