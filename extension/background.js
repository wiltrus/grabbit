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
    const current = port
    current.onMessage.addListener(onHostMessage)
    current.onDisconnect.addListener(() => {
        // Firefox puts the reason on the port, Chromium in runtime.lastError.
        const reason = current.error?.message || ext.runtime.lastError?.message || "Grabbit closed the connection."
        state = { connected: false, error: reason }
        if (port === current) port = null
        retryLater()
    })
    // code is the version that really runs, see renew().
    current.postMessage({ type: "hello", version: ext.runtime.getManifest().version, code: GRABBIT_CODE })
}

// Grabbit replaces the extension's folder when it is updated. When Chrome starts after that, it reads
// the new manifest but goes on with the old code, which it keeps a copy of. Only a reload takes the
// new code. Once per version, so it can never go round in circles.
async function renew() {
    const wanted = ext.runtime.getManifest().version
    if (wanted === GRABBIT_CODE) return
    try {
        const tried = await caches.open("grabbit"), mark = "https://grabbit.invalid/" + wanted
        if (await tried.match(mark)) return
        await tried.put(mark, new Response(""))
        ext.runtime.reload()
    } catch {}
}

function retryLater() {
    setTimeout(connect, retryDelay)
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

// The page script adds this when the pointer is on another site's player. Only the page inside the
// frame knows what plays there, so the same script runs in that one too: the innermost frame with the
// pointer in it. Advertising frames can load forever, so this doesn't wait for long.
const IN_FRAME = "&grabbit-frame"
// And this when the browser didn't remember which stream a video plays. The player does, but only
// scripts that are part of the page can see it. Firefox before 128 can't run one, and does without.
const ASK_PLAYER = "&grabbit-more"

async function insideFrame(tabId, outside, page, world = "ISOLATED") {
    const all = await Promise.race([
        ext.scripting.executeScript({
            target: { tabId, allFrames: true },
            world,
            injectImmediately: true,
            func: grabbitPick,
            args: [GRABBIT_SITES, outside],
        }).catch(() => []),
        new Promise((done) => setTimeout(() => done([]), 1500)),
    ])
    return grabbitInside(all.map((frame) => frame.result), page)
}

async function findLink(tabId, page) {
    const onPage = async (world) => {
        const [frame] = await ext.scripting.executeScript({
            target: { tabId },
            world,
            func: grabbitPick,
            args: [GRABBIT_SITES],
        })
        return typeof frame?.result === "string" ? frame.result : ""
    }
    let link = await onPage("ISOLATED"), ask = onPage
    if (!link || link.includes(IN_FRAME)) {
        const outside = link, inside = await insideFrame(tabId, outside, page)
        if (inside) {
            link = inside
            ask = (world) => insideFrame(tabId, outside, page, world)
        }
    }
    if (link.includes(ASK_PLAYER)) {
        const better = await ask("MAIN").catch(() => "")
        if (typeof better === "string" && better.includes("&grabbit-stream=")) link = better
    }
    return link
}

async function onHostMessage(message) {
    if (message.type === "hello") {
        state = { connected: true, error: "", app: message.version }
        retryDelay = 1000
        return
    }
    // Grabbit was updated and has put a new extension in place of this one. Reads it from disk.
    if (message.type === "reload") return ext.runtime.reload()
    if (message.type === "pictures") return pictures(message.id)
    if (message.type === "file") return file(message)
    if (message.type !== "grab") return
    const reply = { type: "result", id: message.id, focused: false, link: "", page: "", error: "" }
    try {
        const win = await ext.windows.getLastFocused()
        reply.focused = Boolean(win.focused)
        const [tab] = await ext.tabs.query({ active: true, windowId: win.id })
        if (tab) {
            reply.page = (tab.url || "").slice(0, 4096)
            // Without the pointer on it, this page isn't the one that was meant.
            if (!reply.focused) {
                const [over] = await ext.scripting.executeScript({
                    target: { tabId: tab.id },
                    func: () => document.querySelector(":hover:not(x-none)") !== null,
                })
                if (!over?.result) {
                    reply.error = NOT_IN_FRONT
                    port?.postMessage(reply)
                    return
                }
            }
            reply.link = await findLink(tab.id, tab.url || "")
            if (reply.link) answered = message.id
        }
    } catch (e) {
        // Pages like chrome://, about: and the extension stores can't be read by any extension.
        // Without access to websites, no page can.
        reply.error = (await hasAccess()) ? String(e.message || e) : NO_ACCESS
    }
    port?.postMessage(reply)
}

// A site can keep a picture for those who are logged in, and turn Grabbit away. The browser has the login, so it
// fetches the one file the pointer was on, and hands it over: the first of the links that is a file.
let answered = ""
const MOST = 45e6  // grabbit-host takes 64 MB, and base64 makes a third more of it.
async function file({ id, grab, links }) {
    if (!grab || grab !== answered) return  // Another profile or browser found it.
    let link = ""
    for (const url of links.filter((url) => url.startsWith("https://"))) {
        try {
            const answer = await fetch(url, { credentials: "include" })
            const type = (answer.headers.get("content-type") || "").split(";")[0].trim().toLowerCase()
            // A page that asks for a login is a page, not a file.
            if (!answer.ok || !/^(?:(?:image|video|audio)\/|\w+\/octet-stream$)/.test(type) || answer.headers.get("content-length") > MOST) continue
            const bytes = new Uint8Array(await answer.arrayBuffer())
            if (!bytes.length || bytes.length > MOST) continue
            const parts = []
            for (let i = 0; i < bytes.length; i += 8192) parts.push(String.fromCharCode(...bytes.subarray(i, i + 8192)))
            link = "data:" + type + ";base64," + btoa(parts.join(""))
            break
        } catch {}
    }
    port?.postMessage({ type: "file", id, link })
}

// Save All Pictures on Page in Grabbit's menu. Its own question and its own answer, apart from the
// shortcut's. Only ever for the window in front, since no pointer says which page was meant.
async function pictures(id) {
    const reply = { type: "pictures", id, focused: false, page: "", title: "", links: [], error: "" }
    try {
        const win = await ext.windows.getLastFocused()
        reply.focused = Boolean(win.focused)
        const [tab] = await ext.tabs.query({ active: true, windowId: win.id })
        if (!reply.focused || !tab) reply.error = NOT_IN_FRONT
        else {
            reply.page = (tab.url || "").slice(0, 4096)
            const [frame] = await ext.scripting.executeScript({
                target: { tabId: tab.id },
                func: grabbitPictures,
                args: [GRABBIT_SITES],
            })
            reply.links = frame?.result?.links ?? []
            reply.title = (frame?.result?.title ?? "").slice(0, 300)
        }
    } catch (e) {
        reply.error = (await hasAccess()) ? String(e.message || e) : NO_ACCESS
    }
    port?.postMessage(reply)
}

ext.runtime.onStartup.addListener(connect)
ext.runtime.onInstalled.addListener(() => { connect(); showAccess() })
ext.permissions.onAdded?.addListener(showAccess)
ext.permissions.onRemoved?.addListener(showAccess)
ext.runtime.onMessage.addListener((message, _sender, send) => {
    if (message === "status") send(state)
    if (message === "reconnect") { retryDelay = 1000; connect(); send(state) }
})
connect()
showAccess()
renew()
