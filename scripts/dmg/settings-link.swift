// Makes the icon in the disk image that opens System Settings at Security, where Open Anyway is.
//   settings-link <file.inetloc>
// The file is what you get by dragging a link to the desktop: an address, and nothing that runs. macOS 13 to 26
// open it straight away, and 27 asks once first. It finds the place even when System Settings is open on another
// page. A link to macOS's own Security.prefPane doesn't: then System Settings stays on the page it was on.
import AppKit
let file = URL(fileURLWithPath: CommandLine.arguments[1])
let address = "x-apple.systempreferences:com.apple.settings.PrivacySecurity.extension?Security"
try PropertyListSerialization.data(fromPropertyList: ["URL": address], format: .xml, options: 0).write(to: file)

/// A black gear on a white tile, like the logo's own black and white. Drawn on a 1024-point square.
func draw() {
    let tile = NSBezierPath(roundedRect: NSRect(x: 100, y: 100, width: 824, height: 824), xRadius: 186, yRadius: 186)
    NSGraphicsContext.saveGraphicsState()
    let shadow = NSShadow()
    shadow.shadowColor = .black.withAlphaComponent(0.25)
    shadow.shadowBlurRadius = 24
    shadow.shadowOffset = NSSize(width: 0, height: -10)
    shadow.set()
    NSColor.white.setFill()
    tile.fill()
    NSGraphicsContext.restoreGraphicsState()
    let ink = NSColor(white: 0.067, alpha: 1), teeth = 8
    ink.set()
    NSBezierPath(ovalIn: NSRect(x: 512 - 210, y: 512 - 210, width: 420, height: 420)).fill()
    for tooth in 0..<teeth {
        let path = NSBezierPath()
        path.move(to: NSPoint(x: -58, y: 170))
        path.line(to: NSPoint(x: -38, y: 262))
        path.line(to: NSPoint(x: 38, y: 262))
        path.line(to: NSPoint(x: 58, y: 170))
        path.close()
        path.lineWidth = 26
        path.lineJoinStyle = .round
        var turn = AffineTransform(translationByX: 512, byY: 512)
        turn.rotate(byDegrees: 360 / CGFloat(teeth) * CGFloat(tooth))
        path.transform(using: turn)
        path.fill()
        path.stroke()
    }
    NSColor.white.setFill()
    NSBezierPath(ovalIn: NSRect(x: 512 - 88, y: 512 - 88, width: 176, height: 176)).fill()
}

let icon = NSImage(size: NSSize(width: 512, height: 512))
for pixels in [32, 64, 128, 256, 512] {
    let picture = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: pixels, pixelsHigh: pixels, bitsPerSample: 8,
                                   samplesPerPixel: 4, hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB,
                                   bytesPerRow: 0, bitsPerPixel: 0)!
    NSGraphicsContext.saveGraphicsState()
    NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: picture)
    NSGraphicsContext.current!.cgContext.scaleBy(x: CGFloat(pixels) / 1024, y: CGFloat(pixels) / 1024)
    draw()
    NSGraphicsContext.restoreGraphicsState()
    picture.size = NSSize(width: pixels, height: pixels)
    icon.addRepresentation(picture)
}
guard NSWorkspace.shared.setIcon(icon, forFile: file.path) else {
    FileHandle.standardError.write(Data("Couldn't set the icon on \(file.path)\n".utf8))
    exit(1)
}
// The name in the window is "Privacy & Security", as in System Settings.
try (file as NSURL).setResourceValue(true, forKey: .hasHiddenExtensionKey)
