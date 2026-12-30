import AppKit
import CryptoKit
import Security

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
        var published_at: String?

        /// When Grabbit may put it in place by itself. The day gives time to pull back one that turns out to be bad.
        var rested: Date {
            published_at.flatMap { ISO8601DateFormatter().date(from: $0) }?.addingTimeInterval(UpdateFiles.rest) ?? .distantPast
        }
        var version: String { tag_name.hasPrefix("v") ? String(tag_name.dropFirst()) : tag_name }
    }

    static let current = Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? "0"
    private static let session = URLSession(configuration: .ephemeral, delegate: GitHubRedirects(), delegateQueue: nil)

    /// quietly: nobody asked for it, so it isn't worth someone's phone data.
    private static func request(_ url: URL, quietly: Bool = false) -> URLRequest {
        var request = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData)
        request.allowsExpensiveNetworkAccess = !quietly
        request.allowsConstrainedNetworkAccess = !quietly
        request.setValue("Grabbit/\(current)", forHTTPHeaderField: "User-Agent")
        return request
    }

    private static func check(_ response: URLResponse) throws {
        guard (response as? HTTPURLResponse)?.statusCode == 200 else {
            throw Failure("GitHub couldn't provide the update. Try again later.")
        }
    }

    /// scripts/check-update.sh has a stand-in for GitHub, and no day to wait.
    static var api = URL(string: "https://api.github.com/repos/wiltrus/grabbit/releases/latest")!
    static var downloads = URL(string: "https://github.com/wiltrus/grabbit/releases/download/")!
    static var rest: TimeInterval = 86400
    /// How long a new Grabbit has to run before the old one is thrown away.
    static let settled: TimeInterval = 10

    /// The certificate this Grabbit is signed with, as a rule another copy can be held up against. Only one from the same
    /// people passes, whatever has happened to the account on GitHub. A build without a certificate has none.
    static let identity: String? = {
        var code: SecCode?, file: SecStaticCode?, rule: SecRequirement?, text: CFString?
        guard SecCodeCopySelf([], &code) == errSecSuccess, let code,
              SecCodeCopyStaticCode(code, [], &file) == errSecSuccess, let file,
              SecCodeCopyDesignatedRequirement(file, [], &rule) == errSecSuccess, let rule,
              SecRequirementCopyString(rule, [], &text) == errSecSuccess, let text = text as String? else { return nil }
        return text.contains("certificate") ? text : nil
    }()

    static func latest() async throws -> Release? {
        let (data, response) = try await session.data(for: request(api))
        try check(response)
        let release = try JSONDecoder().decode(Release.self, from: data)
        guard !release.draft, !release.prerelease else { return nil }
        guard release.version.range(of: #"^[0-9]+([.][0-9]+)+\z"#, options: .regularExpression) != nil else {
            throw Failure("Couldn't read the release version.")
        }
        return release.version.compare(current, options: .numeric) == .orderedDescending ? release : nil
    }

    /// Fetches the file that counts this version's Macs. See Count.swift.
    static func count() async throws {
        let file = downloads.appendingPathComponent("v\(current)/Grabbit-\(current).count")
        try check(try await session.data(for: request(file)).1)
    }

    static func download(_ release: Release, into folder: URL, quietly: Bool = false) async throws -> URL {
        // Detect Apple silicon even when running under Rosetta.
        var arm: Int32 = 0, size = MemoryLayout<Int32>.size
        sysctlbyname("hw.optional.arm64", &arm, &size, nil, 0)
        let processor = arm == 1 ? "apple-silicon" : "intel"
        let base = downloads.appendingPathComponent(release.tag_name)
        let name = "Grabbit-\(release.version)"
        let filename = "\(name)-\(processor).dmg"
        let (data, response) = try await session.data(for: request(base.appendingPathComponent(name + ".sha256"), quietly: quietly))
        try check(response)
        let lines = String(decoding: data, as: UTF8.self).split(whereSeparator: \.isNewline)
        let hashes = lines.compactMap { line -> String? in
            let parts = line.split(whereSeparator: \.isWhitespace)
            return parts.count == 2 && parts[1] == filename ? String(parts[0]) : nil
        }
        guard hashes.count == 1 else { throw Failure("Missing update checksum.") }
        let (file, result) = try await session.download(for: request(base.appendingPathComponent(filename), quietly: quietly))
        try check(result)
        let dmg = folder.appendingPathComponent(filename)
        try FileManager.default.moveItem(at: file, to: dmg)
        let bytes = try Data(contentsOf: dmg, options: .mappedIfSafe)
        let digest = SHA256.hash(data: bytes).map { String(format: "%02x", $0) }.joined()
        guard digest == hashes[0].lowercased() else { throw Failure("The update checksum didn't match.") }
        return dmg
    }

    private static func run(_ path: String, _ args: [String], _ errorMessage: String, start: (Process) throws -> Void = { try $0.run() }) throws {
        let process = Process()
        process.executableURL = URL(fileURLWithPath: path)
        process.arguments = args
        process.standardInput = FileHandle.nullDevice
        try start(process)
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

    private static let disk = "/usr/bin/hdiutil"
    private static var mounted: URL?, leaving = false
    /// Grabbit can be quit right before the disk is opened, too.
    private static let door = NSLock()
    /// Grabbit is quit while it looks at the new one. Nobody can see that disk, so nobody would eject it. On a busy Mac it
    /// can take a while before it's there, and stopped halfway it stays for good. So this goes on after Grabbit is gone.
    static func eject() {
        door.lock()
        leaving = true
        let mounted = mounted
        door.unlock()
        guard let mounted else { return }
        let helper = Process()
        helper.executableURL = URL(fileURLWithPath: "/bin/sh")
        helper.arguments = ["-c", """
            trap '' HUP
            # By the file it comes from. Now and then it's open with nothing in the folder it should be seen in.
            open() { /usr/bin/hdiutil info | /usr/bin/awk -v name="${1##*/}/" '/^image-path/ { ours = index($0, name) } ours && /^.dev.disk/ { print $1; exit }'; }
            tries=0 seen=0
            while [ $tries -lt 60 ]; do
                disk=$(open "$1")
                if [ -n "$disk" ]; then seen=1; /usr/bin/hdiutil detach -force "$disk"; elif [ $seen = 1 ]; then break; fi
                /bin/sleep 1; tries=$((tries + 1))
            done
            [ -n "$(open "$1")" ] || /bin/rm -rf "$1"
            """, "grabbit-eject", mounted.deletingLastPathComponent().path]
        helper.standardInput = FileHandle.nullDevice
        helper.standardOutput = FileHandle.nullDevice
        helper.standardError = FileHandle.nullDevice
        try? helper.run()
    }

    static func stage(_ dmg: URL, version: String, in staging: URL) async throws {
        let mount = dmg.deletingLastPathComponent().appendingPathComponent("volume")
        defer { door.withLock { mounted = nil } }
        try run(disk, ["attach", "-nobrowse", "-readonly", "-noautoopen", "-mountpoint", mount.path, dmg.path],
                "Couldn't open the update disk image.") { attach in
            try door.withLock {
                guard !leaving else { throw CancellationError() }
                try attach.run()
                mounted = mount
            }
        }
        var attached = true
        defer {
            if attached { try? run(disk, ["detach", "-force", mount.path], "Couldn't eject the disk image.") }
        }
        let source = mount.appendingPathComponent("Grabbit.app")
        guard try source.resourceValues(forKeys: [.isSymbolicLinkKey]).isSymbolicLink == false,
              let bundle = Bundle(url: source), bundle.bundleIdentifier == Bundle.main.bundleIdentifier,
              bundle.infoDictionary?["CFBundleShortVersionString"] as? String == version,
              version.compare(current, options: .numeric) == .orderedDescending else {
            throw Failure("The disk image doesn't contain the expected version of Grabbit.")
        }
        if let needs = tooNew(bundle.infoDictionary) { throw Failure("Grabbit \(version) needs macOS \(needs) or later.") }
        try run("/usr/bin/codesign", ["--verify", "--deep", "--strict", source.path],
                "Grabbit failed the signature check.")
        if let identity {
            try run("/usr/bin/codesign", ["--verify", "-R=" + identity, source.path], "The update isn't signed by the people behind this Grabbit.")
        }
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

    /// The new Grabbit is up, and stays up. The script that put it in place waits for this, and goes back to the old one if it never comes.
    static func arrived(_ staging: URL) { try? FileManager.default.removeItem(at: staging.appendingPathComponent("waiting")) }

    /// What says that an update they asked for didn't work, when no Grabbit is up to do it. Something else in the tests.
    static var teller = "/usr/bin/osascript"

    // Pass paths as arguments. Keep the previous copy until the new one has started.
    // quietly: nobody asked, so it doesn't come to the front or say that it didn't work.
    static func swap(_ installed: URL, staging: URL, quietly: Bool = false) throws {
        // Moved while it was open. Grabbit would quit, and the script find nothing to put the new one in place of.
        guard FileManager.default.fileExists(atPath: installed.path) else { throw Failure(Runtime.reinstall) }
        let helper = Process()
        helper.executableURL = URL(fileURLWithPath: "/bin/sh")
        helper.arguments = ["-c", """
            trap '' HUP
            # Without a language, ps writes other letters than a to z as something else. Only this person's own count.
            runs() { LC_ALL=en_US.UTF-8 /bin/ps -xo comm= | /usr/bin/grep -Fqx "$1/Contents/MacOS/Grabbit"; }
            # Some characters, like the one that joins two emojis, ps never writes as they are. Then not being seen says nothing.
            seen=0 known=0; runs "$2" && known=1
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
                    : > "$3/waiting"
                    if /usr/bin/open $4 "$2"; then
                        tries=0 gone=0
                        # Slow, or with a question on the screen, is fine. Gone is not, also when it did start.
                        while [ -e "$3/waiting" ] && [ $tries -lt 60 ] && [ $gone -lt 2 ]; do
                            /bin/sleep 0.5; tries=$((tries + 1))
                            if runs "$2"; then seen=1 gone=0
                            elif [ $seen = 1 ] || [ $known = 1 -a $tries -ge 20 ]; then gone=$((gone + 1)); fi
                        done
                        if [ ! -e "$3/waiting" ] || runs "$2"; then
                            /bin/rm -rf "$old" "$3/waiting"
                            /bin/rmdir "$3"
                            exit 0
                        fi
                    fi
                    /bin/mv "$2" "$new"
                fi
                /bin/mv "$old" "$2"
            fi
            [ -e "$old" ] || /bin/rm -rf "$3"
            /usr/bin/open $4 "$2"
            [ -n "$4" ] || "$5" -e 'display alert "Grabbit could not install the update."'
            """, "grabbit-update", String(getpid()), installed.path, staging.path, quietly ? "-g" : "", teller]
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

/// Whether this Mac may update Grabbit by itself, and what has happened to the attempts. Kept between launches.
struct Attempts {
    static let most = 3
    var defaults = UserDefaults.standard

    private var kept: (version: String, count: Int)? {
        guard let all = defaults.dictionary(forKey: "updateAttempts"), let version = all["version"] as? String, let count = all["count"] as? Int else { return nil }
        return (version, count)
    }
    func count(_ version: String) -> Int { kept.flatMap { $0.version == version ? $0.count : nil } ?? 0 }
    func isLeft(_ version: String) -> Bool { count(version) < Attempts.most }
    func add(_ version: String) { set(version, count(version) + 1) }
    /// Before Grabbit quits and the copies are swapped. Should the old Grabbit read this again, the new one didn't start.
    func last(_ version: String) { set(version, Attempts.most) }
    private func set(_ version: String, _ count: Int) { defaults.set(["version": version, "count": count] as [String: Any], forKey: "updateAttempts") }
    func forget(upTo current: String) {
        if let kept, kept.version.compare(current, options: .numeric) != .orderedDescending { defaults.removeObject(forKey: "updateAttempts") }
    }
}

@MainActor
final class Updater: NSObject {
    static let shared = Updater()
    private(set) var release: UpdateFiles.Release?
    private var checking = false
    private var installAfterCheck = false
    private var installing = false
    /// Nobody asked for the update that is on its way. It waits until they're away, and says nothing.
    private var quietly = false
    private var progress: String? { didSet { refresh() } }
    private let defaults = UserDefaults.standard
    private let attempts = Attempts()
    private var nextCheck = Date.distantPast
    var changed: (String, String?) -> Void = { _, _ in }
    /// True while something is being saved. The update waits for it, since it restarts Grabbit.
    var busy: () -> Bool = { false }
    /// How long since someone touched the mouse or the keyboard. Asks for no permission.
    var idle: () -> TimeInterval = { CGEventSource.secondsSinceLastEventType(.combinedSessionState, eventType: CGEventType(rawValue: ~0)!) }
    /// Long enough to have left the Mac, or to be watching something.
    nonisolated static let away: TimeInterval = 180
    /// How long it waits for that before it asks GitHub again.
    var patience: TimeInterval = 2 * 3600
    private var pause: UInt64 = 5_000_000_000

    func start(after delay: TimeInterval = 60, every interval: TimeInterval = 1800, pause: TimeInterval = 5) {
        self.pause = UInt64(pause * 1_000_000_000)
        let current = UpdateFiles.current
        // Both at once: one that crashes after a while is taken away, and then the old one has to know that it was tried.
        let left = defaults.string(forKey: "updateFolder").map { URL(fileURLWithPath: $0) }
        let arrive: @MainActor () -> Void = { [attempts] in
            if let left { UpdateFiles.arrived(left) }
            attempts.forget(upTo: current)
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + UpdateFiles.settled) { arrive() }
        NotificationCenter.default.addObserver(forName: NSApplication.willTerminateNotification, object: nil, queue: nil) { _ in
            MainActor.assumeIsolated { arrive() }
            UpdateFiles.eject()
        }
        welcomeBack(to: current)
        tidy()
        DispatchQueue.main.asyncAfter(deadline: .now() + delay) {
            self.look()
            // By the clock on the wall. A timer of a day doesn't count the hours a Mac sleeps.
            Timer.scheduledTimer(withTimeInterval: interval, repeats: true) { _ in
                Task { @MainActor in self.look() }
            }
        }
    }

    /// What is new in this version, once. After an update nobody asked for, it waits until they're back.
    private func welcomeBack(to current: String) {
        guard let last = defaults.string(forKey: "lastRunVersion"), current.compare(last, options: .numeric) == .orderedDescending else {
            defaults.set(current, forKey: "lastRunVersion")
            return
        }
        guard !defaults.bool(forKey: "updatedQuietly") || idle() < 5 && Updater.onScreen else {
            DispatchQueue.main.asyncAfter(deadline: .now() + 2) { self.welcomeBack(to: current) }
            return
        }
        // Something new to try gets a window, the rest a line. The welcome window comes first for those who haven't finished it.
        let shown = !Onboarding.isNeeded && NewsWindow.shared.show(News.since(last))
        if !shown { Notifier.shared.updated(current) }
        defaults.set(current, forKey: "lastRunVersion")
        defaults.removeObject(forKey: "updatedQuietly")
    }

    /// False while someone else uses the Mac, with this one still logged in behind them.
    private static var onScreen: Bool { (CGSessionCopyCurrentDictionary() as? [String: Any])?[kCGSessionOnConsoleKey as String] as? Bool ?? true }

    private func look() {
        tidy()
        // Further ahead than a day means that the clock was wrong when it was set.
        guard Date() >= nextCheck || nextCheck.timeIntervalSinceNow > 90000 else { return }
        check(automatic: true)
    }

    private func tidy() {
        // The script that swaps the copies is still using it.
        guard !installing, let left = defaults.string(forKey: "updateFolder"), UpdateFiles.clear(URL(fileURLWithPath: left)) else { return }
        defaults.removeObject(forKey: "updateFolder")
    }

    private func refresh() {
        changed(release.map { "Update to " + $0.version } ?? "Check for Updates", progress)
    }

    @objc func performUpdate() {
        if installing { hurry() } else if let release, !checking { install(release) } else { check(automatic: false) }
    }

    func fromNotification() {
        if installing { hurry() }
        else if let release, !checking { install(release) }
        else {
            installAfterCheck = true
            check(automatic: false)
        }
    }

    /// It was waiting for them to leave, and now they want it.
    private func hurry() {
        guard quietly else { return }
        quietly = false
        progress = "Installing update…"
    }

    /// Whether Grabbit may do it without being asked. Without a certificate there's no telling who made the new one, and macOS
    /// would forget what Grabbit is allowed to do.
    private func alone(_ version: String) -> Bool {
        // In these, macOS would ask someone who has done nothing if Grabbit may use the folder.
        let home = FileManager.default.homeDirectoryForCurrentUser.path, place = Bundle.main.bundleURL.standardizedFileURL.path
        if ["Downloads", "Documents", "Desktop"].contains(where: { place.hasPrefix("\(home)/\($0)/") }) { return false }
        return Config.shared.autoUpdate && !Onboarding.isNeeded && UpdateFiles.identity != nil && attempts.isLeft(version)
    }

    private func check(automatic: Bool) {
        guard progress == nil, !asking, !installing else { return }
        if !automatic { progress = "Checking for updates…" }
        guard !checking else { return }
        checking = true
        Task {
            defer { checking = false; installAfterCheck = false }
            nextCheck = Date().addingTimeInterval(86400)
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
                } else if alone(release.version) {
                    // GitHub is asked again when it has been out for a day, so one that was pulled back is never put in place.
                    if release.rested <= Date() { install(release, quietly: true) } else { nextCheck = min(nextCheck, release.rested) }
                } else { tell(release.version) }
            } catch {
                nextCheck = Date().addingTimeInterval(6 * 3600)
                if progress != nil {
                    progress = nil
                    await alert("Couldn't check for updates.", detail: error.localizedDescription)
                }
            }
        }
    }

    private func tell(_ version: String) {
        guard defaults.string(forKey: "notifiedVersion") != version else { return }
        Notifier.shared.ready(version)
        defaults.set(version, forKey: "notifiedVersion")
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

    /// Nobody is at the Mac, and nothing of Grabbit's is open.
    private var unseen: Bool {
        idle() >= Updater.away && Updater.onScreen && !NSApp.windows.contains { $0.isVisible && $0.styleMask.contains(.titled) }
    }

    /// Comes back when Grabbit can restart, or when it has waited for long enough.
    private func whenFree(before late: Date) async throws {
        while true {
            if quietly {
                guard Config.shared.autoUpdate else { throw CancellationError() }
                if unseen && !busy() || Date() > late { return }
                try await Task.sleep(nanoseconds: pause)
            } else {
                guard busy() else { return }
                progress = "Updating when Grabbit is done…"
                try await Task.sleep(nanoseconds: 500_000_000)
            }
        }
    }

    /// The same, when the new one still is the latest. It can have waited for hours, and been pulled back meanwhile.
    private func whenReady(_ version: String) async throws {
        while true {
            let late = Date().addingTimeInterval(patience)
            try await whenFree(before: late)
            guard quietly else { return }
            let latest: UpdateFiles.Release?
            do { latest = try await UpdateFiles.latest() } catch {
                // No answer isn't a no. A Mac that just woke up has no network yet.
                for _ in 0..<60 where quietly { try await Task.sleep(nanoseconds: pause) }
                continue
            }
            if quietly && latest?.version != version {
                // Nor by someone who chooses it in the menu.
                release = latest
                refresh()
                throw CancellationError()
            }
            // Someone can have come back while GitHub answered.
            if quietly && unseen && !busy() { return }
            // Some are never away for that long, or never close a window. They're told, and not left waiting for good. By the age
            // of the version, since a Mac that is shut down every night begins to wait anew.
            if quietly, let latest, Date() > late, -latest.rested.timeIntervalSinceNow > 3 * 86400 { tell(version) }
        }
    }

    private func install(_ release: UpdateFiles.Release, quietly: Bool = false) {
        guard progress == nil, !installing else { return }
        installing = true
        self.quietly = quietly
        if !quietly { progress = "Downloading update…" }
        Task {
            defer { installing = false }
            let files = FileManager.default
            let installed = Bundle.main.bundleURL
            let parent = installed.deletingLastPathComponent()
            let temp = files.temporaryDirectory.appendingPathComponent(UUID().uuidString)
            let staging = parent.appendingPathComponent(".grabbit-" + UUID().uuidString)
            // One that another person on this Mac put there can't be moved, even when its folder is open to all.
            var writable: Bool {
                files.isWritableFile(atPath: parent.path) && (files.isWritableFile(atPath: installed.path) || !files.fileExists(atPath: installed.path))
            }
            var keepImage = false
            defer { if !keepImage { try? files.removeItem(at: temp) } }
            do {
                // Then they have to move it themselves, and can as well be told now.
                if quietly && !writable { attempts.last(release.version); throw CocoaError(.fileWriteNoPermission) }
                let permissions = [FileAttributeKey.posixPermissions: 0o700]
                try files.createDirectory(at: temp, withIntermediateDirectories: false, attributes: permissions)
                var dmg = try await UpdateFiles.download(release, into: temp, quietly: quietly)
                try await whenReady(release.version)
                // macOS throws away temporary files that nobody has used for three days, and it can have waited longer.
                if !files.fileExists(atPath: dmg.path) {
                    try files.createDirectory(at: temp, withIntermediateDirectories: true, attributes: permissions)
                    dmg = try await UpdateFiles.download(release, into: temp, quietly: self.quietly)
                }
                if !self.quietly { progress = "Installing update…" }
                // Grabbit was quit while an earlier copy waited there. Only the last one is remembered.
                if let left = defaults.string(forKey: "updateFolder") { _ = UpdateFiles.clear(URL(fileURLWithPath: left), now: .distantFuture) }
                do {
                    guard writable else {
                        throw CocoaError(.fileWriteNoPermission)
                    }
                    try files.createDirectory(at: staging, withIntermediateDirectories: false, attributes: permissions)
                    defaults.set(staging.path, forKey: "updateFolder")
                } catch let error as CocoaError where !self.quietly && [.fileWriteNoPermission, .fileWriteVolumeReadOnly].contains(error.code) {
                    // The same checks as when Grabbit does it. macOS doesn't look into what Grabbit has fetched.
                    try await UpdateFiles.stage(dmg, version: release.version, in: temp)
                    try? files.removeItem(at: temp.appendingPathComponent("Grabbit.app"))
                    keepImage = true
                    await alert("Grabbit can't write to its folder.", detail: "Quit Grabbit, then drag the new one from the disk image to a writable Applications folder.")
                    if !NSWorkspace.shared.open(dmg) { NSWorkspace.shared.activateFileViewerSelecting([dmg]) }
                    progress = nil
                    return
                }
                do {
                    try await UpdateFiles.stage(dmg, version: release.version, in: staging)
                    // A grab can have started, or someone come back, while the new copy was checked.
                    try await whenReady(release.version)
                    try UpdateFiles.swap(installed, staging: staging, quietly: self.quietly)
                    attempts.last(release.version)
                    defaults.set(self.quietly, forKey: "updatedQuietly")
                } catch {
                    try? files.removeItem(at: staging)
                    throw error
                }
                try? files.removeItem(at: temp)
                NSApp.terminate(nil)
            } catch {
                if self.quietly {
                    // Tried again tomorrow. After a few days of that, they're asked to do it.
                    guard !(error is CancellationError) else { return }
                    attempts.add(release.version)
                    if !attempts.isLeft(release.version) { tell(release.version) }
                    return
                }
                progress = nil
                await alert("Couldn't update Grabbit.", detail: error.localizedDescription)
            }
        }
    }
}
