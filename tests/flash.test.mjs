// The short outline capture.js draws around what was grabbed.
import { test } from "node:test"
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { JSDOM } from "jsdom"

const root = new URL("..", import.meta.url).pathname
const script = readFileSync(root + "capture.js", "utf8")
const core = script.split("// <core>")[1].split("// </core>")[0]
const resolve = new Function(core + "; return resolve")()
// Step by step: on a Mac that is busy, the page gets as many turns as it would have had on a fast one, and not only the time.
const sleep = async ms => { for (let left = ms / 5; left > 0; left--) await new Promise(done => setTimeout(done, 5)) }

// jsdom has no layout, so boxes are given by hand: [left, top, width, height] per element id.
function page(url, html, boxes, visual = true) {
    const dom = new JSDOM(html, { url, pretendToBeVisual: visual })
    const { document } = dom.window
    for (const element of document.querySelectorAll("*")) {
        const [left, top, width, height] = boxes[element.id] || [0, 0, 0, 0]
        element.getBoundingClientRect = () => ({ left, top, width, height, right: left + width, bottom: top + height })
    }
    return dom
}

const ring = document => document.querySelector("[data-grabbit-flash]")

test("outlines the picture that was grabbed, without touching the page, and goes away", async () => {
    const dom = page("https://example.com/gallery",
        "<body><div id=box><img id=pic src='https://cdn.example.com/photo.jpg'></div></body>",
        { box: [0, 0, 800, 600], pic: [100, 50, 400, 300] })
    const { document } = dom.window
    const before = document.body.innerHTML
    const link = resolve([], dom.window.location, document, document.querySelector("#pic"))
    assert.match(link, /^https:\/\/cdn\.example\.com\/photo\.jpg#grabbit-from=/)
    const shown = ring(document)
    assert.ok(shown, "no outline")
    assert.equal(shown.parentElement, document.documentElement)  // Not in the page's own layout.
    assert.equal(document.body.innerHTML, before)
    assert.equal(shown.style.getPropertyValue("position"), "fixed")
    assert.equal(shown.style.getPropertyValue("pointer-events"), "none")
    assert.equal(shown.style.getPropertyPriority("pointer-events"), "important")
    assert.equal(shown.style.left, "100px")
    assert.equal(shown.style.top, "50px")
    assert.equal(shown.style.width, "400px")
    assert.equal(shown.style.height, "300px")
    await sleep(800)
    assert.equal(ring(document), null, "the outline stayed")
    dom.window.close()
})

test("a post on a known site outlines the card that holds its link", async () => {
    const sites = [JSON.parse(readFileSync(root + "sites/x.json", "utf8"))]
    const dom = page("https://x.com/home",
        `<article id=card data-testid="tweet"><div id=text>words</div>
         <a href="/user/status/111"><time>1h</time></a></article>`,
        { card: [10, 20, 600, 400], text: [20, 30, 500, 40] })
    const { document } = dom.window
    assert.equal(resolve(sites, dom.window.location, document, document.querySelector("#text")),
        "https://x.com/user/status/111")
    assert.equal(ring(document).style.width, "600px")
    await sleep(800)
    dom.window.close()
})

test("only the picture is outlined when the rest of its post isn't saved", async () => {
    const x = JSON.parse(readFileSync(root + "sites/x.json", "utf8"))
    for (const [alone, width] of [[true, "300px"], [undefined, "600px"]]) {
        const dom = page("https://x.com/home",
            `<article id=card data-testid="tweet"><div id=text>words</div><a href="/user/status/111"><time>1h</time></a>
             <a href="/user/status/111/photo/1"><img id=one src="https://pbs.twimg.com/media/AAAAAAAAAAAAAAA?format=jpg&name=small"></a>
             <a href="/user/status/111/photo/2"><img id=two src="https://pbs.twimg.com/media/BBBBBBBBBBBBBBB?format=jpg&name=small"></a></article>`,
            { card: [10, 20, 600, 800], text: [20, 30, 500, 40], one: [20, 100, 290, 300], two: [320, 100, 300, 300] })
        const { document } = dom.window
        const link = resolve([{ ...x, alone }], dom.window.location, document, document.querySelector("#two"), { one: true })
        assert.match(link, /^https:\/\/x\.com\/user\/status\/111#grabbit-from=.*&grabbit-one=2&grabbit-image=.*BBBBBBBBBBBBBBB/)
        assert.equal(ring(document).style.width, width)
        // On the words there is no telling which one. The post is what is shown then.
        resolve([{ ...x, alone }], dom.window.location, document, document.querySelector("#text"), { one: true })
        assert.equal(ring(document).style.width, "600px")
        // And the rabbit brings a ring of its own.
        await sleep(800)
        resolve([{ ...x, alone }], dom.window.location, document, document.querySelector("#two"), { one: true, at: { x: 400, y: 200 } })
        assert.equal(ring(document), null)
        dom.window.close()
    }
})

test("only one outline at a time, clipped to the window", async () => {
    const dom = page("https://example.com/",
        "<body><img id=pic src='https://cdn.example.com/big.jpg'></body>", { pic: [-100, -50, 3000, 300] })
    const { document } = dom.window
    const pointed = document.querySelector("#pic")
    resolve([], dom.window.location, document, pointed)
    resolve([], dom.window.location, document, pointed)
    assert.equal(document.querySelectorAll("[data-grabbit-flash]").length, 1)
    assert.equal(ring(document).style.left, "3px")
    assert.equal(ring(document).style.width, (dom.window.innerWidth - 6) + "px")
    await sleep(800)
    dom.window.close()
})

test("nothing found, nothing drawn; and never an error", () => {
    const dom = page("https://example.com/", "<body><p id=x>text</p></body>", {})
    const { document } = dom.window
    assert.equal(resolve([], dom.window.location, document, document.querySelector("#x")), "")
    assert.equal(ring(document), null)
    // A page that breaks the DOM calls still gets its link.
    const broken = page("https://example.com/", "<body><img id=pic src='https://cdn.example.com/a.jpg'></body>",
        { pic: [0, 0, 300, 300] })
    broken.window.document.documentElement.appendChild = () => { throw new Error("no") }
    assert.match(resolve([], broken.window.location, broken.window.document, broken.window.document.querySelector("#pic")),
        /a\.jpg/)
    broken.window.close()
})

test("the outline leaves page content alone and cleans up if animation fails", async () => {
    const dom = page("https://example.com/",
        "<body><div data-grabbit-flash>page content</div><img id=pic src='https://cdn.example.com/a.jpg'></body>",
        { pic: [0, 0, 300, 300] })
    const { document } = dom.window
    const before = document.body.innerHTML
    dom.window.requestAnimationFrame = () => { throw new Error("animation unavailable") }
    assert.match(resolve([], dom.window.location, document, document.querySelector("#pic")), /a\.jpg/)
    assert.equal(document.body.innerHTML, before)
    await sleep(800)
    assert.equal(document.documentElement.querySelector(":scope > [data-grabbit-flash]"), null)
    dom.window.close()
})
