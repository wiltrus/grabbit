// Draws background.html into the picture for the disk image, without showing a window.
//   render-background <background.html> <picture.png>
// The picture is at least 1320 x 1040 pixels. build-dmg.sh scales it to the two sizes the window needs.
import WebKit
let html = URL(fileURLWithPath: CommandLine.arguments[1])
let output = URL(fileURLWithPath: CommandLine.arguments[2])
let size = NSRect(x: 0, y: 0, width: 660, height: 520)
final class Renderer: NSObject, WKNavigationDelegate {
    let view = WKWebView(frame: size)
    let window = NSWindow(contentRect: size, styleMask: .borderless, backing: .buffered, defer: false)
    func start() {
        window.contentView = view
        view.navigationDelegate = self
        view.loadFileURL(html, allowingReadAccessTo: html.deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent())
    }
    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        Task { @MainActor in
            let shot = WKSnapshotConfiguration()
            shot.afterScreenUpdates = true
            shot.snapshotWidth = 1320
            let image = try await view.takeSnapshot(configuration: shot)
            let png = NSBitmapImageRep(data: image.tiffRepresentation!)!.representation(using: .png, properties: [:])!
            try png.write(to: output)
            exit(0)
        }
    }
}
NSApplication.shared.setActivationPolicy(.prohibited)
let renderer = Renderer()
renderer.start()
NSApplication.shared.run()
