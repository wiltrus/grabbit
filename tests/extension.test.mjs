// Builds the browser extension and runs its page script on small fake pages.
import { after, test } from "node:test"
import assert from "node:assert/strict"
import { execFileSync } from "node:child_process"
import { mkdtempSync, readFileSync, rmSync } from "node:fs"
import { tmpdir } from "node:os"
import { join } from "node:path"
import vm from "node:vm"
import { JSDOM } from "jsdom"

const root = new URL("..", import.meta.url).pathname
const temp = mkdtempSync(join(tmpdir(), "grabbit-ext-"))
after(() => rmSync(temp, { recursive: true, force: true }))
const out = join(temp, "extension")
execFileSync("python3", ["-I", root + "scripts/build-extension.py", out])
const firefox = join(temp, "extension-firefox")
execFileSync("python3", ["-I", root + "scripts/build-extension.py", "--firefox", firefox])
const core = readFileSync(join(out, "generated/core.js"), "utf8")
const sites = readFileSync(join(out, "generated/sites.js"), "utf8")

function pick(url, html) {
    const dom = new JSDOM(html, { url, runScripts: "outside-only" })
    dom.window.eval(core + "\n" + sites + "\nwindow.__result = grabbitPick(GRABBIT_SITES)")
    return dom.window.__result
}

test("the page script finds the open post", () => {
    assert.equal(pick("https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=5", "<body></body>"),
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ")
    assert.equal(pick("https://no.pinterest.com/pin/190066046753121545/", "<body></body>"),
        "https://www.pinterest.com/pin/190066046753121545/")
})

test("the page script says which picture of a post the pointer is on", () => {
    const post = "https://mastodon.social/@Gargron/117836567239385294", src = "https://files.mastodon.social/a/42fe06f0e16a1403.jpeg"
    const dom = new JSDOM(`<img src="${src}">`, { url: post, runScripts: "outside-only" }), img = dom.window.document.querySelector("img")
    img.getBoundingClientRect = () => ({ left: 0, top: 0, width: 600, height: 600, right: 600, bottom: 600 })
    dom.window.document.elementFromPoint = () => img
    dom.window.document.elementsFromPoint = () => [img]
    dom.window.eval(core + "\n" + sites + "\nwindow.__result = grabbitPick(GRABBIT_SITES, undefined, null, { x: 5, y: 5 })")
    assert.equal(dom.window.__result, post + "#grabbit-from=" + encodeURIComponent(post) + "&grabbit-one&grabbit-image=" + encodeURIComponent(src))
})

test("the page script returns nothing on pages it doesn't know", () => {
    assert.equal(pick("https://example.com/", "<body></body>"), "")
})

test("the background and popup scripts parse", () => {
    for (const file of ["background.js", "popup.js"]) {
        execFileSync("node", ["--check", join(out, file)])
    }
    const manifest = JSON.parse(readFileSync(join(out, "manifest.json"), "utf8"))
    assert.equal(manifest.background.service_worker, "background.js")
})

test("the Firefox build's scripts parse", () => {
    for (const file of ["background.js", "popup.js", "generated/core.js", "generated/sites.js"]) {
        execFileSync("node", ["--check", join(firefox, file)])
    }
    const manifest = JSON.parse(readFileSync(join(firefox, "manifest.json"), "utf8"))
    assert.deepEqual(manifest.background.scripts, ["generated/core.js", "generated/sites.js", "background.js"])
    assert.equal(manifest.background.service_worker, undefined)
    assert.equal(manifest.browser_specific_settings.gecko.id, "grabbit@wiltrus.no")
})

// A fake browser, just enough for background.js to start and say hello to grabbit-host.
function fakeBrowser() {
    const listener = () => ({ addListener() {} })
    const sent = [], reloads = [], hear = [], focus = [], told = new Set()
    const api = {
        runtime: {
            connectNative: () => ({
                onMessage: { addListener: (f) => hear.push(f) }, onDisconnect: listener(), postMessage: (m) => sent.push(m),
            }),
            reload: () => reloads.push(1),
            getManifest: () => ({ version: "1" }),
            onStartup: listener(), onInstalled: listener(),
            onMessage: { addListener: (f) => told.add(f), removeListener: (f) => told.delete(f) },
        },
        permissions: { contains: async () => true, onAdded: listener(), onRemoved: listener() },
        action: { setBadgeText: async () => {}, setBadgeBackgroundColor: async () => {} },
        tabs: { onActivated: listener(), onUpdated: listener() },
        windows: { onFocusChanged: { addListener: (f) => focus.push(f) } },
    }
    return { api, sent, reloads, hear, told, focus }
}

test("the extension reads itself again when the app asks", () => {
    const chrome = fakeBrowser()
    vm.runInNewContext(readFileSync(join(out, "background.js"), "utf8"), { chrome: chrome.api, clearTimeout, setTimeout, GRABBIT_CODE: "1", importScripts() {} })
    chrome.hear[0]({ type: "hello", version: "2" })
    assert.equal(chrome.reloads.length, 0)
    chrome.hear[0]({ type: "reload" })
    assert.equal(chrome.reloads.length, 1)
})

test("someone who comes back to the browser doesn't wait for the next try", () => {
    const chrome = fakeBrowser(), { connectNative } = chrome.api.runtime
    chrome.api.runtime.connectNative = () => { throw new Error("Specified native messaging host not found.") }
    const tries = new Set(), wait = (f) => { const one = { f }; tries.add(one); return one }
    vm.runInNewContext(readFileSync(join(out, "background.js"), "utf8"), { chrome: chrome.api, clearTimeout: (one) => tries.delete(one), setTimeout: wait, GRABBIT_CODE: "1", importScripts() {} })
    assert.equal(chrome.sent.length, 0)
    // Grabbit may be gone for good, and then this would never sleep again.
    for (let n = 0; n < 5; n++) chrome.focus[0](n)
    assert.equal(tries.size, 1)
    chrome.api.runtime.connectNative = connectNative
    chrome.focus[0](1)
    chrome.focus[0](-1)
    assert.deepEqual(chrome.sent.map((one) => one.type), ["hello"])
})

test("an extension that the browser lost in a crash is woken up again, but not when Grabbit is gone", () => {
    const chrome = fakeBrowser(), alarms = new Map(), wakes = [], gone = [], { connectNative } = chrome.api.runtime
    chrome.api.alarms = { create: (name, about) => alarms.set(name, about.periodInMinutes), clear: (name) => alarms.delete(name), onAlarm: { addListener: (f) => wakes.push(f) } }
    chrome.api.runtime.connectNative = () => ({ ...connectNative(), onDisconnect: { addListener: (f) => gone.push(f) } })
    vm.runInNewContext(readFileSync(join(out, "background.js"), "utf8"), { chrome: chrome.api, clearTimeout() {}, setTimeout() {}, GRABBIT_CODE: "1", importScripts() {} })
    assert.deepEqual([...alarms.values()], [1])
    // Still there, so nothing happens.
    wakes[0]()
    assert.equal(chrome.sent.length, 1)
    gone[0]()
    assert.equal(alarms.size, 0)
    assert.ok(JSON.parse(readFileSync(join(out, "manifest.json"), "utf8")).permissions.includes("alarms"))
})

test("old code under a new manifest reloads itself, once", async () => {
    const run = async (manifest, marks, app) => {
        const chrome = fakeBrowser()
        chrome.api.runtime.getManifest = () => ({ version: manifest })
        const context = vm.createContext({ chrome: chrome.api, clearTimeout, setTimeout, Response, caches: {
            open: async () => ({ match: async (k) => marks.has(k), put: async (k) => marks.add(k) }),
        } })
        for (const file of ["generated/core.js", "generated/sites.js", "background.js"]) {
            vm.runInContext(readFileSync(join(out, file), "utf8"), context)
        }
        if (app) chrome.hear[0]({ type: "hello", version: app })
        await new Promise((r) => setTimeout(r, 20))
        return { reloads: chrome.reloads.length, code: chrome.sent[0].code }
    }
    const version = readFileSync(root + "VERSION", "utf8").trim(), marks = new Set()
    assert.deepEqual(await run(version, marks), { reloads: 0, code: version })
    assert.equal((await run("99.0", marks)).reloads, 1)
    assert.equal((await run("99.0", marks)).reloads, 0)
    // It slept while Grabbit was updated, so nobody told it. The browser still has the old manifest too.
    assert.equal((await run(version, marks, "98.0")).reloads, 1)
    assert.equal((await run(version, marks, "98.0")).reloads, 0)
    assert.equal((await run(version, marks, "0")).reloads, 0)
})

test("background.js loads the page script only where nothing loaded it yet", () => {
    // Chromium: a service worker that loads the generated scripts itself.
    const chrome = fakeBrowser()
    const imported = []
    vm.runInNewContext(readFileSync(join(out, "background.js"), "utf8"), {
        chrome: chrome.api, clearTimeout, setTimeout, GRABBIT_CODE: "1", importScripts: (...files) => imported.push(...files),
    })
    assert.deepEqual(imported, ["generated/core.js", "generated/sites.js"])
    assert.equal(chrome.sent[0].type, "hello")

    // Firefox: an event page. The manifest loads the generated scripts first. No importScripts.
    const firefoxBrowser = fakeBrowser()
    const context = vm.createContext({ chrome: {}, browser: firefoxBrowser.api, clearTimeout, setTimeout })
    for (const file of ["generated/core.js", "generated/sites.js", "background.js"]) {
        vm.runInContext(readFileSync(join(firefox, file), "utf8"), context)
    }
    assert.equal(firefoxBrowser.sent[0].type, "hello")
    assert.equal(typeof vm.runInContext("grabbitPick", context), "function")
})

test("a page in a window behind only counts when the pointer is on it", async () => {
    const ask = async (focused, hovered) => {
        const chrome = fakeBrowser()
        const context = vm.createContext({ chrome: chrome.api, clearTimeout, setTimeout, document: { querySelector: () => (hovered ? {} : null) } })
        for (const file of ["generated/core.js", "generated/sites.js", "background.js"]) {
            vm.runInContext(readFileSync(join(out, file), "utf8"), context)
        }
        chrome.api.windows = { getLastFocused: async () => ({ id: 1, focused }) }
        chrome.api.tabs = { query: async () => [{ id: 2, url: "https://vimeo.com/1" }] }
        chrome.api.scripting = { executeScript: async ({ func }) =>
            [{ result: func.name === "grabbitPick" ? "https://vimeo.com/1" : func() }] }
        await chrome.hear[0]({ type: "grab", id: "a" })
        const { link, error, focused: front } = chrome.sent.at(-1)
        return { link, error, front }
    }
    const link = "https://vimeo.com/1"
    assert.deepEqual(await ask(true, false), { link, error: "", front: true })
    assert.deepEqual(await ask(false, true), { link, error: "", front: false })
    assert.deepEqual(await ask(false, false), { link: "", error: "not-in-front", front: false })
})

test("a player in a frame, and a player that has to be asked", async () => {
    const chrome = fakeBrowser()
    const context = vm.createContext({ chrome: chrome.api, clearTimeout, setTimeout })
    for (const file of ["generated/core.js", "generated/sites.js", "background.js"]) {
        vm.runInContext(readFileSync(join(out, file), "utf8"), context)
    }
    chrome.api.windows = { getLastFocused: async () => ({ id: 1, focused: true }) }
    chrome.api.tabs = { query: async () => [{ id: 2, url: "https://news.example.com/1#top" }] }
    const grab = async answer => {
        const asked = []
        chrome.api.scripting = { executeScript: async ({ target, world = "ISOLATED", args }) => {
            asked.push((target.allFrames ? "frames " : target.frameIds ? "frame " + target.frameIds + " " : "page ") + world)
            return [answer(target.allFrames, world, args[1])].flat().map((result, frameId) => ({ frameId, result }))
        } }
        await chrome.hear[0]({ type: "grab", id: "a" })
        return [chrome.sent.at(-1).link, asked]
    }
    const outside = "https://player.example.org/1#grabbit-from=x&grabbit-frame"
    const found = (depth, link, over = true) => ({ depth, link, over })
    // The innermost one with the pointer in it. A post that is only a link gets the page along.
    assert.deepEqual(await grab((frames) => frames ? [found(0, ""), found(1, "https://a.example/1"), found(2, "https://vimeo.com/1"), found(3, "https://b.example/1", false)] : outside),
        ["https://vimeo.com/1#grabbit-from=https%3A%2F%2Fnews.example.com%2F1", ["page ISOLATED", "frames ISOLATED"]])
    // Nothing in there: the frame's own address stays.
    assert.equal((await grab((frames) => frames ? [found(0, ""), null] : outside))[0], outside)
    // Asked again as part of the page, and only used when it knew more.
    const page = "https://news.example.com/1#grabbit-from=x&grabbit-length=9.00", more = page + "&grabbit-stream=y&grabbit-more"
    assert.deepEqual(await grab((frames, world) => world === "MAIN" ? more : page + "&grabbit-more"), [more, ["page ISOLATED", "page MAIN"]])
    assert.equal((await grab((frames, world) => world === "MAIN" ? "" : page + "&grabbit-more"))[0], page + "&grabbit-more")
    // The player in a frame: only that frame is asked again.
    const inside = "https://player.example.org/1#grabbit-from=x&grabbit-length=9.00&grabbit-more"
    assert.deepEqual(await grab((frames, world) => world === "MAIN" ? found(1, inside + "&grabbit-stream=y") : frames ? [found(0, ""), null, found(1, inside)] : outside),
        [inside + "&grabbit-stream=y", ["page ISOLATED", "frames ISOLATED", "frame 2 MAIN"]])
    // A picture or a known post is never looked up again.
    assert.deepEqual(await grab(() => "https://vimeo.com/2"), ["https://vimeo.com/2", ["page ISOLATED"]])
    assert.equal(chrome.sent.at(-1).seen, undefined)
    // One that is to be taken as it shows, in a tab that nobody looks at any more. An address that only says so is an address.
    chrome.api.tabs.get = async () => ({ active: false })
    assert.equal((await grab(() => "data:image/png,#grabbit-from=x&grabbit-shot"))[0] ?? "", "")
    // Someone went on to another page while the picture was taken: tried once more, and nothing is better than the wrong place.
    let pictures = 0
    chrome.api.tabs.get = async () => ({ active: true, windowId: 1 })
    chrome.api.tabs.captureVisibleTab = async () => { pictures++; return "data:image/png;base64,iVBO" }
    const calls = [], place = { depth: 0, box: [0, 0, 400, 300] }, plain = chrome.api.scripting
    chrome.api.scripting = { executeScript: async ({ func }) => {
        calls.push(func.name)
        return [{ frameId: 0, result: { grabbitPick: "data:image/png,#grabbit-from=x&grabbit-shot", grabbitReady: place, grabbitWhere: { depth: 0, view: [1000, 0, 0, 1] }, grabbitDone: [0, 90, 400, 300] }[func.name] ?? null }]
    } }
    await chrome.hear[0]({ type: "grab", id: "b" })
    assert.deepEqual([chrome.sent.at(-1).link ?? "", pictures, calls.filter(name => name === "grabbitDone").length >= 2], ["", 2, true])
    chrome.api.scripting = plain
    const named = "https://a.example/a.png?b=&grabbit-shot#grabbit-from=x"
    assert.equal((await grab(() => named))[0], named)
    // A document in the browser's own reader, where nobody may look.
    const refused = () => { throw new Error("Missing host permission for the tab") }, pdf = "https://news.example.com/a.pdf"
    for (const [url, link] of [[pdf + "?b=1#page=2", pdf + "?b=1#grabbit-from=" + encodeURIComponent(pdf + "?b=1")], ["https://news.example.com/?a=.pdf", ""], ["http://news.example.com/a.pdf", ""]]) {
        chrome.api.tabs = { query: async () => [{ id: 2, url }] }
        for (const answer of [refused, () => ""]) assert.equal((await grab(answer))[0] ?? "", link, url)
    }
    // A page that is only named like one, and nothing under the pointer.
    chrome.api.tabs = { query: async () => [{ id: 2, url: "https://wiki.example.com/File:A.pdf" }] }
    assert.equal((await grab((frames, world, outside) => frames ? [] : outside === undefined ? "text/html" : ""))[0] ?? "", "")
    chrome.api.tabs = { query: async () => [{ id: 2, url: "https://news.example.com/1#top" }] }
    // Nothing at all: what the pointer was on goes along for the log.
    await grab((frames, world, outside) => frames ? [] : outside === undefined ? "10x10 div" : "")
    assert.deepEqual([chrome.sent.at(-1).link, chrome.sent.at(-1).seen], ["", "10x10 div"])
})

test("a frame that hangs doesn't keep the others quiet", async () => {
    const chrome = fakeBrowser(), waits = []
    const context = vm.createContext({ chrome: chrome.api, clearTimeout, setTimeout: (f, ms, ...rest) => { waits.push(ms); return setTimeout(f, ms / 100, ...rest) } })
    for (const file of ["generated/core.js", "generated/sites.js", "background.js"]) {
        vm.runInContext(readFileSync(join(out, file), "utf8"), context)
    }
    chrome.api.windows = { getLastFocused: async () => ({ id: 1, focused: true }) }
    chrome.api.tabs = { query: async () => [{ id: 2, url: "https://news.example.com/1" }] }
    const listeners = chrome.told.size
    let answers
    chrome.api.scripting = { executeScript: ({ target, args }) => {
        if (!target.allFrames) return Promise.resolve([{ result: args?.[1]?.moment ? "data:image/png;base64,iVBO#frame" + target.frameIds : "https://player.example.org/1#grabbit-from=x&grabbit-frame" }])
        const tell = (message, frameId) => chrome.told.forEach(hear => hear(message, { frameId }))
        answers(args[1]).forEach((answer, frameId) => tell({ tell: args[2], answer }, frameId))
        tell({ tell: "another grab", answer: { depth: 1, over: true, link: "https://vimeo.com/2", size: 9 } }, 9)
        return new Promise(() => {})
    } }
    const ask = async type => {
        await chrome.hear[0]({ type, id: "a" })
        return chrome.sent.at(-1).link
    }
    answers = () => [{ depth: 0, over: true, link: "" }, { depth: 1, over: true, link: "https://vimeo.com/1" }]
    assert.equal(await ask("grab"), "https://vimeo.com/1#grabbit-from=https%3A%2F%2Fnews.example.com%2F1")
    answers = what => [null, { over: 0, size: 900, depth: 1 }].slice(0, what.moment ? 2 : 0)
    assert.equal(await ask("moment"), "data:image/png;base64,iVBO#frame1")
    // None of them said anything: the frame's own address is still there.
    answers = () => []
    assert.equal(await ask("grab"), "https://player.example.org/1#grabbit-from=x&grabbit-frame")
    // In time for the app, which waits 6 seconds.
    assert.deepEqual([...new Set(waits)].sort((a, b) => a - b), [800, 5000])
    assert.equal(chrome.told.size, listeners)
})

test("a page that is still loading answers too", async () => {
    const chrome = fakeBrowser(), waits = []
    const context = vm.createContext({ chrome: chrome.api, clearTimeout, setTimeout: (f, ms, ...rest) => { waits.push(ms); return setTimeout(f, ms / 100, ...rest) }, document: { querySelector: () => ({}) } })
    for (const file of ["generated/core.js", "generated/sites.js", "background.js"]) {
        vm.runInContext(readFileSync(join(out, file), "utf8"), context)
    }
    let focused = true, loading = true, stuck = false, asked = []
    chrome.api.windows = { getLastFocused: async () => ({ id: 1, focused }) }
    chrome.api.tabs = { query: async () => [{ id: 2, url: "https://example.com/" }] }
    // The browser keeps a script until the page has loaded, unless it's told not to.
    chrome.api.scripting = { executeScript: ({ func, args, injectImmediately = false, target }) => {
        asked.push(injectImmediately)
        if (stuck || loading && !injectImmediately) return new Promise(() => {})
        const result = func.name === "grabbitPictures" ? { title: "T", links: ["https://example.com/a.jpg"] }
            : args?.[1]?.moment === "look" ? { over: 0, size: 9, depth: 0 } : args?.[1]?.moment ? "data:image/png;base64,iVBO"
            : args ? "https://example.com/a.jpg#grabbit-from=x&grabbit-more" : func()
        return Promise.resolve([{ frameId: 0, result }])
    } }
    const ask = async type => {
        asked = []
        await chrome.hear[0]({ type, id: "a" })
        return chrome.sent.at(-1)
    }
    assert.equal((await ask("grab")).link, "https://example.com/a.jpg#grabbit-from=x&grabbit-more")
    assert.equal((await ask("moment")).link, "data:image/png;base64,iVBO")
    focused = false
    assert.equal((await ask("grab")).link, "https://example.com/a.jpg#grabbit-from=x&grabbit-more")
    // All its pictures: it gets a moment to finish first, in time for the app, which waits 8 seconds.
    focused = true
    assert.deepEqual([(await ask("pictures")).links.length, asked], [1, [false, true]])
    assert.ok(waits.at(-1) >= 1000 && waits.at(-1) <= 4000, String(waits))
    loading = false
    assert.deepEqual([(await ask("pictures")).links.length, asked], [1, [false]])
    // It can't answer at all: the app is told, in time, and gets the address.
    stuck = true
    for (const type of ["grab", "moment"]) {
        const { link, page, error, focused } = await ask(type)
        assert.deepEqual([link, page, error, focused, waits.at(-1) < 6000], ["", "https://example.com/", "busy", true, true], type)
    }
})

test("a frame tells the extension what it found, when it is asked to", () => {
    const dom = new JSDOM("<body></body>", { url: "https://www.youtube.com/watch?v=dQw4w9WgXcQ", runScripts: "outside-only" }), told = []
    dom.window.chrome = { runtime: { sendMessage: async message => { told.push(message); throw new Error("Nobody listens") } } }
    const run = args => dom.window.eval(core + "\n" + sites + `\ngrabbitPick(GRABBIT_SITES${args})`)
    const link = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    assert.equal(run(""), link)
    assert.deepEqual(told, [])
    assert.equal(run(", undefined, 'x1'"), link)
    assert.deepEqual(JSON.parse(JSON.stringify(told)), [{ tell: "x1", answer: link }])
})

test("all pictures on the page is its own question, and the shortcut never gets that answer", async () => {
    const ask = async (type, focused = true) => {
        const chrome = fakeBrowser(), ran = []
        const context = vm.createContext({ chrome: chrome.api, clearTimeout, setTimeout, document: { querySelector: () => ({}) } })
        for (const file of ["generated/core.js", "generated/sites.js", "background.js"]) {
            vm.runInContext(readFileSync(join(out, file), "utf8"), context)
        }
        chrome.api.windows = { getLastFocused: async () => ({ id: 1, focused }) }
        chrome.api.tabs = { query: async () => [{ id: 2, url: "https://example.com/" }] }
        chrome.api.scripting = { executeScript: async ({ func }) => {
            ran.push(func.name)
            return [{ result: func.name === "grabbitPictures" ? { title: "T", links: ["https://example.com/a.jpg"] } : "https://example.com/b.jpg" }]
        } }
        await chrome.hear[0]({ type, id: "a" })
        return { ran, reply: JSON.parse(JSON.stringify(chrome.sent.at(-1))) }
    }
    const page = await ask("pictures")
    assert.deepEqual(page.ran, ["grabbitPictures"])
    assert.deepEqual(page.reply, { type: "pictures", id: "a", focused: true, hidden: false, page: "https://example.com/", title: "T",
        links: ["https://example.com/a.jpg"], error: "" })
    const one = await ask("grab")
    assert.deepEqual(one.ran, ["grabbitPick"])
    assert.equal(one.reply.type, "result")
    assert.equal(one.reply.link, "https://example.com/b.jpg")
    assert.equal(one.reply.links, undefined)
    // Not the page of a window behind.
    const behind = await ask("pictures", false)
    assert.deepEqual([behind.ran, behind.reply.error], [[], "not-in-front"])
})

test("only one picture of a post: the page is told, and so are the frames in it", async () => {
    const chrome = fakeBrowser(), marked = []
    const context = vm.createContext({ chrome: chrome.api, clearTimeout, setTimeout })
    for (const file of ["generated/core.js", "generated/sites.js", "background.js"]) {
        vm.runInContext(readFileSync(join(out, file), "utf8"), context)
    }
    chrome.api.windows = { getLastFocused: async () => ({ id: 1, focused: true }) }
    chrome.api.tabs = { query: async () => [{ id: 2, url: "https://example.com/" }] }
    chrome.api.scripting = { executeScript: async ({ func, target, args }) => {
        marked.push([func.name, Boolean(target.allFrames), args[0].length > 5 && args[0].every(site => site.name && site.alone === true)])
        return [{ result: "https://example.com/#grabbit-from=x&grabbit-frame" }]
    } }
    for (const [alone, expected] of [[true, true], [undefined, false]]) {
        marked.length = 0
        await chrome.hear[0]({ type: "grab", id: "a", alone })
        assert.deepEqual(marked, [["grabbitPick", false, expected], ["grabbitPick", true, expected]])
    }
})

test("the picture a video shows is its own question, to the frame that has the video", async () => {
    const chrome = fakeBrowser(), asked = []
    const context = vm.createContext({ chrome: chrome.api, clearTimeout, setTimeout })
    for (const file of ["generated/core.js", "generated/sites.js", "background.js"]) {
        vm.runInContext(readFileSync(join(out, file), "utf8"), context)
    }
    chrome.api.windows = { getLastFocused: async () => ({ id: 1, focused: true }) }
    chrome.api.tabs = { query: async () => [{ id: 2, url: "https://news.example.com/1#top" }] }
    let frames = []
    chrome.api.scripting = { executeScript: async ({ func, target, args }) => {
        asked.push(JSON.parse(JSON.stringify([func.name, target, args?.[1] ?? null])))
        if (!args) return [{ result: func() }]
        if (args[1]?.moment === "look") return frames
        return [{ result: args[1]?.moment === "take" ? "data:image/png;base64,iVBO#grabbit-from=x&grabbit-at=1.00" : "https://vimeo.com/1" }]
    } }
    const ask = async type => {
        asked.length = 0
        await chrome.hear[0]({ type, id: "a" })
        return chrome.sent.at(-1)
    }
    const video = (frameId, over, size) => ({ frameId, result: { over, size, depth: 1 } })
    frames = [{ frameId: 0, result: null }, video(7, 0, 900), video(9, 1, 100), { frameId: 11 }]
    const reply = await ask("moment")
    assert.deepEqual([reply.type, reply.id, reply.link], ["result", "a", "data:image/png;base64,iVBO#grabbit-from=x&grabbit-at=1.00"])
    // The page itself first, since it can be busy.
    assert.deepEqual(asked, [["func", { tabId: 2 }, null], ["grabbitPick", { tabId: 2, allFrames: true }, { moment: "look" }],
        ["grabbitPick", { tabId: 2, frameIds: [9] }, { moment: "take", from: "https://news.example.com/1", asked: asked.at(-1)[2].asked }]])
    assert.ok(Math.abs(Date.now() - asked.at(-1)[2].asked) < 5000)
    frames = [{ frameId: 0, result: null }]
    assert.deepEqual([(await ask("moment")).link, asked.length], ["", 2])
    // The shortcut never gets that answer.
    assert.equal((await ask("grab")).link, "https://vimeo.com/1")
    assert.equal(JSON.stringify(asked).includes("moment"), false)
})

test("a file the site only gives to the browser", async () => {
    const chrome = fakeBrowser(), asked = []
    const file = (type, bytes = [0xff, 0xd8, 0xff], ok = true) => ({ ok, headers: new Headers({ "content-type": type, "content-length": String(bytes.length) }),
        arrayBuffer: async () => new Uint8Array(bytes).buffer })
    const answers = { "https://a.example/login": file("text/html; charset=utf-8"), "https://a.example/no": file("image/png", [1], false),
        "https://a.example/large": { ...file("image/png"), headers: new Headers({ "content-type": "image/png", "content-length": "90000000" }) },
        "https://a.example/yes": file("image/jpeg") }
    const context = vm.createContext({ chrome: chrome.api, clearTimeout, setTimeout, btoa, URL, fetch: async (url, how) => {
        asked.push([url, how.credentials])
        if (!answers[url]) throw new Error("Failed to fetch")
        return answers[url]
    } })
    for (const name of ["generated/core.js", "generated/sites.js", "background.js"]) vm.runInContext(readFileSync(join(out, name), "utf8"), context)
    chrome.api.windows = { getLastFocused: async () => ({ id: 1, focused: true }) }
    chrome.api.tabs = { query: async () => [{ id: 2, url: "https://a.example/" }] }
    chrome.api.scripting = { executeScript: async () => [{ result: "https://a.example/yes#grabbit-from=x" }] }
    const ask = async (grab, links) => {
        const before = chrome.sent.length
        await chrome.hear[0]({ type: "file", id: "f", grab, links })
        return JSON.parse(JSON.stringify(chrome.sent.slice(before)))
    }
    // Only the one that found the picture is asked, and it takes the first that is a file.
    assert.deepEqual(await ask("a", ["https://a.example/yes"]), [])
    await chrome.hear[0]({ type: "grab", id: "a" })
    await chrome.hear[0]({ type: "grab", id: "b" })
    assert.deepEqual(await ask("another", ["https://a.example/yes"]), [])
    assert.deepEqual(await ask("", ["https://a.example/yes"]), [])
    assert.deepEqual(asked, [])
    const links = ["http://a.example/yes", "https://a.example/gone", "https://a.example/login", "https://a.example/no", "https://a.example/large", "https://a.example/yes"]
    assert.deepEqual(await ask("a", links), [{ type: "file", id: "f", link: "data:image/jpeg;base64,/9j/" }])
    assert.deepEqual(asked, links.slice(1).map(link => [link, "include"]))
    assert.deepEqual(await ask("b", ["https://a.example/login"]), [{ type: "file", id: "f", link: "" }], "also when something else was taken since")
    assert.deepEqual(await ask("a", ["https://a.example/yes"]), [], "only once")
    // The login here is not the one in a private window, and the site would learn who it is.
    chrome.api.tabs = { query: async () => [{ id: 2, url: "https://a.example/", incognito: true }] }
    assert.equal(chrome.sent.findLast(message => message.type === "result").hidden, false)
    await chrome.hear[0]({ type: "grab", id: "c" })
    assert.equal(chrome.sent.at(-1).hidden, true, "Grabbit gets to know that Use login doesn't count there")
    await ask("c", ["https://a.example/yes"])
    assert.deepEqual(asked.at(-1), ["https://a.example/yes", "omit"])
})

test("the browser only gives files from the sites of what was found", async () => {
    const chrome = fakeBrowser(), asked = []
    const context = vm.createContext({ chrome: chrome.api, clearTimeout, setTimeout, btoa, URL, fetch: async url => { asked.push(url); throw new Error("no") } })
    for (const name of ["generated/core.js", "generated/sites.js", "background.js"]) vm.runInContext(readFileSync(join(out, name), "utf8"), context)
    const page = "https://www.shop.co.uk/sofa", from = "#grabbit-from=" + encodeURIComponent(page)
    chrome.api.windows = { getLastFocused: async () => ({ id: 1, focused: true }) }
    chrome.api.tabs = { query: async () => [{ id: 2, url: page }] }
    let said = ""
    chrome.api.scripting = { executeScript: async () => [{ result: "https://cdn.example.com/_next/image?url=https%3A%2F%2Fpics.example.net%2Fa.jpg&w=640" + from + said }] }
    const ask = async links => {
        await chrome.hear[0]({ type: "grab", id: "a" })
        asked.length = 0
        await chrome.hear[0]({ type: "file", id: "f", grab: "a", links })
        return asked.map(link => new URL(link).hostname)
    }
    const hosts = ["cdn.example.com", "big.example.com", "pics.example.net", "img.shop.co.uk", "bank.test", "other.co.uk", "example.com.bank.test", "127.0.0.1"]
    assert.deepEqual(await ask(hosts.map(host => `https://${host}/passport`)), hosts.slice(0, 4))
    assert.deepEqual(await ask(["http://cdn.example.com/a", "file:///etc/passwd", "nonsense"]), [])
    // What the page says about the picture can have a percent sign in it.
    said = "&grabbit-image=" + encodeURIComponent("https://shown.example.org/b.jpg") + "&grabbit-caption=" + encodeURIComponent("Sofa, 100% wool")
    assert.deepEqual(await ask([...hosts, "shown.example.org"].map(host => `https://${host}/passport`)), [...hosts.slice(0, 4), "shown.example.org"])
})

test("the window with the keyboard says at once that it is looking", async () => {
    const chrome = fakeBrowser()
    const context = vm.createContext({ chrome: chrome.api, clearTimeout, setTimeout, document: { querySelector: () => null } })
    for (const file of ["generated/core.js", "generated/sites.js", "background.js"]) vm.runInContext(readFileSync(join(out, file), "utf8"), context)
    let done
    chrome.api.tabs = { query: async () => [{ id: 2, url: "https://vimeo.com/1" }] }
    chrome.api.scripting = { executeScript: ({ func }) => func.name === "grabbitPick" ? new Promise(answer => { done = () => answer([{ result: "https://vimeo.com/1" }]) }) : Promise.resolve([{ result: func() }]) }
    const ask = async focused => {
        chrome.api.windows = { getLastFocused: async () => ({ id: 1, focused }) }
        const before = chrome.sent.length, all = chrome.hear[0]({ type: "grab", id: "a" })
        await new Promise(r => setTimeout(r, 20))
        const first = chrome.sent.slice(before).map(m => [m.error, m.focused, m.link])
        done?.()
        await all
        return [first, chrome.sent.at(-1).link]
    }
    assert.deepEqual(JSON.parse(JSON.stringify(await ask(true))), [[["working", true, ""]], "https://vimeo.com/1"])
    done = null
    assert.deepEqual(JSON.parse(JSON.stringify(await ask(false))), [[["not-in-front", false, ""]], ""])
})

test("the page script for all pictures gives a list, the shortcut's gives one link", async () => {
    const html = "<title>T</title><img src='/a.jpg' width=300><img src='/b.jpg' width=300>"
    const dom = new JSDOM(html, { url: "https://example.com/", runScripts: "outside-only" })
    assert.equal((await dom.window.eval(core + "\n" + sites + "\ngrabbitPictures(GRABBIT_SITES, 'a')")).links.length, 2)
    assert.equal(pick("https://example.com/", html), "")
})

// Without the extension, see Sources/PageScript.swift. The pointer is at 150, 100 in the page.
function alone(html, { hover = null, under = null, outerWidth = 1024, moment = false, where } = {}) {
    const { window } = new JSDOM(html, { url: "https://example.com/a", runScripts: "outside-only" }), { document } = window
    const all = document.querySelectorAll.bind(document), on = hover && document.querySelector(hover), asked = []
    document.querySelectorAll = (what) => what === ":hover:not(x-none)" ? on ? [on] : [] : all(what)
    document.elementFromPoint = (x, y) => { asked.push([x, y]); return under && document.querySelector(under) }
    document.elementsFromPoint = () => []
    for (const frame of all("iframe")) frame.getBoundingClientRect = () => ({ left: 0, top: 0, right: 640, bottom: 360, width: 640, height: 360 })
    // The page is 1024 by 768 at 20, 30 on the screen, below 80 of the window's own.
    const place = JSON.stringify(where === undefined ? [[170, 210], [20, 30, outerWidth, 848], 1] : where)
    window.eval(`window.__result = (() => {\n${core}\n${sites}\nreturn grabbitAlone(GRABBIT_SITES, ${place}, ${moment})\n})()`)
    return { ...JSON.parse(window.__result), asked }
}
const PICTURE = '<img src="https://example.com/cat.jpg" width=400 height=300>', PLAYER = '<iframe src="https://player.vimeo.com/video/76979871"></iframe>'

test("without the extension, the page gives the same link", () => {
    const { link, page } = alone(PICTURE, { hover: "img", under: "img" })
    assert.match(link, /^https:\/\/example\.com\/cat\.jpg#grabbit-from=/)
    assert.equal(page, "https://example.com/a")
})

test("without the extension, a player the pointer went into is found by its place", () => {
    // The page still thinks that the pointer is on the picture.
    const { link, asked } = alone(PICTURE + PLAYER, { hover: "img", under: "iframe" })
    assert.deepEqual(asked[0], [150, 100])
    assert.match(link, /^https:\/\/vimeo\.com\/76979871#/)
})

test("without the extension, the place is left alone when it isn't certain", () => {
    // A panel beside the page, and a browser that tells the page itself.
    for (const more of [{ outerWidth: 1324 }, { where: null }]) {
        assert.match(alone(PICTURE + PLAYER, { hover: "img", under: "iframe", ...more }).link, /cat\.jpg/)
    }
})

test("without the extension there is no waiting for a file, and the answer comes at once", () => {
    const { link } = alone(`<svg width="80" height="80"><use href="/icons.svg#a"/></svg>`, { hover: "svg", under: "svg" })
    assert.equal(link, "")
})

test("without the extension, nothing under the pointer is said to be nothing", () => {
    const { link, seen } = alone("<p>Hello</p>")
    assert.equal(link, "")
    assert.match(seen, /pointer/)
    assert.equal(alone("<p>Hello</p>", { moment: true }).link, "")
})
