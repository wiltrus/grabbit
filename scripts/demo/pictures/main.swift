// The film on the front page about All Pictures: a page with six pictures, the menu, the window where three of them are
// picked, and the folder they end up in.
import AppKit

let photos = (1...6).map { Film.load("\(ProcessInfo.processInfo.environment["PHOTOS"]!)/\($0).jpg") }
let cell = CGSize(width: 80, height: 48)
let page = CGRect(x: 16, y: 46, width: 306, height: 180), window = CGRect(x: 16, y: 44, width: 306, height: 184)
let folder = CGRect(x: 350, y: 108, width: 108, height: 76), rabbit = CGPoint(x: 340, y: 31)
let menu = CGRect(x: 322, y: 37, width: 136, height: 112), row: CGFloat = 20
let save = CGRect(x: window.maxX - 74, y: window.maxY - 29, width: 64, height: 22)
let gray = NSColor(white: 0.45, alpha: 1), line = NSColor(white: 0.88, alpha: 1)

// When.
let opens = 1.7, chooses = 3.0, shows = 3.2, picks: [(picture: Int, at: Double)] = [(0, 4.5), (2, 5.2), (4, 5.9)], saves = 6.9, lands = 7.75, length = 10.4
let words: [(at: Double, String)] = [(0, "A page full of pictures"), (opens, "Choose All Pictures…"), (shows + 0.2, "Click the ones you want"), (saves + 0.1, "Only those are saved")]

func onPage(_ n: Int) -> CGRect {
    CGRect(x: page.minX + 19 + CGFloat(n % 3) * 94, y: page.minY + 32 + CGFloat(n / 3) * 70, width: cell.width, height: cell.height)
}
func onShelf(_ n: Int) -> CGRect {
    CGRect(x: window.minX + 19 + CGFloat(n % 3) * 94, y: window.minY + 31 + CGFloat(n / 3) * 58, width: cell.width, height: cell.height)
}
func between(_ a: CGRect, _ b: CGRect, _ k: CGFloat) -> CGRect {
    CGRect(x: a.minX + (b.minX - a.minX) * k, y: a.minY + (b.minY - a.minY) * k, width: a.width + (b.width - a.width) * k, height: a.height + (b.height - a.height) * k)
}

/// A window with its three lights.
func frame(_ box: CGRect, dark: CGFloat) {
    Film.shadow(14, 5, dark) { Film.fill(box, 9, .white) }
    for n in 0..<3 { Film.fill(CGRect(x: box.minX + 10 + CGFloat(n) * 9, y: box.minY + 9, width: 6, height: 6), 3, NSColor(white: 0.8, alpha: 1)) }
    Film.fill(CGRect(x: box.minX, y: box.minY + 23, width: box.width, height: 1), 0, line)
}

func mark(_ box: CGRect, _ grow: CGFloat) {
    let edge = NSBezierPath(roundedRect: box.insetBy(dx: -3, dy: -3), xRadius: 6, yRadius: 6)
    edge.lineWidth = 2.6
    Film.ink.setStroke()
    edge.stroke()
    tick(CGPoint(x: box.maxX - 9, y: box.maxY - 9), 7, Film.ink, grow)
}

func tick(_ middle: CGPoint, _ size: CGFloat, _ color: NSColor, _ grow: CGFloat) {
    Film.around(middle, wide: max(0.01, grow), tall: max(0.01, grow)) {
        Film.fill(CGRect(x: middle.x - size - 1.2, y: middle.y - size - 1.2, width: 2 * size + 2.4, height: 2 * size + 2.4), size + 1.2, .white)
        Film.fill(CGRect(x: middle.x - size, y: middle.y - size, width: 2 * size, height: 2 * size), size, color)
        let path = NSBezierPath(), u = size / 7
        path.move(to: CGPoint(x: middle.x - 3.4 * u, y: middle.y + 0.2 * u))
        path.line(to: CGPoint(x: middle.x - 1 * u, y: middle.y + 2.7 * u))
        path.line(to: CGPoint(x: middle.x + 3.5 * u, y: middle.y - 2.6 * u))
        (path.lineWidth, path.lineCapStyle, path.lineJoinStyle) = (1.9 * u, .round, .round)
        NSColor.white.setStroke()
        path.stroke()
    }
}

func pointer(_ t: Double) -> CGPoint {
    // When it has arrived, when it leaves, and where.
    var stops: [(Double, Double, CGPoint)] = [(0, 0.8, CGPoint(x: 268, y: 205)), (opens - 0.15, opens + 0.35, CGPoint(x: rabbit.x + 1, y: 18)),
                                              (chooses - 0.45, chooses + 0.45, CGPoint(x: menu.minX + 76, y: menu.minY + 34))]
    for pick in picks { let box = onShelf(pick.picture); stops.append((pick.at - 0.1, pick.at + 0.15, CGPoint(x: box.midX - 4, y: box.midY - 2))) }
    stops.append((saves - 0.25, saves + 0.5, CGPoint(x: save.midX + 10, y: save.midY + 2)))
    stops.append((saves + 1.2, length, CGPoint(x: 300, y: 212)))
    for n in 1..<stops.count where t < stops[n].0 {
        let (a, b) = (stops[n - 1].2, stops[n].2), k = Film.soft(Film.part(t, stops[n - 1].1, stops[n].0))
        return CGPoint(x: a.x + (b.x - a.x) * k, y: a.y + (b.y - a.y) * k)
    }
    return stops.last!.2
}

func folderBack() {
    let blue = NSColor(srgbRed: 0.27, green: 0.61, blue: 0.86, alpha: 1)
    Film.fill(CGRect(x: folder.minX, y: folder.minY - 9, width: 46, height: 24), 6, blue)
    Film.fill(folder, 7, blue)
}
func folderFront() {
    Film.fill(CGRect(x: folder.minX, y: folder.minY + 18, width: folder.width, height: folder.height - 18), 7, NSColor(srgbRed: 0.45, green: 0.74, blue: 0.94, alpha: 1))
    Film.write("Grabbit", .systemFont(ofSize: 11, weight: .semibold), Film.ink, at: CGPoint(x: folder.midX, y: folder.maxY + 6), centered: true)
}

Film.run(length) { t in
    // The menu bar, with the rabbit.
    Film.fill(CGRect(x: 0, y: 0, width: 480, height: 34), 0, NSColor(white: 0.985, alpha: 1))
    for (x, w) in [(18, 26), (56, 38), (106, 32), (150, 42), (392, 18), (424, 36)] { Film.fill(CGRect(x: x, y: 13, width: w, height: 8), 4, NSColor(white: 0.84, alpha: 1)) }
    let menuUp = Film.part(t, opens, opens + 0.08) * (1 - Film.part(t, chooses + 0.14, chooses + 0.26))
    if menuUp > 0 { Film.clear(menuUp) { Film.fill(CGRect(x: rabbit.x - 17, y: 4, width: 34, height: 26), 6, NSColor(white: 0.86, alpha: 1)) } }
    Film.rabbit(25, on: CGPoint(x: rabbit.x, y: 29))

    // The page.
    frame(page, dark: 0.13)
    Film.fill(CGRect(x: page.midX - 62, y: page.minY + 5, width: 124, height: 14), 4, NSColor(white: 0.94, alpha: 1))
    Film.write("nasa.gov", .systemFont(ofSize: 8.5), gray, at: CGPoint(x: page.midX, y: page.minY + 6.5), centered: true)
    for n in photos.indices {
        let box = onPage(n)
        Film.draw(photos[n], in: box, round: 3)
        Film.fill(CGRect(x: box.minX, y: box.maxY + 6, width: [58, 44, 64, 50, 60, 42][n], height: 4), 2, NSColor(white: 0.88, alpha: 1))
    }

    folderBack()
    // What is in the folder: behind the front, a little fanned.
    let inside = [CGRect(x: folder.minX + 3, y: folder.minY - 13, width: 50, height: 32), CGRect(x: folder.midX - 25, y: folder.minY - 32, width: 50, height: 32), CGRect(x: folder.maxX - 53, y: folder.minY - 13, width: 50, height: 32)]
    let turns: [CGFloat] = [-7, 1, 7], order = [1, 0, 2]
    let arrives = (0..<3).map { lands + 0.14 * Double($0) }, starts = (0..<3).map { saves + 0.25 + 0.14 * Double($0) }
    for n in order where t >= arrives[n] {
        let box = inside[n]
        Film.print(photos[picks[n].picture], at: CGPoint(x: box.midX, y: box.midY), box.size, edge: 2, turn: turns[n])
    }
    folderFront()
    tick(CGPoint(x: folder.maxX - 2, y: folder.maxY - 2), 10, NSColor(srgbRed: 0.13, green: 0.64, blue: 0.29, alpha: 1), t < arrives[2] + 0.1 ? 0 : Film.pop(Film.part(t, arrives[2] + 0.1, arrives[2] + 0.35)))

    // The window to pick in.
    let up = Film.part(t, shows, shows + 0.22), gone = Film.part(t, saves + 0.2, saves + 0.42), there = up * (1 - gone)
    if there > 0 {
        let moves = Film.soft(Film.part(t, shows + 0.05, shows + 0.6))
        Film.clear(there) {
            frame(window, dark: 0.3)
            Film.write("Grabbit", .systemFont(ofSize: 10, weight: .bold), Film.ink, at: CGPoint(x: window.midX, y: window.minY + 5.5), centered: true)
            for shelf in 0..<2 { Film.fill(CGRect(x: window.minX + 10, y: onShelf(shelf * 3).maxY + 1.5, width: window.width - 20, height: 3.5), 1.7, NSColor(white: 0.82, alpha: 1)) }
            Film.fill(CGRect(x: window.minX, y: save.minY - 7, width: window.width, height: 1), 0, line)
            let count = picks.filter { t >= $0.at }.count, last = picks.last { t >= $0.at }?.at ?? 0
            let bump = count == 0 ? 1 : 1 + 0.08 * sin(.pi * Film.part(t, last, last + 0.2)), down = Film.part(t, saves - 0.06, saves) * (1 - Film.part(t, saves + 0.08, saves + 0.18))
            Film.around(CGPoint(x: save.midX, y: save.midY), wide: bump - 0.08 * down, tall: bump - 0.08 * down) {
                Film.fill(save, 11, count == 0 ? NSColor(white: 0.8, alpha: 1) : Film.ink)
                Film.write(count == 0 ? "Save" : "Save \(count)", .systemFont(ofSize: 12, weight: .bold), .white, at: CGPoint(x: save.midX, y: save.midY - 7.5), centered: true)
            }
            for n in photos.indices {
                let pick = picks.firstIndex { $0.picture == n }
                if let pick, t >= starts[0] - 0.05 { _ = pick; continue }
                // They come from the page.
                let box = between(onPage(n), onShelf(n), moves), on = pick.map { t >= picks[$0].at } ?? false
                let faint: CGFloat = pick == nil && t >= saves ? 0.35 : 1
                Film.clear(faint) { Film.draw(photos[n], in: box, round: 3) }
                if on { mark(box, Film.pop(Film.part(t, picks[pick!].at, picks[pick!].at + 0.2))) }
            }
        }
    }
    // On the way to the folder.
    for n in 0..<3 where t >= starts[0] - 0.05 && t < arrives[n] {
        let k = Film.soft(Film.part(t, starts[n], arrives[n])), box = between(onShelf(picks[n].picture), inside[n], k), lift = 46 * sin(.pi * k)
        Film.print(photos[picks[n].picture], at: CGPoint(x: box.midX, y: box.midY - lift * 0.7), CGSize(width: box.width + 4 * (1 - k), height: box.height + 4 * (1 - k)), edge: 2, turn: turns[n] * k)
    }

    // The menu, as it is in Grabbit.
    if menuUp > 0 {
        Film.clear(menuUp) {
            Film.shadow(14, 5, 0.28) { Film.fill(menu, 8, NSColor(white: 0.985, alpha: 1)) }
            Film.write("Save", .systemFont(ofSize: 10, weight: .semibold), gray, at: CGPoint(x: menu.minX + 12, y: menu.minY + 8))
            for (n, (name, symbol)) in [("All Pictures…", "square.grid.2x2"), ("Video Frame", "film"), ("Sound", "waveform"), ("From Clipboard", "doc.on.clipboard")].enumerated() {
                let box = CGRect(x: menu.minX + 5, y: menu.minY + 24 + CGFloat(n) * row, width: menu.width - 10, height: row)
                let chosen = n == 0 && t >= chooses - 0.62 && !(t >= chooses && t < chooses + 0.07)
                if chosen { Film.fill(box, 5, NSColor(srgbRed: 0.04, green: 0.48, blue: 1, alpha: 1)) }
                let color: NSColor = chosen ? .white : Film.ink
                let image = NSImage(systemSymbolName: symbol, accessibilityDescription: nil)!.withSymbolConfiguration(.init(pointSize: 10, weight: .medium).applying(.init(paletteColors: [color])))!
                image.draw(in: CGRect(x: box.minX + 14 - image.size.width / 2, y: box.midY - image.size.height / 2, width: image.size.width, height: image.size.height), from: .zero, operation: .sourceOver, fraction: 1, respectFlipped: true, hints: nil)
                Film.write(name, .systemFont(ofSize: 12, weight: .medium), color, at: CGPoint(x: box.minX + 27, y: box.minY + 2.5))
            }
        }
    }

    for (n, word) in words.enumerated() {
        let ends = n + 1 < words.count ? words[n + 1].at : length + 1
        let k = Film.part(t, word.at, word.at + 0.15) * (1 - Film.part(t, ends - 0.1, ends))
        if n == 0 && t < 0.2 || k > 0 { Film.clear(n == 0 ? 1 - Film.part(t, ends - 0.1, ends) : k) { Film.write(word.1, .systemFont(ofSize: 17, weight: .bold), Film.ink, at: CGPoint(x: 240, y: 238), centered: true) } }
    }
    let clicks = [opens, chooses, saves] + picks.map(\.at)
    Film.arrow(at: pointer(t), size: 1.15 - 0.2 * clicks.map { Film.part(t, $0 - 0.07, $0) * (1 - Film.part(t, $0 + 0.06, $0 + 0.18)) }.max()!)
}
