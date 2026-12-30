// Checks what the menu and the icon say while several downloads are on their way. Built and run by scripts/check-engine.sh, with
// show() and what goes with it cut out of the app's main.swift. The icon isn't in the menu bar, so nothing shows.
import AppKit

_ = NSApplication.shared
struct Item { let button: NSButton? = NSButton() }
let item = Item(), rabbit = MenuBarRabbit(button: nil, rabbit: NSImage(size: NSSize(width: 9, height: 9)))
struct Downloads { let queue = EngineQueue(); var jobs: [EngineJob] { queue.jobs } }
let actions = Downloads()
var topLine = TopLine(), status: String?
func refreshStatus() {}
Config.shared.notifications = false  // There is no notification center without an app.

func check(_ ok: Bool, _ what: String) {
    print(ok ? "ok" : "FAIL", what)
    if !ok { exit(1) }
}
func wait(_ seconds: Double) { RunLoop.main.run(until: Date().addingTimeInterval(seconds)) }
func said() -> [String?] { [status, item.button?.toolTip, item.button?.accessibilityValue() as? String] }

// A film is converted, which it says once, and a picture is saved meanwhile.
let film = EngineJob(), picture = EngineJob()
actions.queue.add(film) {}
film.stage = "convert"
showProgress()
let converting = actions.queue.message
check(said() == [converting, converting, converting], "a film that is converted says so: \(said())")
actions.queue.add(picture) {}
actions.queue.finished(picture)
show("Saved 1 picture.", .saved)
check(said() == Array(repeating: "Saved 1 picture.", count: 3), "then a picture is saved: \(said())")
wait(5.3)
check(said() == [converting, converting, converting] && rabbit.mark == .busy(nil), "and the film has the word again: \(said())")

// What failed waits until someone has read it, and doesn't go while they do.
show("It isn't there.", .failed)
topLine.opened()
wait(10.3)
check(status == "It isn't there.", "what failed isn't taken away from someone who reads it: \(said())")
if topLine.closed() { moveOn() }
check(said() == [converting, converting, converting], "and then it's about the film: \(said())")
actions.queue.finished(film)
show("Saved 1 video.", .saved)
wait(5.3)
check(said() == [nil, nil, nil] && rabbit.mark == .none, "with nothing on its way, nothing is said: \(said())")
