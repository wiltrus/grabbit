// What the films about something new have in common, see scripts/news.sh. Each writes raw BGRA frames to standard output,
// or one PNG of a moment:
//
//   <film> <frames per second> <scale> [<seconds>]
import AppKit

enum Film {
    static let size = CGSize(width: 480, height: 270)
    static let ink = NSColor(white: 0.067, alpha: 1), desk = NSColor(srgbRed: 0.925, green: 0.925, blue: 0.917, alpha: 1)
    static let scale = CGFloat(Double(CommandLine.arguments[2])!)
    /// Public domain, from NASA.
    static let photo = load("scripts/demo/photo.jpg"), rabbit = load("assets/rabbit.png")

    static func load(_ path: String) -> CGImage {
        NSImage(contentsOfFile: path)!.representations[0].cgImage(forProposedRect: nil, context: nil, hints: nil)!
    }

    // MARK: When

    static func part(_ t: Double, _ a: Double, _ b: Double) -> CGFloat { CGFloat(min(1, max(0, (t - a) / (b - a)))) }
    /// Starts and stops softly.
    static func soft(_ k: CGFloat) -> CGFloat { k * k * k * (10 - 15 * k + 6 * k * k) }
    /// Goes a little too far, and back.
    static func pop(_ k: CGFloat) -> CGFloat { 1 + 2.7 * pow(k - 1, 3) + 1.7 * pow(k - 1, 2) }

    // MARK: What. Places count from the top left corner.

    static func fill(_ rect: CGRect, _ round: CGFloat, _ color: NSColor) {
        color.setFill()
        NSBezierPath(roundedRect: rect, xRadius: round, yRadius: round).fill()
    }

    static func draw(_ image: CGImage, in rect: CGRect, round: CGFloat = 0) {
        NSGraphicsContext.saveGraphicsState()
        NSBezierPath(roundedRect: rect, xRadius: round, yRadius: round).addClip()
        NSImage(cgImage: image, size: rect.size).draw(in: rect, from: .zero, operation: .sourceOver, fraction: 1, respectFlipped: true, hints: nil)
        NSGraphicsContext.restoreGraphicsState()
    }

    static func shadow(_ blur: CGFloat, _ down: CGFloat, _ dark: CGFloat, _ draw: () -> Void) {
        NSGraphicsContext.saveGraphicsState()
        let shadow = NSShadow()
        shadow.shadowColor = NSColor(white: 0, alpha: dark)
        shadow.shadowBlurRadius = blur * scale
        shadow.shadowOffset = NSSize(width: 0, height: -down * scale)
        shadow.set()
        draw()
        NSGraphicsContext.restoreGraphicsState()
    }

    static func write(_ text: String, _ font: NSFont, _ color: NSColor, at place: CGPoint, centered: Bool = false) {
        let text = NSAttributedString(string: text, attributes: [.font: font, .foregroundColor: color])
        text.draw(at: CGPoint(x: place.x - (centered ? text.size().width / 2 : 0), y: place.y))
    }

    /// Moves, turns and stretches what is drawn, around a point.
    static func around(_ point: CGPoint, by move: CGPoint = .zero, turn: CGFloat = 0, wide: CGFloat = 1, tall: CGFloat = 1, _ draw: () -> Void) {
        let context = NSGraphicsContext.current!.cgContext
        context.saveGState()
        context.translateBy(x: point.x + move.x, y: point.y + move.y)
        context.rotate(by: turn * .pi / 180)
        context.scaleBy(x: wide, y: tall)
        context.translateBy(x: -point.x, y: -point.y)
        draw()
        context.restoreGState()
    }

    /// A picture with a white edge, around its middle.
    static func print(_ image: CGImage, at middle: CGPoint, _ size: CGSize, edge: CGFloat = 4, turn: CGFloat = 0, dark: CGFloat = 0.18) {
        let card = CGRect(x: middle.x - size.width / 2, y: middle.y - size.height / 2, width: size.width, height: size.height)
        around(middle, turn: turn) {
            shadow(10, 3, dark) { fill(card, 6, .white) }
            draw(image, in: card.insetBy(dx: edge, dy: edge), round: 3)
        }
    }

    /// The rabbit, with its feet on a point.
    static func rabbit(_ height: CGFloat, on feet: CGPoint, turn: CGFloat = 0, flat: CGFloat = 0) {
        let width = height * CGFloat(rabbit.width) / CGFloat(rabbit.height)
        around(feet, turn: turn, wide: 1 + flat * 0.6, tall: 1 - flat) {
            draw(rabbit, in: CGRect(x: feet.x - width / 2, y: feet.y - height, width: width, height: height))
        }
    }

    /// The pointer, with its tip on a point.
    static func arrow(at tip: CGPoint, size: CGFloat = 1.12) {
        let shape = NSBezierPath()
        for (n, (x, y)) in [(0, 0), (0, 16), (4, 12.3), (6.7, 18.5), (9.6, 17.3), (6.9, 11.2), (12.5, 11.2)].enumerated() {
            let point = NSPoint(x: tip.x + CGFloat(x) * size, y: tip.y + CGFloat(y) * size)
            n == 0 ? shape.move(to: point) : shape.line(to: point)
        }
        shape.close()
        shape.lineJoinStyle = .round
        shape.lineWidth = 2.6
        NSColor.white.setStroke()
        shape.stroke()
        ink.setFill()
        shape.fill()
    }

    /// Keys in a row, around a middle. down is how far they are pressed, from 0 to 1.
    static func keys(_ names: [String], middle: CGPoint, down: CGFloat) {
        let side: CGFloat = 27, gap: CGFloat = 6, font = NSFont.systemFont(ofSize: 14, weight: .semibold)
        for (n, name) in names.enumerated() {
            let x = middle.x - (CGFloat(names.count) * (side + gap) - gap) / 2 + CGFloat(n) * (side + gap)
            let key = CGRect(x: x, y: middle.y - side / 2 + 3 * down, width: side, height: side)
            fill(key.offsetBy(dx: 0, dy: 3 * (1 - down)), 7, NSColor(white: 0.72, alpha: 1))
            fill(key, 7, down > 0.5 ? ink : .white)
            let size = NSAttributedString(string: name, attributes: [.font: font]).size()
            write(name, font, down > 0.5 ? .white : ink, at: CGPoint(x: key.midX, y: key.midY - size.height / 2), centered: true)
        }
    }

    static func clear(_ alpha: CGFloat, _ draw: () -> Void) {
        guard alpha > 0 else { return }
        let context = NSGraphicsContext.current!.cgContext
        context.saveGState()
        context.setAlpha(alpha)
        context.beginTransparencyLayer(auxiliaryInfo: nil)
        draw()
        context.endTransparencyLayer()
        context.restoreGState()
    }

    static func run(_ length: Double, _ draw: (Double) -> Void) {
        let rate = Double(CommandLine.arguments[1])!, moment = CommandLine.arguments.count > 3 ? Double(CommandLine.arguments[3])! : nil
        let width = Int(size.width * scale), height = Int(size.height * scale)
        let context = CGContext(data: nil, width: width, height: height, bitsPerComponent: 8, bytesPerRow: width * 4,
                                space: CGColorSpace(name: CGColorSpace.sRGB)!,
                                bitmapInfo: CGImageAlphaInfo.premultipliedFirst.rawValue | CGBitmapInfo.byteOrder32Little.rawValue)!
        context.interpolationQuality = .high
        context.translateBy(x: 0, y: size.height * scale)
        context.scaleBy(x: scale, y: -scale)
        NSGraphicsContext.current = NSGraphicsContext(cgContext: context, flipped: true)
        for frame in moment.map({ [Int(($0 * rate).rounded())] }) ?? Array(0..<Int((length * rate).rounded())) {
            autoreleasepool {
                fill(CGRect(origin: .zero, size: size), 0, desk)
                draw(Double(frame) / rate)
                FileHandle.standardOutput.write(moment != nil
                    ? NSBitmapImageRep(cgImage: context.makeImage()!).representation(using: .png, properties: [:])!
                    : Data(bytesNoCopy: context.data!, count: width * height * 4, deallocator: .none))
            }
        }
    }
}
