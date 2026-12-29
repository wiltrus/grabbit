// The app's side of the window to pick pictures from, without the window. Asks the browser that is in front for the
// pictures on its page, as Save All Pictures on Page does, and then does what is asked on a line of its own: pictures [the
// browser], or aside [the folder with its tool and capture.js], then small [how many] [from], scroll [seconds, then it's
// stopped], close. Tells what it got as JSON. Used by browser.mjs. With "itself" it only checks its own part.
import AppKit

guard SignedCenter.keyFile.path.contains("grabbit-hylla") else { print("needs a home folder of its own"); exit(1) }
setbuf(stdout, nil)
func tell(_ what: [String: Any]) { print(String(decoding: try! JSONSerialization.data(withJSONObject: what, options: [.sortedKeys, .withoutEscapingSlashes]), as: UTF8.self)) }

BrowserBridge.center.renewKey()
var page: BrowserBridge.Page?, all: [ShelfPicture] = [], began = Date()
let ms = { Int(Date().timeIntervalSince(began) * 1000) }
func memory() -> Int {
    var info = task_vm_info_data_t(), count = mach_msg_type_number_t(MemoryLayout<task_vm_info_data_t>.size / 4)
    _ = withUnsafeMutablePointer(to: &info) { $0.withMemoryRebound(to: integer_t.self, capacity: Int(count)) { task_info(mach_task_self_, task_flavor_t(TASK_VM_INFO), $0, &count) } }
    return Int(info.phys_footprint / 1_000_000)
}
let sized = { (list: [ShelfPicture]) in list.map { ["entry": $0.entry, "size": [$0.width ?? 0, $0.height ?? 0]] as [String: Any] } }

func got(_ found: BrowserBridge.Page) {
    page = found
    all = found.pictures
    tell(["pictures": sized(all), "title": found.title, "address": found.address, "source": found.source != nil, "canScroll": found.source?.canScroll ?? false, "ms": ms()])
}

/// Without a browser: what the app makes of the answers, and of none.
func checkItself() {
    var right = true, said: [String] = [], got: [String] = [], ends = 0
    func check(_ yes: Bool, _ what: String) { print(yes ? "ok   \(what)" : "FAIL \(what)"); right = right && yes }
    func wait(_ seconds: Double) { RunLoop.main.run(until: Date().addingTimeInterval(seconds)) }
    let old = BrowserBridge.Page(lines: [#"GRABBIT-PAGE:{"page":"https://a.example/","title":"A","links":["https://a.example/1.jpg","data:x"]}"#])!
    check(old.links == ["https://a.example/1.jpg"] && old.pictures[0].width == nil && old.more == nil && old.source == nil, "an answer from before there were sizes")
    let new = BrowserBridge.Page(lines: [#"GRABBIT-PAGE:{"page":"","title":"","links":["https://a/1","https://a/2","https://a/3"],"sizes":[[900,600],[0,0]],"more":true}"#])!
    check(new.pictures.map(\.width) == [900, nil, nil] && new.pictures[0].height == 600 && new.more == true, "a size only for the one that has it")

    let source = PageSource(new.pictures, more: true, patience: 0.4) { what, entries in said.append(([what] + entries).joined(separator: " ")) }
    let hear = { (text: String) in source.hear(Data(text.utf8)); wait(0.1) }
    let dot = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
    let each = { (entry: String, picture: CGImage?) in got.append(entry.suffix(1) + (picture.map { "\($0.width)" } ?? "-")) }
    source.small(["https://a/1", "https://a/2"], each: each)
    source.small(["https://a/2"], each: each)
    hear(#"{"small":[["https://a/1","\#(dot)"],["https://a/2",""],["https://a/9","\#(dot)"]]}"#)
    check(said == ["small https://a/1 https://a/2"] && got == ["11", "2-", "2-"] && !source.waits, "small copies, asked for once, and nil for one that can't be shown")
    source.small(["https://a/3"], each: each)
    wait(1.2)
    check(got.last == "3-" && !source.canScroll, "a browser that says nothing any more isn't waited for")

    let page = PageSource(new.pictures, more: true, patience: 0.4) { what, _ in said.append(what) }
    let tells = { (text: String) in page.hear(Data(text.utf8)); wait(0.1) }
    (said, got) = ([], [])
    page.scroll(found: { got += $0.map { $0.entry.suffix(1) + "\($0.width ?? 0)" } }, done: { ends += 1 })
    tells(#"[{"links":["https://a/3","https://a/4"],"sizes":[[0,0],[90,60]]},{"links":["https://a/4","https://a/5"],"sizes":[[90,60],[0,0]]}]"#)
    page.stopScrolling()
    check(got == ["490", "50"] && ends == 0, "only new pictures on the way down")
    tells(#"{"end":true,"more":true}"#)
    check(ends == 1 && page.canScroll && said == ["browse", "stop"], "and it can go on another time")
    page.scroll(found: { _ in got.append("late") }, done: { ends += 1 })
    page.small(["https://a/1"], each: each)
    page.close(); page.close()
    tells(#"{"links":["https://a/6"],"sizes":[[0,0]],"small":[["https://a/1","\#(dot)"]],"end":true}"#)
    check(got.count == 2 && ends == 1 && said.suffix(3) == ["browse", "small", "leave"], "nothing comes after the window is closed")
    exit(right ? 0 : 1)
}

func ask(_ words: [String]) {
    began = Date()
    switch words.first {
    case "pictures":
        BrowserBridge.pictures(from: words.count > 1 ? words[1] : "com.google.Chrome") { outcome in
            guard case .page(let found) = outcome else { return tell(["pictures": "\(outcome)", "ms": ms()]) }
            got(found)
        }
    case "aside":  // The way savePage() in Sources/main.swift does it.
        let tool = URL(fileURLWithPath: words[1] + "/aside"), script = try! String(contentsOfFile: words[1] + "/capture.js", encoding: .utf8)
        let shelf = AsideShelf(tool), line = AsideLine(tool)
        line?.ask(script.replacingOccurrences(of: "/*WHOLE PAGE*/false", with: "true")) { lines in
            line?.close()
            guard var found = BrowserBridge.Page(lines: lines ?? []) else { return tell(["pictures": "\(lines ?? [])", "ms": ms()]) }
            let address = String(decoding: try! JSONEncoder().encode(found.address), as: UTF8.self)
            if let more = found.more { found.source = shelf?.source(found.pictures, more: more, script: script.replacingOccurrences(of: "/*SHELF*/null", with: address)) }
            got(found)
        }
    case "small":
        guard let source = page?.source else { return tell(["small": 0]) }
        let from = words.count > 2 ? Int(words[2])! : 0, some = Array(all.dropFirst(from).prefix(words.count > 1 ? Int(words[1])! : 500)).map(\.entry), before = memory()
        var times: [Int] = [], slowest = "", missing: [String] = [], kept: [CGImage] = [], left = some.count, folder = ProcessInfo.processInfo.environment["PICTURES"]
        source.small(some) { entry, picture in
            left -= 1
            if let picture {
                times.append(ms())
                slowest = entry
                kept.append(picture)
                if let folder {
                    let file = CGImageDestinationCreateWithURL(URL(fileURLWithPath: "\(folder)/\(String(format: "%03d", from + some.firstIndex(of: entry)!)).png") as CFURL, "public.png" as CFString, 1, nil)!
                    CGImageDestinationAddImage(file, picture, nil)
                    CGImageDestinationFinalize(file)
                }
            } else { missing.append(entry) }
            if left == 0 { tell(["small": times, "missing": missing, "slowest": slowest, "largest": kept.map { max($0.width, $0.height) }.max() ?? 0, "memory": memory() - before, "ms": ms()]) }
        }
        if some.isEmpty { tell(["small": times]) }
    case "scroll":
        guard let source = page?.source, source.canScroll else { return tell(["scroll": "nothing further down"]) }
        var steps: [[Int]] = []
        source.scroll(found: { new in
            steps.append([ms(), new.count])
            all += new
        }, done: { tell(["scroll": steps, "all": sized(all), "canScroll": source.canScroll, "ms": ms()]) })
        if words.count > 1 { DispatchQueue.main.asyncAfter(deadline: .now() + Double(words[1])!) { source.stopScrolling() } }
    case "close":
        page?.source?.close()
        page = nil
        tell(["closed": true])
    default: exit(0)
    }
}
if CommandLine.arguments.contains("itself") { checkItself() }
Thread.detachNewThread {
    while let line = readLine() { DispatchQueue.main.async { ask(line.split(separator: " ").map(String.init)) } }
    DispatchQueue.main.async { exit(0) }
}
RunLoop.main.run()
