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
