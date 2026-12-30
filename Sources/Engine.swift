import Foundation

/// One run of save.py that the user can stop with Cancel, whether it runs or still waits its turn.
final class EngineJob {
    let folder: URL?
    /// It comes from a private window. The login from the ordinary ones, under Use login in Settings, stays out of it.
    let hidden: Bool
    let since = Date()
    private let lock = NSLock()
    private var process: Process?
    private var stopped = false
    /// How far it is, in percent, when the downloader says. Only used on the main queue, like stage.
    var percent: Double?
    /// "convert" while a file is converted after it arrived, "browser" while a page opens in the browser,
    /// "ask" while the browser fetches a file the site didn't give to Grabbit.
    var stage: String?
    /// Asks the browser the link came from for the file. Takes the links to try, and gives a data: link.
    var ask: ((_ links: [String], _ done: @escaping (String?) -> Void) -> Void)?
    /// Called by Cancel while nothing runs that can be stopped: the browser can take its time to answer.
    var onCancel: (() -> Void)?

    init(folder: URL? = nil, hidden: Bool = false) { (self.folder, self.hidden) = (folder, hidden) }

    var isCancelled: Bool {
        lock.lock(); defer { lock.unlock() }
        return stopped
    }

    /// Stops the run with SIGTERM. save.py then stops its downloader and cleans up after itself.
    func cancel() {
        lock.lock()
        // The engine can have saved its files before the main queue handles its answer.
        guard !stopped, process?.isRunning != false else { lock.unlock(); return }
        stopped = true
        let running = process
        lock.unlock()
        if running?.isRunning == true { running?.terminate() }
        onCancel?()
    }

    /// save.py is done, but the job isn't: the browser gets to try. Cancel counts again.
    func goOn() {
        lock.lock(); defer { lock.unlock() }
        process = nil
    }

    /// Called once the process runs. False if Cancel came first.
    func started(_ process: Process) -> Bool {
        lock.lock(); defer { lock.unlock() }
        self.process = process
        return !stopped
    }
}

/// Runs a few downloads at once and lets the rest wait their turn. Only used on the main queue.
final class EngineQueue {
    /// More would share the same connection, and sites turn away those who ask for much at once.
    static let atOnce = 3
    private(set) var running: [EngineJob] = []
    private(set) var waiting: [(job: EngineJob, start: () -> Void)] = []
    /// What went wrong while other downloads went on, so it isn't lost behind their progress.
    var failures: [String] = []
    /// Held while something is on its way, so the Mac doesn't fall asleep in the middle of it. Its screen may.
    private var awake: NSObjectProtocol?

    var jobs: [EngineJob] { running + waiting.map(\.job) }

    /// start is called when it's the job's turn. finished() must follow.
    func add(_ job: EngineJob, start: @escaping () -> Void) {
        if jobs.isEmpty { failures = [] }
        waiting.append((job, start))
        next()
    }

    func finished(_ job: EngineJob) {
        running.removeAll { $0 === job }
        next()
    }

    /// Stops the running downloads and the ones waiting. Those start only to hear that they were cancelled.
    func cancel() {
        jobs.forEach { $0.cancel() }
        let stopped = waiting
        waiting = []
        running += stopped.map(\.job)
        stopped.forEach { $0.start() }
    }

    private func next() {
        while running.count < EngineQueue.atOnce, !waiting.isEmpty {
            let (job, start) = waiting.removeFirst()
            running.append(job)
            start()
        }
        if running.isEmpty, let done = awake {
            ProcessInfo.processInfo.endActivity(done)
            awake = nil
        } else if !running.isEmpty, awake == nil {
            awake = ProcessInfo.processInfo.beginActivity(options: .idleSystemSleepDisabled, reason: "Downloading")
        }
    }

    /// How much has arrived of what is being downloaded, 0–1. nil when no downloader says.
    var share: Double? {
        let known = running.filter { $0.stage == nil }.compactMap(\.percent)
        guard !known.isEmpty else { return nil }
        return (known.reduce(0, +) / Double(known.count)).rounded(.down) / 100
    }

    /// The line at the top of the menu.
    var message: String {
        let more = waiting.isEmpty ? "" : ", \(waiting.count) more waiting"
        let percent = share.map { " \(Int(($0 * 100).rounded()))%" } ?? ""
        if running.count > 1 { return "\(running.count) downloads\(percent.isEmpty ? " running" : "…" + percent)\(more)" }
        switch running.first?.stage {
        case "convert": return "Converting to a format every app opens…" + more
        case "browser": return "Waiting for the page to open in your browser…" + more
        case "ask": return "Getting it from your browser…" + more
        default: return percent.isEmpty ? "Saving…" + more : "Downloading…\(percent)\(more)"
        }
    }
}

/// What save.py says while it works, from its GRABBIT-PROGRESS and GRABBIT-STAGE lines on stderr.
enum EngineProgress {
    case percent(Double)
    case stage(String)

    init?(line: Substring) {
        let parts = line.split(separator: " ", maxSplits: 1).map(String.init)
        guard parts.count == 2 else { return nil }
        switch parts[0] {
        case "GRABBIT-PROGRESS": guard let value = Double(parts[1]), value.isFinite else { return nil }
                                 self = .percent(min(max(value, 0), 100))
        case "GRABBIT-STAGE": self = .stage(parts[1].trimmingCharacters(in: .whitespaces))
        default: return nil
        }
    }
}

/// What to say when the browser had to fetch the file. Why the site said no is of more use than what was wrong with
/// the browser's file, unless that came whole: a film can be without sound, and the disk full.
func wiser(_ answer: [String: Any]?, than before: [String: Any]?) -> [String: Any]? {
    if answer?["ok"] as? Bool == true || ["nosound", "full", "folder"].contains(answer?["reason"] as? String) { return answer }
    return before ?? answer
}

/// The page a link is from. capture.js adds it to the link of a file. A page is its own.
func pageBehind(_ link: String?) -> String? {
    guard let link, let mark = link.range(of: "#grabbit-from=") else { return link }
    return String(link[mark.upperBound...].prefix { $0 != "&" && $0 != "#" }).removingPercentEncoding ?? link
}

/// Runs a save.py: `python -IB script mode`, with input on stdin. -B keeps Python from writing into
/// the signed app. Calls back on the main queue with the JSON on the last line of its output, or nil
/// if it could not run (python is nil when it's missing) or failed. progress is called on the main queue for each progress line it
/// prints on stderr. A job lets Cancel stop it, also while it still waits for the queue.
func runScript(python: String?, script: String, _ mode: String, input: Data, timeout: TimeInterval,
               on queue: DispatchQueue, job: EngineJob? = nil, progress: ((EngineProgress) -> Void)? = nil,
               done: @escaping ([String: Any]?) -> Void) {
    // Not at once: whoever asked says that it's saving after this, and that would be the last word.
    guard let python else { return DispatchQueue.main.async { done(nil) } }
    queue.async {
        // Cancelled while it waited its turn.
        if job?.isCancelled == true { DispatchQueue.main.async { done(nil) }; return }
        let process = Process(), stdin = Pipe(), stdout = Pipe(), stderr = Pipe()
        process.executableURL = URL(fileURLWithPath: python)
        process.arguments = ["-IB", script, mode] + (job?.folder.map { [$0.path] } ?? [])
        if job?.hidden == true { process.environment = ProcessInfo.processInfo.environment.merging(["GRABBIT_NO_LOGIN": "1"]) { $1 } }
        process.standardInput = stdin
        process.standardOutput = stdout
        if let progress {
            // Read as it comes, line by line. Reading all of it also keeps the pipe from filling up.
            var pendingBytes = Data()
            process.standardError = stderr
            stderr.fileHandleForReading.readabilityHandler = { handle in
                let chunk = handle.availableData
                if chunk.isEmpty { handle.readabilityHandler = nil; return }
                pendingBytes.append(chunk)
                while let end = pendingBytes.firstIndex(of: UInt8(ascii: "\n")) {
                    let line = String(decoding: pendingBytes[pendingBytes.startIndex..<end], as: UTF8.self)
                    pendingBytes.removeSubrange(pendingBytes.startIndex...end)
                    if let event = EngineProgress(line: line[...]) { DispatchQueue.main.async { progress(event) } }
                }
                if pendingBytes.count > 65536 { pendingBytes.removeAll() }
            }
        } else {
            process.standardError = FileHandle.nullDevice
        }
        var answer: [String: Any]?
        do {
            try process.run()
            if let job, !job.started(process) { process.terminate() }
            DispatchQueue.global().asyncAfter(deadline: .now() + timeout) { [weak process] in
                if let process, process.isRunning { process.terminate() }
            }
            try? stdin.fileHandleForWriting.write(contentsOf: input)
            try? stdin.fileHandleForWriting.close()
            let bytes = stdout.fileHandleForReading.readDataToEndOfFile()
            process.waitUntilExit()
            if process.terminationStatus == 0,
               let line = String(decoding: bytes, as: UTF8.self).split(whereSeparator: { $0.isNewline }).last {
                answer = try? JSONSerialization.jsonObject(with: Data(line.utf8)) as? [String: Any]
            }
        } catch {}
        stderr.fileHandleForReading.readabilityHandler = nil
        DispatchQueue.main.async { done(answer) }
    }
}

