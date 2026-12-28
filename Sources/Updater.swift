import AppKit
import CryptoKit

private final class GitHubRedirects: NSObject, URLSessionTaskDelegate {
    func urlSession(_ session: URLSession, task: URLSessionTask,
                    willPerformHTTPRedirection response: HTTPURLResponse, newRequest request: URLRequest,
                    completionHandler: @escaping (URLRequest?) -> Void) {
        let allowed = ["github.com", "objects.githubusercontent.com", "release-assets.githubusercontent.com"]
        guard let url = request.url, url.scheme == "https", allowed.contains(url.host ?? ""),
              url.user == nil, url.password == nil, (url.port ?? 443) == 443 else {
            completionHandler(nil)
            return
        }
        completionHandler(request)
    }
}

enum UpdateFiles {
    struct Failure: LocalizedError {
        let message: String
        init(_ message: String) { self.message = message }
        var errorDescription: String? { message }
    }

    struct Release: Decodable {
        let tag_name: String
        let draft, prerelease: Bool
        var version: String { tag_name.hasPrefix("v") ? String(tag_name.dropFirst()) : tag_name }
    }

    static let current = Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? "0"
    private static let session = URLSession(configuration: .ephemeral, delegate: GitHubRedirects(), delegateQueue: nil)

    private static func request(_ url: URL) -> URLRequest {
        var request = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData)
        request.setValue("Grabbit/\(current)", forHTTPHeaderField: "User-Agent")
        return request
    }

    private static func check(_ response: URLResponse) throws {
        guard (response as? HTTPURLResponse)?.statusCode == 200 else {
            throw Failure("GitHub couldn't provide the update. Try again later.")
        }
    }

    static func latest() async throws -> Release? {
        let api = URL(string: "https://api.github.com/repos/wiltrus/grabbit/releases/latest")!
        let (data, response) = try await session.data(for: request(api))
        try check(response)
        let release = try JSONDecoder().decode(Release.self, from: data)
        guard !release.draft, !release.prerelease else { return nil }
        guard release.version.range(of: #"^[0-9]+([.][0-9]+)+\z"#, options: .regularExpression) != nil else {
            throw Failure("Couldn't read the release version.")
        }
        return release.version.compare(current, options: .numeric) == .orderedDescending ? release : nil
    }

    private static let downloads = URL(string: "https://github.com/wiltrus/grabbit/releases/download/")!

    /// Fetches the file that counts this version's Macs. See Count.swift.
    static func count() async throws {
        let file = downloads.appendingPathComponent("v\(current)/Grabbit-\(current).count")
        try check(try await session.data(for: request(file)).1)
    }

    static func download(_ release: Release, into folder: URL) async throws -> URL {
        // Detect Apple silicon even when running under Rosetta.
        var arm: Int32 = 0, size = MemoryLayout<Int32>.size
        sysctlbyname("hw.optional.arm64", &arm, &size, nil, 0)
        let processor = arm == 1 ? "apple-silicon" : "intel"
        let base = downloads.appendingPathComponent(release.tag_name)
        let name = "Grabbit-\(release.version)"
        let filename = "\(name)-\(processor).dmg"
        let (data, response) = try await session.data(for: request(base.appendingPathComponent(name + ".sha256")))
        try check(response)
        let lines = String(decoding: data, as: UTF8.self).split(whereSeparator: \.isNewline)
        let hashes = lines.compactMap { line -> String? in
            let parts = line.split(whereSeparator: \.isWhitespace)
            return parts.count == 2 && parts[1] == filename ? String(parts[0]) : nil
        }
        guard hashes.count == 1 else { throw Failure("Missing update checksum.") }
        let (file, result) = try await session.download(for: request(base.appendingPathComponent(filename)))
        try check(result)
        let dmg = folder.appendingPathComponent(filename)
        try FileManager.default.moveItem(at: file, to: dmg)
        let bytes = try Data(contentsOf: dmg, options: .mappedIfSafe)
        let digest = SHA256.hash(data: bytes).map { String(format: "%02x", $0) }.joined()
        guard digest == hashes[0].lowercased() else { throw Failure("The update checksum didn't match.") }
        return dmg
    }

    private static func run(_ path: String, _ args: [String], _ errorMessage: String) throws {
        let process = Process()
        process.executableURL = URL(fileURLWithPath: path)
        process.arguments = args
        process.standardInput = FileHandle.nullDevice
        try process.run()
        process.waitUntilExit()
        guard process.terminationStatus == 0 else { throw Failure(errorMessage) }
    }

    /// The macOS a later Grabbit asks for, when this Mac hasn't got it. Swapped in, that one wouldn't open, and people would
    /// get the old one back with a message that doesn't say why.
    static func tooNew(_ info: [String: Any]?, here: OperatingSystemVersion = ProcessInfo.processInfo.operatingSystemVersion) -> String? {
        guard let needs = info?["LSMinimumSystemVersion"] as? String else { return nil }
        let parts = needs.split(separator: ".").map { Int($0) ?? 0 } + [0, 0, 0]
        return (here.majorVersion, here.minorVersion, here.patchVersion) < (parts[0], parts[1], parts[2]) ? needs : nil
    }

    static func stage(_ dmg: URL, version: String, in staging: URL) async throws {
        let mount = dmg.deletingLastPathComponent().appendingPathComponent("volume")
        let disk = "/usr/bin/hdiutil"
        try run(disk, ["attach", "-nobrowse", "-readonly", "-noautoopen", "-mountpoint", mount.path, dmg.path],
                "Couldn't open the update disk image.")
        var attached = true
        defer {
            if attached { try? run(disk, ["detach", "-force", mount.path], "Couldn't eject the disk image.") }
        }
        let source = mount.appendingPathComponent("Grabbit.app")
        guard try source.resourceValues(forKeys: [.isSymbolicLinkKey]).isSymbolicLink == false,
              let bundle = Bundle(url: source), bundle.bundleIdentifier == "no.wiltrus.grabbit",
              bundle.infoDictionary?["CFBundleShortVersionString"] as? String == version,
              version.compare(current, options: .numeric) == .orderedDescending else {
            throw Failure("The disk image doesn't contain the expected version of Grabbit.")
        }
        if let needs = tooNew(bundle.infoDictionary) { throw Failure("Grabbit \(version) needs macOS \(needs) or later.") }
        try run("/usr/bin/codesign", ["--verify", "--deep", "--strict", source.path],
                "Grabbit failed the signature check.")
        try FileManager.default.copyItem(at: source, to: staging.appendingPathComponent("Grabbit.app"))
        // The copy is whole. Something else that reads the disk, like an antivirus program, can't spoil it: then it's forced.
        if (try? run(disk, ["detach", mount.path], "Couldn't eject the disk image.")) != nil { attached = false }
    }

    /// Someone who quits in the middle of an update leaves a hidden folder with a whole Grabbit in it. True when it's gone.
    /// The script that swaps the copies can still be using a new one.
    static func clear(_ folder: URL, now: Date = Date()) -> Bool {
        let files = FileManager.default
        guard folder.lastPathComponent.hasPrefix(".grabbit-"),
              let made = (try? files.attributesOfItem(atPath: folder.path))?[.modificationDate] as? Date else { return true }
        guard abs(now.timeIntervalSince(made)) > 86400 else { return false }
        return (try? files.removeItem(at: folder)) != nil
    }

    // Pass paths as arguments. Keep the previous copy until Launch Services accepts the new one.
    static func swap(_ installed: URL, staging: URL) throws {
        // Moved while it was open. Grabbit would quit, and the script find nothing to put the new one in place of.
        guard FileManager.default.fileExists(atPath: installed.path) else { throw Failure(Runtime.reinstall) }
        let helper = Process()
        helper.executableURL = URL(fileURLWithPath: "/bin/sh")
        helper.arguments = ["-c", """
            trap '' HUP
            while kill -0 "$1" 2>/dev/null; do /bin/sleep 0.2; done
            old="$3/previous.app"
            new="$3/Grabbit.app"
            # Exchange the copies in one step. Volumes that can't do that get two moves.
            if "$2/Contents/MacOS/Grabbit" --swap "$2" "$new"; then
                /bin/mv "$new" "$old"
                swapped=1
            else
                /bin/mv "$2" "$old" && swapped=0
            fi
            if [ -e "$old" ]; then
                if [ "$swapped" = 1 ] || /bin/mv "$new" "$2"; then
                    /usr/bin/xattr -dr com.apple.quarantine "$2"
                    if /usr/bin/open "$2"; then
                        /bin/rm -rf "$old"
                        /bin/rmdir "$3"
                        exit 0
                    fi
                    /bin/mv "$2" "$new"
                fi
                /bin/mv "$old" "$2"
            fi
            [ -e "$old" ] || /bin/rm -rf "$3"
            /usr/bin/open "$2"
            /usr/bin/osascript -e 'display alert "Grabbit could not install the update."'
            """, "grabbit-update", String(getpid()), installed.path, staging.path]
        helper.standardInput = FileHandle.nullDevice
        helper.standardOutput = FileHandle.nullDevice
        helper.standardError = FileHandle.nullDevice
        try helper.run()
    }
}

/// Opens a question without holding up the main queue. In a block there, the downloads that finish meanwhile would wait
/// for the answer too, and so would the ones behind them.
func ask(_ alert: NSAlert, _ done: @escaping (NSApplication.ModalResponse) -> Void) {
    RunLoop.main.perform(inModes: [.common]) { done(alert.runModal()) }
}

@MainActor
final class Updater: NSObject {
    static let shared = Updater()
    private var release: UpdateFiles.Release?
    private var checking = false
    private var installAfterCheck = false
    private var progress: String? { didSet { refresh() } }
    private let defaults = UserDefaults.standard
    var changed: (String, String?) -> Void = { _, _ in }
    /// True while something is being saved. The update waits for it, since it restarts Grabbit.
    var busy: () -> Bool = { false }

    func start() {
        let current = UpdateFiles.current
        if let last = defaults.string(forKey: "lastRunVersion"),
           current.compare(last, options: .numeric) == .orderedDescending {
            // Something new to try gets a window, the rest a line. The welcome window comes first for those who haven't finished it.
            let shown = !Onboarding.isNeeded && NewsWindow.shared.show(News.since(last))
            if !shown { Notifier.shared.updated(current) }
        }
        defaults.set(current, forKey: "lastRunVersion")
        tidy()
        DispatchQueue.main.asyncAfter(deadline: .now() + 60) {
            self.check(automatic: true)
            Timer.scheduledTimer(withTimeInterval: 86400, repeats: true) { _ in
                Task { @MainActor in
                    self.tidy()
                    self.check(automatic: true)
                }
            }
        }
    }

    private func tidy() {
        guard let left = defaults.string(forKey: "updateFolder"), UpdateFiles.clear(URL(fileURLWithPath: left)) else { return }
        defaults.removeObject(forKey: "updateFolder")
    }

    private func refresh() {
        changed(release.map { "Update to " + $0.version } ?? "Check for Updates", progress)
    }

    @objc func performUpdate() {
        if let release, !checking { install(release) } else { check(automatic: false) }
    }

    func fromNotification() {
        if let release, !checking { install(release) }
        else {
            installAfterCheck = true
            check(automatic: false)
        }
    }

    private func check(automatic: Bool) {
        guard progress == nil, !asking else { return }
        if !automatic { progress = "Checking for updates…" }
        guard !checking else { return }
        checking = true
        Task {
            defer { checking = false; installAfterCheck = false }
            do {
                release = try await UpdateFiles.latest()
                let manual = progress != nil
                progress = nil
                guard let release else {
                    if manual { await alert("Grabbit is up to date.") }
                    return
                }
                if installAfterCheck { install(release) }
                else if manual {
                    defaults.set(release.version, forKey: "notifiedVersion")
                    if await alert("Grabbit \(release.version) is ready", offerUpdate: true) { install(release) }
                } else if defaults.string(forKey: "notifiedVersion") != release.version {
                    Notifier.shared.ready(release.version)
                    defaults.set(release.version, forKey: "notifiedVersion")
                }
            } catch {
                if progress != nil {
                    progress = nil
                    await alert("Couldn't check for updates.", detail: error.localizedDescription)
                }
            }
        }
    }

    private var asking = false

    @discardableResult
    private func alert(_ message: String, detail: String = "", offerUpdate: Bool = false) async -> Bool {
        let panel = NSAlert()
        panel.messageText = message
        panel.informativeText = detail
        if offerUpdate {
            panel.addButton(withTitle: "Update")
            panel.addButton(withTitle: "Later")
        }
        asking = true
        defer { asking = false }
        NSApp.activate(ignoringOtherApps: true)
        return await withCheckedContinuation { done in ask(panel) { done.resume(returning: $0 == .alertFirstButtonReturn) } }
    }

    private func install(_ release: UpdateFiles.Release) {
        guard progress == nil else { return }
        progress = "Downloading update…"
        Task {
            let files = FileManager.default
            let installed = Bundle.main.bundleURL
            let parent = installed.deletingLastPathComponent()
            let temp = files.temporaryDirectory.appendingPathComponent(UUID().uuidString)
            let staging = parent.appendingPathComponent(".grabbit-" + UUID().uuidString)
            var keepImage = false
            defer { if !keepImage { try? files.removeItem(at: temp) } }
            do {
                let permissions = [FileAttributeKey.posixPermissions: 0o700]
                try files.createDirectory(at: temp, withIntermediateDirectories: false, attributes: permissions)
                let dmg = try await UpdateFiles.download(release, into: temp)
                if busy() { progress = "Updating after your downloads…" }
                while busy() { try await Task.sleep(nanoseconds: 500_000_000) }
                progress = "Installing update…"
                do {
                    guard files.isWritableFile(atPath: parent.path) else {
                        throw CocoaError(.fileWriteNoPermission)
                    }
                    try files.createDirectory(at: staging, withIntermediateDirectories: false, attributes: permissions)
                    defaults.set(staging.path, forKey: "updateFolder")
                } catch let error as CocoaError where [.fileWriteNoPermission, .fileWriteVolumeReadOnly].contains(error.code) {
                    keepImage = true
                    await alert("Grabbit can't write to its folder.", detail: "Quit Grabbit, then drag the new one from the disk image to a writable Applications folder.")
                    if !NSWorkspace.shared.open(dmg) { NSWorkspace.shared.activateFileViewerSelecting([dmg]) }
                    progress = nil
                    return
                }
                do {
                    try await UpdateFiles.stage(dmg, version: release.version, in: staging)
                    // A grab can have started while the new copy was checked.
                    while busy() { try await Task.sleep(nanoseconds: 500_000_000) }
                    try UpdateFiles.swap(installed, staging: staging)
                } catch {
                    try? files.removeItem(at: staging)
                    throw error
                }
                try? files.removeItem(at: temp)
                NSApp.terminate(nil)
            } catch {
                progress = nil
                await alert("Couldn't update Grabbit.", detail: error.localizedDescription)
            }
        }
    }
}
