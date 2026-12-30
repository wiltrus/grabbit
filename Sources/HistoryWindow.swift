import AppKit
import AVFoundation
import Quartz

/// Everything Grabbit has saved, as a grid of thumbnails. Drag a thumbnail into Finder, Premiere or
/// Photoshop to use the file. The context menu opens it, shows it in Finder, opens the post it came
/// from or copies a credit line. From the keyboard: arrows move, Return opens, Space shows Quick
/// Look, Delete removes from the history, ⌘F searches and Escape shows everything again.
final class HistoryWindow: NSObject, NSWindowDelegate, NSToolbarDelegate, NSSearchFieldDelegate,
                           NSCollectionViewDataSource, NSCollectionViewDelegate {
    static let shared = HistoryWindow(history: .shared)

    let history: History
    /// The capture shortcut, for the hint in an empty window.
    var shortcut = "⌃⌥S"
    private(set) var window: NSWindow?
    let collection = GrabCollectionView()
    private let scroll = NSScrollView()
    private let emptyRabbit = PeekView(rabbitHeight: 118, peek: 0.56, cornerRadius: 18)
    private let emptyTitle = NSTextField.label("", Look.rounded(20))
    private let emptyDetail = NSTextField.wrapping("", .systemFont(ofSize: 13), .secondaryLabelColor, width: 340)
    private let emptyView = NSStackView()
    private(set) var searchField: NSSearchField?
    private let undoer = UndoManager()
    private(set) var shown: [Grab] = []
    private var query = ""
    /// Reloaded when it's shown, so a closed one has nothing to keep up with.
    private var isClosed = false
    private static let searchItem = NSToolbarItem.Identifier("search")

    init(history: History) {
        self.history = history
        super.init()
        NotificationCenter.default.addObserver(forName: History.didChange, object: history, queue: .main) { [weak self] _ in
            if self?.window != nil, self?.isClosed == false { self?.reload() }
        }
        // It can stay open for days. Then "Today" is another day, and a drive comes and goes.
        let drives = NSWorkspace.shared.notificationCenter
        for (center, name) in [(NotificationCenter.default, Notification.Name.NSCalendarDayChanged),
                               (drives, NSWorkspace.didMountNotification), (drives, NSWorkspace.didUnmountNotification)] {
            center.addObserver(forName: name, object: nil, queue: .main) { [weak self] _ in
                if self?.window != nil, self?.isClosed == false { self?.reload() }
            }
        }
    }

    func show() {
        if window == nil { build() }
        history.prune()
        isClosed = false
        reload()
        selectFirst()
        NSApp.activate(ignoringOtherApps: true)
        window?.makeKeyAndOrderFront(nil)
        window?.makeFirstResponder(collection)
    }

    // MARK: Layout

    func build() {
        let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 880, height: 620),
                              styleMask: [.titled, .closable, .miniaturizable, .resizable], backing: .buffered, defer: false)
        window.title = "History"
        window.isReleasedWhenClosed = false
        window.delegate = self
        window.minSize = NSSize(width: 460, height: 340)
        window.tabbingMode = .disallowed
        window.toolbarStyle = .unified
        let toolbar = NSToolbar(identifier: "GrabbitHistory")
        toolbar.delegate = self
        toolbar.displayMode = .iconOnly
        window.toolbar = toolbar

        collection.collectionViewLayout = GridLayout()
        collection.dataSource = self
        collection.delegate = self
        collection.isSelectable = true
        collection.allowsMultipleSelection = true
        collection.backgroundColors = [.textBackgroundColor]
        collection.register(GrabItem.self, forItemWithIdentifier: GrabItem.identifier)
        // Copy, never move: the file stays in the save folder, and in the history.
        collection.setDraggingSourceOperationMask(.copy, forLocal: false)
        collection.setDraggingSourceOperationMask(.copy, forLocal: true)
        collection.owner = self

        scroll.documentView = collection
        scroll.hasVerticalScroller = true
        scroll.autohidesScrollers = true
        scroll.drawsBackground = true
        scroll.backgroundColor = .textBackgroundColor

        emptyTitle.alignment = .center
        emptyDetail.alignment = .center
        emptyView.orientation = .vertical
        emptyView.spacing = 6
        for view in [emptyRabbit, emptyTitle, emptyDetail] { emptyView.addArrangedSubview(view) }
        emptyView.setCustomSpacing(20, after: emptyRabbit)
        emptyView.translatesAutoresizingMaskIntoConstraints = false

        let content = NSView()
        scroll.translatesAutoresizingMaskIntoConstraints = false
        content.addSubview(scroll)
        content.addSubview(emptyView)
        NSLayoutConstraint.activate([
            scroll.leadingAnchor.constraint(equalTo: content.leadingAnchor),
            scroll.trailingAnchor.constraint(equalTo: content.trailingAnchor),
            scroll.topAnchor.constraint(equalTo: content.topAnchor),
            scroll.bottomAnchor.constraint(equalTo: content.bottomAnchor),
            emptyView.centerXAnchor.constraint(equalTo: content.centerXAnchor),
            emptyView.centerYAnchor.constraint(equalTo: content.centerYAnchor, constant: -20),
            emptyDetail.widthAnchor.constraint(lessThanOrEqualToConstant: 340),
            emptyRabbit.widthAnchor.constraint(equalToConstant: 190),
            emptyRabbit.heightAnchor.constraint(equalToConstant: 104),
        ])
        window.contentView = content
        window.setFrameAutosaveName("GrabbitHistory")
        if !window.setFrameUsingName("GrabbitHistory") { window.center() }
        self.window = window
    }

    func toolbarDefaultItemIdentifiers(_ toolbar: NSToolbar) -> [NSToolbarItem.Identifier] {
        [.flexibleSpace, HistoryWindow.searchItem]
    }

    func toolbarAllowedItemIdentifiers(_ toolbar: NSToolbar) -> [NSToolbarItem.Identifier] {
        toolbarDefaultItemIdentifiers(toolbar)
    }

    func toolbar(_ toolbar: NSToolbar, itemForItemIdentifier identifier: NSToolbarItem.Identifier,
                 willBeInsertedIntoToolbar flag: Bool) -> NSToolbarItem? {
        guard identifier == HistoryWindow.searchItem else { return nil }
        let item = NSSearchToolbarItem(itemIdentifier: identifier)
        item.searchField.placeholderString = "Site, account, name"
        item.searchField.sendsSearchStringImmediately = true
        item.searchField.delegate = self
        item.searchField.target = self
        item.searchField.action = #selector(searched(_:))
        item.preferredWidthForSearchField = 240
        searchField = item.searchField
        return item
    }

    // MARK: Content

    func reload() {
        let words = query.split(whereSeparator: \.isWhitespace).map(String.init)
        let found = history.listed.filter { grab in
            guard !words.isEmpty else { return true }
            let text = grab.searchText
            return words.allSatisfy { Grab.finds($0, in: text) }
        }
        // A new grab arriving, or a search, keeps what is selected.
        let kept = Set(selected.map(\.id))
        shown = found
        collection.reloadData()
        select(shown.indices.filter { kept.contains(shown[$0].id) }, scroll: false)
        let count = history.listed.count
        window?.subtitle = !query.isEmpty ? "\(shown.count) of \(count)" : count == 0 ? "" : count == 1 ? "1 grab" : "\(count) grabs"
        emptyView.isHidden = !shown.isEmpty
        if count == 0 {
            emptyTitle.stringValue = "Nothing grabbed yet"
            emptyDetail.stringValue = "Point at a picture or video in your browser\nand press \(shortcut). The loot shows up here."
        } else {
            emptyTitle.stringValue = "The rabbit came back empty-handed"
            emptyDetail.stringValue = "Nothing here matches \u{201C}\(query)\u{201D}.\nPress Escape to see everything."
        }
        if QLPreviewPanel.sharedPreviewPanelExists(), QLPreviewPanel.shared().isVisible {
            QLPreviewPanel.shared().reloadData()
        }
    }

    /// Filters the grid, as typing in the search field does.
    func search(_ text: String) {
        searchField?.stringValue = text
        query = text
        reload()
    }

    @objc private func searched(_ sender: NSSearchField) {
        query = sender.stringValue
        reload()
    }

    /// In the search field, Escape clears it, and Return or the down arrow goes to what was found.
    func control(_ control: NSControl, textView: NSTextView, doCommandBy command: Selector) -> Bool {
        switch command {
        case #selector(NSResponder.cancelOperation): clear()
        case #selector(NSResponder.insertNewline), #selector(NSResponder.moveDown): break
        default: return false
        }
        window?.makeFirstResponder(collection)
        selectFirst()
        return true
    }

    /// ⌘F. Reached from the menu through the window's delegate.
    @objc func find(_ sender: Any?) {
        guard let searchField else { return }
        window?.makeFirstResponder(searchField)
        searchField.selectText(nil)
    }

    /// Escape: everything is shown again, or nothing is selected.
    func clear() {
        if query.isEmpty { collection.deselectAll(nil) } else { search("") }
    }

    private func select(_ items: [Int], scroll: Bool = true) {
        collection.deselectAll(nil)
        let paths = Set(items.map { IndexPath(item: $0, section: 0) })
        collection.selectItems(at: paths, scrollPosition: scroll ? .nearestHorizontalEdge : [])
        if scroll, let first = items.min(), let frame = collection.layoutAttributesForItem(at: IndexPath(item: first, section: 0))?.frame {
            collection.scrollToVisible(frame.insetBy(dx: 0, dy: -20))
        }
        selectionChanged()
    }

    /// So the arrows, Space and Return have something to start from.
    func selectFirst() {
        if collection.selectionIndexPaths.isEmpty, !shown.isEmpty { select([0]) }
    }

    func collectionView(_ collectionView: NSCollectionView, numberOfItemsInSection section: Int) -> Int { shown.count }

    func collectionView(_ collectionView: NSCollectionView, itemForRepresentedObjectAt indexPath: IndexPath) -> NSCollectionViewItem {
        let item = collectionView.makeItem(withIdentifier: GrabItem.identifier, for: indexPath)
        if let item = item as? GrabItem, indexPath.item < shown.count {
            item.show(shown[indexPath.item], scale: window?.backingScaleFactor ?? 2)
        }
        return item
    }

    var selected: [Grab] {
        collection.selectionIndexPaths.map(\.item).sorted().compactMap { $0 < shown.count ? shown[$0] : nil }
    }

    /// The files of the selected grabs that are still there.
    var selectedFiles: [URL] { Disk.ready(selected.flatMap(\.urls)) }

    // MARK: Dragging

    func collectionView(_ collectionView: NSCollectionView, canDragItemsAt indexPaths: Set<IndexPath>, with event: NSEvent) -> Bool {
        !files(at: indexPaths).isEmpty
    }

    /// Every file of every dragged grab, as file URLs: what Finder, Premiere and Photoshop take.
    func collectionView(_ collectionView: NSCollectionView, writeItemsAt indexPaths: Set<IndexPath>,
                        to pasteboard: NSPasteboard) -> Bool {
        let urls = files(at: indexPaths)
        guard !urls.isEmpty else { return false }
        pasteboard.clearContents()
        return pasteboard.writeObjects(urls as [NSURL])
    }

    func files(at indexPaths: Set<IndexPath>) -> [URL] {
        Disk.ready(indexPaths.map(\.item).sorted().filter { $0 < shown.count }.flatMap { shown[$0].urls })
    }

    func collectionView(_ collectionView: NSCollectionView, didSelectItemsAt indexPaths: Set<IndexPath>) {
        selectionChanged()
    }

    func collectionView(_ collectionView: NSCollectionView, didDeselectItemsAt indexPaths: Set<IndexPath>) {
        selectionChanged()
    }

    private func selectionChanged() {
        if QLPreviewPanel.sharedPreviewPanelExists(), QLPreviewPanel.shared().isVisible {
            QLPreviewPanel.shared().reloadData()
        }
    }

    // MARK: Actions

    func contextMenu() -> NSMenu? {
        let grabs = selected
        guard !grabs.isEmpty else { return nil }
        let menu = NSMenu()
        menu.autoenablesItems = false
        func add(_ title: String, _ action: Selector, key: String = "", enabled: Bool = true) {
            let item = menu.addItem(withTitle: title, action: action, keyEquivalent: key)
            item.keyEquivalentModifierMask = []
            item.target = self
            item.isEnabled = enabled
        }
        let files = grabs.flatMap(\.existing)
        add("Open", #selector(openFiles), key: "\r", enabled: !files.isEmpty)
        add("Show in Finder", #selector(showInFinder), enabled: !files.isEmpty)
        add("Quick Look", #selector(quickLook), key: " ", enabled: !files.isEmpty)
        menu.addItem(.separator())
        add(grabs.count > 1 ? "Open Source Pages" : "Open Source Page", #selector(openPages),
            enabled: grabs.contains { $0.pageURL != nil })
        add(grabs.count > 1 ? "Copy Credits" : "Copy Credit", #selector(copyCredit))
        menu.addItem(.separator())
        add("Remove from History", #selector(remove), key: "\u{8}")
        return menu
    }

    @objc func openFiles() {
        Disk.find(selected.flatMap(\.urls)) { files in
            guard !files.isEmpty else { NSSound.beep(); return }
            files.prefix(20).forEach { NSWorkspace.shared.open($0) }
        }
    }

    @objc func showInFinder() {
        Disk.find(selected.flatMap(\.urls)) { files in
            if files.isEmpty { NSSound.beep() } else { NSWorkspace.shared.activateFileViewerSelecting(files) }
        }
    }

    @objc func openPages() {
        var seen = Set<URL>()
        for url in selected.compactMap(\.pageURL) where seen.insert(url).inserted { NSWorkspace.shared.open(url) }
    }

    @objc func copyCredit() {
        let lines = selected.map(\.credit)
        guard !lines.isEmpty else { return }
        NSPasteboard.general.clearContents()
        NSPasteboard.general.setString(lines.joined(separator: "\n"), forType: .string)
    }

    /// Only the history changes, never the files. ⌘Z brings them back.
    @objc func remove() {
        let grabs = selected
        guard !grabs.isEmpty else { return }
        let place = collection.selectionIndexPaths.map(\.item).min() ?? 0
        undoer.registerUndo(withTarget: self) { window in
            window.history.restore(grabs)
            let back = Set(grabs.map(\.id))
            window.select(window.shown.indices.filter { back.contains(window.shown[$0].id) })
        }
        history.remove(ids: Set(grabs.map(\.id)))  // Reloads the grid.
        // The next one is selected, so Delete can go on.
        if !shown.isEmpty { select([min(place, shown.count - 1)]) }
    }

    func windowWillReturnUndoManager(_ window: NSWindow) -> UndoManager? { undoer }

    @objc func quickLook() {
        guard let panel = QLPreviewPanel.shared() else { return }
        if panel.isVisible { panel.orderOut(nil) } else { panel.makeKeyAndOrderFront(nil) }
    }

    func windowWillClose(_ notification: Notification) {
        if QLPreviewPanel.sharedPreviewPanelExists(), QLPreviewPanel.shared().isVisible {
            QLPreviewPanel.shared().orderOut(nil)
        }
        isClosed = true
        // The pictures take more memory than all the rest of Grabbit. Someone who opens it again right away finds them there.
        DispatchQueue.main.asyncAfter(deadline: .now() + HistoryWindow.linger) { [self] in
            guard isClosed else { return }
            for cell in collection.subviews { (cell as? CellView)?.picture = nil }
            Thumbnails.shared.forget()
        }
    }
    static var linger = 30.0
}

/// The grid. Adds double-click, the context menu, keys and Quick Look to NSCollectionView.
final class GrabCollectionView: NSCollectionView, QLPreviewPanelDataSource, QLPreviewPanelDelegate {
    weak var owner: HistoryWindow?

    override func mouseDown(with event: NSEvent) {
        super.mouseDown(with: event)
        if event.clickCount == 2, indexPathForItem(at: convert(event.locationInWindow, from: nil)) != nil {
            owner?.openFiles()
        }
    }

    override func menu(for event: NSEvent) -> NSMenu? {
        guard let path = indexPathForItem(at: convert(event.locationInWindow, from: nil)) else { return nil }
        if !selectionIndexPaths.contains(path) {
            deselectAll(nil)
            selectItems(at: [path], scrollPosition: [])
        }
        return owner?.contextMenu()
    }

    override func keyDown(with event: NSEvent) {
        let command = event.modifierFlags.contains(.command)
        switch Int(event.keyCode) {
        case 36, 76: owner?.openFiles()                          // Return, Enter
        case 49: owner?.quickLook()                              // Space
        case 51, 117: owner?.remove()                            // Delete, with or without ⌘
        case 53: owner?.clear()                                  // Escape
        case 123...126 where selectionIndexPaths.isEmpty: owner?.selectFirst()
        case 31 where command && event.modifierFlags.contains(.option): owner?.showInFinder()
        default: super.keyDown(with: event)
        }
    }

    // Quick Look asks the responder chain who shows what.
    override func acceptsPreviewPanelControl(_ panel: QLPreviewPanel!) -> Bool { true }

    override func beginPreviewPanelControl(_ panel: QLPreviewPanel!) {
        panel.dataSource = self
        panel.delegate = self
    }

    override func endPreviewPanelControl(_ panel: QLPreviewPanel!) {
        panel.dataSource = nil
        panel.delegate = nil
    }

    func numberOfPreviewItems(in panel: QLPreviewPanel!) -> Int { owner?.selectedFiles.count ?? 0 }

    func previewPanel(_ panel: QLPreviewPanel!, previewItemAt index: Int) -> QLPreviewItem! {
        guard let files = owner?.selectedFiles, index < files.count else { return nil }
        return files[index] as NSURL
    }

    func previewPanel(_ panel: QLPreviewPanel!, handle event: NSEvent!) -> Bool {
        // Escape closes the panel itself.
        if event.type == .keyDown, event.keyCode != 53 { keyDown(with: event); return true }
        return false
    }
}

/// A grid of fixed-size cells, centred in the window.
final class GridLayout: NSCollectionViewFlowLayout {
    private let margin: CGFloat = 14
    private var lastWidth: CGFloat = 0

    override init() {
        super.init()
        itemSize = GrabItem.size
        minimumLineSpacing = 8
        minimumInteritemSpacing = 2
        sectionInset = NSEdgeInsets(top: 14, left: margin, bottom: 20, right: margin)
    }

    required init?(coder: NSCoder) { fatalError("not used") }

    override func prepare() {
        let width = collectionView?.bounds.width ?? 0
        let spacing = minimumInteritemSpacing
        // A scroll bar that takes up room is part of the right margin, so the grid stays centred.
        let full = max(width, collectionView?.enclosingScrollView?.bounds.width ?? 0)
        let margin = max(margin, full - width + 1)
        let columns = max(1, Int((full - 2 * margin + spacing) / (itemSize.width + spacing)))
        let used = CGFloat(columns) * itemSize.width + CGFloat(columns - 1) * spacing
        // Rounded down, so rounding never leaves a column out.
        let side = max(margin, ((full - used) / 2).rounded(.down) - 1)
        sectionInset.left = side
        sectionInset.right = side - (full - width)
        lastWidth = width
        super.prepare()
    }

    override func shouldInvalidateLayout(forBoundsChange newBounds: NSRect) -> Bool {
        newBounds.width != lastWidth || super.shouldInvalidateLayout(forBoundsChange: newBounds)
    }
}

/// One grab in the grid: a tile of the same size for every picture, so the rows and gaps are even,
/// with the site, the account and the date under it.
final class GrabItem: NSCollectionViewItem {
    static let identifier = NSUserInterfaceItemIdentifier("GrabItem")
    static let thumbnail = NSSize(width: 188, height: 141)
    /// Asked for larger than the tile, so a tall picture is still sharp when it fills the width.
    private static let source = NSSize(width: 280, height: 280)
    private static let padding: CGFloat = 9
    static let size = NSSize(width: thumbnail.width + 2 * padding, height: thumbnail.height + 2 * padding + 42)
    private static let language = Locale(identifier: "en_" + (Locale.current.region?.identifier ?? "GB"))
    private static func formatter(_ set: (DateFormatter) -> Void) -> DateFormatter {
        let formatter = DateFormatter()
        formatter.locale = language
        set(formatter)
        return formatter
    }
    private static let relative = formatter { $0.dateStyle = .medium; $0.timeStyle = .short; $0.doesRelativeDateFormatting = true }
    private static let thisYear = formatter { $0.setLocalizedDateFormatFromTemplate("dMMMjmm") }
    private static let older = formatter { $0.setLocalizedDateFormatFromTemplate("dMMMyyyy") }

    /// "Today at 14:05", "19 Dec at 20:42" or "3 Mar 2025": no more than it takes to place it.
    static func when(_ date: Date) -> String {
        let calendar = Calendar.current
        if calendar.isDateInToday(date) || calendar.isDateInYesterday(date) { return relative.string(from: date) }
        return (calendar.isDate(date, equalTo: Date(), toGranularity: .year) ? thisYear : older).string(from: date)
    }

    private static var durations: [String: String] = [:]

    private let cell = CellView(frame: NSRect(origin: .zero, size: GrabItem.size))
    private let titleLabel = NSTextField.label("", .systemFont(ofSize: 12, weight: .semibold))
    private let dateLabel = NSTextField.label("", .systemFont(ofSize: 11), .secondaryLabelColor)
    private var grabID: String?

    override func loadView() {
        for label in [titleLabel, dateLabel] {
            label.translatesAutoresizingMaskIntoConstraints = false
            label.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
            cell.addSubview(label)
        }
        let padding = GrabItem.padding
        NSLayoutConstraint.activate([
            titleLabel.topAnchor.constraint(equalTo: cell.topAnchor, constant: padding + GrabItem.thumbnail.height + 9),
            titleLabel.leadingAnchor.constraint(equalTo: cell.leadingAnchor, constant: padding),
            titleLabel.trailingAnchor.constraint(lessThanOrEqualTo: cell.trailingAnchor, constant: -padding),
            dateLabel.topAnchor.constraint(equalTo: titleLabel.bottomAnchor, constant: 2),
            dateLabel.leadingAnchor.constraint(equalTo: titleLabel.leadingAnchor),
            dateLabel.trailingAnchor.constraint(lessThanOrEqualTo: cell.trailingAnchor, constant: -padding),
        ])
        cell.pictureBox = NSRect(x: padding, y: padding, width: GrabItem.thumbnail.width, height: GrabItem.thumbnail.height)
        cell.setAccessibilityElement(true)
        cell.setAccessibilityRole(.image)
        view = cell
    }

    override var isSelected: Bool {
        didSet { cell.selected = isSelected }
    }

    override var highlightState: NSCollectionViewItem.HighlightState {
        didSet { cell.highlighted = highlightState == .forSelection }
    }

    override func prepareForReuse() {
        super.prepareForReuse()
        cell.hovered = false
    }

    func show(_ grab: Grab, scale: CGFloat) {
        grabID = grab.id
        titleLabel.stringValue = grab.title
        dateLabel.stringValue = GrabItem.when(grab.date)
        let files = grab.existing
        let away = grab.urls.contains(where: History.onMissingDrive)
        cell.toolTip = files.isEmpty ? grab.credit + (away ? "\nThe drive with this file isn’t connected." : "\nThe folder with this file has been moved or renamed.")
            : ([grab.credit] + files.map(\.lastPathComponent)).joined(separator: "\n")
        cell.setAccessibilityLabel([
            grab.title, files.count > 1 ? "\(files.count) files" : grab.isVideo ? "video" : grab.isSound ? "sound" : "picture",
            dateLabel.stringValue,
            !files.isEmpty ? nil : away ? "drive not connected" : "folder not found"].compactMap { $0 }.joined(separator: ", "))
        cell.selected = isSelected
        cell.missing = !files.isEmpty ? nil : away ? "externaldrive.badge.xmark" : "questionmark.folder"
        cell.picture = nil
        if let first = files.first {
            if let image = Thumbnails.shared.cached(first, size: GrabItem.source) {
                cell.picture = image
            } else {
                let id = grab.id
                Thumbnails.shared.load(first, size: GrabItem.source, scale: scale) { [weak self] image in
                    guard let self, self.grabID == id else { return }
                    self.cell.picture = image
                    self.cell.fadeIn()
                }
            }
        }
        let badge = cell.badge
        let count = files.count > 1 ? "\(files.count)" : nil
        if grab.isVideo || grab.isSound, let first = files.first {
            let symbol = grab.isSound ? "music.note" : "play.fill"
            let version = Thumbnails.version(first)
            badge.show(symbol: symbol, text: GrabItem.durations[version] ?? count)
            if GrabItem.durations[version] == nil {
                let id = grab.id
                Task {
                    guard let time = try? await AVURLAsset(url: first).load(.duration), time.isNumeric else { return }
                    let seconds = Int(time.seconds.rounded())
                    let text = seconds >= 3600
                        ? String(format: "%d:%02d:%02d", seconds / 3600, seconds / 60 % 60, seconds % 60)
                        : String(format: "%d:%02d", seconds / 60, seconds % 60)
                    await MainActor.run {
                        GrabItem.durations[version] = text
                        if self.grabID == id { self.cell.badge.show(symbol: symbol, text: text) }
                    }
                }
            }
        } else if let count {
            badge.show(symbol: "square.on.square", text: count)
        } else {
            badge.isHidden = true
        }
    }
}

/// The picture of a grab, drawn in layers so hover and selection can fade. The view takes the
/// clicks itself, so the grid handles selection, dragging and double-clicks.
final class CellView: NSView {
    let badge = BadgeView()
    private let print = CALayer()
    private let ring = CALayer()
    private let gone = NSImageView()
    var pictureBox = NSRect.zero
    private var hover: NSTrackingArea?
    private lazy var badgeRight = badge.trailingAnchor.constraint(equalTo: leadingAnchor)
    private lazy var badgeBottom = badge.bottomAnchor.constraint(equalTo: topAnchor)

    var picture: NSImage? { didSet { arrange() } }
    var selected = false { didSet { if selected != oldValue { restyle() } } }
    var highlighted = false { didSet { if highlighted != oldValue { restyle() } } }
    var hovered = false { didSet { if hovered != oldValue { restyle() } } }
    /// The symbol for where its file should have been, when that isn't there.
    var missing: String? {
        didSet {
            gone.image = missing.flatMap { NSImage(systemSymbolName: $0, accessibilityDescription: nil) }
            arrange()
        }
    }

    override init(frame: NSRect) {
        super.init(frame: frame)
        wantsLayer = true
        layer?.cornerRadius = 14
        layer?.cornerCurve = .continuous
        for part in [ring, print] {
            part.cornerCurve = .continuous
            layer?.addSublayer(part)
        }
        print.cornerRadius = 5
        print.masksToBounds = true
        ring.cornerRadius = 9
        gone.symbolConfiguration = .init(pointSize: 28, weight: .light)
        gone.contentTintColor = .tertiaryLabelColor
        gone.unregisterDraggedTypes()
        addSubview(gone)
        badge.translatesAutoresizingMaskIntoConstraints = false
        addSubview(badge)
        NSLayoutConstraint.activate([badgeRight, badgeBottom])
    }

    required init?(coder: NSCoder) { fatalError("not used") }

    override var isFlipped: Bool { true }
    override var wantsUpdateLayer: Bool { true }

    override func hitTest(_ point: NSPoint) -> NSView? { frame.contains(point) ? self : nil }

    private func arrange() {
        let place = pictureBox
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        print.frame = place
        // The middle of the picture fills the tile. Something tiny, like a file icon, is shown whole.
        print.contentsGravity = (picture?.size.width ?? 0) > 32 ? .resizeAspectFill : .resizeAspect
        print.contents = picture?.layerContents(forContentsScale: window?.backingScaleFactor ?? 2)
        ring.frame = place.insetBy(dx: -4.5, dy: -4.5)
        CATransaction.commit()
        gone.isHidden = missing == nil
        gone.frame = place
        badgeRight.constant = place.maxX - 6
        badgeBottom.constant = place.maxY - 6
    }

    private func restyle() {
        CATransaction.begin()
        CATransaction.setAnimationDuration(Motion.quick)
        effectiveAppearance.performAsCurrentDrawingAppearance { style() }
        CATransaction.commit()
        setAccessibilitySelected(selected)
    }

    override func updateLayer() {
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        style()
        CATransaction.commit()
    }

    private func style() {
        // The layer a view owns doesn't animate by itself.
        let fill = hovered || selected || highlighted ? Look.plate.cgColor : NSColor.clear.cgColor
        if let layer, layer.backgroundColor != fill {
            if let old = layer.presentation()?.backgroundColor, !CATransaction.disableActions() {
                Motion.from(old, "backgroundColor", on: layer, duration: Motion.quick)
            }
            layer.backgroundColor = fill
        }
        ring.borderWidth = Look.highContrast ? 3.5 : 2.5
        ring.borderColor = selected ? Look.ink.cgColor : NSColor.clear.cgColor
        print.backgroundColor = Look.plate.cgColor
        print.borderWidth = 1 / max(window?.backingScaleFactor ?? 2, 1)
        print.borderColor = Look.hairline.cgColor
    }

    func fadeIn() { Motion.from(0, "opacity", on: print, duration: 0.18) }

    override func updateTrackingAreas() {
        super.updateTrackingAreas()
        guard hover == nil else { return }
        let area = NSTrackingArea(rect: .zero, options: [.mouseEnteredAndExited, .activeInKeyWindow, .inVisibleRect], owner: self)
        addTrackingArea(area)
        hover = area
    }

    override func mouseEntered(with event: NSEvent) { hovered = true }
    override func mouseExited(with event: NSEvent) { hovered = false }
}

/// A small dark pill on a thumbnail: a symbol and a number, like ▶ 0:42 for a video or 3 for a post with three files.
final class BadgeView: NSView {
    private let icon = NSImageView()
    private let label = NSTextField(labelWithString: "")
    private let stack = NSStackView()

    override init(frame: NSRect) {
        super.init(frame: frame)
        wantsLayer = true
        layer?.cornerRadius = 9
        layer?.cornerCurve = .continuous
        layer?.backgroundColor = NSColor.black.withAlphaComponent(0.6).cgColor
        icon.contentTintColor = .white
        icon.symbolConfiguration = .init(pointSize: 8, weight: .bold)
        label.font = .monospacedDigitSystemFont(ofSize: 10, weight: .semibold)
        label.textColor = .white
        stack.orientation = .horizontal
        stack.spacing = 3
        stack.edgeInsets = NSEdgeInsets(top: 2, left: 6, bottom: 2, right: 7)
        stack.addArrangedSubview(icon)
        stack.addArrangedSubview(label)
        stack.translatesAutoresizingMaskIntoConstraints = false
        addSubview(stack)
        NSLayoutConstraint.activate([
            stack.leadingAnchor.constraint(equalTo: leadingAnchor),
            stack.trailingAnchor.constraint(equalTo: trailingAnchor),
            stack.topAnchor.constraint(equalTo: topAnchor),
            stack.bottomAnchor.constraint(equalTo: bottomAnchor),
            heightAnchor.constraint(equalToConstant: 18),
        ])
    }

    required init?(coder: NSCoder) { fatalError("not used") }

    func show(symbol: String, text: String?) {
        icon.image = NSImage(systemSymbolName: symbol, accessibilityDescription: nil)
        label.stringValue = text ?? ""
        label.isHidden = text == nil
        isHidden = false
    }
}
