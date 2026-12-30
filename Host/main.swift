// grabbit-host: the native messaging helper for Grabbit's browser extension.
//
// The browser starts this program when the extension connects, and talks to it over stdin and
// stdout (4-byte length, then JSON). It passes messages between the extension and the Grabbit
// app, which listens for distributed notifications:
//
//   app  → host → extension   "no.wiltrus.grabbit.grab"   {id, alone}   which post is under the pointer? alone: only the
//                                                                        one picture in it is wanted
//   extension → host → app    "no.wiltrus.grabbit.result" {id, link, page, focused, browser, error}
//                                                                        error "busy": the page didn't answer in time
//   app  → host → extension   "no.wiltrus.grabbit.askMoment" {id}       what does the video under it show right now?
//                                                                        The answer is a result, as for grab.
//   app  → host → extension   "no.wiltrus.grabbit.askFile" {id, host, grab, links}  the site turned Grabbit away, so
//                                                                        fetch the file that grab was about
//   extension → host → app    "no.wiltrus.grabbit.file" {id, link}
//   app  → host → extension   "no.wiltrus.grabbit.askPictures" {id}     which pictures does the page have?
//   extension → host → app    "no.wiltrus.grabbit.pictures" {id, links, title, page, focused, browser, error, host, sizes, more}
//                                                                        sizes: the width and height of each, 0 when it
//                                                                        isn't sure. more: the page goes on further down.
//                                                                        An extension from before 1.0 has neither.
//   app  → host → extension   "no.wiltrus.grabbit.askShelf" {id, host, what, links}   the window to pick from is open.
//                                                                        what: small (copies of these), browse (go down
//                                                                        the page), stop, or leave when it's closed
//   extension → host → app    "no.wiltrus.grabbit.shelf" {id, host, browser, file}   an answer, as JSON in a file. See
//                                                                        shelf() in capture.js and Sources/PageSource.swift
//   app  → host               "no.wiltrus.grabbit.ping"                  are you there?
//   host → app                "no.wiltrus.grabbit.pong"   {browser, extension, host}   the version of its code
//   app  → host → extension   "no.wiltrus.grabbit.reload" {version}      read yourself from disk again, if
//                                                                        you're not this version
//
// While the rabbit is out of the menu bar, see Sources/Lookout.swift:
//
//   app  → host → extension   "no.wiltrus.grabbit.askPull" {id, browsers}   what is it over? Tell each time that changes.
//   extension → host → app    "no.wiltrus.grabbit.sight" {id, host, browser, sight}   that, as JSON
//   extension → host → app    "no.wiltrus.grabbit.loot" {id, host, browser, tab, key, link}   a picture of it
//   app  → host → extension   "no.wiltrus.grabbit.askPlace" {id, at, window, dots, all}   it was let go there, before
//                                                                        the page was listening. all: how many windows
//                                                                        the browser has in that place
//   app  → host → extension   "no.wiltrus.grabbit.endPull" {id}
//
// The question about the link is grab, as for the shortcut, with {pull, host, tab}: only the page it was let go on.
//
// A link can be the file itself, as data:. A notification has no room for that, so then the app gets
// {file} instead of {link}: where the link is written down. The app removes it. An answer that comes when the
// app has stopped waiting is removed here.
//
// Both sides sign what they say, see Sources/SignedCenter.swift.
//
// It quits when the browser closes the connection.
//
// Browsers pass arguments: Chromium the extension's origin (and on Windows a window handle),
// Firefox the path of the host manifest and the extension's id. None are needed, so they are
// ignored. Everything comes from the messages.
import AppKit
import Foundation

let version = Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "0"
/// Any program can post a question. Only those the app has signed get an answer, and only once each. An app from before
/// it signed (someone went back to it) may still ask who is here, and for the extension that belongs to it.
let center = SignedCenter { center, name, info, seal in
    switch seal {
    case .right: return center.isNew(info)
    case .wrong: return false
    case .missing: return !center.hasKey || name == "no.wiltrus.grabbit.ping" || name == "no.wiltrus.grabbit.reload"
    }
}
let output = FileHandle.standardOutput
let writeLock = NSLock()

/// The bundle id of the browser that started us. Walks up the process tree, since some browsers
/// start helpers through a launcher process. Chrome and Firefox start it from their main process
/// (org.mozilla.firefox, org.mozilla.firefoxdeveloperedition, org.mozilla.nightly), so the
/// parent is usually the answer.
let browser: String = {
    var pid = getppid()
    for _ in 0..<6 {
        if let id = NSRunningApplication(processIdentifier: pid)?.bundleIdentifier { return id }
        var info = kinfo_proc()
        var size = MemoryLayout<kinfo_proc>.stride
        var mib: [Int32] = [CTL_KERN, KERN_PROC, KERN_PROC_PID, pid]
        guard sysctl(&mib, 4, &info, &size, nil, 0) == 0 else { break }
        let parent = info.kp_eproc.e_ppid
        if parent <= 1 { break }
        pid = parent
    }
    return ""
}()

/// The version of the code the extension runs. Empty before 0.5.1, which only knew its manifest's, and
/// that can be newer than the code. Only used on the main queue.
var extensionVersion = ""

func send(_ message: [String: Any]) {
    guard let data = try? JSONSerialization.data(withJSONObject: message) else { return }
    var length = UInt32(data.count).littleEndian
    writeLock.lock()
    defer { writeLock.unlock() }
    output.write(Data(bytes: &length, count: 4))
    output.write(data)
}

func readExactly(_ count: Int) -> Data? {
    var data = Data()
    while data.count < count {
        let chunk = FileHandle.standardInput.readData(ofLength: count - data.count)
        if chunk.isEmpty { return nil }
        data.append(chunk)
    }
    return data
}

/// A message from the extension. A browser can cut an emoji in two, as at the end of a long title, and JSONSerialization
/// takes nothing of a message with half a letter in it. So the half is left out.
func read(_ body: Data) -> [String: Any]? {
    if let message = try? JSONSerialization.jsonObject(with: body) { return message as? [String: Any] }
    let half = #"(\\\\|\\u[dD][89abAB]\w\w\\u[dD][c-fC-F]\w\w)|\\u[dD][89a-fA-F]\w\w"#
    let whole = String(decoding: body, as: UTF8.self).replacingOccurrences(of: half, with: "$1", options: .regularExpression)
    return try? JSONSerialization.jsonObject(with: Data(whole.utf8)) as? [String: Any]
}

func post(_ name: String, _ info: [String: Any]) {
    center.postNotificationName(.init(name), object: nil, userInfo: info, deliverImmediately: true)
}

let written = "grabbit-link-", temporary = FileManager.default.temporaryDirectory

/// The link in a message from the extension, as the app gets it.
func linkInfo(_ message: [String: Any]) -> [String: Any] {
    let link = message["link"] as? String ?? ""
    return link.utf8.count > 100_000 ? inFile(Data(link.utf8)) ?? ["link": ""] : ["link": link]
}

/// The same for anything long, or that is nobody else's business: every program can hear a notification.
func inFile(_ data: Data) -> [String: Any]? {
    let file = temporary.appendingPathComponent(written + UUID().uuidString)
    do { try data.write(to: file) } catch { return nil }
    DispatchQueue.main.asyncAfter(deadline: .now() + 120) { try? FileManager.default.removeItem(at: file) }
    return ["file": file.path]
}

/// Those that were left when a browser quit first.
for file in (try? FileManager.default.contentsOfDirectory(at: temporary, includingPropertiesForKeys: [.contentModificationDateKey])) ?? []
where file.lastPathComponent.hasPrefix(written) {
    let since = (try? file.resourceValues(forKeys: [.contentModificationDateKey]))?.contentModificationDate?.timeIntervalSinceNow ?? 0
    if since < -3600 { try? FileManager.default.removeItem(at: file) }
}

center.addObserver(forName: .init("no.wiltrus.grabbit.grab"), object: nil, queue: .main) { note in
    var question: [String: Any] = ["type": "grab", "id": note.userInfo?["id"] as? String ?? ""]
    // Tabs have numbers. Those of another browser or profile are no use here.
    if let pull = note.userInfo?["pull"] as? String {
        guard note.userInfo?["host"] as? Int == Int(getpid()) else { return }
        question["pull"] = pull
        question["tab"] = note.userInfo?["tab"] as? Int ?? 0
    }
    if note.userInfo?["alone"] as? Bool == true { question["alone"] = true }
    send(question)
}
center.addObserver(forName: .init("no.wiltrus.grabbit.askPull"), object: nil, queue: .main) { note in
    // The browsers with a window on the screen. The pages in the others are left alone.
    if let those = note.userInfo?["browsers"] as? [String], !browser.isEmpty, !those.contains(browser) { return }
    send(["type": "pull", "id": note.userInfo?["id"] as? String ?? ""])
}
center.addObserver(forName: .init("no.wiltrus.grabbit.askPlace"), object: nil, queue: .main) { note in
    let info = note.userInfo ?? [:]
    send(["type": "place", "id": info["id"] as? String ?? "", "at": info["at"] as? [Double] ?? [],
          "window": info["window"] as? [Double] ?? [], "dots": info["dots"] as? Double ?? 2, "all": info["all"] as? Int ?? 0])
}
center.addObserver(forName: .init("no.wiltrus.grabbit.endPull"), object: nil, queue: .main) { note in
    send(["type": "back", "id": note.userInfo?["id"] as? String ?? ""])
}
center.addObserver(forName: .init("no.wiltrus.grabbit.askMoment"), object: nil, queue: .main) { note in
    send(["type": "moment", "id": note.userInfo?["id"] as? String ?? ""])
}
center.addObserver(forName: .init("no.wiltrus.grabbit.askFile"), object: nil, queue: .main) { note in
    let info = note.userInfo ?? [:]
    // Zero from an app that doesn't know who found it, and nothing from one before 1.0.
    if let host = info["host"] as? Int, host != 0, host != Int(getpid()) { return }
    send(["type": "file", "id": info["id"] as? String ?? "", "grab": info["grab"] as? String ?? "",
          "links": info["links"] as? [String] ?? []])
}
center.addObserver(forName: .init("no.wiltrus.grabbit.askPictures"), object: nil, queue: .main) { note in
    send(["type": "pictures", "id": note.userInfo?["id"] as? String ?? ""])
}
center.addObserver(forName: .init("no.wiltrus.grabbit.askShelf"), object: nil, queue: .main) { note in
    let info = note.userInfo ?? [:]
    guard info["host"] as? Int == Int(getpid()) else { return }
    send(["type": "shelf", "id": info["id"] as? String ?? "", "what": info["what"] as? String ?? "", "links": info["links"] as? [String] ?? []])
}
center.addObserver(forName: .init("no.wiltrus.grabbit.ping"), object: nil, queue: .main) { _ in
    post("no.wiltrus.grabbit.pong", ["browser": browser, "extension": extensionVersion, "host": Int(getpid())])
}
center.addObserver(forName: .init("no.wiltrus.grabbit.reload"), object: nil, queue: .main) { note in
    guard let wanted = note.userInfo?["version"] as? String, !extensionVersion.isEmpty, wanted != extensionVersion else { return }
    send(["type": "reload"])
}

// Read messages from the extension on a background thread.
Thread.detachNewThread {
    while let header = readExactly(4) {
        let length = Int(header.withUnsafeBytes { $0.loadUnaligned(as: UInt32.self) }.littleEndian)
        guard length > 0, length < 64 << 20, let body = readExactly(length), let message = read(body) else { break }
        DispatchQueue.main.async {
            switch message["type"] as? String {
            case "hello":
                extensionVersion = message["code"] as? String ?? ""
                send(["type": "hello", "version": version])
                post("no.wiltrus.grabbit.pong", ["browser": browser, "extension": extensionVersion, "host": Int(getpid())])
            case "sight":
                guard let sight = String(data: body, encoding: .utf8) else { break }
                post("no.wiltrus.grabbit.sight", ["id": message["id"] as? String ?? "", "host": Int(getpid()), "browser": browser, "sight": sight])
            case "loot":
                post("no.wiltrus.grabbit.loot", ["id": message["id"] as? String ?? "", "host": Int(getpid()), "browser": browser,
                                                 "tab": message["tab"] as? Int ?? 0, "key": message["key"] as? String ?? ""].merging(linkInfo(message)) { $1 })
            case "result":
                var info: [String: Any] = ["browser": browser, "host": Int(getpid())]
                for key in ["id", "page", "error", "seen"] { info[key] = message[key] as? String ?? "" }
                for key in ["focused", "hidden"] { info[key] = message[key] as? Bool ?? false }
                post("no.wiltrus.grabbit.result", info.merging(linkInfo(message)) { $1 })
            case "file":
                post("no.wiltrus.grabbit.file", ["id": message["id"] as? String ?? ""].merging(linkInfo(message)) { $1 })
            case "pictures":
                var info: [String: Any] = ["browser": browser, "links": message["links"] as? [String] ?? [],
                                           "focused": message["focused"] as? Bool ?? false, "hidden": message["hidden"] as? Bool ?? false]
                for key in ["id", "page", "title", "error"] { info[key] = message[key] as? String ?? "" }
                if let sizes = message["sizes"] as? [Int] {
                    info.merge(["host": Int(getpid()), "sizes": sizes, "more": message["more"] as? Bool ?? false]) { $1 }
                }
                post("no.wiltrus.grabbit.pictures", info)
            case "shelf":
                guard let file = inFile(body) else { break }
                post("no.wiltrus.grabbit.shelf", ["id": message["id"] as? String ?? "", "host": Int(getpid()), "browser": browser].merging(file) { $1 })
            default:
                break
            }
        }
    }
    exit(0)
}

RunLoop.main.run()
