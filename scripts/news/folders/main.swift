// The film about sorting: the rabbit hops along four folders with a pile on its head, and each thing goes in its own.
import AppKit

let names = ["Pictures", "Videos", "Sounds", "Graphics"], folder = CGSize(width: 86, height: 58), floor: CGFloat = 222
let lands = [0.62, 1.52, 2.42, 3.32], hop = 0.46, length = 4.9, card = CGSize(width: 58, height: 44)
let middle = (0..<4).map { 60 + CGFloat($0) * 120 }, ground = floor - folder.height + 6, tall: CGFloat = 70
let photos = [(0, 560, 440), (560, 410, 340)].map { x, y, width in Film.photo.cropping(to: CGRect(x: x, y: y, width: width, height: width * 36 / 50))! }

func line(_ path: NSBezierPath, _ width: CGFloat, _ color: NSColor) {
    (path.lineWidth, path.lineCapStyle, path.lineJoinStyle) = (width, .round, .round)
    color.setStroke()
    path.stroke()
}

/// A picture, a video, a sound and a drawing, each as a card.
func thing(_ kind: Int, at place: CGPoint, turn: CGFloat, dark: CGFloat = 0.2) {
    Film.around(place, turn: turn) {
        let box = CGRect(x: place.x - card.width / 2, y: place.y - card.height / 2, width: card.width, height: card.height), inside = box.insetBy(dx: 4, dy: 4)
        if kind < 2 {
            Film.print(photos[kind], at: place, card, dark: dark)
        } else {
            Film.shadow(10, 3, dark) { Film.fill(box, 6, .white) }
            Film.fill(inside, 3, NSColor(white: 0.93, alpha: 1))
        }
        switch kind {
        case 1:
            Film.fill(CGRect(x: place.x - 10, y: place.y - 10, width: 20, height: 20), 10, .white)
            let play = NSBezierPath()
            for (n, (x, y)) in [(-3.2, -5.0), (5.4, 0), (-3.2, 5)].enumerated() {
                let point = CGPoint(x: place.x + x, y: place.y + y)
                n == 0 ? play.move(to: point) : play.line(to: point)
            }
            play.close()
            Film.ink.setFill()
            play.fill()
        case 2:
            for (n, height) in [7, 15, 24, 12, 19, 27, 14, 21, 9].enumerated() {
                Film.fill(CGRect(x: place.x - 20 + CGFloat(n) * 4.75, y: place.y - CGFloat(height) / 2, width: 2.6, height: CGFloat(height)), 1.3, Film.ink)
            }
        case 3:
            // A curve with its handles, as in a drawing program.
            let ends = [CGPoint(x: place.x - 17, y: place.y + 9), CGPoint(x: place.x + 17, y: place.y + 9)]
            let pulls = [CGPoint(x: place.x - 13, y: place.y - 14), CGPoint(x: place.x + 13, y: place.y - 14)]
            let curve = NSBezierPath(), handles = NSBezierPath(), blue = NSColor(srgbRed: 0.04, green: 0.52, blue: 1, alpha: 1)
            curve.move(to: ends[0])
            curve.curve(to: ends[1], controlPoint1: pulls[0], controlPoint2: pulls[1])
            for (end, pull) in zip(ends, pulls) { handles.move(to: end); handles.line(to: pull) }
            line(handles, 1, blue)
            line(curve, 2.8, Film.ink)
            for end in ends { Film.fill(CGRect(x: end.x - 3, y: end.y - 3, width: 6, height: 6), 1, blue) }
            for pull in pulls { Film.fill(CGRect(x: pull.x - 2.6, y: pull.y - 2.6, width: 5.2, height: 5.2), 2.6, blue) }
        default: break
        }
    }
}

/// Where the rabbit's feet are, and how flat it is from the last landing.
func rabbit(_ t: Double) -> (feet: CGPoint, flat: CGFloat, turn: CGFloat) {
    let stops = [-70] + middle + [Film.size.width + 70], times = lands + [lands[3] + 0.9]
    for (n, land) in times.enumerated() where t < land {
        let k = Film.part(t, land - hop, land), last = n == 0 ? -1 : t - times[n - 1]
        let flat = last < 0 ? 0 : 0.13 * sin(.pi * Film.part(last, 0, 0.2)) + 0.1 * sin(.pi * Film.part(t, land - hop - 0.14, land - hop + 0.02))
        return (CGPoint(x: stops[n] + (stops[n + 1] - stops[n]) * k, y: ground - 30 * sin(.pi * k)), flat, 7 * sin(2 * .pi * k))
    }
    return (CGPoint(x: stops.last!, y: ground), 0, 0)
}

/// The card with this number in what is left of the pile. The first one is on top.
func pile(_ n: Int, _ t: Double) -> (place: CGPoint, turn: CGFloat) {
    let (feet, flat, turn) = rabbit(t), under = CGFloat(3 - n)
    // The pile follows a little late.
    let sway = rabbit(max(0, t - 0.04 * Double(under))).feet
    return (CGPoint(x: feet.x + (sway.x - feet.x) * 0.35, y: min(feet.y, sway.y) - tall * (1 - flat) * 0.97 - card.height / 2 + 8 - under * 8),
            [-4, 3, -2, 2][n] + turn * 0.6)
}

func back(_ n: Int, _ k: CGFloat) {
    let x = middle[n] - folder.width / 2, y = floor - folder.height
    Film.around(CGPoint(x: middle[n], y: floor), wide: 1 + 0.05 * k, tall: 1 - 0.09 * k) {
        Film.fill(CGRect(x: x, y: y - 7, width: 36, height: 20), 5, NSColor(white: 0.27, alpha: 1))
        Film.fill(CGRect(x: x, y: y, width: folder.width, height: folder.height), 7, NSColor(white: 0.27, alpha: 1))
    }
}

func front(_ n: Int, _ k: CGFloat) {
    Film.around(CGPoint(x: middle[n], y: floor), wide: 1 + 0.05 * k, tall: 1 - 0.09 * k) {
        Film.shadow(8, -1, 0.35) { Film.fill(CGRect(x: middle[n] - folder.width / 2, y: floor - folder.height + 11, width: folder.width, height: folder.height - 11), 7, Film.ink) }
    }
    Film.write(names[n], .systemFont(ofSize: 13, weight: .semibold), Film.ink, at: CGPoint(x: middle[n], y: floor + 10), centered: true)
}

Film.run(length) { t in
    let give = lands.map { land in 1 * sin(.pi * Film.part(t, land + 0.3, land + 0.55)) }
    let (feet, flat, turn) = rabbit(t)
    Film.rabbit(tall, on: feet, turn: turn, flat: flat)
    for n in 0..<4 { back(n, give[n]) }
    // What is left on the head, from the bottom up.
    for n in (0..<4).reversed() where t < lands[n] + 0.06 {
        let (place, turn) = pile(n, t)
        thing(n, at: place, turn: turn)
    }
    for n in 0..<4 {
        let off = lands[n] + 0.06, k = Film.part(t, off, off + 0.3)
        if k > 0, k < 1 {
            // A small jump off the pile, and down behind the front.
            let from = pile(n, off), y = from.place.y + (floor - 12 - from.place.y) * k * k - 26 * sin(.pi * min(1, k * 1.25)) * (1 - k)
            thing(n, at: CGPoint(x: from.place.x + (middle[n] - from.place.x) * k, y: y), turn: from.turn * (1 - k) + (n % 2 == 0 ? 5 : -5) * k)
        }
        front(n, give[n])
    }
}
