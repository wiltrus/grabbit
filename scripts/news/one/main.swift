// The film about taking one picture of a post: the pointer goes to number three, and the rabbit takes that one only.
import AppKit

let size = CGSize(width: 78, height: 62), row: CGFloat = 158, wanted = 2
let photos = [(200, 0, 420), (0, 560, 440), (0, 60, 840), (560, 410, 340), (330, 60, 330)].map { x, y, width in
    Film.photo.cropping(to: CGRect(x: x, y: y, width: width, height: width * 54 / 70))!
}
let places = photos.indices.map { CGPoint(x: 64 + CGFloat($0) * 88, y: row) }
let there = 1.05, press = 1.3, lands = 1.75, leaps = 2.45, gone = 3.05, back = 4.3, length = 5.2
let prize = places[wanted], tall: CGFloat = 78

/// Down onto the picture, and off with it.
func rabbit(_ t: Double) -> CGPoint? {
    guard t >= lands - 0.42, t < gone else { return nil }
    let top = CGPoint(x: prize.x, y: prize.y - size.height / 2)
    if t < leaps {
        let k = Film.part(t, lands - 0.42, lands)
        return CGPoint(x: -45 + (top.x + 45) * k, y: top.y + 26 * (1 - k) - 160 * k * (1 - k))
    }
    let k = Film.part(t, leaps, gone)
    return CGPoint(x: top.x + 300 * k, y: top.y + 30 * k - 210 * k * (1 - k))
}

Film.run(length) { t in
    let pressed = Film.part(t, lands, lands + 0.05) * CGFloat(t < lands ? 0 : exp(-6 * (t - lands)) * cos(17 * (t - lands)))
    let ring = Film.part(t, press, press + 0.12) * (1 - Film.part(t, press + 0.4, press + 0.75))
    let quiet = Film.part(t, press, press + 0.2) * (1 - Film.part(t, back, back + 0.3))
    for n in photos.indices where n != wanted {
        Film.print(photos[n], at: places[n], size)
        // The others are only looked at.
        Film.fill(CGRect(x: places[n].x - size.width / 2, y: places[n].y - size.height / 2, width: size.width, height: size.height), 6, Film.desk.withAlphaComponent(0.5 * quiet))
    }
    let place = CGRect(x: prize.x - size.width / 2, y: prize.y - size.height / 2, width: size.width, height: size.height)
    if t >= leaps { Film.fill(place.insetBy(dx: 1, dy: 1), 6, NSColor(white: 0.865, alpha: 1)) }
    let feet = rabbit(t), away = t >= leaps
    if t < gone || t >= back {
        let grow = t >= back ? max(0.01, Film.pop(Film.part(t, back, back + 0.32))) : 1
        let at = away && t < gone ? CGPoint(x: feet!.x, y: feet!.y + size.height / 2 - 6) : CGPoint(x: prize.x, y: prize.y + 7 * pressed)
        Film.around(at, turn: away && t < gone ? 10 * Film.part(t, leaps, gone) : 0, wide: grow, tall: grow) { Film.print(photos[wanted], at: at, size) }
    }
    if ring > 0 {
        let blue = NSColor(srgbRed: 0.04, green: 0.52, blue: 1, alpha: 1)
        for (wide, clear) in [(8.0, 0.22), (2.6, 1.0)] {
            let edge = NSBezierPath(roundedRect: place.insetBy(dx: -1, dy: -1), xRadius: 7, yRadius: 7)
            edge.lineWidth = wide
            blue.withAlphaComponent(clear * ring).setStroke()
            edge.stroke()
        }
    }
    if let feet {
        let flat = t < leaps ? 0.2 * CGFloat(sin(.pi * Double(Film.part(t, lands, lands + 0.18)))) + 0.16 * Film.soft(Film.part(t, leaps - 0.16, leaps)) : 0
        Film.rabbit(tall, on: CGPoint(x: feet.x, y: feet.y + (t < leaps ? 7 * pressed + 3 : 3)), turn: away ? 12 : 0, flat: flat)
    }
    // Which one it is, as in the file's name.
    for n in photos.indices {
        let taken = n == wanted && t >= lands, fresh = taken ? Film.pop(Film.part(t, lands, lands + 0.28)) : 1, old = Film.part(t, back, back + 0.3)
        let plate = CGRect(x: places[n].x - 17, y: row + 46, width: 34, height: 22), middle = CGPoint(x: plate.midX, y: plate.midY)
        func number(_ color: NSColor, _ ink: NSColor) {
            Film.fill(plate, 11, color)
            Film.write("0\(n + 1)", .systemFont(ofSize: 12.5, weight: .bold), ink, at: CGPoint(x: plate.midX, y: plate.minY + 3), centered: true)
        }
        if !taken || old > 0 { number(NSColor(white: 0.84, alpha: 1), NSColor(white: 0.42, alpha: 1)) }
        if taken { Film.clear(1 - old) { Film.around(middle, wide: fresh, tall: fresh) { number(Film.ink, .white) } } }
    }
    // The pointer comes, presses, and goes back.
    let k = t < back - 0.9 ? Film.soft(Film.part(t, 0.25, there)) : 1 - Film.soft(Film.part(t, back - 0.9, back - 0.1))
    let rest = CGPoint(x: 330, y: 244), tip = CGPoint(x: prize.x + 12, y: prize.y + 6)
    Film.arrow(at: CGPoint(x: rest.x + (tip.x - rest.x) * k, y: rest.y + (tip.y - rest.y) * k + 14 * sin(.pi * k)), size: 1.12 - 0.17 * Film.part(t, press - 0.06, press) * (1 - Film.part(t, press + 0.12, press + 0.25)))
}
