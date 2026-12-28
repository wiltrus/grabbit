import CryptoKit
import Foundation

/// The notifications the app and grabbit-host talk through, signed. Any program on the Mac can post those, and ask
/// the extension which page is open, or answer with a link of its own. So both sides sign what they say with a key that
/// is in a file in Grabbit's own folder, which only you can read. The app makes a new one each time it starts.
///
/// This stops programs that can't read that folder, such as those in a sandbox, and all that don't go out of their way.
/// A program that runs as you and reads the key can still do what Grabbit does. And this doesn't hide anything:
/// every program can hear the answers while Grabbit asks.
///
/// Shared by the app and Host/main.swift. Used like DistributedNotificationCenter.
final class SignedCenter {
    static let keyFile = FileManager.default.homeDirectoryForCurrentUser
        .appendingPathComponent("Library/Application Support/Grabbit/bridge.key")
    /// How old a message may be, in seconds. The app doesn't wait for longer than this either.
    static let lasts = 30.0
    /// What the signature adds to a message. Earlier versions don't look at them.
    private static let mark = "signature", time = "signedAt", number = "signedAs"

    enum Seal { case right, wrong, missing }

    private let center = DistributedNotificationCenter.default()
    private let file: URL
    /// Whether a message counts, from its name, its contents and its signature.
    private let accepts: (SignedCenter, String, [AnyHashable: Any], Seal) -> Bool

    init(file: URL = SignedCenter.keyFile, accepts: @escaping (SignedCenter, String, [AnyHashable: Any], Seal) -> Bool) {
        self.file = file
        self.accepts = accepts
    }

    // MARK: The key

    /// Read each time: the app may have started again and made a new one.
    private var key: SymmetricKey? {
        guard let data = try? Data(contentsOf: file), data.count == 32 else { return nil }
        return SymmetricKey(data: data)
    }

    /// Whether an app that signs has ever run here. A file that is empty or can't be read is no key: nobody can sign with it.
    var hasKey: Bool { key != nil }

    /// Set in the program that makes the keys, which is the app.
    private var makes = false

    /// Makes a new key. Only the app does. Messages somebody kept from before are worth nothing after this.
    func renewKey() {
        makes = true
        let folder = file.deletingLastPathComponent(), new = folder.appendingPathComponent(".bridge.key-" + UUID().uuidString)
        try? FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        // Closed to others from the start, and in place all at once.
        let handle = open(new.path, O_WRONLY | O_CREAT | O_EXCL, 0o600)
        guard handle >= 0 else { return }
        let bytes = SymmetricKey(size: .bits256).withUnsafeBytes { Data($0) }
        let written = bytes.withUnsafeBytes { write(handle, $0.baseAddress, 32) }
        close(handle)
        if written != 32 || rename(new.path, file.path) != 0 { unlink(new.path) }
    }

    // MARK: Signing

    /// Since the Mac started, also while it sleeps. The same clock for every program.
    static var now: Double { Double(clock_gettime_nsec_np(CLOCK_MONOTONIC_RAW)) / 1e9 }

    /// The same bytes for the same message on both sides. Numbers can change type on the way, so all are written alike.
    private static func bytes(_ value: Any) -> Data {
        func part(_ kind: String, _ data: Data) -> Data { Data("\(kind)\(data.count):".utf8) + data }
        switch value {
        case let text as String: return part("s", Data(text.utf8))
        case let number as NSNumber: return part("n", Data(String(number.doubleValue).utf8))
        case let list as [Any]: return part("l", list.reduce(into: Data()) { $0 += bytes($1) })
        case let fields as [String: Any]:
            return part("d", fields.keys.sorted { $0.utf8.lexicographicallyPrecedes($1.utf8) }
                .reduce(into: Data()) { $0 += bytes($1) + bytes(fields[$1]!) })
        default: return part("?", Data())
        }
    }

    private static func code(_ name: String, _ info: [String: Any], _ key: SymmetricKey) -> Data {
        Data(HMAC<SHA256>.authenticationCode(for: bytes([name, info] as [Any]), using: key))
    }

    /// The message with a signature. Without a key it goes as it is, as in earlier versions.
    func signed(_ name: String, _ info: [String: Any], at time: Double = SignedCenter.now) -> [String: Any] {
        // Someone can have cleaned up the folder while the app runs.
        if makes, !hasKey { renewKey() }
        guard let key else { return info }
        let info = info.merging([Self.time: time, Self.number: UUID().uuidString]) { $1 }
        return info.merging([Self.mark: Self.code(name, info, key).base64EncodedString()]) { $1 }
    }

    func seal(_ name: String, _ info: [AnyHashable: Any]) -> Seal {
        guard let mark = info[Self.mark] else { return .missing }
        guard let mark = (mark as? String).flatMap({ Data(base64Encoded: $0) }), let key, var fields = info as? [String: Any],
              let time = fields[Self.time] as? Double, abs(Self.now - time) < Self.lasts else { return .wrong }
        fields[Self.mark] = nil
        return HMAC<SHA256>.isValidAuthenticationCode(mark, authenticating: Self.bytes([name, fields] as [Any]), using: key) ? .right : .wrong
    }

    /// Questions are for one time only. The numbers of those that were heard, and when.
    private var heard: [String: Double] = [:]
    /// false for one that was heard before, or was asked before this program was there to hear it.
    func isNew(_ info: [AnyHashable: Any]) -> Bool {
        let now = Self.now
        guard let number = info[Self.number] as? String, let time = info[Self.time] as? Double, time >= since, heard[number] == nil else { return false }
        heard = heard.filter { now - $0.value < 2 * Self.lasts }
        heard[number] = now
        return true
    }
    private let since = SignedCenter.now

    // MARK: Like DistributedNotificationCenter

    func postNotificationName(_ name: Notification.Name, object: String?, userInfo: [AnyHashable: Any]?, deliverImmediately: Bool) {
        center.postNotificationName(name, object: object, userInfo: signed(name.rawValue, userInfo as? [String: Any] ?? [:]),
                                    deliverImmediately: deliverImmediately)
    }

    @discardableResult
    func addObserver(forName name: Notification.Name, object: String?, queue: OperationQueue?, using heard: @escaping (Notification) -> Void) -> NSObjectProtocol {
        center.addObserver(forName: name, object: object, queue: queue) { [weak self] note in
            guard let self else { return }
            let info = note.userInfo ?? [:]
            if self.accepts(self, name.rawValue, info, self.seal(name.rawValue, info)) { heard(note) }
        }
    }

    func removeObserver(_ token: NSObjectProtocol) { center.removeObserver(token) }
}
