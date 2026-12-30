// Grabbit's browser extension. The Mac app owns the shortcut. When it is pressed in this
// browser, the app asks the extension (through a small native helper, grabbit-host) which post
// is under the pointer, and the extension answers with its link.
//
// generated/core.js and generated/sites.js are made by scripts/build-extension.py from
// capture.js and sites/*.json, so the browser and Aside use exactly the same rules.
// Chromium runs this file as a service worker and loads them here. Firefox runs it as an event
// page and loads them first, from the manifest.
if (typeof importScripts === "function" && typeof grabbitPick === "undefined") {
    importScripts("generated/core.js", "generated/sites.js")
}

// Firefox has both namespaces. Its browser.* returns promises everywhere.
const ext = globalThis.browser ?? globalThis.chrome
const HOST = "no.wiltrus.grabbit"
const ALL_SITES = { origins: ["<all_urls>"] }
// Firefox lets people install the extension without access to websites. The app shows setup then.
const NO_ACCESS = "no-host-permission"
// Another window has the keyboard: a private one, or one of another profile. The extension only sees its own.
const NOT_IN_FRONT = "not-in-front"
// The page didn't answer in time. The app has its address, and doesn't have to ask macOS for it.
const BUSY = "busy"
// This is the window with the keyboard, and it is looking. Another profile may have answered already that it isn't there.
const WORKING = "working"
// The rabbit was let go in a tab that has been closed since.
const CLOSED = "closed"
let port = null
let retryDelay = 1000
let state = { connected: false, error: "Connecting to Grabbit…" }

function connect() {
    if (port) return
    try {
        port = ext.runtime.connectNative(HOST)
    } catch (e) {
        state = { connected: false, error: String(e.message || e) }
        return retryLater()
    }
    // The browser can lose this in a crash, and then only something that happens there wakes it up. So the browser looks
    // after it once a minute, for as long as Grabbit is there to connect to.
    ext.alarms?.create("connected", { periodInMinutes: 1 })
    const current = port
    current.onMessage.addListener(onHostMessage)
    current.onDisconnect.addListener(() => {
        // Firefox puts the reason on the port, Chromium in runtime.lastError.
        const reason = current.error?.message || ext.runtime.lastError?.message || "Grabbit closed the connection."
        state = { connected: false, error: reason }
        if (port === current) port = null
        ext.alarms?.clear("connected")
        retryLater()
    })
    // code is the version that really runs, see renew().
    current.postMessage({ type: "hello", version: ext.runtime.getManifest().version, code: GRABBIT_CODE })
}

// Grabbit replaces the extension's folder when it is updated. When Chrome starts after that, it reads
// the new manifest but goes on with the old code, which it keeps a copy of. Only a reload takes the
// new code. Once per version, so it can never go round in circles.
async function renew(wanted = ext.runtime.getManifest().version) {
    if (wanted === GRABBIT_CODE) return
    try {
        const tried = await caches.open("grabbit"), mark = "https://grabbit.invalid/" + wanted
        if (await tried.match(mark)) return
        await tried.put(mark, new Response(""))
        ext.runtime.reload()
    } catch {}
}

// Never more than one of these. Something else may have tried in the meantime.
let nextTry = 0
function retryLater() {
    clearTimeout(nextTry)
    nextTry = setTimeout(connect, retryDelay)
    retryDelay = Math.min(retryDelay * 2, 60000)
}

async function hasAccess() {
    try {
        return await ext.permissions.contains(ALL_SITES)
    } catch {
        return true
    }
}

// A "!" on the toolbar icon while the extension can't read pages.
async function showAccess() {
    const ok = await hasAccess()
    try {
        await ext.action.setBadgeText({ text: ok ? "" : "!" })
        if (!ok) await ext.action.setBadgeBackgroundColor({ color: "#e5484d" })
    } catch {}
}

// The answer, or null if it takes longer than this.
async function within(ms, answer) {
    let timer
    const late = new Promise((done) => { timer = setTimeout(done, ms, null) })
    try { return await Promise.race([answer, late]) } finally { clearTimeout(timer) }
}

// Asks every frame of the page. An advertisement can hang in one of them, and the browser keeps all the
// answers until the last one has come. So each frame also tells on its own, and this goes on without the
// late ones: the app doesn't wait for long either.
async function askFrames(tabId, outside, at = null, sites = GRABBIT_SITES) {
    const told = [], tell = String(Math.random())
    const hear = (message, sender) => {
        if (message?.tell === tell) told.push({ frameId: sender.frameId, result: message.answer })
    }
    ext.runtime.onMessage.addListener(hear)
    try {
        return await within(800, ext.scripting.executeScript({
            target: { tabId, allFrames: true },
            injectImmediately: true,
            func: grabbitPick,
            args: [sites, outside, tell, at],
        })) ?? told
    } finally {
        ext.runtime.onMessage.removeListener(hear)
    }
}

// The page script adds this when the pointer is on another site's player. Only the page inside the
// frame knows what plays there, so the same script runs in that one too: the innermost frame with the
// pointer in it.
const IN_FRAME = "&grabbit-frame"
// And this when the browser didn't remember which stream a video plays. The player does, but only
// scripts that are part of the page can see it. Firefox before 128 can't run one, and does without.
const ASK_PLAYER = "&grabbit-more"

// pulled: not what the pointer is on, but where the rabbit was let go. follow() in the page remembers that place.
// alone: only one picture of a post is wanted, so only that one is shown to be taken.
async function findLink(tabId, page, pulled = false, alone = false) {
    const sites = alone ? GRABBIT_SITES.map((site) => ({ ...site, alone })) : GRABBIT_SITES
    const run = async (func, args, frameIds, world = "ISOLATED") => {
        const [frame] = await ext.scripting.executeScript({
            target: { tabId, ...(frameIds && { frameIds }) },
            world,
            injectImmediately: true,  // What the pointer is on is there, even if the page is still loading.
            func,
            args,
        })
        return frame?.result
    }
    const askPage = async (world, frameIds, outside = null) => {
        // The page's own scripts don't know the place. If the page has moved on, that is where the thing is now.
        const at = pulled && (world === "MAIN" ? await run(() => globalThis.grabbitGot ? grabbitGot.place() : globalThis.grabbitAt ?? true, [], frameIds) : true)
        return at === null ? "" : run(grabbitPick, [sites, outside, null, at], frameIds, world)
    }
    // The browser shows a document in a reader of its own, where nobody else may look. Its address is all there is to know.
    const document = /^https:\/\/[^?#]+\.pdf(?:[?#]|$)/i.test(page) && !pulled ? page.split("#")[0] + "#grabbit-from=" + encodeURIComponent(page.split("#")[0]) : ""
    let link = await askPage("ISOLATED").catch((e) => { if (document) return ""; throw e }), on = 0, ask = () => askPage("MAIN")
    // A page can have a name like one: /wiki/File:Report.pdf
    if (!link && document && !/html/.test(await run(() => globalThis.document.contentType, []).catch(() => ""))) link = document
    if (typeof link !== "string") link = ""
    // It was let go on the page itself, and there is nothing there. A frame that the rabbit passed can think it's still in it.
    if (!link && pulled && await run(() => globalThis.grabbitGot?.here, [])) return ""
    if (!link || link.includes(IN_FRAME)) {
        const outside = link, all = await askFrames(tabId, outside, pulled, sites).catch(() => [])
        const answers = all.map((frame) => frame.result), inside = grabbitInside(answers, page)
        if (inside) {
            const right = all.find((frame) => frame.result?.link && inside.startsWith(frame.result.link))
            link = inside
            on = right?.frameId ?? 0
            ask = async () => grabbitInside([await askPage("MAIN", [right.frameId], outside)], page)
        } else if (link) link = grabbitStill(answers, link)
    }
    if (link.includes(ASK_PLAYER)) {
        const better = await ask().catch(() => "")
        const same = !pulled || better?.split("#")[0] === link.split("#")[0]  // Something else can have come in its place.
        if (typeof better === "string" && better.includes("&grabbit-stream=") && same) link = better
    }
    return link.startsWith("data:image/png,#") ? (await within(4000, shoot(tabId, on, link))) || "" : link
}

// What nobody can read, but anyone can see: cut out of a picture of the page. See asShown() and grabbitReady() in capture.js.
// One at a time: what is out of sight for one of them has to be back before the next.
let lastShot = null
async function shoot(tabId, frameId, link) {
    const before = lastShot, own = lastShot = (async () => { await before; return await within(3500, cutOut(tabId, frameId, link).catch(() => "")) })()
    return await own || ""
}
async function cutOut(tabId, frameId, link, again = true) {
    const tab = await ext.tabs.get(tabId)
    if (tab.active === false) return ""  // Chrome only gives a picture of the one in use.
    const run = (func, frameIds, args = []) => ext.scripting.executeScript({ target: { tabId, ...(frameIds ? { frameIds } : { allFrames: true }) }, injectImmediately: true, func, args }).then((all) => all.map((frame) => frame?.result))
    let [ready] = await run(grabbitReady, [frameId]), around = [], stays = false
    const own = ready && !ready.depth ? [0] : undefined  // In a frame, those around it have a part in it.
    try {
        // An advertisement can hang in one of the frames.
        const pages = !ready ? [] : own ? await run(grabbitWhere, own, [""]) : await within(800, run(grabbitWhere, own, [String(Math.random())])) ?? []
        if (ready?.depth) around = await within(800, run(grabbitReady, own, [true])) ?? []
        const place = ready && grabbitPlaced(ready, pages, around)
        if (!place) return ""
        // Chrome gives two of them a second.
        const take = async (tries) => {
            try { return await ext.tabs.captureVisibleTab(tab.windowId, { format: "png" }) } catch (e) {
                if (!tries) throw e
                await new Promise((done) => setTimeout(done, 550))
                return take(tries - 1)
            }
        }
        const picture = await take(2)
        if ((await ext.tabs.get(tabId)).active === false) return ""  // Someone went on to another one meanwhile.
        // Someone can have scrolled, or gone to another page. Then there is something else in that place.
        const now = await run(grabbitDone, own), was = [ready, ...around].filter(Boolean).map((one) => one.box)
        stays = was.every((box) => now.some((other) => other?.every((n, i) => Math.abs(n - box[i]) < 1.5)))
        if (!stays) return again ? await cutOut(tabId, frameId, link, false) : ""
        const page = await createImageBitmap(await (await fetch(picture)).blob())
        const [x, y, width, height] = place.map((n) => Math.round(n * page.width)), wide = Math.min(width, page.width - x), high = Math.min(height, page.height - y)
        const canvas = new OffscreenCanvas(wide, high), paper = canvas.getContext("2d")
        paper.drawImage(page, -x, -y)
        // All one colour is nothing.
        const dots = new Uint32Array(paper.getImageData(0, 0, wide, high).data.buffer)
        if (dots.every((dot) => dot === dots[0])) return ""
        run(() => { globalThis.grabbitShot?.flash?.(); delete globalThis.grabbitShot }, [frameId]).catch(() => {})
        const file = async (how) => new Uint8Array(await (await canvas.convertToBlob(how)).arrayBuffer())
        let kind = "png", bytes = await file({ type: "image/png" })
        if (bytes.length > MOST) [kind, bytes] = ["jpeg", await file({ type: "image/jpeg", quality: 0.95 })]
        return `data:image/${kind};base64,${inBase64(bytes)}#${link.split("#")[1].replace("&grabbit-shot", "&grabbit-shown")}`
    } finally { if (!stays) run(grabbitDone, own).catch(() => {}) }
}

// What the pointer was on when there was nothing to take, for Grabbit's log on this Mac.
async function sight(tabId, pulled) {
    const [page] = await ext.scripting.executeScript({ target: { tabId }, injectImmediately: true, func: grabbitSeen, args: [pulled] })
    return page?.result
}

// Save Video Frame. Every frame of the page tells about its video, and the one that was meant takes the picture.
async function findMoment(tabId, page) {
    const asked = Date.now()
    // The page may be busy. The frames only get a moment, so that starts when it answers.
    await ext.scripting.executeScript({ target: { tabId }, injectImmediately: true, func: () => true })
    const all = await askFrames(tabId, { moment: "look" })
    const right = all[grabbitShowing(all.map((frame) => frame.result))]
    if (!right) return ""
    const [frame] = await ext.scripting.executeScript({
        target: { tabId, frameIds: [right.frameId] },
        injectImmediately: true,
        func: grabbitPick,
        args: [GRABBIT_SITES, { moment: "take", from: page.split("#")[0], asked }],
    })
    return typeof frame?.result === "string" ? frame.result : ""
}

// Two pages can share a window, side by side. Only the one in use is active, but both of them show.
async function sharing(tab) {
    const all = tab.splitViewId >= 0 ? await ext.tabs.query({ windowId: tab.windowId }).catch(() => []) : []
    const both = all.filter((one) => one.splitViewId === tab.splitViewId)
    return both.length ? both : [tab]
}

// And then it's the one with the pointer on it that is meant.
async function meant(tab) {
    const other = (await sharing(tab)).find((one) => one.id !== tab.id)
    const has = (one) => within(300, isOver(one.id).catch(() => false))
    return other && await has(other) && !await has(tab) ? other : tab
}
async function isOver(tabId) {
    const [over] = await ext.scripting.executeScript({
        target: { tabId },
        injectImmediately: true,
        func: () => document.querySelector(":hover:not(x-none)") !== null,
    })
    return Boolean(over?.result)
}

async function onHostMessage(message) {
    if (message.type === "hello") {
        state = { connected: true, error: "", app: message.version }
        retryDelay = 1000
        // This slept while Grabbit was updated. It didn't hear that, and all of it is old.
        if (message.version?.localeCompare(GRABBIT_CODE, "en", { numeric: true }) > 0) renew(message.version)
        return
    }
    // Grabbit was updated and has put a new extension in place of this one. Reads it from disk.
    if (message.type === "reload") return ext.runtime.reload()
    if (message.type === "pictures") return pictures(message.id)
    if (message.type === "shelf") return onShelf(message)
    if (message.type === "file") return file(message)
    if (message.type === "pull") return pullOut(message.id)
    if (message.type === "place") return putDown(message)
    if (message.type === "back") return putBack(message.id)
    if (message.type !== "grab" && message.type !== "moment") return
    const reply = { type: "result", id: message.id, focused: false, link: "", page: "", error: "" }
    const pulled = Boolean(message.pull)
    try {
        const win = pulled ? { focused: true } : await inUse()
        if (!win) {
            reply.error = NOT_IN_FRONT
            port?.postMessage(reply)
            return
        }
        reply.focused = Boolean(win.focused)
        if (reply.focused && !pulled) port?.postMessage({ ...reply, error: WORKING })
        const [tab] = pulled ? [await ext.tabs.get(message.tab)] : await Promise.all((await ext.tabs.query({ active: true, windowId: win.id })).map(meant))
        if (tab) {
            reply.page = (tab.url || "").slice(0, 4096)
            reply.hidden = Boolean(tab.incognito)
            // Without the pointer on it, this page isn't the one that was meant.
            if (!reply.focused && !await isOver(tab.id)) {
                reply.error = NOT_IN_FRONT
                port?.postMessage(reply)
                return
            }
            // The app waits for 6 seconds.
            const find = message.type === "moment" ? findMoment : async (...one) => grabbitWhole(await findLink(...one), (src, kind) => pictureIn(src, tab, kind))
            const link = await within(5000, find(tab.id, tab.url || "", pulled, Boolean(message.alone)))
            if (link === null) reply.error = BUSY
            else if (link) { reply.link = link; remember(message.id, link, reply.page, tab.incognito) }
            else if (message.type === "grab") reply.seen = await within(400, sight(tab.id, pulled)).catch(() => "") || ""
        }
    } catch (e) {
        // Pages like chrome://, about: and the extension stores can't be read by any extension.
        // Without access to websites, no page can.
        const gone = pulled && !await ext.tabs.get(message.tab).catch(() => null)
        reply.error = gone ? CLOSED : (await hasAccess()) ? String(e.message || e) : NO_ACCESS
    }
    port?.postMessage(reply)
}

function inBase64(bytes) {
    const parts = []
    for (let i = 0; i < bytes.length; i += 8192) parts.push(String.fromCharCode(...bytes.subarray(i, i + 8192)))
    return btoa(parts.join(""))
}

// A site can keep a picture for those who are logged in, and turn Grabbit away. The browser has the login, so it
// fetches the one file the pointer was on, and hands it over: the first of the links that is a file.
// Any program on the Mac can ask, so it's only for what was just found here, once, and only from the sites it is on.
const answered = new Map()
function remember(grab, link, page, hidden) {
    let text = link.startsWith("data:") ? "" : link
    // Each part by itself: a percent sign in the words about a picture can't be decoded twice.
    for (const part of link.split("&")) try { text += " " + decodeURIComponent(decodeURIComponent(part)) } catch {}
    const sites = [page, ...text.match(/https:\/\/[^\s"'<>&#/?]+/g) ?? []].map(siteOf).filter(Boolean)
    answered.set(grab, { sites: new Set(sites), at: Date.now(), hidden })
    while (answered.size > 30) answered.delete(answered.keys().next().value)
}
// example.com for img.example.com, and example.co.uk for img.example.co.uk.
function siteOf(link) {
    try {
        const { protocol, hostname } = new URL(link), parts = hostname.split(".")
        if (protocol !== "https:" || parts.length < 2) return ""
        return parts.slice(parts.length > 2 && /^(?:com?|org|net|gov|edu|ac|or|ne|go|gob)$/.test(parts.at(-2)) ? -3 : -2).join(".")
    } catch { return "" }
}

const MOST = 45e6  // grabbit-host takes 64 MB, and base64 makes a third more of it.
// What is fetched here goes with the login and the cache of the ordinary windows. For a private one it does without both.
const HIDDEN = { credentials: "omit", cache: "no-store" }
// One that is part of a drawing, or a font for its words. Never on to another address, which could be on the local network.
async function pictureIn(src, tab, kind) {
    const answer = await fetch(src, { redirect: "error", credentials: "omit", signal: AbortSignal.timeout(2000), ...(tab.incognito && HIDDEN) }), type = answer.headers.get("content-type") || ""
    return answer.ok && (/^(?:font|css)$/.test(kind) || /^image\//.test(type)) && !(answer.headers.get("content-length") > 1e7) && "data:" + type.split(";")[0] + ";base64," + inBase64(new Uint8Array(await answer.arrayBuffer()))
}
async function file({ id, grab, links }) {
    const found = answered.get(grab)
    if (!found) return  // Another profile or browser found it.
    answered.delete(grab)
    // A download can have waited for others before it was turned away.
    const right = Date.now() - found.at < 3600e3 ? links.filter((url) => found.sites.has(siteOf(url))) : []
    let link = ""
    for (const url of right) {
        try {
            const answer = await fetch(url, found.hidden ? HIDDEN : { credentials: "include" })
            const type = (answer.headers.get("content-type") || "").split(";")[0].trim().toLowerCase()
            // A page that asks for a login is a page, not a file.
            if (!answer.ok || !/^(?:(?:image|video|audio)\/|\w+\/octet-stream$)/.test(type) || answer.headers.get("content-length") > MOST) continue
            const bytes = new Uint8Array(await answer.arrayBuffer())
            if (!bytes.length || bytes.length > MOST) continue
            link = "data:" + type + ";base64," + inBase64(bytes)
            break
        } catch {}
    }
    port?.postMessage({ type: "file", id, link })
}

// The rabbit has been pulled out of the menu bar, and may be let go on something in one of the windows here. Grabbit
// draws it, and lights up what it is over. This tells what that is, sends a picture of it for the rabbit to run off
// with, and the link when Grabbit asks for it as usual. See follow() in capture.js.
let out = null

function pullOut(id) {
    const old = out, now = out = { id, since: Date.now(), tabs: new Set(), heard: new Set(), shut: new Set(), on: null, sent: "", sentAt: 0, shot: null, took: [], timer: 0 }
    if (old) leave(old)
    now.asked = ext.tabs.query({ active: true }).catch(() => []).then((tabs) => Promise.all(tabs.map((tab) => followBoth(now, tab))))
}

async function followBoth(now, tab) {
    follow(now, tab)
    for (const one of await sharing(tab)) follow(now, one)
}

function follow(now, tab) {
    if (out !== now || now.tabs.has(tab.id)) return
    now.tabs.add(tab.id)
    ext.scripting.executeScript({
        target: { tabId: tab.id, allFrames: true },
        injectImmediately: true,
        func: grabbitFollow,
        args: [GRABBIT_SITES, now.id],
    }).catch(async () => {
        const error = (await hasAccess()) ? "unreadable" : NO_ACCESS, win = await ext.windows.get(tab.windowId).catch(() => ({}))
        const shares = (await sharing(tab)).length > 1
        if (out !== now || now.heard.has(tab.id)) return  // Only a frame in it was gone.
        if (error !== NO_ACCESS) {
            now.shut.add(tab.id)
            if (shares) return  // The other page in that window may be the one that is meant. putDown() knows.
        }
        port?.postMessage({ type: "sight", id: now.id, tab: tab.id, error, window: [win.left ?? 0, win.top ?? 0, win.width ?? 0, win.height ?? 0] })
    })
}

// Grabbit may have quit without telling that the rabbit is back. A page that is loaded much later has its drags to itself.
const stillOut = () => out && Date.now() - out.since < 90000 ? out : null

// Another tab was opened, or the rabbit was held over one until it came to the front.
ext.tabs.onActivated.addListener(async ({ tabId }) => {
    const now = stillOut(), tab = now && await ext.tabs.get(tabId).catch(() => null)
    if (tab) followBoth(now, tab)
})

// Or it was loaded again.
ext.tabs.onUpdated.addListener(async (tabId, change, tab) => {
    const now = stillOut()
    if (shelf?.tab === tabId && change.status) stillThere(shelf)
    if (!now || !change.status || !(tab.active || (await sharing(tab)).some((one) => one.active))) return
    now.tabs.delete(tabId)
    now.shut.delete(tabId)
    follow(now, tab)
})

// What a page tells about it.
function hear(what, tab) {
    const now = out
    if (!now || what.grabbit !== now.id || !tab) return
    const { grabbit, ...sight } = what, { thing, turns, dropped } = sight
    now.heard.add(tab.id)
    if (what.again) {  // A frame there is new. The ones that have it already do nothing.
        now.tabs.delete(tab.id)
        return follow(now, tab)
    }
    port?.postMessage({ type: "sight", id: now.id, tab: tab.id, ...sight })
    const page = [tab.id, turns].join(), name = thing && [page, thing.key, ...thing.box.map(Math.round)].join()
    const same = now.on?.name === name, old = thing?.kind === "video" && Date.now() - now.sentAt > 1200
    now.on = thing && { name, page, tab, thing, ratio: sight.ratio }
    if (same && !dropped && !old) return
    clearTimeout(now.timer)
    // Not for everything it passes on the way.
    if (thing && (now.sent !== name || old)) now.timer = setTimeout(picture, dropped || sight.free ? 0 : 60, now, dropped || sight.free)
}

// A picture of what it is over. One of the page serves for everything on it, until the page is scrolled or a video has
// gone on. Chrome gives two of them a second. One is kept for when the rabbit is let go.
async function picture(now, last) {
    const on = now.on
    if (out !== now || !on) return
    if (on.tab.active === false) return  // Of two that share the window, Chrome only gives a picture of the one in use.
    const age = now.shot?.page === on.page ? Date.now() - now.shot.at : Infinity
    try {
        if (age > (on.thing.kind === "video" ? 1200 : 5000)) {
            const wait = (now.took.at(last ? -2 : -1) ?? 0) + 1050 - Date.now()
            if (wait > 0) { now.timer = setTimeout(picture, wait, now, last); return }
            const at = Date.now()
            now.took.push(at)
            const page = await ext.tabs.captureVisibleTab(on.tab.windowId, { format: "jpeg", quality: 85 })
            now.shot = { page: on.page, at, image: await createImageBitmap(await (await fetch(page)).blob()) }
            if (now.on?.page !== on.page) return picture(now, last)
        }
        const { thing, name, ratio, tab } = now.on, [x, y, width, height] = thing.box.map((n) => n * ratio)
        const less = Math.min(1, 1600 / Math.max(width, height)), size = (n) => Math.max(1, Math.round(n * less))
        const canvas = new OffscreenCanvas(size(width), size(height))
        canvas.getContext("2d").drawImage(now.shot.image, x, y, width, height, 0, 0, canvas.width, canvas.height)
        const bytes = new Uint8Array(await (await canvas.convertToBlob({ type: "image/jpeg", quality: 0.85 })).arrayBuffer())
        if (out !== now) return
        now.sent = name
        now.sentAt = now.shot.at
        port?.postMessage({ type: "loot", id: now.id, tab: tab.id, key: thing.key, link: "data:image/jpeg;base64," + inBase64(bytes) })
    } catch {}  // The rabbit then runs off with a blank card.
}

// The window that was used last. In Firefox that can be a private one, and then there is only an error.
const inUse = () => ext.windows.getLastFocused().catch(() => null)

// It was let go before the page was listening, or before the browser knew that there was something to take. Then only
// Grabbit knows the place: on the screen, and in which window. Two windows can have the same place. The one behind is
// hidden, and the one that was used last is likely to be in front. all is how many the browser has in that place. When
// that is more than there are here, one of them is private or another profile's, and only a page that shows will do.
// In Firefox every page shows, also one that is behind, so there it takes a last window that isn't private.
async function putDown({ id, at, window: frame, dots, all = 0 }) {
    const now = out
    if (!now || now.id !== id) return
    await now.asked
    const last = await inUse(), there = []
    for (const tabId of now.tabs) {
        const tab = await ext.tabs.get(tabId).catch(() => null), win = tab?.active && await ext.windows.get(tab.windowId).catch(() => null)
        if (win && [win.left, win.top, win.width, win.height].every((n, i) => Math.abs(n - frame[i]) <= 3)) there.push([win.id === last?.id, ...half(await sharing(tab), frame, at)])
    }
    const put = (tabId, frame, hidden) => ext.scripting.executeScript({
        target: { tabId },
        injectImmediately: true,
        func: (hidden, ...where) => Boolean((hidden || !document.hidden) && globalThis.grabbitPlace) && (globalThis.grabbitPlace(...where), true),
        args: [hidden, at, frame, dots],
    }).then(([done]) => done?.result, () => false)
    there.sort(([a], [b]) => b - a)
    // The page may be busy, and another profile's extension is asked too. So it's told first that the window is one of
    // these, and which page is there.
    const tell = (known) => port?.postMessage({ type: "sight", id, known, tab: known ? there[0][1] : 0 })
    const more = all > there.length
    if (more && !last) return tell(false)
    if (there.length) tell(true)
    // Nobody may read the page in front, and then it isn't the one behind it either.
    if (now.shut.has(there[0]?.[1])) return port?.postMessage({ type: "sight", id, tab: there[0][1], error: "unreadable", window: frame })
    const shut = there.some(([, tabId]) => now.shut.has(tabId))
    for (const hidden of more ? [false] : [false, true]) for (const [used, tabId, frame] of there) {
        if (hidden && shut && !used) continue
        if (out !== now || await put(tabId, frame, hidden)) return
    }
    tell(false)
}

// The page that has that place in the window, and its part of it. Of two that share the window, the first is on the left,
// or on top. There is a little edge around each.
function half([first, second], [left, top, width, height], [x, y]) {
    if (!second) return [first.id, [left, top, width, height]]
    const [a, b] = [first.width || 0, second.width || 0]
    if (a + b < width) {
        const cut = (width + a - b) / 2
        return x < left + cut ? [first.id, [left, top, cut, height]] : [second.id, [left + cut, top, width - cut, height]]
    }
    const cut = height - second.height - 23
    return y < top + cut ? [first.id, [left, top, width, cut]] : [second.id, [left, top + cut, width, height - cut]]
}

// The rabbit is back in the menu bar.
function putBack(id) {
    if (!out || out.id !== id) return
    const old = out
    out = null
    leave(old)
}

function leave(old) {
    clearTimeout(old.timer)
    for (const tabId of old.tabs) {
        ext.scripting.executeScript({ target: { tabId, allFrames: true }, injectImmediately: true, func: (id) => { globalThis.grabbitLeave?.(id) }, args: [old.id] }).catch(() => {})
    }
}

// Save All Pictures in Grabbit's menu. Its own question and its own answer, apart from the
// shortcut's. Only ever for the window in front, since no pointer says which page was meant.
async function pictures(id) {
    const reply = { type: "pictures", id, focused: false, page: "", title: "", links: [], error: "" }
    try {
        const win = await inUse()
        reply.focused = Boolean(win?.focused)
        const [tab] = win ? await ext.tabs.query({ active: true, windowId: win.id }) : []
        if (!reply.focused || !tab) reply.error = NOT_IN_FRONT
        else {
            reply.page = (tab.url || "").slice(0, 4096)
            reply.hidden = Boolean(tab.incognito)
            const look = (injectImmediately) => ext.scripting.executeScript({
                target: { tabId: tab.id },
                injectImmediately,
                func: grabbitPictures,
                args: [GRABBIT_SITES, id],
            })
            // Every picture, once the page has loaded. One that takes too long gives what it has.
            const [frame] = await within(2500, look(false)) ?? await look(true)
            const found = frame?.result
            reply.links = found?.links ?? []
            reply.title = (found?.title ?? "").slice(0, 300)
            if (found?.sizes) {
                Object.assign(reply, { sizes: found.sizes.flat(), more: found.more })
                shelf = { id, tab: tab.id }
            }
        }
    } catch (e) {
        reply.error = (await hasAccess()) ? String(e.message || e) : NO_ACCESS
    }
    port?.postMessage(reply)
}

// The window to pick from is open, for that page. It wants small copies of the pictures, and the ones further down. See
// shelf() in capture.js, which stays in the page until the window is closed. what: small, browse, stop or leave.
let shelf = null
async function onShelf({ id, what, links }) {
    const now = shelf?.id === id ? shelf : null
    if (what === "leave") shelf = now ? null : shelf
    if (!now) return what === "leave" || port?.postMessage({ type: "shelf", id, gone: true })
    const there = await onPage(now, (id, what, links) => {
        if (globalThis.grabbitShelf?.id !== id) return null
        const done = grabbitShelf[what](links)
        return what === "browse" ? done.then(() => true) : true
    }, [id, what, links ?? null])
    // Someone closed the page, or opened another one there.
    if (!there && what !== "leave") port?.postMessage({ type: "shelf", id, gone: true })
}
// The browser can keep the page as it was, for when someone goes back, and then it never answers.
async function stillThere(now) {
    if (!await onPage(now, (id) => globalThis.grabbitShelf?.id === id, [now.id]) && shelf === now) port?.postMessage({ type: "shelf", id: now.id, gone: true })
}
function onPage({ tab }, func, args) {
    return ext.scripting.executeScript({ target: { tabId: tab }, injectImmediately: true, func, args }).then(([frame]) => frame?.result, () => null)
}
// What the page tells. One it can't read itself is fetched here, and goes back to be made small. The login goes along only
// to where the page has shown that picture from, and never on to another address: a site could send it anywhere.
async function heardShelf({ id, fetch: wanted, ...told }, tab) {
    const now = shelf
    if (!now || now.id !== id || now.tab !== tab?.id) return
    if (!wanted) return port?.postMessage({ type: "shelf", id, ...told })
    const { link, src, loaded } = wanted
    let type = "", text = ""
    try {
        const answer = grabbitMayFetch(src) && await fetch(src, { cache: "force-cache", redirect: "error", credentials: loaded ? "include" : "omit", signal: AbortSignal.timeout(8000), ...(tab.incognito && HIDDEN) })
        if (answer?.ok && !(answer.headers.get("content-length") > MOST)) {
            const bytes = new Uint8Array(await answer.arrayBuffer())
            if (bytes.length < MOST) [type, text] = [answer.headers.get("content-type") || "", inBase64(bytes)]
        }
    } catch {}
    onPage(now, (id, ...file) => { if (globalThis.grabbitShelf?.id === id) grabbitShelf.file(...file) }, [id, link, type, text])
}

ext.runtime.onStartup.addListener(connect)
// Someone who comes back from opening Grabbit doesn't have to wait for the next try. The browser may also have stopped
// this, and then only something that happens wakes it up.
ext.windows?.onFocusChanged?.addListener(connect)
ext.alarms?.onAlarm.addListener(connect)
ext.runtime.onInstalled.addListener(() => { connect(); showAccess() })
ext.permissions.onAdded?.addListener(showAccess)
ext.permissions.onRemoved?.addListener(showAccess)
ext.runtime.onMessage.addListener((message, sender, send) => {
    if (message?.pull) hear(message.pull, sender.tab)
    if (message?.shelf) heardShelf(message.shelf, sender.tab)
    if (message === "status") send(state)
    if (message === "reconnect") { retryDelay = 1000; connect(); send(state) }
})
connect()
showAccess()
renew()
