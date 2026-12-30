// The film about copying what was grabbed: four pictures are taken from a page, one after the other. ⌃⌥C copies them all, and
// ⌘V puts them in a chat at the same time.
import AppKit

let bar: CGFloat = 34, zoom: CGFloat = 1.42, icon = CGPoint(x: 356, y: 17), title: CGFloat = 17
let page = CGRect(x: 16, y: 46, width: 250, height: 168), chat = CGRect(x: 282, y: 46, width: 182, height: 168)
let size = CGSize(width: 70, height: 47)
let photos = [(0, 60, 840), (0, 560, 440), (330, 60, 330), (560, 410, 340), (180, 130, 520), (0, 330, 420)].map { x, y, width in
    Film.photo.cropping(to: CGRect(x: x, y: y, width: width, height: width * 47 / 70))!
}
let places = photos.indices.map { CGRect(x: page.minX + 13 + CGFloat($0 % 3) * 77, y: page.minY + 29 + CGFloat($0 / 3) * 68, width: size.width, height: size.height) }
let grabs: [(photo: Int, at: Double)] = [(0, 0.7), (2, 1.2), (4, 1.7), (3, 2.2)]
let turns = 2.5, copy = 3.1, click = 3.95, paste = 4.4, clears = 5.85, length = 6.4
let blue = NSColor(srgbRed: 0.04, green: 0.52, blue: 1, alpha: 1)
/// The large one, for a menu bar that is seen from closer up than on a Mac.
let rabbit = NSImage(cgImage: Film.rabbit.cropping(to: CGRect(x: 43, y: 22, width: 251, height: 292))!, size: NSSize(width: 17.2, height: 20))

/// 1 while a key is down.
func down(_ t: Double, _ at: Double, _ held: Double = 0.13) -> CGFloat { Film.part(t, at - 0.07, at) * (1 - Film.part(t, at + held, at + held + 0.11)) }
func between(_ t: Double, _ a: Double, _ b: Double) -> CGFloat { Film.part(t, a, a + 0.12) * (1 - Film.part(t, b, b + 0.25)) }

func pointer(_ t: Double) -> CGPoint {
    let rest = CGPoint(x: 262, y: 228), field = CGPoint(x: chat.minX + 84, y: chat.maxY - 20)
    let stops = [(0.15, 0.0, rest)] + grabs.map { grab in
        (grab.at + 0.1, grab.at - 0.1, CGPoint(x: places[grab.photo].midX + 4, y: places[grab.photo].midY + 4))
    } + [(click + 0.2, click - 0.08, field), (length, click + 0.95, rest)]
    for n in 1..<stops.count where t < stops[n].1 {
        let (a, b) = (stops[n - 1].2, stops[n].2), begins = n == 5 ? copy + 0.2 : stops[n - 1].0
        let k = Film.soft(Film.part(t, begins, stops[n].1))
        return CGPoint(x: a.x + (b.x - a.x) * k, y: a.y + (b.y - a.y) * k + 8 * sin(.pi * k))
    }
    return rest
}

func window(_ frame: CGRect, _ inside: () -> Void) {
    Film.shadow(16, 4, 0.18) { Film.fill(frame, 9, .white) }
    NSGraphicsContext.saveGraphicsState()
    NSBezierPath(roundedRect: frame, xRadius: 9, yRadius: 9).addClip()
    inside()
    Film.fill(CGRect(x: frame.minX, y: frame.minY, width: frame.width, height: title), 0, NSColor(white: 0.965, alpha: 1))
    Film.fill(CGRect(x: frame.minX, y: frame.minY + title, width: frame.width, height: 0.5), 0, NSColor(white: 0.87, alpha: 1))
    for n in 0..<3 { Film.fill(CGRect(x: frame.minX + 9 + CGFloat(n) * 10, y: frame.minY + 5.5, width: 6, height: 6), 3, NSColor(white: 0.82, alpha: 1)) }
    NSGraphicsContext.restoreGraphicsState()
}

func ring(_ box: CGRect, _ clear: CGFloat, _ round: CGFloat = 5.5) {
    guard clear > 0 else { return }
    for (wide, share) in [(6.5, 0.22), (2.4, 1.0)] {
        let edge = NSBezierPath(roundedRect: box.insetBy(dx: -1.6, dy: -1.6), xRadius: round, yRadius: round)
        edge.lineWidth = wide
        blue.withAlphaComponent(share * clear).setStroke()
        edge.stroke()
    }
}

func drawPage(_ t: Double) {
    window(page) {
        for (n, place) in places.enumerated() {
            Film.fill(CGRect(x: place.minX, y: place.maxY + 7, width: [44, 52, 38, 50, 40, 46][n], height: 5), 2.5, NSColor(white: 0.89, alpha: 1))
            // One after the other when they are taken, and all at once when they are copied.
            let grab = grabs.first { $0.photo == n }?.at
            let one = grab.map { between(t, $0, $0 + 0.3) } ?? 0, all = grab == nil ? 0 : between(t, copy, clears)
            let grow = 1 + 0.07 * (grab == nil ? 0 : sin(.pi * Film.part(t, copy, copy + 0.26)))
            Film.around(CGPoint(x: place.midX, y: place.midY), wide: grow, tall: grow) {
                Film.draw(photos[n], in: place, round: 4)
                ring(place, max(one, all))
            }
        }
    }
}

func drawChat(_ t: Double) {
    // The field grows for the pictures, and what was said moves up.
    let gone = Film.part(t, clears, clears + 0.18), come = Film.pop(Film.part(t, paste + 0.08, paste + 0.36))
    // Not so far past that they touch.
    let there = max(0.01, come > 1 ? 1 + (come - 1) * 0.4 : come)
    let open = Film.soft(Film.part(t, paste - 0.04, paste + 0.15)) * (1 - Film.soft(Film.part(t, clears + 0.08, clears + 0.42))), line: CGFloat = 24, room = size.height * 2 + 6 + 8
    let field = CGRect(x: chat.minX + 10, y: chat.maxY - 10 - line - room * open, width: chat.width - 20, height: line + room * open)
    window(chat) {
        for (up, x, width) in [(94, 0, 96), (64, 1, 70), (34, 0, 112)] as [(CGFloat, CGFloat, CGFloat)] {
            let place = CGRect(x: x == 0 ? field.minX : field.maxX - width, y: field.minY - up, width: width, height: 22)
            Film.fill(place, 9, NSColor(white: x == 0 ? 0.93 : 0.82, alpha: 1))
        }
        Film.fill(field, 11, NSColor(white: 0.76, alpha: 1))
        Film.fill(field.insetBy(dx: 1, dy: 1), 10, .white)
        // The line where one writes, and the button to send it.
        let y = field.maxY - line / 2, on = t >= click && t < clears + 0.1
        if !on { Film.fill(CGRect(x: field.minX + 11, y: y - 2.5, width: 58, height: 5), 2.5, NSColor(white: 0.87, alpha: 1)) }
        else if (t - (t < paste ? click : paste)).truncatingRemainder(dividingBy: 1) < 0.55 { Film.fill(CGRect(x: field.minX + 11, y: y - 6, width: 1.6, height: 12), 0.8, Film.ink) }
        let send = CGPoint(x: field.maxX - 12, y: y)
        Film.fill(CGRect(x: send.x - 8, y: send.y - 8, width: 16, height: 16), 8, t >= paste + 0.1 && gone < 0.5 ? Film.ink : NSColor(white: 0.8, alpha: 1))
        let arrow = NSBezierPath()
        arrow.move(to: CGPoint(x: send.x, y: send.y + 3.8))
        arrow.line(to: CGPoint(x: send.x, y: send.y - 3.6))
        arrow.move(to: CGPoint(x: send.x - 3.1, y: send.y - 0.6))
        arrow.line(to: CGPoint(x: send.x, y: send.y - 3.8))
        arrow.line(to: CGPoint(x: send.x + 3.1, y: send.y - 0.6))
        (arrow.lineWidth, arrow.lineCapStyle, arrow.lineJoinStyle) = (1.7, .round, .round)
        NSColor.white.setStroke()
        arrow.stroke()
        // All of them, in the order they were taken.
        guard t >= paste else { return }
        NSGraphicsContext.saveGraphicsState()
        NSBezierPath(rect: CGRect(x: field.minX, y: field.minY, width: field.width, height: field.height - line)).addClip()
        Film.clear(1 - gone) {
            for (n, grab) in grabs.enumerated() {
                let box = CGRect(x: field.minX + 8 + CGFloat(n % 2) * (size.width + 6), y: field.minY + 8 + CGFloat(n / 2) * (size.height + 6), width: size.width, height: size.height)
                Film.around(CGPoint(x: box.midX, y: box.midY), wide: there, tall: there) { Film.draw(photos[grab.photo], in: box, round: 4) }
            }
        }
        NSGraphicsContext.restoreGraphicsState()
    }
}

func menuBar(_ t: Double) {
    Film.fill(CGRect(x: 0, y: 0, width: Film.size.width, height: bar), 0, NSColor(white: 0.985, alpha: 1))
    for (x, width) in [(18, 26), (56, 38), (106, 32), (150, 42), (300, 18), (396, 18), (428, 36)] {
        Film.fill(CGRect(x: CGFloat(x), y: 12.5, width: CGFloat(width), height: 9), 4.5, NSColor(white: 0.84, alpha: 1))
    }
    let size = MenuBarRabbit.size, place = CGRect(x: icon.x - size.width * zoom / 2, y: icon.y - size.height * zoom / 2, width: size.width * zoom, height: size.height * zoom)
    func draw(_ mark: MenuBarRabbit.Mark, _ progress: Double) {
        MenuBarRabbit.image(rabbit, mark, progress: progress).draw(in: place, from: .zero, operation: .sourceOver, fraction: 1, respectFlipped: true, hints: nil)
    }
    // A check mark for each that is taken, and one for the copy.
    guard let last = (grabs.map(\.at) + [copy]).last(where: { t >= $0 + 0.06 }), t < clears else { return draw(.none, 1) }
    draw(.saved, min(1, (t - last - 0.06) / 0.32))
}

Film.run(length) { t in
    drawPage(t)
    drawChat(t)
    menuBar(t)
    // The same keys take one and copy them all, but for the last.
    let held = (grabs.map(\.at) + [copy]).map { down(t, $0) }.max()!, row: CGFloat = 241, last = CGPoint(x: page.midX + 33, y: row)
    let turn = Film.soft(Film.part(t, turns, turns + 0.3)) - Film.soft(Film.part(t, clears, clears + 0.3))
    Film.keys(["⌃", "⌥"], middle: CGPoint(x: page.midX - 16.5, y: row), down: held)
    Film.around(last, wide: max(0.02, abs(cos(.pi * turn)))) { Film.keys([turn > 0.5 ? "C" : "S"], middle: last, down: held) }
    Film.keys(["⌘", "V"], middle: CGPoint(x: chat.midX, y: row), down: down(t, paste, 0.5))
    let pressed = Film.part(t, click - 0.05, click) * (1 - Film.part(t, click + 0.08, click + 0.2))
    Film.arrow(at: pointer(t), size: 1.12 - 0.17 * pressed)
}
