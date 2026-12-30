import AppKit
import UniformTypeIdentifiers

/// Questions about saved files and the folders for them. A network drive that is gone can take minutes to answer, and an external
/// one that sleeps some seconds. The main queue never waits for that, or all of Grabbit would stand still.
enum Disk {
    /// For what is shown. A drive that doesn't answer most likely still has what it had.
    static func has(_ file: URL) -> Bool { ask(file) { exists(file) } ?? true }
    /// Those of the files that are there, for a drag or Quick Look. Whoever got one from a drive that doesn't answer would hang on
    /// it. From one that does they all come, however long that takes, since nobody would notice that some are missing.
    static func ready(_ files: [URL]) -> [URL] {
        var answers: [String: Bool] = [:]
        return files.filter { file in
            guard let drive = drive(of: file.path) else { return exists(file) }
            let up = answers[drive] ?? (ask(file) { exists(file) } != nil)
            answers[drive] = up
            return up && exists(file)
        }
    }
    private static func exists(_ file: URL) -> Bool { FileManager.default.fileExists(atPath: file.path) }

    /// Those of the files that are there, for what someone has asked to open.
    static func find(_ files: [URL], _ done: @escaping ([URL]) -> Void) { when(files, { files.filter(exists) }) { done($0 ?? []) } }

    /// Its own icon, or on another drive the one for its kind.
    static func icon(_ file: URL, folder: Bool = false) -> NSImage {
        guard drive(of: file.path) != nil else { return NSWorkspace.shared.icon(forFile: file.path) }
        return NSWorkspace.shared.icon(for: folder ? .folder : UTType(filenameExtension: file.pathExtension) ?? .data)
    }

    // MARK: Asking

    private static let most = 0.25
    /// What is left of it, so many files in a row don't add up. It comes back as time goes by.
    private static var patience = most, asked = 0.0
    /// The drives that owe an answer. They aren't asked about more until it has come.
    private static var silent: Set<String> = []
    private static let lock = NSLock()
    private final class Box<T> { var answer: T? }

    /// The answer, or nil when it doesn't come in time. Asks at once on the Mac's own drive, and away from the main queue.
    static func ask<T>(_ file: URL, _ question: @escaping () -> T) -> T? {
        guard Thread.isMainThread, let drive = drive(of: file.path) else { return question() }
        guard lock.withLock({ silent.insert(drive).inserted }) else { return nil }
        let box = Box<T>(), came = DispatchSemaphore(value: 0), start = CACurrentMediaTime()
        DispatchQueue.global(qos: .userInteractive).async {
            box.answer = question()
            lock.withLock { _ = silent.remove(drive) }
            came.signal()
        }
        patience = min(most, patience + start - asked)
        let inTime = came.wait(timeout: .now() + patience) == .success
        asked = CACurrentMediaTime()
        patience = max(0, patience - (asked - start))
        return inTime ? box.answer : nil
    }

    /// The same without holding anything up: a drive that was asleep gets time to wake. nil after ten seconds without an answer.
    static func when<T>(_ files: [URL], _ question: @escaping () -> T, _ done: @escaping (T?) -> Void) {
        guard files.contains(where: { drive(of: $0.path) != nil }) else { return done(question()) }
        var waits = true
        let finish = { (answer: T?) in
            if waits { waits = false; done(answer) }
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + 10) { finish(nil) }
        DispatchQueue.global(qos: .userInitiated).async {
            let answer = question()
            DispatchQueue.main.async { finish(answer) }
        }
    }

    // MARK: Which drive

    /// Where the other drives are. This is what macOS remembers, and none of them is asked. Something else in the tests.
    static var drives: () -> Set<String> = {
        let now = CACurrentMediaTime(), main = Thread.isMainThread
        // The same for a second, since a window asks about many files at once.
        if main, let known, now - known.at < 1 { return known.places }
        let none = statfs()
        var all = Array(repeating: none, count: Int(max(0, getfsstat(nil, 0, MNT_NOWAIT))) + 4)
        let count = getfsstat(&all, Int32(all.count * MemoryLayout.stride(ofValue: none)), MNT_NOWAIT)
        let places = Set(all.prefix(Int(max(0, count))).map { withUnsafeBytes(of: $0.f_mntonname) { String(decoding: $0.prefix { $0 != 0 }, as: UTF8.self) } }
            .filter { $0 != "/" && $0 != "/dev" && !$0.hasPrefix("/System/") })
        if main { known = (now, places) }
        return places
    }
    private static var known: (at: Double, places: Set<String>)?

    /// The drive a path leads to, when that isn't the Mac's own. Goes through the links on the way, and stops at the door of the
    /// drive: to look further is to ask it.
    static func drive(of path: String) -> String? {
        let drives = drives()
        guard !drives.isEmpty else { return nil }
        var left = Array(path.split(separator: "/").reversed()), at = "", links = 0
        while let part = left.popLast() {
            if part == "." { continue }
            if part == ".." { at = String(at[..<(at.lastIndex(of: "/") ?? at.startIndex)]); continue }
            let next = at + "/" + part
            if drives.contains(next) { return next }
            var text = [UInt8](repeating: 0, count: Int(PATH_MAX))
            let length = text.withUnsafeMutableBytes { readlink(next, $0.baseAddress!.assumingMemoryBound(to: CChar.self), $0.count) }
            guard length > 0, links < 32 else { at = next; continue }
            links += 1
            let target = String(decoding: text.prefix(length), as: UTF8.self)
            if target.hasPrefix("/") { at = "" }
            left += target.split(separator: "/").reversed()
        }
        return nil
    }
}
