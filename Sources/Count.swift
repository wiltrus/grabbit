import Foundation

/// Once a week Grabbit fetches a tiny file that lies next to its own version on GitHub. The number of downloads
/// shows how many Macs use it, and which version they have. There is no name and no ID, and nothing about what
/// is saved: the Mac itself remembers when to be counted again. Turned off in Settings.
@MainActor
final class Count {
    static let shared = Count()
    nonisolated static let week: TimeInterval = 7 * 86400

    private let defaults: UserDefaults
    private let allowed: () -> Bool
    private let now: () -> Date
    private let delay: () -> TimeInterval
    private let fetch: () async throws -> Void
    private var waiting = false
    private var retry = Date.distantPast

    /// The checks bring their own clock and file.
    init(defaults: UserDefaults = .standard,
         // Not a quick build without the tools, and not before the welcome is done.
         allowed: @escaping () -> Bool = { Config.shared.counted && Runtime.bundled && !Onboarding.isNeeded },
         now: @escaping () -> Date = Date.init,
         // Macs in the same office wake at the same time, and GitHub takes downloads from one network in the same moment for one.
         delay: @escaping () -> TimeInterval = { .random(in: 0...1200) },
         fetch: @escaping () async throws -> Void = UpdateFiles.count) {
        (self.defaults, self.allowed, self.now, self.delay, self.fetch) = (defaults, allowed, now, delay, fetch)
    }

    func start() {
        DispatchQueue.main.asyncAfter(deadline: .now() + 60) {
            self.check()
            Timer.scheduledTimer(withTimeInterval: 1800, repeats: true) { _ in
                Task { @MainActor in self.check() }
            }
        }
    }

    /// Counts this Mac if a week has gone. Without an answer it tries again six hours later.
    func check() {
        guard !waiting, allowed(), now() >= retry, Self.isDue(defaults.object(forKey: "countAgain") as? Date, now()) else { return }
        waiting = true
        Task {
            defer { waiting = false }
            try? await Task.sleep(nanoseconds: UInt64(delay() * 1_000_000_000))
            guard allowed() else { return }
            do {
                try await fetch()
                defaults.set(Self.next(after: defaults.object(forKey: "countAgain") as? Date, now()), forKey: "countAgain")
            } catch {
                retry = now().addingTimeInterval(6 * 3600)
            }
        }
    }

    /// More than a week ahead means that the clock was wrong when it was set.
    nonisolated static func isDue(_ due: Date?, _ now: Date) -> Bool {
        due.map { $0 <= now || $0 > now + week } ?? true
    }

    /// The same time next week, so a Mac in daily use is counted once in every seven days. One that was off for longer starts over.
    nonisolated static func next(after due: Date?, _ now: Date) -> Date {
        guard let due, due <= now, due > now - 86400 else { return now + week }
        return due + week
    }
}
