// The film about speed: the rabbit runs under all the pictures of a post, and has every one of them when it comes out.
import AppKit

let small = CGSize(width: 66, height: 51), row: CGFloat = 84, floor: CGFloat = 246
/// The same photo, from six places.
let photos = [(0, 0, 900), (200, 0, 420), (560, 410, 340), (180, 130, 520), (0, 560, 440), (330, 60, 330)].map { x, y, width in
    Film.photo.cropping(to: CGRect(x: x, y: y, width: width, height: width * 43 / 58))!
}
let places = photos.indices.map { CGPoint(x: 60 + CGFloat($0) * 72, y: row) }
let start = 0.7, through = 0.95, said = 1.85, back = 3.15, length = 4.6
/// Slower in the middle would be more natural. This one is in a hurry.
func run(_ t: Double) -> CGFloat { -50 + 590 * Film.part(t, start, start + through) }
func passes(_ n: Int) -> Double { start + through * Double((places[n].x + 50 - 14) / 590) }
let tall: CGFloat = 92

/// Where the rabbit's feet are: small jumps, as many as there are pictures.
func feet(_ t: Double) -> CGPoint {
    let x = run(t), step = (x - 24) / 72
    return CGPoint(x: x, y: floor - 13 * abs(sin(.pi * step)))
}

/// What it carries leans back, more the higher up it is, and swings.
func carried(_ n: Int, _ t: Double) -> (CGPoint, CGFloat) {
    let at = feet(t), order = CGFloat(n), sway = sin(CGFloat(t) * 21 - order * 0.55)
    return (CGPoint(x: at.x - 2 - order * order * 0.75 + sway * order * 0.7, y: at.y - tall - 10 - order * 14), -4 - order * 1.6 + sway * 3)
}

Film.run(length) { t in
    // Dust, where it ran.
    for n in 0..<9 {
        let began = start + through * Double(n) / 9 + 0.06, k = Film.part(t, began, began + 0.45)
        guard k > 0, k < 1 else { continue }
        let x = run(began) - 20, side = 5 + 9 * k
        Film.fill(CGRect(x: x - side / 2 - 10 * k, y: floor - 4 - side / 2 - 8 * k, width: side, height: side), side / 2, NSColor(white: 0.78, alpha: 0.9 * (1 - k)))
    }
    for n in photos.indices {
        // Where it was, there is nothing but an empty place.
        let gap = CGRect(x: places[n].x - small.width / 2, y: places[n].y - small.height / 2, width: small.width, height: small.height)
        let back = back + 0.09 * Double(n), empty = Film.part(t, passes(n), passes(n) + 0.12) * (1 - Film.part(t, back, back + 0.2))
        if empty > 0 { Film.fill(gap.insetBy(dx: 1, dy: 1), 6, NSColor(white: 0.865, alpha: empty)) }
        if t < passes(n) { Film.print(photos[n], at: places[n], small) }
        if t >= back {
            let grow = max(0.01, Film.pop(Film.part(t, back, back + 0.32)))
            Film.around(places[n], wide: grow, tall: grow) { Film.print(photos[n], at: places[n], small) }
        }
    }
    // What the menu says when it's done.
    let up = Film.pop(Film.part(t, said, said + 0.3)), gone = 1 - Film.part(t, back - 0.35, back - 0.1)
    if t >= said, gone > 0 {
        let plate = CGRect(x: 178, y: 158, width: 124, height: 38), middle = CGPoint(x: plate.midX, y: plate.midY)
        Film.clear(gone) { Film.around(middle, wide: up, tall: up) {
            Film.fill(plate, 19, Film.ink)
            let tick = NSBezierPath()
            tick.move(to: CGPoint(x: plate.minX + 18, y: plate.midY + 1))
            tick.line(to: CGPoint(x: plate.minX + 23.5, y: plate.midY + 6.5))
            tick.line(to: CGPoint(x: plate.minX + 33, y: plate.midY - 6))
            (tick.lineWidth, tick.lineCapStyle, tick.lineJoinStyle) = (3.4, .round, .round)
            NSColor(srgbRed: 0.2, green: 0.78, blue: 0.35, alpha: 1).setStroke()
            tick.stroke()
            Film.write("Saved 6", .systemFont(ofSize: 16, weight: .bold), .white, at: CGPoint(x: plate.minX + 43, y: plate.midY - 10))
        } }
    }
    guard t >= start, t < start + through + 0.1 else { return }
    Film.rabbit(tall, on: feet(t), turn: 7)
    for n in photos.indices where t >= passes(n) {
        let k = Film.soft(Film.part(t, passes(n), passes(n) + 0.13)), (at, turn) = carried(n, t)
        Film.print(photos[n], at: CGPoint(x: places[n].x + (at.x - places[n].x) * k, y: places[n].y + (at.y - places[n].y) * k), small, turn: turn * k)
    }
}
