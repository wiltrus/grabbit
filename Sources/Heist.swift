import AppKit
import QuartzCore

/// Everything that is seen while the rabbit is out of the menu bar: the rope, the rabbit, the dark with a light on what
/// it can take, and the theft. Grabbit draws it on top of all windows, so it looks the same in every browser, and
/// nothing is changed in the page.
///
/// Places count from the top left corner of the main screen and down, as in the browsers. Time only goes when step()
/// says so.
final class Heist {
    /// What the rabbit is over, or takes.
    struct Target: Equatable {
        var key = ""
        var box: CGRect
        var round: CGFloat = 0
        /// The page's own colour there, for the empty place that is left.
        var behind: CGColor?
        /// What the note says that is left in it.
        var note = "IOU"
        /// Shown when there is no picture of it.
        var symbol = "photo"
    }
    enum Act { case home, out, waiting, stealing, empty, up }

    private(set) var act = Act.home
    /// Where the pointer is. The rabbit hangs from it.
    var pointer = CGPoint.zero
    /// The rabbit is back in the menu bar: true with something in its hands.
    var landed: (Bool) -> Void = { _ in }
    /// Nothing is left to draw.
    private(set) var done = true
    /// Only words that stand still.
    private(set) var still = false
    /// One for each screen.
    var stages: [Stage] = []

    /// The rabbit on the rope, and how large the one in the menu bar is next to it.
    static let size: CGFloat = 84, small: CGFloat = 0.2744
    /// Where the rope is tied, between the ears, and the middle of the icon, in shares of the picture.
    static let knot = CGPoint(x: 0.478, y: 0.366), middle = CGPoint(x: 0.5006, y: 0.5006)

    // MARK: Where things are

    /// The knot, how fast it moves, the angle in degrees and how fast that changes, the size, and how stretched it is.
    fileprivate struct Pose {
        var x: CGFloat = 0, y: CGFloat = 0, vx: CGFloat = 0, vy: CGFloat = 0, a: CGFloat = 0, av: CGFloat = 0
        var s: CGFloat = 1, sx: CGFloat = 1, sy: CGFloat = 1
    }
    fileprivate struct Light { var target: Target, on = true, amount = 0.0 }
    fileprivate struct Loot { var picture: CGImage?, box: CGRect, round: CGFloat, angle: CGFloat }
    /// The empty place, how long the note has been there, how long the rabbit has been home, and how long it has faded.
    fileprivate struct Hole { var target: Target, note: Double? = nil, left: Double? = nil, fading: Double? = nil }
    fileprivate struct Words { var text = "", quiet = false, on = false, amount = 0.0 }

    fileprivate var r = Pose(), rope = Pose()  // The middle of the rope swings a little behind.
    fileprivate var icon = CGPoint.zero, bar: CGFloat = 0
    fileprivate var night = 0.0, calm = false
    fileprivate var lights: [Light] = [], loot: Loot?, hole: Hole?
    fileprivate var bubble = Words(), hint = Words()
    private var time = 0.0, start = Pose(), beat = 0, patience = 0.0
    private var taken: Target?, picture: CGImage?

    /// Clear of the menu bar it came out of. On another screen it can be higher up than that.
    fileprivate var clear: Bool {
        act != .home && (r.y > bar + 3 || stages.first { $0.area.contains(icon) }?.area.contains(CGPoint(x: r.x, y: r.y)) == false)
    }

    private var home: CGPoint {
        CGPoint(x: icon.x + (Heist.knot.x - Heist.middle.x) * Heist.size * Heist.small,
                y: icon.y + (Heist.knot.y - Heist.middle.y) * Heist.size * Heist.small)
    }

    // MARK: What happens

    /// The rabbit comes loose. icon is the middle of the one in the menu bar, and bar is where that menu bar ends.
    func begin(icon: CGPoint, bar: CGFloat, pointer: CGPoint, calm: Bool = Motion.reduced) {
        (self.icon, self.bar, self.pointer, self.calm) = (icon, bar, pointer, calm)
        r = Pose(x: home.x, y: home.y, s: Heist.small)
        rope = Pose(x: icon.x, y: bar)
        (lights, loot, hole, taken, picture, bubble, hint) = ([], nil, nil, nil, nil, Words(), Words())
        go(.out)
        done = false
    }

    /// The middle of the icon in the menu bar is known better now.
    func tie(to icon: CGPoint) { self.icon = icon }

    /// Turns the light on for this, and off for anything else.
    func light(_ target: Target?) {
        for n in lights.indices where lights[n].target.key != target?.key { lights[n].on = false }
        guard let target else { return }
        if let n = lights.firstIndex(where: { $0.target.key == target.key }) { (lights[n].target, lights[n].on) = (target, true) }
        else { lights.append(Light(target: target)) }
    }
    var lit: Target? { lights.first { $0.on }?.target }

    /// What the bubble next to the rabbit says. quiet when there's nothing to do here.
    func say(_ text: String?, quiet: Bool = false) {
        bubble.on = text != nil
        if let text { (bubble.text, bubble.quiet) = (text, quiet) }
    }

    /// Back up without anything, as when it's let go in the menu bar.
    func up() { say(nil); light(nil); go(.up) }
    /// It was let go, and what it is over isn't known yet.
    func wait() { go(.waiting) }
    /// There was nothing there.
    func comeBackEmpty() { say(nil); light(nil); go(.empty) }
    /// Takes it. The picture may come a moment later, and that is how long it is waited for.
    func steal(_ target: Target, picture: CGImage?, patience: Double = 0.35) {
        say(nil)
        light(target)
        (taken, self.picture, self.patience, beat) = (target, picture, patience, 0)
        go(.stealing)
    }
    func give(_ picture: CGImage) {
        self.picture = picture
        if loot?.picture == nil { loot?.picture = picture }
    }
    /// The page has moved on under the empty place.
    func forget() { if hole != nil, hole?.fading == nil { hole?.fading = 0 } }

    /// A few words under the icon, whether the rabbit is out or not.
    func tip(_ text: String?, icon: CGPoint? = nil, bar: CGFloat? = nil) {
        hint.on = text != nil
        guard let text else { return }
        (hint.text, tipped, still) = (text, Stage.low(text), false)
        if act == .home { (self.icon, self.bar) = (icon ?? self.icon, bar ?? self.bar) }
        done = false
    }

    /// How far below the menu bar they go.
    private(set) var tipped: CGFloat = 0

    private func go(_ next: Act) { (act, time, start) = (next, 0, r) }

    // MARK: The clock

    func step(_ seconds: Double) {
        let seconds = min(seconds, 0.05), before = r.x
        guard seconds > 0, !done else { return }
        play(seconds)
        if act != .out { r.vx = (r.x - before) / CGFloat(seconds) }
        let parts = max(1, Int((seconds * 240).rounded(.up)))
        for _ in 0..<parts { swing(CGFloat(seconds) / CGFloat(parts)) }

        func fade(_ amount: inout Double, _ on: Bool, _ long: Double) { amount = min(1, max(0, amount + (on ? 1 : -1) * seconds / long)) }
        fade(&night, act != .home, 0.22)
        for n in lights.indices { fade(&lights[n].amount, lights[n].on, 0.16) }
        lights.removeAll { !$0.on && $0.amount == 0 }
        fade(&bubble.amount, bubble.on && act != .home, 0.12)
        fade(&hint.amount, hint.on, 0.14)
        if var now = hole {
            now.note = now.note.map { $0 + seconds }
            now.left = now.left.map { $0 + seconds }
            if now.fading == nil, now.left ?? 0 > 1.15 { now.fading = 0 }
            now.fading = now.fading.map { $0 + seconds }
            hole = now.fading ?? 0 > 0.35 ? nil : now
        }
        let empty = act == .home && night == 0 && lights.isEmpty && hole == nil
        done = empty && hint.amount == 0 && !hint.on
        still = empty && hint.amount == 1 && hint.on
    }

    private func play(_ seconds: Double) {
        time += seconds
        switch act {
        case .home, .out: break
        case .waiting: if !calm { r.av += CGFloat(sin(time * 7) * 26 * seconds) }  // Looks around.
        case .up: rise(time / 0.24, easeOut)
        case .empty:
            let shake = calm ? 0 : 0.42
            if time < shake {
                let k = CGFloat(time / shake)
                (r.a, r.av) = (15 * sin(k * .pi * 6) * (1 - k), 0)
                start = r
            } else { rise((time - shake) / 0.48, inOut) }
        case .stealing: steal(seconds)
        }
    }

    /// Up the rope and into the menu bar.
    private func rise(_ share: Double, _ curve: (CGFloat) -> CGFloat) {
        guard share < 1, !calm else { return land() }
        let k = CGFloat(share), e = curve(k), home = home
        (r.x, r.y, r.s) = (mix(start.x, home.x, inOut(k)), mix(start.y, home.y, e), mix(start.s, Heist.small, e))
        (r.sx, r.sy) = (1 - 0.08 * sin(.pi * k), 1 + 0.16 * sin(.pi * k))
    }

    private func land() {
        let full = act == .stealing
        if !calm { (r.x, r.y, r.s, r.sx, r.sy, r.a, r.av) = (home.x, home.y, Heist.small, 1, 1, 0, 0) }
        hole?.left = 0
        loot = nil
        light(nil)
        go(.home)
        landed(full)
    }

    /// It pops, flies into the rabbit's hands, and off they go. Without a picture of it, it's a blank card.
    private func steal(_ seconds: Double) {
        guard let taken else { return land() }
        if picture == nil, loot == nil, patience > 0 {  // The browser is a moment away with it.
            patience -= seconds
            time = 0
            return
        }
        if calm { return time < 0.15 ? () : land() }
        let beats = [0.09, 0.33, 0.11, 0.13, 0.36], from = taken.box, large: CGFloat = 1.045
        if beat < 4, time >= beats[beat] { (time, start) = (time - beats[beat], r); beat += 1 }
        let k = CGFloat(min(1, time / beats[beat]))
        switch beat {  // The rabbit first, and then what it holds.
        case 2: (r.sx, r.sy) = (1 + 0.1 * sin(.pi * k), 1 - 0.13 * sin(.pi * k))
        case 3: (r.sx, r.sy, r.y) = (1, 1, start.y + 13 * easeOut(k))
        case 4:
            if hole?.note == nil, time > 0.09 { hole?.note = 0 }
            rise(time / beats[4]) { $0 * $0 * $0 }
            if act != .stealing { return }
        default: break
        }
        let hands = hands, size = carried(from.size)
        var now = loot ?? Loot(picture: picture, box: from, round: taken.round, angle: 0)
        var (width, height, x, y) = (size.width, size.height, hands.x, hands.y)
        now.angle = r.a - 8
        if beat == 0 {
            let more = 1 + (large - 1) * easeOut(k)
            (width, height, x, y, now.angle) = (from.width * more, from.height * more, from.midX, from.midY, -1.2 * easeOut(k))
        } else if beat == 1 {
            if hole == nil { hole = Hole(target: taken) }
            let e = inOut(k)
            (width, height) = (mix(from.width * large, size.width, e), mix(from.height * large, size.height, e))
            (x, y) = (mix(from.midX, hands.x, e), mix(from.midY, hands.y, e) - 26 * sin(.pi * k))
            (now.round, now.angle) = (mix(taken.round, 3, e), mix(-1.2, r.a - 8, e))
        }
        now.box = CGRect(x: x - width / 2, y: y - height / 2, width: width, height: height)
        loot = now
    }

    /// In the logo the rabbit holds a sheet. What it takes ends up in the same place.
    private var hands: CGPoint {
        let v = r.a * .pi / 180, x = 11.5 * r.s * r.sx, y = 31 * r.s * r.sy
        return CGPoint(x: r.x + x * cos(v) - y * sin(v), y: r.y + x * sin(v) + y * cos(v))
    }

    /// Never thinner than a picture in a frame, whatever it was on the page.
    private func carried(_ size: CGSize) -> CGSize {
        let shape = min(1.78, max(0.7, size.width / max(size.height, 1))), width = min(35, 40 * shape) * r.s
        return CGSize(width: width, height: width / shape)
    }

    private func swing(_ h: CGFloat) {
        if act == .out {
            r.vx += ((pointer.x - 1.8 - r.x) * 1100 - r.vx * 60) * h
            r.vy += ((pointer.y - 3.3 - r.y) * 1100 - r.vy * 60) * h
            r.x += r.vx * h
            r.y += r.vy * h
            r.s += (1 - r.s) * (1 - exp(-h * 13))
        }
        let lean = calm || act == .home ? 0 : min(34, max(-34, r.vx * 0.05))
        r.av += ((lean - r.a) * 120 - r.av * 7.5) * h
        r.a += r.av * h
        let loose = act == .out || act == .waiting, long = hypot(r.x - icon.x, r.y - bar)
        let x = (icon.x + r.x) / 2 - (loose ? min(40, max(-40, r.vx * 0.05)) : 0), y = (bar + r.y) / 2 + (loose ? max(0, 26 - long * 0.09) : 0)
        let pull: CGFloat = loose ? 210 : 1600, brake: CGFloat = loose ? 13 : 72
        rope.vx += ((x - rope.x) * pull - rope.vx * brake) * h
        rope.vy += ((y - rope.y) * pull - rope.vy * brake) * h
        rope.x += rope.vx * h
        rope.y += rope.vy * h
    }

    private func mix(_ a: CGFloat, _ b: CGFloat, _ k: CGFloat) -> CGFloat { a + (b - a) * k }
    private func inOut(_ k: CGFloat) -> CGFloat { k < 0.5 ? 4 * k * k * k : 1 - pow(-2 * k + 2, 3) / 2 }
    private func easeOut(_ k: CGFloat) -> CGFloat { 1 - pow(1 - k, 3) }

    /// Draws it as it is now.
    func draw() {
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        for stage in stages { stage.show(self) }
        CATransaction.commit()
    }
}

// MARK: The stage

extension NSScreen {
    private static var top: CGFloat { screens.first?.frame.maxY ?? 0 }
    static func place(_ point: NSPoint) -> CGPoint { CGPoint(x: point.x, y: top - point.y) }
    static func place(_ rect: NSRect) -> CGRect { CGRect(x: rect.minX, y: top - rect.maxY, width: rect.width, height: rect.height) }
    /// Where its menu bar ends. In full screen that comes and goes, and doesn't count. macOS can be set to have only one.
    var bar: CGFloat {
        let own = NSScreen.screensHaveSeparateSpaces || self == NSScreen.screens.first
        return NSScreen.place(frame).minY + (own ? max(24, frame.maxY - visibleFrame.maxY) : 0)
    }
}

/// One screen's part of the picture: a window that lets every click and drag through.
final class Stage {
    /// The screen, and where its menu bar ends.
    let area: CGRect, bar: CGFloat
    let root = CALayer()
    private(set) var panel: NSPanel?
    private let scale: CGFloat
    /// What is hidden behind the menu bar, and what goes in front of it.
    private let under = CALayer(), over = CALayer()
    private let night = CALayer(), sheet = CAShapeLayer(), hole = CAShapeLayer(), note = CALayer()
    private let dark = CAShapeLayer(), stitches = CAShapeLayer(), rabbit = CALayer(), loot = CALayer(), bubble = CALayer(), hint = CALayer()
    private var lamps: [Lamp] = []
    private var holes: [CGRect] = [], drawn: [String: (picture: CGImage, size: CGSize)] = [:]

    /// The light on one thing: the piece of night that goes away, and the ring around it.
    private struct Lamp { let patch = CAShapeLayer(), halo = CAShapeLayer(), ring = CAShapeLayer() }

    private static func colour(_ r: Int, _ g: Int, _ b: Int, _ a: CGFloat = 1) -> CGColor {
        CGColor(srgbRed: CGFloat(r) / 255, green: CGFloat(g) / 255, blue: CGFloat(b) / 255, alpha: a)
    }
    private static let black = colour(17, 17, 17), blue = colour(10, 132, 255), nightfall = colour(6, 7, 12, 0.66)

    init(area: CGRect, bar: CGFloat, scale: CGFloat, rabbit picture: CGImage?) {
        (self.area, self.bar, self.scale) = (area, bar, scale)
        root.isGeometryFlipped = true
        root.frame = CGRect(origin: .zero, size: area.size)
        for layer in [under, over] { layer.masksToBounds = true; root.addSublayer(layer) }
        // Inside them, places are the screen's own.
        under.frame = CGRect(x: 0, y: bar - area.minY, width: area.width, height: area.maxY - bar)
        under.bounds = CGRect(x: area.minX, y: bar, width: area.width, height: area.maxY - bar)
        over.frame = CGRect(origin: .zero, size: area.size)
        over.bounds = area
        night.frame = under.bounds
        night.bounds = under.bounds
        sheet.fillColor = Stage.nightfall
        night.addSublayer(sheet)
        for _ in 0..<4 {
            let lamp = Lamp()
            lamp.patch.fillColor = Stage.nightfall
            for (layer, colour, width) in [(lamp.halo, Stage.blue.copy(alpha: 0.35)!, 4.5), (lamp.ring, Stage.blue, 2.5)] {
                layer.fillColor = nil
                layer.strokeColor = colour
                layer.lineWidth = width
            }
            night.addSublayer(lamp.patch)
            lamps.append(lamp)
        }
        under.addSublayer(night)
        for lamp in lamps { under.addSublayer(lamp.halo); under.addSublayer(lamp.ring) }
        hole.lineWidth = 2
        hole.lineDashPattern = [7, 5]
        under.addSublayer(hole)
        under.addSublayer(note)
        for (layer, colour, width, dash) in [(dark, Stage.black, 5.5, nil), (stitches, CGColor(gray: 1, alpha: 1), 2.6, [6, 2.4] as [NSNumber]?)] {
            layer.fillColor = nil
            layer.strokeColor = colour
            layer.lineWidth = width
            layer.lineDashPattern = dash
            layer.lineCap = dash == nil ? .round : .butt
            under.addSublayer(layer)
        }
        rabbit.contents = picture
        rabbit.contentsGravity = .resizeAspect
        rabbit.minificationFilter = .trilinear
        rabbit.anchorPoint = Heist.knot
        rabbit.bounds = CGRect(x: 0, y: 0, width: Heist.size, height: Heist.size)
        loot.contentsGravity = .resizeAspectFill
        loot.masksToBounds = true
        loot.borderColor = Stage.black
        loot.backgroundColor = CGColor(gray: 1, alpha: 1)
        loot.minificationFilter = .trilinear
        for layer in [rabbit, loot, bubble, hint] { layer.isHidden = true; over.addSublayer(layer) }
        func crisp(_ layer: CALayer) { layer.contentsScale = scale; layer.sublayers?.forEach(crisp) }
        crisp(root)
    }

    convenience init(screen: NSScreen, rabbit: CGImage?) {
        self.init(area: NSScreen.place(screen.frame), bar: screen.bar, scale: screen.backingScaleFactor, rabbit: rabbit)
        let panel = NSPanel(contentRect: screen.frame, styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
        panel.setFrame(screen.frame, display: false)
        panel.level = .popUpMenu
        panel.isOpaque = false
        panel.backgroundColor = .clear
        panel.hasShadow = false
        panel.ignoresMouseEvents = true
        panel.isReleasedWhenClosed = false
        panel.hidesOnDeactivate = false
        panel.animationBehavior = .none
        panel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary, .ignoresCycle]
        panel.setAccessibilityElement(false)
        let view = NSView(frame: NSRect(origin: .zero, size: screen.frame.size))
        view.wantsLayer = true
        // Inside the view's own layer. AppKit decides which way is up in that one.
        view.layer?.addSublayer(root)
        panel.contentView = view
        self.panel = panel
        // The first words take a moment, since the font has to be found. Better now than when the rabbit is on its way.
        _ = draw("Drop me on a picture or video", as: "bubble") { Stage.bubble("Drop me on a picture or video", quiet: false) }
    }

    fileprivate func show(_ now: Heist) {
        let night = CGFloat(now.night), r = now.r
        self.night.opacity = Float(1 - pow(1 - night, 2))
        showLights(now)

        // The rope comes out from behind the menu bar.
        let out = now.clear
        for layer in [dark, stitches] {
            layer.isHidden = !out && !(now.calm && night > 0)
            guard !layer.isHidden else { continue }
            let path = CGMutablePath()
            path.move(to: CGPoint(x: now.icon.x, y: now.bar - 4))
            path.addQuadCurve(to: CGPoint(x: r.x, y: r.y), control: CGPoint(x: now.rope.x, y: now.rope.y))
            layer.path = path
            layer.opacity = now.act == .home ? Float(night) : 1
        }
        rabbit.isHidden = now.act == .home && !(now.calm && night > 0)
        if !rabbit.isHidden {
            rabbit.position = CGPoint(x: r.x, y: r.y)
            rabbit.opacity = now.act == .home ? Float(night) : 1
            rabbit.setAffineTransform(CGAffineTransform(rotationAngle: r.a * .pi / 180).scaledBy(x: r.s * r.sx, y: r.s * r.sy))
        }
        loot.isHidden = now.loot == nil
        if let it = now.loot, let taken = now.hole?.target ?? now.lit {
            let picture = it.picture ?? card(taken.symbol)
            if loot.contents as AnyObject? !== picture { loot.contents = picture }
            loot.bounds = CGRect(origin: .zero, size: it.box.size).insetBy(dx: -2.2, dy: -2.2)
            loot.position = CGPoint(x: it.box.midX, y: it.box.midY)
            loot.borderWidth = 2.2
            loot.cornerRadius = it.round + 2.2
            loot.setAffineTransform(CGAffineTransform(rotationAngle: it.angle * .pi / 180))
        }
        showBubble(now)
        showHint(now)
    }

    private func showLights(_ now: Heist) {
        let boxes = now.lights.map(\.target.box)
        if boxes != holes || sheet.path == nil {
            holes = boxes
            let all = now.lights.reduce(CGPath(rect: under.bounds, transform: nil) as CGPath) { $0.subtracting(outline($1.target, 0)) }
            sheet.path = all
        }
        for (n, lamp) in lamps.enumerated() {
            let light = n < now.lights.count ? now.lights[n] : nil
            for layer in [lamp.patch, lamp.halo, lamp.ring] { layer.isHidden = light == nil }
            guard let light else { continue }
            let amount = Float(1 - pow(1 - light.amount, 2)), ring = now.act == .home ? 0 : now.hole == nil ? amount : 0
            lamp.patch.path = outline(light.target, 0)
            lamp.patch.opacity = 1 - amount
            lamp.ring.path = outline(light.target, 1.25)
            lamp.halo.path = outline(light.target, 4.75)
            lamp.ring.opacity = ring
            lamp.halo.opacity = ring
        }
        let place = now.hole
        hole.isHidden = place == nil
        note.isHidden = place?.note == nil
        guard let place else { return }
        let here = 1 - (place.fading ?? 0) / 0.35, behind = Stage.worn(place.target.behind ?? CGColor(gray: 1, alpha: 1))
        hole.path = outline(place.target, 0)
        hole.fillColor = behind
        hole.strokeColor = Stage.isDark(behind) ? CGColor(gray: 1, alpha: 0.4) : CGColor(gray: 0, alpha: 0.3)
        hole.opacity = Float(max(0, here))
        guard let age = place.note else { return }
        let box = place.target.box, words = draw(place.target.note, as: "note") { Stage.note(place.target.note) }
        let fits = min(1, box.width * 0.86 / words.size.width, box.height * 0.8 / words.size.height)
        note.contents = words.picture
        note.bounds = CGRect(origin: .zero, size: words.size)
        note.position = CGPoint(x: box.midX, y: box.midY)
        note.opacity = fits < 0.4 ? 0 : Float(max(0, here))
        let pop = max(0.001, Stage.pop(min(1, age / 0.26))) * fits
        note.setAffineTransform(CGAffineTransform(rotationAngle: -5 * .pi / 180).scaledBy(x: pop, y: pop))
    }

    private func showBubble(_ now: Heist) {
        // On the pointer's screen only, also when the rabbit is close to another one.
        bubble.isHidden = now.bubble.amount == 0 || !area.contains(now.pointer)
        guard !bubble.isHidden else { return }
        let words = draw(now.bubble.text, as: now.bubble.quiet ? "quiet" : "bubble") { Stage.bubble(now.bubble.text, quiet: now.bubble.quiet) }
        let right = now.r.x + 48, left = right + words.size.width > area.maxX - 8
        bubble.contents = words.picture
        bubble.frame = CGRect(origin: CGPoint(x: left ? now.r.x - 48 - words.size.width : right,
                                              y: min(area.maxY - 40, max(bar + 6, now.r.y - 4.7))), size: words.size)
        bubble.opacity = Float(now.bubble.amount)
    }

    private func showHint(_ now: Heist) {
        hint.isHidden = now.hint.amount == 0 || !area.contains(now.icon)
        guard !hint.isHidden else { return }
        let words = draw(now.hint.text, as: "hint") { Stage.bubble(now.hint.text, quiet: false, arrow: true) }
        let e = 1 - pow(1 - now.hint.amount, 3)
        let x = min(area.maxX - words.size.width - 6, max(area.minX + 6, now.icon.x - words.size.width / 2))
        hint.contents = words.picture
        hint.frame = CGRect(origin: CGPoint(x: x, y: now.bar + 3 - 6 * (1 - e)), size: words.size)
        hint.opacity = Float(now.hint.amount)
    }

    private func outline(_ target: Heist.Target, _ more: CGFloat) -> CGPath {
        let box = target.box.insetBy(dx: -more, dy: -more), round = min(target.round + more, box.width / 2, box.height / 2)
        guard box.width > 0, box.height > 0 else { return CGPath(rect: .zero, transform: nil) }
        return CGPath(roundedRect: box, cornerWidth: max(0, round), cornerHeight: max(0, round), transform: nil)
    }

    private static func pop(_ k: Double) -> CGFloat { CGFloat(1 + 2.7 * pow(k - 1, 3) + 1.7 * pow(k - 1, 2)) }
    private static func parts(_ colour: CGColor) -> [CGFloat] {
        let space = CGColorSpace(name: CGColorSpace.sRGB)!
        guard let c = colour.converted(to: space, intent: .defaultIntent, options: nil)?.components, c.count > 2 else { return [1, 1, 1] }
        return Array(c.prefix(3))
    }
    private static func isDark(_ colour: CGColor) -> Bool {
        let c = parts(colour)
        return 0.3 * c[0] + 0.59 * c[1] + 0.11 * c[2] < 0.45
    }
    /// Where a picture has hung, the wall has another shade.
    private static func worn(_ wall: CGColor) -> CGColor {
        let other: CGFloat = isDark(wall) ? 1 : 0, c = parts(wall).map { $0 * 0.914 + other * 0.086 }
        return CGColor(srgbRed: c[0], green: c[1], blue: c[2], alpha: 1)
    }

    // MARK: Words and cards

    private func draw(_ text: String, as kind: String, _ make: () -> (NSSize, () -> Void)) -> (picture: CGImage, size: CGSize) {
        if let old = drawn[kind + text] { return old }
        // There's no end to the messages, and a rabbit on its way says a handful.
        if drawn.count >= 20 { drawn = [:] }
        let (size, content) = make(), picture = Stage.picture(size, scale, content)
        drawn[kind + text] = (picture, size)
        return (picture, size)
    }

    private func card(_ symbol: String) -> CGImage {
        draw(symbol, as: "card") {
            let size = NSSize(width: 240, height: 160)
            return (size, {
                NSColor.white.setFill()
                NSRect(origin: .zero, size: size).fill()
                let look = NSImage.SymbolConfiguration(pointSize: 74, weight: .semibold).applying(.init(paletteColors: [.black]))
                guard let icon = NSImage(systemSymbolName: symbol, accessibilityDescription: nil)?.withSymbolConfiguration(look) else { return }
                icon.draw(in: NSRect(x: (size.width - icon.size.width) / 2, y: (size.height - icon.size.height) / 2, width: icon.size.width, height: icon.size.height))
            })
        }.picture
    }

    private static func picture(_ size: NSSize, _ scale: CGFloat, _ content: () -> Void) -> CGImage {
        let side = { (points: CGFloat) in Int(min(16000, max(1, (points * scale).rounded(.up)))) }
        let context = CGContext(data: nil, width: side(size.width), height: side(size.height),
                                bitsPerComponent: 8, bytesPerRow: 0, space: CGColorSpace(name: CGColorSpace.sRGB)!,
                                bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
        context.scaleBy(x: scale, y: scale)
        NSGraphicsContext.saveGraphicsState()
        NSGraphicsContext.current = NSGraphicsContext(cgContext: context, flipped: false)
        content()
        NSGraphicsContext.restoreGraphicsState()
        return context.makeImage()!
    }

    /// How far below the menu bar the words under the icon go. See showHint.
    fileprivate static func low(_ text: String) -> CGFloat { 3 + bubble(text, quiet: false, arrow: true).0.height }

    private static func bubble(_ text: String, quiet: Bool, arrow: Bool = false) -> (NSSize, () -> Void) {
        let middle = NSMutableParagraphStyle()
        middle.alignment = .center
        let words = NSAttributedString(string: text, attributes: [.font: NSFont.systemFont(ofSize: arrow ? 12.5 : 13, weight: .semibold),
                                                                  .foregroundColor: quiet ? NSColor(srgbRed: 0.835, green: 0.835, blue: 0.847, alpha: 1) : .white,
                                                                  .paragraphStyle: middle])
        // Why something failed can be a few sentences. The rest are short, and stay on one line.
        let box = words.boundingRect(with: NSSize(width: 360, height: 1000), options: .usesLineFragmentOrigin).size
        let peak: CGFloat = arrow ? 5 : 0, rim: CGFloat = 1.5
        let size = NSSize(width: ceil(box.width) + 22 + rim * 2, height: ceil(box.height) + 12 + rim * 2 + peak)
        return (size, {
            let plate = NSRect(x: rim, y: rim, width: size.width - rim * 2, height: size.height - rim * 2 - peak)
            let shape = NSBezierPath(roundedRect: plate, xRadius: 9, yRadius: 9)
            if arrow {
                shape.move(to: NSPoint(x: size.width / 2 - 6, y: plate.maxY - 0.5))
                shape.line(to: NSPoint(x: size.width / 2, y: plate.maxY + peak))
                shape.line(to: NSPoint(x: size.width / 2 + 6, y: plate.maxY - 0.5))
            }
            NSColor.white.withAlphaComponent(0.55).setStroke()
            shape.lineWidth = rim * 2
            shape.stroke()
            (quiet ? NSColor(srgbRed: 0.227, green: 0.227, blue: 0.235, alpha: 1) : NSColor(white: 0.067, alpha: 1)).setFill()
            shape.fill()
            words.draw(with: NSRect(x: rim + 11, y: rim + 6, width: ceil(box.width), height: ceil(box.height)), options: .usesLineFragmentOrigin)
        })
    }

    private static func note(_ text: String) -> (NSSize, () -> Void) {
        let words = NSAttributedString(string: text, attributes: [.font: Look.rounded(19, .heavy), .foregroundColor: NSColor(white: 0.067, alpha: 1)])
        let box = words.size(), size = NSSize(width: ceil(box.width) + 36, height: ceil(box.height) + 20)
        return (size, {
            let shape = NSBezierPath(roundedRect: NSRect(origin: .zero, size: size).insetBy(dx: 1.5, dy: 1.5), xRadius: 4, yRadius: 4)
            shape.lineWidth = 3
            NSColor.white.setFill()
            shape.fill()
            NSColor(white: 0.067, alpha: 1).setStroke()
            shape.stroke()
            words.draw(at: NSPoint(x: 18, y: 10))
        })
    }
}
