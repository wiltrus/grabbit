// The film about the credit in the file: the rabbit hangs a label on a picture.
import AppKit

let picture = CGRect(x: 56, y: 82, width: 172, height: 138), hook = CGPoint(x: 231.5, y: 98)
let label = CGRect(x: 252, y: 108, width: 182, height: 124)
let lines = [("Photo", "NASA"), ("Caption", "Floating free above Earth"), ("From", "nasa.gov")]
let up = 0.5, hang = 1.15, off = 5.0, length = 5.8

/// Swings less and less, like something on a string.
func swing(_ t: Double) -> CGFloat { t < hang ? 0 : 15 * CGFloat(exp(-1.9 * (t - hang)) * cos(6.2 * (t - hang))) }

Film.run(length) { t in
    // Behind the picture, up over the edge, and down again when the label is off.
    let there = Film.pop(Film.part(t, up, up + 0.4)) * (1 - Film.soft(Film.part(t, off + 0.25, off + 0.6)))
    let lean = 5 * CGFloat(sin(.pi * Double(Film.part(t, hang - 0.25, hang + 0.35))))
    let height: CGFloat = 92, width = height * CGFloat(Film.rabbit.width) / CGFloat(Film.rabbit.height)
    let rabbit = CGRect(x: 92, y: picture.minY + 8 - 72 * there, width: width, height: height)
    Film.around(CGPoint(x: rabbit.midX, y: rabbit.maxY), turn: 3 + lean) { Film.draw(Film.rabbit, in: rabbit) }

    Film.shadow(16, 5, 0.2) { Film.fill(picture.insetBy(dx: -7, dy: -7), 9, .white) }
    Film.draw(Film.photo, in: picture, round: 4)
    Film.write("nasa.gov_01.jpg", .systemFont(ofSize: 11.5, weight: .medium), Film.ink, at: CGPoint(x: picture.midX, y: picture.maxY + 13), centered: true)

    // The label comes out from the hook, and goes back in there.
    let out = Film.pop(Film.part(t, hang - 0.15, hang + 0.3)) * (1 - Film.soft(Film.part(t, off, off + 0.35)))
    guard out > 0.01 else { return }
    Film.around(hook, turn: swing(t) + 3, wide: out, tall: out) {
        let string = NSBezierPath()
        string.move(to: hook)
        string.curve(to: CGPoint(x: label.minX + 15, y: label.minY + 15), controlPoint1: CGPoint(x: hook.x + 16, y: hook.y - 6),
                     controlPoint2: CGPoint(x: label.minX + 4, y: label.minY - 2))
        string.lineCapStyle = .round
        Film.shadow(14, 5, 0.22) { Film.fill(label, 10, .white) }
        let edge = NSBezierPath(roundedRect: label.insetBy(dx: 1, dy: 1), xRadius: 9, yRadius: 9)
        edge.lineWidth = 2.4
        Film.ink.setStroke()
        edge.stroke()
        Film.fill(CGRect(x: label.minX + 9, y: label.minY + 9, width: 12, height: 12), 6, Film.ink)
        string.lineWidth = 2.6
        string.stroke()
        Film.fill(CGRect(x: hook.x - 4, y: hook.y - 4, width: 8, height: 8), 4, Film.ink)
        for (n, (name, text)) in lines.enumerated() {
            let shown = Film.part(t, hang + 0.35 + 0.28 * Double(n), hang + 0.6 + 0.28 * Double(n)), y = label.minY + 14 + CGFloat(n) * 35
            Film.clear(shown) {
                let x = label.minX + 28 + 6 * (1 - shown)
                Film.write(name, .systemFont(ofSize: 9.5, weight: .medium), NSColor(white: 0.5, alpha: 1), at: CGPoint(x: x, y: y))
                Film.write(text, .systemFont(ofSize: n == 1 ? 10.5 : 13, weight: .bold), Film.ink, at: CGPoint(x: x, y: y + (n == 1 ? 12.5 : 11)))
            }
        }
    }
}
