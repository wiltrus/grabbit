// The film about the sack: three grabs fall into it, and the last one is dragged straight into a layout. The sack is drawn
// with Grabbit's own shapes (Sources/Sack.swift).
import AppKit

let bar: CGFloat = 24, icon = CGPoint(x: 366, y: 12), slot = CGRect(x: 58, y: 84, width: 196, height: 160)
let photos = [(0, 560, 440), (560, 410, 340), (0, 0, 900)].map { x, y, width in
    Film.photo.cropping(to: CGRect(x: x, y: y, width: width, height: width * 160 / 196))!
}
/// The last one is on top.
let falls = [0.35, 0.95, 1.4], press = 2.45, there = 3.4, release = 3.6, leaves = 4.75, clears = 5.85, length = 6.4
let print = CGSize(width: 86, height: 70), held = CGPoint(x: icon.x + 12, y: bar + SackView.middle + 8), rest = CGPoint(x: 300, y: 236)
let drop = CGPoint(x: slot.midX + 10, y: slot.midY + 12)
let small = NSImage(contentsOfFile: "assets/menubar@2x.png")!
small.size = NSSize(width: 17, height: 20)

/// Through some values, softly between each, as in the app.
func through(_ values: [CGFloat], _ times: [Double], _ k: CGFloat) -> CGFloat {
    guard k > 0 else { return values[0] }
    for n in 1..<values.count where Double(k) <= times[n] {
        let part = (k - CGFloat(times[n - 1])) / CGFloat(times[n] - times[n - 1])
        return values[n - 1] + (values[n] - values[n - 1]) * part * part * (3 - 2 * part)
    }
    return values.last!
}

/// Up to the sack, over to the empty place with the picture, and back.
func pointer(_ t: Double) -> CGPoint {
    func way(_ a: CGPoint, _ b: CGPoint, _ k: CGFloat, _ bow: CGFloat) -> CGPoint {
        CGPoint(x: a.x + (b.x - a.x) * k, y: a.y + (b.y - a.y) * k + bow * sin(.pi * k))
    }
    if t < press { return way(rest, held, Film.soft(Film.part(t, 1.5, press - 0.15)), 10) }
    if t < release + 0.25 { return way(held, drop, Film.soft(Film.part(t, press + 0.08, there)), 22) }
    return way(drop, rest, Film.soft(Film.part(t, release + 0.25, release + 1.05)), 10)
}

func image(_ picture: CGImage, _ size: CGSize) -> NSImage {
    SackView.paper(NSImage(cgImage: picture, size: NSSize(width: picture.width, height: picture.height)), size, edge: 2.2, symbol: nil, text: nil)
}
let prints = photos.map { image($0, print) }

func screen(_ t: Double) {
    let window = CGRect(x: 34, y: 42, width: 412, height: 260)
    Film.shadow(18, 5, 0.2) { Film.fill(window, 10, .white) }
    NSGraphicsContext.saveGraphicsState()
    NSBezierPath(roundedRect: window, xRadius: 10, yRadius: 10).addClip()
    Film.fill(CGRect(x: 34, y: 42, width: 412, height: 26), 0, NSColor(white: 0.965, alpha: 1))
    Film.fill(CGRect(x: 34, y: 67.5, width: 412, height: 0.5), 0, NSColor(white: 0.87, alpha: 1))
    for n in 0..<3 { Film.fill(CGRect(x: 46 + CGFloat(n) * 12, y: 51.5, width: 7, height: 7), 3.5, NSColor(white: 0.82, alpha: 1)) }
    NSGraphicsContext.restoreGraphicsState()
    for (n, width) in [150, 164, 126, 0, 158, 164, 164, 92].enumerated() where width > 0 {
        Film.fill(CGRect(x: 272, y: 88 + CGFloat(n) * 18, width: CGFloat(width), height: 8), 4, NSColor(white: 0.905, alpha: 1))
    }
    // The empty place, that lights up when the picture is over it.
    let over = Film.part(t, there - 0.3, there - 0.15) * (1 - Film.part(t, release, release + 0.15))
    Film.fill(slot, 6, NSColor(white: 0.935, alpha: 1))
    let edge = NSBezierPath(roundedRect: slot.insetBy(dx: 1, dy: 1), xRadius: 5, yRadius: 5)
    edge.lineWidth = 1.5
    edge.setLineDash([5, 4], count: 2, phase: 0)
    NSColor(white: 0.74, alpha: 1).setStroke()
    edge.stroke()
    if t >= release, t < length {
        // From the size of a print to the whole place.
        let k = max(0, Film.pop(Film.part(t, release, release + 0.3))), from = CGRect(x: slot.midX - print.width / 2, y: slot.midY - print.height / 2, width: print.width, height: print.height)
        let box = CGRect(x: from.minX + (slot.minX - from.minX) * k, y: from.minY + (slot.minY - from.minY) * k,
                         width: from.width + (slot.width - from.width) * k, height: from.height + (slot.height - from.height) * k)
        Film.clear(1 - Film.part(t, clears, clears + 0.35)) { Film.draw(photos[2], in: box, round: 6) }
    }
    if over > 0 {
        let ring = NSBezierPath(roundedRect: slot, xRadius: 6, yRadius: 6)
        for (wide, clear) in [(7.0, 0.22), (2.6, 1.0)] {
            ring.lineWidth = wide
            NSColor(srgbRed: 0.04, green: 0.52, blue: 1, alpha: clear * over).setStroke()
            ring.stroke()
        }
    }
}

func menuBar(_ t: Double) {
    Film.fill(CGRect(x: 0, y: 0, width: Film.size.width, height: bar), 0, NSColor(white: 0.985, alpha: 1))
    for (x, width) in [(18, 22), (52, 30), (94, 26), (132, 34), (324, 14), (396, 14), (422, 38)] {
        Film.fill(CGRect(x: CGFloat(x), y: 8.5, width: CGFloat(width), height: 7), 3.5, NSColor(white: 0.84, alpha: 1))
    }
    let size = MenuBarRabbit.size, place = CGRect(x: icon.x - size.width / 2, y: icon.y - size.height / 2, width: size.width, height: size.height)
    // It gives a little jump for each that falls.
    let jump = falls.map { -3.5 * sin(.pi * Film.part(t, $0 - 0.12, $0 + 0.12)) }.min()!
    MenuBarRabbit.image(small, .none, progress: 1, pose: .init(y: -jump)).draw(in: place, from: .zero, operation: .sourceOver, fraction: 1, respectFlipped: true, hints: nil)
}

func stroke(_ path: CGPath, _ width: CGFloat, _ color: NSColor, dash: [CGFloat] = []) {
    let context = NSGraphicsContext.current!.cgContext
    context.saveGState()
    context.addPath(path)
    context.setLineWidth(width)
    context.setLineCap(dash.isEmpty ? .round : .butt)
    context.setLineJoin(.round)
    if !dash.isEmpty { context.setLineDash(phase: 0, lengths: dash) }
    context.setStrokeColor(color.cgColor)
    context.strokePath()
    context.restoreGState()
}

func sack(_ t: Double) {
    guard t >= falls[0], t < leaves + 0.2 else { return }
    let context = NSGraphicsContext.current!.cgContext, low: CGFloat = 133
    let taken = t >= press + 0.08, up = Film.part(t, leaves, leaves + 0.2)
    let down = through([-low, 7, -2, 0], [0, 0.55, 0.8, 1], Film.part(t, falls[0], falls[0] + 0.33)) - (low + 8) * up * up
    var tall = through([1, 1.07, 0.98, 1], [0, 0.6, 0.82, 1], Film.part(t, falls[0], falls[0] + 0.33))
    for fall in falls.dropFirst() where t >= fall { tall *= through([1, 1, 1.05, 0.99, 1], [0, 0.4, 0.65, 0.85, 1], Film.part(t, fall, fall + 0.3)) }
    context.saveGState()
    context.clip(to: CGRect(x: 0, y: bar, width: Film.size.width, height: Film.size.height - bar))
    context.translateBy(x: icon.x, y: bar + down)
    let rope = CGMutablePath()
    rope.move(to: CGPoint(x: 0, y: -4))
    rope.addLine(to: CGPoint(x: 0, y: 12))
    stroke(rope, 4.5, Film.ink)
    stroke(rope, 2.1, .white, dash: [5, 2.2])
    context.scaleBy(x: 2 - tall, y: tall)
    let cloth = SackView.cloth((SackView.rest / 2, SackView.rest / 2), low)
    stroke(cloth, 3.8, .white)
    context.addPath(cloth)
    context.setFillColor(Film.ink.cgColor)
    context.fillPath()
    stroke(SackView.folds, 1.5, .white)
    let thread = CGMutablePath()
    thread.addPath(SackView.ends)
    thread.move(to: CGPoint(x: -10, y: SackView.tie))
    thread.addQuadCurve(to: CGPoint(x: 10, y: SackView.tie), control: CGPoint(x: 0, y: SackView.tie + 4))
    stroke(SackView.ends, 6, Film.ink)
    stroke(thread, 2.6, .white)
    // The last one in is on top, until it's taken.
    let inside = falls.indices.filter { t >= falls[$0] && !(taken && $0 == 2) }
    for (n, one) in inside.reversed().enumerated().reversed() {
        let size = prints[one].size, k = one == 0 ? 1 : Film.part(t, falls[one], falls[one] + 0.24)
        let place = CGPoint(x: [0, -5, 6][n], y: SackView.middle + [0, -1.5, -2][n] + through([-26, 3, 0], [0, 0.65, 1], k))
        Film.clear(Film.part(t, falls[one] - 0.01, falls[one] + 0.08)) {
            Film.around(place, turn: inside.count == 1 ? -2 : [1, -7, 7][n]) {
                prints[one].draw(in: CGRect(x: place.x - size.width / 2, y: place.y - size.height / 2, width: size.width, height: size.height),
                                 from: .zero, operation: .sourceOver, fraction: 1, respectFlipped: true, hints: nil)
            }
        }
    }
    if inside.count > 1 {
        let ticket = SackView.ticket("\(inside.count)"), knot = CGPoint(x: 26, y: SackView.tie + 8), last = falls[inside.last!]
        let grow = taken ? 1 : through([1, 1.18, 1], [0, 0.4, 1], Film.part(t, last, last + 0.24))
        Film.around(knot, turn: 6, wide: grow, tall: grow) {
            ticket.draw(in: CGRect(x: knot.x - 5, y: knot.y - ticket.size.height / 2, width: ticket.size.width, height: ticket.size.height),
                        from: .zero, operation: .sourceOver, fraction: 1, respectFlipped: true, hints: nil)
        }
    }
    context.restoreGState()
}

Film.run(length) { t in
    screen(t)
    sack(t)
    menuBar(t)
    let at = pointer(t)
    if t >= press + 0.08, t < release {
        // Under the pointer, as macOS carries it.
        let size = prints[2].size, middle = CGPoint(x: at.x - 12, y: at.y - 8)
        Film.around(middle, turn: -3) { Film.shadow(12, 5, 0.3) {
            prints[2].draw(in: CGRect(x: middle.x - size.width / 2, y: middle.y - size.height / 2, width: size.width, height: size.height),
                           from: .zero, operation: .sourceOver, fraction: 0.94, respectFlipped: true, hints: nil)
        } }
    }
    Film.arrow(at: at, size: 1.12 - 0.17 * Film.part(t, press - 0.06, press) * (1 - Film.part(t, release, release + 0.12)))
}
