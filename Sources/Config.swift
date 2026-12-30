import AppKit
import Carbon

/// A global keyboard shortcut.
struct Shortcut: Equatable {
    var keyCode: UInt32
    var modifiers: UInt32  // Carbon flags: cmdKey, shiftKey, optionKey, controlKey
    var label: String

    /// The key that types an S, since that is what people are told to press. On a few keyboards, like Dvorak, it's another one.
    static let standard = Shortcut(keyCode: UInt32(key(for: "S") ?? kVK_ANSI_S), modifiers: UInt32(controlKey | optionKey), label: "S")

    static var layout: TISInputSource? { TISCopyCurrentASCIICapableKeyboardLayoutInputSource()?.takeRetainedValue() }

    static func key(for letter: String, on layout: TISInputSource? = layout) -> Int? {
        ([kVK_ANSI_S] + Array(0..<50)).first { name(of: $0, on: layout) == letter }
    }

    /// What it says on a key, read from the keyboard layout. NSEvent's charactersIgnoringModifiers can return a control
    /// character (or a different letter) when Control is held, so we ask the layout directly with no modifiers.
    static func name(of key: Int, on layout: TISInputSource? = layout) -> String? {
        guard let layout, let raw = TISGetInputSourceProperty(layout, kTISPropertyUnicodeKeyLayoutData) else { return nil }
        let data = unsafeBitCast(CFDataGetBytePtr(unsafeBitCast(raw, to: CFData.self)), to: UnsafePointer<UCKeyboardLayout>.self)
        var deadKeys: UInt32 = 0
        var chars = [UniChar](repeating: 0, count: 4)
        var length = 0
        let status = UCKeyTranslate(data, UInt16(key), UInt16(kUCKeyActionDisplay), 0,
                                    UInt32(LMGetKbdType()), OptionBits(kUCKeyTranslateNoDeadKeysBit),
                                    &deadKeys, chars.count, &length, &chars)
        guard status == noErr, length > 0 else { return nil }
        let text = String(utf16CodeUnits: chars, count: length).uppercased()
        return text.unicodeScalars.allSatisfy { $0.value >= 0x20 } ? text : nil
    }

    /// The same with another key held down, for the picture a video shows: ⌃⌥⇧S. At least three of them,
    /// and ⌃ among them, since the apps use the others: ⌥⇧⌘S is Save for Web. nil when all four are in use already.
    var withOneMore: Shortcut? { held(max(3, modifiers.nonzeroBitCount + 1), [controlKey, shiftKey, optionKey, cmdKey]) }

    /// The same for the sound of a video, with ⌘ first: ⌃⌥⌘S. With all four when the picture has that one.
    var forSound: Shortcut? {
        [max(3, modifiers.nonzeroBitCount + 1), 4].lazy.compactMap { held($0, [controlKey, cmdKey, optionKey, shiftKey]) }
            .first { $0 != withOneMore && $0 != self }
    }

    /// The one that copies the last run: the same keys with C, ⌃⌥C. ⌃ is always one of them, since ⌘C and ⌥⌘C are other
    /// apps'. With more keys when someone has chosen C for the first one.
    var forCopy: Shortcut? {
        let c = Shortcut(keyCode: UInt32(Shortcut.key(for: "C") ?? kVK_ANSI_C), modifiers: modifiers & UInt32(optionKey | shiftKey | cmdKey) | UInt32(controlKey), label: "C")
        return (max(2, c.modifiers.nonzeroBitCount)...4).lazy.compactMap { c.held($0, [optionKey, cmdKey, shiftKey]) }
            .first { ![self, withOneMore, forSound].contains($0) }
    }

    /// With this many modifier keys, the first of these that it doesn't have yet. nil when it has too many already.
    private func held(_ number: Int, _ order: [Int]) -> Shortcut? {
        var all = modifiers
        for key in order where all.nonzeroBitCount < number { all |= UInt32(key) }
        return all.nonzeroBitCount == number ? Shortcut(keyCode: keyCode, modifiers: all, label: label) : nil
    }

    /// For a menu.
    var flags: NSEvent.ModifierFlags {
        let known: [(Int, NSEvent.ModifierFlags)] = [(controlKey, .control), (optionKey, .option), (shiftKey, .shift), (cmdKey, .command)]
        return known.reduce(into: []) { if modifiers & UInt32($1.0) != 0 { $0.insert($1.1) } }
    }

    var display: String {
        var text = ""
        if modifiers & UInt32(controlKey) != 0 { text += "⌃" }
        if modifiers & UInt32(optionKey) != 0 { text += "⌥" }
        if modifiers & UInt32(shiftKey) != 0 { text += "⇧" }
        if modifiers & UInt32(cmdKey) != 0 { text += "⌘" }
        return text + label
    }

    /// Each key on its own, with the name printed on it: ⌃ control, ⌥ option, S.
    var keys: [(symbol: String, name: String?)] {
        let modifiers = [(controlKey, "⌃", "control"), (optionKey, "⌥", "option"), (shiftKey, "⇧", "shift"),
                         (cmdKey, "⌘", "command")].filter { self.modifiers & UInt32($0.0) != 0 }
        return modifiers.map { ($0.1, $0.2) } + [(label, nil)]
    }
}

/// Settings, stored in ~/Library/Application Support/Grabbit/config.json.
/// save.py reads the same file, so keep the names in step with it.
final class Config {
    static let supportFolder = FileManager.default.homeDirectoryForCurrentUser
        .appendingPathComponent("Library/Application Support/Grabbit")
    private let file: URL
    static let defaultFolder = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Documents/Grabbit")
    static let shared = Config(file: supportFolder.appendingPathComponent("config.json"))

    private var folderChanged = false
    /// Setting a folder also puts it first in recentFolders, for the Save To menu.
    var folder: URL? {
        didSet {
            folderChanged = true
            if let folder { remember(folder) }
        }
    }
    /// Folders saved to lately, newest first, at most maxRecentFolders. The current one included.
    var recentFolders: [URL] = []
    static let maxRecentFolders = 8
    /// Put what is saved in a folder for its kind, in the save folder.
    var sort = false { didSet { if sort { sortedBefore = sortedBefore ?? [] } } }
    /// The kinds, as save.py calls them and as their folders are called.
    static let kinds = [(name: "pictures", folder: "Pictures"), (name: "videos", folder: "Videos"), (name: "sounds", folder: "Sounds"),
                        (name: "graphics", folder: "Graphics")]
    /// The folders someone chose instead, by kind. These are the same whatever Save To says.
    var sortFolders: [String: URL] = [:] {
        didSet {
            let left = oldValue.values.filter { !sortFolders.values.contains($0) }
            if !left.isEmpty { sortedBefore = Array((left + (sortedBefore ?? []).filter { !left.contains($0) }).prefix(Config.maxRecentFolders)) }
        }
    }
    /// Those they had before, newest first. save.py looks there too, so nothing is saved twice. nil when nobody ever sorted.
    private(set) var sortedBefore: [URL]?
    /// How save.py names files: "date" (2026-12-21_Instagram_C0ffee_01.jpg), "date-account"
    /// (2026-12-21_@natgeo_Instagram_C0ffee_01.jpg) or "account-date" (@natgeo_2026-12-21_…).
    var naming = "date"
    var shortcut = Shortcut.standard
    /// The ones for a video's picture, its sound and copying the last run, which follow it. Off when another app needs the keys.
    var momentShortcut = true, soundShortcut = true, copyShortcut = true
    /// "compatible": H.264 up to 1080p, opens everywhere. "best": whatever the site offers.
    var quality = "compatible"
    /// WebP and AVIF pictures become JPEG or PNG, which every program opens.
    var commonPictures = true
    /// Write the caption, the photographer and the link in pictures and videos, as far as the page or post has them.
    var details = true
    /// Save every picture and video of a post. Off: only the one that was pointed at.
    var wholePosts = true
    var notifications = true
    /// Be one of the Macs in the number of those that use Grabbit. See Count.swift.
    var counted = true
    /// Put a new Grabbit in place by itself while nobody uses the Mac. See Updater.swift.
    var autoUpdate = true
    /// Use the login from this browser's cookies: "" (off), "chrome", "safari", "firefox", "brave",
    /// "edge", "vivaldi", "chromium". Off by default. macOS may ask for Keychain access once.
    var cookiesFrom = ""
    var setupDone = false

    /// The folder to save to. Falls back to ~/Documents/Grabbit until one is chosen.
    var saveFolder: URL { folder ?? Config.defaultFolder }

    /// Where new files of a kind go. A folder that isn't there now, like on a drive that was taken out, or is locked, isn't
    /// used. As in save.py.
    func folder(for kind: String) -> URL {
        guard sort, let name = Config.kinds.first(where: { $0.name == kind })?.folder else { return saveFolder }
        if let own = sortFolders[kind], state(of: own) == .fine { return own }
        return saveFolder.appendingPathComponent(name, isDirectory: true)
    }
    enum State { case fine, gone, locked }
    func state(of folder: URL) -> State {
        Disk.ask(folder) {
            var isFolder: ObjCBool = false
            guard FileManager.default.fileExists(atPath: folder.path, isDirectory: &isFolder), isFolder.boolValue else { return .gone }
            return FileManager.default.isWritableFile(atPath: folder.path) ? .fine : .locked
        } ?? .fine
    }

    init(file: URL) {
        self.file = file
        guard let data = try? Data(contentsOf: file),
              let json = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else { return }
        if let path = json["folder"] as? String, !path.isEmpty {
            folder = URL(fileURLWithPath: (path as NSString).expandingTildeInPath, isDirectory: true)
        }
        if let s = json["shortcut"] as? [String: Any], let code = s["keyCode"] as? Int,
           let modifiers = s["modifiers"] as? Int, let label = s["label"] as? String,
           let keyCode = UInt32(exactly: code), let flags = UInt32(exactly: modifiers) {
            shortcut = Shortcut(keyCode: keyCode, modifiers: flags, label: label)
        }
        momentShortcut = json["momentShortcut"] as? Bool ?? momentShortcut
        soundShortcut = json["soundShortcut"] as? Bool ?? soundShortcut
        copyShortcut = json["copyShortcut"] as? Bool ?? copyShortcut
        quality = json["quality"] as? String ?? quality
        commonPictures = json["commonPictures"] as? Bool ?? commonPictures
        details = json["details"] as? Bool ?? details
        wholePosts = json["wholePosts"] as? Bool ?? wholePosts
        notifications = json["notifications"] as? Bool ?? notifications
        counted = json["counted"] as? Bool ?? counted
        autoUpdate = json["autoUpdate"] as? Bool ?? autoUpdate
        cookiesFrom = json["cookiesFrom"] as? String ?? ""
        setupDone = json["setupDone"] as? Bool ?? false
        naming = json["naming"] as? String ?? naming
        sort = json["sort"] as? Bool ?? sort
        sortFolders = (json["sortFolders"] as? [String: Any] ?? [:]).compactMapValues { $0 as? String }.filter { !$0.value.isEmpty }
            .mapValues { URL(fileURLWithPath: ($0 as NSString).expandingTildeInPath, isDirectory: true) }
        sortedBefore = (json["sortedBefore"] as? [String])?.filter { !$0.isEmpty }.map { URL(fileURLWithPath: ($0 as NSString).expandingTildeInPath, isDirectory: true) }
            ?? (sort ? [] : nil)
        recentFolders = (json["recentFolders"] as? [String] ?? []).filter { !$0.isEmpty }
            .map { URL(fileURLWithPath: ($0 as NSString).expandingTildeInPath, isDirectory: true) }
        if let folder { remember(folder) }
        recentFolders = Array(recentFolders.prefix(Config.maxRecentFolders))
    }

    private func remember(_ url: URL) {
        recentFolders.removeAll { $0.standardized.path == url.standardized.path }
        recentFolders.insert(url, at: 0)
        recentFolders = Array(recentFolders.prefix(Config.maxRecentFolders))
    }

    /// Called when the settings couldn't be saved. They look changed, but save.py reads the file.
    var onFailure: () -> Void = {}

    /// false when it couldn't, and onFailure has said so.
    @discardableResult
    func save() -> Bool {
        // Keep keys this version doesn't know about.
        var json: [String: Any] = [:]
        do {
            let data = try Data(contentsOf: file)
            if let saved = try? JSONSerialization.jsonObject(with: data) as? [String: Any] {
                json = saved
            } else {
                try preserveInvalidFile(file)
            }
        } catch CocoaError.fileReadNoSuchFile {
            // First run.
        } catch {
            onFailure()
            return false
        }
        // The installer can choose a folder while the previous copy is still open.
        if !folderChanged, let path = json["folder"] as? String, !path.isEmpty, path != folder?.path {
            folder = URL(fileURLWithPath: (path as NSString).expandingTildeInPath, isDirectory: true)
        }
        if let folder { json["folder"] = folder.path }
        json["shortcut"] = ["keyCode": Int(shortcut.keyCode), "modifiers": Int(shortcut.modifiers), "label": shortcut.label]
        json["momentShortcut"] = momentShortcut
        json["soundShortcut"] = soundShortcut
        json["copyShortcut"] = copyShortcut
        json["quality"] = quality
        json["commonPictures"] = commonPictures
        json["details"] = details
        json["wholePosts"] = wholePosts
        json["notifications"] = notifications
        json["counted"] = counted
        json["autoUpdate"] = autoUpdate
        json["cookiesFrom"] = cookiesFrom
        json["setupDone"] = setupDone
        json["naming"] = naming
        json["sort"] = sort
        json["sortFolders"] = sortFolders.mapValues(\.path)
        if let sortedBefore { json["sortedBefore"] = sortedBefore.map(\.path) }
        json["recentFolders"] = recentFolders.map(\.path)
        try? FileManager.default.createDirectory(at: file.deletingLastPathComponent(), withIntermediateDirectories: true)
        if let data = try? JSONSerialization.data(withJSONObject: json, options: [.prettyPrinted, .sortedKeys]) {
            do {
                try data.write(to: file, options: .atomic)
                folderChanged = false
            } catch {
                onFailure()
                return false
            }
        }
        return true
    }
}

/// Keep the original if we can only recover part of a settings or history file.
func preserveInvalidFile(_ file: URL) throws {
    try FileManager.default.copyItem(at: file, to: file.appendingPathExtension("invalid-" + UUID().uuidString))
}
