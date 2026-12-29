import AppKit

/// A picture on a page, before anything is saved.
struct ShelfPicture: Hashable {
    /// What capture.js says about it, and save.py takes: <file>#<as shown>#<what the page says about it>.
    let entry: String
    /// The largest size the page tells of. nil when it doesn't.
    var width: Int?, height: Int?
}

/// The page the pictures are on, for as long as the window is open. Everything is called, and calls back, on the main queue.
protocol ShelfSource: AnyObject {
    /// Small copies of these, one by one as they come, in any order. nil for one that can't be shown.
    func small(_ entries: [String], each: @escaping (_ entry: String, _ picture: CGImage?) -> Void)
    /// Whether the page can be scrolled from here.
    var canScroll: Bool { get }
    /// The rabbit goes through the whole page, for those that load more on the way down. found: new pictures only, in the order
    /// the page has them. done: at the end, or when it's stopped, or when nothing more comes.
    func scroll(found: @escaping ([ShelfPicture]) -> Void, done: @escaping () -> Void)
    func stopScrolling()
    /// The window is closed. Nothing more is wanted.
    func close()
}

/// Save All Pictures on Page: every picture on the page in a grid, to pick from before anything is saved.
final class ShelfWindow: NSObject {
    /// done: the entries to save, in the order the page has them, or nil when nothing was wanted. Called once.
    func show(_ page: BrowserBridge.Page, from source: ShelfSource?, folder: String, done: @escaping ([String]?) -> Void) {
        let alert = page.question(folder: folder)
        ask(alert) { done($0 == .alertFirstButtonReturn ? page.links : nil) }
    }
}
