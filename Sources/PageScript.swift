import AppKit

/// What the pointer is on, in a browser without Grabbit's extension. Safari, Chrome and the browsers built on it can run
/// a script in the page when another app asks, and this gives them the extension's own. They only do it for those who
/// have turned on "Allow JavaScript from Apple Events". It is off from the start, and no app can turn it on.
///
/// Never asks for anything: without permission to control the browser, it doesn't try.
enum PageScript {
    /// Calls back on the main queue. nil when the browser won't, or not in time. Then all is as it was without this.
    static func ask(_ bundleID: String, moment: Bool, within seconds: TimeInterval, done: @escaping (BrowserBridge.Outcome?) -> Void) {
        let all = NSRunningApplication.runningApplications(withBundleIdentifier: bundleID)
        guard let family = BrowserBridge.browser(bundleID)?.family, family != .firefox,
              // Another copy can be running without a window.
              let app = all.first(where: \.isActive) ?? (all.count == 1 ? all[0] : nil) else { return done(nil) }
        // Safari tells the page when the pointer goes into a player.
        let place = family == .chromium ? Lookout.window(of: bundleID).map(spot) : nil
        DispatchQueue.global(qos: .userInitiated).async {
            let outcome = script(place: place, moment: moment)
                .flatMap { run($0, in: app.processIdentifier, family, within: seconds) }.flatMap { read($0, family, moment: moment) }
            DispatchQueue.main.async { done(outcome) }
        }
    }

    /// The text the script gives back. Waits for it, so never on the main queue.
    static func run(_ script: String, in app: pid_t, _ family: BrowserBridge.Family, within seconds: TimeInterval) -> String? {
        let target = NSAppleEventDescriptor(processIdentifier: app)
        guard allowed(target) else { return nil }
        let reply = try? event(script, to: target, family).sendEvent(options: [.waitForReply, .neverInteract], timeout: seconds)
        return reply?.paramDescriptor(forKeyword: keyDirectObject)?.stringValue
    }

    /// Whether macOS lets Grabbit control the browser. Only looks. The question itself comes with BrowserBridge.page().
    private static func allowed(_ target: NSAppleEventDescriptor) -> Bool {
        guard let aim = target.aeDesc else { return false }
        return AEDeterminePermissionToAutomateTarget(aim, typeWildCard, typeWildCard, false) == noErr
    }

    /// The pointer and the window it's in, for grabbitAlone() in capture.js.
    private static func spot(in window: Lookout.Window) -> String {
        let at = NSScreen.place(NSEvent.mouseLocation)
        let dots = NSScreen.screens.first { $0.frame.contains(NSEvent.mouseLocation) }?.backingScaleFactor ?? 2
        return "[[\(at.x), \(at.y)], [\(Lookout.numbers(window.frame))], \(dots)]"
    }

    /// The scripts of the extension that is in the app. In a function, so the next time can use the same names.
    static func script(place: String?, moment: Bool, from folder: String? = Bundle.main.resourcePath) -> String? {
        guard let folder = folder.map({ $0 + "/extension/generated/" }), let core = try? String(contentsOfFile: folder + "core.js", encoding: .utf8),
              let sites = try? String(contentsOfFile: folder + "sites.js", encoding: .utf8) else { return nil }
        let marked = Config.shared.wholePosts ? "" : ".map((site) => ({ ...site, alone: true }))"  // See captureText().
        return "(() => {\n\(core)\n\(sites)\nreturn grabbitAlone(GRABBIT_SITES\(marked), \(place ?? "null"), \(moment))\n})()"
    }

    /// What grabbitAlone() answered.
    static func read(_ text: String, _ family: BrowserBridge.Family, moment: Bool) -> BrowserBridge.Outcome? {
        guard let answer = try? JSONSerialization.jsonObject(with: Data(text.utf8)) as? [String: Any],
              let found = answer["link"] as? String else { return nil }
        // Only the link. In Safari the page could have put anything there.
        if let link = BrowserBridge.link(in: ["link": found]) { return BrowserBridge.found(link, grab: "") }
        // The video can be in a player that only the extension can look into. And Safari still gives the page that is open.
        return moment || family == .safari ? nil : .nothing(page: answer["page"] as? String, seen: answer["seen"] as? String)
    }

    /// tell active tab of front window to execute javascript …, or in Safari: do JavaScript … in current tab of front window
    private static func event(_ script: String, to target: NSAppleEventDescriptor, _ family: BrowserBridge.Family) -> NSAppleEventDescriptor {
        let safari = family == .safari
        let event = NSAppleEventDescriptor(eventClass: code(safari ? "sfri" : "CrSu"), eventID: code(safari ? "dojs" : "ExJa"),
                                           targetDescriptor: target, returnID: AEReturnID(kAutoGenerateReturnID),
                                           transactionID: AETransactionID(kAnyTransactionID))
        let window = part(OSType(cWindow), formAbsolutePosition, .init(int32: 1), of: .null())
        let tab = part(OSType(cProperty), formPropertyID, .init(typeCode: code(safari ? "cTab" : "acTa")), of: window)
        event.setParam(safari ? .init(string: script) : tab, forKeyword: keyDirectObject)
        event.setParam(safari ? tab : .init(string: script), forKeyword: code(safari ? "dcnm" : "JvSc"))
        return event
    }

    private static func part(_ kind: OSType, _ form: Int, _ which: NSAppleEventDescriptor, of whole: NSAppleEventDescriptor) -> NSAppleEventDescriptor {
        let part = NSAppleEventDescriptor.record()
        part.setDescriptor(.init(typeCode: kind), forKeyword: AEKeyword(keyAEDesiredClass))
        part.setDescriptor(.init(enumCode: OSType(form)), forKeyword: AEKeyword(keyAEKeyForm))
        part.setDescriptor(which, forKeyword: AEKeyword(keyAEKeyData))
        part.setDescriptor(whole, forKeyword: AEKeyword(keyAEContainer))
        return part.coerce(toDescriptorType: DescType(typeObjectSpecifier)) ?? part
    }

    private static func code(_ four: String) -> FourCharCode { four.utf8.reduce(0) { $0 << 8 | FourCharCode($1) } }
}
