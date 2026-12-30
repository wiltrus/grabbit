// A Grabbit with nothing but the real Updater in it. Made into small apps by scripts/check-update.sh, which has a
// stand-in for GitHub. No window, no icon, no shortcuts, and a home folder of its own.
import AppKit

let place = Bundle.main.bundleURL.deletingLastPathComponent()
let plan = try JSONSerialization.jsonObject(with: Data(contentsOf: Bundle.main.url(forResource: "plan", withExtension: "json")!)) as! [String: Any]
if plan["broken"] as? Bool == true { exit(1) }
// `open` starts the new one without the old one's surroundings.
let home = (plan["home"] == nil ? place.appendingPathComponent("home") : place.deletingLastPathComponent()).path
if ProcessInfo.processInfo.environment["CFFIXED_USER_HOME"] != home {
    setenv("CFFIXED_USER_HOME", home, 1)
    var arguments = CommandLine.arguments.map { strdup($0) } + [nil]
    execv(Bundle.main.executablePath!, &arguments)
}
if CommandLine.arguments.count == 4, CommandLine.arguments[1] == "--swap" {
    exit(renamex_np(CommandLine.arguments[2], CommandLine.arguments[3], UInt32(RENAME_SWAP)) == 0 ? 0 : 1)
}

if let slow = plan["slow"] as? Double { Thread.sleep(forTimeInterval: slow) }

func note(_ text: String) {
    let log = place.appendingPathComponent("log.txt")
    let before = (try? String(contentsOf: log, encoding: .utf8)) ?? ""
    try? (before + "\(UpdateFiles.current) \(text)\n").write(to: log, atomically: true, encoding: .utf8)
}
func there(_ name: String) -> Bool { FileManager.default.fileExists(atPath: place.appendingPathComponent(name).path) }

let app = NSApplication.shared
app.setActivationPolicy(.prohibited)
// What would be shown is only noted.
func instead(of name: String, in type: AnyClass, _ block: Any) {
    method_setImplementation(class_getInstanceMethod(type, NSSelectorFromString(name))!, imp_implementationWithBlock(block))
}
let answers: @convention(block) (NSAlert) -> Int = { note("asks " + $0.messageText); return NSApplication.ModalResponse.alertFirstButtonReturn.rawValue }
let opens: @convention(block) (NSWorkspace, URL) -> Bool = {
    note("opens " + $1.lastPathComponent)
    return (try? FileManager.default.removeItem(at: $1.deletingLastPathComponent())) != nil
}
instead(of: "runModal", in: NSAlert.self, answers)
instead(of: "openURL:", in: NSWorkspace.self, opens)
// The script that swaps the copies says it with this, also after this app is gone.
UpdateFiles.teller = plan["teller"] as! String
UpdateFiles.api = URL(string: plan["github"] as! String + "latest")!
UpdateFiles.downloads = URL(string: plan["github"] as! String + "download/")!
note("started")
if let crash = plan["crash"] as? Double { DispatchQueue.main.asyncAfter(deadline: .now() + crash) { kill(getpid(), SIGKILL) } }
if let quits = plan["quits"] as? Double { DispatchQueue.main.asyncAfter(deadline: .now() + quits) { NSApp.terminate(nil) } }
DispatchQueue.main.async {
    let updater = Updater.shared
    updater.idle = { there("at-the-mac") ? 0 : 3600 }
    updater.busy = { there("saving") }
    if let patience = plan["patience"] as? Double { updater.patience = patience }
    updater.changed = { title, progress in
        try? title.write(to: place.appendingPathComponent("menu.txt"), atomically: true, encoding: .utf8)
        if let progress { note("says " + progress) }
    }
    // The folder for the new copy is made right before its disk image is opened.
    if plan["leaves"] as? Bool == true {
        Timer.scheduledTimer(withTimeInterval: 0.02, repeats: true) { _ in
            let names = (try? FileManager.default.contentsOfDirectory(atPath: place.path)) ?? []
            if names.contains(where: { $0.hasPrefix(".grabbit-") }) { NSApp.terminate(nil) }
        }
    }
    updater.start(after: 0.5, every: 1, pause: 0.3)
    Timer.scheduledTimer(withTimeInterval: 0.2, repeats: true) { if there("wanted") { $0.invalidate(); updater.fromNotification() } }
    if plan["hurry"] as? Bool == true { DispatchQueue.main.asyncAfter(deadline: .now() + 4) { updater.performUpdate() } }
}
app.run()
