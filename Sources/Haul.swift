import AppKit

/// Copies what was grabbed lately, all of it, for ⌘V where someone wants it. Nothing to see but a check mark.
enum Haul {
    /// waiting: when those that aren't done yet were asked for. Says how it went, and whether that was all of it.
    static func copy(_ history: History = .shared, waiting: [Date] = [], to pasteboard: NSPasteboard = .general,
                     done: @escaping (_ message: String, _ mark: MenuBarRabbit.Mark) -> Void) {
        // The first of a new haul is on its way. The one before that isn't what someone wants now.
        if waiting.contains(where: history.isAfterPause) {
            return done("Nothing to copy yet. Try again when the download is done.", .failed)
        }
        let files = history.haul, before = pasteboard.changeCount
        guard !files.isEmpty else { return done("Nothing to copy yet. Grab something first.", .failed) }
        Disk.find(files) { found in
            guard !found.isEmpty else { return done("Nothing to copy. The last files you grabbed have been moved or deleted.", .failed) }
            // Something else was copied while a slow drive made up its mind.
            guard pasteboard.changeCount == before else { return }
            pasteboard.clearContents()
            pasteboard.writeObjects(found as [NSURL])
            let gone = files.count - found.count, count = files.count == 1 ? "1 file" : "\(files.count) files"
            let but = [gone == 0 ? nil : "\(gone) \(gone == 1 ? "has" : "have") been moved or deleted.",
                       waiting.isEmpty ? nil : "\(waiting.count) more on the way."].compactMap { $0 }.joined(separator: " ")
            done("Copied " + (gone == 0 ? count : "\(found.count) of \(count)") + ". " + (but.isEmpty ? "Paste with ⌘V." : but),
                 but.isEmpty ? .note("✓") : .note("!"))
        }
    }
}
