// The film about the sound of a video: three keys and S, and the rabbit runs off with the sound. The picture stays.
import AppKit

let player = CGRect(x: 34, y: 40, width: 206, height: 134), card = CGRect(x: 288, y: 62, width: 158, height: 90)
let press = 1.0, off = 1.25, shown = 2.5, back = 4.9, length = 5.8
let picture = Film.photo.cropping(to: CGRect(x: 0, y: 40, width: 900, height: 586))!
let bars = 24

/// How loud it is in each bar. Moves while the video plays, and stands still once it's a file.
func loud(_ n: Int, _ t: Double) -> CGFloat {
    let n = Double(n), a = 0.5 + 0.5 * sin(n * 1.7 + 0.6), b = 0.5 + 0.5 * sin(n * 0.63 + 2.1), c = 0.5 + 0.5 * sin(n * 2.9 + t * 9)
    return CGFloat(0.16 + 0.84 * min(1, 0.5 * a * b + 0.55 * b * b + (t < 0 ? 0.12 : 0.3 * c)))
}

func draw(_ at: CGPoint, _ tall: CGFloat, _ color: NSColor) { Film.fill(CGRect(x: at.x - 1.9, y: at.y - tall / 2, width: 3.8, height: tall), 1.9, color) }
func leaves(_ n: Int) -> Double { off + 0.028 * Double(bars - 1 - n) }
func landed(_ n: Int) -> CGPoint { CGPoint(x: card.minX + 16 + CGFloat(n) * 5.5, y: card.midY) }

/// A bar in the video, or on its way out of it.
func bar(_ n: Int, _ t: Double) {
    let k = Film.soft(Film.part(t, leaves(n), leaves(n) + 0.5)), home = Film.part(t, back + 0.1, back + 0.5), to = landed(n)
    let from = CGPoint(x: player.minX + 24 + CGFloat(n) * 6.9, y: player.maxY - 34)
    if k < 1 {
        let at = CGPoint(x: from.x + (to.x - from.x) * k, y: from.y + (to.y - from.y) * k - 74 * sin(.pi * k))
        draw(at, 6 + 34 * loud(n, t) * (1 - k) + 46 * loud(n, -1) * k, NSColor(white: 1 - 0.933 * Film.part(Double(k), 0.12, 0.4), alpha: 1))
    }
    if home > 0 { Film.clear(home) { draw(from, (6 + 34 * loud(n, t)) * home, .white) } }
}

Film.run(length) { t in
    // The video.
    Film.shadow(16, 5, 0.2) { Film.fill(player.insetBy(dx: -6, dy: -6), 9, .white) }
    NSGraphicsContext.saveGraphicsState()
    NSBezierPath(roundedRect: player, xRadius: 4, yRadius: 4).addClip()
    let drift = CGFloat(sin(2 * .pi * t / length)) * 5
    Film.draw(picture, in: player.insetBy(dx: -9, dy: -6).offsetBy(dx: drift, dy: 0))
    NSGradient(starting: .clear, ending: NSColor(white: 0, alpha: 0.62))!.draw(in: CGRect(x: player.minX, y: player.maxY - 84, width: player.width, height: 84), angle: 90)
    NSGraphicsContext.restoreGraphicsState()
    let line = CGRect(x: player.minX + 14, y: player.maxY - 11, width: player.width - 28, height: 3)
    Film.fill(line, 1.5, NSColor(white: 1, alpha: 0.4))
    Film.fill(CGRect(x: line.minX, y: line.minY, width: line.width * CGFloat(0.2 + 0.6 * t / length), height: line.height), 1.5, .white)

    let held = Film.part(t, press - 0.07, press) * (1 - Film.part(t, press + 0.3, press + 0.42))
    Film.keys(["⌃", "⌥", "⌘", "S"], middle: CGPoint(x: player.midX, y: 221), down: held)

    // The file, which grows out of the first bar that lands, with the rabbit behind it.
    let there = Film.pop(Film.part(t, off + 0.3, off + 0.62)) * (1 - Film.soft(Film.part(t, back, back + 0.35)))
    if there > 0.01 {
        let up = Film.pop(Film.part(t, shown - 0.2, shown + 0.2)) * (1 - Film.soft(Film.part(t, back - 0.5, back - 0.15)))
        let nod = 5 * CGFloat(sin((t - shown) * 8)) * Film.part(t, shown + 0.2, shown + 0.5)
        if up > 0.01 {
            let feet = CGPoint(x: card.maxX - 40, y: card.minY + 96 - 62 * up)
            NSGraphicsContext.saveGraphicsState()
            NSBezierPath(rect: CGRect(x: 0, y: 0, width: Film.size.width, height: card.midY)).addClip()
            Film.rabbit(92, on: feet, turn: 3 + nod)
            NSGraphicsContext.restoreGraphicsState()
        }
        Film.around(CGPoint(x: card.midX, y: card.midY), wide: there, tall: there) {
            Film.shadow(14, 5, 0.2) { Film.fill(card, 10, .white) }
            for n in 0..<bars where t >= leaves(n) + 0.5 { draw(landed(n), 6 + 46 * loud(n, -1), Film.ink) }
        }
    }
    for n in 0..<bars { bar(n, t) }
    Film.clear(Film.part(t, shown - 0.25, shown) * (1 - Film.part(t, back, back + 0.2))) {
        Film.write("Spacewalk_Sound_01.m4a", .systemFont(ofSize: 11.5, weight: .medium), Film.ink, at: CGPoint(x: card.midX, y: card.maxY + 11), centered: true)
    }
}
