// The window to pick pictures from: what shelf() in capture.js finds in small fake pages, and what the extension passes on.
// In a real browser: scripts/preview/page/check.sh.
import { after, test } from "node:test"
import assert from "node:assert/strict"
import { execFileSync } from "node:child_process"
import { mkdtempSync, readFileSync, rmSync } from "node:fs"
import { tmpdir } from "node:os"
import { join } from "node:path"
import vm from "node:vm"
import { JSDOM } from "jsdom"

const root = new URL("..", import.meta.url).pathname, out = mkdtempSync(join(tmpdir(), "grabbit-shelf-"))
after(() => rmSync(out, { recursive: true, force: true }))
execFileSync("python3", ["-I", root + "scripts/build-extension.py", out])
const [core, sites, background] = ["generated/core.js", "generated/sites.js", "background.js"].map(file => readFileSync(join(out, file), "utf8"))
// Step by step: on a Mac that is busy, the page gets as many turns as it would have had on a fast one, and not only the time.
const sleep = async ms => { for (let left = ms / 5; left > 0; left--) await new Promise(done => setTimeout(done, 5)) }
const plain = value => JSON.parse(JSON.stringify(value))
const files = links => links.map(link => link.split(/[?#]/)[0].split("/").pop())

/** A page that has the script in it. told: what it has told since. Time goes twenty times as fast there, or the clock as fast as it says. */
function open(html, url = "https://example.com/", clock = 20) {
    const { window } = new JSDOM(html, { url, runScripts: "outside-only", pretendToBeVisual: true }), told = []
    const { setTimeout } = window, now = Date.now()
    window.setTimeout = (f, ms, ...rest) => setTimeout(f, ms / 20, ...rest)
    window.Date.now = () => now + (Date.now() - now) * clock
    window.matchMedia = () => ({ matches: true })
    window.document.elementFromPoint = () => null
    window.chrome = { runtime: { sendMessage: async message => { told.push(plain(message.shelf)) } } }
    window.eval(core + "\n" + sites + "\nObject.assign(globalThis, { GRABBIT_SITES, grabbitPictures })")
    return { window, told, ask: (id = "a") => window.eval(`grabbitPictures(GRABBIT_SITES, ${JSON.stringify(id)})`), shelf: () => window.grabbitShelf,
        plainList: () => window.eval(`(() => {${core}\n${readFileSync(root + "capture.js", "utf8").split("// <core>")[1].split("// </core>")[0]}\nreturn resolve(GRABBIT_SITES, location, document, null, true)})()`) }
}
const loaded = (img, width, height, src = img.src) => Object.defineProperties(img, { naturalWidth: { value: width }, naturalHeight: { value: height }, currentSrc: { value: src } })

/** One that shows more on the way down, and only has what is near. most: how many there are in all, per: side by side. */
function endless(most, { step = 6, per = 1, bottom = () => {}, name = n => `/n${n}.jpg`, clock } = {}) {
    const page = open("<body></body>", undefined, clock), { window } = page, { document } = window, way = document.documentElement
    let count = Math.min(8 * per, most), top = 0
    const at = n => Math.floor(n / per) * 250, high = () => at(count + per - 1)
    const show = () => { document.body.innerHTML = Array.from({ length: count }, (_, n) => n).filter(n => at(n) > top - 500 && at(n) < top + 1300).map(n => `<img src="${name(n)}" width=300 height=200>`).join("") }
    Object.defineProperties(way, { scrollHeight: { get: high }, clientHeight: { value: 800 }, clientWidth: { value: 1000 }, scrollTop: { get: () => top } })
    way.scrollTo = ({ top: to }) => {
        top = Math.max(0, Math.min(to, high() - 800))
        show()
        if (top + 800 >= high() - 10) { bottom(); setTimeout(() => { count = Math.min(count + step, most); show() }, 10) }
    }
    show()
    return { ...page, top: () => top, move: to => way.scrollTo({ top: to }), all: async first => files([...first.links, ...page.told.flatMap(one => one.links ?? [])]) }
}
const upTo = n => Array.from({ length: n }, (_, i) => `n${i}.jpg`)

// MARK: The list

test("the size of a picture: only of the very file that the browser has", async () => {
    const page = open(`<img src="/plain.jpg" width=300 height=200><img src="/tiny.jpg" width=300 height=200><img src="/waits.jpg" width=300 height=200>
        <img src="/small.jpg" srcset="/small.jpg 400w, /large.jpg 3840w" width=300 height=200><img src="/one.jpg" srcset="/one.jpg 2000w" width=300 height=200>
        <img src="/drawing.svg" width=300 height=200><img src="/asks.jpg" width="1200" height="900">`)
    const [one, tiny, , small, alone, drawing] = page.window.document.images
    loaded(one, 1600, 1067), loaded(tiny, 40, 30), loaded(small, 300, 200), loaded(drawing, 300, 150)
    // It counts the dots of one from a srcset in the width the page promises. The file has its own.
    loaded(alone, 300, 200)
    page.window.Image = class { set src(link) { this.naturalWidth = 1080; this.naturalHeight = 720; queueMicrotask(() => this.onload()) } }
    const { links, sizes } = await page.ask()
    assert.deepEqual(plain(Object.fromEntries(files(links).map((name, n) => [name, sizes[n]]))), { "plain.jpg": [1600, 1067], "tiny.jpg": [0, 0], "waits.jpg": [0, 0], "large.jpg": [0, 0],
        "one.jpg": [1080, 720], "drawing.svg": [0, 0], "asks.jpg": [0, 0] })
})

test("the size of a picture: not of a smaller copy, since save.py finds the large one", async () => {
    const copies = ["https://live.staticflickr.com/65535/55733558629_4db4428d41_w.jpg", "https://images.finncdn.no/dynamic/default/item/1/ab-cd", "https://lh3.googleusercontent.com/Wes_062=w315", "https://media.tate.org.uk/art/images/work/N/N01/N01981_7.jpg",
        "/wp-content/uploads/2026/12/shoe-300x200.jpg", "/474x/ab/lamp.jpg", "/image/upload/w_400,c_fill/chair.jpg",
        "/table.jpg?w=400&q=75", "/thumb/bowl.jpg", "/files/small/cup.jpg", "/a.jpg?resize=300%2C200"]
    const whole = ["/icons/s3/badge.png", "/2026/12/h2-logo.png", "/IMG_2041.jpg", "/spoon.jpg?v=3"]
    const page = open([...copies, ...whole].map(src => `<img src="${src}" width=300 height=200>`).join(""))
    for (const img of page.window.document.images) loaded(img, 400, 267)
    const { sizes } = await page.ask()
    assert.deepEqual(plain(sizes), [...copies.map(() => [0, 0]), ...whole.map(() => [400, 267])])
})

test("the size of a picture: what Wikimedia says itself", async () => {
    const page = open(`<img src="https://upload.wikimedia.org/wikipedia/commons/thumb/a/a1/Hare.jpg/500px-Hare.jpg" data-file-width="4000" data-file-height="3000" width=250 height=188>`, "https://en.wikipedia.org/wiki/Hare")
    const { links, sizes } = await page.ask()
    assert.deepEqual([files(plain(links)), plain(sizes)], [["3840px-Hare.jpg"], [[3840, 2880]]])
})

test("the links are the same as without the window", async () => {
    for (const [url, html] of [
        ["https://example.com/birds", `<title>Birds</title><figure><img src="/a.jpg" srcset="/a.jpg 400w, /a-2000.jpg 2000w" width=400><figcaption>A hare. Foto: Kari Nordmann</figcaption></figure>
            <a href="/b-large.jpg"><img src="/b.jpg" width=300></a><img src="/a.jpg?w=300" width=300><img src="/icon.png" width=16><img data-src="/later.jpg" width=300><div style="background-image:url(/back.jpg)"></div>`],
        ["https://shop.example/", "<img class=lazyload data-src='//shop.example/cdn/shop/files/chair_{width}x.jpg?v=1' data-widths='[180, 1512, 900]' width=300>"],
        ["https://www.bing.com/images/search?q=x", `<a class=iusc m='{"murl":"https://b.example/two.jpg"}'><img src="https://tse1.mm.bing.net/th?id=1" width=200></a>`],
    ]) {
        const page = open(html, url), before = plain(page.plainList().links), { title, links, sizes, more } = await page.ask()
        assert.ok(before.length, url)
        assert.deepEqual([plain(links), title, sizes.length, more], [before, page.window.document.title, links.length, false], url)
    }
})

test("the name of the site, and a line across it, aren't among its pictures", async () => {
    const page = open(`<img src="/name.svg"><img src="/line.png"><img src="/wide.jpg"><img src="/waits.jpg"><a href="/whole.jpg"><img src="/thumb.jpg"></a><img src="/empty.gif" data-src="/later.jpg">`)
    const boxes = [[160, 32], [900, 4], [900, 120], [600, 1], [100, 36], [600, 2]]
    for (const [n, img] of [...page.window.document.images].entries()) {
        const [width, height] = boxes[n]
        img.getBoundingClientRect = () => ({ left: 0, top: 0, width, height, right: width, bottom: height, x: 0, y: 0 })
        if (n !== 3) loaded(img, ...n === 5 ? [1, 1] : boxes[n])
    }
    assert.deepEqual(files(plain((await page.ask()).links)), ["wide.jpg", "waits.jpg", "whole.jpg", "later.jpg"])
})

test("asked twice, because the page was slow, it's the same list", async () => {
    const page = open("<img src='/a.jpg' width=300>"), first = await page.ask(), shelf = page.shelf()
    assert.deepEqual([plain(await page.ask()), page.shelf() === shelf], [plain(first), true])
    // Another window takes over.
    assert.deepEqual([files(plain(await page.ask("b")).links), page.shelf() === shelf], [["a.jpg"], false])
    page.shelf().leave()
    assert.equal(page.shelf(), undefined)
})

// MARK: Down the page

test("down the page: each picture once and in order, and back to where it was", async () => {
    const page = endless(40)
    page.move(300)
    const first = await page.ask()
    assert.equal(first.more, true)
    page.shelf().browse()
    page.shelf().browse()  // Someone clicks twice.
    while (!page.told.some(one => one.end)) await sleep(5)
    assert.deepEqual([await page.all(first), page.told.at(-1), page.top()], [upTo(40), { id: "a", end: true, more: false }, 300])
    assert.equal(page.told.filter(one => one.end).length, 1)
})

test("down the page: the same picture in another cut isn't one more", async () => {
    // The first eight come again further down, as they do with some that load the list once more.
    const page = endless(20, { name: n => n < 12 ? `/photo-number-${n}.jpg` : `/photo-number-${n - 12}.jpg?crop=400x300` }), first = await page.ask()
    await page.shelf().browse()
    assert.deepEqual(await page.all(first), Array.from({ length: 12 }, (_, n) => `photo-number-${n}.jpg`))
})

test("down the page: it stops when it's told to, and goes on from there", async () => {
    const page = endless(10000), first = await page.ask(), trip = page.shelf().browse()
    await sleep(100)
    page.shelf().stop()
    await trip
    const some = (await page.all(first)).length
    assert.ok(some > 8 && some < 200, String(some))
    assert.deepEqual([page.told.at(-1), page.top()], [{ id: "a", end: true, more: true }, 0])
    const again = page.shelf().browse()
    await sleep(100)
    page.shelf().stop()
    await again
    const all = await page.all(first)
    assert.ok(all.length > some)
    assert.deepEqual(all, upTo(all.length))
})

test("down the page: another tab, another page and a closed window each end it", async () => {
    for (const [what, act, back] of [
        ["another tab", ({ document }) => Object.defineProperty(document, "hidden", { value: true }), true],
        ["another page", ({ history }) => history.pushState(null, "", "/elsewhere"), false],
        ["the window is closed", ({ grabbitShelf }) => grabbitShelf.leave(), true],
    ]) {
        const page = endless(10000), first = await page.ask(), trip = page.shelf().browse()
        await sleep(60)
        act(page.window)
        await Promise.race([trip, sleep(500).then(() => assert.fail(what))])
        const at = page.top(), count = (await page.all(first)).length
        await sleep(40)
        assert.deepEqual([page.top(), (await page.all(first)).length, at === 0], [at, count, back], what)
    }
    // The history of a tab holds 50, and then its length says nothing.
    const full = endless(10000), { window } = full, entry = { key: "a" }
    window.navigation = { currentEntry: entry }
    Object.defineProperty(window.history, "length", { value: 50 })
    await full.ask()
    const trip = full.shelf().browse()
    await sleep(60)
    window.history.pushState(null, "", "/elsewhere")
    entry.key = "b"
    assert.deepEqual(plain(await Promise.race([trip, sleep(500)])), { end: true, more: false, left: true })
    // And it isn't gone down that one instead.
    const at = full.top()
    assert.deepEqual([plain(await full.shelf().browse()), full.top()], [{ end: true, more: false, left: true }, at])
    // Many pages write how far down it is in the address. That isn't another page.
    const page = endless(30, { bottom: () => page.window.history.replaceState(null, "", "/?at=" + page.top()) }), first = await page.ask()
    await page.shelf().browse()
    assert.deepEqual(await page.all(first), upTo(30))
})

test("down the page: never more than 500", async () => {
    const page = endless(10000, { step: 60, per: 10, clock: 1 }), first = await page.ask(), { more } = await page.shelf().browse()
    assert.deepEqual([(await page.all(first)).length, more], [500, false])
})

test("a page that can't be moved, and one where only a part of it does", async () => {
    const still = open("<body><img src='/a.jpg' width=300></body>")
    assert.equal((await still.ask()).more, false)
    const page = open("<body style='overflow-y:hidden'><nav style='overflow-y:auto'></nav><main style='overflow-y:auto'><img src='/a.jpg' width=300></main></body>"), { document } = page.window
    const size = (name, width, height, below) => Object.defineProperties(document.querySelector(name), { clientWidth: { value: width }, clientHeight: { value: height }, scrollHeight: { value: height + below } })
    size("html", 1000, 800, 900)
    size("nav", 90, 700, 90000)
    assert.equal((await page.ask()).more, false, "a dialog holds the page, and a menu isn't it")
    size("main", 900, 800, 5000)
    assert.equal((await page.ask("b")).more, true)
})

// MARK: Small copies

test("small copies: those that aren't known get an answer too, and the rest is asked for outside", async () => {
    const page = open("<img src='https://other.example/a.jpg' width=300 height=200>"), { links } = await page.ask()
    page.window.fetch = async () => { throw new TypeError("not allowed") }
    loaded(page.window.document.images[0], 900, 600)
    page.shelf().small([links[0], "https://example.com/never-seen.jpg"])
    await sleep(20)
    assert.deepEqual(page.told, [{ id: "a", fetch: { link: links[0], src: "https://other.example/a.jpg", loaded: true } }, { id: "a", small: [["https://example.com/never-seen.jpg", ""]] }])
    // Nothing came of it.
    page.told.length = 0
    page.shelf().file(links[0], "", "")
    await sleep(20)
    assert.deepEqual(page.told, [{ id: "a", small: [[links[0], ""]] }])
})

test("small copies: of one that isn't loaded yet, the smallest that is large enough", async () => {
    const page = open(`<img src="/a-250.jpg" srcset="/a-500.jpg 2x" width=300 loading=lazy><img data-src="/b.jpg?w={width}" width=300><img data-src="/c_{width}x{height}.jpg" data-widths="[180, 370, 900]" width=300>
        <img data-srcset="/d-200.jpg 200w, /d-1600.jpg 1600w, /d-640.jpg 640w" width=300><img src="/dot.gif" data-src="/e.jpg" width=300>
        <img src="/f-80.jpg" srcset="/f-80.jpg 80w" data-srcset="/f-80.jpg 80w, /f-350.jpg 350w, /f-900.jpg 900w" width=300><img src="/g-40.jpg" data-src="/g.jpg" width=300>`)
    const { images } = page.window.document
    Object.defineProperty(images[0], "complete", { value: false })
    // Loaded, but only a few dots that keep the place. NRK does that, and the browser says the first is 376 wide.
    loaded(images[5], 376, 250), loaded(images[6], 40, 30)
    const { links } = await page.ask()
    page.shelf().small(plain(links))
    await sleep(20)
    assert.deepEqual(page.told.map(one => one.fetch.src.split("/").pop()), ["a-250.jpg", "b.jpg?w=400", "c_370x.jpg", "d-640.jpg", "e.jpg", "f-350.jpg", "g.jpg"])
    // What is saved is the largest all the same.
    assert.deepEqual(plain(links).map(link => link.split("#")[0].split("/").pop()), ["a-500.jpg", "b.jpg?w=2048", "c_900x.jpg", "d-1600.jpg", "e.jpg", "f-900.jpg", "g.jpg"])
})

test("small copies: the site's own large files open beside the page, two at a time, and not through its service worker", async () => {
    const workers = [() => null, () => ({}), () => { throw new Error("a sandboxed page may not ask") }]
    for (const worker of workers) {
        const { window, ask, shelf, told } = open(upTo(6).map(name => `<img src="/${name}" width=300 height=200>`).join("")), beside = worker === workers[0]
        let now = 0, most = 0, opened = 0
        for (const img of window.document.images) loaded(img, 8000, 6000)
        window.performance.getEntriesByName = () => [{ encodedBodySize: 2e7 }]
        window.AbortSignal.timeout = () => null
        window.fetch = async (src, { cache }) => ({ ok: cache === "only-if-cached", blob: async () => ({ text: async () => "" }) })
        window.createImageBitmap = async () => { opened++; most = Math.max(most, ++now); await sleep(5); now--; return null }
        Object.defineProperty(window.navigator, "serviceWorker", { value: { get controller() { return worker() } } })
        const { links } = await ask()
        shelf().small(links)
        await sleep(100)
        assert.deepEqual([opened, most], beside ? [6, 2] : [0, 0])
        assert.equal(told.filter(one => one.fetch).length, 6)  // This page can't paint them either, so they are asked for outside.
    }
})

test("the browser may not fetch from the local network for a page", () => {
    const may = vm.runInNewContext(core + "\ngrabbitMayFetch", { URL })
    for (const link of ["https://cdn.example.com/a.jpg", "https://xn--bcher-kva.example/a.jpg", "https://a.co/x"]) assert.equal(may(link), true, link)
    for (const link of ["http://cdn.example.com/a.jpg", "https://192.168.1.1/a.jpg", "https://3232235777/a.jpg", "https://0x7f.1/a.jpg", "https://[::1]/a.jpg", "https://localhost/a.jpg", "https://printer/a.jpg", "https://printer.local/a.jpg",
        "https://nas.lan./a.jpg", "https://router.home.arpa/a.jpg", "file:///etc/passwd", "data:image/png;base64,AA", "nothing"]) assert.equal(may(link), false, link)
})

// MARK: The extension

/** The extension, with a page that answers what state says. ran: what it had the page do. */
function extension() {
    const none = { addListener() {} }, sent = [], ran = [], asked = [], state = { page: { title: "T", links: ["https://a.example/1.jpg"], sizes: [[900, 600]], more: true }, there: true }
    let ask, tell, changed
    const context = vm.createContext({ clearTimeout, setTimeout, URL, AbortSignal, Uint8Array, btoa, document: { querySelector: () => ({}) },
        fetch: async (link, how) => { asked.push([link, how.credentials, how.redirect]); return new Response("bytes", { headers: { "content-type": "image/png" } }) },
        chrome: {
            runtime: { connectNative: () => ({ onMessage: { addListener: f => { ask = f } }, onDisconnect: none, postMessage: message => sent.push(plain(message)) }), getManifest: () => ({ version: "1" }),
                onStartup: none, onInstalled: none, onMessage: { addListener: f => { tell = f } } },
            permissions: { contains: async () => true, onAdded: none, onRemoved: none }, action: { setBadgeText: async () => {}, setBadgeBackgroundColor: async () => {} }, windows: { getLastFocused: async () => ({ id: 1, focused: true }) },
            tabs: { query: async () => [{ id: 2, url: "https://example.com/" }], onActivated: none, onUpdated: { addListener: f => { changed = f } } },
            scripting: { executeScript: async ({ target, func, args }) => {
                ran.push([target.tabId, ...plain(args)])
                return [{ result: func.name === "grabbitPictures" ? state.page : state.there }]
            } },
        } })
    for (const file of [core, sites, background]) vm.runInContext(file, context)
    sent.length = 0
    return { sent, ran, asked, state, context, ask: async message => { ran.length = 0; await ask(message); await sleep(5) }, tell: async (shelf, tab = 2, incognito = false) => { tell({ shelf }, { tab: { id: tab, incognito } }, () => {}); await sleep(5) }, change: async (tab, what) => { changed(tab, what, { id: tab }); await sleep(5) } }
}

test("the extension: sizes and small copies go along, for that page and that window only", async () => {
    const { sent, ran, ask, tell } = extension()
    await ask({ type: "shelf", id: "a", what: "small", links: ["x"] })
    assert.deepEqual([sent.splice(0), ran], [[{ type: "shelf", id: "a", gone: true }], []], "before there is a list")
    await ask({ type: "pictures", id: "a" })
    assert.deepEqual(sent.splice(0), [{ type: "pictures", id: "a", focused: true, hidden: false, page: "https://example.com/", title: "T", links: ["https://a.example/1.jpg"], error: "", sizes: [900, 600], more: true }])
    await ask({ type: "shelf", id: "a", what: "small", links: ["https://a.example/1.jpg"] })
    assert.deepEqual([sent, ran], [[], [[2, "a", "small", ["https://a.example/1.jpg"]]]])
    await tell({ id: "a", small: [["https://a.example/1.jpg", "data:image/jpeg;base64,AA"]] })
    await tell({ id: "a", small: [["x", "from another tab"]] }, 3)
    await tell({ id: "old", small: [["x", "for a window that is closed"]] })
    assert.deepEqual(sent.splice(0), [{ type: "shelf", id: "a", small: [["https://a.example/1.jpg", "data:image/jpeg;base64,AA"]] }])
    await ask({ type: "shelf", id: "a", what: "leave" })
    assert.deepEqual([ran, sent], [[[2, "a", "leave", null]], []])
    await tell({ id: "a", small: [["x", "after it was closed"]] })
    assert.deepEqual(sent, [])
})

test("the extension: the login goes only where the page has shown the picture from, and never on from there", async () => {
    const { ran, asked, ask, tell } = extension()
    await ask({ type: "pictures", id: "a" })
    ran.length = 0
    await tell({ id: "a", fetch: { link: "one", src: "https://b.example/1.png", loaded: true } })
    await tell({ id: "a", fetch: { link: "two", src: "https://b.example/2.png", loaded: false } })
    await tell({ id: "a", fetch: { link: "three", src: "https://192.168.1.1/3.png", loaded: true } })
    assert.deepEqual(asked, [["https://b.example/1.png", "include", "error"], ["https://b.example/2.png", "omit", "error"]])
    assert.deepEqual(ran, [[2, "a", "one", "image/png", btoa("bytes")], [2, "a", "two", "image/png", btoa("bytes")], [2, "a", "three", "", ""]])
    // The login here is not the one in a private window, and the site would learn who it is.
    await tell({ id: "a", fetch: { link: "four", src: "https://b.example/4.png", loaded: true } }, 2, true)
    assert.deepEqual(asked.at(-1), ["https://b.example/4.png", "omit", "error"])
})

test("the extension: a picture in a drawing comes without the login, and never from where it is sent on to", async () => {
    const { asked, context } = extension()
    assert.equal(await vm.runInContext(`pictureIn("https://b.example/1.png", {})`, context), "data:image/png;base64," + btoa("bytes"))
    assert.deepEqual(asked, [["https://b.example/1.png", "omit", "error"]])
})

test("the extension: when the page is gone, the window hears of it", async () => {
    const { sent, state, ask, change } = extension()
    await ask({ type: "pictures", id: "a" })
    sent.length = 0
    await change(2, { status: "loading" })
    await change(2, { title: "New" })
    assert.deepEqual(sent, [], "it's still there")
    state.there = false
    await change(3, { status: "loading" })
    assert.deepEqual(sent, [], "that was another tab")
    await change(2, { status: "loading" })
    await ask({ type: "shelf", id: "a", what: "browse" })
    assert.deepEqual(sent, [{ type: "shelf", id: "a", gone: true }, { type: "shelf", id: "a", gone: true }])
})
