import Carbon

/// A global hotkey. Registering a new shortcut replaces the old one.
final class Hotkey {
    /// The one that saves what is under the pointer.
    static let grab = Hotkey(1)
    /// The same with one more key held down: only the picture a video shows.
    static let moment = Hotkey(2)
    /// And with another one: only the sound of a video.
    static let sound = Hotkey(3)
    /// Copies what was grabbed in the last run.
    static let copy = Hotkey(4)

    private let id: UInt32
    private var ref: EventHotKeyRef?
    /// The keys it has now, if macOS gave it any.
    private(set) var held: Shortcut?
    private static var installed = false
    var onPress: () -> Void = {}

    private init(_ id: UInt32) { self.id = id }

    /// The other shortcuts follow the first one. One that is turned off in Settings isn't taken at all.
    static func registerOthers(_ config: Config = .shared) {
        // Both let go first. The new one for the picture can be what the sound had.
        releaseOthers()
        if config.momentShortcut, let keys = config.shortcut.withOneMore { moment.register(keys) }
        if config.soundShortcut, let keys = config.shortcut.forSound { sound.register(keys) }
        if config.copyShortcut, let keys = config.shortcut.forCopy { copy.register(keys) }
    }
    static func releaseOthers() { [moment, sound, copy].forEach { $0.release() } }

    /// Lets go of the shortcut, for other apps.
    func release() {
        if let old = ref { UnregisterEventHotKey(old) }
        ref = nil
        held = nil
    }

    /// Returns noErr, or the error from macOS. It doesn't say when another app has the same shortcut: both get it.
    @discardableResult
    func register(_ shortcut: Shortcut) -> OSStatus {
        // Registering the shortcut Grabbit already holds fails as "already used". It isn't, by anyone else.
        if ref != nil, held?.keyCode == shortcut.keyCode, held?.modifiers == shortcut.modifiers {
            return noErr
        }
        if !Hotkey.installed {
            var event = EventTypeSpec(eventClass: OSType(kEventClassKeyboard), eventKind: UInt32(kEventHotKeyPressed))
            let status = InstallEventHandler(GetApplicationEventTarget(), { _, event, _ in
                var pressed = EventHotKeyID()
                GetEventParameter(event, EventParamName(kEventParamDirectObject), EventParamType(typeEventHotKeyID), nil,
                                  MemoryLayout<EventHotKeyID>.size, nil, &pressed)
                ([Hotkey.moment, Hotkey.sound, Hotkey.copy].first { $0.id == pressed.id } ?? Hotkey.grab).onPress()
                return noErr
            }, 1, &event, nil, nil)
            if status != noErr { return status }
            Hotkey.installed = true
        }
        var next: EventHotKeyRef?
        let status = RegisterEventHotKey(shortcut.keyCode, shortcut.modifiers,
                                         EventHotKeyID(signature: 0x47524142, id: id),
                                         GetApplicationEventTarget(), 0, &next)
        if status == noErr {
            if let old = ref { UnregisterEventHotKey(old) }
            ref = next
            held = shortcut
        }
        return status
    }
}
