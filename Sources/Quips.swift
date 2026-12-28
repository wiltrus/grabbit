import Foundation

/// The rabbit's side of the story. When something goes wrong, Grabbit says it with a joke first and
/// the plain reason after, so the joke never hides what to do. Each case has a few lines that take
/// turns, because the same joke the tenth time is worse than none. The rabbit is the thief, never
/// the user, and successes stay plain.
enum Quips {
    private static let lines: [String: [String]] = [
        // Nothing under the pointer, or the page had nothing to take.
        "nothing": [
            "The rabbit came back empty-handed.",
            "Nothing to grab here.",
            "Something's in the way of the loot.",
        ],
        // The page asks about cookies, on top of what was meant.
        "consent": ["The rabbit doesn't take cookies.", "Stopped at the cookie jar."],
        "unsupported": ["The rabbit came back empty-handed.", "Not a crumb."],
        "unreadable": ["Bars on the windows.", "This one's locked up tight."],
        "page": ["The rabbit only sees the front door.", "No lookout in this browser yet."],
        "noAnswer": ["The rabbit can't see in there yet.", "No lookout in this browser yet."],
        "cookies": ["Wrong key for this lock.", "The rabbit borrowed the wrong key."],
        "login": ["Locked door.", "Members only. The rabbit isn't a member."],
        "private": ["Locked door.", "Members only. The rabbit isn't a member."],
        "geo": ["The rabbit was stopped at the border."],
        "nosound": ["The rabbit's all ears, and heard nothing.", "Quiet in there."],
        "ratelimit": ["The guards spotted us.", "Too many trips. The guards are watching."],
        "drm": ["This one's in a safe.", "Vault-grade lock. The rabbit knows its limits."],
        "missing": ["Someone got there first.", "The loot is gone."],
        "already": ["Been there, grabbed that."],
        "network": ["The getaway car won't start.", "Lost the trail."],
        "timeout": ["The rabbit waited, and waited.", "Taking forever. The rabbit gave up."],
        "stopped": ["The rabbit waited, and waited.", "Taking forever. The rabbit gave up."],
        "toolarge": ["Too heavy to carry."],
        "local": ["The rabbit doesn't rob its own house."],
        "invalid": ["That's not a map the rabbit can read."],
        "folder": ["No place to hide the loot."],
        "crash": ["The heist went sideways.", "Well, that didn't go to plan."],
    ]
    private static var turn: [String: Int] = [:]

    /// A line for this reason, or nil when there's nothing funny to say about it.
    static func line(_ reason: String?) -> String? {
        let key = reason ?? "crash"
        guard let options = lines[key] ?? (reason == "failed" || reason == "tool" ? lines["crash"] : nil)
        else { return nil }
        let next = turn[key, default: Int.random(in: 0..<options.count)]
        turn[key] = (next + 1) % options.count
        return options[next % options.count]
    }

    /// "Joke. Plain message", or just the plain message.
    static func say(_ reason: String?, _ message: String) -> String {
        guard let joke = line(reason) else { return message }
        return joke + " " + message
    }
}
