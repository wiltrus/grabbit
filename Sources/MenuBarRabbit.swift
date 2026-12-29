import AppKit

/// The rabbit in the menu bar. What Grabbit is doing shows on a small badge in the icon's own
/// corner, so the icon never changes width and nothing next to it moves. When something is saved,
/// the rabbit ducks and pops up with a check mark. A timer runs only then and while the wheel turns.
/// It can also be pulled out, see Pull.swift. Then only a shadow of it is left here until it's back.
final class MenuBarRabbit {
    enum Mark: Equatable {
        case none
        /// Working. The share that is done, from 0 to 1, when known.
        case busy(Double?)
        case saved
        case failed
        /// Something else happened, like → for a new folder.
        case note(String)
    }

    /// How the rabbit itself stands: moved to the right and up, turned to the left, its size and how clear it is.
    struct Pose: Equatable {
        var x: CGFloat = 0, y: CGFloat = 0, angle: CGFloat = 0, size: CGFloat = 1, clear: CGFloat = 1
        static let shadow = Pose(clear: 0.16), peeking = Pose(y: -4, angle: 7)
    }

    static let size = NSSize(width: 23, height: 22)
    static let duration: TimeInterval = 0.28

    private weak var button: NSStatusBarButton?
    private let rabbit: NSImage
    private(set) var mark = Mark.none
    private var timer: Timer?
    /// How far the movement for the mark has come.
    private var progress = 1.0
    private var pose = Pose(), moving: Timer?
    /// It has been pulled out. Marks wait until it's back.
    private(set) var away = false
    /// One that came meanwhile, until it stands still.
    private var kept: Mark?
    /// How much of the wheel is filled. It starts on its own, before the first percentage is known,
    /// and never goes back during a download.
    private(set) var wheel = 0.0

    init(button: NSStatusBarButton?, rabbit: NSImage) {
        self.button = button
        self.rabbit = rabbit
        button?.imagePosition = .imageOnly
        draw()
    }

    func show(_ mark: Mark) {
        kept = nil
        guard mark != self.mark else { return }
        self.mark = mark
        // The next download starts from nothing, also when this one was done while the rabbit was away.
        if case .busy = mark {} else { wheel = 0 }
        guard !away else { return }
        progress = 1
        timer?.invalidate()
        timer = nil
        if case .busy(let share) = mark { turn(to: share); return }
        guard mark == .saved || mark == .failed, !Motion.reduced else { draw(); return }
        let start = CACurrentMediaTime()
        let timer = Timer(timeInterval: 1 / 60, repeats: true) { [weak self] timer in
            let progress = (CACurrentMediaTime() - start) / MenuBarRabbit.duration
            if progress >= 1 { timer.invalidate() }
            self?.progress = min(progress, 1)
            self?.draw()
        }
        // Also while the menu is open.
        RunLoop.main.add(timer, forMode: .common)
        self.timer = timer
        progress = 0
        draw()
    }

    // MARK: Out and home

    /// Looks down at the pointer, as if it could be pulled.
    func peek(_ on: Bool) {
        guard !away, !Motion.reduced || !on else { return }
        let from = pose, to = on ? Pose.peeking : Pose()
        guard from != to else { return }
        settle()
        move(0.18) { k in
            let e = 1 - pow(1 - k, 3)
            return Pose(x: from.x + (to.x - from.x) * e, y: from.y + (to.y - from.y) * e, angle: from.angle + (to.angle - from.angle) * e,
                        size: from.size + (to.size - from.size) * e)
        }
    }

    func leave() {
        away = true
        mark = kept ?? mark
        kept = nil
        for timer in [timer, moving] { timer?.invalidate() }
        (progress, pose) = (1, .shadow)
        draw()
    }

    /// hop: with something in its hands. The mark that came while it was away shows once it stands still.
    func comeHome(hop: Bool) {
        guard away else { return }
        away = false
        let mark = mark
        if case .busy = mark {} else { (kept, self.mark) = (mark, .none) }
        // The wheel stood still while it was away.
        if case .busy(let share) = mark { turn(to: share) }
        guard hop, !Motion.reduced else {
            pose = Pose()
            draw()
            return settle()
        }
        func pop(_ k: CGFloat) -> CGFloat { 1 + 2.7 * pow(k - 1, 3) + 1.7 * pow(k - 1, 2) }
        move(0.42, then: { [weak self] in self?.settle() }) { k in
            let up = k < 0.55, e = pop(up ? k / 0.55 : (k - 0.55) / 0.45)
            return up ? Pose(y: -12 + 16 * e, size: 0.7 + 0.42 * e) : Pose(y: 4 - 4 * e, size: 1.12 - 0.12 * e)
        }
    }

    private func settle() { if let kept { show(kept) } }

    private func move(_ seconds: Double, then done: @escaping () -> Void = {}, _ pose: @escaping (CGFloat) -> Pose) {
        moving?.invalidate()
        let start = CACurrentMediaTime()
        let timer = Timer(timeInterval: 1 / 60, repeats: true) { [weak self] timer in
            let k = min(1, (CACurrentMediaTime() - start) / seconds)
            self?.pose = pose(CGFloat(k))
            self?.draw()
            if k == 1 { timer.invalidate(); done() }
        }
        RunLoop.main.add(timer, forMode: .common)
        moving = timer
        self.pose = pose(0)
        draw()
    }

    /// Fills the wheel smoothly to the share that is done, or slowly to a quarter when it isn't known.
    private func turn(to share: Double?) {
        let target = max(share ?? 0.25, wheel), seconds = share == nil ? 5.0 : 0.25
        let start = wheel, began = CACurrentMediaTime()
        var drawn = start
        draw()
        guard target > start else { return }
        let timer = Timer(timeInterval: share == nil ? 1 / 10 : 1 / 30, repeats: true) { [weak self] timer in
            guard let self else { timer.invalidate(); return }
            let passed = CACurrentMediaTime() - began
            let done = passed > seconds * 5
            self.wheel = done ? target : start + (target - start) * (1 - exp(-passed / seconds))
            if done { timer.invalidate() }
            if done || self.wheel - drawn > 0.005 { drawn = self.wheel; self.draw() }
        }
        RunLoop.main.add(timer, forMode: .common)
        self.timer = timer
    }

    private func draw() {
        var shown = away ? .none : mark
        if case .busy = shown { shown = .busy(wheel) }
        button?.image = MenuBarRabbit.image(rabbit, shown, progress: progress, pose: pose)
    }

    /// One frame. progress runs from 0 to 1 through the movement.
    static func image(_ rabbit: NSImage, _ mark: Mark, progress: Double = 1, pose: Pose = Pose()) -> NSImage {
        let image = NSImage(size: size, flipped: false) { bounds in
            var offset = NSPoint.zero
            var badge: CGFloat = 1
            if progress < 1, mark == .saved {
                let down = 0.36
                if progress < down {
                    offset.y = -13 * CGFloat(progress / down)
                    badge = 0
                } else {
                    let t = CGFloat((progress - down) / (1 - down))
                    // Shoots a little past its place and settles.
                    let back = 1 + 2.7 * pow(t - 1, 3) + 1.7 * pow(t - 1, 2)
                    offset.y = -13 * (1 - back)
                    badge = min(max(0, back), 1)
                }
            } else if progress < 1, mark == .failed {
                offset.x = 1.8 * CGFloat(sin(progress * 3 * 2 * .pi) * (1 - progress))
            }
            let width = 20 * rabbit.size.width / max(rabbit.size.height, 1)
            NSBezierPath(rect: bounds).addClip()
            NSGraphicsContext.saveGraphicsState()
            let stand = NSAffineTransform()
            stand.translateX(by: bounds.midX + offset.x + pose.x, yBy: 11 + offset.y + pose.y)
            stand.rotate(byDegrees: pose.angle)
            stand.scale(by: pose.size)
            stand.concat()
            rabbit.draw(in: NSRect(x: -width / 2, y: -10, width: width, height: 20), from: .zero, operation: .sourceOver, fraction: pose.clear)
            NSGraphicsContext.restoreGraphicsState()
            if badge > 0 { draw(mark, scale: badge) }
            return true
        }
        image.isTemplate = false
        return image
    }

    private static func draw(_ mark: Mark, scale: CGFloat) {
        guard mark != .none, let context = NSGraphicsContext.current?.cgContext else { return }
        let radius: CGFloat = 5.5
        let centre = NSPoint(x: size.width - radius - 0.5, y: radius + 0.5)
        context.saveGState()
        defer { context.restoreGState() }
        context.translateBy(x: centre.x, y: centre.y)
        context.scaleBy(x: scale, y: scale)
        func disc(_ radius: CGFloat) -> NSBezierPath {
            NSBezierPath(ovalIn: NSRect(x: -radius, y: -radius, width: radius * 2, height: radius * 2))
        }
        // A white rim, as the rabbit has inside its outline, keeps the badge clear on any menu bar.
        NSColor.white.setFill()
        disc(radius + 0.4).fill()
        (mark == .saved ? Look.caught : mark == .failed ? Look.failed : .black).setFill()
        disc(radius - 0.6).fill()
        NSColor.white.setStroke()
        NSColor.white.setFill()
        switch mark {
        case .none: break
        case .saved:
            let tick = NSBezierPath.tick(in: NSRect(x: -2.4, y: -2.1, width: 4.8, height: 4.2))
            tick.lineWidth = 1.5
            tick.stroke()
        case .failed:
            NSBezierPath(roundedRect: NSRect(x: -0.75, y: -0.6, width: 1.5, height: 3.6), xRadius: 0.75, yRadius: 0.75).fill()
            NSBezierPath(ovalIn: NSRect(x: -0.8, y: -3, width: 1.6, height: 1.6)).fill()
        case .busy(let share):
            let share = share ?? 0
            NSColor.white.withAlphaComponent(0.3).setFill()
            disc(3.3).fill()
            NSColor.white.setFill()
            let pie = NSBezierPath()
            pie.move(to: .zero)
            pie.appendArc(withCenter: .zero, radius: 3.3, startAngle: 90,
                          endAngle: 90 - 360 * CGFloat(min(max(share, 0.04), 0.9999)), clockwise: true)
            pie.fill()
        case .note(let symbol):
            let text = NSAttributedString(string: symbol, attributes: [
                .font: NSFont.systemFont(ofSize: 8, weight: .bold), .foregroundColor: NSColor.white])
            let box = text.size()
            text.draw(at: NSPoint(x: -box.width / 2, y: -box.height / 2 + 0.2))
        }
    }
}
