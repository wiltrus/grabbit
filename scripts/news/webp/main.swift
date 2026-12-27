// The film about WebP: the rabbit hops across three files, and they come out as JPEG and PNG.
import AppKit

let cards = [60, 187, 314].map { CGRect(x: $0, y: 122, width: 106, height: 92) }
let after = ["JPEG", "PNG", "JPEG"]
/// When it lands on each, and when it has jumped off to the right.
let lands = [0.95, 1.55, 2.15], gone = 2.85, start = 0.45, length = 5.4

func crop(_ x: Int, _ y: Int, _ width: Int) -> CGImage {
    Film.photo.cropping(to: CGRect(x: x, y: y, width: width, height: width * 92 / 106))!
}
let whole = crop(0, 0, 900), earth = crop(560, 410, 340)
let leaf: NSImage = {
    let symbol = NSImage(systemSymbolName: "leaf.fill", accessibilityDescription: nil)!
    return symbol.withSymbolConfiguration(.init(pointSize: 46, weight: .regular).applying(.init(paletteColors: [NSColor(srgbRed: 0.13, green: 0.64, blue: 0.29, alpha: 1)])))!
}()

/// Where the rabbit's feet are, and how flat it is.
func hop(_ t: Double) -> (at: CGPoint, flat: CGFloat, turn: CGFloat)? {
    let spots = [(start, CGPoint(x: -40, y: 215))] + zip(lands, cards).map { ($0, CGPoint(x: $1.midX, y: $1.minY - 3)) } + [(gone, CGPoint(x: 530, y: 215))]
    guard let n = spots.indices.dropLast().last(where: { t >= spots[$0].0 }), t < gone else { return nil }
    let (from, a) = spots[n], (to, b) = spots[n + 1]
    // It sits for a moment, then jumps.
    let wait = n == 0 ? 0 : 0.14, k = Film.part(t, from + wait, to)
    let sat = n == 0 ? 0 : sin(.pi * Film.part(t, from - 0.001, from + wait + 0.02))
    let high: CGFloat = n == 0 || n == 3 ? 64 : 34
    return (CGPoint(x: a.x + (b.x - a.x) * k, y: a.y + (b.y - a.y) * k - high * 4 * k * (1 - k)), 0.2 * sat, 16 * (k - 0.5) * (k > 0 && k < 1 ? 1 : 0))
}

func file(_ n: Int, _ t: Double) {
    let card = cards[n], land = lands[n], turned = t >= land + 0.13
    // Pressed down by the rabbit, and turned around like a coin.
    let down = 7 * CGFloat(t < land ? 0 : exp(-7 * (t - land)) * cos(18 * (t - land)))
    let coin = abs(cos(.pi * Film.soft(Film.part(t, land, land + 0.26))))
    Film.around(CGPoint(x: card.midX, y: card.midY), by: CGPoint(x: 0, y: down), wide: max(0.03, coin)) {
        Film.shadow(14, 4, 0.18) { Film.fill(card.insetBy(dx: -5, dy: -5), 9, .white) }
        if n == 1 {
            // See-through, the way picture programs show it.
            NSGraphicsContext.saveGraphicsState()
            NSBezierPath(roundedRect: card, xRadius: 5, yRadius: 5).addClip()
            for row in 0..<9 { for column in 0..<10 where (row + column) % 2 == 0 {
                Film.fill(CGRect(x: card.minX + CGFloat(column) * 11, y: card.minY + CGFloat(row) * 11, width: 11, height: 11), 0, NSColor(white: 0.9, alpha: 1))
            } }
            NSGraphicsContext.restoreGraphicsState()
            leaf.draw(in: CGRect(x: card.midX - leaf.size.width / 2, y: card.midY - leaf.size.height / 2, width: leaf.size.width, height: leaf.size.height),
                      from: .zero, operation: .sourceOver, fraction: 1, respectFlipped: true, hints: nil)
        } else { Film.draw(n == 0 ? whole : earth, in: card, round: 5) }
    }
    // The name of the kind, under the file. Back to where it began at the end.
    let back = Film.part(t, length - 0.4, length - 0.1), grow = turned ? Film.pop(Film.part(t, land + 0.13, land + 0.38)) : 1
    let badge = CGRect(x: card.midX - 31, y: card.maxY + 14, width: 62, height: 24), middle = CGPoint(x: badge.midX, y: badge.midY)
    func name(_ text: String, _ plate: NSColor, _ color: NSColor) {
        Film.fill(badge, 12, plate)
        Film.write(text, .systemFont(ofSize: 13, weight: .bold), color, at: CGPoint(x: badge.midX, y: badge.minY + 4), centered: true)
    }
    if !turned || back > 0 { name("WebP", NSColor(white: 0.84, alpha: 1), NSColor(white: 0.42, alpha: 1)) }
    if turned { Film.clear(1 - back) { Film.around(middle, wide: grow, tall: grow) { name(after[n], Film.ink, .white) } } }
}

Film.run(length) { t in
    for n in cards.indices { file(n, t) }
    guard let (at, flat, turn) = hop(t) else { return }
    let height: CGFloat = 72, width = height * CGFloat(Film.rabbit.width) / CGFloat(Film.rabbit.height)
    Film.around(at, turn: turn, wide: 1 + flat * 0.6, tall: 1 - flat) {
        Film.draw(Film.rabbit, in: CGRect(x: at.x - width / 2, y: at.y - height, width: width, height: height))
    }
}
