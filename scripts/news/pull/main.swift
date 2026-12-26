// Draws the little film about pulling the rabbit down, for the window that tells what is new. The rope, the rabbit and
// the theft are drawn by Grabbit's own code (Sources/Heist.swift), so the film shows what really happens. Built and run
// by scripts/news.sh, from the repo's folder. Writes raw BGRA frames to standard output, or one PNG of a moment.
//
//   pull <frames per second> <scale>              the film
//   pull <frames per second> <scale> <seconds>    one moment, as a PNG
import AppKit

let rate = Double(CommandLine.arguments[1])!, scale = CGFloat(Double(CommandLine.arguments[2])!)
let moment = CommandLine.arguments.count > 3 ? Double(CommandLine.arguments[3])! : nil
let size = CGSize(width: 480, height: 270), length = 6.4

// The screen in the film, counted from the top left corner.
let bar: CGFloat = 24, icon = CGPoint(x: 368, y: 12), picture = CGRect(x: 58, y: 84, width: 196, height: 160)
let drop = CGPoint(x: 126, y: 166), rest = CGPoint(x: 300, y: 232)

func load(_ path: String) -> CGImage {
    NSImage(contentsOfFile: path)!.representations[0].cgImage(forProposedRect: nil, context: nil, hints: nil)!
}
let photo: CGImage = {
    let whole = load("scripts/demo/photo.jpg"), width = CGFloat(whole.width), height = width * picture.height / picture.width
    return whole.cropping(to: CGRect(x: 0, y: 0, width: width, height: height))!
}()
let small = NSImage(contentsOfFile: "assets/menubar@2x.png")!
small.size = NSSize(width: 17, height: 20)

// MARK: What happens when

let press = 1.2, pull = 1.34, there = 2.5, release = 3.3
let heist = Heist(), stage = Stage(area: CGRect(origin: .zero, size: size), bar: bar, scale: scale, rabbit: load("assets/rabbit.png"))
heist.stages = [stage]
let target = Heist.Target(key: "photo", box: picture, round: 6, behind: CGColor(gray: 1, alpha: 1), note: "IOU 1 picture")
var landed: Double?
heist.landed = { _ in landed = 0 }

func part(_ t: Double, _ a: Double, _ b: Double) -> CGFloat { CGFloat(min(1, max(0, (t - a) / (b - a)))) }
/// Starts and stops softly, like a hand.
func hand(_ k: CGFloat) -> CGFloat { k * k * k * (10 - 15 * k + 6 * k * k) }
func pop(_ k: CGFloat) -> CGFloat { 1 + 2.7 * pow(k - 1, 3) + 1.7 * pow(k - 1, 2) }

func mix(_ a: CGPoint, _ b: CGPoint, _ k: CGFloat, bow: CGFloat) -> CGPoint {
    let bow = bow * sin(.pi * k)
    return CGPoint(x: a.x + (b.x - a.x) * k + bow, y: a.y + (b.y - a.y) * k + bow * 0.6)
}

/// Up to the menu bar, down to the picture in a small bow, and out of the way, to where it began.
func pointer(_ t: Double) -> CGPoint {
    if t < pull { return mix(rest, icon, hand(part(t, 0.2, 1.05)), bow: 14) }
    if t < release + 0.25 { return mix(icon, drop, hand(part(t, pull, there)), bow: 26) }
    return mix(drop, rest, hand(part(t, release + 0.25, release + 1)), bow: 8)
}

func act(_ t: Double, _ passed: Double) {
    let at = pointer(t)
    heist.pointer = at
    if heist.act == .home, landed == nil, t >= pull, at.y - icon.y >= 4 { heist.begin(icon: icon, bar: bar, pointer: at, calm: false) }
    if heist.act == .out {
        let over = picture.contains(at)
        heist.light(over ? target : nil)
        heist.say(over ? "Let go to grab the picture" : nil)
        if t >= release { heist.steal(target, picture: photo) }
    }
    landed = landed.map { $0 + passed }
    heist.step(passed)
}

// MARK: Drawing

/// Places count from the top in what is drawn here.
func fill(_ rect: CGRect, _ round: CGFloat, _ white: CGFloat) {
    NSColor(white: white, alpha: 1).setFill()
    NSBezierPath(roundedRect: rect, xRadius: round, yRadius: round).fill()
}

func screen(_ t: Double) {
    NSColor(srgbRed: 0.925, green: 0.925, blue: 0.917, alpha: 1).setFill()
    NSRect(origin: .zero, size: size).fill()
    // A browser window with a picture and some words.
    let window = CGRect(x: 34, y: 42, width: 412, height: 260)
    NSGraphicsContext.saveGraphicsState()
    let shadow = NSShadow()
    shadow.shadowColor = NSColor(white: 0, alpha: 0.2)
    shadow.shadowBlurRadius = 18 * scale
    shadow.shadowOffset = NSSize(width: 0, height: -5 * scale)
    shadow.set()
    fill(window, 10, 1)
    NSGraphicsContext.restoreGraphicsState()
    NSGraphicsContext.saveGraphicsState()
    NSBezierPath(roundedRect: window, xRadius: 10, yRadius: 10).addClip()
    fill(CGRect(x: 34, y: 42, width: 412, height: 26), 0, 0.965)
    fill(CGRect(x: 34, y: 67.5, width: 412, height: 0.5), 0, 0.87)
    for n in 0..<3 { fill(CGRect(x: 46 + CGFloat(n) * 12, y: 51.5, width: 7, height: 7), 3.5, 0.82) }
    fill(CGRect(x: 170, y: 48.5, width: 140, height: 13), 4, 0.905)
    NSGraphicsContext.restoreGraphicsState()
    for (n, width) in [150, 164, 126, 0, 158, 164, 164, 92].enumerated() where width > 0 {
        fill(CGRect(x: 272, y: 88 + CGFloat(n) * 18, width: CGFloat(width), height: 8), 4, 0.905)
    }
    NSGraphicsContext.saveGraphicsState()
    NSBezierPath(roundedRect: picture, xRadius: 6, yRadius: 6).addClip()
    NSImage(cgImage: photo, size: picture.size).draw(in: picture, from: .zero, operation: .sourceOver, fraction: 1, respectFlipped: true, hints: nil)
    NSGraphicsContext.restoreGraphicsState()
    // The menu bar, with the rabbit as the only thing in it that is somebody.
    fill(CGRect(x: 0, y: 0, width: size.width, height: bar), 0, 0.985)
    for (x, width) in [(18, 22), (52, 30), (94, 26), (132, 34)] { fill(CGRect(x: CGFloat(x), y: 8.5, width: CGFloat(width), height: 7), 3.5, 0.84) }
    for (x, width) in [(326, 14), (398, 14), (424, 38)] { fill(CGRect(x: CGFloat(x), y: 8.5, width: CGFloat(width), height: 7), 3.5, 0.84) }
    if t >= press, t < pull + 0.06 {
        NSColor(white: 0, alpha: 0.1).setFill()
        NSBezierPath(roundedRect: CGRect(x: icon.x - 17, y: 1.5, width: 34, height: 21), xRadius: 6, yRadius: 6).fill()
    }
    rabbit(t)
}

/// The one in the menu bar moves as in Sources/MenuBarRabbit.swift.
func rabbit(_ t: Double) {
    var pose = MenuBarRabbit.Pose(), mark = MenuBarRabbit.Mark.none, progress = 1.0
    let peek = 1 - pow(1 - part(t, 1.0, 1.18), 3)
    if heist.act != .home { pose = .shadow }
    else if let landed {
        let k = CGFloat(min(1, landed / 0.42)), up = k < 0.55, e = pop(up ? k / 0.55 : (k - 0.55) / 0.45)
        pose = up ? .init(y: -12 + 16 * e, size: 0.7 + 0.42 * e) : .init(y: 4 - 4 * e, size: 1.12 - 0.12 * e)
        if landed > 0.42 { (mark, progress) = (.saved, min(1, (landed - 0.42) / MenuBarRabbit.duration)) }
    } else { pose = .init(y: -4 * peek, angle: 7 * peek) }
    func draw(_ mark: MenuBarRabbit.Mark, _ clear: CGFloat) {
        let place = CGRect(x: icon.x - MenuBarRabbit.size.width / 2, y: icon.y - MenuBarRabbit.size.height / 2,
                           width: MenuBarRabbit.size.width, height: MenuBarRabbit.size.height)
        MenuBarRabbit.image(small, mark, progress: progress, pose: pose)
            .draw(in: place, from: .zero, operation: .sourceOver, fraction: clear, respectFlipped: true, hints: nil)
    }
    let gone = part(t, length - 0.3, length - 0.05)
    draw(.none, 1)
    if mark != .none { if progress < 1 { fill(CGRect(x: icon.x - 12, y: 0.5, width: 24, height: 23), 0, 0.985) }; draw(mark, 1 - gone) }
}

/// Not while the rabbit is pulled: then that is what is under the finger, and an arrow would hide its face.
func arrow(_ t: Double) {
    let at = pointer(t), held = part(t, press - 0.06, press), size = 1.12 - 0.17 * (t < release ? held : 0)
    let clear = t < release ? 1 - part(t, pull + 0.04, pull + 0.16) : part(t, release, release + 0.15)
    guard clear > 0 else { return }
    let shape = NSBezierPath()
    for (n, (x, y)) in [(0, 0), (0, 16), (4, 12.3), (6.7, 18.5), (9.6, 17.3), (6.9, 11.2), (12.5, 11.2)].enumerated() {
        let point = NSPoint(x: at.x + CGFloat(x) * size, y: at.y + CGFloat(y) * size)
        n == 0 ? shape.move(to: point) : shape.line(to: point)
    }
    shape.close()
    shape.lineJoinStyle = .round
    shape.lineWidth = 2.6
    context.setAlpha(clear)
    context.beginTransparencyLayer(auxiliaryInfo: nil)
    NSColor.white.setStroke()
    shape.stroke()
    NSColor(white: 0.067, alpha: 1).setFill()
    shape.fill()
    context.endTransparencyLayer()
}

let width = Int(size.width * scale), height = Int(size.height * scale)
let context = CGContext(data: nil, width: width, height: height, bitsPerComponent: 8, bytesPerRow: width * 4, space: CGColorSpace(name: CGColorSpace.sRGB)!,
                        bitmapInfo: CGImageAlphaInfo.premultipliedFirst.rawValue | CGBitmapInfo.byteOrder32Little.rawValue)!
context.interpolationQuality = .high
context.scaleBy(x: scale, y: scale)

/// Draws with places counted from the top.
func fromTop(_ draw: () -> Void) {
    context.saveGState()
    context.translateBy(x: 0, y: size.height)
    context.scaleBy(x: 1, y: -1)
    let old = NSGraphicsContext.current
    NSGraphicsContext.current = NSGraphicsContext(cgContext: context, flipped: true)
    draw()
    NSGraphicsContext.current = old
    context.restoreGState()
}

for frame in 0..<Int((length * rate).rounded()) {
    let t = Double(frame) / rate
    act(t, frame == 0 ? 0 : 1 / rate)
    if let moment, t + 0.5 / rate < moment { continue }
    autoreleasepool {
        fromTop { screen(t) }
        if !heist.done { heist.draw(); fromTop { stage.root.render(in: context) } }
        fromTop { arrow(t) }
        if moment != nil {
            FileHandle.standardOutput.write(NSBitmapImageRep(cgImage: context.makeImage()!).representation(using: .png, properties: [:])!)
            exit(0)
        }
        FileHandle.standardOutput.write(Data(bytesNoCopy: context.data!, count: width * height * 4, deallocator: .none))
    }
}
