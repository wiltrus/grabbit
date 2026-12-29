import AppKit
import ServiceManagement

/// Whether the Mac opens Grabbit at login. For Settings and the welcome window.
enum LoginItem {
    static var isOn: Bool { SMAppService.mainApp.status == .enabled || (try? left())?.isEmpty == false }

    static func set(_ on: Bool) throws {
        guard on != isOn else { return }
        if on { return try SMAppService.mainApp.register() }
        let old = Result { try left(remove: true) }
        if SMAppService.mainApp.status == .enabled { try SMAppService.mainApp.unregister() }
        if isOn { try old.get() }  // One that couldn't be taken off the old list matters when it still opens Grabbit.
    }

    /// macOS 13 and 14 have a line for each signature Grabbit was turned on with. The one from before 1.0 still opens it, but
    /// it isn't the new one's to ask about or turn off. The old list of login items has them all. It gives back where they point.
    /// macOS 26 has one line for them all.
    @discardableResult
    private static func left(remove: Bool = false) throws -> [URL] {
        guard let list = LSSharedFileListCreate(nil, kLSSharedFileListSessionLoginItems.takeUnretainedValue(), nil)?.takeRetainedValue(),
              let items = LSSharedFileListCopySnapshot(list, nil)?.takeRetainedValue() as? [LSSharedFileListItem] else { return [] }
        return try items.compactMap { item in
            let quiet = UInt32(kLSSharedFileListNoUserInteraction | kLSSharedFileListDoNotMountVolumes)
            guard let url = LSSharedFileListItemCopyResolvedURL(item, quiet, nil)?.takeRetainedValue() as URL?,
                  url.standardizedFileURL.path == Bundle.main.bundleURL.standardizedFileURL.path else { return nil }
            if remove, LSSharedFileListItemRemove(list, item) != noErr { throw CocoaError(.featureUnsupported) }
            return url
        }
    }
}
