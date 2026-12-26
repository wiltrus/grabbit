import Carbon

/// A global hotkey. Registering a new shortcut replaces the old one.
final class Hotkey {
    /// The one that saves what is under the pointer.
    static let grab = Hotkey(1)
    /// The same with one more key held down: only the picture a video shows.
    static let moment = Hotkey(2)

    private let id: UInt32
    private var ref: EventHotKeyRef?
    private var current: Shortcut?
    private static var installed = false
    var onPress: () -> Void = {}

    private init(_ id: UInt32) { self.id = id }

    /// Lets go of the shortcut, for other apps.
    func release() {
        if let old = ref { UnregisterEventHotKey(old) }
        ref = nil
        current = nil
    }

    /// Returns noErr, or the error from macOS (for example when another app owns the shortcut).
    @discardableResult
    func register(_ shortcut: Shortcut) -> OSStatus {
        // Registering the shortcut Grabbit already holds fails as "already used". It isn't, by anyone else.
        if ref != nil, current?.keyCode == shortcut.keyCode, current?.modifiers == shortcut.modifiers {
            return noErr
        }
        if !Hotkey.installed {
            var event = EventTypeSpec(eventClass: OSType(kEventClassKeyboard), eventKind: UInt32(kEventHotKeyPressed))
            let status = InstallEventHandler(GetApplicationEventTarget(), { _, event, _ in
                var pressed = EventHotKeyID()
                GetEventParameter(event, EventParamName(kEventParamDirectObject), EventParamType(typeEventHotKeyID), nil,
                                  MemoryLayout<EventHotKeyID>.size, nil, &pressed)
                (pressed.id == Hotkey.moment.id ? Hotkey.moment : Hotkey.grab).onPress()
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
            current = shortcut
        }
        return status
    }
}
