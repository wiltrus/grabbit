import AppKit
import UserNotifications

/// macOS notifications. Clicking a "saved" notification shows the file in Finder.
final class Notifier: NSObject, UNUserNotificationCenterDelegate {
    static let shared = Notifier()
    /// When a notification was last clicked. macOS then also tells Grabbit it was opened again, which is not
    /// someone asking for Settings. Only used on the main queue.
    private(set) var clicked = Date.distantPast
    private var center: UNUserNotificationCenter { UNUserNotificationCenter.current() }

    func setup() {
        center.delegate = self
        let show = UNNotificationAction(identifier: "show", title: "Show in Finder", options: [.foreground])
        let open = UNNotificationAction(identifier: "open", title: "Open Post", options: [.foreground])
        let update = UNNotificationAction(identifier: "update", title: "Update", options: [.foreground])
        center.setNotificationCategories([
            UNNotificationCategory(identifier: "update", actions: [update], intentIdentifiers: []),
            UNNotificationCategory(identifier: "saved", actions: [show], intentIdentifiers: []),
            UNNotificationCategory(identifier: "failed", actions: [open], intentIdentifiers: []),
        ])
        center.requestAuthorization(options: [.alert, .sound]) { _, _ in }
    }

    func saved(_ message: String, files: [String], title: String? = nil) {
        post(title: title ?? "Grabbed", body: message, category: "saved", info: ["files": files])
    }

    /// title is the rabbit's joke, if there is one. The body always says plainly what happened.
    func failed(_ message: String, link: String?, title: String? = nil) {
        var info: [String: Any] = [:]
        if Notifier.page(link) != nil { info["link"] = link }
        // Without a link there's no post to open, so no button for it.
        post(title: title ?? "No luck this time", body: message, category: info.isEmpty ? "failed-no-link" : "failed", info: info)
    }

    /// What Open Post opens. In Safari the page could have put anything there, like an app on this Mac or a network drive.
    static func page(_ link: String?) -> URL? {
        link.flatMap { URL(string: $0) }.flatMap { ["http", "https"].contains($0.scheme?.lowercased() ?? "") ? $0 : nil }
    }

    func ready(_ version: String) {
        post(title: "Grabbit \(version) is ready", body: "Click to update and restart Grabbit.", category: "update", info: [:])
    }

    func updated(_ version: String) {
        post(title: "Grabbit updated to \(version)", body: "", category: "", info: [:])
    }

    static func reloadAdvice(_ browsers: [String]) -> String {
        "The extension in \(browsers.listed) is old. Click the round arrow on Grabbit on the browser’s extensions page."
    }

    /// Said even when notifications about grabs are off: until then, the browser goes on with old code.
    func reload(_ browsers: [String]) {
        post(title: "One click left to update Grabbit", body: Notifier.reloadAdvice(browsers) + " Click here to open it.",
             category: "", info: ["browser": browsers.first ?? ""])
    }

    /// How to say something without a notification.
    var instead: (String) -> Void = { _ in }

    /// macOS shows none of Grabbit's notifications before someone has allowed them. Its question is easy to miss, and one
    /// that nobody has answered counts as a no, also the next time Grabbit opens. Then the first grab that doesn't work
    /// would only be a small ! in the menu bar. Not for those who have turned notifications off in Grabbit.
    func unheard(_ message: String) {
        guard Config.shared.notifications else { return }
        center.getNotificationSettings { [self] settings in
            guard ![.authorized, .provisional].contains(settings.authorizationStatus) else { return }
            DispatchQueue.main.async { self.instead(message) }
        }
    }

    /// True when macOS holds back Grabbit's notifications: someone has said no, or not answered its question yet. It tells both the same way.
    func blocked(_ done: @escaping (Bool) -> Void) {
        center.getNotificationSettings { settings in
            let blocked = settings.authorizationStatus == .denied
            DispatchQueue.main.async { done(blocked) }
        }
    }

    private func post(title: String, body: String, category: String, info: [String: Any]) {
        guard category == "update" || category.isEmpty || Config.shared.notifications else { return }
        let content = UNMutableNotificationContent()
        content.title = title
        content.body = body
        content.categoryIdentifier = category
        content.userInfo = info
        center.add(UNNotificationRequest(identifier: UUID().uuidString, content: content, trigger: nil))
    }

    func userNotificationCenter(_ center: UNUserNotificationCenter, willPresent notification: UNNotification,
                                withCompletionHandler done: @escaping (UNNotificationPresentationOptions) -> Void) {
        done([.banner])
    }

    func userNotificationCenter(_ center: UNUserNotificationCenter, didReceive response: UNNotificationResponse,
                                withCompletionHandler done: @escaping () -> Void) {
        if Thread.isMainThread { clicked = Date() } else { DispatchQueue.main.sync { clicked = Date() } }
        let info = response.notification.request.content.userInfo
        if response.notification.request.content.categoryIdentifier == "update",
           [UNNotificationDefaultActionIdentifier, "update"].contains(response.actionIdentifier) {
            DispatchQueue.main.async { Updater.shared.fromNotification() }
        } else if let browser = info["browser"] as? String {
            DispatchQueue.main.async { BrowserBridge.openExtensionsPage(browser) }
        } else if let files = info["files"] as? [String], !files.isEmpty {
            Disk.find(files.map { URL(fileURLWithPath: $0, isDirectory: false) }) {
                if !$0.isEmpty { NSWorkspace.shared.activateFileViewerSelecting($0) }
            }
        } else if let url = Notifier.page(info["link"] as? String) {
            NSWorkspace.shared.open(url)
        }
        done()
    }
}
