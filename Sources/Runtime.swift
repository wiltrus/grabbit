import Foundation

/// Where Grabbit's own Python lives. The app from the DMG carries one for each processor type
/// (Contents/Resources/python/arm64 and …/x86_64), so nothing else needs installing. A build from
/// source without it uses the Python from Apple's command-line tools.
enum Runtime {
    static let bundled = Bundle.main.object(forInfoDictionaryKey: "GrabbitBundledTools") as? Bool == true
    /// Nothing is found where it was when someone has moved Grabbit while it's open. All of it is there the next time.
    static var reinstall: String {
        FileManager.default.fileExists(atPath: Bundle.main.bundlePath)
            ? "Part of Grabbit is missing or damaged. Download Grabbit again and replace the app."
            : "Grabbit was moved while it was open. Quit it, then open it again."
    }
    /// When save.py ended without an answer. That can happen once, for no reason to do with the app.
    static var stopped: String {
        if !bundled { return "Grabbit couldn't run. Try reopening it." }
        if bundledPython == nil { return reinstall }
        return "The download stopped before it was done. Try again. If it keeps happening, download Grabbit again and replace the app."
    }

    /// Whether the download tools are due for their weekly update. A date in the future is from a clock that was wrong.
    static func isStale(_ last: Date?, now: Date = Date()) -> Bool {
        guard let last else { return true }
        let age = now.timeIntervalSince(last)
        return age > 7 * 24 * 3600 || age < 0
    }

    static var bundledPython: String? {
        #if arch(arm64)
        let arch = "arm64"
        #else
        let arch = "x86_64"
        #endif
        guard let resources = Bundle.main.resourcePath else { return nil }
        let path = resources + "/python/\(arch)/bin/python3"
        return FileManager.default.isExecutableFile(atPath: path) ? path : nil
    }

    // On a clean Mac /usr/bin/python3 is a stub that asks to install developer tools.
    static var python: String? { bundled ? bundledPython : "/usr/bin/python3" }
}
