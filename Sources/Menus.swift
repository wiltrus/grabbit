import AppKit

/// How long what Grabbit said stays at the top of the menu. Why something failed waits there until someone has opened
/// the menu, since it may not be said anywhere else. And nothing goes away while someone is reading it.
struct TopLine {
    private(set) var said = 0
    private var seen = 0, reading = false, waits = false

    /// Something new. The number is for `timeUp`.
    mutating func say() -> Int {
        said += 1
        waits = false
        return said
    }

    /// It has been there for as long as it needs to. True when it can go now.
    mutating func timeUp(_ number: Int, keep: Bool) -> Bool {
        waits = reading || keep && seen < number
        return !waits
    }

    mutating func opened() { (seen, reading) = (said, true) }

    /// True when what waited has been read, and can go.
    mutating func closed() -> Bool {
        (seen, reading) = (said, false)
        defer { waits = false }
        return waits
    }
}

/// The words in the menu-bar menu, and its Save To and Recent submenus, rebuilt each time one opens.
enum Menus {
    /// The top line of the menu. A long message wraps, so it never makes the whole menu wide.
    static func setStatus(_ item: NSMenuItem, _ message: String) {
        let font = NSFont.menuFont(ofSize: 0)
        let lines = wrapped(message, font: font, width: 300)
        item.title = message
        // Its own view, because the system fades a line that can't be clicked until it's hard to read.
        let label = item.view?.subviews.first as? NSTextField ?? NSTextField(labelWithString: "")
        label.stringValue = lines.joined(separator: "\n")
        label.font = font
        label.textColor = .secondaryLabelColor
        label.sizeToFit()
        var inset: CGFloat = 14
        if #available(macOS 26, *) { inset = 16 }  // Where the other items' text starts. A label has 2 of its own.
        label.setFrameOrigin(NSPoint(x: inset - 2, y: 3))
        let view = item.view ?? NSView()
        view.setFrameSize(NSSize(width: label.frame.maxX + inset, height: label.frame.height + 6))
        if label.superview == nil { view.addSubview(label) }
        item.view = view
    }

    /// Shows the keys an item has, or none.
    static func setKeys(_ item: NSMenuItem, _ shortcut: Shortcut?) {
        // Only a letter or a number looks right here. The others are told about in Settings.
        item.keyEquivalent = shortcut?.label.count == 1 ? shortcut!.label.lowercased() : ""
        item.keyEquivalentModifierMask = shortcut?.flags ?? []
    }

    /// Gives back Check for Updates, which tells how it goes.
    static func fillHelp(_ menu: NSMenu, target: AnyObject, news: Selector, guide: Selector, bug: Selector, idea: Selector, update: Selector) -> NSMenuItem {
        menu.addItem(withTitle: "Grabbit " + UpdateFiles.current, action: nil, keyEquivalent: "").isEnabled = false
        menu.addItem(.separator())
        for (title, action) in [("What’s New…", news), ("Grabbit Guide", guide), ("Report a Bug…", bug), ("Suggest an Idea…", idea)] {
            menu.addItem(withTitle: title, action: action, keyEquivalent: "").target = target
        }
        menu.addItem(.separator())
        return menu.addItem(withTitle: "Check for Updates…", action: update, keyEquivalent: "")
    }

    /// A word over the items it goes with. macOS 13 has no headings, so there it's a line that can't be clicked.
    static func heading(_ title: String) -> NSMenuItem {
        if #available(macOS 14, *) { return .sectionHeader(title: title) }
        let item = NSMenuItem(title: title, action: nil, keyEquivalent: "")
        item.attributedTitle = NSAttributedString(string: title, attributes: [.font: NSFont.systemFont(ofSize: 11, weight: .semibold)])
        item.isEnabled = false
        return item
    }

    static func wrapped(_ message: String, font: NSFont, width: CGFloat) -> [String] {
        var lines: [String] = []
        for word in message.split(separator: " ") {
            let longer = (lines.last.map { $0 + " " } ?? "") + word
            if !lines.isEmpty, (longer as NSString).size(withAttributes: [.font: font]).width <= width {
                lines[lines.count - 1] = longer
            } else { lines.append(String(word)) }
        }
        return lines
    }

    /// Never seen, since Grabbit has no menu bar of its own, but it makes the usual keys work in
    /// Grabbit's windows: ⌘W, ⌘F, ⌘Z, and copy and paste in the search field.
    static func windowKeys(settings: Selector, target: AnyObject) -> NSMenu {
        let bar = NSMenu()
        func add(_ title: String, _ items: [(String, Selector, String)]) -> NSMenu {
            let menu = NSMenu(title: title)
            for (title, action, key) in items { menu.addItem(withTitle: title, action: action, keyEquivalent: key) }
            bar.addItem(withTitle: title, action: nil, keyEquivalent: "").submenu = menu
            return menu
        }
        add("Grabbit", [("Settings…", settings, ",")]).items.first?.target = target
        _ = add("Edit", [
            ("Undo", Selector(("undo:")), "z"), ("Redo", Selector(("redo:")), "Z"),
            ("Cut", #selector(NSText.cut), "x"), ("Copy", #selector(NSText.copy), "c"),
            ("Paste", #selector(NSText.paste), "v"), ("Select All", #selector(NSText.selectAll), "a"),
            ("Find", #selector(HistoryWindow.find), "f"),
        ])
        _ = add("Window", [
            ("Close", #selector(NSWindow.performClose), "w"), ("Minimize", #selector(NSWindow.performMiniaturize), "m"),
        ])
        return bar
    }

    /// Recent folders, the current one checked, then Choose Folder… and Open in Finder.
    /// Each folder item carries its URL as representedObject.
    static func fillSaveTo(_ menu: NSMenu, folders: [URL], current: URL, target: AnyObject,
                           pick: Selector, choose: Selector, open: Selector) {
        menu.removeAllItems()
        // Folders that are gone, or on a drive that isn't connected, stay out until they're back.
        let list = (folders.contains(where: { same($0, current) }) ? folders : [current] + folders)
            .filter { same($0, current) || Disk.has($0) }
        let names = list.map { $0.lastPathComponent }
        for (index, folder) in list.enumerated() {
            // Two folders with the same name get their parent folder after it.
            var title = names[index]
            if names.filter({ $0 == title }).count > 1 {
                let parent = folder.deletingLastPathComponent()
                let ambiguous = list.contains {
                    $0.lastPathComponent == folder.lastPathComponent && !same($0, folder)
                        && $0.deletingLastPathComponent().lastPathComponent == parent.lastPathComponent
                }
                let path = (parent.path as NSString).abbreviatingWithTildeInPath
                title += " \u{2013} " + (ambiguous ? path : parent.lastPathComponent)
            }
            let item = menu.addItem(withTitle: title, action: pick, keyEquivalent: "")
            item.target = target
            item.representedObject = folder
            item.state = same(folder, current) ? .on : .off
            item.toolTip = (folder.path as NSString).abbreviatingWithTildeInPath
            let icon = (Disk.has(folder) ? Disk.icon(folder, folder: true) : NSImage(named: NSImage.folderName)?.copy() as? NSImage)
                ?? NSImage()
            icon.size = NSSize(width: 16, height: 16)
            item.image = icon
        }
        menu.addItem(.separator())
        let choose = menu.addItem(withTitle: "Choose Folder\u{2026}", action: choose, keyEquivalent: "")
        choose.target = target
        let open = menu.addItem(withTitle: "Open in Finder", action: open, keyEquivalent: "")
        open.target = target
    }

    /// The kinds Grabbit sorts into, each with where it goes: the folder in the save folder, or one of their own.
    /// Each item carries the kind as representedObject. For a pull-down button, whose first item is its title.
    static func fillSort(_ menu: NSMenu, config: Config, target: AnyObject, keep: Selector, choose: Selector) {
        while menu.items.count > 1 { menu.removeItem(at: 1) }
        for kind in Config.kinds {
            let own = config.sortFolders[kind.name], more = NSMenu()
            let item = menu.addItem(withTitle: kind.folder + (own.map { " → " + $0.lastPathComponent } ?? ""), action: nil, keyEquivalent: "")
            func add(_ title: String, _ action: Selector?, on: Bool = false) -> NSMenuItem {
                let item = more.addItem(withTitle: title, action: action, keyEquivalent: "")
                (item.target, item.representedObject, item.state) = (target, kind.name, on ? .on : .off)
                return item
            }
            _ = add("In the Save To Folder", keep, on: own == nil)
            if let own {
                add(own.lastPathComponent, nil, on: true).toolTip = (own.path as NSString).abbreviatingWithTildeInPath
            }
            more.addItem(.separator())
            _ = add("Choose Folder\u{2026}", choose)
            more.autoenablesItems = false
            item.submenu = more
        }
    }

    /// The last grabs. Each item carries its Grab's files as representedObject.
    static func fillRecent(_ menu: NSMenu, grabs: [Grab], target: AnyObject, reveal: Selector,
                           showAll: Selector) {
        menu.removeAllItems()
        if grabs.isEmpty {
            let none = menu.addItem(withTitle: "Nothing grabbed yet", action: nil, keyEquivalent: "")
            none.isEnabled = false
        }
        let size = NSSize(width: 18, height: 18)
        for grab in grabs {
            let files = grab.existing
            let item = menu.addItem(withTitle: grab.title, action: reveal, keyEquivalent: "")
            item.target = target
            item.representedObject = files
            item.toolTip = ([grab.credit] + files.map(\.lastPathComponent)).joined(separator: "\n")
            guard let first = files.first else { continue }
            if let image = Thumbnails.shared.cached(first, size: size) {
                item.image = image
            } else {
                item.image = Disk.icon(first)
                item.image?.size = size
                Thumbnails.shared.load(first, size: size, scale: 2) { [weak item] image in
                    image.size = size
                    item?.image = image
                }
            }
        }
        menu.addItem(.separator())
        let all = menu.addItem(withTitle: "Show All in History", action: showAll, keyEquivalent: "")
        all.target = target
    }

    private static func same(_ a: URL, _ b: URL) -> Bool {
        a.standardized.path == b.standardized.path
    }
}
