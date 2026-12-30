// The film about picking from the shelf: three of the pictures on a page are chosen, and the rabbit runs off with those only.
import AppKit

/// Where each stands, which part of the photo it is, and how large it says it is.
let shelves: [CGFloat] = [98, 192]
struct Picture { let x: CGFloat, shelf: Int, size: CGSize, photo: CGImage, words: String }
let pictures = [(76, 0, 60, 60, 0, 0, 900, "2400 × 2400"), (166, 0, 86, 57, 200, 0, 420, "3000 × 2000"), (270, 0, 86, 48, 0, 560, 600, "1920 × 1080"),
                (354, 0, 44, 62, 200, 60, 330, "1600 × 2260"), (424, 0, 60, 60, 560, 410, 340, "1200 × 1200"),
                (88, 1, 92, 52, 180, 130, 520, "3840 × 2160"), (188, 1, 60, 60, 330, 60, 330, "1400 × 1400"), (272, 1, 46, 62, 0, 300, 320, "1800 × 2430"),
                (382, 1, 118, 48, 0, 505, 900, "5200 × 2115")].map { x, shelf, w, h, cx, cy, cw, words in
    let ratio = CGFloat(h) / CGFloat(w)
    return Picture(x: CGFloat(x), shelf: shelf, size: CGSize(width: w, height: h),
                   photo: Film.photo.cropping(to: CGRect(x: CGFloat(cx), y: CGFloat(cy), width: CGFloat(cw), height: CGFloat(cw) * ratio))!, words: words)
}
/// Which are picked, and when.
let picks: [(picture: Int, at: Double)] = [(1, 1.0), (4, 1.65), (5, 2.35)]
let save = 3.1, hops = 3.3, lands = 3.62, runs = 4.05, back = 4.95, length = 5.8
let button = CGRect(x: 376, y: 222, width: 82, height: 32), home = CGPoint(x: 58, y: 262), tall: CGFloat = 78, rest = CGPoint(x: 300, y: 236)

func box(_ picture: Picture) -> CGRect {
    CGRect(x: picture.x - picture.size.width / 2, y: shelves[picture.shelf] - picture.size.height, width: picture.size.width, height: picture.size.height)
}

/// From one to the next, and it rests a moment on each.
func pointer(_ t: Double) -> CGPoint {
    let stops = [(0.2, 0.0, rest)] + picks.map { pick in
        let box = box(pictures[pick.picture])
        return (pick.at + 0.14, pick.at - 0.12, CGPoint(x: box.midX - 6, y: box.midY - 4))
    } + [(save + 0.3, save - 0.12, CGPoint(x: button.midX + 8, y: button.midY + 2)), (length, save + 1.1, rest)]
    for n in 1..<stops.count where t < stops[n].1 {
        let (a, b) = (stops[n - 1].2, stops[n].2), k = Film.soft(Film.part(t, stops[n - 1].0, stops[n].1))
        return CGPoint(x: a.x + (b.x - a.x) * k, y: a.y + (b.y - a.y) * k + 10 * sin(.pi * k))
    }
    return stops.last!.2
}

/// Peeks up over the edge, jumps when it's time, and is off to the left.
func feet(_ t: Double) -> CGPoint {
    if t < hops { return CGPoint(x: home.x, y: home.y + 46 + 1.2 * sin(t * 2.6)) }
    if t < runs {
        let k = Film.part(t, hops, hops + 0.26)
        return CGPoint(x: home.x, y: home.y + 46 * (1 - k) - 90 * k * (1 - k))
    }
    if t < back { let k = Film.part(t, runs, runs + 0.5); return CGPoint(x: home.x - 170 * k * k, y: home.y - 10 * abs(sin(.pi * k * 3))) }
    return CGPoint(x: home.x, y: home.y + 46 + 40 * (1 - Film.pop(Film.part(t, back, back + 0.35))))
}

func mark(_ box: CGRect, _ grow: CGFloat) {
    let edge = NSBezierPath(roundedRect: box.insetBy(dx: -3.4, dy: -3.4), xRadius: 6.5, yRadius: 6.5)
    edge.lineWidth = 2.4
    Film.ink.setStroke()
    edge.stroke()
    let middle = CGPoint(x: box.maxX - 9, y: box.maxY - 9)
    Film.around(middle, wide: grow, tall: grow) {
        Film.fill(CGRect(x: middle.x - 8, y: middle.y - 8, width: 16, height: 16), 8, .white)
        Film.fill(CGRect(x: middle.x - 7, y: middle.y - 7, width: 14, height: 14), 7, Film.ink)
        let tick = NSBezierPath()
        tick.move(to: CGPoint(x: middle.x - 3.4, y: middle.y + 0.2))
        tick.line(to: CGPoint(x: middle.x - 1, y: middle.y + 2.7))
        tick.line(to: CGPoint(x: middle.x + 3.5, y: middle.y - 2.6))
        (tick.lineWidth, tick.lineCapStyle, tick.lineJoinStyle) = (1.9, .round, .round)
        NSColor.white.setStroke()
        tick.stroke()
    }
}

Film.run(length) { t in
    for y in shelves { Film.fill(CGRect(x: 28, y: y + 3, width: 424, height: 4), 2, NSColor(white: 0.79, alpha: 1)) }
    let at = feet(t), taken = t >= hops
    for (n, picture) in pictures.enumerated() {
        var place = box(picture)
        let order = picks.firstIndex { $0.picture == n }, pick = order.map { picks[$0].at }
        Film.write(picture.words, .systemFont(ofSize: 9, weight: .medium), NSColor(white: 0.45, alpha: 1), at: CGPoint(x: place.midX, y: shelves[picture.shelf] + 10), centered: true)
        let flies = order.map { hops + 0.08 + 0.07 * Double($0) }
        if let flies, taken, t >= flies {
            guard t >= back else { continue }
            let grow = max(0.01, Film.pop(Film.part(t, back + 0.07 * Double(order!), back + 0.32 + 0.07 * Double(order!))))
            Film.around(CGPoint(x: place.midX, y: place.maxY), wide: grow, tall: grow) { Film.draw(picture.photo, in: place, round: 3) }
            continue
        }
        // One that is chosen is lifted off the shelf.
        let up = pick.map { Film.pop(Film.part(t, $0, $0 + 0.2)) } ?? 0, on = pick.map { t >= $0 } ?? false
        place.origin.y -= on ? 5 * up : 0
        Film.draw(picture.photo, in: place, round: 3)
        if on { mark(place, max(0.01, up)) }
    }
    // The button says how many.
    let count = t >= back ? 0 : picks.filter { t >= $0.at }.count, last = picks.last { t >= $0.at }?.at ?? 0
    let bump = count == 0 ? 1 : 1 + 0.07 * sin(.pi * Film.part(t, last, last + 0.2)), down = Film.part(t, save - 0.05, save) * (1 - Film.part(t, save + 0.1, save + 0.22))
    Film.around(CGPoint(x: button.midX, y: button.midY), wide: bump - 0.06 * down, tall: bump - 0.06 * down) {
        Film.fill(button, 16, count == 0 ? NSColor(white: 0.8, alpha: 1) : Film.ink)
        Film.write(count == 0 ? "Save" : "Save \(count)", .systemFont(ofSize: 14, weight: .bold), .white, at: CGPoint(x: button.midX, y: button.midY - 9), centered: true)
    }
    // Dust, where it ran.
    for n in 0..<4 {
        let began = runs + 0.07 * Double(n), k = Film.part(t, began, began + 0.4)
        guard k > 0, k < 1 else { continue }
        let side = 5 + 9 * k, x = home.x - 170 * pow(Film.part(began, runs, runs + 0.5), 2) + 16
        Film.fill(CGRect(x: x - side / 2 + 10 * k, y: home.y - 5 - side / 2 - 8 * k, width: side, height: side), side / 2, NSColor(white: 0.78, alpha: 0.9 * (1 - k)))
    }
    let squash = t < hops ? 0.12 * Film.soft(Film.part(t, hops - 0.14, hops)) : 0.16 * sin(.pi * Film.part(t, lands, lands + 0.18)) + 0.1 * Film.soft(Film.part(t, runs - 0.12, runs)) * (t < runs ? 1 : 0)
    Film.rabbit(tall, on: at, turn: t >= runs && t < back ? -8 : 0, flat: squash)
    guard taken, t < back else { return Film.arrow(at: pointer(t), size: arrow(t)) }
    for (order, pick) in picks.enumerated() {
        let picture = pictures[pick.picture], from = box(picture), flies = hops + 0.08 + 0.07 * Double(order)
        guard t >= flies else { continue }
        let k = Film.soft(Film.part(t, flies, lands + 0.05 * Double(order))), lean = t >= runs ? 5 + 2 * CGFloat(order) : 0
        let top = CGPoint(x: at.x + lean + [0, 3, -2][order], y: at.y - tall * (1 - squash) - 8 - 13 * CGFloat(order))
        // They come in an arc, and get the size of what a rabbit can carry.
        let small = 58 / max(from.width, from.height), size = 1 + (small - 1) * k
        let middle = CGPoint(x: from.midX + (top.x - from.midX) * k, y: from.midY - 5 + (top.y - from.midY + 5) * k - 60 * k * (1 - k))
        Film.print(picture.photo, at: middle, CGSize(width: from.width * size + 6 * k, height: from.height * size + 6 * k), edge: 3 * k, turn: k * [-4, 5, -3][order])
    }
    Film.arrow(at: pointer(t), size: arrow(t))
}

func arrow(_ t: Double) -> CGFloat {
    1.12 - 0.17 * (picks.map(\.at) + [save]).map { Film.part(t, $0 - 0.06, $0) * (1 - Film.part(t, $0 + 0.08, $0 + 0.2)) }.max()!
}
