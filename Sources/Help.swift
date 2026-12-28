import AppKit

/// What is under Help in the menu: the guide, and two forms on GitHub. Nothing is sent from here. The browser opens
/// with a form that everyone can read once it's sent, and someone has to log in and send it.
enum Help {
    static let repository = "https://github.com/wiltrus/grabbit"
    /// For those without a GitHub account. With an address here, they can write an email instead. Empty: it isn't offered.
    static let email = ""
    static let guide = URL(string: repository + "/blob/main/docs/guide.md")!
    static let idea = URL(string: repository + "/issues/new?template=idea.yml")!

    /// What is filled in in .github/ISSUE_TEMPLATE/bug.yml. The names are the same there, see tests/test_help.py.
    enum Field: String, CaseIterable { case version, macos, mac, browser, log }

    /// GitHub turns away an address of about 7000 characters. For those who aren't logged in, all of it is put in another
    /// address, where every % takes three, and a long one is forgotten on the way.
    static let longest = 4000

    /// A bug report, for the form, an email or the clipboard. miss: what Grabbit's log says, only when the user said yes.
    struct Report {
        var version = UpdateFiles.current, macos = Help.macos, mac = Help.mac, browser = "", miss: String?

        var link: URL {
            // As code, or a name with @ in it would tell a stranger on GitHub about the report.
            let log = miss.map { "```\n" + $0.replacingOccurrences(of: "`", with: "'") + "\n```" } ?? ""
            let values: [Field: String] = [.version: version, .macos: macos, .mac: mac, .browser: browser, .log: log]
            let filled = Field.allCases.compactMap { field in
                values[field].flatMap { $0.isEmpty ? nil : field.rawValue + "=" + Help.encoded($0) }
            }
            return URL(string: Help.repository + "/issues/new?template=bug.yml&" + filled.joined(separator: "&"))!
        }

        var text: String {
            let about = [("Grabbit", version), ("macOS", macos), ("Mac", mac), ("Browser", browser)]
                .filter { !$0.1.isEmpty }.map { $0.0 + ": " + $0.1 }
            return "What happened?\n\n\n" + about.joined(separator: "\n") + (miss.map { "\n\nFrom Grabbit's log:\n" + $0 } ?? "") + "\n"
        }
    }

    static func mail(_ subject: String, _ text: String, to address: String = email) -> URL? {
        URL(string: "mailto:\(address)?subject=\(encoded(subject))&body=\(encoded(text.replacingOccurrences(of: "\n", with: "\r\n")))")
    }

    /// Everything but plain letters and digits, also +, which is a space to GitHub.
    static func encoded(_ text: String) -> String {
        let plain = CharacterSet(charactersIn: "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")
        return text.addingPercentEncoding(withAllowedCharacters: plain) ?? ""
    }

    /// A line from the log as it can be shown to others: no file paths, no email addresses, not the user's name, and nothing
    /// that comes after the ? in an address. Short enough for the form.
    static func shareable(_ line: String, names: [String] = [NSUserName(), NSFullUserName()]) -> String {
        func remove(_ pattern: String, _ text: String, _ put: String = "") -> String {
            text.replacingOccurrences(of: pattern, with: put, options: [.regularExpression, .caseInsensitive])
        }
        let parts = line.components(separatedBy: " | ").map { part -> String in
            var part = remove(#"(://)[^/\s@]*@"#, part, "$1")
            part = remove(#"[?;][^\s?;]\S*"#, part)
            part = remove(#"(://[^\s#]*)#\S*"#, part, "$1")
            // Webmail has it in the page's address. Not @someone@mastodon.example, 123@N00 on Flickr or logo@2x.png.
            part = remove(#"(?<![\w.%+@-])[\w.%+-]+(@|%40)(?!\dx\.)([\w-]+\.)+[a-z]{2,}"#, part, "(an email)")
            // A path can have spaces in it, so nobody knows where it ends.
            return remove(#"(file:/|(?<![\w/:.%~-])(~|/(Users|Volumes|private|var|tmp|Library|Applications|System|opt|usr))/).*"#, part, "(a file)")
        }
        // The whole name first, or the last one would be left of it. In an address it can be kari-nordmann or bj%C3%B8rn_moe.
        let line = names.filter { $0.trimmingCharacters(in: .whitespaces).count > 2 }.sorted { $0.count > $1.count }.flatMap { [$0, encoded($0), encoded($0.lowercased())] }
            .reduce(parts.joined(separator: " | ")) {
                let words = $1.replacingOccurrences(of: "%20", with: " ").split(separator: " ").map { NSRegularExpression.escapedPattern(for: String($0)) }
                return remove(#"(?<![\p{L}\p{N}])"# + words.joined(separator: "([ ._+-]|%20)+") + #"(?![\p{L}\p{N}])"#, $0, "(name)")
            }
        return cut(line, to: longest - 1000)
    }

    /// The beginning of a text that has this much room in an address, in whole characters.
    static func cut(_ text: String, to room: Int) -> String {
        guard encoded(text).count > room else { return text }
        var left = room - encoded("…").count, kept = ""
        for character in text {
            left -= encoded(String(character)).count
            if left < 0 { break }
            kept.append(character)
        }
        return kept + "…"
    }

    static var macos: String {
        let version = ProcessInfo.processInfo.operatingSystemVersion
        return "\(version.majorVersion).\(version.minorVersion)" + (version.patchVersion > 0 ? ".\(version.patchVersion)" : "")
    }

    static var mac: String {
        #if arch(arm64)
        return "Apple silicon"
        #else
        // Also there when the download for Intel runs on a newer Mac.
        var arm: Int32 = 0, size = MemoryLayout<Int32>.size
        sysctlbyname("hw.optional.arm64", &arm, &size, nil, 0)
        return arm == 1 ? "Apple silicon, with Grabbit for Intel" : "Intel"
        #endif
    }

    /// "Chrome 143.0.1", for the first of these that is a browser Grabbit knows.
    static func browser(_ apps: [URL?]) -> String {
        for case let app? in apps {
            guard let bundle = Bundle(url: app), let id = bundle.bundleIdentifier,
                  let name = id == Lookout.aside ? "Aside" : BrowserBridge.browser(id)?.name else { continue }
            return name + (bundle.object(forInfoDictionaryKey: "CFBundleShortVersionString").map { " \($0)" } ?? "").prefix(40)
        }
        return ""
    }

    /// Asked before the browser opens. When something just didn't work, it shows what the log says about it, word for word.
    /// That names the page someone was on, so it's left out unless they tick the box.
    final class Question {
        let alert = NSAlert()
        private let box = NSButton(checkboxWithTitle: "Include this from Grabbit’s log on your Mac:", target: nil, action: nil)
        private let miss: String?
        var included: String? { box.state == .on ? miss : nil }

        init(bug: Bool = true, miss: String? = nil, email: String = Help.email) {
            self.miss = miss
            alert.messageText = bug ? "Report a bug" : "Suggest an idea"
            alert.informativeText = "This opens a form on GitHub" + (bug ? ", with the versions of Grabbit, macOS and your browser filled in" : "")
                + ". Everyone can read what you send there, so leave out private links and passwords.\n\nIt takes a free GitHub account. "
                + (email.isEmpty ? "Without one, you can copy the report and get someone who has one to send it."
                   : "Without one, you can write to \(email) instead.")
            alert.addButton(withTitle: "Open GitHub")
            alert.addButton(withTitle: email.isEmpty ? "Copy Report" : "Write an Email")
            alert.addButton(withTitle: "Cancel")
            guard let miss else { return }
            let text = NSTextField.wrapping(miss, .monospacedSystemFont(ofSize: 10.5, weight: .regular), .secondaryLabelColor, width: 288)
            text.isSelectable = true
            // A long address or message scrolls, so the buttons stay on the screen.
            text.setFrameSize(NSSize(width: 288, height: text.sizeThatFits(NSSize(width: 288, height: CGFloat.infinity)).height))
            let scroll = NSScrollView()
            scroll.drawsBackground = false
            scroll.hasVerticalScroller = true
            scroll.scrollerStyle = .overlay
            scroll.documentView = text
            let stack = NSStackView(.vertical, spacing: 6, alignment: .leading, [box, scroll])
            scroll.widthAnchor.constraint(equalToConstant: 288).isActive = true
            scroll.heightAnchor.constraint(equalToConstant: min(text.frame.height, 110)).isActive = true
            stack.setFrameSize(stack.fittingSize)
            alert.accessoryView = stack
        }
    }
}
