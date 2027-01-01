// Runs the pointer logic of capture.js on small fake pages, with the real sites/*.json.
import { test } from "node:test"
import assert from "node:assert/strict"
import { readFileSync, readdirSync } from "node:fs"
import { JSDOM } from "jsdom"

const root = new URL("..", import.meta.url).pathname
const script = readFileSync(root + "capture.js", "utf8")
const core = script.split("// <core>")[1].split("// </core>")[0]
// The files a drawing needs are read while the page goes on, see whenRead(). Here there are none.
const inCore = new Function(core + "; return { resolve, whenRead }")
const resolve = (...all) => { const { resolve, whenRead } = inCore(); return whenRead(() => resolve(...all), true) }
const sites = readdirSync(root + "sites").filter(f => f.endsWith(".json"))
    .map(f => JSON.parse(readFileSync(root + "sites/" + f, "utf8")))

function run(url, html, pointedSelector) {
    const dom = new JSDOM(html, { url })
    dom.window.XMLHttpRequest = class { open() { throw new Error("No network in the tests") } }
    const { document, location } = dom.window
    const pointed = pointedSelector ? document.querySelector(pointedSelector) : null
    return resolve(sites, location, document, pointed)
}

test("capture.js has the placeholder Grabbit fills in", () => {
    assert.ok(script.includes("/*SITES*/[]"))
})

test("urls.json agrees with the JavaScript rules", () => {
    const cases = JSON.parse(readFileSync(root + "tests/urls.json", "utf8"))
    for (const c of cases) {
        // Opening the page itself, with nothing under the pointer.
        const got = run(c.url, "<body></body>", null)
        assert.equal(got, c.key === null ? "" : c.canonical, c.url)
    }
})

test("Instagram: the open post wins, a feed picks the post under the pointer", () => {
    const open = `<article><img id=x><a href='/p/AAA111/c/1/'>1 h</a><a href='/p/CCC333/'>c</a></article>
        <h2>More posts from nasa</h2><a href='/nasa/p/BBB222/'><img id=y></a>`
    assert.equal(run("https://www.instagram.com/p/AAA111/", open, "#x"), "https://www.instagram.com/p/AAA111/")
    // Below the open post, the picture under the pointer is another post.
    assert.equal(run("https://www.instagram.com/p/AAA111/", open, "#y"), "https://www.instagram.com/p/BBB222/")
    const feed = "<article><a href='/p/BBB222/'><div id=x></div></a></article>"
    assert.equal(run("https://www.instagram.com/", feed, "#x"), "https://www.instagram.com/p/BBB222/")
    const two = "<article><div id=x></div><a href='/p/AAA111/'>a</a><a href='/p/BBB222/'>b</a></article>"
    assert.equal(run("https://www.instagram.com/", two, "#x"), "")
})

test("X: the timestamp of the tweet under the pointer", () => {
    const html = `<article data-testid="tweet"><div id=x>text</div>
        <a href="/user/status/111"><time>1h</time></a></article>
        <article data-testid="tweet"><div id=y>text</div><a href="/other/status/222"><time>2h</time></a></article>`
    assert.equal(run("https://x.com/home", html, "#x"), "https://x.com/user/status/111")
    assert.equal(run("https://x.com/home", html, "#y"), "https://x.com/other/status/222")
})

test("X shows visitors who aren't logged in another page: no names on the posts, and the time only as a link", () => {
    const post = (id, n) => `<article role="none"><a href="/NASA"><img src="https://pbs.twimg.com/profile_images/1/a_normal.jpg"></a>
        <a href="/NASA/status/${n}">7h</a><div><img id=${id} src="https://pbs.twimg.com/media/${id}?format=jpg&name=large"></div></article>`
    const got = run("https://x.com/NASA", post("x", 111) + post("y", 222), "#y")
    assert.match(got, /^https:\/\/x\.com\/NASA\/status\/222(#|$)/)
})

test("SoundCloud: the album at the top, and each album in a list", () => {
    const set = "https://soundcloud.com/forss/sets/soulhack"
    assert.equal(run(set, "<div class=fullHero__artwork><span id=x></span></div>", "#x"), set)
    const list = n => `<li class="soundList__item"><span id=${n}></span><a class="soundTitle__title" href="/forss/sets/${n}">${n}</a></li>`
    assert.equal(run("https://soundcloud.com/forss", list("x") + list("other"), "#x"), "https://soundcloud.com/forss/sets/x")
})

test("BBC Sounds is a part of the BBC's address, and the rest of it is like any other site", () => {
    const logo = `<ul><li><svg id=x viewBox="0 0 100 100"><path d="M0 0h9v9z"/></svg></li></ul>`, sound = `<li><a href="/sounds/play/p0ptdf2t">Hør</a><i id=x></i></li>`
    for (const host of ["www.bbc.com", "www.bbc.co.uk"]) assert.match(run(`https://${host}/news`, logo, "#x"), /^data:image\/svg/)
    assert.equal(run("https://www.bbc.co.uk/sounds", sound, "#x"), "https://www.bbc.co.uk/sounds/play/p0ptdf2t")
    // Abroad, the BBC sends its listeners on to there.
    assert.equal(run("https://www.bbc.com/audio/play/p0ptdf2t", "<div id=x></div>", "#x"), "https://www.bbc.co.uk/sounds/play/p0ptdf2t")
    assert.equal(run("https://www.bbc.com/audio", sound.replace("sounds", "audio"), "#x"), "https://www.bbc.co.uk/sounds/play/p0ptdf2t")
    assert.equal(run("https://www.bbc.co.uk/news", sound.replace("<i id=x></i>", "").replace("<a", "<a id=x"), "#x"), "https://www.bbc.co.uk/sounds/play/p0ptdf2t")
})

test("Reddit: the open post wins, a card gives its permalink", () => {
    assert.equal(run("https://www.reddit.com/r/a/comments/abc123/t/", "<div id=x></div>", "#x"),
        "https://www.reddit.com/comments/abc123/")
    assert.equal(run("https://www.reddit.com/r/a/comments/abc123/t/", "<a href='/r/b/comments/def456/other/'><img id=x></a>", "#x"),
        "https://www.reddit.com/comments/def456/")
    const feed = "<shreddit-post permalink='/r/a/comments/zzz999/title/'><div id=x></div></shreddit-post>"
    assert.equal(run("https://www.reddit.com/r/a/", feed, "#x"), "https://www.reddit.com/comments/zzz999/")
})

test("YouTube: a video card in a list", () => {
    const html = "<ytd-rich-item-renderer><div id=x></div><a href='/watch?v=dQw4w9WgXcQ&pp=x'>t</a></ytd-rich-item-renderer>"
    assert.equal(run("https://www.youtube.com/", html, "#x"), "https://www.youtube.com/watch?v=dQw4w9WgXcQ")
    assert.equal(run("https://www.youtube.com/watch?v=aaaaaaaaaaa", "<div id=x></div>", "#x"),
        "https://www.youtube.com/watch?v=aaaaaaaaaaa")
})

test("SoundCloud and Apple Podcasts: the sound under the pointer, on its cover and its play button too", () => {
    const track = (name, x) => `<li class=trackItem><a class=sc-button-play href=""><svg id=${x}></svg></a><a class=trackItem__trackTitle href='/forss/${name}'>t</a></li>`
    const album = `<li class=soundList__item><a class="sc-button-play" id=all></a><a class=soundTitle__title href='/forss/sets/ecclesia'>Ecclesia</a><ul>${track("one", "a")}${track("two", "b")}</ul></li>`
    assert.equal(run("https://soundcloud.com/forss", album, "#b"), "https://soundcloud.com/forss/two")
    assert.equal(run("https://soundcloud.com/forss", album, "#all"), "")  // An album is not its first track.
    assert.equal(run("https://soundcloud.com/forss/flickermood", "<a class=sc-button-play id=x></a>", "#x"), "https://soundcloud.com/forss/flickermood")
    const show = "https://podcasts.apple.com/us/podcast/a-show/id12"
    const list = "<li><div class=episode><a href='/us/podcast/an-episode/id12?i=345'><button id=x></button></a></div></li><img id=y>"
    assert.equal(run(show, list, "#x"), "https://podcasts.apple.com/us/podcast/id12?i=345")
    assert.equal(run(show, list, "#y"), "")
})

test("Pinterest and Behance: a link or a card", () => {
    const pin = "<div data-test-id='pin'><div id=x></div><a href='/pin/12345/'>p</a></div>"
    assert.equal(run("https://www.pinterest.com/", pin, "#x"), "https://www.pinterest.com/pin/12345/")
    const work = "<div class='ProjectCover-root'><div id=x></div><a href='/gallery/999/Title'>p</a></div>"
    assert.equal(run("https://www.behance.net/", work, "#x"), "https://www.behance.net/gallery/999")
})

test("Vimeo: a clip in a list", () => {
    const html = "<li><div id=x></div><a href='/76979871'>t</a></li>"
    assert.equal(run("https://vimeo.com/watch", html, "#x"), "https://vimeo.com/76979871")
})

test("Links to other sites are ignored", () => {
    const html = "<shreddit-post permalink='/r/a/comments/zzz999/t/'><a id=x href='https://www.youtube.com/watch?v=dQw4w9WgXcQ'>yt</a></shreddit-post>"
    assert.equal(run("https://www.reddit.com/r/a/", html, "#x"), "https://www.reddit.com/comments/zzz999/")
})

test("Pages Grabbit doesn't know give nothing", () => {
    assert.equal(run("https://example.com/p/ABC123/", "<div id=x></div>", "#x"), "")
    assert.equal(run("https://example.com/a", "<p id=x>Just some text</p>", "#x"), "")
    assert.equal(run("https://example.com/a", "<a id=x href='/about'>About</a>", "#x"), "")
})

// Any other site: the picture or video under the pointer, with the page added for the Referer.
const PAGE = "https://example.com/story/1"
const FROM = "#grabbit-from=" + encodeURIComponent(PAGE)
// A page with a video in pieces that says nothing about where they come from.
const STREAMS = PAGE + FROM + "&grabbit-length=0.00&grabbit-more"

test("Any site: the largest picture in a srcset", () => {
    const html = `<img id=x src="/s.jpg" srcset="/s.jpg 320w, https://cdn.example.net/l.jpg?w=1600,q=80 1600w, /m.jpg 800w">`
    assert.equal(run(PAGE + "#comments", html, "#x"), "https://cdn.example.net/l.jpg?w=1600,q=80" + FROM)
    const dense = `<img id=x src="/a.jpg" srcset="/a@2x.jpg 2x, /a@3x.jpg 3x">`
    assert.equal(run(PAGE, dense, "#x"), "https://example.com/a@3x.jpg" + FROM)
})

test("Any site: a picture in a link named like a file goes along, in case the link is a page", () => {
    const html = `<a href="/o/r/blob/main/hero.gif"><img id=x src="/o/r/raw/main/hero.gif"><span id=y></span></a>`
    const both = "https://example.com/o/r/blob/main/hero.gif" + FROM
        + "&grabbit-image=" + encodeURIComponent("https://example.com/o/r/raw/main/hero.gif")
    assert.equal(run(PAGE, html, "#x"), both)
    assert.equal(run(PAGE, html, "#y"), both)
    assert.equal(run(PAGE, `<a id=x href="/a.jpg">a</a>`, "#x"), "https://example.com/a.jpg" + FROM)
    assert.equal(run(PAGE, `<a href="/a.jpg"><img id=x src="/a.jpg"></a>`, "#x"), "https://example.com/a.jpg" + FROM)
})

test("Any site: an address with http on a secure page, where the browser uses https", () => {
    const html = `<a href="http://example.com/full.jpg"><img id=x src="/small.jpg"></a>
        <div id=y style="background-image: url(http://example.com/hero.jpg)"></div><video id=z src="http://example.com/film.mp4"></video>
        <img id=v src="http://example.com:8080/other.jpg">`
    assert.equal(run(PAGE, html, "#x"), "https://example.com/full.jpg" + FROM + "&grabbit-image=" + encodeURIComponent("https://example.com/small.jpg"))
    assert.equal(run(PAGE, html, "#y"), "https://example.com/hero.jpg" + FROM)
    assert.equal(run(PAGE, html, "#z"), "https://example.com/film.mp4" + FROM)
    const set = host => `<img id=x src="/small.jpg" srcset="/small.jpg 600w, http://${host}/large.jpg 2400w">`
    assert.equal(run(PAGE, set("example.com"), "#x"), "https://example.com/large.jpg" + FROM)
    assert.equal(run(PAGE, set("old.example.net"), "#x"), "https://example.com/small.jpg" + FROM)
    // Another port has no https to go to, and a page without it says nothing about the picture.
    assert.equal(run(PAGE, html, "#v"), "")
    assert.equal(run(PAGE.replace("https", "http"), html, "#y"), "")
})

test("Any site: a <picture> with sources, a lazy picture, and icons", () => {
    const picture = `<picture><source type="image/avif" srcset="/big.avif 2000w, /small.avif 400w">
        <img id=x src="/fallback.jpg"></picture>`
    assert.equal(run(PAGE, picture, "#x"), "https://example.com/big.avif" + FROM)
    const lazy = `<img id=x src="data:image/gif;base64,R0lGODlhAQABAAAAACw=" data-src="/real.webp">`
    assert.equal(run(PAGE, lazy, "#x"), "https://example.com/real.webp" + FROM)
    assert.equal(run(PAGE, `<img id=x src="/icon.png" width="16" height="16">`, "#x"), "")
    assert.equal(run(PAGE, `<img id=x src="blob:https://example.com/1">`, "#x"), "")
})

test("Any site: a background picture on the element or a parent", () => {
    const html = `<div style="background-image: url('/hero.jpg')"><span id=x>Title</span></div>`
    assert.equal(run(PAGE, html, "#x"), "https://example.com/hero.jpg" + FROM)
})

test("Any site: a link to a video or picture file", () => {
    const html = `<a href="https://files.example.org/clip.mp4"><span id=x>Download</span></a>`
    assert.equal(run(PAGE, html, "#x"), "https://files.example.org/clip.mp4" + FROM)
    // The link is often the full size of the picture inside it.
    const full = `<a href="/full.JPG"><img id=x src="/thumb.jpg"></a>`
    assert.equal(run(PAGE, full, "#x"), "https://example.com/full.JPG" + FROM
        + "&grabbit-image=" + encodeURIComponent("https://example.com/thumb.jpg"))
    // A video's still is no replacement for the video.
    assert.equal(run(PAGE, `<a href="/clip.mp4"><img id=x src="/still.jpg"></a>`, "#x"), "https://example.com/clip.mp4" + FROM)
})

test("Any site: a video file, or the page when the video streams", () => {
    assert.equal(run(PAGE, `<video id=x src="/v.webm"></video>`, "#x"), "https://example.com/v.webm" + FROM)
    assert.equal(run(PAGE, `<video id=x><source src="/v.mp4" type="video/mp4"></video>`, "#x"),
        "https://example.com/v.mp4" + FROM)
    assert.equal(run(PAGE, `<video id=x src="blob:https://example.com/1"></video>`, "#x"), STREAMS)
    // The controls of a player are on top of the video.
    const player = `<div class=player><video src="blob:https://example.com/1"></video><button id=x>Play</button></div>`
    assert.equal(run(PAGE, player, "#x"), STREAMS)
})

test("Any site: the other files of a video go along, so the best can be chosen", () => {
    const file = (...names) => names.map(name => "&grabbit-file=" + encodeURIComponent("https://example.com/" + name)).join("")
    const html = `<video id=x data-src="/v-big.mp4"><source src="/v.webm"><source src="/v.mp4"><source data-src="/v.mp4"><source src="/v.m3u8">
        <source src="http://example.com/old.mp4"></video>`
    assert.equal(run(PAGE, html, "#x"), "https://example.com/v.webm" + FROM + file("v-big.mp4", "v.mp4", "old.mp4"))
    // One that only has its address in a data attribute until it is needed.
    assert.equal(run(PAGE, `<video id=x><source data-src="/later.mp4"></video>`, "#x"), "https://example.com/later.mp4" + FROM)
    // Never more than a few.
    const many = `<video id=x src="/0.mp4">${[...Array(12).keys()].map(n => `<source src="/${n}.mp4">`).join("")}</video>`
    assert.equal(run(PAGE, many, "#x").split("&grabbit-file=").length, 7)
})

test("Known sites keep their own rules, and fall back to the picture under the pointer", () => {
    const tweet = `<article data-testid="tweet"><img id=x src="https://pbs.twimg.com/media/a.jpg">
        <a href="/user/status/111"><time>1h</time></a></article>`
    assert.equal(run("https://x.com/home", tweet, "#x"), "https://x.com/user/status/111")
    const banner = `<img id=x src="https://pbs.twimg.com/profile_banners/1/1500x500">`
    assert.equal(run("https://x.com/user", banner, "#x"),
        "https://pbs.twimg.com/profile_banners/1/1500x500#grabbit-from=" + encodeURIComponent("https://x.com/user") + "&grabbit-picture")
    // A streamed video on a known site's non-post page gives nothing, not that page.
    assert.equal(run("https://www.youtube.com/", `<video id=x src="blob:https://www.youtube.com/1"></video>`, "#x"), "")
})

test("Any site: a picture under a layer on top of it, with a fake layout", () => {
    const html = `<div class=card><img id=photo src="/photo.jpg"><div id=shade></div></div>
        <div id=page><img id=small src="/small.jpg"></div>`
    const dom = new JSDOM(html, { url: PAGE })
    const { document, location } = dom.window
    const boxes = { photo: [0, 0, 400, 300], shade: [0, 0, 400, 300], page: [0, 0, 1200, 3000], small: [500, 1400, 200, 200] }
    for (const [id, [left, top, width, height]] of Object.entries(boxes)) {
        document.getElementById(id).getBoundingClientRect = () => ({ left, top, width, height })
    }
    document.elementsFromPoint = (x, y) => Object.entries(boxes)
        .filter(([, [l, t, w, h]]) => x >= l && x <= l + w && y >= t && y <= t + h).map(([id]) => document.getElementById(id))
    assert.equal(resolve(sites, location, document, document.getElementById("shade")), "https://example.com/photo.jpg" + FROM)
    // A big box with a small picture in its middle is not that picture.
    assert.equal(resolve(sites, location, document, document.getElementById("page")), "")
})

// Gives elements a place on a page that jsdom doesn't lay out.
function placed(html, boxes) {
    const dom = new JSDOM(html, { url: PAGE })
    const { document, location } = dom.window
    for (const [id, [left, top, width, height]] of Object.entries(boxes)) {
        document.getElementById(id).getBoundingClientRect = () => ({ left, top, width, height })
    }
    return { dom, at: id => resolve(sites, location, document, document.getElementById(id)) }
}

test("Any site: a background shown until the picture has loaded is not the picture", () => {
    const page = placed(`<a id=card href="/story" style="background-image:url(/placeholder.png)"><div id=title>T</div><img id=photo src="/photo.jpg"></a>
        <div id=hero style="background-image:url(/hero.jpg)"><h1 id=heading>H</h1><img id=logo src="/logo.png"></div>`,
        { card: [0, 0, 400, 300], title: [0, 0, 400, 300], photo: [0, 0, 400, 300],
          hero: [0, 400, 1200, 600], heading: [0, 400, 1200, 500], logo: [0, 400, 100, 100] })
    assert.equal(page.at("title"), "https://example.com/photo.jpg" + FROM)
    // A small picture on top of a background is not in front of all of it.
    assert.equal(page.at("heading"), "https://example.com/hero.jpg" + FROM)
})

test("The rabbit: a picture under a clear layer that is much larger, where it was let go", () => {
    // Snøhetta has buttons over a row of pictures, and daofor.design a wide line of words over a small picture on a large one.
    const html = `<div><img id=wall src="/wall.jpg"><img id=small src="/small.jpg"><img id=logo src="/logo.png"></div><div id=layer></div>`
    const at = (x, y, clear = true) => {
        const { dom } = placed(html, { layer: [0, 0, 1400, 800], wall: [0, 0, 1400, 900], small: [400, 200, 300, 200], logo: [900, 200, 120, 60] })
        const { window } = dom, { document } = window, layer = document.getElementById("layer")
        layer.getBoundingClientRect = () => ({ left: 0, top: 0, right: 1400, bottom: 800, width: 1400, height: 800 })
        if (!clear) layer.style.backgroundColor = "rgb(255, 255, 255)"
        document.elementsFromPoint = (x, y) => ["layer", "logo", "small", "wall"].map(id => document.getElementById(id)).filter(e => {
            const r = e.getBoundingClientRect()
            return r.left <= x && x < r.left + r.width && r.top <= y && y < r.top + r.height
        })
        return resolve(sites, window.location, document, layer, x && { at: { x, y } }).split("#")[0].split("/").pop()
    }
    assert.equal(at(450, 250), "small.jpg")
    assert.equal(at(100, 250), "wall.jpg")
    assert.equal(at(950, 220), "wall.jpg")  // A logo on a large picture isn't what was meant.
    assert.equal(at(450, 250, false), "wall.jpg")  // Nobody can see it there.
    assert.equal(at(), "wall.jpg")  // With the keys, only the browser knows where on the layer the pointer is.
})

test("Any site: an empty picture in front of the real one is not the picture", () => {
    const empty = "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 4 3'></svg>"
    const page = placed(["/dot.gif", "data:image/svg+xml," + encodeURIComponent(empty), "data:image/svg+xml;base64," + btoa(empty), "/faded.jpg"]
        .map((src, i) => `<div id=box${i} style="background-image:url(/real.jpg)"><img id=img${i} src="${src}"><a id=link${i} href="/story"></a></div>`).join("")
        + `<img id=later src="/dot.gif" data-src="/real.jpg">`,
        Object.fromEntries([0, 1, 2, 3].flatMap(i => ["box", "img", "link"].map(name => [name + i, [0, i * 300, 400, 300]])).concat([["later", [0, 1200, 400, 300]]])))
    for (const id of ["img0", "later"]) {
        const dot = page.dom.window.document.getElementById(id)
        Object.defineProperties(dot, { naturalWidth: { value: 1 }, naturalHeight: { value: 1 } })
    }
    page.dom.window.document.getElementById("img3").checkVisibility = () => false
    for (const id of ["link0", "img0", "link1", "img1", "link2", "img2", "link3", "later"]) {
        assert.equal(page.at(id), "https://example.com/real.jpg" + FROM, id)
    }
})

test("Any site: an empty video or player on top is not the page", () => {
    // Framer has one ready on top of a card's picture, and others a player that waits for a button.
    const page = placed(`<div><video id=behind src="/behind.mp4"></video><img id=photo src="/photo.jpg"><video id=empty src=""></video><p id=text></p></div>
        <div><video id=reel src="/reel.mp4"></video><iframe id=player src=""></iframe></div><div><video id=none><source src=""></video></div>`,
        { behind: [0, 0, 1200, 800], photo: [300, 200, 600, 400], empty: [300, 200, 600, 400], text: [300, 380, 600, 40],
          reel: [0, 900, 600, 400], player: [0, 900, 600, 400], none: [0, 1400, 600, 400] })
    const { document } = page.dom.window, order = ["text", "empty", "photo", "behind", "player", "reel"].map(id => document.getElementById(id))
    document.elementsFromPoint = (x, y) => order.filter(e => {
        const r = e.getBoundingClientRect()
        return x >= r.left && x <= r.left + r.width && y >= r.top && y <= r.top + r.height
    })
    for (const id of ["empty", "text"]) assert.equal(page.at(id), "https://example.com/photo.jpg" + FROM, id)
    assert.equal(page.at("player"), "https://example.com/reel.mp4" + FROM)
    // With nothing else there, the page's own stream is what is left.
    assert.equal(page.at("none"), STREAMS)
})

test("Any site: Adobe Portfolio has the original around the picture, for when it is opened", () => {
    const at = "https://cdn.myportfolio.com/d6aa/ae49aec8-d571-40b9-9c0e-a5d9004fcb21"
    const html = (original, shown = at) => `<div class="js-lightbox" data-src="${original}"><img id=x src="${shown}_rw_1200.jpg?h=1"
        data-srcset="${shown}_rw_600.jpg?h=0 600w,${shown}_rw_1920.jpg?h=2 1920w,"></div>`
    assert.equal(run(PAGE, html(at + ".jpg?h=21f1"), "#x"), at + ".jpg?h=21f1" + FROM)
    // Another picture, or a film, is not the one that was pointed at.
    assert.equal(run(PAGE, html("https://cdn.myportfolio.com/d6aa/00000000-d571-40b9-9c0e-a5d9004fcb21.jpg?h=3"), "#x"), at + "_rw_1920.jpg?h=2" + FROM)
    assert.equal(run(PAGE, html("https://example.org/ae49aec8-d571-40b9-9c0e-a5d9004fcb21.jpg"), "#x"), at + "_rw_1920.jpg?h=2" + FROM)
})

test("Any site: a picture that ignores the pointer, under a link", () => {
    const page = placed(`<div><img id=photo src="/photo.jpg"><img id=next src="/next.jpg"><a id=link href="/story/2"></a></div>
        <div><p id=text>Text</p><img id=beside src="/beside.jpg"></div>`,
        { photo: [0, 0, 400, 300], next: [400, 0, 400, 300], link: [0, 0, 400, 350], text: [0, 400, 400, 200], beside: [400, 400, 400, 300] })
    assert.equal(page.at("link"), "https://example.com/photo.jpg" + FROM)
    // Text next to a picture is not that picture.
    assert.equal(page.at("text"), "")
})

test("Any site: a link stretched over its whole card", () => {
    const page = placed(`<div id=card style="position: relative"><img id=photo src="/photo.jpg"><h2><a id=link href="/story/2">Title</a></h2></div>`,
        { card: [0, 0, 600, 750], photo: [0, 0, 600, 600], link: [0, 620, 500, 40] })
    assert.equal(page.at("link"), "")
    const view = page.dom.window, plain = view.getComputedStyle.bind(view)
    view.getComputedStyle = (e, pseudo) => pseudo === "::after" && e.id === "link" ? { position: "absolute", content: '""' }
        : pseudo ? { position: "static", content: "none" } : plain(e)
    assert.equal(page.at("link"), "https://example.com/photo.jpg" + FROM)
})

test("Any site: the picture of a card that is mostly text, through the link over all of it", () => {
    // A product: picture, energy label and price under a link that covers it all.
    const page = placed(`<div id=card style="position: relative"><img id=photo src="/photo.jpg"><img id=label src="/label.png">
            <h2><a id=link href="/product/2">Name</a></h2></div>
        <div id=wide><div><img id=one src="/one.jpg"><img id=two src="/two.jpg"></div><a id=over href="/both"></a></div>
        <div id=bar><img id=logo src="/logo.png"><a id=menu href="/menu">Menu</a></div>`,
        { card: [0, 0, 240, 500], photo: [24, 10, 192, 192], label: [10, 220, 110, 40], link: [0, 220, 235, 42],
          wide: [300, 0, 600, 900], one: [300, 0, 290, 200], two: [610, 0, 290, 200], over: [300, 0, 600, 900],
          bar: [0, 1000, 1200, 80], logo: [0, 1000, 200, 60], menu: [600, 1020, 60, 30] })
    const view = page.dom.window, plain = view.getComputedStyle.bind(view)
    page.dom.window.document.getElementById("bar").style.position = "relative"
    view.getComputedStyle = (e, pseudo) => pseudo === "::after" && e.id === "link" ? { position: "absolute", content: '""', width: "240px", height: "500px" }
        : pseudo === "::after" && e.id === "menu" ? { position: "absolute", content: '""', width: "60px", height: "2px" }
        : pseudo ? { position: "static", content: "none" } : plain(e)
    assert.equal(page.at("link"), "https://example.com/photo.jpg" + FROM)
    // Two as large: can't tell which one the pointer is on. And a line under a word in the menu covers nothing.
    assert.equal(page.at("over"), "")
    assert.equal(page.at("menu"), "")
})

test("Any site: the picture beside a title that is most of the card, through the link over all of it", () => {
    // Le Monde: the words are a link of 236 dots in a card of 291, and its ::after is over all of the card.
    const page = placed(`<div id=card style="position: relative"><h2><a id=link href="/story/2">Title</a></h2><img id=photo src="/photo.jpg"></div>
        <div id=line style="position: relative"><a id=menu href="/menu">Menu</a><img id=logo src="/logo.jpg"></div>`,
        { card: [0, 0, 291, 126], link: [0, 0, 236, 126], photo: [180, 0, 111, 74], line: [0, 200, 291, 126], menu: [0, 200, 236, 126], logo: [180, 200, 111, 74] })
    const view = page.dom.window, plain = view.getComputedStyle.bind(view)
    view.getComputedStyle = (e, pseudo) => pseudo === "::after" && e.id === "link" ? { position: "absolute", content: '""', width: "291px", height: "126px" }
        : pseudo === "::after" && e.id === "menu" ? { position: "absolute", content: '""', width: "236px", height: "80px" }
        : pseudo ? { position: "static", content: "none" } : plain(e)
    assert.equal(page.at("link"), "https://example.com/photo.jpg" + FROM)
    // Over most of the words, and not of the card.
    assert.equal(page.at("menu"), "")
})

test("Any site: the small picture of a card, through the link over all of it, when it has no large one", () => {
    // A column with the face of whoever wrote it, as on The Guardian. An icon is still none, and a large picture goes first.
    const page = placed(`<div id=card><div><h3>Title</h3><img id=face src="/face.jpg"></div><a id=over href="/column/1"></a></div>
        <div id=row><div>Name<img id=icon src="/icon.png"></div><a id=line href="/row"></a></div>
        <div id=both><div><div>Name<img id=who src="/who.jpg"></div><a id=all href="/story/4"></a></div><img id=photo src="/photo.jpg"></div>`,
        { card: [0, 0, 300, 118], face: [192, 10, 98, 98], over: [0, 0, 300, 118], row: [0, 200, 300, 60], icon: [10, 210, 40, 40], line: [0, 200, 300, 60],
          both: [0, 300, 300, 400], who: [10, 610, 64, 64], all: [0, 300, 300, 400], photo: [0, 300, 300, 200] })
    assert.equal(page.at("over"), "https://example.com/face.jpg" + FROM)
    assert.equal(page.at("line"), "")
    assert.equal(page.at("all"), "https://example.com/photo.jpg" + FROM)
})

test("Any site: a card with a large drawing and a small picture gives nothing, and not the face", () => {
    // The chart is what the card is about, and can't be reached through the link. A logo in a line of text is no such thing.
    const page = placed(`<div id=card><div><svg id=chart><path d="M0 0h9"/></svg>Name<img id=face src="/face.jpg"></div><a id=over href="/story/1"></a></div>
        <div id=map><div><canvas id=drawn></canvas>Name<img id=who src="/who.jpg"></div><a id=all href="/story/2"></a></div>
        <div id=teaser><div><svg id=logo><path d="M0 0h9"/></svg>Title<img id=small src="/small.jpg"></div><a id=link href="/story/3"></a></div>`,
        { card: [0, 0, 300, 300], chart: [0, 0, 300, 200], face: [10, 210, 64, 64], over: [0, 0, 300, 300],
          map: [0, 310, 300, 300], drawn: [0, 310, 300, 200], who: [10, 520, 64, 64], all: [0, 310, 300, 300],
          teaser: [0, 620, 300, 100], logo: [10, 630, 120, 20], small: [200, 630, 80, 80], link: [0, 620, 300, 100] })
    assert.equal(page.at("over"), "")
    assert.equal(page.at("all"), "")
    assert.equal(page.at("link"), "https://example.com/small.jpg" + FROM)
})

test("Any site: a button stretched over a card is like a link that is", () => {
    // Designboom has one without a size of its own over a playlist that waits, and its cover is what one points at.
    const page = placed(`<div id=card style="position: relative"><img id=cover src="/cover.jpg"><p>Songs</p><button id=go aria-label="Play"></button></div>
        <div id=shop style="position: relative"><img id=shoe src="/shoe.jpg"><p>Shoe</p><button id=heart aria-label="Save"></button></div>`,
        { card: [0, 0, 685, 436], cover: [24, 24, 143, 143], go: [0, 436, 0, 0], shop: [0, 500, 685, 436], shoe: [24, 524, 143, 143], heart: [600, 510, 40, 40] })
    const view = page.dom.window, plain = view.getComputedStyle.bind(view)
    view.getComputedStyle = (e, pseudo) => pseudo === "::after" && e.id === "go" ? { position: "absolute", content: '""', width: "685px", height: "436px" }
        : pseudo === "::after" && e.id === "heart" ? { position: "absolute", content: '""', width: "20px", height: "20px" }
        : pseudo ? { position: "static", content: "none" } : plain(e)
    assert.equal(page.at("go"), "https://example.com/cover.jpg" + FROM)
    assert.equal(page.at("heart"), "")
})

test("Any site: a background below a layer that is much taller than what shows of it", () => {
    // Brand New has lines across some of its cards, 8000 pixels tall and cut off by the card.
    const page = placed(`<div id=card style="overflow-x: hidden; position: relative"><div id=lead style="background: url(/lead.jpg) center / cover"></div><div id=lines style="position: absolute"><div id=line></div></div></div>`,
        { card: [0, 0, 323, 182], lead: [0, 0, 323, 182], lines: [0, 0, 323, 8016], line: [108, 0, 109, 8016] })
    const { document } = page.dom.window
    document.elementsFromPoint = () => ["line", "lines", "lead", "card"].map(id => document.getElementById(id))
    assert.equal(page.at("line"), "https://example.com/lead.jpg" + FROM)
})

test("Any site: a logo that doesn't react to the pointer, on a card with only that", () => {
    const page = placed(`<div id=card><img id=dark style="display: none" src="/dark.svg"><img id=logo style="pointer-events: none" src="/logo.svg"><p id=name>Name</p><button id=copy><svg id=icon style="pointer-events: none"><path d="M0 0h9"></path></svg></button></div>
        <div id=choose>Norsk<img id=chevron style="pointer-events: none" src="/chevron.svg"></div>
        <div id=two><img id=a style="pointer-events: none" src="/a.svg"><img id=b style="pointer-events: none" src="/b.svg"></div>
        <div id=wide><img id=far style="pointer-events: none" src="/far.svg"></div>`,
        { card: [0, 0, 192, 203], logo: [80, 20, 27, 40], name: [50, 80, 90, 20], copy: [60, 150, 48, 48], icon: [62, 152, 44, 44],
            choose: [0, 300, 200, 40], chevron: [170, 308, 24, 24], two: [0, 400, 192, 203], a: [10, 420, 40, 40], b: [100, 420, 40, 40], wide: [0, 700, 1200, 300], far: [20, 720, 60, 60] })
    assert.equal(page.at("card"), "https://example.com/logo.svg" + FROM)
    for (const id of ["name", "choose", "two", "wide"]) assert.equal(page.at(id), "", id)
})

test("Any site: a card where the picture is a background, through the link over all of it", () => {
    const page = placed(`<div id=card style="position: relative"><div id=photo style="background: url(/photo.jpg) center / cover"></div><h2><a id=link href="/story/2">Title</a></h2></div>
        <div id=wide style="position: relative"><div id=large style="background: url(/large.jpg) center / cover"></div><a id=more href="/more">More</a></div>`,
        { card: [0, 0, 400, 500], photo: [0, 0, 400, 300], link: [20, 340, 200, 30], wide: [0, 600, 1200, 500], large: [0, 600, 700, 500], more: [900, 800, 60, 30] })
    const view = page.dom.window, { document } = view, plain = view.getComputedStyle.bind(view)
    document.elementsFromPoint = (x, y) => [...document.querySelectorAll("div")].reverse().filter(e => { const r = e.getBoundingClientRect(); return r.left <= x && x < r.left + r.width && r.top <= y && y < r.top + r.height })
    view.getComputedStyle = (e, pseudo) => pseudo === "::after" && e.id === "link" ? { position: "absolute", content: '""', width: "400px", height: "500px" }
        : pseudo === "::after" && e.id === "more" ? { position: "absolute", content: '""', width: "60px", height: "2px" }
        : pseudo ? { position: "static", content: "none" } : plain(e)
    assert.equal(page.at("link"), "https://example.com/photo.jpg" + FROM)
    // A line under a link next to a picture covers nothing.
    assert.equal(page.at("more"), "")
})

test("Any site: a card with its title on a background that is the smaller half of it, through the link over all of it", () => {
    const page = placed(`<div id=card style="position: relative"><div id=photo style="background: url(/photo.jpg) center / cover"><div><div><div><h2 id=title><a id=link href="/story/3">Title</a></h2></div></div></div></div><p>Words</p></div>`,
        { card: [0, 0, 400, 500], photo: [0, 0, 400, 200], title: [20, 150, 360, 30], link: [20, 150, 200, 30] })
    const view = page.dom.window, { document } = view, plain = view.getComputedStyle.bind(view)
    document.elementsFromPoint = (x, y) => [...document.querySelectorAll("div")].reverse().filter(e => { const r = e.getBoundingClientRect(); return r.left <= x && x < r.left + r.width && r.top <= y && y < r.top + r.height })
    view.getComputedStyle = (e, pseudo) => pseudo === "::after" && e.id === "link" ? { position: "absolute", content: '""', width: "400px", height: "500px" }
        : pseudo ? { position: "static", content: "none" } : plain(e)
    assert.equal(page.at("link"), "https://example.com/photo.jpg" + FROM)
})

test("Any site: a link stretched over its card with an empty element, and not an ::after", () => {
    // A story with its picture beside the words, as on ABC in Australia and with Tailwind.
    const page = placed(`<div id=card style="position: relative"><img id=photo src="/photo.jpg"><h3><a id=link href="/story/1"><span id=layer style="position: absolute"></span>Title</a></h3></div>
        <div id=pair style="position: relative"><img id=one src="/one.jpg"><img id=two src="/two.jpg"><a id=both href="/story/2"><span id=over style="position: absolute"></span>Two</a></div>
        <div id=line><img id=logo src="/logo.png"><a id=menu href="/menu"><span id=dot></span>Menu</a></div>`,
        { card: [0, 0, 960, 330], photo: [16, 16, 368, 246], link: [400, 20, 500, 60], layer: [0, 0, 960, 330],
          pair: [0, 400, 960, 330], one: [0, 400, 300, 200], two: [600, 400, 300, 200], both: [320, 420, 200, 30], over: [0, 400, 960, 330],
          line: [0, 800, 960, 120], logo: [0, 800, 200, 100], menu: [600, 840, 60, 30], dot: [600, 840, 10, 10] })
    assert.equal(page.at("layer"), "https://example.com/photo.jpg" + FROM)
    // Words are still only words. So is a small sign next to them, and of two pictures nobody knows which one is meant.
    for (const id of ["link", "over", "dot"]) assert.equal(page.at(id), "", id)
})

test("Any site: a background picture under a layer next to it, or further out", () => {
    const deep = html => "<div>".repeat(6) + html + "</div>".repeat(6)
    const page = placed(`<div><div id=visual style="background: url(/visual.jpg) center / cover no-repeat"></div><div id=text>Title</div></div>
        <section id=hero style="background: url(/hero.jpg) center / cover">${deep("<p id=deep>Text</p>")}</section>
        <section id=paper style="background-image: url(/pattern.png)">${deep("<p id=onpaper>Text</p>")}</section>
        <section id=long style="background: url(/long.jpg) center / cover">${deep("<p id=onlong>Text</p>")}</section>
        <section id=wall style="background: url(/wall.jpg) center / cover; position: fixed">${deep("<p id=onwall>Text</p>")}</section>`,
        { visual: [0, 0, 1200, 600], text: [100, 100, 900, 400], hero: [0, 600, 1200, 600], deep: [100, 700, 300, 40],
          paper: [0, 1200, 1200, 600], onpaper: [100, 1300, 300, 40], long: [0, 1800, 1200, 4000], onlong: [100, 1900, 300, 40],
          wall: [0, 0, 1200, 700], onwall: [100, 100, 300, 40] })
    const { document } = page.dom.window, visual = document.getElementById("visual"), text = document.getElementById("text")
    document.elementsFromPoint = (x, y) => x === 550 && y === 300 ? [text, visual] : []
    assert.equal(page.at("text"), "https://example.com/visual.jpg" + FROM)
    assert.equal(page.at("deep"), "https://example.com/hero.jpg" + FROM)
    visual.checkVisibility = () => false  // Another slide of a carousel.
    assert.equal(page.at("text"), "")
    // Never a pattern, the background of a long page or one that stays put behind everything.
    for (const id of ["onpaper", "onlong", "onwall"]) assert.equal(page.at(id), "", id)
})

test("Any site: a name on top of a large background isn't the picture of the card", () => {
    // Both have an empty link over all of it. The other has its picture in front of a pattern.
    const page = placed(`<div><div id=banner style="background: url(/drone.jpg) center / cover no-repeat"></div><img id=name src="/name.svg"><a id=drone href="/drone"></a></div>
            <div><div id=mark style="background: url(/mark.png) no-repeat"></div><img id=photo src="/camera.jpg"><a id=camera href="/camera"></a></div>`,
        { banner: [0, 0, 1200, 600], name: [400, 50, 400, 100], drone: [0, 0, 1200, 600],
          mark: [0, 700, 600, 500], photo: [0, 700, 600, 400], camera: [0, 700, 600, 500] })
    const { document } = page.dom.window, id = name => document.getElementById(name)
    document.elementsFromPoint = (x, y) => y < 600 ? [id("drone"), id("banner")] : [id("camera"), id("mark")]
    assert.equal(page.at("drone"), "https://example.com/drone.jpg" + FROM)
    assert.equal(page.at("camera"), "https://example.com/camera.jpg" + FROM)
})

// As placed(), and the browser tells what lies in a place. styles: what the style sheet says about "id" or "id::before".
function layered(html, boxes, styles = {}, at) {
    const page = placed(html, boxes), { document } = page.dom.window, view = page.dom.window, plain = view.getComputedStyle.bind(view)
    const holds = (e, x, y) => { const r = e.getBoundingClientRect(); return r.width && r.left <= x && x < r.left + r.width && r.top <= y && y < r.top + r.height }
    for (const e of document.querySelectorAll("*")) {
        const { left, top, width, height } = e.getBoundingClientRect()
        e.getBoundingClientRect = () => ({ left, top, width, height, right: left + width, bottom: top + height })
    }
    document.elementsFromPoint = (x, y) => [...document.querySelectorAll("*")].reverse().filter(e => holds(e, x, y) && plain(e).pointerEvents !== "none")
    view.getComputedStyle = (e, pseudo) => pseudo ? { content: "none", position: "static", backgroundImage: "none", ...styles[e.id + pseudo] } : plain(e)
    const on = (id, place) => resolve(sites, page.dom.window.location, document, document.getElementById(id), place && { at: place })
    return { document, dom: page.dom, at: (id, place = at) => on(id, place).split("#")[0] }
}

test("Any site: a picture or video that doesn't show isn't taken, also when it is on top", () => {
    const all = [0, 0, 400, 300], page = layered(`<div id=box><img id=now src="/now.jpg"><img id=next src="/next.jpg"></div>
        <div><img id=still src="/still.jpg"><video id=preview src="/preview.mp4"></video></div><div style="opacity: 0.001"><img id=only src="/only.jpg"></div>`,
        { now: all, next: all, still: [0, 300, 400, 300], preview: [0, 300, 400, 300], only: [0, 600, 400, 300] })
    for (const id of ["next", "preview"]) page.document.getElementById(id).checkVisibility = () => false
    assert.equal(page.at("next"), "https://example.com/now.jpg")
    assert.equal(page.at("preview"), "https://example.com/still.jpg")
    // There is nothing else there. Some paint it themselves, and keep the real one out of sight.
    page.document.getElementById("only").checkVisibility = () => true
    assert.equal(page.at("only"), "https://example.com/only.jpg")
})

test("Any site: a picture on the empty box before or after what is in an element", () => {
    const cover = { content: '""', position: "absolute", width: "400px", height: "300px", backgroundRepeat: "repeat", backgroundSize: "cover" }
    const page = layered("<div id=a></div><div id=b></div><div id=c></div><div id=d></div>", { a: [0, 0, 400, 300], b: [0, 300, 400, 300], c: [0, 600, 400, 300], d: [0, 900, 400, 300] },
        { "a::before": { ...cover, backgroundImage: 'url("/a.jpg")' }, "b::after": { ...cover, backgroundImage: 'url("/icon.png")', width: "24px", height: "24px" },
          "c::before": { ...cover, backgroundImage: 'url("/noise.png")', backgroundSize: "auto" }, "d::after": { ...cover, backgroundImage: 'url("/hover.jpg")', opacity: "0" } })
    assert.deepEqual(["a", "b", "c", "d"].map(id => page.at(id)), ["https://example.com/a.jpg", "", "", ""])
})

// As layered(), with what the style sheet says about content too. jsdom doesn't know that.
function styled(html, boxes, content, styles = {}) {
    const page = layered(html, boxes, styles), view = page.document.defaultView, plain = view.getComputedStyle
    view.getComputedStyle = (e, pseudo) => pseudo || !content[e.id] ? plain(e, pseudo) : new Proxy(plain(e), { get: (style, name) => name === "content" ? content[e.id] : style[name] })
    return { ...page, all: () => resolve(sites, view.location, page.document, null, true).links.map(link => link.split("#")[0]) }
}
const block = { opacity: "1", display: "block", visibility: "visible", width: "400px", height: "300px" }

test("Any site: a picture that the style sheet draws in place of an element", () => {
    const box = n => [0, n * 300, 400, 300]
    const page = styled(`<div id=a></div><img id=b src="/other.jpg"><div id=c></div><div id=d></div><div id=e></div><div id=icon></div><div id=hidden></div>`,
        { a: box(0), b: box(1), c: box(2), d: box(3), e: box(4), icon: [0, 1500, 32, 32], hidden: [0, 0, 0, 0] },
        { a: 'url("https://example.com/a.jpg")', b: 'url("https://example.com/b.jpg") / "A boat, seen \\"from\\" above (1)"', c: 'image-set(url("https://example.com/c.jpg") 1x, url("https://example.com/c2.jpg") 2x)',
          d: 'url("https://example.com/d.jpg") " Read more"', e: '"Only words"', icon: 'url("https://example.com/icon.png")', hidden: 'url("https://example.com/arrow.svg")' })
    assert.deepEqual(["a", "b", "c", "d", "e", "icon"].map(id => page.at(id)), ["https://example.com/a.jpg", "https://example.com/b.jpg", "https://example.com/c2.jpg", "", "", ""])
    assert.deepEqual(page.all(), ["https://example.com/a.jpg", "https://example.com/b.jpg", "https://example.com/c2.jpg"])
})

test("Any site: a picture that the style sheet draws in the box before or after what is in an element", () => {
    const box = n => [0, n * 300, 400, 300], of = name => `url("https://example.com/${name}.jpg")`, line = { ...block, display: "inline", width: "auto", height: "auto" }
    const page = styled(`<div id=a></div><div id=b></div><div id=c></div><div id=d></div><div id=e></div><div id=f>Words</div><div id=row></div>`,
        { a: box(0), b: box(1), c: box(2), d: box(3), e: box(4), f: box(5), row: [0, 1800, 400, 30] },
        {}, { "a::before": { ...block, content: of("a") }, "b::after": { ...block, content: of("icon"), width: "24px", height: "24px" }, "c::before": { ...block, content: of("hover"), opacity: "0" },
              "d::after": { ...line, content: of("gone"), display: "none" }, "e::before": { ...line, content: of("unknown") }, "f::before": { ...line, content: of("sign") }, "row::before": { ...line, content: of("arrow") } })
    assert.deepEqual(["a", "b", "c", "d", "e", "f", "row"].map(id => page.at(id)), ["https://example.com/a.jpg", "", "", "", "", "", ""])
    assert.deepEqual(page.all(), ["https://example.com/a.jpg"])
})

test("Any site: the largest version of a picture wins over a smaller one that the style sheet shows in its place", () => {
    const box = [0, 0, 400, 300], at = (img, drawn) => styled(img, { a: box }, { a: `url("https://example.com/${drawn}")` }).at("a")
    assert.equal(at(`<img id=a src="/boat.jpg?w=1280" srcset="/boat.jpg?w=3840 3840w">`, "boat.jpg?w=480"), "https://example.com/boat.jpg?w=3840")
    assert.equal(at(`<img id=a data-src="/real.jpg">`, "spinner.gif"), "https://example.com/real.jpg")
    assert.equal(at(`<img id=a>`, "only.jpg"), "https://example.com/only.jpg")
})

// A page can close what is inside a component to all scripts. The browser opens it for extensions, each in its own way.
test("Any site: a picture in a web component that is closed", () => {
    const { page, root } = closed(), at = () => page.at("card"), all = () => page.all()
    assert.equal(at(), "")  // Aside, and the page's own world.
    assert.deepEqual(all(), [])
    globalThis.chrome = { dom: { openOrClosedShadowRoot: e => { if (e.id !== "card") throw new TypeError(); return root } } }
    try {
        assert.equal(at(), "https://example.com/inside.jpg")
        assert.deepEqual(all(), ["https://example.com/inside.jpg"])
    } finally { delete globalThis.chrome }
    page.document.getElementById("card").openOrClosedShadowRoot = root  // Firefox
    assert.equal(at(), "https://example.com/inside.jpg")
    assert.deepEqual(all(), ["https://example.com/inside.jpg"])
})

function closed() {
    const box = [0, 0, 400, 300], page = styled(`<x-card id=card></x-card><x-other id=other></x-other>`, { card: box, other: [0, 400, 400, 300] }, {})
    const root = page.document.getElementById("card").attachShadow({ mode: "closed" })
    root.innerHTML = `<img src="https://example.com/inside.jpg">`
    const img = root.querySelector("img"), find = root.querySelectorAll.bind(root)
    img.getBoundingClientRect = () => ({ left: 0, top: 0, width: 400, height: 300, right: 400, bottom: 300 })
    root.querySelectorAll = what => what.startsWith(":hover") ? [img] : find(what)
    return { page, root }
}

test("Any site: under a layer it's the picture where the pointer is", () => {
    const page = layered(`<div id=box><img id=before src="/before.jpg"><img id=after src="/after.jpg"><div id=layer></div></div>`,
        { before: [0, 0, 300, 400], after: [300, 0, 300, 400], layer: [0, 0, 600, 400] })
    assert.equal(page.at("layer", { x: 100, y: 200 }), "https://example.com/before.jpg")
    assert.equal(page.at("layer", { x: 500, y: 200 }), "https://example.com/after.jpg")
})

test("Any site: what is behind a box with a question isn't taken", () => {
    const page = layered(`<img id=photo src="/photo.jpg"><div id=ask style="position: fixed; background-color: rgb(255, 255, 255)"><p id=text>Cookies?</p></div>`,
        { photo: [0, 0, 400, 300], ask: [50, 50, 300, 300], text: [60, 60, 280, 200] })
    assert.equal(page.at("text"), "")
    assert.equal(page.at("photo"), "https://example.com/photo.jpg")
    page.document.getElementById("ask").style.backgroundColor = "transparent"
    assert.equal(page.at("text"), "https://example.com/photo.jpg")
})

test("Any site: a drawing that gives a picture its shape is the picture", () => {
    const all = [0, 0, 400, 300], page = layered(`<div><svg id=x viewBox="0 0 400 300"><image id=i href="/photo.jpg"/></svg><a id=link href="/story"></a></div>`, { x: all, i: all, link: all })
    Object.defineProperty(page.document.getElementById("i"), "href", { value: { baseVal: "/photo.jpg" } })
    for (const id of ["i", "x", "link"]) assert.equal(page.at(id), "https://example.com/photo.jpg", id)
})

test("Any site: a background with one picture for each kind of screen", () => {
    const dom = new JSDOM(`<div id=x></div>`, { url: PAGE })
    const { document, location } = dom.window, plain = dom.window.getComputedStyle.bind(dom.window)
    dom.window.getComputedStyle = (e, pseudo) => e.id !== "x" ? plain(e, pseudo)
        : { backgroundImage: 'image-set(url("https://example.com/a.jpg") 1dppx, url("https://example.com/a@3x.jpg") 3dppx, url("https://example.com/a@2x.jpg") 2dppx)' }
    assert.equal(resolve(sites, location, document, document.getElementById("x")), "https://example.com/a@3x.jpg" + FROM)
})

test("Any site: a <source> for phones is left alone", () => {
    const dom = new JSDOM(`<picture><source media="(max-width: 700px)" srcset="/phone.jpg, /phone@2x.jpg 2x">
        <source media="(min-width: 701px)" srcset="/desk.webp, /desk@2x.webp 2x"><source srcset="/other@3x.jpg 3x"><img id=x src="/desk.jpg"></picture>`, { url: PAGE })
    dom.window.matchMedia = media => ({ matches: media.includes("min-width") })
    const { document, location } = dom.window
    assert.equal(resolve(sites, location, document, document.getElementById("x")), "https://example.com/desk@2x.webp" + FROM)
})

test("Any site: a video that hasn't loaded, and a preview that links to its own page", () => {
    // Used to give https://example.com/undefined.
    assert.equal(run(PAGE, `<div><video id=x></video></div>`, "#x"), STREAMS)
    assert.equal(run(PAGE, `<a href="/watch/7"><video id=x src="blob:https://example.com/1"></video></a>`, "#x"), "https://example.com/watch/7")
})

test("Any site: a video that waits for someone to press play", () => {
    const at = "https://film.example/work", from = "#grabbit-from=" + encodeURIComponent(at)
    const youtube = "https://www.youtube.com/watch?v=dQw4w9WgXcQ" + from, vimeo = "https://vimeo.com/123456789" + from
    const cases = [
        // YouTube's own still, wherever it is.
        ["<img id=x src='https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg'>", youtube],
        ["<div id=x style='background-image: url(https://i3.ytimg.com/vi_webp/dQw4w9WgXcQ/sddefault.webp)'></div>", youtube],
        ["<lite-youtube videoid='dQw4w9WgXcQ'><button id=x></button></lite-youtube>", youtube],
        ["<lite-vimeo videoid='123456789' id=x></lite-vimeo>", vimeo],
        ["<div data-plyr-provider='vimeo' data-plyr-embed-id='123456789'><div id=x></div></div>", vimeo],
        // A still of the site's own in a link to the video, or in a box that names it.
        ["<a href='https://vimeo.com/123456789'><img id=x src='/still.jpg'></a>", vimeo],
        ["<a href='https://youtu.be/dQw4w9WgXcQ?t=9'><img id=x src='/still.jpg'></a>", youtube],
        [`<div data-settings='{"video_type":"youtube","youtube_url":"https:\\/\\/www.youtube.com\\/watch?v=dQw4w9WgXcQ"}'><div><img id=x src='/still.jpg'></div></div>`, youtube],
        ["<div data-html='&lt;iframe src=&quot;//player.vimeo.com/video/123456789?app_id=1&amp;amp;x=2&quot;&gt;'><img id=x src='/still.jpg'></div>", vimeo],
        ["<div class='wistia_embed wistia_async_t4iedqjz0j popover=true'><div><img id=x src='/still.jpg'></div></div>", "https://fast.wistia.net/embed/iframe/t4iedqjz0j" + from],
        ["<div class='wistia_async_foo'><img id=x src='/still.jpg'></div>", "https://film.example/still.jpg" + from],
        // Several, or none: the picture under the pointer.
        ["<div data-list='https://vimeo.com/123456789 https://vimeo.com/987654321'><img id=x src='/still.jpg'></div>", "https://film.example/still.jpg" + from],
        ["<a href='https://vimeo.com/someone'><img id=x src='/still.jpg'></a>", "https://film.example/still.jpg" + from],
        ["<a href='https://www.instagram.com/p/ABC123/'><img id=x src='/still.jpg'></a>", "https://film.example/still.jpg" + from],
    ]
    for (const [html, found] of cases) assert.equal(run(at, html, "#x"), found, html)
    // A player that is a web component: what is under the pointer is inside it.
    const { window } = new JSDOM("<wistia-player media-id=t4iedqjz0j></wistia-player>", { url: at })
    const host = window.document.querySelector("wistia-player")
    host.attachShadow({ mode: "open" }).innerHTML = "<div><div><div><div><div><div><button></button></div></div></div></div></div></div>"
    const inside = resolve(sites, window.location, window.document, host.shadowRoot.querySelector("button"))
    assert.equal(inside, "https://fast.wistia.net/embed/iframe/t4iedqjz0j" + from)
    // A picture search is for pictures, also when it finds a still.
    const tile = `<div data-docid=a><a href="/imgres?imgurl=https%3A%2F%2Fi.ytimg.com%2Fvi%2FdQw4w9WgXcQ%2Fmaxresdefault.jpg"><img id=x src="data:,"></a></div>`
    assert.match(run("https://www.google.com/search?udm=2", tile, "#x"), /^https:\/\/i\.ytimg\.com\/vi\/dQw4w9WgXcQ\/maxresdefault\.jpg#/)
})

test("Any site: the page's own video, before anyone has pressed play", () => {
    const about = (...videos) => `<script type="application/ld+json">${JSON.stringify({ "@graph": videos.map(v => ({ "@type": "VideoObject", ...v })) })}</script>`
    const still = "https://example.com/stills/opening-shot.jpg", image = "&grabbit-image=" + encodeURIComponent(still)
    const player = `<div class="player"><img id=x src="${still}?w=900"></div>`, picture = still + "?w=900" + FROM
    const shown = "&grabbit-image=" + encodeURIComponent(still + "?w=900")
    // The page names the file.
    assert.equal(run(PAGE, about({ contentUrl: "/films/one.mp4?a=1" }) + player, "#x"), "https://example.com/films/one.mp4?a=1" + FROM + shown)
    // It only says that there is a video. Its length helps to tell which one it is.
    const page = PAGE + FROM + "&grabbit-length=3725.50"
    assert.equal(run(PAGE, about({ duration: "PT1H2M5.5S", contentUrl: "/watch/1" }) + player, "#x"), page + shown)
    const list = "https://cdn.example.com/a/master.m3u8"
    assert.equal(run(PAGE, about({ duration: "PT1H2M5.5S", contentUrl: list }) + player, "#x"), page + "&grabbit-stream=" + encodeURIComponent(list) + shown)
    // The video is a post on a site of its own.
    assert.equal(run(PAGE, about({ embedUrl: "https://player.vimeo.com/video/123456789" }) + player, "#x"), "https://vimeo.com/123456789" + FROM)
    // Several: the one whose still is under the pointer, or none.
    const two = about({ contentUrl: "/films/one.mp4", thumbnailUrl: ["/other-film.jpg"] }, { contentUrl: "/films/two.mp4", thumbnailUrl: { url: still } })
    assert.equal(run(PAGE, two + `<img id=x src="${still}">`, "#x"), "https://example.com/films/two.mp4" + FROM + image)
    assert.equal(run(PAGE, two + `<div class=player><img id=x src="/stills/third-film.jpg"></div>`, "#x"), "https://example.com/stills/third-film.jpg" + FROM)
    // Only a picture: another place in the page, in a link to something else, or a page that names no video.
    const one = about({ contentUrl: "/films/one.mp4", thumbnailUrl: "/stills/first-frame.jpg" })
    assert.equal(run(PAGE, one + `<article><img id=x src="${still}?w=900"></article>`, "#x"), picture)
    assert.equal(run(PAGE, one + `<a href="/story/2">${player}</a>`, "#x"), picture)
    assert.equal(run(PAGE, `<script type="application/ld+json">{"@type": "Article", "image": "${still}"}</script>` + player, "#x"), picture)
    // A player fits on the screen. An article with the word in its name doesn't, and a face next to a video is small.
    const tall = placed(one + `<div class="video-article" id=box><img id=x src="${still}?w=900"></div>`, { box: [0, 0, 900, 4000], x: [0, 900, 900, 500] })
    assert.equal(tall.at("x"), picture)
    const face = placed(one + `<div class="video-info" id=box><img id=x src="${still}?w=900"></div>`, { box: [0, 0, 900, 120], x: [0, 0, 90, 90] })
    assert.equal(face.at("x"), picture)
    // The photo of an article, which some also name as the still of a video in the text. That has a player of its own, further
    // down. One in the same place, or that has no size until someone presses play, is what is behind the still.
    for (const [video, film, found] of [
        [{ embedUrl: "https://www.youtube.com/embed/dQw4w9WgXcQ" }, `<iframe id=film src="https://www.youtube.com/embed/dQw4w9WgXcQ?feature=oembed">`, "https://www.youtube.com/watch?v=dQw4w9WgXcQ" + FROM],
        [{ embedUrl: "https://play.example/embed/12" }, `<iframe id=film data-src="//play.example/embed/12?autoplay=0">`, PAGE + FROM + "&grabbit-length=0.00" + shown],
        [{ contentUrl: "/films/one.mp4" }, `<video id=film><source src="/films/one.mp4">`, "https://example.com/films/one.mp4" + FROM + shown],
    ]) {
        const html = about({ ...video, thumbnailUrl: still }) + `<img id=x src="${still}?w=900">` + film, x = [0, 0, 900, 500]
        assert.equal(placed(html, { x, film: [0, 1200, 900, 500] }).at("x"), picture, film)
        for (const box of [[10, 10, 880, 480], [0, 1200, 0, 0]]) assert.equal(placed(html, { x, film: box }).at("x"), found, film)
        // Nor does one that waits in a box over the page until someone presses play, or that has gone down in the corner.
        const over = about({ ...video, thumbnailUrl: still }) + `<img id=x src="${still}?w=900"><div style="position: fixed"><div>${film}</div></div>`
        assert.equal(placed(over, { x, film: [900, 500, 400, 225] }).at("x"), found, film)
    }
    // A video that plays is the one that was pointed at, whatever the page says.
    assert.equal(run(PAGE, one + `<div class=player><video id=x src="/playing.mp4"></video></div>`, "#x"), "https://example.com/playing.mp4" + FROM)
})

test("Any site: a picture that only the browser has goes along itself", () => {
    const at = "https://chat.example/room", from = "#grabbit-from=" + encodeURIComponent(at)
    const JPEG = "data:image/jpeg;base64,/9j/4AAQ"
    const look = (html, { size = 640, file = "\u00ff\u00d8\u00ff\u00e0", type = "image/jpeg", whole = 4, paint = "data:image/png;base64,iVBO", dots = [1, 2], shows = "" } = {}) => {
        const dom = new JSDOM(html, { url: at })
        const { window } = dom, asked = []
        Object.defineProperty(window.HTMLImageElement.prototype, "currentSrc", { get: () => shows })
        for (const side of ["naturalWidth", "naturalHeight"]) Object.defineProperty(window.HTMLImageElement.prototype, side, { get: () => size })
        window.XMLHttpRequest = class {
            open(method, url, late) { this.url = url; assert.equal(late, false) }
            overrideMimeType() { this.text = true }
            setRequestHeader(name, value) { this.range = value }
            send() { asked.push(this.url); if (file === null) throw new Error("NetworkError") }
            // Firefox says what it was told to take it for.
            getResponseHeader(name) { return name === "content-type" ? this.text ? "text/plain;charset=x-user-defined" : type : this.range ? "bytes 0-0/" + whole : null }
            // As with charset=x-user-defined: byte 0xff comes as U+F7FF.
            get responseText() { return [...file].map(c => c.charCodeAt(0) > 127 ? String.fromCharCode(0xf700 + c.charCodeAt(0)) : c).join("") }
        }
        const read = () => { if (!paint) throw new Error("SecurityError"); return { data: { buffer: new Uint32Array(dots).buffer } } }
        window.HTMLCanvasElement.prototype.getContext = () => ({ clearRect() {}, drawImage() {}, getImageData: read })
        window.HTMLCanvasElement.prototype.toDataURL = () => paint
        return [resolve(sites, window.location, window.document, window.document.querySelector("#x")), asked]
    }
    const blob = "<img id=x src='blob:https://chat.example/1-2'>"
    assert.deepEqual(look(blob), [JPEG.replace("4AAQ", "4A==") + from, ["blob:https://chat.example/1-2", "blob:https://chat.example/1-2"]])
    assert.equal(look(`<img id=x src='${JPEG}'>`)[0], JPEG + from)
    assert.equal(look("<div id=x style='background-image: url(blob:https://chat.example/1-2)'></div>")[0], JPEG.replace("4AAQ", "4A==") + from)
    // The page doesn't let scripts read it, or has let go of it: painted once more. Not one from another site.
    assert.equal(look(blob, { file: null })[0], "data:image/png;base64,iVBO" + from)
    assert.equal(look(blob, { file: null, paint: "" })[0], "")
    // The blurred one that is there until the real one has loaded, an icon, and one that is too large.
    assert.equal(look(`<img id=x src='${JPEG}'>`, { size: 40 })[0], "")
    assert.equal(look("<div id=x style='background-image: url(data:image/png;base64,iVBO)'></div>")[0], "")
    assert.deepEqual(look(blob, { whole: 2e8, paint: "" }), [at + from + "&grabbit-heavy=200", ["blob:https://chat.example/1-2"]])
    // Larger than grabbit-host takes: painted once more too, whichever way the page has it.
    assert.equal(look(blob, { whole: 2e8 })[0], "data:image/png;base64,iVBO" + from)
    assert.equal(look("<img id=x>", { shows: "data:image/png;base64," + "A".repeat(6e7) })[0], "data:image/png;base64,iVBO" + from)
    // A video or a sound that is a whole file. A stream isn't one, and gives the page.
    const video = "<video id=x src='blob:https://chat.example/1-2'></video>", sound = video.replaceAll("video", "audio")
    assert.equal(look(video, { type: "video/mp4" })[0], "data:video/mp4;base64,/9j/4A==" + from)
    assert.equal(look(sound, { type: "audio/ogg; codecs=opus" })[0], "data:audio/ogg;base64,/9j/4A==" + from)
    assert.equal(look(video, { file: null })[0].split("&")[0], at + from)
    assert.equal(look(sound, { file: null })[0], "")
    // One that is too large to hand over. save.py looks for it on the page, and can say why it didn't come.
    assert.match(look(video, { type: "video/mp4", whole: 1.352e8 })[0], /^https:\/\/chat\.example\/room#grabbit-from=[^&#]+&grabbit-length=0\.00.*&grabbit-heavy=135$/)
    assert.equal(look(sound, { type: "audio/ogg", whole: 6e7 })[0], at + from + "&grabbit-heavy=60")
    assert.equal(look(blob, { type: "text/html", paint: "" })[0], "")
    // A canvas, when something is painted on it.
    assert.equal(look("<canvas id=x width=640 height=480></canvas>")[0], "data:image/png;base64,iVBO" + from)
    assert.equal(look("<canvas id=x width=640 height=480></canvas>", { dots: [7, 7] })[0], "")
    assert.equal(look("<canvas id=x width=640 height=480></canvas>", { paint: "" })[0], "data:image/png," + from + "&grabbit-shot")  // Locked: then it's taken as it shows.
    assert.equal(look("<canvas id=x width=640 height=480></canvas>", { paint: "data:," })[0], "")
    assert.equal(look("<canvas id=x width=48 height=48></canvas>")[0], "")
    // Google's museums show a picture in square pieces. save.py finds all of it by the page, which also names it.
    const work = "https://artsandculture.google.com/asset/a/EQEK8tVXdwAFpw"
    assert.equal(run(work, "<img id=x src='blob:https://artsandculture.google.com/1-2'>", "#x"), work + "#grabbit-from=" + encodeURIComponent(work) + "&grabbit-picture")
    assert.deepEqual(wholePage(work, "<img src='blob:https://artsandculture.google.com/1-2' width=300 height=300>").links, [])
    // A link to the file itself wins, and the preview has nothing to add.
    assert.equal(look(`<a href="/whole.jpg">${blob}</a>`)[0], "https://chat.example/whole.jpg" + from)
})

test("Firefox: an extension can't loop over the parts of an address", () => {
    const loops = ["values", "keys", "entries", Symbol.iterator].map(name => [name, URLSearchParams.prototype[name]])
    for (const [name] of loops) URLSearchParams.prototype[name] = () => ({})
    try {
        const from = "#grabbit-from=" + encodeURIComponent("https://example.com/a?b=c")
        assert.equal(run("https://example.com/a?b=c", `<a href="/more?d=e"><img id=x src="/a.jpg?w=9"></a>`, "#x"), "https://example.com/a.jpg?w=9" + from)
        const post = "https://www.instagram.com/p/ABC123/"
        assert.equal(run("https://example.com/", `<a id=x href="https://mail.example/?to=${encodeURIComponent(post)}">this</a>`, "#x"), post)
    } finally {
        for (const [name, loop] of loops) URLSearchParams.prototype[name] = loop
    }
})

test("Any site: a link to a post, in a mail or a chat", () => {
    const at = "https://outlook.office.com/mail/inbox/id/AAQk", link = href => run(at, `<p>See <a id=x href="${href}">this</a></p>`, "#x")
    const safe = to => "https://eur03.safelinks.protection.outlook.com/?url=" + encodeURIComponent(to) + "&amp;data=05%7C02&amp;reserved=0"
    assert.equal(link("https://www.instagram.com/p/ABC123/?igsh=x"), "https://www.instagram.com/p/ABC123/")
    assert.equal(link(safe("https://www.instagram.com/reel/ABC123/?igsh=x")), "https://www.instagram.com/p/ABC123/")
    assert.equal(link(safe("https://www.tiktok.com/@nasa/video/7719814009528290582?is_from_webapp=1")), "https://www.tiktok.com/@nasa/video/7719814009528290582")
    // Short links, which Grabbit follows.
    assert.equal(link("https://www.facebook.com/share/r/1AbC/"), "https://www.facebook.com/share/r/1AbC/")
    assert.equal(link(safe("https://fb.watch/xyz/")), "https://fb.watch/xyz/")
    // Pages that aren't a post, and addresses that aren't one.
    for (const other of ["https://www.instagram.com/nasa/", "https://example.com/", "mailto:a@example.com", safe("https://example.com/"), safe("https://")]) assert.equal(link(other), "", other)
})

test("Any site: posts put into an article", () => {
    const frame = src => run("https://news.example/a", `<iframe id=x src="${src}"></iframe>`, "#x").split("#")[0]
    assert.equal(frame("https://embed.bsky.app/embed/did:plc:z72i7/app.bsky.feed.post/3n4xmoj7k2c26?id=1"), "https://bsky.app/profile/did:plc:z72i7/post/3n4xmoj7k2c26")
    assert.equal(frame("https://embed.reddit.com/r/pics/comments/abc123/t/?embed=true"), "https://www.reddit.com/comments/abc123/")
    assert.equal(frame("https://www.facebook.com/plugins/video.php?height=476&amp;href=https%3A%2F%2Fwww.facebook.com%2Fnasa%2Fvideos%2F123456%2F"), "https://www.facebook.com/watch/?v=123456")
    assert.equal(frame("https://cdn.embedly.com/widgets/media.html?src=https%3A%2F%2Fwww.youtube.com%2Fembed%2FdQw4w9WgXcQ"), "https://www.youtube.com/watch?v=dQw4w9WgXcQ")
})

test("Any site: a player from another site", () => {
    const frame = src => run(PAGE, `<div><iframe id=x src="${src}"></iframe></div>`, "#x")
    assert.equal(frame("https://www.youtube.com/embed/dQw4w9WgXcQ?rel=0"), "https://www.youtube.com/watch?v=dQw4w9WgXcQ" + FROM)
    assert.equal(frame("https://player.vimeo.com/video/123456789?h=0123456789"), "https://vimeo.com/123456789/0123456789" + FROM)
    assert.equal(frame("about:blank"), "")
    const page = placed(`<div><iframe id=big src="https://player.example.org/v/1"></iframe></div><div><iframe id=ad src="https://ads.example.org/1"></iframe></div>`,
        { big: [0, 0, 800, 450], ad: [0, 500, 300, 50] })
    assert.equal(page.at("big"), "https://player.example.org/v/1" + FROM + "&grabbit-frame")
    assert.equal(page.at("ad"), "")
})

test("Any site: a picture inside a web component", () => {
    const dom = new JSDOM(`<my-card id=x></my-card>`, { url: PAGE })
    const { document, location } = dom.window
    const host = document.getElementById("x"), shadow = host.attachShadow({ mode: "open" })
    shadow.innerHTML = `<img src="/inside.jpg">`
    // jsdom has no pointer. The browser answers :hover with the element under it.
    const find = shadow.querySelectorAll.bind(shadow)
    shadow.querySelectorAll = s => find(s === ":hover:not(x-none)" ? "img" : s)
    assert.equal(resolve(sites, location, document, host), "https://example.com/inside.jpg" + FROM)
    // The component itself often has no box.
    host.style.display = "contents"
    assert.equal(resolve(sites, location, document, host), "https://example.com/inside.jpg" + FROM)
})

test("TikTok: a grid item, and the For You feed, which only names the video's id", () => {
    const grid = `<div data-e2e="user-post-item"><div id=x></div><a href="/@nasa/photo/7720374260904037646">p</a></div>`
    assert.equal(run("https://www.tiktok.com/@nasa", grid, "#x"), "https://www.tiktok.com/@nasa/photo/7720374260904037646")
    const feed = `<article data-e2e="recommend-list-item-container"><section data-player-item-id="7719814009528290582">
        <div><video id=x src="blob:https://www.tiktok.com/1"></video></div></section>
        <a href="/@someone">someone</a></article>
        <article data-e2e="recommend-list-item-container" data-spacer-item-id="7720736561234496790"><div id=y></div></article>`
    assert.equal(run("https://www.tiktok.com/foryou", feed, "#x"), "https://www.tiktok.com/share/video/7719814009528290582")
    assert.equal(run("https://www.tiktok.com/foryou", feed, "#y"), "https://www.tiktok.com/share/video/7720736561234496790")
    assert.equal(run("https://www.tiktok.com/@nasa/video/7720719284049022221", "<div id=x></div>", "#x"),
        "https://www.tiktok.com/@nasa/video/7720719284049022221")
})

test("Facebook: a picture links to its photo, a video names its id", () => {
    const photo = `<a href="https://www.facebook.com/photo/?fbid=1716033323225370&set=a.416661013162614&__cft__[0]=AZh"><img id=x src="https://scontent.xx.fbcdn.net/a.jpg"></a>`
    assert.equal(run("https://www.facebook.com/NASA/", photo, "#x"), "https://www.facebook.com/photo/?fbid=1716033323225370")
    const video = `<div data-video-id="3009630156042088"><div><video id=x src="blob:https://www.facebook.com/1"></video></div></div>`
    assert.equal(run("https://www.facebook.com/NASA/", video, "#x"), "https://www.facebook.com/watch/?v=3009630156042088")
    assert.equal(run("https://www.facebook.com/reel/1167305395752889/", "<div id=x></div>", "#x"),
        "https://www.facebook.com/reel/1167305395752889")
})

test("LinkedIn: a feed card names its post only in an id", () => {
    const share = `<div role="listitem" componentkey="update-card-focusKDVM"><div id=x></div>
        <div id="translatable-commentary-FeTranslationUrn(contentUrnCommentUrn=null, contentUrnShareUrn=ContentUrnShareUrn(shareUrn=ShareUrn(shareId=7540864065640914944)), contentUrnUgcPostUrn=null)">text</div></div>`
    assert.equal(run("https://www.linkedin.com/company/nasa/posts/", share, "#x"),
        "https://www.linkedin.com/feed/update/urn:li:share:7540864065640914944/")
    const ugc = `<div role="listitem" componentkey="update-card-focusX"><img id=x src="https://media.licdn.com/a.jpg">
        <div id="translatable-commentary-FeTranslationUrn(contentUrnShareUrn=null, contentUrnUgcPostUrn=ContentUrnUgcPostUrn(userGeneratedContentPostUrn=UserGeneratedContentPostUrn(userGeneratedContentId=7539091193649942528)))">t</div></div>`
    assert.equal(run("https://www.linkedin.com/feed/", ugc, "#x"),
        "https://www.linkedin.com/feed/update/urn:li:ugcPost:7539091193649942528/")
    const old = `<div data-urn="urn:li:activity:7539091194685865985"><span id=x>t</span></div>`
    assert.equal(run("https://www.linkedin.com/feed/", old, "#x"),
        "https://www.linkedin.com/feed/update/urn:li:activity:7539091194685865985/")
})

test("NRK: the open programme wins, a card gives its own, and an article is like any other page", () => {
    const programme = "https://tv.nrk.no/program/MDDP12000117"
    const card = "<ul><li><a href='/serie/dagsrevyen/sesong/202612/episode/NNFA19122526'><img id=x src='/still.jpg'></a></li></ul>"
    assert.equal(run("https://tv.nrk.no/", card, "#x"), "https://tv.nrk.no/program/NNFA19122526")
    assert.equal(run(programme, "<div id=x></div>", "#x"), programme)
    assert.equal(run(programme, card, "#x"), "https://tv.nrk.no/program/NNFA19122526")
    const article = "https://www.nrk.no/norge/en-sak-1.17000000"
    assert.equal(run(article, "<img id=x src='https://gfx.nrk.no/abc'>", "#x"), "https://gfx.nrk.no/abc#grabbit-from=" + encodeURIComponent(article) + "&grabbit-picture")
})

test("Threads: the timestamp of the post under the pointer", () => {
    const html = `<div data-pressable-container="true"><div id=x>text</div>
        <a href="/@nasa/post/DgqUeutEh_9"><time datetime="2026-12-01">1d</time></a>
        <a href="/@nasa/post/DgqUeutEh_9/media"><img src="https://scontent.cdninstagram.com/a.jpg"></a></div>
        <div data-pressable-container="true"><div id=y>reply</div><a href="/@other/post/DhOTHER123"><time>2h</time></a></div>`
    assert.equal(run("https://www.threads.com/@nasa", html, "#x"), "https://www.threads.com/@nasa/post/DgqUeutEh_9")
    assert.equal(run("https://www.threads.com/@nasa/post/DgqUeutEh_9", html, "#y"), "https://www.threads.com/@other/post/DhOTHER123")
})

test("Dribbble and ArtStation: a shot or artwork in a grid", () => {
    const shot = `<div class="shot2-item" data-shot-item="27997987"><div class="shot2-item-thumbnail"><div id=x></div>
        <a class="shot2-item-thumbnail__link" href="/shots/27997987-Selected-Logos-Vol-02">t</a></div></div>`
    assert.equal(run("https://dribbble.com/shots/popular", shot, "#x"), "https://dribbble.com/shots/27997987")
    const art = `<projects-list-item class="gallery-grid-item"><a class="gallery-grid-link" href="https://www.artstation.com/artwork/o09YOw"><img id=x src="https://cdna.artstation.com/p/assets/images/images/1/2/3/smaller_square/a.jpg"></a></projects-list-item>`
    assert.equal(run("https://www.artstation.com/", art, "#x"), "https://www.artstation.com/artwork/o09YOw")
})

test("Dribbble: use the pointed upload with its shot as source", () => {
    const post = "https://dribbble.com/shots/27929268"
    const image = "https://cdn.dribbble.com/userupload/49764747/file/a.png?resize=840x"
    const expected = image + "#grabbit-from=" + encodeURIComponent(post)
    assert.equal(run(post, `<a href="${image}"><img src="${image}"></a>`, "img"), expected)
    assert.equal(run(post, '<img src="https://cdn.dribbble.com/users/123/avatars/a.png">', "img"), post)
    assert.equal(run(post, '<video poster="https://cdn.dribbble.com/userupload/1/a.png"></video>', "video"), post)

    const video = "https://cdn.dribbble.com/userupload/50019096/file/clip.mp4"
    assert.equal(run(post, `<video src="${video}"></video>`, "video"), video + "#grabbit-from=" + encodeURIComponent(post))

    const dom = new JSDOM(`<drb-thumbnail><img src="${image}"><a href="/shots/27929268-title"></a></drb-thumbnail>`,
        { url: "https://dribbble.com/" })
    const { document, location } = dom.window
    const overlay = document.querySelector("a"), img = document.querySelector("img")
    overlay.getBoundingClientRect = img.getBoundingClientRect = () => ({ left: 0, top: 0, width: 400, height: 300 })
    document.elementsFromPoint = () => [overlay, img]
    assert.equal(resolve(sites, location, document, overlay), expected)
})

// What a drawing from the page looks like as a file.
function drawn(url, html, selector) {
    const [link, page] = run(url, html, selector).split("#grabbit-from=")
    assert.ok(link.startsWith("data:image/svg+xml;charset=utf-8,"), link)
    assert.equal(decodeURIComponent(page), url)
    return decodeURIComponent(link.split(",")[1])
}

test("Any site: a drawing in the page becomes a file, with what it borrows and without what runs", () => {
    const page = "https://example.com/about"
    const svg = drawn(page, `<style>.logo path { fill: rgb(200, 0, 0) } .logo rect { fill: url("#g2") }</style>
        <svg style="display:none"><defs><linearGradient id="g2" href="#g1"/><linearGradient id="g1"/>
            <symbol id="mark"><circle r="4"/></symbol></defs></svg>
        <svg class="logo" width="80" height="40"><path id=x d="M0 0h9v9z" onclick="go()"/><rect width="5" height="5"/>
            <use href="#mark"/><a href="javascript:go()"><text>A</text></a><script>go()</script></svg>`, "#x")
    assert.match(svg, /^<svg[^>]+xmlns="http:\/\/www.w3.org\/2000\/svg"/)
    assert.match(svg, /viewBox="0 0 80 40"/)
    assert.match(svg, /<path[^>]+fill="rgb\(200, 0, 0\)"/)
    for (const id of ["g1", "g2", "mark"]) assert.ok(svg.includes(`id="${id}"`), id + " in " + svg)
    assert.doesNotMatch(svg, /script|onclick|class=| style=/)
    // One that points to a file of its own can't be read from the page.
    assert.equal(run(page, `<svg id=x width="80" height="80"><use href="/icons.svg#a"/></svg>`, "#x"), "")
})

test("Any site: a drawing opened on its own is the file, and not one the size of the window", () => {
    for (const page of ["https://example.com/tiger.svg?v=2", "https://example.com/tiger"]) {
        const { window } = new JSDOM(`<svg xmlns="http://www.w3.org/2000/svg" width="900" height="900"><path id="x" d="M0 0h9v9z"/></svg>`, { url: page, contentType: "image/svg+xml" })
        window.Element.prototype.getBoundingClientRect = () => ({ left: 0, top: 0, width: 900, height: 900, right: 900, bottom: 900 })
        const path = window.document.querySelector("#x")
        window.document.elementsFromPoint = () => [path, window.document.documentElement]
        assert.equal(resolve(sites, window.location, window.document, path), page + "#grabbit-from=" + encodeURIComponent(page) + (page.includes(".svg") ? "" : "&grabbit-picture"))
    }
})

test("Any site: what a drawing borrows brings the colours of the page's style sheet", () => {
    const svg = drawn("https://example.com/about", `<style>.red { fill: rgb(200, 0, 0) } .stop { stop-color: rgb(0, 0, 200) } .fade { fill: url("#fade") }</style>
        <svg style="display:none"><linearGradient id="fade"><stop class="stop" offset="1"/></linearGradient>
            <symbol id="mark"><path class="red" d="M0 0h9"/><circle r="4" style="fill: rgb(0, 99, 0)"/><rect width="4" fill="currentColor"/></symbol></svg>
        <svg id=x width="80" height="40"><use href="#mark"/><rect class="fade" width="5" height="5"/></svg>`, "#x")
    assert.match(svg, /<path[^>]+fill="rgb\(200, 0, 0\)"/)
    assert.match(svg, /<circle[^>]+fill="rgb\(0, 99, 0\)"/)
    // The colour of the place it's shown in, not of the place it comes from.
    assert.match(svg, /<rect[^>]+fill="currentColor"/i)
    assert.match(svg, /<stop[^>]+stop-color="rgb\(0, 0, 200\)"/)
    assert.doesNotMatch(svg, /class=| style=/)
})

test("Any site: a drawing coloured by the style's variables has the colours it is shown in", () => {
    const svg = drawn("https://example.com/about", `<svg style="display:none"><symbol id="mark">
            <path fill="var(--ink)" d="M0 0h9"/><circle r="4" fill="var(--none, rgb(0, 99, 0))"/><rect width="4" stroke="var(--none, var(--edge, red))"/>
            <text fill="var(--none, currentColor)">A</text></symbol></svg>
        <svg id=x width="80" height="40" style="--ink: rgb(200, 0, 0); --edge: rgb(0, 0, 200)"><use href="#mark"/></svg>`, "#x")
    assert.match(svg, /<path[^>]+fill="rgb\(200, 0, 0\)"/)
    assert.match(svg, /<circle[^>]+fill="rgb\(0, 99, 0\)"/)
    assert.match(svg, /<rect[^>]+stroke="rgb\(0, 0, 200\)"/)
    assert.match(svg, /<text[^>]+fill="currentColor"/)
    assert.doesNotMatch(svg, /var\(/)
})

// The same, in a browser that knows more of CSS than jsdom does: data-css has what the style sheet gives an element, and
// files what the page may read.
function styledIn(html, selector = "#x", files = {}, url = "https://example.com/about", prepare = () => {}) {
    const dom = new JSDOM(html, { url }), { window } = dom, { document } = window, own = window.getComputedStyle.bind(window), asked = []
    prepare(window)
    window.getComputedStyle = (e, part) => {
        const css = Object.fromEntries((e.getAttribute?.("data-css" + (part || "").replace("::", "-")) || "").split(/;(?=[\w-]+:|$)/).filter(Boolean).map(one => [one.slice(0, one.indexOf(":")).trim(), one.slice(one.indexOf(":") + 1).trim()]))
        const camel = name => name.replace(/-(\w)/g, (_, c) => c.toUpperCase()), known = Object.fromEntries(Object.entries(css).map(([k, v]) => [camel(k), v])), real = own(e)
        return new Proxy(real, { get: (_, name) => name === "getPropertyValue" ? n => css[n] ?? real.getPropertyValue(n) : name in known ? known[name] : typeof real[name] === "function" ? real[name].bind(real) : real[name] })
    }
    for (const e of document.querySelectorAll("[data-box]")) {
        const [left, top, width, height] = e.getAttribute("data-box").split(" ").map(Number)
        e.getBoundingClientRect = () => ({ left, top, width, height, right: left + width, bottom: top + height, x: left, y: top })
        e.getBBox = () => ({ x: left, y: top, width, height })
    }
    const { resolve } = inCore(), bring = document.importNode.bind(document), imported = []
    document.importNode = (e, deep) => { imported.push(e.outerHTML); return bring(e, deep) }
    let link
    while (link === undefined) try { link = resolve(sites, window.location, document, document.querySelector(selector)) } catch (e) {
        if (!e.unread) throw e
        for (const one of e.unread) { asked.push(one); e.read.set(one, files[one] ?? "") }
    }
    return { link, asked, imported, document, svg: link.startsWith("data:image/svg+xml;charset=utf-8,") ? decodeURIComponent(link.split("#")[0].split(",")[1]) : "" }
}

test("Any site: a part of a drawing that the style sheet turns or moves stays where it is", () => {
    const at = css => /<rect[^>]*?(?: transform="([^"]*)")?[^>]*>/.exec(styledIn(`<svg id=x width="80" height="80" viewBox="0 0 80 80"><rect data-box="10 20 40 20" data-css="${css}" x="10" y="20" width="40" height="20"/></svg>`).svg.replace(/<rect([^>]*?)( transform="[^"]*")([^>]*)>/, "<rect$2$1$3>"))[1]
    const turned = "transform:matrix(0, 1, -1, 0, 0, 0)"
    // Around its own middle, around a point in the drawing, and around the corner of it.
    assert.equal(at(turned + ";transform-box:fill-box;transform-origin:20px 10px"), "matrix(0 1 -1 0 60 0)")
    assert.equal(at(turned + ";transform-box:view-box;transform-origin:50% 50%"), "matrix(0 1 -1 0 80 0)")
    assert.equal(at(turned + ";transform-origin:0px 0px"), "matrix(0 1 -1 0 0 0)")
    assert.equal(at("translate:5px 6px;rotate:none;scale:2;transform-origin:0px 0px"), "matrix(2 0 0 2 5 6)")
    assert.equal(at("transform:none"), undefined)
    // One that moves as the pointer comes, like a logo, is where it was then.
    const moves = more => styledIn(`<svg id=x width="80" height="80"><rect data-css="transform:matrix(1, 0, 0, 1, 3, -3);transform-origin:0px 0px" width="4"><animateTransform attributeName="transform" ${more}/></rect></svg>`).svg
    assert.match(moves(""), /<rect[^>]+transform="matrix\(1 0 0 1 3 -3\)"/)
    assert.doesNotMatch(moves('additive="sum"'), /<rect[^>]+transform=/)
    // Sized to nothing, over one that is just like it. An empty file is no use.
    const { svg } = styledIn(`<svg id=x width="80" height="80"><rect transform="scale(2)" data-css="transform:matrix(0, 0, 0, 0, 0, 0)" width="4"/></svg>`)
    assert.match(svg, /<rect transform="scale\(2\)"/)
    assert.equal(at("transform:matrix3d(1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 7, 8, 0, 1);transform-origin:0px 0px"), "matrix(1 0 0 1 7 8)")
})

test("Any site: a part of a drawing that has its shape from the style sheet", () => {
    const { svg } = styledIn(`<svg id=x width="80" height="80"><circle data-css="cx:12px;cy:40px;r:9.5px"/><rect width="5" height="5" data-css="x:0px;width:5px;height:60%;rx:auto"/>
        <path data-css='d:path("M 0 0 H 9")'/><path d="M1 1h1" data-css='d:path("M 1 1 H 2")'/></svg>`)
    assert.match(svg, /<circle[^>]+cx="12" cy="40" r="9.5"/)
    assert.match(svg, /<rect[^>]+width="5" height="60%"/)
    assert.doesNotMatch(svg, /rx=| x="0"/)
    assert.match(svg, /<path[^>]+d="M 0 0 H 9"/)
    assert.match(svg, /<path[^>]*? d="M1 1h1"/)
})

test("Any site: an icon from a file of its own on the same site", () => {
    const icons = "https://example.com/icons.svg", file = `<svg xmlns="http://www.w3.org/2000/svg"><linearGradient id="g"><stop offset="1"/></linearGradient>
        <symbol id="x" viewBox="0 0 24 24"><path class="k" data-css="fill:rgb(1, 2, 3)" onclick="go()" d="M2 2h9"/><circle r="3" data-css='fill:url("#g")'/><use href="#part"/><script>go()</script><a href="java&#10;script:go()"><set attributeName="href" to="javascript:go()"/></a></symbol><symbol id="part"><rect width="4" height="4"/></symbol><symbol id="other"><text>B</text></symbol></svg>`
    const html = `<svg id=x width="80" height="80"><use href="/icons.svg#x"/></svg><svg id=y width="80" height="80"><use href="https://cdn.example.net/icons.svg#x"/></svg>`
    const { svg, asked, document, imported } = styledIn(html, "#x", { [icons]: file })
    assert.deepEqual(asked, [icons])
    // It has the name of the drawing itself here.
    assert.match(svg, /<use href="#file0-x"/)
    assert.match(svg, /<symbol[^>]*id="file0-x"[^>]*viewBox="0 0 24 24"/)
    assert.match(svg, /<path[^>]+d="M2 2h9"[^>]*fill="rgb\(1, 2, 3\)"/)
    assert.match(svg, /url\(#file0-g\)/)
    for (const id of ["file0-g", "file0-part"]) assert.ok(svg.includes(`id="${id}"`), id + " in " + svg)
    assert.doesNotMatch(svg, /script|onclick|class=|<text|<set/)
    // It would run when it's put in the page.
    assert.ok(imported.length && !imported.some(text => /script|onclick/.test(text)), imported.join())
    // Nothing of it is left in the page.
    assert.equal(document.querySelectorAll("div").length, 0)
    // One on another site isn't asked for, and one that can't be read or has no such icon gives nothing.
    const away = styledIn(html, "#y", { [icons]: file })
    assert.deepEqual([away.link, away.asked], ["", []])
    assert.equal(styledIn(html, "#x").link, "")
    assert.equal(styledIn(html, "#x", { [icons]: "<!doctype html><title>404</title>" }).link, "")
})

test("Any site: an icon file has nothing fetched when it's looked at", () => {
    const away = "https://track.example.net/", file = `<svg xmlns="http://www.w3.org/2000/svg" xmlns:h="http://www.w3.org/1999/xhtml"><style>@import url(${away}1); @\\69mport "${away}2"; @font-face{font-family:a;src:url(${away}3)} .k{fill:rgb(1, 2, 3);mask:u\\72l(${away}4)} .m{fill:url("#g")}</style>
        <symbol id="x"><style>@import "${away}5";</style><path class="k" fill="url(${away}6)" style="cursor:image-set('${away}7' 1x)" d="M2 2h9"/><image href="${away}8.png" width="3"/><image href="//track.example.net/9.png" width="3"/><foreignObject><h:img src="${away}10"/><h:link rel="stylesheet" href="${away}11"/></foreignObject><use href="#g"/></symbol><path id="g"/></svg>`
    const { svg, imported } = styledIn(`<svg id=x width="80" height="80"><use href="/icons.svg#x"/></svg>`, "#x", { "https://example.com/icons.svg": file })
    assert.ok(imported.length > 2)
    assert.doesNotMatch(imported.join().replace(/\bnot\([^)]*\)|@not-[^;}]*/g, ""), /track/)
    assert.ok(imported.some(text => text.includes('fill:url("#g")') || text.includes("fill:url(&quot;#g&quot;)")), "what is in the file itself stays")
    assert.ok(imported.some(text => text.includes('href="#g"')))
    // The picture in it still goes along. grabbitWhole() gets that, and knows where it may.
    assert.match(svg, /<image[^>]+href="https:\/\/track.example.net\/8.png"/)
})

test("Any site: a drawing where every part has a name in front", () => {
    const { document, window } = new JSDOM("<body></body>", { url: "https://example.com/about" }).window, SVG = "http://www.w3.org/2000/svg"
    const add = (to, name, all) => { const e = document.createElementNS(SVG, name); for (const [key, value] of Object.entries(all)) e.setAttribute(key, value); return to.appendChild(e) }
    const root = add(document.body, "s:svg", { width: 80, height: 60, viewBox: "0 0 8 6" }), group = add(root, "s:g", { fill: "red" })
    add(group, "s:path", { d: "M0 0h9", id: "a" })
    add(root, "s:use", { href: "#a" })
    const svg = decodeURIComponent(resolve(sites, document.defaultView.location, document, root))
    assert.match(svg, /^data:image\/svg\+xml;charset=utf-8,<svg xmlns="http:\/\/www.w3.org\/2000\/svg"[^>]*><g[^>]*><path [^>]*d="M0 0h9"[^>]*\/><\/g><use [^>]*\/><\/svg>#/)
    assert.doesNotMatch(svg, /[<\/ ]s:|xmlns:s/)
})

const inside = () => new Function(script.split("// <inside>")[1].split("// </inside>")[0] + "; return { grabbitWhole }")()
const FONT = "data:font/woff2;base64," + btoa("wOF2 and so on")

test("Any site: the page's own fonts for the words in a drawing are told, and nothing of it when there are none", () => {
    const face = (family, src, weight = "") => ({ type: 5, style: { getPropertyValue: name => ({ "font-family": family, src, "font-weight": weight })[name] || "" } }), away = "https://cdn.example.net/a.css"
    const styleSheets = [{ href: null, cssRules: [{ type: 1, cssRules: [] }, face('"Own"', `url(own.woff2) format("woff2")`), { type: 4, cssRules: [face("own", "url(bold.woff2)", "700")] }, face("Other", "url(other.woff2)")] },
        { href: "https://example.com/css/b.css", cssRules: [{ type: 3, styleSheet: { href: away, get cssRules() { throw new Error("SecurityError") } } }] }]
    const find = (body, fonts = [["Own", "loaded"]]) => {
        const { window } = new JSDOM(body, { url: "https://example.com/about" }), { document } = window
        Object.defineProperty(document, "styleSheets", { value: styleSheets })
        document.fonts = fonts.map(([family, status]) => ({ family, status }))
        const said = /&grabbit-fonts=([^&]*)/.exec(resolve(sites, window.location, document, document.querySelector("#x")))?.[1]
        return said && JSON.parse(decodeURIComponent(said))
    }
    const words = `<svg id=x width="80" height="80"><text style="font-family:Missing, 'Own', serif;font-weight:bold">Ha <tspan>re</tspan></text></svg>`
    const { words: said, faces, sheets } = find(words)
    assert.deepEqual(said.map(([families, , , text]) => [families, text]), [[["own"], "Ha"], [["own"], "re"]])
    assert.deepEqual(faces.map(([family, weight, , , src, base]) => [family, weight, src, base]), [["own", "", `url(own.woff2) format("woff2")`, "https://example.com/about"], ["own", "700", "url(bold.woff2)", "https://example.com/about"]])
    assert.deepEqual(sheets, [away])
    for (const [body, fonts] of [[words, []], [words, [["Own", "error"]]], [words, [["Other", "loaded"]]], [`<svg id=x width="80" height="80"><path d="M0 0h9"/></svg>`], [`<svg id=x width="80" height="80"><title>Own</title><path style="font-family:Own" d="M0 0h9"/></svg>`]]) assert.equal(find(body, fonts), undefined)
})

test("Any site: only the fonts with the right letters, weight and slant go into a drawing", async () => {
    const { grabbitWhole } = inside(), base = "https://example.com/css/a.css"
    const put = async (words, faces, sheets = [], files = {}) => {
        const asked = [], said = JSON.stringify({ words, faces: faces.map(([family, weight, slant, range, src]) => [family, weight ?? "", slant ?? "", range ?? "", src ?? `url(${weight || slant || range || "a"}.woff2)`, base]), sheets })
        const link = await grabbitWhole("data:image/svg+xml;charset=utf-8," + encodeURIComponent(`<svg xmlns="x" a="1 &gt; 0"><text>A</text></svg>`) + "#grabbit-from=x&grabbit-fonts=" + encodeURIComponent(said) + "&grabbit-b=1", async (src, kind) => { asked.push(kind + " " + src.replace("https://example.com/css/", "")); return files[src] ?? FONT })
        assert.ok(link.endsWith("#grabbit-from=x&grabbit-b=1"), link)
        return { asked, svg: decodeURIComponent(link.split("#")[0].split(",").slice(1).join(",")) }
    }
    const word = (weight = "400", slant = "normal", text = "Hare", families = ["own"]) => [[families, weight, slant, text]]
    const one = await put(word(), [["own"]])
    assert.match(one.svg, /^<svg xmlns="x" a="1 &gt; 0"><style>@font-face\{font-family:"own";font-weight:normal;font-style:normal;src:url\(data:font\/woff2;base64,[\w+/=]+\)\}<\/style><text>/)
    const three = [["own", "300"], ["own", "400"], ["own", "700"], ["own", "400", "italic", "", "url(slant.woff2)"]], asked = async (...all) => (await put(...all)).asked.join()
    for (const [weight, right] of [["100", "300"], ["400", "400"], ["500", "400"], ["600", "700"], ["900", "700"]]) assert.equal(await asked(word(weight), three), `font ${right}.woff2`, weight)
    assert.equal(await asked(word("400", "italic"), three), "font slant.woff2")
    assert.equal(await asked(word("550"), [["own", "100 900"], ["own", "700"]]), "font 100 900.woff2".replace(" 900", "%20900"))
    // A chart with many words in a font that is in hundreds of files, and a style sheet made to be slow: nothing else can run meanwhile.
    const ranges = n => Array.from({ length: 100 }, (_, i) => "U+" + (0x3000 + n * 100 + i).toString(16)).join(), slow = "https://cdn.example.com/slow.css"
    const began = process.cpuUsage(), many = Array.from({ length: 1000 }, (_, i) => word("400", "normal", String.fromCharCode(0x3000 + i))[0])
    await put(many, Array.from({ length: 400 }, (_, n) => ["own", "", "", ranges(n), `url(${n}.woff2)`]))
    for (const css of ["@font-face{".repeat(40000), "/* ".repeat(150000)]) await put(word(), [], [slow], { [slow]: "data:text/css;base64," + btoa(css) })
    const { user, system } = process.cpuUsage(began), spent = (user + system) / 1000  // Its own time, and not what the rest of the Mac takes.
    assert.ok(spent < 5000, spent + " ms")
    // A font can be in many files, each with some of the letters.
    const parts = [["own", "", "", "U+0-7F", "url(latin.woff2)"], ["own", "", "", "U+4??, U+500-52F", "url(cyrillic.woff2)"], ["own", "", "", "U+4E00-9FFF", "url(chinese.woff2)"]]
    assert.equal(await asked(word("400", "normal", "Hareж"), parts), "font latin.woff2,font cyrillic.woff2")
    assert.equal(await asked(word("400", "normal", "漢", ["own", "next"]), [...parts.slice(0, 2), ["next"], ["last"]]), "font a.woff2")
    // The style sheet of another site, and one that it brings in. Only what is for old browsers is left out.
    const sheet = "https://cdn.example.net/c/a.css", css = text => "data:text/css;base64," + btoa(text)
    const away = await put(word("700"), [], [sheet], { [sheet]: css(`/* @font-face{ */@import url("b.css");@font-face{font-family:Own;src:url(x.eot);src:url(x.eot?#iefix) format("embedded-opentype"),url('../f/x.woff') format("woff")}`),
        "https://cdn.example.net/c/b.css": css(`@font-face{font-family:'Own';font-weight:700;src:local("Own"),url(data:font/woff2;base64,${btoa("wOF2 here")})}`) })
    assert.deepEqual(away.asked, ["css " + sheet, "css https://cdn.example.net/c/b.css"])
    assert.match(away.svg, new RegExp(`font-weight:700;[^}]*base64,${btoa("wOF2 here")}`))
    // Nothing from the local network, nothing that isn't a font, and nothing that could be more than that.
    assert.deepEqual((await put(word(), [["own", "", "", "", "url(https://192.168.1.1/a.woff2)"]], ["https://router.local/a.css"])).asked, [])
    for (const file of ["", "data:font/woff2;base64," + btoa("<html>"), FONT + `)}</style><script>go()</script>`]) assert.doesNotMatch((await put(word(), [["own"]], [], { "https://example.com/css/a.woff2": file })).svg, /style|script/)
    const odd = (await put([[[`a"}</style><script>`], "400", "normal", "A"]], [[`a"}</style><script>`, "1;}", "x{", "U+0-FF;}<"]])).svg
    assert.doesNotMatch(odd, /<script|1;\}|x\{|;\}</)
    assert.equal(odd.match(/<\/style>/g).length, 1)
})

test("Any site: a file that never comes doesn't hold up the page, or the answer for long", async () => {
    const window = new JSDOM(`<svg id=x width="80" height="80"><use href="/icons.svg#x"/></svg><svg id=y width="80" height="80"><image href="/a.png" width="9"/><circle r="4"/></svg>`, { url: "https://example.com/about" }).window
    const find = async (selector, answer) => {
        const { resolve, whenRead } = inCore(), asked = []
        window.XMLHttpRequest = class {
            open(_, link, wait = true) { assert.ok(wait, "the page stands still"); asked.push(link) }
            send() { if (answer) setTimeout(() => { Object.assign(this, { status: 200, response: answer }); this.onloadend() }, 5) }
            abort() { this.status = 0; this.onloadend() }
        }
        const start = Date.now(), link = await whenRead(() => resolve(sites, window.location, window.document, window.document.querySelector(selector)))
        return { asked, link: decodeURIComponent(link.split("#")[0]), late: Date.now() - start }
    }
    const icon = await find("#x", `<svg xmlns="http://www.w3.org/2000/svg"><symbol id="x"><path d="M2 2h9"/></symbol></svg>`)
    assert.match(icon.link, /<path[^>]+d="M2 2h9"/)
    assert.deepEqual(icon.asked, ["https://example.com/icons.svg"])
    const picture = await find("#y", new window.Blob(["ABC"], { type: "image/png" }))
    assert.match(picture.link, /<image[^>]+href="data:image\/png;base64,QUJD"/)
    const [none, without] = [await find("#x"), await find("#y")]
    assert.equal(none.link, "")
    assert.match(without.link, /<image[^>]+href="https:\/\/example.com\/a.png"/)
    for (const { late } of [none, without]) assert.ok(late < 8000, late + " ms")
})

test("Any site: words of the page inside a drawing keep how they look", () => {
    const { svg } = styledIn(`<svg id=x width="80" height="80"><foreignObject width="80" height="80"><div xmlns="http://www.w3.org/1999/xhtml" class="note" data-css="background-color:rgb(255, 204, 0);font-size:30px">Hello</div></foreignObject><rect width="1"/></svg>`)
    assert.match(svg, /<div[^>]+style="[^"]*background-color:rgb\(255, 204, 0\)[^"]*font-size:30px/)
    assert.doesNotMatch(svg, /class=/)
})

test("Any site: a picture in a drawing goes along, also one that only the browser can read", async () => {
    const { grabbitWhole } = new Function(script.split("// <inside>")[1].split("// </inside>")[0] + "; return { grabbitWhole }")()
    const away = "https://cdn.example.net/a.jpg?b=1&c=2", asked = []
    const { link, svg } = styledIn(`<svg id=x width="80" height="80"><image href="${away}" width="9"/><image href="${away}"/><image href="https://192.168.1.1/a.png"/><image href="https://gone.example.net/a.png"/><circle r="4"/></svg>`)
    assert.ok(svg.includes(away.replace("&", "&amp;")))
    const read = async src => { asked.push(src); if (src === away) return "data:image/png;base64,QUJD"; throw new Error("Gone") }
    const whole = decodeURIComponent((await grabbitWhole(link, read)).split("#")[0])
    assert.deepEqual(asked, [away, "https://gone.example.net/a.png"])
    assert.equal(whole.split('href="data:image/png;base64,QUJD"').length, 3)
    assert.ok(whole.includes("https://192.168.1.1/a.png") && whole.includes("https://gone.example.net/a.png") && whole.includes('<circle'))
    assert.equal((await grabbitWhole(link, read)).split("#")[1], link.split("#")[1])
    const kind = decodeURIComponent(await grabbitWhole(link, async () => `data:image/x"/><script>go()</script><image x=";base64,QUJD`))
    assert.doesNotMatch(kind, /script/)
    // All of them can be more than Grabbit gets to hear at once.
    const large = "data:image/png;base64," + "A".repeat(13e6), many = Array.from({ length: 8 }, (_, i) => `<image href="https://cdn.example.net/${i}.png"/>`).join("")
    const full = await grabbitWhole("data:image/svg+xml;charset=utf-8," + encodeURIComponent(`<svg>${many}</svg>`) + "#a", async () => large)
    assert.ok(full.length > 40e6 && full.length < 64e6 && full.includes(encodeURIComponent("https://cdn.example.net/7.png")), String(full.length))
    for (const other of ["", "https://example.com/a.svg", "data:image/png;base64,QUJD"]) assert.equal(await grabbitWhole(other, read), other)
})

test("Any site: an icon that is cut out of a colour (mask)", () => {
    const icon = `<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24"><path fill="#000" d="M2 2h9"/><path fill="none" stroke="black" d="M3 3h9"/></svg>`, link = "https://example.com/i/house.svg"
    const css = (url, more = "") => `mask-image:url("${url}");mask-repeat:no-repeat;mask-size:contain;background-color:rgb(192, 32, 128);background-image:none;${more}`.replaceAll('"', "&quot;")
    const box = (style, more = "", tag = "div") => `<${tag} id=x data-box="0 0 48 32" data-css="${style}" ${more}></${tag}>`
    for (const [html, files] of [[box(css(link)), { [link]: icon }], [box(css("data:image/svg+xml," + encodeURIComponent(icon))), {}], [box(css("data:image/svg+xml;base64," + btoa(icon))), {}],
        [`<div id=x data-box="0 0 90 90" data-css-before="content:'';width:48px;height:32px;${css(link)}"></div>`, { [link]: icon }]]) {
        const { svg } = styledIn(html, "#x", files)
        assert.match(svg, /<path fill="rgb\(192, 32, 128\)"/, html)
        assert.match(svg, /<path fill="none" stroke="rgb\(192, 32, 128\)"/)
        assert.match(svg, /viewBox="0 0 24 24"/)
        assert.match(svg, / width="48" height="32"/)
    }
    // The arrow after a link, or the tick before a line, isn't what the words or the picture there are about.
    const sign = (inside, size) => styledIn(`<a id=x data-box="0 0 ${size}" data-css-after="content:'';width:24px;height:24px;${css(link)}">${inside}</a>`, "#x", { [link]: icon }).link
    for (const inside of ["Read more", `<img alt="">`]) assert.equal(sign(inside, "300 30"), "", inside)
    assert.match(sign("<span>Home</span>", "30 30"), /^data:image\/svg/)  // Words that only a screen reader sees.
    // A picture for the hole, from any site: the page is let to read it, or it wouldn't show.
    const png = "https://cdn.example.net/a.png", canvas = {}
    const { link: painted, asked } = styledIn(box(css(png)), "#x", { [png]: { width: 64, height: 32 } }, undefined, window => {
        const paper = { clearRect() {}, fillRect: (...all) => { canvas.filled = [paper.fillStyle, ...all] }, drawImage: () => { canvas.how = paper.globalCompositeOperation }, getImageData: () => ({ data: { buffer: Uint32Array.from([1, 2]).buffer } }) }
        window.HTMLCanvasElement.prototype.getContext = () => paper
        window.HTMLCanvasElement.prototype.toDataURL = function () { return "data:image/png;base64," + this.width + "x" + this.height }
    })
    assert.deepEqual([painted.split("#")[0], asked, canvas.filled, canvas.how], ["data:image/png;base64,64x32", [png], ["rgb(192, 32, 128)", 0, 0, 64, 32], "destination-in"])
    // The page may not read it. Then it's the file, in its own colour.
    assert.equal(styledIn(box(css(link))).link.split("#")[0], link)
    assert.equal(styledIn(box(css("https://cdn.example.net/a.png"))).link.split("#")[0], "https://cdn.example.net/a.png")
    // A picture with a soft edge, one in a pattern, and one too small aren't icons.
    for (const other of [css(link).replace("background-image:none", "background-image:url(/photo.jpg)"), css(link).replace("no-repeat", "repeat").replace("contain", "auto"), css(link).replace("rgb(192, 32, 128)", "rgba(0, 0, 0, 0)")]) {
        assert.doesNotMatch(styledIn(box(other), "#x", { [link]: icon }).link, /^data:/)
    }
})

test("Any site: links to files that hardly any browser plays, and a sound in the link itself", () => {
    const page = "https://example.com/a", from = "#grabbit-from=" + encodeURIComponent(page)
    for (const name of ["film.mkv", "live.m3u8?a=1", "sound.wma", "scan.bmp", "icon.ico", "photo.jxl"]) assert.equal(run(page, `<a id=x href="/f/${name}">Here</a>`, "#x"), "https://example.com/f/" + name + from)
    for (const tag of ["object data", "embed src"]) assert.equal(run(page, `<${tag}="/f/scan.bmp" id=x>`, "#x"), "https://example.com/f/scan.bmp" + from)
    for (const name of ["song.mid", "song.midi", "sound.caf", "text.pdf", "layers.psd", "layers.PSB", "logo.ai", "logo.eps", "scan.jp2", "a.tga", "a.exr", "a.dng?b=1"]) {
        const file = "https://example.com/f/" + name + from
        assert.equal(run(page, `<a href="/f/${name}"><b id=x>Here</b></a><video src="/film.mp4"></video>`, "#x"), file)
        assert.equal(run(page, `<object data="/f/${name}" id=x>`, "#x"), file)
    }
    // A company can be named like a drawing, and then the link has its logo in it.
    assert.equal(run(page, `<a href="/companies/character.ai"><img id=x src="/logo.jpg" width=200 height=200></a>`, "#x"), "https://example.com/logo.jpg" + from)
    for (const name of ["page.html", "logo.ai/", "a.pdf.html", "?a=b.pdf"]) assert.equal(run(page, `<a id=x href="/f/${name}">Here</a>`, "#x"), "")
    // The small copy goes along with what it was made from. A sound's cover and the front page of a document are pictures. A sign isn't.
    const shown = (name, size = 300) => run(page, `<a href="/f/${name}"><img id=x src="/small.jpg" width=${size} height=${size}></a>`, "#x")
    assert.equal(shown("layers.psd"), "https://example.com/f/layers.psd" + from + "&grabbit-image=" + encodeURIComponent("https://example.com/small.jpg"))
    for (const name of ["sound.caf", "song.mid", "text.pdf"]) assert.equal(shown(name), "https://example.com/small.jpg" + from)
    assert.match(shown("text.pdf", 48), /^https:\/\/example\.com\/f\/text\.pdf#/)
    assert.equal(run(page, `<iframe id=x src="/f/text.pdf#page=2"></iframe>`, "#x"), "https://example.com/f/text.pdf" + from)
    // Chrome's own reader takes the pointer with it. With two of them there is no telling.
    const nowhere = html => run(page, html, null), reader = `<embed src="/f/text.pdf" width=600 height=400>`
    assert.deepEqual([reader, reader + reader, "", `<iframe src="/f/page.html"></iframe>`, reader.replace("600", "9").replace("400", "9")].map(nowhere), ["https://example.com/f/text.pdf" + from, "", "", "", ""])
    // The pictures on the page are still that, and not what they lead to.
    const all = html => { const { window } = new JSDOM(html, { url: page }); return resolve(sites, window.location, window.document, null, true).links.map(link => link.split("#")[0]) }
    assert.deepEqual(all(["layers.psd", "text.pdf", "film.mkv", "song.mid"].map((name, n) => `<a href="/f/${name}"><img src="/${n}.jpg" width=300 height=300></a>`).join("")), [0, 1, 2, 3].map(n => `https://example.com/${n}.jpg`))
    assert.match(run(page, `<audio id=x controls src="data:audio/wav;base64,UklGRg=="></audio>`, "#x"), /^data:audio\/wav;base64,UklGRg==#/)
})

test("Any site: the tracks a page lists among its own elements, by the row, the player or the wave under the pointer", () => {
    const at = "https://archive.org/details/album", files = "https://archive.org/download/album/"
    const track = (name, file) => `<div itemprop="hasPart" itemscope itemtype="http://schema.org/AudioObject"><meta itemprop="name" content="${name}">
        ${[".ogg", "_64kb.mp3", ".mp3"].map(end => `<link itemprop="associatedMedia" href="${files}${file}${end}">`).join("")}</div>`
    const row = (name, id) => `<button class="track"><span id="${id}">${name}</span> <span>08:26</span></button>`
    const find = (tracks, id) => {
        const dom = new JSDOM(`<div itemscope itemtype="http://schema.org/AudioObject"><meta itemprop="name" content="The album">${tracks}<play-av></play-av></div>`, { url: at })
        const { document, location } = dom.window, root = document.querySelector("play-av").attachShadow({ mode: "open" })
        root.innerHTML = `<div class="pill"><h2>Keyboard shortcuts</h2><div class="bar"><b id="play"></b></div><audio src="${files}two_64kb.mp3"></audio><div id="waveformer"><img id="wave" src="${files}two.png" width="400" height="60"></div></div>
            <div class="list">${row("First", "a")}${row("Second", "b")}</div>`
        return resolve(sites, location, document, root.getElementById(id))
    }
    const both = track("First", "one") + track("Second", "two"), says = (file, name) => files + file + ".mp3#grabbit-from=" + encodeURIComponent(at) + "&grabbit-name=" + name
    assert.equal(find(both, "a"), says("one", "First"))
    assert.equal(find(both, "b"), says("two", "Second"))
    assert.equal(find(both, "play"), says("two", "Second"))  // What the player has loaded.
    assert.equal(find(both, "wave"), says("two", "Second"))
    assert.equal(find(track("Other", "nine") + track("More", "ten"), "a"), "")  // The page's list is about something else.
})

test("Any site: drawings come after pictures, and icons on known sites are left alone", () => {
    const page = "https://example.com/about", icon = `<svg id=x width="80" height="80"><path d="M0 0h9"/></svg>`
    assert.match(run(page, `<div><a href="/home">${icon}</a></div>`, "a"), /^data:/)
    assert.match(run(page, `<button>${icon}</button>`, "button"), /^data:/)
    // An arrow on top of a background picture.
    const over = run(page, `<div style="background-image:url(/big.jpg)"><button>${icon}</button></div>`, "#x")
    assert.match(over, /^https:\/\/example\.com\/big\.jpg#/)
    assert.equal(run(page, icon.replaceAll("80", "16"), "#x"), "")
    assert.equal(run("https://www.instagram.com/", icon, "#x"), "")
})

test("Any site: drawings as files and in the link itself, and sound", () => {
    const page = "https://example.com/a", from = "#grabbit-from=" + encodeURIComponent(page)
    assert.equal(run(page, `<img id=x src="/logo.svg" width="40" height="40">`, "#x"), "https://example.com/logo.svg" + from)
    assert.equal(run(page, `<object id=x data="/logo.svg"></object>`, "#x"), "https://example.com/logo.svg" + from)
    assert.equal(run(page, `<img id=x src="data:image/svg+xml,<svg fill='%23f00'><path/></svg>" width="40">`, "#x"),
        "data:image/svg+xml,<svg fill='%23f00'><path/></svg>" + from)
    assert.equal(run(page, `<img id=x src="data:image/png;base64,AAAA" width="400">`, "#x"), "")
    assert.equal(run(page, `<audio id=x src="/a.mp3"></audio>`, "#x"), "https://example.com/a.mp3" + from)
    assert.equal(run(page, `<a id=x href="/a.flac">Listen</a>`, "#x"), "https://example.com/a.flac" + from)
    // The cover, not the song it links to.
    assert.equal(run(page, `<a href="/a.mp3"><img id=x src="/cover.jpg"></a>`, "#x"), "https://example.com/cover.jpg" + from)
    assert.equal(run(page, `<a id=x href="/a.heic">Original</a>`, "#x"), "https://example.com/a.heic" + from)
})

test("Any site: the sound of the small box around the pointer, and what it is called", () => {
    const name = text => "&grabbit-name=" + encodeURIComponent(text)
    const page = placed(`<div id=list>
        <div id=one><div id=player data-preview="https://cdn.example.net/1489-lq.ogg" data-mp3="https://cdn.example.net/1489-lq.mp3">
            <img id=wave src="/shown/1489_wave_M.png"><svg id=svg><path id=line d="M0 0h9"/></svg><button id=play>Play</button></div><h2 id=title>Air whoosh</h2><p id=tag>Free</p></div>
        <div id=two><a id=other href="/sfx/2">Jet</a><audio src="/2.mp3"></audio><a id=file href="/2.wav">Download</a></div>
        <div id=three><img id=cover src="/cover.jpg"><span id=artist title="Someone"></span><a id=song href="/song/3">Third</a></div></div>
        <script type="application/ld+json">{"@graph": [{"@type": "ListItem", "item": {"@type": "AudioObject", "name": "The third", "url": "/song/3", "contentUrl": "https://cdn.example.net/3.mp3"}}]}</script>`,
        { list: [0, 0, 900, 900], one: [0, 0, 900, 200], player: [0, 0, 900, 100], wave: [0, 0, 600, 90], svg: [600, 0, 200, 90], play: [820, 20, 50, 50],
          title: [0, 110, 400, 30], tag: [0, 150, 90, 20], two: [0, 200, 900, 60], other: [0, 200, 90, 20], file: [800, 200, 90, 20],
          three: [0, 300, 900, 200], cover: [0, 300, 190, 190], artist: [200, 300, 90, 20], song: [200, 330, 90, 20] })
    for (const id of ["wave", "line", "play", "title", "tag"]) {
        assert.equal(page.at(id), "https://cdn.example.net/1489-lq.mp3" + FROM + name("Air whoosh"), id)
    }
    // The file that hasn't been squeezed, whichever the page plays.
    assert.equal(page.at("other"), "https://example.com/2.wav" + FROM + name("Jet"))
    // Only named for search engines. A cover is a picture like any other.
    for (const id of ["song", "artist"]) assert.equal(page.at(id), "https://cdn.example.net/3.mp3" + FROM + name("The third"), id)
    assert.equal(page.at("cover"), "https://example.com/cover.jpg" + FROM)
    // Between them there is no telling which.
    assert.equal(page.at("list"), "")
})

test("Any site: a sound in what the page has written down for its player", () => {
    // Free Music Archive.
    const track = (id, file) => `<div id=${id} data-track-info='{"title":"Song ${id}","playbackUrl":"https:\\/\\/example.com\\/track\\/${id}\\/stream","fileUrl":"https:\\/\\/files.example.com\\/${file}"}'><button id=play-${id} title="Play"><svg id=arrow-${id}><path d="M0 0h9"></path></svg></button><a id=name-${id} href="/${id}">Song ${id}</a></div>`
    const page = placed(track("one", "a1.mp3") + track("two", "b2.mp3") + track("film", "c3.mp4"),
        { one: [0, 0, 800, 64], "play-one": [10, 10, 32, 32], "arrow-one": [10, 10, 32, 32], two: [0, 70, 800, 64], "play-two": [10, 80, 32, 32], film: [0, 140, 800, 64], "name-film": [60, 150, 90, 20] })
    for (const id of ["one", "play-one", "arrow-one", "name-one"]) assert.equal(page.at(id), "https://files.example.com/a1.mp3" + FROM + "&grabbit-name=Song%20one", id)
    assert.equal(page.at("play-two"), "https://files.example.com/b2.mp3" + FROM + "&grabbit-name=Song%20two")
    assert.equal(page.at("name-film"), "")
})

test("Any site: the page about one sound, pointed at in its player", () => {
    const html = `<div class=waveformBox><canvas id=wave></canvas></div><article><p id=text>About it</p></article>
        <script type="application/ld+json">{"@type": "AudioObject", "name": "Whoosh", "contentUrl": "https://cdn.example.net/a.mp3"}</script>`
    assert.equal(run(PAGE, html, "#wave"), "https://cdn.example.net/a.mp3" + FROM + "&grabbit-name=Whoosh")
    assert.equal(run(PAGE, html, "#text"), "")
    for (const [link, full] of [["/a.mp3", "https://example.com/a.mp3"], ["http://cdn.example.net/a.mp3", "https://cdn.example.net/a.mp3"]]) {
        assert.equal(run(PAGE, html.replace("https://cdn.example.net/a.mp3", link), "#wave"), full + FROM + "&grabbit-name=Whoosh", link)
    }
    // Its name can be in the tags for previews.
    const tags = `<meta property="og:title" content="Rain"><meta property="og:audio" content="https://cdn.example.net/b.mp3">
        <div class=player data-mp3="https://cdn.example.net/b.mp3"><canvas id=wave></canvas></div>`
    assert.equal(run(PAGE, tags, "#wave"), "https://cdn.example.net/b.mp3" + FROM + "&grabbit-name=Rain")
})

test("Bluesky and Mastodon: the post under the pointer in a feed", () => {
    const bsky = `<div data-testid="feedItem-by-a.com"><div id=x></div><a href="/profile/a.com/post/3n5ekvkhdz42s">2h</a></div>`
    assert.equal(run("https://bsky.app/", bsky, "#x"), "https://bsky.app/profile/a.com/post/3n5ekvkhdz42s")
    const toot = `<div class="status"><div id=x></div><a class="status__relative-time" href="/@b@c.org/117836567239385294">2h</a></div>`
    assert.equal(run("https://mastodon.social/home", toot, "#x"), "https://mastodon.social/@b@c.org/117836567239385294")
    // Newer Mastodon. The post it quotes is another post.
    const fresh = `<article><a class="_comp_status_header__date" href="/@b/117836567239385294">2h</a><img id=x src="/1.jpg">
        <article><a class="_comp_status_header__date" href="/@q/117836567239385111">3h</a><img id=y src="/2.jpg"></article></article>`
    assert.equal(run("https://mastodon.social/explore", fresh, "#x"), "https://mastodon.social/@b/117836567239385294")
    assert.equal(run("https://mastodon.social/explore", fresh, "#y"), "https://mastodon.social/@q/117836567239385111")
})

test("Flickr: the picture under the pointer, and the larger one the browser shows", () => {
    const feed = `<div class="photo-list-photo-view"><img id=x src="//live.staticflickr.com/1/55706818220_ab_n.jpg">
        <a class="overlay" href="/photos/nasahqphoto/55706818220/in/photostream/"></a><a href="/photos/nasahqphoto/">by NASA</a></div>
        <div class="photo-list-photo-view"><img id=y><a class="overlay" href="/photos/15014093@N08/55730297409/"></a></div>`
    assert.equal(run("https://www.flickr.com/explore", feed, "#x"), "https://www.flickr.com/photos/nasahqphoto/55706818220/")
    assert.equal(run("https://www.flickr.com/explore", feed, "#y"), "https://www.flickr.com/photos/15014093@N08/55730297409/")
    const url = "https://www.flickr.com/photos/nasahqphoto/55706818220/"
    const shown = size => {
        const { window } = new JSDOM("<img id=x>", { url }), img = window.document.querySelector("#x")
        Object.defineProperty(img, "currentSrc", { value: `https://live.staticflickr.com/1/55706818220_ab_${size}.jpg` })
        return resolve(sites, window.location, window.document, img)
    }
    assert.equal(shown("b"), url)
    assert.equal(shown("3k"), url + "#grabbit-from=" + encodeURIComponent(url) + "&grabbit-image="
        + encodeURIComponent("https://live.staticflickr.com/1/55706818220_ab_3k.jpg"))
})

test("Tumblr: the post you see, in the dashboard, in a blog and in a reblog", () => {
    const home = `<div data-id="836268728316559360"><article><a href="https://maker.tumblr.com/post/1111111111">maker</a><img id=x>
        <a aria-label="Permalink" href="https://www.tumblr.com/nasa/836268728316559360/title">1h</a></article></div>`
    assert.equal(run("https://www.tumblr.com/dashboard", home, "#x"), "https://www.tumblr.com/nasa/836268728316559360")
    // The label is in the language of the page. Then the only post on the same site counts.
    assert.equal(run("https://www.tumblr.com/dashboard", home.replace("Permalink", "Permalenke"), "#x"), "https://www.tumblr.com/nasa/836268728316559360")
    // Blogs look how their owners want. Many only have the number of the post in its id.
    const blog = `<div id="post-836268728316559360"><img id=x><a href="https://maker.tumblr.com/post/1111111111">via maker</a></div>
        <div class="post"><img id=y><a href="https://maker.tumblr.com/post/1111111111">via maker</a><a href="/post/836716196088905728/title">2h</a></div>`
    assert.equal(run("https://nasa.tumblr.com/", blog, "#x"), "https://nasa.tumblr.com/post/836268728316559360")
    assert.equal(run("https://nasa.tumblr.com/", blog, "#y"), "https://nasa.tumblr.com/post/836716196088905728")
})

test("Tumblr: a blog with an address of its own", () => {
    const blog = `<link rel="alternate" href="android-app://com.tumblr/tumblr/x-callback-url/blog?blogName=nevver">
        <div class="post"><img id=x src="https://64.media.tumblr.com/a.jpg"><a href="/post/837180140905775104/title">2h</a></div>`
    assert.equal(run("https://thisisnthappiness.com/", blog, "#x"), "https://nevver.tumblr.com/post/837180140905775104")
    assert.equal(run("https://thisisnthappiness.com/post/837180140905775104/title", blog.replace("<a ", "<b "), "#x"), "https://nevver.tumblr.com/post/837180140905775104")
    // The same page without the tag is any site.
    assert.match(run("https://thisisnthappiness.com/", blog.replace("com.tumblr/", "com.other/"), "#x"), /^https:\/\/64\.media\.tumblr\.com\/a\.jpg#/)
    // Tumblr's own pages for a blog have the tag too, and links there are what they say.
    const own = blog.replace("/post/837180140905775104", "/nevver/837180140905775104")
    assert.equal(run("https://www.tumblr.com/nevver", own, "#x"), "https://www.tumblr.com/nevver/837180140905775104")
})

test("Tumblr: a video from YouTube in a post", () => {
    const video = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    const post = `<article><p id=text>Words</p><div id=box><iframe id=film src="https://www.tumblr.com/svc/embed/inline/${encodeURIComponent(video)}#embed-1"></iframe></div>
        <a aria-label="Permalink" href="/nasa/836716196088905728">1h</a></article>`
    const link = "https://www.tumblr.com/nasa/836716196088905728"
    assert.equal(run("https://www.tumblr.com/nasa", post, "#film"), video)
    assert.equal(run("https://www.tumblr.com/nasa", post, "#text"), link)
    // Around it: the post, and the extension asks the frame whether the pointer was in it.
    assert.equal(run("https://www.tumblr.com/nasa", post, "#box"), link + "#grabbit-from=" + encodeURIComponent("https://www.tumblr.com/nasa") + "&grabbit-frame")
})

test("Any site: an arrow on a video is part of it, a logo on a picture is a drawing", () => {
    const page = placed(`<div><video id=film src="/film.mp4"></video><svg id=play><path id=arrow d="M0 0h9"/></svg></div>
        <div><img id=photo src="/photo.jpg"><svg id=logo><path id=letter d="M0 0h9"/></svg></div>
        <div><img id=hero src="/hero.jpg"><svg id=waves><path id=wave d="M0 0h9"/></svg></div>`,
        { film: [0, 0, 600, 400], play: [260, 160, 80, 80], photo: [0, 500, 600, 400], logo: [20, 520, 120, 40],
          hero: [0, 1000, 600, 400], waves: [0, 1000, 600, 300] })
    assert.equal(page.at("arrow"), "https://example.com/film.mp4" + FROM)
    assert.match(page.at("letter"), /^data:/)
    assert.match(page.at("logo"), /^data:/)
    assert.equal(page.at("waves"), "https://example.com/hero.jpg" + FROM)
})

// A page with videos in pieces: where they lie, how long they are, and what the browser has loaded.
function playing(html, videos, loaded = [], script = "") {
    const dom = new JSDOM(html, { url: PAGE, runScripts: "outside-only" })
    const { document, location } = dom.window
    const place = (id, [left, top, width, height]) => {
        document.getElementById(id).getBoundingClientRect = () => ({ left, top, width, height, right: left + width, bottom: top + height })
    }
    for (const [id, { box, seconds, time = 1, key = null }] of Object.entries(videos)) {
        const e = document.getElementById(id)
        if (seconds !== undefined) Object.defineProperties(e, { duration: { value: seconds }, currentTime: { value: time }, mediaKeys: { value: key } })
        if (box) place(id, box)
    }
    dom.window.performance.getEntriesByType = () => loaded.map(e => e.name ? e : { name: e })
    if (script) dom.window.eval(script)
    const at = id => resolve(sites, location, document, document.getElementById(id))
    const streams = link => [...link.matchAll(/&grabbit-stream=([^&]*)/g)].map(m => decodeURIComponent(m[1]))
    return { dom, at, streams }
}
const BOX = { box: [0, 0, 800, 450], seconds: 38.2 }

test("Any site: a video in pieces brings along the lists the page loaded, and its length", () => {
    const html = `<video id=x src="blob:https://example.com/1"></video><script type="application/json">{"u":"https:\\/\\/cdn.example.com\\/other.m3u8?a=1\\u0026b=2"}</script>`
    const page = playing(html, { x: BOX }, ["https://cdn.example.com/film.m3u8/piece-1.ts", "https://cdn.example.com/a.mpd?t=1",
        "https://count.example.com/ping?video=https%3A%2F%2Fcdn.example.com%2Ffilm.m3u8", "http://cdn.example.com/old.m3u8", "https://cdn.example.com/app.js"])
    const link = page.at("x")
    assert.ok(link.startsWith(PAGE + FROM + "&grabbit-length=38.20&grabbit-stream="), link)
    // The newest first. A piece names its list, and a counter that mentions a list isn't one.
    assert.deepEqual(page.streams(link), ["https://cdn.example.com/a.mpd?t=1", "https://cdn.example.com/film.m3u8", "https://cdn.example.com/other.m3u8?a=1&b=2"])
    assert.ok(!link.includes("&grabbit-more"))
})

test("Any site: a list whose address doesn't say so, and a player that gets one whole file in parts", () => {
    const html = `<video id=x src="blob:https://example.com/1"></video>`, cdn = "https://cdn.example.com/", get = (name, contentType = "", initiatorType = "fetch") => ({ name: cdn + name, contentType, initiatorType })
    const at = (...loaded) => { const page = playing(html, { x: BOX }, loaded), link = page.at("x"); return page.streams(link).join() || link.split("&")[0] }
    assert.equal(at(get("play/8?t=1", "application/vnd.apple.mpegurl"), get("play/9", "video/mp4")), cdn + "play/8?t=1")
    assert.equal(at(get("play/8", "application/dash+xml")), cdn + "play/8")
    const film = get("film.mp4?s=1"), none = PAGE + FROM
    assert.equal(at(film, film, film), cdn + "film.mp4?s=1" + FROM)
    // Once can be the first of many parts. Two are perhaps a picture and a sound, or another film, also when the address of one
    // doesn't say so, or the browser has stopped counting: then it's an earlier film. And a picture that moves in a list is no player's.
    for (const loaded of [[film], [film, film, get("sound.m4a")], [film, film, get("b.mp4"), get("b.mp4")], [film, film, get("play/9", "video/mp4")], [film, film, ...Array.from({ length: 250 }, (_, i) => get(i + ".js"))], [get("1.m4s"), get("1.m4s")], [get("film.mp4", "", "video"), get("film.mp4", "", "video")]]) assert.equal(at(...loaded), none)
    // A list goes first, and a locked one is only that.
    assert.equal(at(film, film, get("a.m3u8")), cdn + "a.m3u8")
    const locked = playing(html, { x: { ...BOX, key: {} } }, [film, film])
    assert.match(locked.at("x"), /&grabbit-locked/)
})

test("Any site: the address of a list ends where the quote does, also in an attribute", () => {
    // Players are often told what to play in an attribute, and there the page has &quot; for a quote.
    const lists = ["https://cdn.example.com/one.m3u8?key=1&id=2", "https://cdn.example.com/two.m3u8"]
    const told = JSON.stringify({ sources: lists.map(src => ({ src, duration: "PT1M", title: "Film" })) }).replaceAll("&", "&amp;").replaceAll('"', "&quot;")
    const page = playing(`<div data-setup="${told}"><video id=x src="blob:https://example.com/1"></video></div>`, { x: BOX })
    assert.deepEqual(page.streams(page.at("x")), lists)
})

test("Any site: on a page that names many videos, the list that was loaded still comes along", () => {
    // A front page can name all the films in a row. Only 16 lists go along, and the one that plays must be one of them.
    const others = Array.from({ length: 40 }, (_, i) => `https://cdn.example.com/other-${i}.m3u8`)
    const row = `<div id=player><video id=x src="blob:https://example.com/1"></video></div><script type="application/json">${JSON.stringify(others)}</script>`
    const mine = "https://cdn.example.com/mine.m3u8", quality = "https://cdn.example.com/mine/720.m3u8"
    const page = playing(row, { x: BOX }, [mine, quality])
    assert.deepEqual(page.streams(page.at("x")), [quality, mine, ...others.slice(0, 14)])
    // What the player says it plays comes first, also when the page names it far down.
    const full = [mine, ...Array.from({ length: 249 }, (_, i) => `https://cdn.example.com/${i}.js`)]
    const script = `document.getElementById("player").player = { source: "${others[30]}" }`
    const told = playing(row, { x: BOX }, full, script)
    assert.deepEqual(told.streams(told.at("x")), [others[30], mine, ...others.slice(0, 14)])
})

test("Any site: a video that names its own list is told from others that are just as long", () => {
    // The last list loaded is most often the one being watched, but not for someone who goes back to an earlier film.
    const [one, two, last] = ["one.m3u8?key=1&id=2", "two.m3u8", "last.m3u8"].map(name => "https://cdn.example.com/" + name)
    const page = playing(`<video id=x data-hls="${one.replace("&", "&amp;")}" src="blob:https://example.com/1"></video>
        <x-player src="${two}" data-more='["${last}"]'><div><video id=y src="blob:https://example.com/2"></video></div></x-player>`,
        { x: BOX, y: { ...BOX, box: [0, 500, 800, 450] } }, [one, two, last])
    assert.deepEqual(page.streams(page.at("x")), [one, last, two])
    assert.deepEqual(page.streams(page.at("y")), [two, last, one])
})

test("Any site: a locked video says that it is locked, and brings no lists", () => {
    const film = `<video id=x src="blob:https://example.com/1"></video>`, lists = ["https://cdn.example.com/a.mpd"], locked = { ...BOX, key: {} }
    const link = PAGE + FROM + "&grabbit-locked"
    assert.equal(playing(film, { x: locked }, lists).at("x"), link)
    // Its buttons, and the still that was left in front of it.
    const player = playing(`<div>${film}<img id=still src="/still.jpg"><div id=buttons><button id=play>Play</button></div></div>`,
        { x: locked, still: { box: BOX.box }, buttons: { box: [0, 400, 800, 50] }, play: { box: [20, 410, 30, 30] } }, lists)
    for (const id of ["still", "buttons", "play"]) assert.equal(player.at(id), link, id)
    // In a list of videos, the page it links to is still the better answer.
    assert.equal(playing(`<a href="/watch/7">${film}</a>`, { x: locked }).at("x"), "https://example.com/watch/7")
    // What the page tells search engines about it is worth a try. The film page itself isn't a picture of it.
    const about = v => `<script type="application/ld+json">${JSON.stringify({ "@type": "VideoObject", ...v })}</script><div class=player>${film}</div>`
    assert.equal(playing(about({ contentUrl: "/films/one.mp4" }), { x: locked }).at("x"), "https://example.com/films/one.mp4" + FROM + "&grabbit-locked")
    assert.equal(playing(about({ duration: "PT38S" }), { x: locked }, lists).at("x"),
        PAGE + FROM + "&grabbit-length=38.00&grabbit-stream=" + encodeURIComponent(lists[0]) + "&grabbit-locked")
})

test("Any site: the player is asked when the browser didn't remember the list", () => {
    const html = `<div id=player><video id=x src="blob:https://example.com/1"></video></div>`
    const script = `document.getElementById("player").player = { get trap() { window.ran = true }, source: { url: "https://cdn.example.com/mine.m3u8" } }`
    const page = playing(html, { x: BOX }, [], script)
    const link = page.at("x")
    assert.deepEqual(page.streams(link), ["https://cdn.example.com/mine.m3u8"])
    assert.ok(link.endsWith("&grabbit-more"))
    assert.equal(page.dom.window.ran, undefined)  // Nothing in the page is run.
})

test("Any site: the video behind an advertisement, never the advertisement", () => {
    const html = `<div><video id=film src="blob:https://example.com/1"></video><video id=ad src="https://r1.gvt1.com/videoplayback/1"></video>
        <iframe id=frame src="https://imasdk.googleapis.com/js/core/bridge3.html"></iframe></div>`
    const page = playing(html, { film: BOX, ad: { box: [0, 0, 800, 450], seconds: 15 }, frame: { box: [0, 0, 800, 450] } }, ["https://cdn.example.com/film.m3u8"])
    for (const id of ["ad", "frame"]) assert.ok(page.at(id).startsWith(PAGE + FROM + "&grabbit-length=38.20&grabbit-stream="), id)
})

test("Any site: a playing video wins over its still and over the arrow on its button", () => {
    const html = `<div><video id=film src="/film.mp4"></video><img id=still src="/still.jpg"><button id=b><img id=arrow src="data:image/svg+xml,%3Csvg/%3E"></button><img id=logo src="/logo.png"></div>`
    const boxes = time => ({ film: { ...BOX, time }, still: { box: [0, 0, 800, 450] }, arrow: { box: [370, 195, 60, 60] }, b: { box: [370, 195, 60, 60] }, logo: { box: [20, 20, 120, 80] } })
    const page = playing(html, boxes(3))
    assert.equal(page.at("still"), "https://example.com/film.mp4" + FROM)
    assert.equal(page.at("arrow"), "https://example.com/film.mp4" + FROM)
    assert.equal(page.at("logo"), "https://example.com/logo.png" + FROM)
    assert.equal(playing(html, boxes(0)).at("still"), "https://example.com/still.jpg" + FROM)  // Not started.
})

test("Any site: an arrow that is a picture itself isn't what was pointed at", () => {
    const arrows = [
        `<img id=x src="/images/bigplay.png">`,
        `<img id=x src="/1.png" alt="Spill av">`,
        `<button aria-label="Play video"><img id=x src="/2.png"></button>`,
        `<a href="/film" class="btn-play"><img id=x src="/3.png"></a>`,
        `<div id=x style="background: url(/icons/play-button.svg) no-repeat"></div>`,
    ]
    for (const arrow of arrows) {
        // On top of the still, on top of the video, and on top of a background.
        const boxes = { x: [260, 160, 80, 80], under: [0, 0, 600, 400] }
        const still = placed(`<div><img id=under src="/still.jpg">${arrow}</div>`, boxes)
        assert.equal(still.at("x"), "https://example.com/still.jpg" + FROM, arrow)
        const film = placed(`<div><video id=under src="/film.mp4"></video>${arrow}</div>`, boxes)
        assert.equal(film.at("x"), "https://example.com/film.mp4" + FROM, arrow)
        const behind = placed(`<div id=under style="background: url(/hero.jpg) center / cover">${arrow}</div>`, boxes)
        assert.equal(behind.at("x"), "https://example.com/hero.jpg" + FROM, arrow)
        // Alone it is a picture like any other.
        assert.match(placed(`<div>${arrow}</div>`, { x: [260, 160, 80, 80] }).at("x"), /^https:\/\/example\.com\/.*#grabbit-from=/, arrow)
    }
    // A picture of a play, and a large one.
    for (const [name, box] of [["displays", [0, 0, 200, 200]], ["play", [0, 0, 600, 400]]]) {
        const page = placed(`<div><img id=under src="/still.jpg"><img id=x src="/${name}.jpg"></div>`, { x: box, under: [0, 0, 600, 400] })
        assert.equal(page.at("x"), `https://example.com/${name}.jpg` + FROM)
    }
})

test("Any site: the play button of a player built from web components", () => {
    const page = playing(`<div id=player></div>`, { player: { box: [0, 0, 800, 450] } })
    const { document } = page.dom.window, host = document.getElementById("player")
    const shadow = host.attachShadow({ mode: "open" })
    shadow.innerHTML = `<div><video src="/film.mp4"></video></div><button><svg width="60" height="60"><path d="M0 0"/></svg></button>`
    const box = (e, left, top, width, height) => { e.getBoundingClientRect = () => ({ left, top, width, height, right: left + width, bottom: top + height }) }
    box(shadow.querySelector("video"), 0, 0, 800, 450)
    for (const e of shadow.querySelectorAll("button, svg")) box(e, 370, 195, 60, 60)
    const plain = shadow.querySelectorAll.bind(shadow)  // jsdom has no pointer.
    shadow.querySelectorAll = s => plain(s === ":hover:not(x-none)" ? "svg" : s)
    assert.equal(page.at("player"), "https://example.com/film.mp4" + FROM)
})

function wholePage(url, html, sizes = {}) {
    const { window } = new JSDOM(html, { url })
    for (const [id, [width, height]] of Object.entries(sizes)) {
        window.document.getElementById(id).getBoundingClientRect = () => ({ left: 0, top: 0, width, height, right: width, bottom: height })
    }
    return resolve(sites, window.location, window.document, null, true)
}

const GALLERY = `<title>Birds</title>
    <img src="/logo.png" width="40" height="40">
    <img id=a src="/a.jpg" width="600" srcset="/a-300.jpg 300w, /a-2000.jpg 2000w">
    <a href="/full/b.jpg"><img src="/thumb/b.jpg" width="80" height="60"></a>
    <a href="/story"><img src="/c.webp" width="300"></a>
    <img src="/a.jpg" width="600" srcset="/a-300.jpg 300w, /a-2000.jpg 2000w">
    <img src="data:image/gif;base64,AAAA" data-src="/lazy.jpg">
    <img src="/blank.gif" data-src="/lazy2.jpg" width="1" height="1">
    <a href="/film.mp4"><img src="/still.jpg" width="400"></a>
    <div style="background-image: url(/hero.jpg)"></div>
    <img src="http://insecure.com/x.jpg" width="400">
    <video src="/clip.mp4" poster="/poster.jpg"></video><svg width="300" height="300"><path d="M0 0h9"/></svg>`

test("The whole page: every picture once, at its largest, without icons, videos and drawings", () => {
    const { title, links } = wholePage("https://example.com/birds", GALLERY)
    assert.equal(title, "Birds")
    assert.deepEqual([...links], ["a-2000.jpg", "full/b.jpg#https://example.com/thumb/b.jpg", "c.webp", "lazy.jpg",
        "lazy2.jpg", "still.jpg", "hero.jpg"].map(p => "https://example.com/" + p).concat("https://insecure.com/x.jpg"))
})

const GOOGLE = `<script>x=[1,[0,"aB_1-x",["https://encrypted-tbn0.gstatic.com/images?q\\u003dtbn:A\\u0026s",168,300],["https://a.example/one.jpg?w\\u003d9",1080,1920],null]]</script>
    <div data-docid="aB_1-x" data-lpage="https://a.example/post"><a id=hovered href="/imgres?q=x&amp;imgurl=https%3A%2F%2Fa.example%2Fone.jpg%3Fw%3D9&amp;imgrefurl=https%3A%2F%2Fa.example%2Fpost%23top">
        <img id=one src="https://encrypted-tbn0.gstatic.com/images?q=tbn:A"></a><a id=title href="https://a.example/post">One</a></div>
    <div data-docid="aB_1-x" data-lpage="https://a.example/post"><img id=early src="data:image/jpeg;base64,AA"></div>
    <div data-docid="later"><img id=later src="https://encrypted-tbn0.gstatic.com/images?q=tbn:B"></div>`
const about = (murl, purl) => JSON.stringify({ murl, purl }).replace(/"/g, "&quot;")
const BING = `<div class=imgpt><a class=iusc m="${about("http://b.example/two.jpg", "https://b.example/")}"><img id=two src="https://th.bing.com/th/id/1"></a><p id=text>Two</p></div>
    <a class=iusc m="broken"><img id=broken src="https://th.bing.com/th/id/2"></a>`

test("Wikipedia: the widest copy that isn't blown up", () => {
    const thumb = "https://thumb.wikimedia.org/wikipedia/commons/thumb/4/46/Fjord_330px-1.jpg/", page = "https://en.wikipedia.org/wiki/Fjord"
    const picture = (wide, link = thumb + "330px-Fjord_330px-1.jpg?utm_source=x", more = "") => run(page,
        `<a href="/wiki/File:Fjord_330px-1.jpg"><img id=x width=330 src="${link}" ${more} ${wide ? `data-file-width=${wide}` : ""}></a>`, "#x")
        .match(/^https:\/\/en\.wikipedia\.org\/wiki\/File:.+&grabbit-image=(.+)$/).slice(1).map(decodeURIComponent)[0]
    assert.equal(picture(7193), thumb + "3840px-Fjord_330px-1.jpg")
    assert.equal(picture(3839), thumb + "1920px-Fjord_330px-1.jpg")
    assert.equal(picture(1000, undefined, `srcset="${thumb}500px-Fjord_330px-1.jpg?utm_source=x 2x"`), thumb + "960px-Fjord_330px-1.jpg")
    // As small as this, or it doesn't say. The original itself is as wide as it gets, and a drawing isn't made of dots.
    for (const [wide, link] of [[400, thumb + "330px-Fjord_330px-1.jpg"], [0, thumb + "330px-Fjord_330px-1.jpg"], [7193, thumb + "3840px-Fjord_330px-1.jpg"],
        [7193, "https://upload.wikimedia.org/wikipedia/commons/4/46/Fjord.jpg"], [7193, "https://thumb.wikimedia.org/wikipedia/commons/thumb/2/22/G.svg/120px-G.svg.png"]])
        assert.equal(picture(wide, link), link)
})

test("A picture is a picture, also when its link doesn't say so", () => {
    const page = "https://example.com/a", from = "#grabbit-from=" + encodeURIComponent(page)
    const say = link => run(page, `<img id=x width=300 src="${link}">`, "#x")
    for (const link of ["https://cdn.example.com/i/8f3a", "https://cdn.example.com/show.php?id=3", "https://cdn.example.com/a.jpg/w300"])
        assert.equal(say(link), link + from + "&grabbit-picture")
    for (const link of ["https://cdn.example.com/a.jpg", "https://cdn.example.com/a.PNG?w=300"]) assert.equal(say(link), link + from)
    assert.equal(run(page, `<div id=x style="background-image: url(https://cdn.example.com/i/8f3a)"></div>`, "#x"), "https://cdn.example.com/i/8f3a" + from + "&grabbit-picture")
    // A link to another page says nothing about what it holds.
    assert.equal(run(page, `<a href="https://other.example/b"><img id=x width=300 src="https://cdn.example.com/i/8f3a"></a>`, "#x"), "https://cdn.example.com/i/8f3a" + from + "&grabbit-picture")
})

test("Wikipedia: a film or a sound leads to the page about it", () => {
    const page = "https://en.wikipedia.org/wiki/Theora"
    for (const file of ["Bird.ogv", "Bird.webm", "Bird.avi", "Bird.mpeg", "Bell.ogg"])
        assert.equal(run(page, `<span><video poster="https://upload.wikimedia.org/a.jpg"></video><a href="/wiki/File:${file}"><span id=x></span></a></span>`, "#x"),
            `https://en.wikipedia.org/wiki/File:${file}#grabbit-from=${encodeURIComponent(page)}`, file)
})

test("Picture searches: where the picture is, not the small copy", () => {
    const google = "https://www.google.com/search?q=x&udm=2", bing = "https://www.bing.com/images/search?q=x"
    const one = "https://a.example/one.jpg?w=9#grabbit-from=https%3A%2F%2Fa.example%2Fpost"
    for (const at of ["#one", "#title", "#early"]) assert.equal(run(google, GOOGLE, at), one, at)
    // Google didn't say where this one is.
    assert.match(run(google, GOOGLE, "#later"), /^https:\/\/encrypted-tbn0/)
    for (const at of ["#two", "#text"]) assert.equal(run(bing, BING, at), "https://b.example/two.jpg#grabbit-from=https%3A%2F%2Fb.example%2F")
    assert.match(run(bing, BING, "#broken"), /^https:\/\/th\.bing\.com/)
    // Only the open one is known.
    const duck = "https://duckduckgo.com/?q=x&iai=https%3A%2F%2Fc.example%2Fthree.jpg"
    assert.match(run(duck, "<aside><div id=x></div></aside>", "#x"), /^https:\/\/c\.example\/three\.jpg#grabbit-from=/)
    assert.equal(run(duck, "<figure><div id=x></div></figure>", "#x"), "")
    // The same on any other site is only a page.
    assert.match(run("https://example.com/", GOOGLE, "#one"), /^https:\/\/encrypted-tbn0/)
})

test("The whole page: a picture search gives the pictures it found", () => {
    assert.deepEqual(wholePage("https://www.google.com/search?q=x&udm=2", GOOGLE).links, ["https://a.example/one.jpg?w=9"])
    assert.deepEqual(wholePage("https://www.bing.com/images/search?q=x", BING).links, ["https://b.example/two.jpg"])
})

test("Format: the largest one that the page has an address for", () => {
    // Every size has a signature of its own, so another one can't be made up.
    const id = "0b7f8be8-1111-4222-8333-944455556666", other = "46fc5613-1111-4222-8333-944455556666"
    const link = (crop, size, kind, sign, of = id) => `https://format.creatorcdn.com/3804d2ad-10ae-4bf2-8ecd-6340653e8c88/0/0/0/${crop},${size}/0-0-0/${of}/1/${kind}/Low+tide.jpg?fjkss=exp=2114~hmac=${sign}`
    const whole = "0,0,3520,2514", viewer = link(whole, "1680,1200", 1, "aa"), large = link(whole, "2500,2514", 1, "bb")
    const data = `<script>x={"image_url_2500x0":"${large.replace(/\//g, "\\/")}","image_url_4000x90":"${link(whole, "4000,90", 1, "cc")}",
        "image_url_3000x100":"${link(whole, "3000,100", 4, "dd")}","image_url_3520x0":"${link(whole, "3520,2514", 1, "ee", other)}"}</script>`
    const at = html => run("https://tara.example/low-tide", html, "#x").split("#")[0]
    assert.equal(at(`<img id=x width=800 src="${viewer}">${data}`), large)
    assert.equal(at(`<a href="${viewer}"><img id=x width=300 src="${link(whole, "300,300", 4, "ff")}"></a>${data}`), large)
    assert.equal(at(`<div id=x style="background-image:url('${viewer}')"></div>${data}`), large)
    // A part of it, from a list of projects, is made from the same upload.
    assert.equal(at(`<img id=x width=300 src="${link("503,0,3016,2513", "800,800", 2, "ab")}">${data}`), large)
    // Nothing larger here, or it is the largest already.
    assert.equal(at(`<img id=x width=800 src="${viewer}">`), viewer)
    assert.equal(at(`<img id=x width=800 src="${large}"><img src="${viewer}">`), large)
    assert.deepEqual(wholePage("https://tara.example/", `<img width=800 src="${viewer}">${data}`).links, [large])
})

test("The whole page: the size left open in the address of a picture that isn't shown yet", () => {
    const shop = img => wholePage("https://shop.example/", img).links
    const lazy = "<img class=lazyload data-src='//shop.example/cdn/shop/files/chair_{width}x.jpg?v=1' data-widths='[180, 370, 1512, 900]' width=300>"
    assert.deepEqual(shop(lazy), ["https://shop.example/cdn/shop/files/chair_1512x.jpg?v=1"])
    assert.deepEqual(shop("<img data-src='/a_{width}x{height}.jpg' width=300>"), ["https://shop.example/a_2048x.jpg"])
    assert.deepEqual(shop("<img data-lazy-src='/a.jpg?w=%7Bwidth%7D&amp;v={version}' width=300>"), ["https://shop.example/a.jpg?w=2048&v={version}"])
    // Pointed at before it's there.
    assert.equal(run("https://shop.example/", lazy, "img").split("#")[0], "https://shop.example/cdn/shop/files/chair_1512x.jpg?v=1")
})

test("The whole page: a small background and one in a shadow root", () => {
    const { window } = new JSDOM("<div id=host></div><div id=small style='background-image:url(/dot.png)'></div>", { url: "https://example.com/" })
    window.document.getElementById("host").attachShadow({ mode: "open" }).innerHTML = "<img src='/inside.jpg' width='300'>"
    window.document.getElementById("small").getBoundingClientRect = () => ({ width: 20, height: 20 })
    assert.deepEqual([...resolve(sites, window.location, window.document, null, true).links], ["https://example.com/inside.jpg"])
})

test("The whole page: what a hidden button or menu has behind it is an icon, and a hidden slide is a picture", () => {
    const { window } = new JSDOM(`<style>.cart { background-image: url(/cart.png) }</style><div class=cart></div><div class=cart id=shown></div>
        <div style="background-image: url(/slide-2.jpg)"></div>`, { url: "https://example.com/" })
    const all = () => [...resolve(sites, window.location, window.document, null, true).links]
    window.Element.prototype.checkVisibility = () => false  // As in a browser: these have no box.
    assert.deepEqual(all(), ["https://example.com/slide-2.jpg"])
    window.document.getElementById("shown").getBoundingClientRect = () => ({ width: 300, height: 200 })
    assert.deepEqual(all(), ["https://example.com/cart.png", "https://example.com/slide-2.jpg"])
})

test("The whole page: a slide that waits is a picture also when the page's own style says which", () => {
    // WordPress pages made with Divi have it so, and hide all the slides but one.
    const { window } = new JSDOM(`<style>.slide { background-size: cover } .two { background-image: url(/two.jpg) } .three { background-image: url(/three.jpg); height: 0 }
        .flag { background-image: url(/flag.png); width: 24px; height: 16px } .arrow { background-image: url(/arrow.png); background-size: contain }</style>
        <div class="slide two"></div><div class="slide three"></div><div class="slide flag"></div><div class=arrow></div>`, { url: "https://example.com/" })
    window.Element.prototype.checkVisibility = () => false
    assert.deepEqual([...resolve(sites, window.location, window.document, null, true).links], ["https://example.com/two.jpg", "https://example.com/three.jpg"])
})

test("The whole page: the tiny copy that waits under a picture isn't one more", () => {
    // Rijksmuseum has one 40 dots wide, stretched, and hides it when the real one has come.
    const { window } = new JSDOM(`<div><picture id=a class=hidden><img src="/a-40.webp"></picture><picture><img id=big src="/a-640.webp"></picture></div>
        <div><img id=b src="/b-40.webp"><img id=real src="/b-640.webp"></div>
        <div><img id=soon src="/e-40.webp"><img id=later src="/e-640.webp"></div>
        <div><img id=c src="/c-90.jpg"><img id=d src="/d-90.jpg"></div>`, { url: "https://example.com/" })
    const set = (e, box, dots) => {
        e.getBoundingClientRect = () => ({ left: box[0], top: box[1], width: box[2], height: box[3], right: box[0] + box[2], bottom: box[1] + box[3] })
        Object.defineProperties(e, { naturalWidth: { value: dots[0] }, naturalHeight: { value: dots[1] } })
    }
    const get = selector => window.document.querySelector(selector)
    set(get("#a img"), [0, 0, 0, 0], [40, 100]), set(get("#big"), [0, 0, 428, 585], [432, 1082])
    set(get("#b"), [0, 600, 428, 300], [40, 28]), set(get("#real"), [0, 600, 428, 300], [640, 448])
    set(get("#soon"), [0, 1200, 428, 300], [40, 28]), set(get("#later"), [0, 1200, 428, 300], [0, 0])  // Still on its way.
    // Two small ones side by side are what the page has.
    set(get("#c"), [0, 900, 200, 200], [90, 90]), set(get("#d"), [200, 900, 200, 200], [90, 90])
    assert.deepEqual([...resolve(sites, window.location, window.document, null, true).links], ["a-640.webp", "b-640.webp", "e-640.webp", "c-90.jpg", "d-90.jpg"].map(n => "https://example.com/" + n))
})

test("The whole page: a picture that waits for the pointer over another one isn't a tiny copy of it", () => {
    // Shops show a second picture of a thing then, and have only a few dots of it until it's needed.
    const { window } = new JSDOM(`<div><img src="/front.jpg"><img src="/back-40.jpg" data-src="/back.jpg"></div>
        <div><img src="/side.jpg"><img src="/sole-40.jpg" data-srcset="/sole-400.jpg 400w, /sole-900.jpg 900w"></div>`, { url: "https://example.com/" })
    for (const [n, e] of [...window.document.querySelectorAll("img")].entries()) {
        const top = n < 2 ? 0 : 500, wide = n % 2 ? 40 : 800
        e.getBoundingClientRect = () => ({ left: 0, top, width: 400, height: 400, right: 400, bottom: top + 400 })
        Object.defineProperties(e, { naturalWidth: { value: wide }, naturalHeight: { value: wide } })
    }
    assert.deepEqual([...resolve(sites, window.location, window.document, null, true).links].map(link => link.split("#")[0].split("/").pop()), ["front.jpg", "back.jpg", "side.jpg", "sole-900.jpg"])
})

// A page with videos. Each says in data-* what the browser would know about it.
function videoFrame(url, html, pointed, task, { dots = [1, 2], read = () => ({ data: { buffer: new Uint32Array(dots).buffer } }), png = "data:image/png;base64,iVBO", jpeg = "data:image/jpeg;base64,/9j/", look } = {}) {
    const { window } = new JSDOM(html, { url }), painted = []
    if (look) window.Element.prototype.checkVisibility = function () { return look(this) }
    for (const e of window.document.querySelectorAll("[data-box]")) {
        const [left, top, width, height] = e.dataset.box.split(" ").map(Number)
        e.getBoundingClientRect = () => ({ left, top, width, height, right: left + width, bottom: top + height })
    }
    for (const e of window.document.querySelectorAll("video")) {
        const { at = 12.345, length = 60, size = "1920 1080", ready = 4, locked, held } = e.dataset
        const [videoWidth, videoHeight] = size.split(" ").map(Number)
        const about = { videoWidth, videoHeight, readyState: +ready, currentTime: +at, duration: +length, paused: held !== undefined,
            played: { length: +(at > 0) }, mediaKeys: locked === undefined ? null : {}, currentSrc: e.src }
        for (const [name, value] of Object.entries(about)) Object.defineProperty(e, name, { value })
    }
    window.requestAnimationFrame = () => {}
    window.HTMLCanvasElement.prototype.getContext = () => ({ clearRect() {}, drawImage(e) { painted.push(e.id) }, getImageData: read })
    window.HTMLCanvasElement.prototype.toDataURL = function (type) {
        painted.push(this.width + "x" + this.height)
        read()
        return type === "image/png" ? png : jpeg
    }
    const at = pointed ? window.document.querySelector(pointed) : null
    return [resolve(sites, window.location, window.document, at, task), painted, window.document]
}

test("Save Video Frame: what the video under the pointer shows, at the size it plays", () => {
    const url = "https://example.com/films", take = { moment: "take" }, from = "#grabbit-from=" + encodeURIComponent(url)
    const film = "<video id=film src='blob:https://example.com/1' data-box='0 0 800 450'></video>"
    const small = "<video id=small src='/loop.mp4' data-box='700 500 200 100' data-at=1.5></video>"
    const [link, painted, page] = videoFrame(url, film + small, "#film", take)
    assert.equal(link, "data:image/png;base64,iVBO" + from + "&grabbit-at=12.35&grabbit-auto")
    assert.deepEqual(painted, ["film", "1920x1080"])
    assert.ok(page.querySelector("[data-grabbit-flash]"), "shows which one it was")
    // The one under the pointer, however small. Its buttons lie on top of it. The player doesn't pick a quality for a file.
    const one = "data:image/png;base64,iVBO" + from + "&grabbit-at=1.50"
    assert.equal(videoFrame(url, film + small, "#small", take)[0], one)
    assert.equal(videoFrame(url, film + small + "<div id=buttons data-box='700 580 200 20'></div>", "#buttons", take)[0], one)
    // Nothing under the pointer, as from the menu: the largest one, and rather one that plays.
    const which = (html, at = null) => videoFrame(url, html, at, take)[1][0]
    assert.equal(which(small + film), "film")
    assert.equal(which(small + film.replace(">", " data-held>")), "film")
    assert.equal(which(film.replace(">", " data-held>") + "<video id=other src='/b.mp4' data-box='0 450 800 300'></video>"), "other")
    // Not started, so what it shows is a still. Not loaded, not on the screen, and none at all.
    const still = film.replace(">", " poster='/still.jpg' data-at=0>")
    for (const html of [still, film.replace("data-box", "data-ready=1 data-box"), film.replace("0 0 800", "0 900 800"), "<img id=film>"]) {
        assert.equal(videoFrame(url, html, "#film", take)[0], "", html)
        assert.equal(videoFrame(url, html, "#film", { moment: "look" })[0], null, html)
    }
    assert.equal(which(still + small), "small")
    // An advertisement that plays on top of the film.
    assert.equal(which(film.replace(">", " data-held>") + "<video id=ad src='https://r1.gvt1.com/videoplayback' data-box='0 0 800 450'></video>", "#film"), "film")
    assert.equal(videoFrame(url, "<div class='html5-video-player ad-showing'>" + film + "</div>", "#film", take)[0], "")
    assert.equal(videoFrame("https://imasdk.googleapis.com/js/core/bridge.html", film, "#film", { moment: "look" })[0], null)
    assert.equal(which(film.replace(">", " data-at=0>")), "film", "the first picture of one without a still")
    // YouTube's still lies in front. The video behind it is only black until it starts, and a film can also go black.
    const black = { dots: [255, 255] }
    assert.equal(videoFrame(url, film.replace(">", " data-at=0 data-held>"), "#film", take, black)[0], "")
    assert.match(videoFrame(url, film, "#film", take, black)[0], /^data:image\/png/)
    // Too large for the app to be handed.
    assert.equal(videoFrame(url, film, "#film", take, { png: "data:image/png;base64," + "A".repeat(6e7) })[0].slice(0, 28), "data:image/jpeg;base64,/9j/#")
    // The page was busy when the shortcut was pressed, and the film has gone on. One that is held shows the same.
    const pressed = seconds => ({ ...take, asked: Date.now() - seconds * 1000 })
    assert.match(videoFrame(url, film, "#film", pressed(3.8))[0], /&grabbit-at=12\.35&grabbit-late=[34]\.\d&grabbit-auto$/)
    assert.equal(videoFrame(url, film, "#film", pressed(0.5))[0], link)
    assert.equal(videoFrame(url, film.replace(">", " data-held>"), "#film", pressed(3.8))[0], link)
    // Off unless the app asks for it, and then only once in the file.
    assert.equal(script.split("/*MOMENT*/false").length, 2)
    assert.equal(videoFrame(url, film, "#film")[0].includes("&grabbit-at="), false)
})

test("Save Video Frame: a player that paints its video on a canvas, and keeps the video itself out of sight", () => {
    const url = "https://example.com/films", take = { moment: "take" }
    const player = canvas => `<div><video id=film src='blob:https://example.com/1' data-box='0 0 400 700'></video><span>${canvas}</span></div>`
    const shows = canvas => videoFrame(url, player(canvas).replace("<video", "<video data-hidden"), "#film", take, { look: e => e.dataset.hidden === undefined })[1][0]
    assert.equal(shows("<canvas data-box='0 0 400 700'></canvas>"), "film")
    // Nothing painted there, or something else.
    for (const canvas of ["", "<canvas data-box='0 0 90 90'></canvas>", "<canvas data-hidden data-box='0 0 400 700'></canvas>"]) assert.equal(shows(canvas), undefined, canvas)
})

test("Save Video Frame: the post it is from, a broadcast, a locked video and a video from another site", () => {
    const take = { moment: "take" }, box = "data-box='0 0 800 450'"
    const film = `<video id=film src='blob:https://example.com/1' ${box}></video>`
    const after = (url, html, task = take, how) => videoFrame(url, html, "#film", task, how)[0].split("#grabbit-from=")[1]
    assert.equal(after("https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=x", film),
        encodeURIComponent("https://www.youtube.com/watch?v=dQw4w9WgXcQ") + "&grabbit-at=12.35&grabbit-auto")
    const tweet = `<article data-testid=tweet>${film}<a href="/user/status/111"><time>1h</time></a></article>`
    assert.match(after("https://x.com/home", tweet), /^https%3A%2F%2Fx\.com%2Fuser%2Fstatus%2F111&/)
    // A player in a frame: the page it is on, unless the frame itself is a post.
    const inside = { moment: "take", from: "https://news.example.com/1" }
    assert.match(after("https://player.example.net/1", film, inside), /^https%3A%2F%2Fnews\.example\.com%2F1&/)
    assert.match(after("https://www.youtube.com/embed/dQw4w9WgXcQ", film, inside), /^https%3A%2F%2Fwww\.youtube\.com%2Fwatch%3Fv%3DdQw4w9WgXcQ&/)
    // A broadcast has no beginning: the time of the day.
    for (const about of ["data-length=Infinity", "data-at=1766712345.5"]) {
        const [, seconds] = after("https://tv.example.com/", film.replace("data-box", about + " data-box")).match(/&grabbit-at=(\d+)\.00&grabbit-live&grabbit-auto$/)
        assert.ok(+seconds < 86400)
    }
    // Locked: only black, or not even that.
    const page = "https://films.example.com/1", locked = film.replace("data-box", "data-locked data-box")
    const no = page + "#grabbit-from=" + encodeURIComponent(page) + "&grabbit-at=12.35&grabbit-locked"
    const refuse = { read: () => { throw new Error("SecurityError") } }
    assert.equal(videoFrame(page, locked, "#film", take, { dots: [255, 255] })[0], no)
    assert.equal(videoFrame(page, locked, "#film", take, refuse)[0], no)
    assert.match(videoFrame(page, locked, "#film", take)[0], /^data:image\/png/)
    // The browser lets no page read a video from another site. Then the app looks in the file.
    const away = `<video id=film src='https://cdn.example.net/a.mp4#t=3' ${box}></video>`
    assert.equal(videoFrame(page, away, "#film", take, refuse)[0], "https://cdn.example.net/a.mp4#grabbit-from=" + encodeURIComponent(page) + "&grabbit-at=12.345000")
    assert.equal(videoFrame(page, film, "#film", take, refuse)[0], "")
})

test("Save Video Frame: which frame of the page has it", () => {
    const { grabbitShowing } = new Function(script.split("// <inside>")[1].split("// </inside>")[0] + "; return { grabbitShowing }")()
    const film = "<video id=film src='/a.mp4' data-box='0 0 800 450'></video><p id=text data-box='0 500 800 20'></p>"
    const look = (at, more = "") => videoFrame("https://example.com/", film.replace("data-box", more + " data-box"), at, { moment: "look" })[0]
    assert.deepEqual(look("#film"), { over: 1, size: 3 * 800 * 450, depth: 0 })
    assert.deepEqual(look("#text", "data-held"), { over: 0, size: 800 * 450, depth: 0 })
    assert.deepEqual(look(null), { over: 0, size: 3 * 800 * 450, depth: 0 })
    const video = (over, size, depth = 1) => ({ over, size, depth })
    assert.equal(grabbitShowing([null, video(0, 900), video(1, 100), undefined]), 2)
    assert.equal(grabbitShowing([video(1, 900, 0), video(1, 100, 2), video(1, 500, 1)]), 1, "the innermost")
    assert.equal(grabbitShowing([video(0, 100, 0), null, video(0, 900)]), 2)
    assert.equal(grabbitShowing([null, undefined, {}]), -1)
    assert.equal(grabbitShowing([]), -1)
})

test("The shortcut never takes the whole page", () => {
    const url = "https://example.com/birds"
    // One link, for the picture under the pointer, however many the page has.
    assert.equal(run(url, GALLERY, "#a"), "https://example.com/a-2000.jpg#grabbit-from=" + encodeURIComponent(url))
    assert.equal(run(url, GALLERY, null), "")
    // Off unless the app asks for it, and then only once in the file.
    assert.equal(script.split("/*WHOLE PAGE*/false").length, 2)
})

// What the page says about the picture, as it is sent along with its link.
const said = link => Object.fromEntries(link.split("&grabbit-").slice(1).map(part => part.split("="))
    .filter(([name]) => ["caption", "credit", "author", "rights"].includes(name)).map(([name, text]) => [name, decodeURIComponent(text)]))

test("What it says under a picture goes along: the words, and who took it", () => {
    const at = html => said(run("https://news.example/a", html, "#x"))
    assert.deepEqual(at(`<figure><img id=x src="/a.jpg"><figcaption>Kongen på slottet. <span class="byline">Foto: Kari Nordmann / NTB</span></figcaption></figure>`),
        { caption: "Kongen på slottet. Foto: Kari Nordmann / NTB", credit: "Foto: Kari Nordmann / NTB" })
    assert.deepEqual(at(`<figure><img id=x src="/a.jpg"><figcaption>Isroser <span itemprop="author">(Foto: Yngve Vogt)</span></figcaption></figure>`),
        { caption: "Isroser (Foto: Yngve Vogt)", author: "(Foto: Yngve Vogt)" })
    // The credit is further out than the words, and there's no name for it but the agency's.
    assert.deepEqual(at(`<div><figure><div><img id=x src="/a.jpg"><span>Getty Images</span></div></figure></div>`), { credit: "Getty Images" })
    // For those who can't see it, but not the name of the file.
    assert.deepEqual(at(`<img id=x src="/a.jpg" alt="En hund på stranda">`), { caption: "En hund på stranda" })
    // A button isn't a credit, but these are.
    for (const [text, credit] of [["Bild vergrößern", ""], ["Photo gallery", ""], ["Image 1 of 5", ""], ["Bild: dpa", "Bild: dpa"], ["Foto Kari Nordmann", "Foto Kari Nordmann"],
        ["Photograph by Kari Nordmann", "Photograph by Kari Nordmann"], ["Image source, Getty Images", "Image source, Getty Images"]])
        assert.deepEqual(at(`<figure><img id=x src="/a.jpg"><span>${text}</span></figure>`), credit ? { credit } : {}, text)
    assert.deepEqual(at(`<img id=x src="/a.jpg" alt="IMG 20261227 a.jpg">`), {})
    // Who wrote the story isn't who took the picture.
    assert.deepEqual(at(`<article><img id=x src="/a.jpg"><p class="byline">Ola Nordmann</p></article>`), {})
})

test("The grey picture that waits in front of the real one is never the one", () => {
    // bbc.com has both in the same box, and takes the grey one away when the real one has loaded.
    const html = `<div><img id=grey src="/web/grey-placeholder.png"><img id=photo src="/480/kongen.jpg"></div>
        <div><img id=alone src="/wall-placeholder.png"><img id=beside src="/480/slottet.jpg"></div>`
    const { dom, at } = placed(html, { grey: [0, 0, 640, 360], photo: [0, 0, 640, 360], alone: [0, 400, 300, 200], beside: [320, 400, 300, 200] })
    const photo = "https://example.com/480/kongen.jpg", alone = "https://example.com/wall-placeholder.png"
    assert.equal(at("grey").split("#")[0], photo)
    assert.equal(at("photo").split("#")[0], photo)
    // Its name says nothing when no other picture is in the same place.
    assert.equal(at("alone").split("#")[0], alone)
    const all = resolve(sites, dom.window.location, dom.window.document, null, true).links.map(link => link.split("#")[0])
    assert.deepEqual(all, [photo, alone, "https://example.com/480/slottet.jpg"])
})

test("What it says about another picture never goes along", () => {
    const html = `<div class="gallery"><figure><img id=x src="/a.jpg"></figure>
        <figure><img id=y src="/b.jpg"><figcaption>Den andre. Foto: Kari Nordmann</figcaption></figure></div>`
    assert.deepEqual(said(run("https://news.example/a", html, "#x")), {})
    assert.deepEqual(said(run("https://news.example/a", html, "#y")), { caption: "Den andre. Foto: Kari Nordmann" })
    // Two sizes of the same one, or an empty one that waits, aren't another.
    const same = `<figure><img id=x src="/photo-one-1_w1200.jpg"><img src="/photo-one-1_w300.jpg"><img src="/grey-placeholder.png"><figcaption>Den ene</figcaption></figure>`
    assert.deepEqual(said(run("https://news.example/a", same, "#x")), { caption: "Den ene" })
    const other = same.replace("one-1_w300", "one-2_w300")
    assert.deepEqual(said(run("https://news.example/a", other, "#x")), {})
})

test("What the page tells search engines about the picture goes along", () => {
    const html = `<script type="application/ld+json">{"@graph":[{"@type":"ImageObject","contentUrl":"https://news.example/a.jpg","creditText":"NTB",
        "creator":{"@type":"Person","name":"Kari Nordmann"},"license":"https://creativecommons.org/licenses/by/4.0/","caption":"<b>Kongen</b> på slottet"},
        {"@type":"ImageObject","url":"https://news.example/b.jpg","creditText":"AP"}]}</script><img id=x src="/a.jpg">`
    assert.deepEqual(said(run("https://news.example/a", html, "#x")),
        { credit: "NTB", author: "Kari Nordmann", rights: "https://creativecommons.org/licenses/by/4.0/", caption: "Kongen på slottet" })
})

test("Wikimedia's page about a file says who made it", () => {
    const html = `<div class="fullImageLink"><a href="https://upload.wikimedia.org/wikipedia/commons/4/45/Cup.jpg"><img id=x src="https://upload.wikimedia.org/wikipedia/commons/thumb/4/45/Cup.jpg/800px-Cup.jpg"></a></div>
        <table><tr><td id="fileinfotpl_desc">Description</td><td><div class="description en">English: A cup of coffee.</div></td></tr>
        <tr><td id="fileinfotpl_aut">Author</td><td>Julius Schorzman</td></tr></table>
        <span class="licensetpl_short">CC BY-SA 2.0</span><span class="licensetpl_link">https://creativecommons.org/licenses/by-sa/2.0</span>`
    assert.deepEqual(said(run("https://commons.wikimedia.org/wiki/File:Cup.jpg", html, "#x")),
        { author: "Julius Schorzman", caption: "A cup of coffee.", rights: "CC BY-SA 2.0, https://creativecommons.org/licenses/by-sa/2.0" })
})

test("The link ends in a way that survives being read out of a text", () => {
    const link = run("https://news.example/a", `<figure><img id=x src="/a.jpg"><figcaption>Bergen (arkiv).</figcaption></figure>`, "#x")
    assert.match(link, /%28arkiv%29%2e$/)
})

test("A post is asked about at its site, and the rabbit's light doesn't wait for any of this", () => {
    const figure = `<figure><img id=x src="/a.jpg"><figcaption>Kongen</figcaption></figure>`
    assert.equal(run("https://www.instagram.com/p/AAA111/", figure, "#x"), "https://www.instagram.com/p/AAA111/")
    const { document, location } = new JSDOM(figure, { url: "https://news.example/a" }).window
    assert.deepEqual(said(resolve(sites, location, document, document.querySelector("#x"), { live: true }).link), {})
})

test("The whole page: what it says comes last, after the picture as shown", () => {
    const html = `<figure><a href="/large.jpg"><img src="/small.jpg" width=300 height=200></a><figcaption>Foto: Kari Nordmann</figcaption></figure>
        <img src="/b.jpg" width=300 height=200><img src="/c.jpg" width=300 height=200 alt="En hund på stranda">`
    const { document, location } = new JSDOM(html, { url: "https://news.example/a" }).window
    const at = "https://news.example/"
    assert.deepEqual(resolve(sites, location, document, null, true).links, [
        at + "large.jpg#" + at + "small.jpg#&grabbit-caption=Foto%3A%20Kari%20Nordmann", at + "b.jpg", at + "c.jpg##&grabbit-caption=En%20hund%20p%C3%A5%20stranda"])
})

test("A cookie box in the way: says so instead of taking the box, or nothing", () => {
    const news = "https://news.example.com/1", asks = news + "#grabbit-from=" + encodeURIComponent(news) + "&grabbit-consent"
    const at = (html, on, live) => {
        const { window } = new JSDOM(html, { url: news }), e = window.document.querySelector(on)
        e.getBoundingClientRect = () => ({ left: 0, top: 0, right: 1400, bottom: 900, width: 1400, height: 900 })
        const found = resolve(sites, window.location, window.document, e, live && { at: { x: 5, y: 5 }, live: true })
        return live && found ? found.link : found
    }
    const picture = "<figure><img src='/a.jpg' width='900' height='600'></figure>"
    // The frame VG and many others have, with the pointer anywhere in it.
    const frame = `${picture}<div style="position:fixed"><iframe id="sp_message_iframe_1" src="https://cmp.vg.no/index.html?consentUUID=1"></iframe></div>`
    assert.equal(at(frame, "iframe"), asks)
    assert.equal(at(frame, "iframe", true), "", "nothing lights up under the rabbit")
    assert.equal(at(frame, "img"), "https://news.example.com/a.jpg#grabbit-from=" + encodeURIComponent(news))
    // By its name, on the box and on what dims the page.
    const named = `${picture}<div id="onetrust-consent-sdk"><div class="dark" style="position:fixed"></div><div style="position:fixed"><p>We value you</p></div></div>`
    assert.equal(at(named, ".dark"), asks)
    assert.equal(at(named, "p"), asks)
    // By its words and a button to answer.
    const words = answer => `${picture}<div style="position:fixed"><p>Vi bruker informasjonskapsler</p><button>${answer}</button></div>`
    assert.equal(at(words("Godta alle"), "p"), asks)
    assert.equal(at(words("Meny"), "p"), "")
    // Not a player that is told about consent, a menu, words in the page itself, or a page with such a name on all of it.
    assert.match(at(`<iframe class="cookieconsent-optin" src="https://player.example.org/embed/1?gdpr_consent=1"></iframe>`, "iframe"), /^https:\/\/player\.example\.org\/embed\/1/)
    assert.match(at(`<iframe title="Chewy Cookie Bars, and consent explained" src="https://www.youtube.com/embed/dQw4w9WgXcQ"></iframe>`, "iframe"), /^https:\/\/www\.youtube\.com\/watch\?v=dQw4w9WgXcQ#/)
    assert.equal(at(`<iframe src="https://cmp.vg.no/index.html?url=https%3A%2F%2Fwww.youtube.com%2Fwatch%3Fv%3DdQw4w9WgXcQ"></iframe>`, "iframe"), asks)
    assert.equal(at(`<nav style="position:sticky"><a href="/c">Cookies</a><button>Menu</button></nav>`, "nav"), "")
    assert.equal(at("<p>We bake cookies</p><button>Accept</button>", "p"), "")
    assert.match(at(`<div class="has-consent" style="position:fixed">${picture}</div>`, "img"), /\/a\.jpg#/)
    // A picture shown large, with cookies in it.
    assert.match(at(`<div style="position:fixed"><img src='/cookies.jpg' width='900' height='600'><p>Cookies</p><button>Accept</button></div>`, "img"), /cookies\.jpg#/)
})

test("Not a cookie box: an app, a side column or a shopping cart that stays where it is, with links to the terms", () => {
    const news = "https://news.example.com/1", foot = "<footer><a href=/ua>User Agreement</a> <a href=/c>Cookies</a></footer>"
    const at = html => {
        const { window } = new JSDOM(html, { url: news }), e = window.document.querySelector("#x")
        e.getBoundingClientRect = () => ({ left: 0, top: 0, right: 180, bottom: 120, width: 180, height: 120 })
        return resolve(sites, window.location, window.document, e)
    }
    const asks = news + "#grabbit-from=" + encodeURIComponent(news) + "&grabbit-consent"
    assert.equal(at(`<div style="position:fixed"><h1 id=x>News</h1>${foot}</div>`), "")
    assert.equal(at(`<aside style="position:sticky"><p id=x>For you</p>${foot}<button>Agreements</button></aside>`), "")
    assert.equal(at(`<dialog open><p id=x>The cart is empty</p><p>You accept our terms. <a href=/c>Cookies</a></p><button>Accept and pay</button></dialog>`), "")
    // A small picture, in something that only has such a word in its name.
    assert.match(at(`<header class="cookie-settings-page" style="position:sticky"><img id=x src=/logo.jpg width=180 height=120></header>`), /logo\.jpg#/)
    assert.equal(at(`<div id="onetrust-banner-sdk" style="position:fixed"><img id=x src=/logo.jpg width=180 height=120></div>`), asks)
    // Buttons in other words, and a box in a frame without an address.
    for (const word of ["Accept all", "Accepter alle", "Alle akzeptieren", "Avslå alle", "Tillåt alla", "I agree", "OK", "Rechazar todo"]) {
        assert.equal(at(`<div style="position:fixed"><p id=x>We use cookies. <a href=/c>Read more</a></p><button>${word}</button></div>`), asks, word)
    }
    assert.equal(at(`<div style="position:fixed"><p id=x>We use cookies</p><a href="#">Accept</a></div>`), asks)
    assert.equal(at(`<iframe id="x" title="FastCMP" name="fast-cmp-iframe"></iframe>`), asks)
})

test("Any site: a strip that is laid side by side behind everything isn't a picture", async () => {
    const tile = "https://example.com/bg.gif", at = async (size, css, live) => {
        const { window } = new JSDOM(`<div id=x style="background-image:url(/bg.gif);${css}"><p>Words</p></div>`, { url: PAGE }), x = window.document.getElementById("x"), asked = []
        x.getBoundingClientRect = () => ({ left: 0, top: 0, width: 700, height: 400, right: 700, bottom: 400 })
        window.Image = class { set src(link) { asked.push(link); [this.naturalWidth, this.naturalHeight] = size || []; setTimeout(() => size ? this.onload() : this.onerror?.(), 1) } }
        const { resolve, whenRead } = inCore(), look = () => resolve(sites, window.location, window.document, x, live)
        if (live) { look(); await new Promise(done => setTimeout(done, 5)); return look().link.split("#")[0] }
        return [(await whenRead(look)).split("#")[0], asked.length]
    }
    assert.deepEqual(await at([1, 27], "background-repeat:repeat"), ["", 1])
    assert.deepEqual(await at([900, 60], "background-repeat:repeat-y"), ["", 1])
    assert.equal(await at([1, 27], "background-repeat:repeat", { live: true }), "")
    assert.deepEqual(await at(null, "background-repeat:repeat-y;background-size:100% 9px"), ["", 0])
    // Many never say that a photo isn't to be repeated. One that nobody can size up is taken as before.
    assert.deepEqual(await at([1600, 900], "background-repeat:repeat"), [tile, 1])
    assert.deepEqual(await at(null, "background-repeat:repeat"), [tile, 1])
    for (const css of ["background-repeat:no-repeat", "background-repeat:repeat;background-size:cover", "background-repeat:repeat;background-size:700px 400px"]) assert.deepEqual(await at([1, 27], css), [tile, 0])
})

test("Any site: an icon below the buttons to copy it", () => {
    const icon = `<svg id=icon viewBox="0 0 24 24"><path d="M1 1h9v9z"/></svg>`, boxes = { card: [0, 0, 130, 136], icon: [53, 56, 24, 24], menu: [0, 0, 130, 136], copy: [4, 4, 122, 62] }
    const page = (inside, over = "<div id=copy role=menuitem>Copy SVG</div>") => layered(`<div id=card><button>${inside}</button><div id=menu>${over}</div></div>`, boxes)
    for (const id of ["menu", "copy"]) assert.match(page(icon).at(id), /^data:image\/svg/)
    assert.equal(page(icon, "<p id=copy>Words</p>").at("menu"), "")  // Words on a decoration.
    assert.equal(page("<i id=icon></i>").at("menu"), "")
})

test("Any site: what nobody can read is taken as it shows, and a 3D view right after the page has painted it", () => {
    const from = FROM
    const canvas = ({ deep = false, locked = false, dots = [7, 7], size = [640, 400] } = {}) => {
        const page = layered("<canvas id=x></canvas>", { x: [0, 0, 640, 400] }), { window } = page.dom, x = window.document.getElementById("x")
        const flat = { clearRect() {}, drawImage() {}, getImageData() { if (locked) throw new Error("SecurityError"); return { data: { buffer: new Uint32Array(dots).buffer } } } }
        ;[x.width, x.height] = size
        window.HTMLCanvasElement.prototype.getContext = function (kind) { return this === x && deep ? null : flat }
        window.HTMLCanvasElement.prototype.toDataURL = () => "data:image/png;base64,iVBO"
        return resolve(sites, window.location, window.document, x)
    }
    const shot = "data:image/png," + from + "&grabbit-shot"
    assert.equal(canvas({ locked: true }), shot)
    assert.equal(canvas({ deep: true }), shot)  // Nothing left of it, and nobody waits here.
    assert.equal(canvas({ deep: true, dots: [1, 2] }), "data:image/png;base64,iVBO" + from)
    assert.equal(canvas(), "")  // Flat, and nothing on it.
    assert.equal(canvas({ size: [0, 0] }), "")
})

test("Any site: a map is all of it that shows, and a photo on it is a photo", () => {
    const shot = "data:image/png,", tile = (x, y) => `<img id=t${x}${y} src="https://tile.example/12/${2170 + x}/${1190 + y}.png">`, tiles = tile(0, 0) + tile(1, 0) + tile(0, 1) + tile(1, 1)
    const boxes = { map: [0, 0, 500, 500], t00: [0, 0, 256, 256], t10: [256, 0, 256, 256], t01: [0, 256, 256, 256], t11: [256, 256, 256, 256] }
    const leaflet = layered(`<div id=map class=leaflet-container>${tiles}<div id=pop><img id=photo src="/photo.jpg"></div></div>`, { ...boxes, pop: [100, 100, 220, 170], photo: [110, 110, 200, 150] })
    assert.deepEqual(["map", "t00", "t11", "photo"].map(id => leaflet.at(id)), [shot, shot, shot, "https://example.com/photo.jpg"])
    // One that nobody has a name for says it with its tiles. The same pictures in a list of them are just pictures.
    const own = layered(`<div id=map style="overflow-x: hidden">${tiles}</div>`, boxes), list = layered(`<div id=map>${tiles}</div>`, boxes)
    assert.equal(own.at("t10"), shot)
    assert.equal(list.at("t10"), "https://tile.example/12/2171/1190.png")
    // Four photos in a slider aren't a map.
    const slider = layered(`<div id=map style="overflow-x: hidden">${tiles.replace(/12\/(\d+)\/(\d+)/g, "photo-$1-$2")}</div>`, boxes)
    assert.equal(slider.at("t10"), "https://tile.example/photo-2171-1190.png")
    // Nor is a wall of square photos with a date and a number in the address, also when they lie edge to edge: each in a link, or not.
    for (const wrap of [img => `<a href="/item">${img}</a>`, img => img]) {
        let n = 0
        const wall = layered(`<div id=map style="overflow-x: hidden">${tiles.replace(/<img.*?>/g, img => wrap(img.replace(/12\/\d+\/\d+/, () => "12/31/" + (4500 + n++))))}</div>`, boxes)
        assert.equal(wall.at("t10"), "https://tile.example/12/31/4501.png")
    }
})

const shotCode = script.split("// <inside>")[1].split("// </inside>")[0] + "; return { grabbitPlaced, grabbitReady, grabbitWhere, grabbitDone }"
const boxed = (left, top, width, height) => ({ left, top, width, height, right: left + width, bottom: top + height })
const readyIn = (scope, window, size = [500, 900]) => new Function("globalThis", "window", "document", "innerWidth", "innerHeight", "requestAnimationFrame", "getComputedStyle", "addEventListener", "removeEventListener", "parent", shotCode)(
    scope, { get parent() { return this } }, window.document, ...size, done => setTimeout(done, 1), window.getComputedStyle, (...a) => window.addEventListener(...a), (...a) => window.removeEventListener(...a), null)

test("what is taken as it shows: where in the window it is", () => {
    const { grabbitPlaced } = new Function(shotCode)()
    const top = { depth: 0, view: [1000, 0, 0, 1], frame: [200, 100, 1] }, whole = { depth: 0, box: [200, 100, 400, 300] }
    assert.deepEqual(grabbitPlaced({ box: [100, 50, 500, 400], depth: 0 }, [{ ...top, frame: null }]), [0.1, 0.05, 0.5, 0.4])
    assert.deepEqual(grabbitPlaced({ box: [0, 0, 400, 300], depth: 1 }, [top, null], [whole, null]), [0.2, 0.1, 0.4, 0.3])
    // The page cuts the frame off, and shows something else below.
    assert.deepEqual(grabbitPlaced({ box: [0, 0, 400, 300], depth: 1 }, [top], [{ depth: 0, box: [200, 100, 400, 150] }]), [0.2, 0.1, 0.4, 0.15])
    // Pinched to twice the size, and moved.
    assert.deepEqual(grabbitPlaced({ box: [300, 200, 100, 100], depth: 0 }, [{ ...top, view: [1000, 250, 150, 2] }]), [0.1, 0.1, 0.2, 0.2])
    // The page around it doesn't know the frame, doesn't show it, or doesn't answer.
    assert.equal(grabbitPlaced({ box: [0, 0, 300, 200], depth: 1 }, [{ ...top, frame: undefined }], [whole]), null)
    assert.equal(grabbitPlaced({ box: [0, 0, 300, 200], depth: 1 }, [top], [null]), null)
    assert.equal(grabbitPlaced({ box: [0, 0, 400, 300], depth: 1 }, []), null)
})

test("what is taken as it shows: what lies on it, and all from other pages, is out of sight and then back", async () => {
    const { window } = new JSDOM(`<div id=map><img id=tile><iframe id=pop></iframe><button id=zoom style="opacity: 0.8">+</button><i id=pin role=button class=leaflet-marker-icon></i></div><div id=cookies>OK</div><iframe id=clear></iframe><iframe id=far></iframe>`), { document } = window, by = id => document.getElementById(id)
    by("map").getBoundingClientRect = () => boxed(0, 0, 600, 400)
    for (const [id, box] of [["pop", [10, 10, 100, 100]], ["clear", [200, 10, 100, 100]], ["far", [0, 600, 100, 100]]]) by(id).getBoundingClientRect = () => boxed(...box)
    document.elementsFromPoint = () => [by("cookies"), by("zoom"), by("tile"), by("map"), document.body]
    let left = -50
    const shot = { element: by("map"), box: () => boxed(left, 0, 600, 400) }, scope = { grabbitShot: shot }, { grabbitReady, grabbitDone } = readyIn(scope, window)
    const all = ["map", "tile", "pin", "far", "zoom", "cookies", "pop", "clear"], sight = () => all.map(id => by(id).style.opacity)
    const { box: at, depth } = await grabbitReady()
    assert.deepEqual([at, depth], [[0, 0, 500, 400], 0])
    assert.deepEqual(sight(), ["", "", "", "", "0", "0", "0", "0"])
    // Asked for once more before the first one was done, and by someone who never came back.
    await grabbitReady()
    assert.equal(await grabbitReady(true), null)
    left = 20
    assert.deepEqual([grabbitDone(), grabbitDone()], [[20, 0, 480, 400], null])  // It has moved, and that is told.
    assert.deepEqual([sight(), by("zoom").getAttribute("style"), by("cookies").getAttribute("style"), scope.grabbitBack], [["", "", "", "", "0.8", "", "", ""], "opacity: 0.8;", null, undefined])
})

test("what is taken as it shows in Aside: a picture of the page and where in it that is, and nothing when it has moved", async () => {
    const code = /^const shot = async [\s\S]*?^}$/m.exec(script)[0], link = "data:image/png,#grabbit-from=https%3A%2F%2Fexample.com%2F&grabbit-shot"
    for (const moves of [0, 40]) {
        const asked = [], says = { ready: { box: [0, 50, 1000, 400], depth: 0 }, where: { depth: 0, view: [1000, 0, 0, 1] }, done: [0, 50 + moves, 1000, 400] }
        const tab = { frames: () => [null], evaluate: async act => says[act], screenshot: async about => { asked.push(about); return Buffer.from("all") } }
        const shot = new Function("sleep", "grabbitPlaced", "grabbitReady", "grabbitWhere", "grabbitDone", code + "; return shot")(ms => new Promise(done => setTimeout(done, ms).unref()), new Function(shotCode)().grabbitPlaced, "ready", "where", "done")
        assert.equal(await shot(tab, link), moves ? "" : "data:image/png;base64,YWxs#grabbit-from=https%3A%2F%2Fexample.com%2F&grabbit-shown&grabbit-cut=0.00000,0.05000,1.00000,0.40000")
        assert.deepEqual(asked, [{ type: "png" }])  // Aside puts a part in the wrong place.
    }
})

test("what is taken as it shows: one inside a web component doesn't take the page out of sight", async () => {
    const { window } = new JSDOM("<div id=host></div><div id=cookies>OK</div>"), { document } = window, by = id => document.getElementById(id)
    by("host").attachShadow({ mode: "open" }).innerHTML = "<canvas></canvas>"
    document.elementsFromPoint = () => [by("cookies"), by("host"), document.body, document.documentElement]
    const { grabbitReady } = readyIn({ grabbitShot: { element: by("host").shadowRoot.firstChild, box: () => boxed(0, 0, 400, 300) } }, window)
    await grabbitReady()
    assert.deepEqual([by("cookies"), by("host"), document.body].map(e => e.style.opacity), ["0", "", ""])
})

test("what is taken as it shows: which frame it is in, when several have the same size", async () => {
    const { window } = new JSDOM(`<iframe id=a></iframe><div id=cut style="overflow-x: hidden"><iframe id=b></iframe></div>`), { document } = window, by = id => document.getElementById(id)
    by("a").getBoundingClientRect = () => boxed(0, 0, 300, 200); by("b").getBoundingClientRect = () => boxed(0, 300, 300, 200); by("cut").getBoundingClientRect = () => boxed(0, 300, 300, 120)
    const scope = {}, { grabbitWhere } = readyIn(scope, window), heard = []
    window.addEventListener("message", e => heard.push(e.data))
    const asked = grabbitWhere("0.5"), call = data => window.dispatchEvent(new window.MessageEvent("message", { data, source: by("b").contentWindow }))
    call("0.4"); call("0.5")
    assert.deepEqual((await asked).frame, [0, 300, 1])
    assert.deepEqual([scope.grabbitShot.element, scope.grabbitShot.box()], [by("b"), { left: 0, top: 300, right: 300, bottom: 420 }])
    assert.deepEqual(heard, ["0.4"])  // The page doesn't get to hear it.
    assert.equal((await grabbitWhere("0.6")).frame, undefined)
    assert.equal(scope.grabbitShot, undefined)
})

test("Any site: words, a chart or an empty place far from the only video there don't take it", () => {
    const film = "https://example.com/film.mp4", frame = `<iframe id=v src="https://www.youtube.com/embed/jNQXAC9IVRw"></iframe>`
    for (const player of ["<video id=v src=/film.mp4></video>", frame]) {
        const page = layered(`<main>${player}<p id=on>Title</p><p id=bar>0:12</p><p id=text>Words</p><canvas id=chart></canvas><p id=side>More</p></main>`,
            { v: [100, 0, 600, 340], on: [120, 20, 300, 40], bar: [100, 340, 600, 40], text: [100, 900, 600, 40], chart: [100, 345, 600, 60], side: [900, 100, 200, 60] })
        const link = player === frame ? "https://www.youtube.com/watch?v=jNQXAC9IVRw" : film
        assert.deepEqual(["v", "on", "bar", "text", "chart", "side"].map(id => page.at(id)), [link, link, link, "", "data:image/png,", ""])  // The chart itself, as it shows: nothing can be painted here.
    }
    // One that waits for the pointer has no size yet. Then the card around it says how near it is.
    for (const [height, found] of [[300, film], [3000, ""]]) {
        const page = layered(`<div id=card><video id=v src=/film.mp4></video><p id=text>Words</p></div>`, { card: [0, 0, 400, height], v: [0, 0, 0, 0], text: [0, 200, 400, 40] })
        page.document.getElementById("v").checkVisibility = () => false
        assert.equal(page.at("text"), found)
    }
})

test("Any site: of two pictures side by side under one layer, the one the pointer is on, or none", () => {
    const page = layered(`<div id=both><img id=a src=/a.jpg><img id=b src=/b.jpg><a id=layer href=/both></a></div>`,
        { both: [0, 0, 800, 300], a: [0, 0, 400, 300], b: [400, 0, 400, 300], layer: [0, 0, 800, 300] })
    assert.equal(page.at("layer"), "")
    assert.equal(page.at("layer", { x: 100, y: 100 }), "https://example.com/a.jpg")
    assert.equal(page.at("layer", { x: 700, y: 100 }), "https://example.com/b.jpg")
})

test("Any site: a picture in a frame without an address is from the page that made it", () => {
    const { window } = new JSDOM(`<base href="https://news.example.com/1"><img src="https://pics.example.com/a.jpg" width=600 height=400>`, { url: "about:srcdoc" })
    const from = "#grabbit-from=" + encodeURIComponent("https://news.example.com/1")
    assert.equal(resolve(sites, window.location, window.document, window.document.querySelector("img")), "https://pics.example.com/a.jpg" + from)
    const blob = { href: "blob:https://news.example.com/0-1", origin: "https://news.example.com", hostname: "" }
    window.document.querySelector("base").remove()
    assert.equal(resolve(sites, blob, window.document, window.document.querySelector("img")), "https://pics.example.com/a.jpg#grabbit-from=" + encodeURIComponent("https://news.example.com/"))
})

test("Any site: a picture with an image map, one that is a button, and one with an empty address", () => {
    const url = "https://example.com/p", { window } = new JSDOM(`<img src=/map.jpg usemap="#m" width=600 height=400><map name=m><area href=/x></map>
        <input type=image src=/go.jpg width=600 height=400><input type=image src=/icon.png width=20 height=20><img id=none src="" width=600 height=400>`, { url })
    for (const e of window.document.querySelectorAll("[width]")) e.getBoundingClientRect = () => ({ left: 0, top: 0, width: +e.getAttribute("width"), height: +e.getAttribute("height") })
    const at = on => resolve(sites, window.location, window.document, window.document.querySelector(on)).split("#")[0]
    assert.equal(at("area"), "https://example.com/map.jpg")
    assert.equal(at("input"), "https://example.com/go.jpg")
    assert.equal(at("input[width='20']"), "")
    assert.equal(at("#none"), "")
    Object.defineProperty(window.document.querySelector("#none"), "src", { value: url })
    assert.equal(at("#none"), "")
    assert.deepEqual(resolve(sites, window.location, window.document, null, true).links, ["https://example.com/map.jpg"])
})

test("What the pointer was on, for the log: names and sizes, never words", () => {
    const { window } = new JSDOM(`<figure class="lead wide third"><div id="cover">Secret words</div></figure>`, { url: "https://news.example.com/1?key=1" })
    const cover = window.document.querySelector("#cover")
    window.document.elementFromPoint = () => cover
    window.document.elementsFromPoint = () => [cover]
    const seen = new Function("document", script.split("// <inside>")[1].split("// </inside>")[0] + "; return grabbitSeen")(window.document)
    globalThis.grabbitAt = { x: 1, y: 1 }
    try { assert.equal(seen(true), "0x0 div#cover < figure.lead.wide < body < html") } finally { delete globalThis.grabbitAt }
    assert.equal(seen(false), "the pointer wasn't on the page")
})

// Only the one the pointer is on, for when "Save every picture in a post" is off: the end of the link says which.
function one(url, html, boxes, id, styles = {}, hidden = []) {
    const page = layered(`<base href="${url}">` + html, boxes, {}, null), { document } = page, view = document.defaultView
    for (const id of hidden) document.getElementById(id).checkVisibility = () => false
    const computed = view.getComputedStyle.bind(view)
    view.getComputedStyle = (e, pseudo) => pseudo || !styles[e.id] ? computed(e, pseudo) : { ...computed(e), ...styles[e.id] }
    for (const e of document.querySelectorAll("img")) Object.defineProperty(e, "currentSrc", { value: e.src })
    const location = new URL(url)
    const link = task => resolve(sites, location, document, document.getElementById(id), task)
    const [post, said = ""] = link({ one: true }).split("#")
    // Without {one} the link is as it always was.
    assert.equal(link(), post)
    if (!said) return { post }
    const from = "grabbit-from=" + encodeURIComponent(post) + "&"
    assert.ok(said.startsWith(from), said)
    const get = name => new RegExp(`&grabbit-${name}(?:=([^&]*))?(?=&|$)`).exec("&" + said.slice(from.length))
    return { post, place: get("one")[1] ?? "", video: !!get("video"), image: decodeURIComponent(get("image")?.[1] ?? "") }
}
const BIG = [0, 0, 600, 600]

test("One of a post: the picture under the pointer on every site with several", () => {
    const found = new Set()
    for (const [url, html, post, image] of [
        ["https://bsky.app/profile/a.com/post/3n5dq3lamd22r", "<img id=x src='https://cdn.bsky.app/img/feed_thumbnail/plain/did:plc:a/bafkreieuzqwhh'>", "https://bsky.app/profile/a.com/post/3n5dq3lamd22r"],
        ["https://www.threads.com/@nasa/post/DgqUeutEh_9", "<img id=x src='https://scontent.cdninstagram.com/v/9517_18132_494_n.jpg?stp=a'>", "https://www.threads.com/@nasa/post/DgqUeutEh_9"],
        ["https://mastodon.social/@Gargron/117836567239385294", "<img id=x src='https://files.mastodon.social/a/small/42fe06f0e16a1403.jpeg'>", "https://mastodon.social/@Gargron/117836567239385294"],
        ["https://www.artstation.com/artwork/V8G8Wn", "<img id=x src='https://cdna.artstation.com/p/assets/images/images/105/035/107/large/a.jpg'>", "https://www.artstation.com/artwork/V8G8Wn"],
        ["https://www.behance.net/gallery/260159335/Title", "<img id=x src='https://mir-s3-cdn-cf.behance.net/project_modules/1400/8d718c260159335.6b252e7055de8.png'>", "https://www.behance.net/gallery/260159335"],
        ["https://www.pinterest.com/pin/12345/", "<img id=x src='https://i.pinimg.com/736x/9d/bf/cd/9dbfcddbe56af32c187ebd71a9f328ca.jpg'>", "https://www.pinterest.com/pin/12345/"],
        ["https://www.reddit.com/r/a/comments/abc123/t/", "<img id=x src='https://preview.redd.it/two-cats-v0-h7d02mvn5x9e1.png?width=1080'>", "https://www.reddit.com/comments/abc123/"],
        ["https://www.tiktok.com/@nasa/photo/7720719284049022221", "<img id=x src='https://p16-common-sign.tiktokcdn-eu.com/tos/7a05f100e43047a48fa66e10ba2d93b1~tplv-photomode-image.jpeg'>", null],
        ["https://www.linkedin.com/feed/update/urn:li:activity:7539091194685865985/", "<img id=x src='https://media.licdn.com/dms/image/v2/D4E10AQE6MLDZiuJysA/image-shrink_1280/B4EaKA7fmxKkAk-/0/1'>", null],
        ["https://www.facebook.com/NASA/posts/1711555837006452", "<img id=x src='https://scontent.fosl3-2.fna.fbcdn.net/v/933003923_2352634711977303_2851_n.png'>", null],
    ]) {
        const got = one(url, html, { x: BIG }, "x")
        assert.ok(got.post && (!post || got.post === post), url + " " + got.post)
        assert.deepEqual([got.place, got.video], ["", false], url)
        assert.equal(got.image, /src='([^']*)/.exec(html)[1], url)
        found.add(new URL(url).hostname)
    }
    assert.equal(found.size, 10)
})

test("One of a post: Instagram says the place in the address, or by how far the picture is moved", () => {
    const post = "https://www.instagram.com/p/DgqSvVqn29N/"
    const slide = (n, x) => `<li id=l${n} style="transform: translateX(${x}px)"><img id=p${n} src="https://scontent.cdninstagram.com/v/9487_1867_77${n}_n.jpg"></li>`
    // At number 7 of 10, with the ones next to it in the page.
    const html = `<article><ul>${slide(6, 3000)}${slide(7, 3600)}${slide(8, 4200)}</ul><button id=next></button><a href="/p/DgqSvVqn29N/">1 h</a></article>`
    const boxes = { l6: [-600, 0, 600, 600], p6: [-600, 0, 600, 600], l7: BIG, p7: BIG, l8: [600, 0, 600, 600], p8: [600, 0, 600, 600], next: [560, 280, 30, 30] }
    const image = "https://scontent.cdninstagram.com/v/9487_1867_777_n.jpg"
    for (const url of [post, "https://www.instagram.com/"]) assert.deepEqual(one(url, html, boxes, "p7"), { post, place: "7", video: false, image }, url)
    assert.deepEqual(one(post, html, boxes, "next"), { post, place: "7", video: false, image })  // The arrow is on top of it.
    assert.equal(one(post + "?img_index=7", html, boxes, "p7").place, "7")
    assert.equal(one(post + "?img_index=2", "<div id=x></div>", { x: BIG }, "x").place, "2")
    // On its way from one to the next: then only the picture tells.
    assert.equal(one(post, html.replace("3600px", "3400px"), boxes, "p7").place, "")
})

test("One of a post: X puts the picture behind one that can be seen through, and links to its number", () => {
    const src = "https://pbs.twimg.com/media/DGghkJwVYAA8UFT?format=jpg&name=small", tweet = "https://x.com/a/status/894001459754180609"
    const html = `<article data-testid=tweet><a href="/a/status/894001459754180609/photo/2"><div id=box><div id=behind></div><img id=x src="${src}"></div></a>
        <a href="/a/status/894001459754180609"><time>1h</time></a></article>`
    const got = one("https://x.com/home", html, { box: BIG, behind: BIG, x: BIG }, "x", { x: { opacity: "0" }, behind: { backgroundImage: `url("${src}")` } })
    assert.deepEqual(got, { post: tweet, place: "2", video: false, image: src })
})

test("One of a post: a video, by its still", () => {
    const url = "https://mastodon.social/@Gargron/117836567239385294"
    const got = one(url, `<video id=x poster="https://files.mastodon.social/cache/99887766554433.png" src="blob:https://mastodon.social/1"></video>`, { x: BIG }, "x")
    assert.deepEqual(got, { post: url, place: "", video: true, image: "https://files.mastodon.social/cache/99887766554433.png" })
    // What only the page has is no use to save.py.
    assert.deepEqual(one(url, `<video id=x src="blob:https://mastodon.social/1"></video>`, { x: BIG }, "x"), { post: url, place: "", video: true, image: "" })
})

test("One of a post: on the words it is the only picture that shows, and otherwise the whole post", () => {
    const url = "https://www.threads.com/@nasa/post/DgqUeutEh_9", img = n => `<img id=p${n} src="https://scontent.cdninstagram.com/${n}.jpg">`
    const boxes = { box: [0, 0, 600, 700], words: [0, 620, 600, 40], face: [0, 660, 40, 40], p1: BIG }
    const html = `<div id=box>${img(1)}<img id=face src="https://scontent.cdninstagram.com/face.jpg"><p id=words>Words</p></div>`
    assert.equal(one(url, html, boxes, "words").image, "https://scontent.cdninstagram.com/1.jpg")
    assert.deepEqual(one(url, html.replace("<p ", img(2) + "<p "), { ...boxes, p1: [0, 0, 300, 600], p2: [300, 0, 300, 600] }, "words"), { post: url })
    assert.deepEqual(one(url, "<p id=words>Words</p>", { words: BIG }, "words"), { post: url })
})

test("One of a post: a site with only one in a post gives the link as it was", () => {
    assert.deepEqual(one("https://www.youtube.com/watch?v=dQw4w9WgXcQ", "<video id=x poster='https://i.ytimg.com/a.jpg'></video>", { x: BIG }, "x"), { post: "https://www.youtube.com/watch?v=dQw4w9WgXcQ" })
})

test("What the pointer is on: a box that shuts off the page, inside web components", () => {
    const { window } = new JSDOM("<p>Text</p><x-page></x-page>", { url: "https://example.com/" }), { document } = window
    const hoveredIn = new Function(core + "; return hoveredIn")(), outer = document.querySelector("x-page")
    outer.attachShadow({ mode: "open" }).innerHTML = "<x-box></x-box>"
    const within = outer.shadowRoot.querySelector("x-box").attachShadow({ mode: "open" })
    within.innerHTML = "<dialog open><img src='/large.jpg' width=600 height=400></dialog>"
    assert.ok(!hoveredIn(document), "the pointer isn't on the page")
    // The browser says so only inside the last one of them.
    const find = within.querySelectorAll.bind(within)
    within.querySelectorAll = what => what.startsWith(":hover") ? find("dialog, img") : find(what)
    assert.equal(hoveredIn(document), outer)
    assert.match(resolve(sites, window.location, document, outer), /^https:\/\/example\.com\/large\.jpg#/)
})

test("Any site: words without a box of their own, on top of a picture", () => {
    const page = layered(`<div id=card><img id=photo src="/photo.jpg"><div id=bar><span id=words style="display: contents">Title</span></div></div>
        <a id=film href="/film.mp4" style="display: contents">Film</a>`, { card: [0, 0, 400, 300], photo: [0, 0, 400, 300], bar: [0, 240, 400, 60], words: [0, 0, 0, 0] })
    assert.equal(page.at("words"), "https://example.com/photo.jpg")
    assert.equal(page.at("film"), "https://example.com/film.mp4", "a link is still a link")
})

test("Any site: the slides that a carousel has cut off aren't under the link of the card", () => {
    const slides = [1, 2, 3].map(n => `<img id=p${n} src="/${n}.jpg">`).join("")
    const card = (at, wide = 300) => layered(`<div id=card style="position: relative"><div id=row style="overflow-x: hidden">${slides}</div><p>Words</p><a id=link href="/ad/1"></a></div>`,
        { card: [0, 0, 640, 200], row: [0, 0, 300, 200], link: [0, 0, 640, 200], p1: [at, 0, wide, 200], p2: [at + wide, 0, wide, 200], p3: [at + 2 * wide, 0, wide, 200] }).at("link")
    assert.equal(card(0), "https://example.com/1.jpg")
    assert.equal(card(-300), "https://example.com/2.jpg")
    // Some of the next one shows: only the browser knows which.
    assert.equal(card(0, 250), "")
})

test("Any site: a card that is half out of a list that scrolls gives its own picture, and not what is below the list", () => {
    const list = [0, 0, 500, 200], next = [0, 210, 400, 300], above = [0, -310, 400, 300]
    for (const top of [160, -160]) {
        const page = layered(`<div id=list style="overflow-x: auto"><div id=card style="position: relative"><img id=photo src="/photo.jpg"><div id=layer style="position: absolute"></div></div></div><img id=next src="/next.jpg"><img id=above src="/above.jpg">`,
            { list, card: [0, top, 500, 200], photo: [0, top, 450, 200], layer: [0, top, 500, 200], next, above }), all = page.document.elementsFromPoint
        page.document.elementsFromPoint = (x, y) => all(x, y).filter(e => (y >= 0 && y < 200) || !e.closest("#list"))  // As browsers do.
        assert.equal(page.at("layer"), "https://example.com/photo.jpg")
    }
})

test("Any site: a slide that is there before its picture, in the carousels many sites use", () => {
    for (const name of ["data-lazy", "data-lazy-src", "data-lazy-srcset", "data-flickity-lazyload", "data-flickity-lazyload-srcset", "data-splide-lazy"]) {
        const page = placed(`<img id=x ${name}="/large.jpg"><img id=y ${name.replace("srcset", "src")}="true">`, { x: [0, 0, 600, 300], y: [0, 400, 600, 300] })
        assert.deepEqual(["x", "y"].map(id => page.at(id).split("#")[0]), ["https://example.com/large.jpg", ""], name)
        const { document, location } = page.dom.window, { links } = resolve(sites, location, document, null, true)
        assert.deepEqual(links.map(link => link.split("#")[0]), ["https://example.com/large.jpg"], name)
    }
})

test("Any site: the only picture in a row, under a clear layer that is much wider", () => {
    const at = (more, wide = 250, id = "layer") => layered(`<div id=row><img id=photo src="/photo.jpg"><div id=layer></div>${more}</div>`,
        { row: [0, 0, 1100, 280], photo: [0, 0, wide, wide], layer: [0, 0, 1100, 280], ...(/other/.test(more) && { other: [600, 0, 250, 250] }) }).at(id)
    assert.equal(at(""), "https://example.com/photo.jpg")
    // Which one, or whether it was a picture at all, only the browser knows.
    assert.deepEqual([at("<img id=other src='/other.jpg'>"), at("<p>Words</p>"), at("", 60), at("", 250, "row")], ["", "", "", ""])
})

test("Any site: words and what has no box cut no picture off, whatever the style sheet says", () => {
    for (const [display, link] of [["inline", ""], ["contents", ""], ["block", "/story"]]) {
        const page = layered(`<div><a id=wrap href="/story" style="overflow-x: hidden; display: ${display}"><img id=photo src="/photo.jpg" style="pointer-events: none"></a><span id=layer></span></div>`,
            { wrap: [0, 300, 400, 0], photo: [0, 0, 400, 300], layer: [0, 0, 400, 300] })
        assert.equal(page.at("layer"), link ? "" : "https://example.com/photo.jpg", display)
    }
})

test("Any site: of pictures in the same place that don't react to the pointer, the one the style sheet puts on top", () => {
    const place = "position: absolute; pointer-events: none; z-index: ", box = [0, 0, 600, 300]
    const on = (...order) => layered(`<div id=box>${order.map((z, n) => `<div style="${place}${z}"><img id=p${n} src="/${n}.jpg" style="pointer-events: none"></div>`).join("")}</div>`, { box, p0: box, p1: box, p2: box }).at("box")
    assert.equal(on(1, 5, 1), "https://example.com/1.jpg")
    assert.equal(on(1, 1, 1), "https://example.com/2.jpg")
})

test("Any site: a box over the page, with words the page puts in it, isn't the picture behind it", () => {
    const page = layered(`<img id=photo src="/photo.jpg"><x-dialog><p id=words>Words</p></x-dialog>`, { photo: [0, 0, 900, 700], words: [200, 150, 500, 200] })
    assert.equal(page.at("words"), "https://example.com/photo.jpg")
    page.document.querySelector("x-dialog").attachShadow({ mode: "open" }).innerHTML = `<div style="position: fixed"><div style="background: rgb(255, 255, 255)"><slot></slot></div></div>`
    assert.equal(page.at("words"), "")
})

test("A cookie box in the way: Cookie Information's is long, and says so only in its names", () => {
    const news = "https://news.example.com/1", { window } = new JSDOM(`<div id=coiOverlay style="position: fixed"><div id=coi-banner-wrapper aria-modal=true>
        <p id=x class=coi-banner__maintext>Vi bruker cookies</p><button>Godta alle</button><p>${"Informasjonskapsel fra en leverandør. ".repeat(200)}</p></div></div>`, { url: news })
    const on = window.document.querySelector("#x")
    assert.equal(resolve(sites, window.location, window.document, on), news + "#grabbit-from=" + encodeURIComponent(news) + "&grabbit-consent")
})

test("One of a post: several under one layer, and only the browser knows where on it the pointer is", () => {
    const url = "https://bsky.app/profile/a.com/post/3n5dq3lamd22r", img = n => `<img id=p${n} src="https://cdn.bsky.app/img/${n}.jpg">`
    const html = `<article><div id=row style="overflow-x: hidden">${img(1)}${img(2)}<div id=layer></div><button id=next></button></div></article>`
    const boxes = { row: [0, 0, 800, 300], layer: [0, 0, 800, 300], next: [750, 130, 40, 40], p1: [0, 0, 600, 300], p2: [600, 0, 600, 300] }
    assert.deepEqual(one(url, html, boxes, "layer"), { post: url })
    // The arrow is on one of them. And one that is cut off isn't there.
    assert.equal(one(url, html, boxes, "next").image, "https://cdn.bsky.app/img/2.jpg")
    assert.equal(one(url, html, { ...boxes, row: [0, 0, 600, 300], layer: [0, 0, 600, 300] }, "layer").image, "https://cdn.bsky.app/img/1.jpg")
})

test("One of a post: a picture the page is about to show, and not the neighbour that shows already", () => {
    const url = "https://bsky.app/profile/a.com/post/3n5dq3lamd22r", img = n => `<img id=p${n} src="https://cdn.bsky.app/img/${n}.jpg">`
    const boxes = { p1: [0, 0, 600, 300], p2: [600, 0, 600, 300] }, both = `<article>${img(1)}${img(2)}</article>`
    assert.equal(one(url, both, boxes, "p2", {}, ["p2"]).image, "https://cdn.bsky.app/img/2.jpg")
    assert.equal(one(url, both.replace("</a", "<div id=over></div></a"), { ...boxes, over: boxes.p2 }, "over", {}, ["p2"]).image, "https://cdn.bsky.app/img/2.jpg")
    // Something that shows in the same place goes first, like the slide a carousel is at.
    assert.equal(one(url, both, { ...boxes, p2: boxes.p1 }, "p2", {}, ["p2"]).image, "https://cdn.bsky.app/img/1.jpg")
})

test("One of a post: the place of the picture itself goes before the one in the page's address", () => {
    const html = `<article><ul>${[1, 2].map(n => `<li id=l${n} style="transform: translateX(${(n - 1) * 600}px)"><img id=p${n} src="https://scontent.cdninstagram.com/${n}_n.jpg"></li>`).join("")}</ul></article>`
    const got = one("https://www.instagram.com/p/DgqSvVqn29N/?img_index=1", html, { l1: [-600, 0, 600, 600], p1: [-600, 0, 600, 600], l2: BIG, p2: BIG }, "p2")
    assert.equal(got.place, "2")
})

test("One of a post: on a list of posts, a video that is in none of them gives no half a link", () => {
    const { window } = new JSDOM(`<video id=x poster="https://i.pinimg.com/a.jpg" width=300 height=500></video>`, { url: "https://www.pinterest.com/ideas/" })
    const x = window.document.querySelector("#x")
    x.getBoundingClientRect = () => ({ left: 0, top: 0, right: 300, bottom: 500, width: 300, height: 500 })
    assert.equal(resolve(sites, window.location, window.document, x, { one: true }), "")
})

test("Any site: a box that says it shuts off the page isn't the video behind it, also when it isn't fixed", () => {
    const boxed = says => layered(`<video id=film src="/film.mp4"></video><div ${says} style="position: relative"><div style="background: rgb(255, 255, 255)"><span id=words>Words</span></div></div>`,
        { film: [0, 0, 400, 300], words: [20, 100, 350, 80] }).at("words")
    assert.equal(boxed("aria-modal=true"), "")
    assert.match(boxed(""), /film\.mp4/, "without that, it's a caption")
})

test("A cookie box in the way: Tumblr's is a frame without an address, in something with a name", () => {
    const page = "https://www.tumblr.com/explore/trending", { window } = new JSDOM(`<div id=cmp-app-container><div><div class=cmp-components-modal__screen-overlay style="position: fixed">
        <div class=cmp-components-modal__frame><iframe id=x></iframe></div></div></div></div><div class=cmp-image style="position: fixed"><p id=y>Words</p></div>`, { url: page })
    const at = id => resolve(sites, window.location, window.document, window.document.getElementById(id))
    assert.equal(at("x"), page + "#grabbit-from=" + encodeURIComponent(page) + "&grabbit-consent")
    assert.equal(at("y"), "", "many sites use cmp- for anything")
})

test("One of a post: on the words of one with several pictures, never the picture of the next post", () => {
    const img = n => `<img id=p${n} src="https://files.mastodon.social/${n}.jpg">`, time = n => `<a class=status__relative-time href="/@Gargron/11690626009318323${n}">1h</a>`
    const html = `<main><div class=status>${time(0)}<p id=words>Words</p>${img(1)}${img(2)}</div><div class=status>${time(1)}${img(3)}</div></main>`
    // Small ones side by side in the first, and a large one in the next.
    const boxes = { words: [0, 0, 600, 40], p1: [0, 40, 290, 160], p2: [300, 40, 290, 160], p3: [0, 240, 580, 380] }
    assert.deepEqual(one("https://mastodon.social/@Gargron", html, boxes, "words"), { post: "https://mastodon.social/@Gargron/116906260093183230" })
})

test("Any site: slides that lie over each other, each with a link on top of it", () => {
    const slides = [1, 2].map(n => `<div><img id=p${n} src="/${n}.jpg"><a id=link${n} href="/story/${n}"></a></div>`).join("")
    // The middle of the first is under the second.
    const first = [0, 0, 400, 300], second = [180, 0, 400, 300], boxes = { p1: first, link1: first, p2: second, link2: second }
    const page = layered(slides, boxes)
    assert.deepEqual(["link1", "link2"].map(id => page.at(id)), ["https://example.com/1.jpg", "https://example.com/2.jpg"])
    const url = "https://bsky.app/profile/a.com/post/3n5dq3lamd22r", post = slides.replaceAll("/story", url).replaceAll('src="', 'src="https://cdn.bsky.app/img')
    assert.equal(one(url, `<article>${post}</article>`, boxes, "link1").image, "https://cdn.bsky.app/img/1.jpg")
    // A picture on top of what dims the page is the one that shows.
    const box = layered(`<main><img id=page src="/page.jpg"></main><div id=dim></div><img id=large src="/large.jpg">`, { page: [0, 0, 1000, 700], dim: [0, 0, 1000, 700], large: [100, 50, 800, 600] })
    assert.equal(box.at("dim"), "https://example.com/large.jpg")
})

test("Any site: the arrow beside the picture in a gallery that is open over the page", () => {
    const all = [0, 0, 1000, 700], now = [100, 50, 800, 600], arrow = [930, 300, 60, 60], sign = `<svg id=sign width=60 height=60 viewBox="0 0 60 60"><path d="M1 1h9"/></svg>`
    const at = (gallery, more = {}) => {
        const page = layered(`<main><img id=page src="/page.jpg"></main>${gallery}`, { page: all, gallery: all, dim: all, now, next: arrow, sign: arrow, ...more })
        const { document } = page, under = document.elementsFromPoint
        document.elementsFromPoint = (x, y) => x >= 0 ? under(x, y) : []  // As browsers do outside the window.
        return page.at("sign")
    }
    const inside = `<div id=dim></div><img id=before src="/1.jpg"><img id=now src="/2.jpg"><button id=next>${sign}</button>`
    // The slides before and after are there too, outside the window.
    for (const how of [`style="position: fixed; z-index: 100000"`, `role=dialog aria-modal=true`]) {
        assert.equal(at(`<div id=gallery ${how}>${inside}</div>`, { before: [-900, 50, 800, 600] }), "https://example.com/2.jpg", how)
    }
    // Two of them, and then the picture of the page behind it is no answer either.
    assert.match(at(`<div id=gallery role=dialog>${inside}</div>`, { now: [100, 50, 390, 600], before: [510, 50, 390, 600] }), /^data:image\/svg/)
    // A small copy of one of them is itself, and so is a button in an ordinary page.
    const small = `<b id=sign style="background-image: url(/small.jpg)"></b>`, low = [450, 610, 96, 72]
    assert.equal(at(`<dialog open id=gallery>${inside.replace(sign, small)}</dialog>`, { before: [-900, 50, 800, 600], next: low, sign: low }), "https://example.com/small.jpg")
    assert.match(at(`<div id=gallery>${inside}</div>`, { page: [0, 0, 0, 0], before: [-900, 50, 800, 600] }), /^data:image\/svg/)
})

test("Any site: a sign in its own size, in a link over all of a picture", () => {
    const all = [0, 0, 800, 600], at = (style, html = "") => layered(`<div><img id=photo src="/photo.jpg"></div><div><a id=link href="" style="${style}">${html}</a></div>`, { photo: all, link: [280, 0, 520, 600] }).at("link")
    for (const sign of ["", "background-size: auto", "background-size: 32px 60px"]) {
        assert.equal(at(`background-image: url(/next.png); background-repeat: no-repeat; ${sign}`), "https://example.com/photo.jpg", sign)
    }
    // One that fills it is what shows there.
    for (const picture of ["cover", "100%", "520px 600px"]) {
        assert.equal(at(`background-image: url(/other.jpg); background-repeat: no-repeat; background-size: ${picture}`), "https://example.com/other.jpg", picture)
    }
    // So is the large picture that shops move around on top of the small one (ElevateZoom, Magnify).
    for (const place of ["-600px -750px", "0px 0px", "40px -750px"]) {
        assert.equal(at(`background-image: url(/large.jpg); background-repeat: no-repeat; background-position: ${place}`), "https://example.com/large.jpg", place)
    }
    for (const place of ["100% 48%", "center", "12px 12px"]) {
        assert.equal(at(`background-image: url(/next.png); background-repeat: no-repeat; background-position: ${place}`), "https://example.com/photo.jpg", place)
    }
    // And with nothing under it, it is what was pointed at.
    assert.equal(layered(`<a id=link style="background-image: url(/logo.png); background-repeat: no-repeat"></a>`, { link: [0, 0, 300, 100] }).at("link"), "https://example.com/logo.png")
})

test("Any site: a layer on a picture, with its middle below the window", () => {
    const at = (html, boxes, id) => {
        const page = layered(html, boxes), { document } = page, all = document.elementsFromPoint, { innerWidth, innerHeight } = document.defaultView
        document.elementsFromPoint = (x, y) => x < innerWidth && y < innerHeight ? all(x, y) : []  // As browsers do.
        return page.at(id)
    }
    const low = [0, 500, 600, 600], picture = n => `<div><img id=p${n} src="/${n}.jpg"></div>`
    assert.equal(at(`<div><div id=photo style="background: url(/photo.jpg) no-repeat"></div><div id=layer></div></div>`, { photo: low, layer: low }, "layer"), "https://example.com/photo.jpg")
    // One that is larger than the window, with several in it. The first is in the middle of what shows, and the pointer can be on the next.
    const all = { all: [0, 0, 1000, 2100], p1: [-1000, 0, 3000, 690], p2: [-1000, 705, 3000, 690], p3: [-1000, 1410, 3000, 690] }
    assert.equal(at(`<section id=all>${[1, 2, 3].map(picture).join("")}</section>`, all, "all"), "")
})

test("One of a post: what is far down in a long feed isn't asked whether it shows, which takes long", () => {
    const url = "https://bsky.app/profile/a.com/post/3n5dq3lamd22r", img = n => `<article><img id=p${n} src="https://cdn.bsky.app/img/${n}.jpg"><div id=layer${n}></div></article>`
    const { document } = layered(`<main>${img(1)}${img(2)}</main>`, { p1: BIG, layer1: BIG, p2: [0, 5000, 600, 600], layer2: [0, 5000, 600, 600] })
    let asked = 0
    document.querySelector("#p2").checkVisibility = () => Boolean(++asked)
    assert.match(resolve(sites, new URL(url), document, document.querySelector("#layer1"), { one: true }), /grabbit-image=https%3A%2F%2Fcdn\.bsky\.app%2Fimg%2F1\.jpg/)
    assert.equal(asked, 0)
})
