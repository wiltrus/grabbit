import Foundation

/// What a browser calls the buttons the setup asks for, read from its own language files. Grabbit is in English, but
/// the browser follows the Mac's language, and then "Developer mode" isn't on the page. nil when it can't be read.
enum BrowserWords {
    /// The switch and the button on chrome://extensions, in Chrome and the browsers built on it.
    static func chromium(_ app: URL, languages: [String]? = nil) -> (mode: String, load: String)? {
        guard let folder = folders(app.appendingPathComponent("Contents/Frameworks"), "framework")
            // A link to the version in use, and a link can't be listed.
            .map({ $0.appendingPathComponent("Resources").resolvingSymlinksInPath() })
            .first(where: { FileManager.default.fileExists(atPath: pack($0, "en").path) }),
            let english = Pack(pack(folder, "en")), let mode = english.number(of: ["Developer mode"]),
            let load = english.number(of: ["Load unpacked", "Load Unpacked"]) else { return nil }
        // Next to nb.lproj there's nb_FEMININE.lproj and two more, with only the few texts that differ.
        let available = folders(folder, "lproj").map { $0.deletingPathExtension().lastPathComponent }
            .filter { !$0.hasSuffix("INE") && !$0.hasSuffix("NEUTER") }
        let chosen = Bundle.preferredLocalizations(from: available, forPreferences: languages ?? preferred(app)).first ?? "en"
        guard let texts = Pack(pack(folder, chosen)), let first = texts.text(mode), let second = texts.text(load) else { return nil }
        return (first, second)
    }

    /// The button on about:debugging. A Firefox is made for one language, whatever the Mac's is, and has the English
    /// texts as well, for what isn't translated.
    static func firefox(_ app: URL) -> String? {
        let key = Data("\nabout-debugging-tmp-extension-install-button =".utf8)
        guard let data = try? Data(contentsOf: app.appendingPathComponent("Contents/Resources/browser/omni.ja"), options: .mappedIfSafe)
        else { return nil }
        var names: [String] = [], from = data.startIndex
        while let start = data.range(of: key, in: from..<data.endIndex)?.upperBound {
            from = start
            guard let end = data[start...].prefix(200).firstIndex(of: 10),
                  let name = String(data: data[start..<end], encoding: .utf8)?.trimmingCharacters(in: .whitespaces),
                  !name.isEmpty else { continue }
            names.append(name)
        }
        return names.first { $0 != "Load Temporary Add-on…" } ?? names.first
    }

    /// In Arabic, Hebrew, Persian and Urdu the browser's pages are the other way round. The name of a button tells.
    static func rightToLeft(_ name: String) -> Bool { name.unicodeScalars.contains { (0x590...0x8FF).contains($0.value) } }

    /// The languages the browser goes by: its own in System Settings → Language & Region, otherwise the Mac's.
    private static func preferred(_ app: URL) -> [String] {
        Bundle(url: app)?.bundleIdentifier
            .flatMap { CFPreferencesCopyAppValue("AppleLanguages" as CFString, $0 as CFString) as? [String] }
            ?? Locale.preferredLanguages
    }

    private static func folders(_ parent: URL, _ kind: String) -> [URL] {
        ((try? FileManager.default.contentsOfDirectory(at: parent, includingPropertiesForKeys: nil)) ?? [])
            .filter { $0.pathExtension == kind }
    }

    private static func pack(_ folder: URL, _ language: String) -> URL {
        folder.appendingPathComponent(language + ".lproj/locale.pak")
    }

    /// One of Chrome's .pak files, version 5: how many texts, then the number and place of each, then the texts.
    private struct Pack {
        private let data: Data
        private let count: Int, table: Int
        /// The number of a text takes two bytes, and four in Edge.
        private let size: Int

        init?(_ file: URL) {
            guard let data = try? Data(contentsOf: file, options: .mappedIfSafe), data.count > 16,
                  Pack.integer(data, 0, 4) == 5 else { return nil }
            // The table ends with where the file does. That tells the two kinds apart.
            guard let kind = [(size: 2, table: 12), (size: 4, table: 16)].first(where: { kind in
                let end = kind.table + Pack.integer(data, 8, kind.size) * (kind.size + 4) + kind.size
                return end + 4 <= data.count && Pack.integer(data, end, 4) == data.count
            }) else { return nil }
            self.data = data
            (size, table, count) = (kind.size, kind.table, Pack.integer(data, 8, kind.size))
        }

        func number(of names: [String]) -> Int? {
            let wanted = names.map { Data($0.utf8) }
            return (0..<count).first { index in bytes(index).map(wanted.contains) == true }.map(number)
        }

        func text(_ wanted: Int) -> String? {
            (0..<count).first { number($0) == wanted }.flatMap(bytes).flatMap { String(data: $0, encoding: .utf8) }
                .map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }.flatMap { $0.isEmpty ? nil : $0 }
        }

        private func number(_ index: Int) -> Int { Pack.integer(data, table + index * (size + 4), size) }

        private func bytes(_ index: Int) -> Data? {
            let start = Pack.integer(data, table + index * (size + 4) + size, 4)
            let end = Pack.integer(data, table + (index + 1) * (size + 4) + size, 4)
            return start <= end && end <= data.count ? data[start..<end] : nil
        }

        private static func integer(_ data: Data, _ place: Int, _ size: Int) -> Int {
            (0..<size).reduce(0) { $0 | Int(data[place + $1]) << (8 * $1) }
        }
    }
}
