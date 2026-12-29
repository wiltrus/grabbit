import AppKit

/// What was just grabbed hangs in a sack under the rabbit for a few seconds, to be dragged straight into another program.
/// Several grabs fill the same sack. The files stay where they were saved.
final class Sack {
    /// Where the rabbit is in the menu bar, in screen coordinates. nil when it isn't on any screen.
    private let icon: () -> NSRect?
    init(under icon: @escaping () -> NSRect?) { self.icon = icon }

    /// Whether it can be seen.
    private(set) var isOut = false

    /// Something was grabbed, one file or all of a post, a page or a video.
    func add(_ files: [URL]) {}

    /// Away at once: the rabbit is being pulled down, or its menu opens.
    func putAway() {}
}
