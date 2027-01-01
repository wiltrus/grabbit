// The rabbit out of the menu bar: what the page tells about it, and how the extension and Aside pass that on.
import { after, afterEach, test } from "node:test"
import assert from "node:assert/strict"
import { execFileSync } from "node:child_process"
import { mkdtempSync, readFileSync, readdirSync, rmSync } from "node:fs"
import { tmpdir } from "node:os"
import { join } from "node:path"
import vm from "node:vm"
import { JSDOM } from "jsdom"

const root = new URL("..", import.meta.url).pathname
const script = readFileSync(root + "capture.js", "utf8")
const part = name => script.split(`// <${name}>`)[1].split(`// </${name}>`)[0]
const sleep = ms => new Promise(done => setTimeout(done, ms))
// What comes out of a page or the extension belongs to another world, and is never strictly the same as one from here.
const plain = value => JSON.parse(JSON.stringify(value ?? null))

// Otherwise the pages keep listening, and the test waits for them.
const open = []
afterEach(() => open.splice(0).forEach(window => window.close()))

// jsdom has no layout, so boxes are given by hand: [left, top, width, height] per element id.
function page(html, boxes, url = "https://example.com/story") {
    const dom = new JSDOM(html, { url, pretendToBeVisual: true, runScripts: "outside-only" }), { window } = dom, { document } = window
    open.push(window)
    window.innerWidth = 1000
    window.innerHeight = 800
    const box = element => boxes[element.id] || [0, 0, 0, 0]
    window.Element.prototype.getBoundingClientRect = function () {
        const [left, top, width, height] = box(this)
        return { left, top, width, height, right: left + width, bottom: top + height, x: left, y: top }
    }
    // Nothing is outside the page.
    document.elementFromPoint = (x, y) => x < 0 || y < 0 || x >= 1000 || y >= 800 ? null : [...document.querySelectorAll("*")].reverse().find(element => {
        const [left, top, width, height] = box(element)
        return width && left <= x && x < left + width && top <= y && y < top + height
    }) ?? document.body
    const told = []
    window.tell = what => told.push(plain(what))
    window.eval(`${part("core")}\n${part("follow")}\nwindow.pull = (id, sites = []) => follow(sites, id, tell)`)
    // The window stands at 100, 200 on the screen, and the page begins at 100, 280.
    const drag = (type, x, y) => {
        const event = new window.MouseEvent(type, { clientX: x, clientY: y, screenX: 100 + x, screenY: 280 + y, bubbles: true, cancelable: true })
        event.dataTransfer = {}
        document.elementFromPoint(x, y).dispatchEvent(event)
        return { taken: event.defaultPrevented, effect: event.dataTransfer.dropEffect }
    }
    return { dom, window, document, told, drag, last: () => told.at(-1) }
}

const STORY = `<body id=body style="background-color: rgb(20, 30, 40)">
    <img id=one src="https://cdn.example.com/one.jpg" style="border-top-left-radius: 12px">
    <div id=clip style="overflow-x: hidden"><img id=two src="https://cdn.example.com/two.jpg"></div>
    <p id=words>Words</p>
    <video id=film src="https://cdn.example.com/film.mp4"></video></body>`
const BOXES = { body: [0, 0, 1000, 800], one: [20, 20, 400, 300], clip: [500, 20, 300, 200], two: [460, 20, 380, 200],
    words: [20, 400, 400, 40], film: [20, 460, 480, 270] }

// A page with a clock of its own, that only goes when the test sleeps. So it's the same on a Mac that is busy.
function timed(...args) {
    const one = page(...args), { window } = one, began = Date.now(), ran = window.performance.now(), due = new Map()
    let now = began, last = 0
    window.setTimeout = (act, ms = 0, ...rest) => { due.set(++last, { at: now + ms, act: () => act(...rest) }); return last }
    window.clearTimeout = id => due.delete(id)
    window.Date.now = () => now
    window.performance.now = () => ran + now - began
    const sleep = async ms => {
        for (const end = now + ms; ;) {
            await new Promise(done => setImmediate(done))
            const [id, next] = [...due].filter(([, { at }]) => at <= end).sort(([, a], [, b]) => a.at - b.at)[0] ?? []
            if (!next) { now = end; return }
            due.delete(id)
            now = Math.max(now, next.at)
            next.act()
        }
    }
    return { ...one, sleep, now: () => now }
}

test("the page tells what the rabbit is over, and takes it only there", () => {
    const { window, told, drag, last } = page(STORY, BOXES)
    window.pull("a")
    assert.deepEqual(told, [{ grabbit: "a", here: true, ratio: 1 }])
    assert.deepEqual(drag("dragover", 200, 100), { taken: true, effect: "move" })
    const { at, screen, dropped, thing } = last()
    assert.deepEqual([at, screen, dropped], [[200, 100], [300, 380], false])
    assert.deepEqual([thing.kind, thing.box, thing.round, thing.behind], ["picture", [20, 20, 400, 300], 12, "rgb(20, 30, 40)"])
    // Cut off by the box around it.
    drag("dragover", 600, 100)
    assert.deepEqual(last().thing.box, [500, 20, 300, 200])
    drag("dragover", 100, 500)
    assert.deepEqual([last().thing.kind, last().thing.box], ["video", [20, 460, 480, 270]])
    assert.deepEqual(drag("dragover", 100, 410), { taken: false, effect: undefined })
    assert.equal(last().thing, null)
})

const sites = readdirSync(root + "sites").map(name => JSON.parse(readFileSync(root + "sites/" + name, "utf8")))

test("in a post that is open, the picture the pointer is on lights up, also with something over it", () => {
    const boxes = { body: [0, 0, 1000, 800], one: [100, 100, 280, 190], two: [390, 100, 280, 190], cover: [100, 100, 280, 190], face: [20, 20, 64, 64], words: [100, 400, 500, 60] }
    const { window, drag, last } = page(`<body id=body><img id=face src="https://cdn.example.com/face.jpg"><img id=one src="https://cdn.example.com/one.jpg">
        <img id=two src="https://cdn.example.com/two.jpg"><p id=words>Words</p><div id=cover role=button></div></body>`, boxes, "https://bsky.app/profile/theonion.com/post/3n5dq3lamd22r")
    window.pull("a", sites)
    for (const [x, y, box] of [[200, 200, boxes.one], [500, 200, boxes.two], [200, 420, [0, 0, 1000, 800]], [40, 40, [0, 0, 1000, 800]]]) {
        drag("dragover", x, y)
        assert.deepEqual([last().thing.kind, last().thing.box], ["post", box])
    }
})

test("a header that stays on top hides what has gone under it", () => {
    const boxes = { body: [0, 0, 1000, 800], one: [20, -50, 400, 300], head: [0, 0, 1000, 60], find: [100, 10, 120, 40], foot: [0, 700, 1000, 100], two: [20, 600, 400, 300] }
    const { window, document, drag, last } = page(`<body id=body><img id=one src="https://cdn.example.com/one.jpg"><img id=two src="https://cdn.example.com/two.jpg">
        <div id=head style="position: sticky; background-color: rgb(255, 255, 255)"><span id=find>Find</span></div>
        <div id=foot style="position: fixed; background-color: rgba(0, 0, 0, 0.9)"></div></body>`, boxes)
    document.elementsFromPoint = (x, y) => [...document.querySelectorAll("*")].reverse().filter(e => {
        const { left, top, right, bottom } = e.getBoundingClientRect()
        return left <= x && x < right && top <= y && y < bottom
    })
    window.pull("a")
    drag("dragover", 200, 100)
    assert.deepEqual(last().thing.box, [20, 60, 400, 190])
    drag("dragover", 150, 30)
    assert.equal(last().thing, null)
    drag("dragover", 200, 650)
    assert.deepEqual(last().thing.box, [20, 600, 400, 100])
    // One that can be seen through doesn't hide anything.
    document.getElementById("head").style.backgroundColor = "rgba(255, 255, 255, 0.1)"
    drag("dragover", 150, 30)
    assert.deepEqual(last().thing.box, [20, 0, 400, 250])
    // Let go on the header, it isn't taken either, and the shortcut does the same. Also when Grabbit knows the place.
    document.getElementById("head").style.backgroundColor = "rgb(255, 255, 255)"
    for (const [id, letGo] of [["b", () => drag("drop", 150, 30)], ["c", () => window.grabbitPlace([250, 310], [100, 200, 1000, 880], 1)]]) {
        window.pull(id)
        drag("dragover", 150, 30)
        assert.equal(last().thing, null)
        letGo()
        assert.deepEqual([last().dropped || last().free, last().thing], [true, null])
    }
})

test("what a post is called on the sites it knows", () => {
    const kinds = {
        video: ["https://www.youtube.com/watch?v=jNQXAC9IVRw", "https://vimeo.com/1248920630", "https://tv.nrk.no/program/MSUS23030415", "https://www.tiktok.com/@nasa/video/7720719284049022221"],
        post: ["https://www.tiktok.com/@nasa/photo/7720374260904037646", "https://www.instagram.com/nasa/p/Dg74rqNj37P/", "https://x.com/NASA/status/2135098332821311956",
            "https://www.reddit.com/r/EarthPorn/comments/1ynvhrp/last_light/", "https://www.behance.net/gallery/260159335/Butterfree"],
    }
    for (const kind in kinds) for (const url of kinds[kind]) {
        const { window, drag, last } = page(STORY, BOXES, url)
        window.pull("a", sites)
        drag("dragover", 100, 410)
        assert.equal(last().thing?.kind, kind, url)
    }
})

test("the same thing keeps its name, also when the page is scrolled", async () => {
    const { window, told, drag, last, sleep } = timed(STORY, BOXES), boxes = BOXES.one
    window.pull("a")
    drag("dragover", 200, 100)
    const { key } = last().thing
    drag("dragover", 210, 110)
    assert.equal(last().thing.key, key)
    BOXES.one = [20, -80, 400, 300]
    try {
        window.dispatchEvent(new window.Event("scroll"))
        assert.deepEqual([last().thing.key, last().thing.box, last().turns], [key, [20, 0, 400, 220], 1])
        // Out of the window and back again.
        BOXES.one = [20, -400, 400, 300]
        window.dispatchEvent(new window.Event("scroll"))
        assert.equal(last().thing, null)
        BOXES.one = [20, -80, 400, 300]
        window.dispatchEvent(new window.Event("scroll"))
        assert.deepEqual([last().thing.key, last().thing.box], [key, [20, 0, 400, 220]])
    } finally { BOXES.one = boxes }
    drag("dragover", 600, 100)
    assert.notEqual(last().thing.key, key)
    // Nothing new: not for every dot the pointer moves, but now and then.
    const count = told.length
    for (let x = 600; x < 620; x++) drag("dragover", x, 100)
    assert.ok(told.length - count <= 1, String(told.length - count))
    await sleep(70)
    drag("dragover", 620, 100)
    assert.ok(told.length > count)
})

test("the page's own places for files don't hear about it", () => {
    const { window, document, drag, told, last } = page(STORY, BOXES), heard = []
    window.pull("a")
    for (const type of ["dragenter", "dragover", "dragleave", "drop"]) for (const on of [window, document, document.getElementById("one")]) {
        on.addEventListener(type, () => heard.push(type), true)
    }
    for (const type of ["dragenter", "dragover", "drop"]) drag(type, 200, 100)
    assert.deepEqual(heard, [])
    assert.deepEqual([last().dropped, last().thing.kind], [true, "picture"])
    // Where the link is looked for.
    assert.deepEqual(plain(window.grabbitAt), { x: 200, y: 100 })
    const count = told.length
    window.grabbitPlace([700, 380], [100, 200, 1000, 880], 1)  // It has been let go already.
    assert.equal(told.length, count)
})

test("let go before the page was listening, with a panel beside the page", async () => {
    // The page is 1000 wide in a window of 1400, and it begins at 100, 280 on the screen. The panel is on the right.
    const letGo = (window, id) => { window.pull(id); window.grabbitPlace([300, 380], [100, 200, 1400, 880], 1) }
    const { window, drag, told, last, sleep } = timed(STORY, BOXES), hover = window.Element.prototype.matches
    letGo(window, "moves")
    const count = told.length
    drag("dragleave", 200, 410)
    await sleep(120)
    assert.equal(told.length, count)
    window.dispatchEvent(new window.MouseEvent("pointermove", { clientX: 201, clientY: 100, screenX: 301, screenY: 380 }))
    await sleep(80)
    assert.deepEqual([last().at, last().thing?.box], [[200, 100], [20, 20, 400, 300]])
    window.Element.prototype.matches = function (what) { return what === ":hover" ? this.id === "one" : hover.call(this, what) }
    letGo(window, "still")
    assert.deepEqual([last().at, last().thing?.box], [[200, 100], [20, 20, 400, 300]])
    // Nothing says so.
    window.Element.prototype.matches = hover
    window.pull("left")
    window.grabbitPlace([700, 380], [100, 200, 1400, 880], 1)
    await sleep(400)
    assert.deepEqual([last().at, last().thing?.box], [[200, 100], [20, 20, 400, 300]])
    // Back before that.
    letGo(window, "back")
    window.grabbitLeave("back")
    const before = plain(last())
    await sleep(80)
    assert.deepEqual(last(), before)
})

test("when that was, if the browser knows", () => {
    const { window, document, last, now } = timed(STORY, BOXES)
    const time = () => {
        const event = new window.MouseEvent("dragover", { clientX: 200, clientY: 100, screenX: 300, screenY: 380, bubbles: true, cancelable: true })
        event.dataTransfer = {}
        Object.defineProperty(event, "timeStamp", { value: window.performance.now() - 500 })
        document.getElementById("one").dispatchEvent(event)
        return last().time
    }
    window.pull("a")
    const ago = now() - time()
    assert.ok(ago > 495 && ago < 600, String(ago))
    // Firefox says when the drag began, all the way.
    window.mozInnerScreenX = 100
    window.pull("b")
    assert.equal(time(), undefined)
    assert.deepEqual(last().screen, [300, 380])
})

test("a page in a frame tells the page around it", async () => {
    const boxes = { body: [0, 0, 1000, 800], frame: [100, 50, 600, 400], words: [20, 500, 400, 40] }
    const { window, document, drag, told, last, sleep, now } = timed("<body id=body><p id=words>Words</p><iframe id=frame></iframe></body>", boxes)
    const frame = document.getElementById("frame"), asked = []
    Object.defineProperties(frame, { offsetWidth: { value: 400 }, clientLeft: { value: 2 }, clientTop: { value: 2 } })  // Shown at 150 %.
    frame.contentWindow.postMessage = what => asked.push(plain(what))
    // What it sends can't be changed. Firefox throws then, and the answer would be lost.
    const tell = what => {
        const data = { grabbit: "a", at: [10, 20], screen: [218, 363], time: now(), ratio: 1.5, turns: 0, dropped: false, free: false, ...what }
        for (const part of [data, data.thing, data.thing?.box]) Object.freeze(part)
        window.dispatchEvent(new window.MessageEvent("message", { data, source: frame.contentWindow }))
    }
    window.pull("a")
    drag("dragover", 200, 510)
    drag("dragleave", 200, 510)
    const thing = { key: "k", kind: "picture", box: [0, 0, 300, 280], round: 4, behind: "rgb(1, 2, 3)" }
    tell({ thing })
    assert.deepEqual([last().at, last().screen, last().ratio], [[118, 83], [218, 363], 1])
    assert.deepEqual(last().thing, { ...thing, box: [103, 53, 450, 420], round: 6 })
    const count = told.length
    tell({ grabbit: "another", thing: null })
    await sleep(120)  // Into the frame isn't out of the page.
    assert.equal(told.length, count)
    tell({ thing, dropped: true })
    assert.equal(last().dropped, true)
    assert.equal(window.grabbitGot.here, false)
    // Let go there before the browser knew: the frame is asked first, and answers for itself.
    window.pull("b")
    window.grabbitPlace([100 + 103 + 15, 280 + 53 + 30], [100, 200, 1000, 880], 1)
    assert.deepEqual(asked, [{ grabbit: "b", place: [10, 20], screen: [218, 363] }])
    tell({ grabbit: "b", thing, free: true })
    assert.deepEqual([last().free, last().thing.key], [true, "k"])
    // One that doesn't answer isn't waited for, for long.
    const silent = told.length
    asked.length = 0
    window.pull("c")
    window.grabbitPlace([218, 363], [100, 200, 1000, 880], 1)
    await sleep(450)
    assert.deepEqual(told.slice(silent).map(one => one.here ? "here" : one.again ? "again" : one.free), ["here", "again", "again", true])
    assert.deepEqual([last().at, asked.length], [[118, 83], 6])
})

test("a frame that came after the rabbit was out gets to hear about it", async () => {
    const boxes = { body: [0, 0, 1000, 800], frame: [100, 50, 600, 400], words: [20, 500, 400, 40] }
    const { window, document, drag, told, last, sleep } = timed("<body id=body><p id=words>Words</p><iframe id=frame></iframe></body>", boxes)
    const frame = document.getElementById("frame"), asked = [], thing = { key: "k", kind: "picture", box: [0, 0, 300, 200], round: 0, behind: "" }
    Object.defineProperty(frame, "offsetWidth", { value: 600 })
    const tell = what => window.dispatchEvent(new window.MessageEvent("message", { data: { grabbit: "a", ...what }, source: frame.contentWindow }))
    const inside = { at: [10, 20], screen: [210, 350], ratio: 1, turns: 0, dropped: false, free: false, thing }
    const again = () => told.filter(one => one.again).length
    // The frame comes under the pointer, and nothing is heard any more.
    window.pull("a")
    await sleep(200)
    assert.equal(again(), 0)  // It isn't here yet.
    frame.remove()
    drag("dragover", 200, 510)
    drag("dragleave", 200, 510)
    document.body.append(frame)
    await sleep(200)
    assert.deepEqual([again(), told.filter(one => one.out).length], [1, 1])
    await sleep(500)
    assert.equal(again(), 2)  // It may have been loading.
    // Now it tells, and is left alone.
    for (let n = 0; n < 5; n++) { tell({ ...inside, at: [n, 20] }); await sleep(60) }
    assert.deepEqual([again(), last().thing.key], [2, "k"])
    // Another frame in there has the same wish.
    tell({ again: true })
    assert.equal(again(), 3)
    // Let go in there. It's asked until it is listening.
    window.pull("b")
    frame.contentWindow.postMessage = what => { asked.push(plain(what)); if (asked.length === 3) tell({ ...inside, grabbit: "b", free: true }) }
    window.grabbitPlace([210, 350], [100, 200, 1000, 880], 1)
    await sleep(450)
    assert.deepEqual([asked.length, last().free, last().thing.key], [3, true, "k"])
})

test("a frame the rabbit has left says so late, and the place it was let go is kept", async () => {
    const boxes = { body: [0, 0, 1000, 800], frame: [500, 20, 300, 200], one: [20, 20, 400, 300] }
    const { window, document, drag, told, last, sleep, now } = timed(`<body id=body><img id=one src="https://cdn.example.com/one.jpg"><iframe id=frame></iframe></body>`, boxes)
    const source = document.getElementById("frame").contentWindow, thing = { key: "k", kind: "picture", box: [0, 0, 300, 200], round: 0, behind: "" }
    const tell = what => window.dispatchEvent(new window.MessageEvent("message", { data: { grabbit: "a", ...what }, source }))
    const inside = { at: [10, 20], screen: [610, 320], time: now(), ratio: 1, turns: 0, dropped: false, free: false, thing }
    window.pull("a")
    tell(inside)
    assert.equal(last().thing.key, "k")
    await sleep(60)
    drag("dragover", 200, 100)
    drag("drop", 200, 100)
    const count = told.length
    tell(inside)
    tell({ ...inside, time: undefined })  // Firefox
    tell({ out: true })
    await sleep(120)
    assert.equal(told.length, count)
    assert.deepEqual(plain(window.grabbitAt), { x: 200, y: 100 })
    assert.deepEqual([last().dropped, last().thing.box], [true, [20, 20, 400, 300]])
    // Out of the page from there.
    window.pull("a2")
    tell({ ...inside, grabbit: "a2", time: now() })
    tell({ grabbit: "a2", out: true })
    await sleep(120)
    assert.deepEqual(last(), { grabbit: "a2", out: true })
    assert.equal(window.grabbitAt, undefined)
})

test("let go before the browser knew: Grabbit gives the place on the screen", async () => {
    const { window, drag, told, last, sleep } = timed(STORY, BOXES)
    window.pull("a")
    drag("dragover", 200, 410)
    window.grabbitPlace([300, 380], [100, 200, 1000, 880], 1)
    assert.deepEqual([last().free, last().at, last().thing.box], [true, [200, 100], [20, 20, 400, 300]])
    // What comes late from the drag doesn't count.
    const count = told.length
    drag("dragover", 200, 410)
    drag("dragleave", 200, 410)
    await sleep(120)
    assert.equal(told.length, count)
    assert.deepEqual(plain(window.grabbitAt), { x: 200, y: 100 })
    // On a sharper screen, zoomed to 150 %, with a panel to the left of the page.
    const other = timed(STORY, BOXES)
    other.window.devicePixelRatio = 3
    other.window.pull("a")
    other.window.grabbitPlace([10 + 300 + 200 * 1.5, 50 + 80 + 100 * 1.5], [10, 50, 1800, 80 + 1200], 2)
    await other.sleep(400)
    assert.deepEqual([other.last().at, other.last().thing?.box], [[200, 100], [20, 20, 400, 300]])
})

test("the page can begin higher up than the window says, but not where the browser makes it up", () => {
    // Developer tools are open below the page, so the window is that much higher than the page and its toolbar.
    const { window, drag, last } = page(STORY, BOXES), place = [[300, 380], [100, 200, 1000, 1180], 1]
    window.pull("a")
    drag("dragover", 200, 410)
    window.grabbitPlace(...place)
    assert.deepEqual([last().at, last().thing?.box], [[200, 100], [20, 20, 400, 300]])
    // Brave says that every window is in the corner of the screen.
    const other = page(STORY, BOXES), event = new other.window.MouseEvent("pointermove", { clientX: 200, clientY: 410, screenX: 203, screenY: 415, bubbles: true })
    other.window.pull("a")
    other.window.dispatchEvent(event)
    other.window.grabbitPlace([300, 380], [100, 200, 1000, 880], 1)
    assert.deepEqual([other.last().at, other.last().thing?.box], [[200, 100], [20, 20, 400, 300]])
})

test("let go on the toolbar, nothing is taken, also when the page is about one video", () => {
    const { window } = page(STORY, BOXES, "https://www.youtube.com/watch?v=jNQXAC9IVRw")
    const pick = () => window.eval(`((SITES, outside, at, now) => {${part("core")}${part("pick")}})`)(sites, undefined, true)
    window.pull("a", sites)
    window.grabbitPlace([300, 230], [100, 200, 1000, 880], 1)
    assert.equal(pick(), "")
    window.pull("b", sites)
    window.grabbitPlace([300, 690], [100, 200, 1000, 880], 1)
    assert.equal(pick(), "https://www.youtube.com/watch?v=jNQXAC9IVRw")
})

test("a picture in a frame is taken, unless it can be the still of a player there", () => {
    const pick = (html, box, hovered, type) => {
        const { window, document } = page(`<body id=body>${html}</body>`, { body: [0, 0, 1000, 800], one: box }, "https://frame.example.net/embed/7")
        if (type) Object.defineProperty(document, "contentType", { value: type })
        const plainly = document.querySelectorAll.bind(document)
        document.querySelectorAll = what => plainly(what.startsWith(":hover") ? hovered ?? "#one" : what)
        // jsdom has no frames inside frames here, so the page is told that it is in one.
        const { depth, ...rest } = window.eval(`((SITES, outside, at, window, now) => {${part("core")}${part("pick")}})`)([], "https://frame.example.net/embed/7#grabbit-from=x&grabbit-frame", undefined,
            { parent: { get parent() { return this } } })
        return plain({ depth, ...rest })
    }
    const small = [20, 20, 300, 200], large = [0, 0, 1000, 800], shown = "https://cdn.example.com/one.jpg", from = "#grabbit-from=https%3A%2F%2Fframe.example.net%2Fembed%2F7"
    const picture = `<img id=one src="${shown}">`, itself = { depth: 1, over: true, link: shown + from, still: "" }, still = { depth: 1, over: true, link: "", still: shown }
    assert.deepEqual(pick(picture, small), itself)
    assert.deepEqual(pick(`<p style="display: block">Words</p>${picture}`, small), itself)
    assert.deepEqual(pick(picture, large), still, "it fills the frame")
    for (const sign of ["<button>Play</button>", "<script>const list = '/a.m3u8'</script>", "<video></video>", "<iframe></iframe>"]) assert.deepEqual(pick(picture + sign, small), still, sign)
    // A file opened in the frame: that can't be the still of a player.
    assert.equal(pick(`<img id=one src="https://frame.example.net/embed/7">`, large, "#one", "image/png").link, "https://frame.example.net/embed/7" + from + "&grabbit-picture")
    // What isn't a picture is what it is.
    assert.equal(pick(`<a id=one href="https://cdn.example.com/song.mp3">Song</a><button>Play</button>`, small).link, "https://cdn.example.com/song.mp3" + from)
})

test("of the frames that say the rabbit is in them, the one it was let go in counts", () => {
    const { grabbitInside, grabbitStill } = new Function(part("inside") + "; return { grabbitInside, grabbitStill }")(), page = "https://news.example.com/1"
    const one = (depth, name, more) => ({ depth, over: true, link: `https://${name}.example.net/a.jpg#grabbit-from=x`, still: `https://${name}.example.net/b.jpg`, ...more })
    const got = { got: true }, name = answers => [grabbitInside(answers, page), grabbitStill(answers, "#")].map(text => /(\w+)\.example/.exec(decodeURIComponent(text))[1])
    assert.deepEqual(name([one(1, "outer"), one(2, "inner")]), ["inner", "inner"])
    assert.deepEqual(name([one(2, "passed"), one(1, "right", got)]), ["right", "right"])
    assert.deepEqual(name([one(1, "outer", got), one(3, "passed"), one(2, "inner", got)]), ["inner", "inner"])
})

test("a cookie box from another site is told about, also when the page doesn't know that the pointer is on it", () => {
    const { window, document } = page(`<body><div id=one style="position: fixed"><p>We value your privacy</p><button>I agree</button></div></body>`, { one: [0, 0, 1000, 800] }, "https://cmp.example.net/index.html?message=1")
    const plainly = document.querySelectorAll.bind(document)
    document.querySelectorAll = what => plainly(what.startsWith(":hover") ? "#one" : what)
    Object.defineProperty(window, "parent", { value: {}, configurable: true })
    const inside = window.eval(`((SITES, outside, at, window, now) => {${part("core")}${part("pick")}})`)([], "", undefined, { parent: { get parent() { return this } } })
    assert.deepEqual(plain(inside), { depth: 1, over: true, link: "", still: "", asks: true })
    const grabbitInside = new Function(part("inside") + "; return grabbitInside")(), news = "https://news.example.com/1"
    const says = news + "#grabbit-from=" + encodeURIComponent(news) + "&grabbit-consent", film = { depth: 1, over: false, link: "https://player.example.org/film.mp4#grabbit-from=x" }
    assert.equal(grabbitInside([null, inside], news + "#top"), says)
    assert.equal(grabbitInside([film, inside], news), says, "never the film beside it")
    assert.equal(grabbitInside([film, { ...inside, over: false }], news), film.link, "the pointer is somewhere else")
    assert.equal(grabbitInside([inside], "http://news.example.com/1"), "")
})

test("the still of a frame goes along with its address, from the innermost one", () => {
    const grabbitStill = new Function(part("inside") + "; return grabbitStill")(), link = "https://frame.example.net/embed/7#grabbit-from=x&grabbit-frame"
    const seen = (depth, still, over = true) => ({ depth, over, still, link: "" }), image = "&grabbit-image=https%3A%2F%2Fcdn.example.com%2F"
    assert.equal(grabbitStill([null, seen(1, "https://cdn.example.com/a.jpg"), seen(2, "https://cdn.example.com/b.jpg"), seen(3, ""), seen(4, "https://cdn.example.com/c.jpg", false)], link), link + image + "b.jpg")
    assert.equal(grabbitStill([seen(1, "")], link), link)
    assert.equal(grabbitStill([seen(1, "https://cdn.example.com/a.jpg")], link + image + "z.jpg"), link + image + "z.jpg")
})

test("the page forgets it when the rabbit is back, or another one comes", async () => {
    const { window, drag, told, sleep } = timed(STORY, BOXES)
    window.pull("a")
    window.pull("a")
    assert.equal(told.length, 1)
    window.pull("b")
    drag("dragover", 200, 100)
    assert.deepEqual(told.map(one => one.grabbit), ["a", "b", "b"])
    window.grabbitLeave("a")  // Only its own.
    drag("dragover", 600, 100)
    assert.equal(told.length, 4)
    // Out of the page, and then back in the menu bar.
    drag("dragleave", 600, 100)
    await sleep(120)
    assert.deepEqual(told.at(-1), { grabbit: "b", out: true })
    window.grabbitLeave("b")
    assert.deepEqual([drag("dragover", 200, 100).taken, told.length], [false, 5])
    assert.deepEqual(["grabbitLeave", "grabbitPlace", "grabbitAt"].filter(name => name in window), [])
})

test("a drawing it was let go on is saved with the icon from its file", async () => {
    const { window, drag, last } = page(`<svg id=one width="400" height="300"><use href="/icons.svg#a"/></svg>`, { one: [20, 20, 400, 300] })
    window.XMLHttpRequest = class {
        open() {}
        send() { setTimeout(() => { Object.assign(this, { status: 200, response: `<svg xmlns="http://www.w3.org/2000/svg"><symbol id="a"><path d="M2 2h9"/></symbol></svg>` }); this.onloadend() }, 5) }
        abort() {}
    }
    window.pull("a")
    window.dispatchEvent(new window.MouseEvent("pointermove", { clientX: 200, clientY: 100, screenX: 300, screenY: 380, bubbles: true }))
    drag("dragover", 200, 100)
    assert.equal(last().thing?.box[2], 400)  // Lit without the file.
    drag("drop", 200, 100)
    assert.ok(window.grabbitGot)
    const link = await window.eval(`((SITES, outside, at, now) => {${part("core")}${part("pick")}})`)([], undefined, true)
    assert.match(decodeURIComponent(link), /<path[^>]+d="M2 2h9"/)
})

test("what it was let go on is saved, wherever the pointer is now", () => {
    const { window, document } = page(STORY, BOXES)
    const pick = at => window.eval(`((SITES, outside, at, now) => {${part("core")}${part("pick")}})`)([], undefined, at)
    const hovered = document.querySelectorAll.bind(document)
    document.querySelectorAll = what => what.startsWith(":hover") ? hovered("#two") : hovered(what)
    assert.match(pick(), /two\.jpg/)
    assert.match(pick({ x: 200, y: 100 }), /one\.jpg/)
    window.grabbitAt = { x: 200, y: 100 }
    assert.match(pick(true), /one\.jpg/)
    delete window.grabbitAt
    assert.equal(pick(true), "")
})

test("what it was let go on is saved, also when the page has moved on", async () => {
    const boxes = { ...BOXES }, { window, dom, drag, sleep } = timed(STORY, boxes)
    const pick = (at, outside) => window.eval(`((SITES, outside, at, now) => {${part("core")}${part("pick")}})`)([], outside, at)
    const letGo = { drop: () => drag("drop", 200, 100), place: () => window.grabbitPlace([300, 380], [100, 200, 1000, 880], 1) }
    for (const how in letGo) {
        Object.assign(boxes, BOXES)
        window.pull(how)
        drag("dragover", 200, 100)
        assert.equal("grabbitGot" in window, false)  // Still on its way.
        letGo[how]()
        await sleep(60)
        // The video is there now, and the page has another address.
        Object.assign(boxes, { one: [20, -40, 400, 100], film: [20, 60, 480, 270] })
        dom.reconfigure({ url: "https://example.com/another" })
        assert.match(pick({ x: 200, y: 100 }), /film\.mp4/)
        assert.match(pick(true), /one\.jpg#grabbit-from=https%3A%2F%2Fexample\.com%2Fstory/)
        // Where it is now, for the page's own scripts. Nowhere, when it's out of the window or gone.
        assert.deepEqual(plain(window.grabbitGot.place()), { x: 200, y: 40 })
        boxes.one = [20, -400, 400, 300]
        assert.equal(window.grabbitGot.place(), null)
        window.grabbitLeave()
        assert.equal("grabbitGot" in window, false)
        dom.reconfigure({ url: "https://example.com/story" })
    }
    // Asked before the page had the time.
    Object.assign(boxes, BOXES)
    window.pull("c")
    letGo.drop()
    assert.match(pick(true), /one\.jpg/)
    // Let go on words: nothing is saved, whatever comes there.
    window.pull("d")
    drag("drop", 200, 410)
    assert.equal(window.grabbitGot.here, true)
    await sleep(60)
    boxes.one = [20, 300, 400, 300]
    assert.equal(pick(true), "")
})

// MARK: The extension

const temp = mkdtempSync(join(tmpdir(), "grabbit-pull-"))
after(() => rmSync(temp, { recursive: true, force: true }))
execFileSync("python3", ["-I", root + "scripts/build-extension.py", temp])

// Two windows, each with a tab in front, and one tab behind.
function browser() {
    const events = () => { const all = []; return { all, addListener: f => all.push(f), removeListener: f => all.splice(all.indexOf(f), 1) } }
    const windows = { 1: { id: 1, left: 0, top: 30, width: 900, height: 700 }, 2: { id: 2, left: 0, top: 30, width: 900, height: 700 } }
    const tabs = { 11: { id: 11, windowId: 1, active: true, url: "https://example.com/a" }, 21: { id: 21, windowId: 2, active: true, url: "https://example.com/b" },
        22: { id: 22, windowId: 2, active: false, url: "https://example.com/c" } }
    const sent = [], ran = [], hear = [], state = { hidden: {}, closed: new Set(), access: true, last: 2, answer: null }
    const api = {
        runtime: { connectNative: () => ({ onMessage: { addListener: f => hear.push(f) }, onDisconnect: events(), postMessage: m => sent.push(plain(m)) }),
            getManifest: () => ({ version: "1" }), onStartup: events(), onInstalled: events(), onMessage: events(), reload() {} },
        permissions: { contains: async () => state.access },
        action: { setBadgeText: async () => {}, setBadgeBackgroundColor: async () => {} },
        tabs: { onActivated: events(), onUpdated: events(), get: async id => { if (!tabs[id]) throw new Error("No tab with id: " + id); return tabs[id] },
            query: async ({ active, windowId }) => Object.values(tabs).filter(tab => (!active || tab.active) && (windowId ?? tab.windowId) === tab.windowId) },
        windows: { get: async id => windows[id], getLastFocused: async () => { if (!state.last) throw new Error("Invalid window"); return { id: state.last, focused: true } } },
        scripting: { executeScript: async ({ target, func, args, world }) => {
            if (state.closed.has(target.tabId)) throw new Error("Cannot access a chrome:// URL")
            ran.push({ tab: target.tabId, all: Boolean(target.allFrames), func: func.name, args: args?.filter(one => !Array.isArray(one) || typeof one[0] === "number") })
            if (func.name === "grabbitFollow") return []
            if (func.name === "grabbitPick") return [{ frameId: 0, result: state.answer?.(world, args.at(-1)) ?? "https://example.com/one.jpg#grabbit-from=x" }]
            return [{ frameId: 0, result: vm.runInNewContext(`(${func})(...args)`, { args: args ?? [], grabbitPlace() {}, grabbitLeave() {}, ...state.page,
                document: { hidden: Boolean(state.hidden[target.tabId]), querySelector: () => state.pointer === target.tabId ? {} : null } }) }]
        } },
    }
    const context = vm.createContext({ chrome: api, clearTimeout, setTimeout })
    for (const file of ["generated/core.js", "generated/sites.js", "background.js"]) vm.runInContext(readFileSync(join(temp, file), "utf8"), context)
    sent.length = 0
    return { api, tabs, sent, ran, state, ask: message => hear[0](message), later: ms => vm.runInContext(`{ const now = Date.now; Date.now = () => now() + ${ms} }`, context),
        tell: (tab, pull) => api.runtime.onMessage.all.forEach(f => f({ pull }, { tab: tabs[tab] }, () => {})) }
}

test("the extension listens in the pages in front, and passes on what they tell", async () => {
    const { api, tabs, sent, ran, ask, tell } = browser()
    await ask({ type: "pull", id: "a" })
    await sleep(60)
    assert.deepEqual(ran.map(one => [one.tab, one.all, one.func]), [[11, true, "grabbitFollow"], [21, true, "grabbitFollow"]])
    const sight = { grabbit: "a", at: [200, 100], screen: [300, 380], ratio: 1, turns: 0, dropped: false, free: false, thing: null }
    tell(21, sight)
    tell(21, { ...sight, grabbit: "old" })
    assert.deepEqual(sent, [{ type: "sight", id: "a", tab: 21, at: [200, 100], screen: [300, 380], ratio: 1, turns: 0, dropped: false, free: false, thing: null }])
    // Another tab comes to the front, and one is loaded again.
    Object.assign(tabs[22], { active: true })
    for (const f of api.tabs.onActivated.all) await f({ tabId: 22 })
    for (const f of api.tabs.onUpdated.all) await f(11, { status: "loading" }, tabs[11])
    for (const f of api.tabs.onUpdated.all) await f(11, { title: "Something else" }, tabs[11])
    assert.deepEqual(ran.slice(2).map(one => one.tab), [22, 11])
    // A frame came later. It's put in there too, and that is nothing for Grabbit.
    ran.length = sent.length = 0
    tell(21, { grabbit: "a", again: true })
    assert.deepEqual([ran.map(one => [one.tab, one.all, one.func]), sent], [[[21, true, "grabbitFollow"]], []])
    // Back again: the pages are told, and nothing more is passed on.
    ran.length = sent.length = 0
    await ask({ type: "back", id: "another" })
    assert.equal(ran.length, 0)
    await ask({ type: "back", id: "a" })
    await sleep(60)
    assert.deepEqual(ran.map(one => one.tab).sort(), [11, 21, 22])
    tell(21, sight)
    assert.equal(sent.length, 0)
})

test("a page nobody may read, and an extension without access, say so", async () => {
    const { sent, state, ask } = browser()
    state.closed.add(21)
    await ask({ type: "pull", id: "a" })
    await sleep(60)
    assert.deepEqual(sent, [{ type: "sight", id: "a", tab: 21, error: "unreadable", window: [0, 30, 900, 700] }])
    state.access = false
    state.closed.add(11)
    sent.length = 0
    await ask({ type: "pull", id: "b" })
    await sleep(60)
    assert.deepEqual([...new Set(sent.map(one => one.error))], ["no-host-permission"])
})

test("of two windows in the same place, only the one in front is asked", async () => {
    const { sent, ran, state, ask } = browser(), place = { type: "place", id: "a", at: [300, 380], window: [1, 30, 900, 701], dots: 2, all: 2 }
    const asked = async () => { ran.length = sent.length = 0; await ask(place); return ran.map(one => [one.tab, ...one.args]) }
    const known = () => sent.map(one => { assert.deepEqual([one.type, one.id, Boolean(one.tab)], ["sight", "a", one.known]); return one.known })
    await ask({ type: "pull", id: "a" })
    const where = [[300, 380], [1, 30, 900, 701], 2]
    assert.deepEqual(plain(await asked()), [[21, false, ...where]])  // The one that was used last.
    assert.equal(sent[0].tab, 21)
    assert.deepEqual(known(), [true])
    state.last = 1
    assert.deepEqual(plain(await asked()), [[11, false, ...where]])
    state.hidden[11] = true
    assert.deepEqual(plain(await asked()).map(([tab, hidden]) => [tab, hidden]), [[11, false], [21, false]])
    state.hidden[21] = true  // Covered by something else, says the browser. Grabbit saw it.
    assert.deepEqual(plain(await asked()).map(([tab, hidden]) => [tab, hidden]), [[11, false], [21, false], [11, true]])
    // There are three, and the extension knows two. The third is private, and right in front of them.
    place.all = 3
    assert.deepEqual(plain(await asked()).map(([tab, hidden]) => [tab, hidden]), [[11, false], [21, false]])
    assert.deepEqual(known(), [true, false])
    state.hidden[21] = false  // Or behind them.
    assert.deepEqual(plain(await asked()).map(([tab, hidden]) => [tab, hidden]), [[11, false], [21, false]])
    assert.deepEqual(known(), [true])
    // Firefox says that all of them show, and nothing about a private one that was used last.
    const used = state.last
    state.last = 0
    assert.deepEqual(await asked(), [])
    assert.deepEqual(known(), [false])
    place.all = 2
    assert.deepEqual(plain(await asked()).map(([tab, hidden]) => [tab, hidden]), [[11, false], [21, false]], "no private one in that place")
    Object.assign(state, { last: used })
    // A private one in a place of its own.
    place.window = [400, 30, 900, 700]
    assert.deepEqual(await asked(), [])
    assert.deepEqual(known(), [false])
})

test("a page behind one that nobody may read isn't taken", async () => {
    const { sent, ran, state, ask } = browser(), frame = [0, 30, 900, 700], place = { type: "place", id: "a", at: [300, 380], window: frame, dots: 2, all: 2 }
    const asked = async () => { ran.length = sent.length = 0; await ask(place); return [plain(ran).map(one => [one.tab, one.args[0]]), sent.map(({ type, id, ...one }) => one)] }
    state.closed.add(21)
    await ask({ type: "pull", id: "a" })
    await sleep(60)
    // A new tab in front, and a page in the window behind it, which the browser says is hidden.
    state.hidden[11] = true
    assert.deepEqual(await asked(), [[], [{ known: true, tab: 21 }, { tab: 21, error: "unreadable", window: frame }]])
    // The page was used last, so it's in front, whatever the browser says.
    state.last = 1
    assert.deepEqual(await asked(), [[[11, false], [11, true]], [{ known: true, tab: 11 }]])
    // Neither was. The page that shows is in front, and otherwise nothing is taken.
    state.last = 3
    assert.deepEqual(await asked(), [[[11, false]], [{ known: true, tab: 11 }, { known: false, tab: 0 }]])
    state.hidden[11] = false
    assert.deepEqual(await asked(), [[[11, false]], [{ known: true, tab: 11 }]])
})

test("two pages side by side in one window: both are listened to, and the one it was let go on is taken", async () => {
    const { api, tabs, sent, ran, state, ask, tell } = browser(), frame = [0, 30, 900, 700]
    // Chrome 145: 11 is in use, on the right, and 12 shares its window. 22 shares with nobody that shows.
    Object.assign(tabs, { 12: { id: 12, windowId: 1, index: 0, active: false, splitViewId: 5, width: 420, height: 580, url: "https://example.com/d" } })
    Object.assign(tabs[11], { index: 1, splitViewId: 5, width: 420, height: 580 })
    for (const id of [21, 22]) tabs[id].splitViewId = -1
    const both = api.tabs.query
    api.tabs.query = async about => (await both(about)).sort((a, b) => (a.index ?? 0) - (b.index ?? 0))
    const put = async (x, y = 380) => { ran.length = sent.length = 0; await ask({ type: "place", id: "a", at: [x, y], window: frame, dots: 2, all: 1 }); return [plain(ran).filter(one => one.args?.length === 4).map(one => [one.tab, ...one.args.slice(1, 3)]), sent[0]?.tab] }
    state.last = 1
    tabs[21].active = false
    await ask({ type: "pull", id: "a" })
    await sleep(60)
    assert.deepEqual(ran.map(one => one.tab).sort(), [11, 12])
    assert.deepEqual(await put(100), [[[12, [100, 380], [0, 30, 450, 700]]], 12])
    assert.deepEqual(await put(800), [[[11, [800, 380], [450, 30, 450, 700]]], 11])
    // One on top of the other.
    for (const id of [11, 12]) Object.assign(tabs[id], { width: 880, height: 280 })
    assert.deepEqual(await put(100, 200), [[[12, [100, 200], [0, 30, 900, 397]]], 12])
    assert.deepEqual(await put(100, 600), [[[11, [100, 600], [0, 427, 900, 303]]], 11])
    // Chrome only gives a picture of the page in use. The rabbit has a blank card from the other one.
    let shots = 0
    api.tabs.captureVisibleTab = async () => { shots++; throw new Error("not in this test") }
    const sight = { grabbit: "a", at: [1, 1], screen: [1, 1], ratio: 1, turns: 0, dropped: false, free: false, thing: { key: "k", kind: "picture", box: [0, 0, 9, 9] } }
    tell(12, sight)
    await sleep(80)
    assert.equal(shots, 0)
    tell(11, sight)
    await sleep(80)
    assert.equal(shots, 1)
    // The shortcut goes by the pointer.
    for (const [pointer, right] of [[11, 11], [12, 12], [0, 11]]) {
        state.pointer = pointer
        ran.length = 0
        await ask({ type: "grab", id: "g" + pointer })
        assert.equal(ran.at(-1).tab, right, `the pointer is on ${pointer}`)
    }
    // A page nobody may read says so only when it's let go on that one.
    await ask({ type: "back", id: "a" })
    state.closed.add(12)
    sent.length = 0
    await ask({ type: "pull", id: "a" })
    await sleep(60)
    assert.deepEqual(sent, [])
    assert.deepEqual(await put(100, 200), [[], 12])
    assert.deepEqual(sent.at(-1), { type: "sight", id: "a", tab: 12, error: "unreadable", window: frame })
    assert.deepEqual((await put(100, 600))[1], 11)
})

test("when Grabbit has quit without a word, a page that is loaded later has its drags to itself", async () => {
    const { api, tabs, ran, ask, later } = browser(), load = async () => { ran.length = 0; for (const f of api.tabs.onUpdated.all) await f(11, { status: "loading" }, tabs[11]); for (const f of api.tabs.onActivated.all) await f({ tabId: 22 }); return ran.map(one => one.tab) }
    await ask({ type: "pull", id: "a" })
    await sleep(60)
    assert.deepEqual(await load(), [11, 22])
    later(91000)
    assert.deepEqual(await load(), [])
    await ask({ type: "pull", id: "b" })
    await sleep(60)
    assert.deepEqual(await load(), [11, 22])
})

test("the link is for the page and the place where it was let go", async () => {
    const { sent, ran, state, ask } = browser()
    await ask({ type: "pull", id: "a" })
    ran.length = 0
    await ask({ type: "grab", id: "g", pull: "a", tab: 11 })
    assert.deepEqual(ran.map(one => [one.tab, one.func, one.args.at(-1)]), [[11, "grabbitPick", true]])
    assert.deepEqual(sent.at(-1), { type: "result", id: "g", focused: true, link: "https://example.com/one.jpg#grabbit-from=x", page: "https://example.com/a", error: "", hidden: false })
    // The shortcut still goes by the pointer.
    await ask({ type: "grab", id: "h" })
    assert.equal(ran.at(-1).args.at(-1), false)
    // In a private window, where Firefox only gives an error.
    state.last = ran.length = 0
    for (const type of ["grab", "moment", "pictures"]) {
        await ask({ type, id: "p" })
        assert.deepEqual([sent.at(-1).id, sent.at(-1).error, sent.at(-1).focused], ["p", "not-in-front", false])
    }
    assert.equal(ran.length, 0)
})

test("a tab that is closed before or while its page is asked is said to be closed", async () => {
    const { api, tabs, sent, state, ask } = browser(), run = api.scripting.executeScript, said = () => sent.at(-1).error
    api.scripting.executeScript = async () => { delete tabs[11]; throw new Error("Frame with ID 0 was removed.") }
    await ask({ type: "grab", id: "g", pull: "a", tab: 11 })
    assert.equal(said(), "closed")
    api.scripting.executeScript = run
    await ask({ type: "grab", id: "h", pull: "a", tab: 11 })
    assert.equal(said(), "closed")
    // Also without access to websites. One that is still open says what is wrong there.
    state.access = false
    await ask({ type: "grab", id: "i", pull: "a", tab: 11 })
    assert.equal(said(), "closed")
    state.closed.add(21)
    await ask({ type: "grab", id: "j", pull: "a", tab: 21 })
    assert.equal(said(), "no-host-permission")
    state.access = true
    await ask({ type: "grab", id: "k", pull: "a", tab: 21 })
    assert.equal(said(), "Cannot access a chrome:// URL")
    // The shortcut says what it always has.
    await ask({ type: "grab", id: "l" })
    assert.equal(said(), "Cannot access a chrome:// URL")
})

test("the player is asked about the thing that was let go on, wherever that is now", async () => {
    const { sent, state, ask } = browser(), film = "https://example.com/film#grabbit-from=x&grabbit-length=9.00", asked = []
    const grab = async (id, place, stream) => {
        asked.length = 0
        state.answer = (world, at) => { asked.push([world, plain(at)]); return world === "MAIN" ? stream : film + "&grabbit-more" }
        state.page = { grabbitAt: { x: 1, y: 2 }, ...(place !== undefined && { grabbitGot: Object.assign(() => ({}), { place: () => place }) }) }
        await ask({ type: "grab", id, pull: "a", tab: 11 })
        return sent.at(-1).link
    }
    const better = film + "&grabbit-stream=https%3A%2F%2Fexample.com%2Ffilm.m3u8", other = better.replaceAll("film", "other")
    await ask({ type: "pull", id: "a" })
    assert.equal(await grab("1", undefined, better), better)
    assert.deepEqual(asked, [["ISOLATED", true], ["MAIN", { x: 1, y: 2 }]])
    assert.equal(await grab("2", { x: 1, y: 40 }, better), better)
    assert.deepEqual(asked[1], ["MAIN", { x: 1, y: 40 }])
    // Another video there, or none of it left.
    assert.equal(await grab("3", { x: 1, y: 40 }, other), film + "&grabbit-more")
    assert.equal(await grab("4", null, better), film + "&grabbit-more")
    assert.deepEqual(asked, [["ISOLATED", true]])
})

test("let go on words, a frame that the rabbit passed doesn't answer for the page", async () => {
    // Firefox doesn't tell the frame that the pointer has left it.
    const { sent, ran, state, ask } = browser(), inside = "https://frame.example.net/one.jpg#grabbit-from=x"
    state.answer = (world, at) => ran.at(-1).all ? { depth: 1, over: true, link: inside } : ""
    await ask({ type: "pull", id: "a" })
    for (const [here, link] of [[true, ""], [false, inside], [undefined, inside]]) {
        ran.length = 0
        state.page = { grabbitGot: Object.assign(() => ({}), { here }) }
        await ask({ type: "grab", id: "g" + here, pull: "a", tab: 11 })
        assert.deepEqual([sent.at(-1).link, ran.some(one => one.all)], [link, !here], "on the page itself: " + here)
    }
    // The shortcut goes by the pointer, and there each frame knows.
    await ask({ type: "grab", id: "h" })
    assert.equal(sent.at(-1).link, inside)
})

// MARK: Aside

// Aside's own session: tabs that run what they are given in a page, and what is printed.
async function session(pages) {
    const printed = [], disk = {}, shots = [], tabs = pages.map(({ window }, n) => ({ n, url: () => "https://example.com/story", frames: () => [null, ...(pages[n].frames ?? [])],
        evaluate: async (act, about) => { if (pages[n].left) throw new Error("detached"); return pages[n].hung ? new Promise(() => {}) : plain(await window.eval(`(${act})`)(about)) }, screenshot: async about => { shots.push([n, about]); return pages[n].stuck ? sleep(9e3) : Buffer.from("tab " + n) } }))
    const fs = { writeFile: async (file, what) => { disk[file] = String(what) }, rm: async file => { delete disk[file] } }
    const code = script.replace("/*PULL*/null", '"a"').replace("const pull =", "var pull ="), names = {
        console: { log: text => printed.push(String(text)) }, Buffer, setTimeout, clearTimeout, sleep, encodeURIComponent, Promise, JSON, Date, Math, Object, URL, fs, pwd: "/aside/session", path: { join: (...parts) => parts.join("/") },
        listBrowserTabs: async () => pages.map((one, n) => ({ targetId: "t" + n, active: !one.behind, focusedWindow: one.used ?? n === 0 })).filter((_, n) => pages[n].left !== "closed"),
        attachBrowserTab: async id => { const tab = tabs[id.slice(1)]; if (pages[tab.n].closed) throw new Error("no"); return tab } }
    const context = vm.createContext(names)
    const run = async code => { printed.length = 0; await vm.runInContext(`(async () => {${code}\n})()`, context); return printed.join("\n").split("\n") }
    return { first: await run(code), run, disk, shots }
}

test("Aside: a line for what is new, then where there's a picture of it, and the link", async () => {
    const one = page(STORY, BOXES), two = { window: null, closed: true }, { first, run, disk, shots } = await session([one, two])
    assert.deepEqual(first.sort(), ['GRABBIT-HEARD:{"error":"unreadable","tab":1}', "GRABBIT-WATCHING"])
    // All of the page, before the rabbit gets there. Never a part of it, since Aside then moves the page.
    assert.deepEqual([plain(shots), disk], [[[0, { type: "jpeg" }]], { "/aside/session/grabbit-1.jpg": "tab 0" }])
    assert.deepEqual((await run("await hear()")).map(line => line.slice(0, 40)), ['GRABBIT-HEARD:{"here":true,"ratio":1,"ta'])
    one.drag("dragover", 200, 100)
    const heard = JSON.parse((await run("await hear()"))[0].replace("GRABBIT-HEARD:", ""))
    assert.deepEqual([heard.tab, heard.thing.box, heard.grabbit], [0, [20, 20, 400, 300], undefined])
    // When it has stayed there for a moment.
    await sleep(70)
    assert.deepEqual(await run("await hear()"), ["GRABBIT-LOOT:" + JSON.stringify({ tab: 0, key: heard.thing.key, file: "/aside/session/grabbit-1.jpg", box: [20, 20, 400, 300] })])
    assert.deepEqual(await run("await hear()"), [""])  // The same thing once.
    one.drag("drop", 200, 100)
    assert.match((await run("await hear()"))[0], /"dropped":true/)
    const [link, address] = await run("await grab(0)"), { length } = JSON.parse(link.replace("GRABBIT-LINK:", ""))
    assert.match(address, /^https:\/\/cdn\.example\.com\/one\.jpg#grabbit-from=/)
    assert.equal(length, address.length)
    assert.deepEqual(await run("piece(8)"), [address.slice(8)])
    await run("await leave()")
    assert.deepEqual(["grabbitLeave", "grabbitHeard", "grabbitPlace"].filter(name => name in one.window), [])
    assert.deepEqual(disk, {})
})

test("Aside: a tab that was closed is told apart from one that doesn't work", async () => {
    const one = page(STORY, BOXES), { run } = await session([one])
    one.left = "closed"
    assert.deepEqual(await run("await grab(0)"), ['GRABBIT-LINK:{"length":0,"closed":true}'])
    one.left = "elsewhere"
    await assert.rejects(run("await grab(0)"), /detached/)
})

test("Aside: a new picture of the page when it has moved on, and none when there is no answer", async () => {
    const one = page(STORY, BOXES), { run, disk, shots } = await session([one])
    const over = async (x, y) => { one.drag("dragover", x, y); await run("await hear()"); await sleep(70); return (await run("await hear()")).concat(await run("await hear()")).filter(line => /LOOT/.test(line)).map(line => JSON.parse(line.slice(13)).file.slice(-5, -4)).join() }
    await run("await hear()")
    assert.equal(await over(200, 100), "1")
    assert.equal(await over(600, 100), "1")  // Another thing in the same picture.
    one.window.dispatchEvent(new one.window.Event("scroll"))
    assert.equal(await over(200, 100), "2")
    assert.equal(shots.length, 2)
    one.stuck = true
    one.window.dispatchEvent(new one.window.Event("scroll"))
    assert.equal(await over(600, 100), "")
    assert.equal(Object.keys(disk).length, 2)
})

test("Aside: a frame that came later is listened to as well, and nothing the page told is lost", async () => {
    const one = page(STORY.replace("</body>", "<iframe id=frame></iframe></body>"), { ...BOXES, frame: [600, 400, 300, 200] }), { run } = await session([one]), put = []
    one.frames = [{ evaluate: async (act, about) => { put.push(plain(about)) } }]
    await run("await hear()")
    one.drag("dragover", 200, 100)
    one.window.dispatchEvent(new one.window.MessageEvent("message", { data: { grabbit: "a", again: true }, source: one.document.getElementById("frame").contentWindow }))
    const [line] = await run("await hear()"), heard = JSON.parse(line.replace("GRABBIT-HEARD:", ""))
    assert.deepEqual([put, heard.thing.box, heard.again], [[{ pull: "a" }], [20, 20, 400, 300], undefined])
    one.drag("dragover", 600, 100)
    await run("await hear()")
    assert.equal(put.length, 1)
})

test("Aside: the place on the screen goes to the page in that window", async () => {
    const pages = [page(STORY, BOXES), page(STORY, BOXES)], { run } = await session(pages)
    pages.forEach(({ window }, n) => Object.assign(window, { screenX: n * 500, screenY: 30, outerWidth: 1000, outerHeight: 880 }))
    pages.forEach(({ told }) => told.length = 0)
    await run("await place([700, 210], [500, 30, 1000, 880], 1, 1)")
    const heard = (await run("await hear()")).concat(await run("await hear()")).filter(line => line.includes('"free":true')).map(line => JSON.parse(line.slice(14)))
    assert.deepEqual(heard.map(one => [one.tab, one.at, one.thing.box]), [[1, [200, 100], [20, 20, 400, 300]]])
})

test("Aside: of windows in the same place it's the one in use, and never the page behind a private one", async () => {
    const pages = [page(STORY, BOXES), page(STORY, BOXES)], { run } = await session(pages), place = [500, 30, 1000, 880]
    const ask = async (used, all, frame = place) => {
        pages.forEach((one, n) => { one.used = used === n; one.told.length = 0 })
        const said = await run(`await place([700, 210], ${JSON.stringify(frame)}, 1, ${all})`)
        return said.concat(await run("await hear()"), await run("await hear()")).filter(line => /"free":true|known|error/.test(line)).map(line => JSON.parse(line.slice(14))).map(one => one.error ? [one.error, one.window] : one.known ?? one.tab)
    }
    // Aside says that all of them show, so that says nothing.
    pages.forEach(({ window }) => Object.assign(window, { screenX: 500, screenY: 30, outerWidth: 1000, outerHeight: 880 }))
    assert.deepEqual(await ask(1, 2), [1])
    assert.deepEqual(await ask(0, 3), [0])
    assert.deepEqual(await ask(null, 3), [false], "a private one, and Aside isn't in use")
    assert.deepEqual(await ask(null, 2), [], "either of the two could be in front")
    pages[1].window.screenX = 0
    assert.deepEqual(await ask(null, 1), [0], "the only one there")
    assert.deepEqual(await ask(null, 2), [false])
    assert.deepEqual(await ask(1, 2), [false], "the one in use is somewhere else")
    assert.deepEqual(await ask(0, 1, [90, 90, 800, 600]), [false], "a private one that has the place to itself")
    // A page Aside keeps to itself is in front of the others in the window, and isn't among them.
    pages[0].behind = true
    assert.deepEqual(await ask(0, 1, [90, 90, 800, 600]), [["unreadable", [90, 90, 800, 600]]])
})

test("Aside: a page that is stuck doesn't hold up the others, and is busy when it's let go there", async () => {
    const stuck = page(STORY, BOXES), one = page(STORY, BOXES), begun = Date.now()
    stuck.hung = true
    const { first, run } = await session([stuck, one])
    assert.deepEqual([first, Date.now() - begun < 6000], [["GRABBIT-WATCHING"], true])
    one.drag("dragover", 200, 100)
    assert.match((await run("await hear()")).concat(await run("await hear()")).join(), /"key":.*"tab":1/)
    for (const [n, { window }] of [stuck, one].entries()) Object.assign(window, { screenX: n * 500, screenY: 30, outerWidth: 1000, outerHeight: 880 })
    assert.deepEqual(await run("await place([200, 210], [0, 30, 1000, 880], 1, 1)"), [""])
    await run("await place([700, 210], [500, 30, 1000, 880], 1, 1)")
    assert.match((await run("await hear()")).concat(await run("await hear()")).join(), /"free":true/)
})

test("Aside: the shortcut doesn't take the page behind a private window", async () => {
    const said = async (front, tabs, { closed, stands = [500, 30, 1000, 880] } = {}) => {
        const printed = [], one = page(STORY, BOXES), [screenX, screenY, outerWidth, outerHeight] = stands; Object.assign(one.window, { screenX, screenY, outerWidth, outerHeight })
        const tab = { url: () => "https://example.com/story", frames: () => [null], evaluate: async (act, about) => plain(await one.window.eval(`(${act})`)(about)) }
        const names = { console: { log: text => printed.push(String(text)) }, setTimeout, Promise, JSON, Date, Math, Object, URL, encodeURIComponent, Error,
            attachActiveBrowserTab: async () => { if (closed) throw new Error("no"); return tab }, listBrowserTabs: tabs && (async () => tabs) }
        await vm.runInContext(`(async () => {${script.replace("/*WINDOW*/null", JSON.stringify(front))}\n})()`, vm.createContext(names)).catch(() => null)
        return printed.map(line => line.split(":")[0]).join()
    }
    const here = [[500, 30, 1000, 880], 1], both = [here[0], 2], used = [{ active: true, focusedWindow: true }], none = [{ active: true, focusedWindow: false }]
    assert.equal(script.split("/*WINDOW*/null").length, 2)
    for (const [front, tabs, how, expected] of [
        [here, used, {}, ""], [both, used, {}, ""],
        [both, none, {}, "GRABBIT-HIDDEN"], [[[90, 90, 800, 600], 1], none, {}, "GRABBIT-HIDDEN"],
        [here, [], { closed: true }, "GRABBIT-UNREADABLE"], [here, [{ active: false, focusedWindow: true }], { closed: true }, "GRABBIT-UNREADABLE"],
        [here, none, {}, ""],  // Some small window of Aside's has the keyboard.
        [here, used, { closed: true }, "GRABBIT-UNREADABLE"], [null, none, {}, ""], [both, null, {}, ""], [both, [{ active: true }], {}, ""],
    ]) assert.equal(await said(front, tabs, how), expected, JSON.stringify([front, tabs, how]))
})

test("let go on a picture in a post, the link says which one, for when only that one is to be saved", () => {
    const { window, drag } = page(`<body id=body><img id=x src="https://files.mastodon.social/a/42fe06f0e16a1403.jpeg"></body>`,
        { body: [0, 0, 1000, 800], x: [0, 0, 600, 600] }, "https://mastodon.social/@Gargron/117836567239385294")
    const mastodon = JSON.parse(readFileSync(root + "sites/mastodon.json", "utf8")), post = "https://mastodon.social/@Gargron/117836567239385294"
    window.document.elementsFromPoint = (x, y) => [window.document.elementFromPoint(x, y)]
    window.pull("a", [mastodon])
    drag("dragover", 200, 200)
    drag("drop", 200, 200)
    assert.equal(window.grabbitGot().link, post + "#grabbit-from=" + encodeURIComponent(post) + "&grabbit-one&grabbit-image="
        + encodeURIComponent("https://files.mastodon.social/a/42fe06f0e16a1403.jpeg"))
})
