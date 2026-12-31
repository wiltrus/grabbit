// Run locally by Aside when the hotkey is pressed.
// Prints GRABBIT:<link> for the post, picture or video under the pointer, or nothing if there is none.
// GRABBIT-UNREADABLE if Aside doesn't let anyone read the page.
// GRABBIT-HIDDEN if it's in a private window. Aside then gives the page in the window behind.
// GRABBIT-SEEN:{page, seen} when there is nothing to take, for Grabbit's log on this Mac. See Sources/Misses.swift.
// The link is https, or data: for what has no address on the web: a drawing that is part of the page, or a
// picture that only this page has.
// For Save All Pictures, Grabbit turns on WHOLE PAGE below. Then it prints
// GRABBIT-PAGE:{page, title, links} instead, and never a GRABBIT: line.
// For Save Video Frame, it turns on MOMENT. Then the line is the picture a video shows right now, as a data: link,
// or the video's file and how far into it the picture is, when only Grabbit can read that file.
// When a site turned Grabbit away from a file, Grabbit puts links in place of FILES below. Then the browser,
// which has the login, fetches the first of them that is a file.
// When the rabbit is pulled out of the menu bar, Grabbit puts a name for it in place of PULL, and keeps the line to
// Aside open. See the end of this file.
//
// The sites come from the sites/*.json files. Grabbit puts them in place of /*SITES*/[] before
// the script runs. See docs/adding-a-site.md. With "Save every picture in a post" off, each of them is marked "alone".
const pull = /*PULL*/null
// The window under the pointer, or else the one in front: [where it is on the screen, how many Aside has in that place].
const front = /*WINDOW*/null
// The address of the page that the window to pick pictures from is open for. See the end of this file.
const shelfPage = /*SHELF*/null
let tab

// Is this the page in the window in that place on the screen?
const isIn = (tab, frame) => tab.evaluate(frame => [screenX, screenY, outerWidth, outerHeight].every((n, i) => Math.abs(n - frame[i]) < 4), frame)
// Aside says that every page shows, also the one behind another window, and nothing about private windows. But it does
// say which window someone is in, for as long as Aside itself is in front: of all the tabs there, not just the one that
// shows. That can be a page it keeps to itself, and then it's the only one left out.
const inUse = tabs => tabs.filter(one => one.focusedWindow !== false)

if (!pull && !shelfPage) {
    let kept
    try { tab = await attachActiveBrowserTab() } catch (e) { kept = e }
    const tabs = await listBrowserTabs().catch(() => [])
    if (front && tabs.length && !inUse(tabs).length && !(front[1] === 1 && tab && await isIn(tab, front[0]).catch(() => true))) {
        console.log("GRABBIT-HIDDEN")
        throw new Error("private")
    }
    // Aside keeps some pages to itself, like its settings. Then Grabbit can say so.
    if (kept) { console.log("GRABBIT-UNREADABLE"); throw kept }
}
const pick = asked => {
    const { outside, at, pull, again, now } = asked || {}
    const SITES = /*SITES*/[]

    // <core>
    // tests/capture.test.mjs runs everything between the core markers.
    // task is only for the commands apart from the shortcut. true is Save All Pictures: then the answer is
    // {title, links} for every picture, and the pointer doesn't matter. {shelf} is the same for the window to pick from:
    // it remembers those that were given before, and only new ones are. {moment} is Save Video Frame, see moment().
    // {at} is where the rabbit was let go, and with {live} it's still on its way: see follow(). With {one}, what the
    // pointer is on in a post comes after its link: see oneOf().
    function resolve(SITES, location, document, pointed, task) {
        const PREFIX = /^(?:www|mobile|old|new|m)\./
        const full = (pattern, text) => new RegExp("^(?:" + pattern + ")$").test(text)
        if (pointed?.localName === "area") pointed = mapped(document, pointed)
        const expand = (template, m) => template.replace(/\$(\d)/g, (_, n) => (m[+n] || ""))

        // Same rules as save.py: returns the canonical link, or "" if the site doesn't recognise it.
        function normalize(site, href) {
            if (!href) return ""
            let u
            try { u = new URL(href, location.href) } catch (e) { return "" }
            if (u.protocol !== "https:") return ""
            const home = u.hostname === location.hostname && homeOf(site)
            const host = home || u.hostname.toLowerCase().replace(PREFIX, "")
            for (const rule of site.rules) {
                if (!full(rule.host, host)) continue
                const m = new RegExp("^(?:" + rule.url + ")$").exec(u.pathname + (rule.query ? u.search : ""))
                if (m) return expand(rule.canonical.replace("$h", host), m)
            }
            return ""
        }

        // part: the only pages of that address that are the site, when the rest is something else.
        function isOn(site, host, path) {
            return site.rules.some(rule => full(rule.host, host)) && (!site.part || full(site.part, path))
        }
        // Some blogs have an address of their own, and say in their code what the site they are on calls them: then
        // that is the host. "" on every other page.
        function homeOf(site) {
            const { home } = site.capture || {}, host = location.hostname.toLowerCase().replace(PREFIX, "")
            const element = home && !site.rules.some(rule => full(rule.host, host)) && document.querySelector?.(home.sel)
            return element ? linkOf(home, element) : ""
        }

        // The link a `links` entry finds on an element: its href, the href of the closest `up`, or a
        // link built from an attribute. For that, the first group of `match` goes into `url` as $1,
        // for sites that only keep a post's id in the page, like TikTok's feed.
        function linkOf(entry, element) {
            if (typeof entry === "string") return element.href || element.getAttribute("href")
            const target = entry.up ? element.closest(entry.up) : element
            if (!target) return ""
            if (!entry.attr) return target.href || target.getAttribute("href")
            const m = new RegExp(entry.match || "^(.+)$").exec(target.getAttribute(entry.attr) || "")
            return m ? expand(entry.url || "$1", m) : ""
        }

        // A known site: the post under the pointer, or the open post. Its rules come from sites/*.json.
        function known(site) {
            const capture = site.capture || {}
            const current = normalize(site, location.href)
            if (!pointed) return current

            // A video from another site, in a frame that has its address as a part of its own. That is what was meant, not the post.
            const framed = capture.frame && pointed.localName === "iframe" && new RegExp(capture.frame).exec(pointed.src)
            if (framed) {
                let video = ""
                try { video = leadsTo(decodeURIComponent(framed[1]), SITES) } catch (e) { /* Not an address after all. */ }
                if (video) return video
            }

            // 1. A link right under the pointer. Below an open post there are often others.
            const direct = normalize(site, pointed.closest("a[href]")?.href)
            if (direct) return direct
            if (capture.preferCurrent && current) return current

            // 2. The card (post container) under the pointer.
            const card = (capture.cards || []).map(selector => pointed.closest(selector)).find(Boolean)
            if (card) {
                if (capture.cardAttribute) {
                    const fromAttribute = normalize(site, card.getAttribute(capture.cardAttribute))
                    if (fromAttribute) return fromAttribute
                }
                const found = new Set()
                for (const entry of capture.links || []) {
                    const selector = typeof entry === "string" ? entry : entry.sel
                    // The card itself counts too, for sites that keep the post's id on it.
                    const elements = [...(card.matches(selector) ? [card] : []), ...card.querySelectorAll(selector)]
                    for (const element of elements) {
                        // A blog also links to the ones it has a post from.
                        if (entry.own && element.hostname !== location.hostname) continue
                        const found1 = normalize(site, linkOf(entry, element))
                        if (found1) found.add(found1)
                    }
                    if (found.size && !capture.singleLinkInCard) return [...found][0]
                }
                if (found.size === 1) return [...found][0]
                if (found.size > 1) return ""  // Several posts in one card. Don't guess.
            }

            // 3. The page itself.
            return current
        }

        // The picture or video of a post that the pointer is on. null when a layer lies on several side by side, since only
        // the browser knows where on it the pointer is.
        function partAt() {
            const element = withBox(innermost(pointed)), box = element.getBoundingClientRect(), large = e => /^(?:IMG|VIDEO)$/.test(e?.tagName) && !tooSmall(e, LEAST)
            const all = document.elementsFromPoint ? stack(...spotIn(box, element)) : []
            const under = beneath(element, all, all.filter(e => large(e) && size(e) * 2 >= size(element) && !barOver(e, element)))
            const own = element.closest("img, video"), found = [own, ...under, covered(element)].find(e => large(e) && shows(e))
            if (found && found !== own && !task?.at && besides(found, box, e => large(e) && shows(e))) return null
            // One that the page is about to show is there already, and the others that show are its neighbours.
            return found || [own, ...under].find(large) || onlyLarge(element)
        }
        // Whether there is another one next to it in that box.
        function besides(found, box, counts) {
            const a = seen(found), all = around(found, 12).pop()?.querySelectorAll("img, video") || []
            const inBox = b => Math.min(b.right, box.left + box.width) - Math.max(b.left, box.left) >= 24 && Math.min(b.bottom, box.top + box.height) - Math.max(b.top, box.top) >= 24
            return [...all].some(e => {
                // Where it is comes first: whether it shows takes long to find out, and a feed can have thousands.
                if (e === found || !inBox(e.getBoundingClientRect()) || !counts(e)) return false
                const b = seen(e)
                return inBox(b) && (Math.min(a.right, b.right) - Math.max(a.left, b.left) < 2 || Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) < 2)
            })
        }
        // Which of a post's pictures and videos the pointer is on, for whoever wants only that one: the picture as the page
        // shows it, whether it's a video, and its place in the post when the page says so. save.py knows whether to use it.
        function oneOf(post, media) {
            const said = href => site.place && normalize(site, href) === post && new RegExp(site.place).exec(href)?.[1]
            const place = said(pointed.closest("a[href]")?.href) || (media && slideOf(media)) || said(location.href) || ""
            const film = media?.tagName === "VIDEO"
            const shown = !media ? "" : film ? withPage(media.poster) || withPage(media.currentSrc || media.src) : bestImage(media)
            if (!media && !place) return ""
            return "&grabbit-one" + (place && "=" + place) + (film ? "&grabbit-video" : "")
                + (/^https:/.test(shown) ? "&grabbit-image=" + encodeURIComponent(shown.split("#")[0]) : "")
        }
        // X puts the picture behind an <img> that can be seen through.
        function shows(e) {
            const same = one => e.currentSrc && document.defaultView.getComputedStyle(one).backgroundImage.includes(e.currentSrc)
            return isShowing(e) || [...e.parentElement?.children || []].some(same)
        }
        // On the words of a post: the only large picture that shows there, like the one a carousel is at.
        function onlyLarge(element) {
            for (const box of around(element, 12)) {
                const all = [...box.querySelectorAll("img, video")].filter(e => {
                    const r = e.getBoundingClientRect()
                    return Math.min(r.width, r.height) >= 200 && shows(e) && stack(...middle(r)).includes(e)
                })
                if (all.length) return all.length === 1 ? all[0] : null
                if (site.capture?.cards?.some(card => box.matches(card))) return null  // Further out are other posts.
            }
            return null
        }
        // Instagram has only a few of the pictures in the page at a time, each moved to its place in the row.
        function slideOf(media) {
            const slide = site.capture?.slides && media.closest(site.capture.slides), width = slide?.getBoundingClientRect().width
            const at = /translateX\((\d+(?:\.\d+)?)px\)/.exec(slide?.getAttribute("style") || "")?.[1] / width
            return Math.abs(at - Math.round(at)) < 0.05 ? Math.round(at) + 1 : 0
        }

        // Any other site: the picture or video under the pointer. Never just the page, unless a
        // video plays there, so Grabbit doesn't save junk.
        const PICTURE_FILE = /\.(?:jpe?g|png|webp|gif|avif|heic|heif|tiff?|bmp|ico|jxl|svg)$/i
        const FILM_FILE = /\.(?:mp4|mov|webm|m4v|ogv|avi|wmv|flv|3gp|mpe?g)$/i
        const SOUND_FILE = /\.(?:mp3|m4a|aac|wav|aiff?|flac|ogg|opus)$/i
        // Hardly any browser plays these, but Grabbit can save them.
        const LINKED_FILE = /\.(?:mkv|m3u8|wma)$/i, LINKED_SOUND = /\.(?:caf|midi?)$/i
        // What a picture or a drawing was made in. A page often shows a small copy of it. And a document, which has a picture of its own.
        const LINKED_PICTURE = /\.(?:psd|psb|jp2|tga|exr|dng|eps|ai)$/i, PAPER = /\.pdf$/i
        const isFile = (link, ...kinds) => kinds.some(kind => kind.test(new URL(link).pathname))
        const SVG = "http://www.w3.org/2000/svg", XLINK = "http://www.w3.org/1999/xlink"
        // A frame can be without an address of its own (srcdoc, blob:, about:blank). Then it is that of the page that made it.
        const address = [location.href, document.baseURI, location.origin + "/"].find(link => /^https?:/.test(link)) ?? location.href
        const page = address.split("#")[0]
        const FROM = "#grabbit-from="
        // The extension can look inside a player from another site, and does when it sees this.
        const IN_FRAME = "&grabbit-frame"
        const from = FROM + encodeURIComponent(page)

        // What the pointer is on inside a web component, or in a frame that is part of the page. While something is
        // dragged, and right after, :hover still says where the pointer was before. The place itself doesn't.
        const inside = (root, left = 0, top = 0) => {
            if (!task?.at) return hoveredIn(root)
            const found = root.elementFromPoint?.(task.at.x - left, task.at.y - top)
            return root.contains(found) ? found : null
        }
        const AD_HOST = /^(?:.+\.)?(?:imasdk\.googleapis\.com|gvt1\.com|2mdn\.net|doubleclick\.net|googlesyndication\.com)$/i
        const AD_PATH = /doubleclick\.net|googlesyndication\.com|\/dclk_video_ads\//i

        // An https file link with the page added as #grabbit-from=. Fragments never reach servers.
        // save.py sends the page as the Referer, which many picture servers want.
        function withPage(href) {
            if (!href) return ""  // new URL(undefined) would make a link to "/undefined".
            let u
            try { u = new URL(href, address) } catch (e) { return "" }
            // On a secure page the browser gets such pictures over https too. Old blogs are full of them.
            if (/^https:/.test(address) && !u.port) u.href = u.href.replace(/^http:/, "https:")
            if (u.protocol !== "https:") return ""  // Also skips data: and blob: links.
            u.hash = ""
            return (u.hostname === "format.creatorcdn.com" && !task?.live ? largestOnFormat(u.href) : u.href) + from
        }

        // Format's portfolios sign every size of a picture, so a larger one can't be asked for. But the page has signed
        // ones up to 2500 dots wide in its own data, also when the gallery shows a smaller one. Taken apart as the part
        // of the upload that it shows, the box it is made to fit, the upload, and 1 when all of that part is in it.
        const ON_FORMAT = String.raw`https://format\.creatorcdn\.com/[\w-]+/\d+/\d+/\d+/([\d.]+),([\d.]+),([\d.]+),([\d.]+),(\d+),(\d+)/[\d-]+/([\w-]{36})/\d+/(\d+)/[^"'\s<>?\\]+\?fjkss=exp=\d+~hmac=[0-9a-f]+`
        let onFormat = null
        function largestOnFormat(link) {
            const dots = ([, left, top, right, bottom, width, height, , whole]) => {
                const w = right - left, h = bottom - top, scale = Math.min(1, width / w, height / h)
                return whole === "1" || Math.abs(width / height / (w / h) - 1) < 0.02 ? w * h * scale * scale : 0
            }
            const own = new RegExp("^" + ON_FORMAT).exec(link)
            if (!own) return link
            if (!onFormat) {
                onFormat = new Map()
                for (const m of document.documentElement.innerHTML.replace(/\\\//g, "/").matchAll(new RegExp(ON_FORMAT, "g"))) {
                    if (dots(m) > (onFormat.get(m[7])?.size || 0)) onFormat.set(m[7], { size: dots(m), link: m[0] })
                }
            }
            const best = onFormat.get(own[7])
            return best && best.size > dots(own) * 1.05 ? best.link : link
        }

        // A picture's link often doesn't say that it is one, and some servers don't answer when save.py has to ask.
        function asPicture(link) {
            return /^https:/.test(link) && !isFile(link, PICTURE_FILE, FILM_FILE, SOUND_FILE) ? link + "&grabbit-picture" : link
        }

        // What a link leads to, as far as it says so itself: "picture", "video", "sound" or "post".
        function kindOf(link) {
            if (!/^https:/.test(link)) return { "data:image": "picture", "data:video": "video", "data:audio": "sound" }[link.split("/")[0]] || ""
            if (isFile(link, SOUND_FILE, LINKED_SOUND)) return "sound"
            if (isFile(link, FILM_FILE)) return "video"
            if (isFile(link, PICTURE_FILE, LINKED_PICTURE) || link.includes("&grabbit-picture")) return "picture"
            const { hostname, pathname } = new URL(link), host = hostname.replace(PREFIX, "")
            const from = SITES.find(site => normalize(site, link)) || SITES.find(site => isOn(site, host, pathname))
            if (!from) return ""
            // A site where a video is what it looks for first, and never pictures in the page, is there for videos.
            const ways = from.download?.methods || [], films = ways[0] === "video" && !ways.includes("page") && !/\/photo\b/.test(pathname)
            return films || /\/(?:video|reel|watch)\b/.test(pathname) ? "video" : "post"
        }

        function mediaLink(href) {
            const found = withPage(href)
            if (found && isFile(found, SOUND_FILE, LINKED_SOUND) && pointed?.closest("img, picture, video")) return ""
            // On the front page of a document it's that picture, as large as one. On a sign, and on the words, it's the document.
            const front = found && isFile(found, PAPER) && pointed?.closest("img, picture, video")
            if (front && !tooSmall(front, 100)) return ""
            // Far more companies than drawings end in .ai, and a link to one of those often has its logo in it.
            if (found && isFile(found, /\.ai$/i) && pointed?.closest("a[href]")?.querySelector("img, picture, video, svg, [style*=background]")) return ""
            return found && isFile(found, PICTURE_FILE, FILM_FILE, SOUND_FILE, LINKED_FILE, LINKED_SOUND, LINKED_PICTURE, PAPER) ? found : ""
        }

        // Icons and avatars. Without layout (and in tests) sizes are unknown, so only known sizes count.
        function tooSmall(element, least = 64) {
            const box = element.getBoundingClientRect ? element.getBoundingClientRect() : {}
            const width = box.width || +element.getAttribute("width") || element.naturalWidth || 0
            const height = box.height || +element.getAttribute("height") || element.naturalHeight || 0
            const side = Math.max(width, height)
            return side > 0 && side < least
        }

        // A drawing is as sharp at any size, so a small one is worth having too.
        const DRAWING = 24
        // All the links of a page go in one message.
        const MOST = 900000
        const MOST_DRAWN = 20e6

        // A picture written into the page as data:image/svg+xml instead of a link to a file. One with nothing
        // in it only keeps the place for another picture.
        function svgData(url) {
            const m = /^data:image\/svg\+xml([;,][^,]*)/i.exec(url || "")
            if (!m || url.length >= MOST_DRAWN) return ""
            let text = url.slice(url.indexOf(",") + 1)
            try { text = /;base64/i.test(m[1]) ? atob(decodeURIComponent(text)) : decodeURIComponent(text) } catch (e) {}
            return DRAWS.test(text) ? url.replace(/#/g, "%23") + from : ""
        }
        const DRAWS = /<(?:\w+:)?(?:path|rect|circle|ellipse|line|polyline|polygon|text|image|use|foreignObject)\b/i

        // What has no address on the web: a picture a script has put together (blob:) or written into the page
        // (data:), and what is painted on a <canvas>. The picture itself goes along then, as data:.
        const ONLY_HERE = /^(?:blob:|data:image\/(?!svg))/i
        // grabbit-host takes 64 MB, and base64 makes a third more of it.
        const MOST_HANDED = 60e6
        const CANVAS = "canvas:"
        const shownBy = new Map(), handed = new Map()
        let heavy = 0  // How large one was that is more than that.
        // Its address, until it's clear that this is the one. Small ones only keep the place for the real picture.
        function onlyHere(img) {
            const src = img.currentSrc || img.src || ""
            if (!ONLY_HERE.test(src) || Math.max(img.naturalWidth, img.naturalHeight) < 100) return ""
            shownBy.set(src, [img])
            return src
        }
        function handOver(src) {
            // Reading one is slow, and it can be asked for several times.
            if (!handed.has(src)) {
                const file = src.startsWith("data:") ? src : src !== CANVAS && bytesOf(src), layers = shownBy.get(src) || []
                handed.set(src, file && file.length < MOST_HANDED ? file : src === CANVAS ? onCanvas(layers) : painted(...layers))
            }
            const file = handed.get(src)
            return file && file.length < MOST_HANDED ? file + from + (file === SHOT ? AS_SHOWN : "") : ""
        }
        // What nobody can read, but anyone can see: a 3D view, a picture from another site painted on a canvas, or a map made
        // of a hundred small ones. The browser can take a picture of the page as it shows, and that part of it is it. This
        // only says which part. See grabbitReady().
        const SHOT = "data:image/png,", AS_SHOWN = "&grabbit-shot"
        function asShown(e) {
            globalThis.grabbitShot = { element: e, box: () => shownOf(e), flash: () => flash(document, e, "data:,") }
            return SHOT
        }
        function onCanvas(layers) {
            if (layers[0].tagName !== "CANVAS") return asShown(layers[0])
            const looks = layers.map(lookOf)
            if (looks.includes("locked")) return asShown(layers[0])
            const deep = layers.filter((e, n) => looks[n] === "empty" && is3D(e))
            if (!deep.length) return painted(...layers)
            // The browser throws a 3D view away once it shows. It is there right after the page has painted it, for as long as
            // the page paints it again and again.
            const [file] = filesOf([CANVAS], () => deep.some(e => lookOf(e) === "empty") ? "" : painted(...layers))
            return file || asShown(deep[0])
        }
        // A canvas is either flat or 3D, and one that is 3D has nothing flat to give. One that is neither yet has no size of its own.
        function is3D(e) {
            try { return (e.width !== 300 || e.height !== 150) && !e.getContext("2d") } catch (error) { return true }
        }
        // The file as it is. Not for a stream (a video that comes in pieces), and some pages don't let scripts read one.
        function bytesOf(src) {
            const ask = range => {
                const request = new document.defaultView.XMLHttpRequest()
                request.open("GET", src, false)
                if (range) request.setRequestHeader("Range", range)
                // Each byte becomes one character. Firefox then says that the file is text.
                else request.overrideMimeType("text/plain; charset=x-user-defined")
                request.send()
                return request
            }
            try {
                const first = ask("bytes=0-0"), size = +/\/(\d+)$/.exec(first.getResponseHeader("content-range") || "")?.[1]
                if (size * 4 / 3 > MOST_HANDED) { heavy = size; return "" }
                const type = (first.getResponseHeader("content-type") || "application/octet-stream").split(";")[0]
                const text = ask().responseText, parts = []
                if (!text || !/^(?:(?:image|video|audio)\/|application\/(?:octet-stream|ogg)$)/.test(type)) return ""
                for (let i = 0; i < text.length; i += 8192) {
                    const codes = new Array(Math.min(8192, text.length - i))
                    for (let n = 0; n < codes.length; n++) codes[n] = text.charCodeAt(i + n) & 255
                    parts.push(String.fromCharCode(...codes))
                }
                return "data:" + type + ";base64," + btoa(parts.join(""))
            } catch (e) { return "" }
        }
        // "empty" when it's all one colour, and "locked" when something on it comes from another site.
        function lookOf(e) {
            const small = document.createElement("canvas")
            small.width = small.height = 32
            try {
                const look = small.getContext("2d", { willReadFrequently: true })
                look.clearRect(0, 0, 32, 32)
                look.drawImage(e, 0, 0, 32, 32)
                const dots = new Uint32Array(look.getImageData(0, 0, 32, 32).data.buffer)
                return e.tagName !== "CANVAS" || dots.some(dot => dot !== dots[0]) ? "painted" : "empty"
            } catch (error) { return e.tagName === "CANVAS" && !(e.width && e.height) ? "empty" : "locked" }
        }
        // One or more things on the page, painted on top of each other as they lie there, as a picture. "" when one
        // comes from another site, which can't be read, or when there is nothing.
        function painted(...layers) {
            const seen = layers.filter(e => lookOf(e) === "painted")
            if (!seen.length) return ""
            const copy = document.createElement("canvas"), size = e => [e.naturalWidth || e.width, e.naturalHeight || e.height]
            const largest = seen.reduce((a, b) => size(b)[0] > size(a)[0] ? b : a), box = largest.getBoundingClientRect()
            ;[copy.width, copy.height] = size(largest)
            const scale = copy.width / (box.width || copy.width)
            for (const e of seen) {
                const r = e.getBoundingClientRect(), same = e === largest || !r.width
                copy.getContext("2d").drawImage(e, ...(same ? [0, 0] : [(r.left - box.left) * scale, (r.top - box.top) * scale, r.width * scale, r.height * scale]))
            }
            const file = copy.toDataURL("image/png"), smaller = file.length < MOST_HANDED ? file : copy.toDataURL("image/jpeg", 0.95)
            return smaller.startsWith("data:image/") ? smaller : ""  // "data:," when it's larger than a browser can paint.
        }

        // The video under the pointer, or the largest one on the screen, if it has something to show. moment "look" only
        // tells about it, so the right frame of the page can be asked. "take" gives the picture it shows right now, at the
        // size it plays and without the player's buttons, with the post or page it is from and how far into it that is.
        // The browser lets no page read the pictures of a video from another site. Then it is the file, for save.py to look in.
        // asked: when the shortcut was pressed. A busy page answers late, and then a video that plays has gone on.
        function moment({ moment, from: top, asked }) {
            const view = document.defaultView, all = [], box = e => e.getBoundingClientRect()
            const size = e => {
                const r = box(e)
                return Math.max(0, Math.min(r.right, view.innerWidth) - Math.max(r.left, 0)) * Math.max(0, Math.min(r.bottom, view.innerHeight) - Math.max(r.top, 0))
                    * (e.paused ? 1 : 3)  // One that plays, unless it's a small one beside a film that is held.
            }
            const look = root => {
                for (const e of root.querySelectorAll("*")) {
                    const within = shadowOf(e)
                    if (within) look(within)
                    // YouTube's advertisements play in the same player as the video.
                    if (e.tagName !== "VIDEO" || isAd(e.currentSrc) || e.closest(".ad-showing")) continue
                    // One that waits to be started shows its poster, and isn't a video yet to whoever looks at it.
                    const started = !e.poster || e.currentTime > 0 || e.played.length
                    if (started && e.videoWidth && e.readyState > 1 && size(e) && isShowing(e)) all.push(e)
                }
            }
            if (!isAd(location.href)) look(document)
            const middleIn = (a, b) => {
                const x = (a.left + a.right) / 2, y = (a.top + a.bottom) / 2
                return x >= b.left && x <= b.right && y >= b.top && y <= b.bottom
            }
            const over = e => pointed ? +(e === pointed || middleIn(box(pointed), box(e)) || middleIn(box(e), box(pointed))) : 0
            const video = all.sort((a, b) => over(b) - over(a) || size(b) - size(a))[0]
            if (!video) return moment === "look" ? null : ""
            let depth = 0
            for (let w = view; w !== w.parent; w = w.parent) depth++
            if (moment === "look") return { over: over(video), size: size(video), depth }
            pointed = video
            // A broadcast has no beginning, so there it is the time of the day.
            const now = new Date(), live = video.duration === Infinity || video.currentTime > 1e6
            const seconds = live ? now.getHours() * 3600 + now.getMinutes() * 60 + now.getSeconds() : video.currentTime
            const from = FROM + encodeURIComponent(site && known(site) || top || page)
            const late = asked && !video.paused ? (Date.now() - asked) / 1000 : 0
            const at = "&grabbit-at=" + seconds.toFixed(2) + (live ? "&grabbit-live" : "") + (late > 1 ? "&grabbit-late=" + late.toFixed(1) : "")
            flash(document, video, "data:,")
            const picture = document.createElement("canvas")
            picture.width = video.videoWidth
            picture.height = video.videoHeight
            try {
                const paint = picture.getContext("2d")
                paint.drawImage(video, 0, 0, picture.width, picture.height)
                // A locked video (DRM) is only black.
                if (video.mediaKeys && !painted(picture)) return page + from + at + LOCKED
                const file = picture.toDataURL("image/png"), smaller = file.length < MOST_HANDED ? file : picture.toDataURL("image/jpeg", 0.95)
                // YouTube has its still in front, not as a poster. Behind it, one that waits to be started is only black.
                if (!video.currentTime && !video.played.length && !painted(picture)) return ""
                // The player picks the quality, and more can be had by asking it.
                return smaller + from + at + (/^blob:/.test(video.currentSrc) ? "&grabbit-auto" : "")
            } catch (e) {
                if (video.mediaKeys) return page + from + at + LOCKED
                const file = withPage(video.currentSrc).split("#")[0]
                // Rounded, it could be the next picture there.
                return file ? file + from + at.replace(seconds.toFixed(2), seconds.toFixed(6)) : ""
            }
        }

        // The <canvas> under the pointer, and others that lie on it or under it: many draw a chart or a map in
        // layers. Not one that is far larger than what the pointer is on, like the pattern behind a page.
        function canvases(element) {
            const area = e => { const r = e.getBoundingClientRect(); return r.width * r.height }
            const here = document.elementsFromPoint?.(...middleShown(element.getBoundingClientRect())) || [element]
            const alike = e => e === element || (area(e) < area(element) * 2 && area(element) < area(e) * 2)
            return here.filter(e => e.tagName === "CANVAS" && !tooSmall(e, LEAST) && alike(e)).reverse()
        }

        // The map the pointer is on, all of it that shows. A map is many small pictures side by side, or a 3D view, with names
        // and pins on top. A photo in it, or in what opens from a pin, is something of its own.
        const MAP = ".leaflet-container, .ol-viewport, .gm-style, .mapboxgl-map, .maplibregl-map, .esri-view-root, .MicrosoftMap, .mk-map-view"
        const TILE = /\/\d{1,2}\/\d{1,8}\/\d{1,8}(?:@\dx)?(?:\.\w+)?(?:$|[?#])|[?&](?:x|col|tilecol)=\d+&(?:.*&)?(?:y|row|tilerow)=\d+/i
        function mapAt(element) {
            const isTile = e => e.tagName === "IMG" && e.getBoundingClientRect && TILE.test(e.currentSrc || e.src) && Math.abs(e.getBoundingClientRect().width - e.getBoundingClientRect().height) < 2 && !tooSmall(e, LEAST)
            const img = element.closest("img"), whole = e => e && !tooSmall(e, 150) && isShowing(e) && e !== document.body
            if (img && !isTile(img) && !tooSmall(img) || element.closest("video, iframe")) return null
            const map = element.closest(MAP)
            if (map) return whole(map) && (map.querySelector("canvas") || [...map.querySelectorAll("img")].filter(e => !tooSmall(e, LEAST)).length > 1) ? map : null
            // One made by something else: the tiles say which one they are, and fill a box that cuts them off.
            const tile = img || (document.elementsFromPoint && /^(?:DIV|A|svg|path|canvas)$/i.test(element.tagName) && stack(...spotIn(element.getBoundingClientRect(), element)).find(isTile))
            return tile && around(tile, 8).find(e => whole(e) && /hidden|clip/.test(styleOf(e).overflowX) && isLaid([...e.querySelectorAll("img")].filter(isTile))) || null
        }
        // Whether they are parts of one picture. Photos in a gallery can have a date or a number in the same place in the address.
        // Tiles lie edge to edge, and count by one to the side, and in another number down. They aren't links of their own either.
        function isLaid(tiles) {
            if (tiles.length < 4 || tiles.length > 400) return false
            const all = tiles.map(e => ({ r: e.getBoundingClientRect(), in: e.closest("a[href], button, li, figure, article"), wide: e.naturalWidth || 256, numbers: TILE.exec(e.currentSrc || e.src)[0].match(/\d+/g).map(Number) }))
            const near = (a, b) => Math.abs(a - b) < 1.5, places = { left: new Set(), top: new Set() }
            let laid = 0, apart = 0
            for (const a of all) for (const b of all) for (const [side, size, other] of [["left", "width", "top"], ["top", "height", "left"]]) {
                if (!near(a.r[side] + a.r[size], b.r[side]) || !near(a.r[other], b.r[other]) || !near(a.r.width, b.r.width)) continue
                const steps = a.numbers.map((n, i) => Math.abs(n - b.numbers[i])), at = steps.findIndex(n => n)
                if (a.in === b.in && steps[at] === 1 && steps.filter(n => n).length === 1 && ++laid) places[side].add(at)
                else apart++
            }
            const [[x], [y]] = [[...places.left], [...places.top]]
            return all.every(e => Math.log2(e.wide) % 1 === 0) && places.left.size < 2 && places.top.size < 2 && apart * 4 <= laid && laid > 0 && x !== y
        }

        const size = e => { const r = e.getBoundingClientRect(); return r.width * r.height }

        // An empty picture of a few pixels, stretched to keep the place for the real one: a background, or
        // a picture that a script puts in later.
        function isSpacer(img) {
            return img.naturalWidth > 0 && img.naturalWidth <= 16 && img.naturalHeight <= 16
        }

        // The picture that a grey one by that name keeps the place for. Some pages have it in front until the real one has loaded.
        function standsFor(img, link) {
            if (!/placeholder[^/]*$/i.test(link.split(/[?#]/)[0]) || !img.parentElement) return null
            const box = img.getBoundingClientRect()
            return [...img.parentElement.querySelectorAll("img")].find(e => {
                const r = e.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + r.height / 2
                return e !== img && r.width > 1 && r.width * 2 > box.width && box.left < x && x < box.left + box.width
                    && box.top < y && y < box.top + box.height && bestImage(e)
            })
        }

        function isShowing(e) {
            if (e.checkVisibility && !e.checkVisibility({ opacityProperty: true, visibilityProperty: true })) return isPainted(e)
            // Some leave a thousandth of it, so that the browser gets it ready.
            for (let a = e; a && e.checkVisibility; a = parentOf(a)) if (+a.ownerDocument.defaultView.getComputedStyle(a).opacity < 0.05) return isPainted(e)
            return true
        }

        // A player can paint its video on a <canvas> in the same place, sharper, and keep the video itself out of sight, like TikTok.
        function isPainted(video) {
            if (video.tagName !== "VIDEO" || !video.videoWidth) return false
            const box = video.getBoundingClientRect(), near = (a, b) => Math.abs(a - b) < 9
            const same = r => near(r.left, box.left) && near(r.top, box.top) && near(r.right, box.right) && near(r.bottom, box.bottom)
            return box.width > 1 && [...(video.parentElement?.querySelectorAll("canvas") || [])].some(e => same(e.getBoundingClientRect()) && isShowing(e))
        }

        // Files that are part of a drawing: the text of one, or with kind a "picture" as data:, or its "dots". The browser nearly always has them already.
        // "" when it can't be read, as on another site that doesn't let the page. The first time this stops all of it, and
        // whenRead() tries again with what they are.
        function filesOf(links, kind) {
            const unread = links.filter(link => !read.has(link))
            if (unread.length) throw { unread, read, view: document.defaultView, ...(typeof kind === "function" ? { paint: kind } : { kind }) }
            return links.map(link => read.get(link))
        }
        // Nothing may run when the file is opened, or when a part of another file is put in the page.
        function harmless(root) {
            for (const e of root.querySelectorAll("script, iframe, object, embed, link, meta, base, animate[attributeName$=href], set[attributeName$=href]")) e.remove()
            for (const e of [root, ...root.querySelectorAll("*")]) {
                for (const a of [...e.attributes]) if (/^on/i.test(a.name) || /^javascript:/i.test(a.value.replace(/[\0- ]/g, ""))) e.removeAttributeNode(a)
            }
            return root
        }
        const asSvg = text => {
            const root = /<(?:[\w-]+:)?svg/i.test(text) && new document.defaultView.DOMParser().parseFromString(text, "image/svg+xml").documentElement
            return root && root.localName === "svg" && !root.querySelector("parsererror") ? root : null
        }

        // Drawings can have a name in front of all they are made of: <s:svg><s:path/></s:svg>. Few programs read those.
        function plainly(root) {
            for (const e of [...root.querySelectorAll("*"), root]) {
                if (e.namespaceURI !== SVG || !e.prefix) continue
                const own = e.ownerDocument.createElementNS(SVG, e.localName)
                for (const a of [...e.attributes]) if (a.name !== "xmlns:" + e.prefix) own.setAttributeNode(e.removeAttributeNode(a))
                own.append(...e.childNodes)
                if (e === root) root = own
                else e.replaceWith(own)
            }
            return root
        }

        // Another file with icons in it, that a drawing takes one from. That one is put in the page for a moment, out of
        // sight, since only then the browser tells how it looks.
        function iconFile(link) {
            const root = asSvg(filesOf([link])[0]), host = root && document.createElement("div")
            if (!root) return null
            host.style.setProperty("display", "none", "important")
            const inside = host.attachShadow({ mode: "open" }), base = document.createElementNS(SVG, "svg"), had = new Map()
            // In the page, what it has would run and be fetched at once. So how it looks is asked of one without all that. whole
            // is the icon with its pictures, and stays out of the page.
            const placed = (name, whole) => {
                if (!had.has(name)) {
                    const own = whole && document.importNode(quiet(whole.cloneNode(true)), true)
                    if (own) base.append(own)
                    had.set(name, own)
                }
                return had.get(name)
            }
            for (const e of root.querySelectorAll("style")) inside.append(document.importNode(quiet(e.cloneNode(true)), true))
            inside.append(base)
            document.documentElement.append(host)
            const get = name => {
                const e = root.ownerDocument.getElementById(name), whole = e && harmless(e)
                return whole ? { whole, placed: placed(name, whole) } : null
            }
            return { get, done: () => host.remove() }
        }
        // The same, with nothing in it that the browser would go and get: only what is in the file itself is left. A style
        // sheet can write any letter as a number, so those come first.
        function quiet(root) {
            const css = text => text.replace(/\\([0-9a-f]{1,6})\s?|\\/gi, (_, code) => code ? String.fromCodePoint(Math.min(parseInt(code, 16), 0xffff)) : "")
                .replace(/@(?!(?:media|supports|layer|container|(?:-webkit-)?keyframes)\b)/gi, "@not-").replace(/\b(?:url|src|(?:-webkit-)?image-set|(?:-webkit-)?cross-fade|image)\((?!\s*["']?#)/gi, "not(")
            for (const e of [root, ...root.querySelectorAll("*")]) {
                if (e.localName === "style") e.textContent = css(e.textContent)
                for (const a of [...e.attributes]) {
                    const near = /^\s*#/.test(a.value)
                    if (!near && (/^(?:href|src|srcset|imagesrcset|data|poster|background|action|formaction|ping|content|srcdoc)$/i.test(a.localName) || /^\s*(?:\w+:)?\/\//.test(a.value) && !/^xmlns/.test(a.name))) e.removeAttributeNode(a)
                    else if (/[(\\@]/.test(a.value) && a.localName !== "d") a.value = css(a.value)
                }
            }
            return root
        }

        // What moves, turns and sizes a part of a drawing, as one matrix. In a style sheet it goes around a point of its
        // own, and a file can't say which.
        function movedBy(e, style) {
            const { transform, translate, rotate, scale } = style, set = value => value && value !== "none"
            if (![transform, translate, rotate, scale].some(set) || /Gradient$|^pattern$/.test(e.localName) || [...e.children].some(c => c.localName === "animateTransform" && c.getAttribute("additive") === "sum")) return ""
            const numbers = text => (text.match(/-?[\d.]+(?:e[-+]?\d+)?/gi) || []).map(Number)
            const times = ([a, b, c, d, e, f], [g, h, i, j, k, l]) => [a * g + c * h, b * g + d * h, a * i + c * j, b * i + d * j, a * k + c * l + e, b * k + d * l + f]
            const given = numbers(set(transform) ? transform.replace(/^matrix(?:3d)?/, "") : "")
            const own = given.length === 16 ? [0, 1, 4, 5, 12, 13].map(i => given[i]) : given.length === 6 ? given : [1, 0, 0, 1, 0, 0]
            let box = null
            try { box = /^(?:fill|content|stroke|border)-box$/.test(style.transformBox) && e.getBBox() } catch (error) { /* It isn't shown. */ }
            const view = e.ownerSVGElement?.viewBox?.baseVal
            box ||= { x: 0, y: 0, width: view?.width || e.ownerSVGElement?.clientWidth || 0, height: view?.height || e.ownerSVGElement?.clientHeight || 0 }
            const place = text => (text || "").split(" ").map((part, i) => (parseFloat(part) || 0) * (/%$/.test(part) ? (i ? box.height : box.width) / 100 : 1))
            const [left = 0, top = 0] = place(style.transformOrigin), x = box.x + left, y = box.y + top
            const [right = 0, down = 0] = set(translate) ? place(translate) : [], turn = (/^(-?[\d.]+)deg$/.exec(rotate)?.[1] || 0) * Math.PI / 180
            const [wide = 1, high = wide] = set(scale) ? numbers(scale) : []
            const all = [[1, 0, 0, 1, x + right, y + down], [Math.cos(turn), Math.sin(turn), -Math.sin(turn), Math.cos(turn), 0, 0], [wide, 0, 0, high, 0, 0], own, [1, 0, 0, 1, -x, -y]].reduce(times)
            // The same as the drawing itself says, or nothing at all.
            let said = [1, 0, 0, 1, 0, 0]
            const list = e.transform?.baseVal
            for (let i = 0; i < (list?.numberOfItems || 0); i++) { const { a, b, c, d, e, f } = list.getItem(i).matrix; said = times(said, [a, b, c, d, e, f]) }
            // One that is sized to nothing lies under another that is just like it, as in a row of stars.
            if (e.hasAttribute("transform") && (!list || Math.abs(all[0] * all[3] - all[1] * all[2]) < 1e-6) || all.some(n => !Number.isFinite(n)) || all.every((n, i) => Math.abs(n - said[i]) < 0.002 * Math.max(1, Math.abs(n)))) return ""
            return "matrix(" + all.map(n => +n.toFixed(5)).join(" ") + ")"
        }

        // The shape itself can also be in the style sheet.
        const BOX = ["x", "y", "width", "height"], SHAPE = { circle: ["cx", "cy", "r"], ellipse: ["cx", "cy", "rx", "ry"], rect: [...BOX, "rx", "ry"], image: BOX, foreignObject: BOX }
        function shape(e, to, style) {
            if (e.localName === "path") {
                const [, d] = !e.getAttribute("d") && /^path\("(.*)"\)$/.exec(style.getPropertyValue("d")) || []
                return d && to.setAttribute("d", d)
            }
            const names = SHAPE[e.localName]
            if (!names || [...e.children].some(c => c.localName === "animate")) return
            for (const name of names) {
                const value = style.getPropertyValue(name), said = e[name]?.baseVal?.value
                if (/px$/.test(value) ? Math.abs(parseFloat(value) - (said ?? (parseFloat(e.getAttribute(name)) || 0))) > 0.01 : /%$/.test(value) && value !== e.getAttribute(name)) to.setAttribute(name, value.replace("px", ""))
            }
        }

        // Words and boxes of the page inside a drawing.
        const BOXED = ["display", "position", "top", "left", "box-sizing", "width", "height", "margin", "padding", "border", "border-radius", "background-color", "opacity",
            "color", "font-family", "font-size", "font-weight", "font-style", "line-height", "letter-spacing", "text-align", "text-transform", "white-space", "overflow",
            "flex-direction", "align-items", "justify-content", "gap", "transform"]

        // A drawing that is part of the page, like most logos, as a file of its own. What the page's style
        // sheet says about it is written into it, and what it borrows from elsewhere in the page (<use>,
        // gradients) comes along. "" when it borrows from another file, which can't be read from here.
        function drawing(element) {
            const view = document.defaultView
            let root = element.closest("svg")
            while (root?.parentElement?.closest("svg")) root = root.parentElement.closest("svg")
            if (!root || !view || tooSmall(root, DRAWING)) return ""
            // Opened on its own it is the file already, and what is written here would have the size of the window.
            const file = root === root.ownerDocument.documentElement && withPage(root.ownerDocument.URL)
            if (file) return asPicture(file)
            const files = []
            try { return drawn(root, view, files) } catch (e) {
                if (!e.unread || !task?.live) throw e
                return "data:image/svg+xml," + from  // The files are for when it's let go.
            } finally { for (const file of files) file?.done() }
        }
        function drawn(root, view, files) {
            const INHERITED = ["fill", "fill-rule", "fill-opacity", "stroke", "stroke-width", "stroke-linecap",
                "stroke-linejoin", "stroke-miterlimit", "stroke-dasharray", "stroke-dashoffset", "stroke-opacity", "color",
                "clip-rule", "visibility", "font-family", "font-size", "font-weight", "font-style", "letter-spacing", "text-anchor",
                "marker-start", "marker-mid", "marker-end"]
            const OWN = { opacity: "1", display: "", "stop-color": "rgb(0, 0, 0)", "stop-opacity": "1", "clip-path": "none",
                mask: "none", filter: "none", "mix-blend-mode": "normal", "vector-effect": "none" }
            const local = value => value.replace(/url\((["']?)[^"')]*#([^"')]+)\1\)/g, "url(#$2)")
            // Beside the page, where nothing in it is fetched or runs.
            const beside = document.implementation.createHTMLDocument(""), copy = beside.importNode(root, true), words = []
            const originals = [root, ...root.querySelectorAll("*")], copies = [copy, ...copy.querySelectorAll("*")]
            if (originals.length > 5000) return ""
            // The style's variables, with the values they have here.
            const here = view.getComputedStyle(root)
            const settled = text => {
                for (let i = 0; i < 4 && text.includes("var("); i++) {
                    text = text.replace(/var\(\s*(--[\w-]+)\s*(?:,((?:[^()]|\([^()]*\))*))?\)/g, (_, name, other) => here.getPropertyValue(name).trim() || (other || "").trim())
                }
                return text
            }
            // above: the style it inherits from. use: it is shown by a <use>, and takes the colour of that instead.
            const dress = (e, to, above, use, whole) => {
                const style = view.getComputedStyle(e), colour = style.getPropertyValue("color")
                if (e.namespaceURI !== SVG || /^(?:text|tspan|textPath|a)$/.test(e.localName)) {
                    const said = [...e.childNodes].filter(one => one.nodeType === 3).map(one => one.data).join("").replace(/\s+/g, "")
                    if (said) words.push([style.getPropertyValue("font-family"), style.getPropertyValue("font-weight"), style.getPropertyValue("font-style"), said])
                }
                if (e.namespaceURI !== SVG) {
                    to.setAttribute("style", BOXED.map(name => name + ":" + style.getPropertyValue(name)).join(";"))
                    return to.removeAttribute("class")
                }
                const set = (name, value) => { if (value) to.setAttribute(name, local(value)) }
                for (const name of INHERITED) {
                    const value = style.getPropertyValue(name)
                    const own = use ? e.style?.getPropertyValue(name) || e.getAttribute(name) || "" : "", said = settled(own)
                    if (/^(?:currentcolor|inherit|context-\w+)$/i.test(said) || said !== own) set(name, said)
                    else if (to.hasAttribute(name) || value !== above?.getPropertyValue(name)) {
                        set(name, use && !said && value === colour && /^(?:fill|stroke)$/.test(name) ? "currentColor" : value)
                    }
                }
                if (whole) {
                    for (const name in OWN) {
                        const value = style.getPropertyValue(name)
                        if (name === "display" ? value === "none" : value !== OWN[name]) set(name, value)
                    }
                    set("transform", movedBy(e, style))
                    shape(e, to, style)
                }
                to.removeAttribute("style")
                to.removeAttribute("class")
            }
            // The drawing itself can be faded by the pointer on it, so it's not taken whole.
            originals.forEach((e, i) => dress(e, copies[i], i ? view.getComputedStyle(e.parentElement) : null, false, i > 0))
            const box = root.getBoundingClientRect()
            const width = box.width || parseFloat(root.getAttribute("width")) || 0
            const height = box.height || parseFloat(root.getAttribute("height")) || 0
            if (!copy.hasAttribute("viewBox") && width && height) {
                copy.setAttribute("viewBox", `0 0 ${parseFloat(root.getAttribute("width")) || width} ${parseFloat(root.getAttribute("height")) || height}`)
            }
            if (width && height) { copy.setAttribute("width", +width.toFixed(2)); copy.setAttribute("height", +height.toFixed(2)) }
            // What it points to outside itself, and what that points to.
            const shown = new Set()  // Through a <use>.
            const links = [], markOf = link => {
                if (new URL(link).origin !== location.origin) return null
                if (!links.includes(link)) { links.push(link); files.push(iconFile(link)) }
                const at = links.indexOf(link)
                return files[at] ? "file" + at + "-" : null
            }
            const missing = () => {
                const names = new Set()
                for (const e of [copy, ...copy.querySelectorAll("*")]) {
                    for (const a of e.attributes) {
                        for (const m of a.value.matchAll(/url\(\s*["']?#([^"')]+)/g)) names.add(m[1])
                        if (a.localName !== "href" || e.namespaceURI !== SVG || /^(?:a|image)$/i.test(e.localName) || !a.value) continue
                        const [file, name] = a.value.split("#")
                        const from = file && new URL(file, address).href
                        // An icon can have the name of something in the page, so it gets another one.
                        const mark = from && from !== page ? markOf(from) : ""
                        if (mark === null) return null
                        if (name) { names.add(mark + name); a.value = "#" + mark + name }
                        if (name && e.localName === "use") shown.add(mark + name)
                    }
                }
                const have = new Set([...copy.querySelectorAll("[id]")].map(e => e.id))
                return [...names].filter(name => !have.has(name) && name !== copy.id)
            }
            for (let round = 0; round < 8; round++) {
                const names = missing()
                if (!names) return ""
                let added = false
                for (const name of names) {
                    const [, at, bare] = /^(?:file(\d+)-)?(.*)$/s.exec(name), file = at && files[at]
                    const found = file?.get(bare), other = file ? found?.placed : root.getRootNode().getElementById?.(name) || document.getElementById(name)
                    if (!other || other.contains(root)) continue
                    let defs = [...copy.children].find(e => e.localName === "defs" && e.hasAttribute("data-borrowed"))
                    if (!defs) {
                        defs = beside.createElementNS(SVG, "defs")
                        defs.setAttribute("data-borrowed", "")
                        copy.prepend(defs)
                    }
                    const borrowed = beside.importNode(found?.whole || other, true), use = shown.has(name)
                    const from = [other, ...other.querySelectorAll("*")], to = [borrowed, ...borrowed.querySelectorAll("*")]
                    from.forEach((e, i) => dress(e, to[i], i || use ? view.getComputedStyle(e.parentElement || e) : null, use, true))
                    for (const e of file ? to : []) for (const a of e.attributes) {
                        a.value = a.name === "id" ? "file" + at + "-" + a.value : a.localName === "href" ? a.value.replace(/^#/, "#file" + at + "-") : a.value.replace(/url\((["']?)#/g, "url($1#file" + at + "-")
                    }
                    defs.append(borrowed)
                    added = true
                }
                if (!added) break
            }
            harmless(copy)
            for (const e of copy.querySelectorAll("style")) e.remove()
            // A picture in it goes along. One from another site can't be read here, see grabbitWhole().
            const pictures = [...copy.querySelectorAll("image")].map(e => [e, e.getAttribute("href") || e.getAttributeNS(XLINK, "href")])
                .filter(([, href]) => href && !/^data:/i.test(href)).map(([e, href]) => [e, new URL(href, address)])
            filesOf([...new Set(pictures.filter(([, link]) => link.origin === location.origin).map(([, link]) => link.href))], "picture")
            for (const [e, { href }] of pictures) {
                e.removeAttributeNS(XLINK, "href")
                e.setAttribute("href", read.get(href) || href)
            }
            if (!copy.querySelector("path, rect, circle, ellipse, line, polyline, polygon, text, image, use")) return ""
            const text = encodeURIComponent(new view.XMLSerializer().serializeToString(plainly(copy)))
            return text.length < MOST_DRAWN ? "data:image/svg+xml;charset=utf-8," + text + from + fontsOf(words) : ""
        }
        // The page's own fonts for the words in a drawing, as its style sheets have them, and the style sheets it can't read
        // itself. grabbitWhole() takes the ones that are needed, and puts them in the file.
        function fontsOf(words) {
            const names = new Set(), faces = [], sheets = new Set(), bare = name => name.trim().replace(/^(["'])(.*)\1$/, "$2").toLowerCase()
            if (!words.length || task?.live || !document.fonts?.forEach) return ""
            document.fonts.forEach(font => { if (font.status === "loaded") names.add(bare(font.family)) })
            const used = words.map(([families, ...more]) => [(families.match(/"[^"]*"|'[^']*'|[^,]+/g) || []).map(bare).filter(name => names.has(name)), ...more]).filter(([families]) => families.length)
            if (!used.length) return ""
            let size = 0
            const look = (rules, base) => {
                for (const rule of rules) {
                    const said = name => rule.style.getPropertyValue(name)
                    if (rule.type === 3) open(rule.styleSheet)
                    else if (rule.type === 5) {
                        const family = bare(said("font-family")), src = said("src")
                        if (used.some(([families]) => families.includes(family)) && (size += src.length) < 5e6) faces.push([family, said("font-weight"), said("font-style"), said("unicode-range"), src, base])
                    } else if (rule.type !== 1 && rule.cssRules) look(rule.cssRules, base)
                }
            }
            const open = sheet => {
                let rules = []
                try { rules = sheet.cssRules } catch (e) { sheets.add(sheet.href) }
                look(rules, sheet?.href || document.baseURI)
            }
            try { for (const sheet of [...document.styleSheets, ...document.adoptedStyleSheets || []]) if (!sheet.disabled) open(sheet) } catch (e) { /* It has the name of the font, as before. */ }
            return faces.length || sheets.size ? "&grabbit-fonts=" + encodeURIComponent(JSON.stringify({ words: used, faces, sheets: [...sheets].slice(0, 12) })) : ""
        }

        // An icon that is only a hole in a shade (mask), with the element's own colour behind it. The shape is a file, or
        // written into the style sheet. It can also be on the empty box before or after what is in the element.
        function cutOut(element) {
            const view = document.defaultView
            if (!view?.getComputedStyle || !element.getBoundingClientRect || element.closest("svg")) return ""
            for (const name of [null, "::before", "::after"]) {
                const style = view.getComputedStyle(element, name), image = style.maskImage || style.webkitMaskImage || ""
                const [, , url] = /^url\(\s*(['"]?)(.*)\1\s*\)$/.exec(image) || []
                if (!url || (name && /^(?:none|normal)?$/.test(style.content)) || style.backgroundImage !== "none") continue
                if (/^(?:transparent|rgba\(.*, 0\))$/.test(style.backgroundColor)) continue
                if (!fills({ backgroundRepeat: style.maskRepeat || style.webkitMaskRepeat, backgroundSize: style.maskSize || style.webkitMaskSize })) continue
                const r = element.getBoundingClientRect(), width = name ? parseFloat(style.width) : r.width, height = name ? parseFloat(style.height) : r.height
                if (!(Math.max(width, height) >= DRAWING && width * height * 2 < view.innerWidth * view.innerHeight)) continue
                // A sign beside words or a picture isn't what the pointer is on, and only the browser knows where it is.
                if (name && width * height * 2 < r.width * r.height && (element.textContent.trim() || element.querySelector("img, video, picture, svg, canvas"))) continue
                const link = url.replace(/\\(["'\\])/g, "$1"), drawn = shaded(link, style.backgroundColor, width, height)
                if (drawn || !/^data:/.test(link)) return drawn || asPicture(withPage(link))
            }
            return ""
        }
        // The same with a picture for the hole: what is left of the colour.
        function stencil(link, colour) {
            if (/\.svg(?:$|[?#])|^data:image\/svg/i.test(link)) return ""
            if (task?.live) return "data:image/png," + from
            const [dots] = filesOf([new URL(link, address).href], "dots")
            if (!dots) return ""
            const canvas = Object.assign(document.createElement("canvas"), { width: dots.width, height: dots.height }), paper = canvas.getContext("2d")
            paper.fillStyle = colour
            paper.fillRect(0, 0, dots.width, dots.height)
            paper.globalCompositeOperation = "destination-in"
            paper.drawImage(dots, 0, 0)
            const file = painted(canvas)
            return file && file + from
        }
        function shaded(link, colour, width, height) {
            let text = ""
            if (/^data:image\/svg/i.test(link)) {
                text = link.slice(link.indexOf(",") + 1)
                try { text = /^[^,]*;base64,/i.test(link) ? atob(decodeURIComponent(text)) : decodeURIComponent(text) } catch (e) { /* It is as it stands. */ }
            } else if (/\.svg(?:$|[?#])/i.test(link)) {
                if (task?.live) return "data:image/svg+xml," + from
                text = filesOf([new URL(link, address).href])[0]
            }
            const own = asSvg(text), svg = own && plainly(own)
            if (!svg) return stencil(link, colour)
            const paint = text => text.replace(/\b(fill|stroke)\s*:\s*(?!none|url|transparent)[^;}]+/gi, "$1:" + colour)
            for (const e of [harmless(svg), ...svg.querySelectorAll("*")]) {
                if (e.closest("mask, filter")) continue
                for (const name of ["fill", "stroke"]) if (e.hasAttribute(name) && !/^\s*(?:none|url|transparent|inherit)/i.test(e.getAttribute(name))) e.setAttribute(name, colour)
                if (e.hasAttribute("style")) e.setAttribute("style", paint(e.getAttribute("style")))
                if (e.localName === "style") e.textContent = paint(e.textContent)
            }
            if (!svg.hasAttribute("fill")) svg.setAttribute("fill", colour)
            svg.setAttribute("color", colour)
            if (!svg.hasAttribute("viewBox") && parseFloat(svg.getAttribute("width"))) svg.setAttribute("viewBox", `0 0 ${parseFloat(svg.getAttribute("width"))} ${parseFloat(svg.getAttribute("height"))}`)
            svg.setAttribute("width", +width.toFixed(2)); svg.setAttribute("height", +height.toFixed(2))
            return "data:image/svg+xml;charset=utf-8," + encodeURIComponent(new document.defaultView.XMLSerializer().serializeToString(svg)) + from
        }

        // A srcset is "a.jpg 640w, b.jpg 2x". A link may hold commas itself, so it runs to a space.
        function candidates(srcset) {
            const found = []
            let rest = (srcset || "").trim()
            while (rest) {
                const m = /^(\S+)\s*/.exec(rest)
                let url = m[1], descriptor = ""
                rest = rest.slice(m[0].length)
                if (/,$/.test(url)) url = url.replace(/,+$/, "")
                else {
                    const d = /^([^,]*),?\s*/.exec(rest)
                    descriptor = d[1].trim()
                    rest = rest.slice(d[0].length)
                }
                const n = parseFloat(descriptor) || 1
                const isWidth = /w$/.test(descriptor), isDensity = /x$/.test(descriptor) || !descriptor
                found.push({ url, width: isWidth ? n : 0, density: isDensity ? n : 0 })
            }
            return found
        }

        // The <source>s of a <picture> meant for this window. One for a phone holds a smaller picture,
        // or another crop. The browser uses the first whose media fits, so later ones don't count,
        // unless they are the same picture in another format.
        function sourcesOf(img) {
            const view = document.defaultView
            const fits = media => !media || !view || !view.matchMedia || view.matchMedia(media).matches
            const all = [...(img.closest("picture")?.querySelectorAll("source") || [])]
                .filter(e => fits(e.getAttribute("media")))
            return all.filter(e => e.getAttribute("media") === all[0].getAttribute("media"))
        }

        // A shop can leave the size open in the address of a picture it has yet to show: chair_{width}x.jpg. The page
        // says which there are, or a large one will do. save.py looks for the original anyway. small: for a look at it.
        function filled(img, url, small = false) {
            const widths = (img.getAttribute("data-widths") || "").match(/\d+/g) || [small ? 400 : 2048], enough = small ? widths.filter(width => width >= 320) : []
            return (url || "").replace(/\{(?:width|w|size)\}|%7B(?:width|w|size)%7D/gi, enough.length ? Math.min(...enough) : Math.max(...widths)).replace(/\{(?:height|h)\}|%7B(?:height|h)%7D/gi, "")
        }

        // An empty src is read as the address of the page. That isn't a picture, unless one is all there is on it.
        const isPage = url => withPage(url).split("#")[0] === page && !/^image\//.test(document.contentType || "") && !isFile(page, PICTURE_FILE)

        // Where the scripts that load pictures late keep the address until then. Some only say "true" there.
        const LAZY = ["data-src", "data-original", "data-lazy-src", "data-lazy", "data-flickity-lazyload", "data-flickity-lazyload-src", "data-splide-lazy"]
        const SETS = ["srcset", "data-srcset", "data-lazy-srcset", "data-flickity-lazyload-srcset", "data-splide-lazy-srcset"]
        const lazyOf = img => LAZY.map(name => img.getAttribute(name)).filter(url => /[/.]/.test(url || ""))

        // The largest version of a picture: the <source>s of its <picture>, its own srcset, then the
        // link the browser shows and the ones lazy-loading scripts keep.
        function bestImage(img) {
            const own = ownImage(img), instead = drawnOn(img), name = link => link.split(/[?#]/)[0].split("/").pop()
            // The style sheet can show another one in its place. Often it's the same in a smaller size, as on CNN, or only
            // something that turns while the page waits with the real one.
            return instead && !(own && (name(own) === name(instead) || img.hasAttribute("data-src") || img.hasAttribute("data-srcset"))) ? instead : own
        }

        function ownImage(img) {
            // Google's museums show a picture as square pieces. save.py finds all of it by the page.
            if (location.hostname === "artsandculture.google.com" && /^blob:/.test(img.src)) return asPicture(withPage(page))
            const sets = [...sourcesOf(img), img]
                .flatMap(e => SETS.flatMap(name => candidates(e.getAttribute(name))))
                // The browser doesn't try https for one in a set, so only the page's own site is known to have it.
                .filter(c => !/^http:/i.test(c.url) || c.url.split("/")[2] === location.host)
            const shown = isSpacer(img) ? [] : [img.currentSrc, img.src]
            const plain = [shown[0], ...lazyOf(img).map(url => filled(img, url)), shown[1]]
                .map(url => ({ url, width: 0, density: 0 }))
            let best = null
            for (const c of [...sets, ...plain]) {
                if (!c.url || !withPage(c.url) || isPage(c.url)) continue
                if (!best || (c.width || c.density) > (best.width || best.density)) best = c
            }
            // Adobe Portfolio has the original around it, for when it's opened: 1f….jpg around 1f…_rw_1920.jpg.
            const opened = best && withPage(img.closest(".js-lightbox[data-src]")?.getAttribute("data-src")).split(/[?#]/)[0].replace(/\.\w+$/, "")
            if (opened && withPage(best.url).startsWith(opened + "_")) best = { url: img.closest(".js-lightbox").getAttribute("data-src") }
            // Wikipedia says how wide the original is, and has copies in these widths. It has the wider ones too,
            // but those are blown up. The original itself is only for a few at a time, see page_versions().
            const wide = [3840, 1920, 1280, 960, 500].find(n => n <= img.dataset.fileWidth), copy = /(\.wikimedia\.org\/.+\/thumb\/.+\/)(\d+)(px-[^/]+)$/
            const url = wide && best?.url.split("?")[0].match(copy)
            if (url && +url[2] < wide && !/\.svg\.png$/i.test(url[3])) best = { url: best.url.split("?")[0].replace(copy, "$1" + wide + "$3") }
            const data = best ? "" : svgData(img.currentSrc || img.src) || onlyHere(img)
            const least = data || /\.svg(?:[?#]|$)/i.test(best?.url || "") ? DRAWING : 64
            if ((!best && !data) || ((best?.width || 0) < 64 && tooSmall(img, least))) return ""
            return data || asPicture(withPage(best.url))
        }

        // An empty src is read as the address of the page here too. Some have an empty video or player ready on top of a picture.
        const addressOf = e => e.getAttribute("src") ? e.src : ""

        // A file the video plays, or else the page, where yt-dlp may find it. Streams play from blob:
        // links. In a list of videos, the page is the one the video links to. A video that hasn't started
        // loading may be a preview in front of a picture, so it only counts as a last resort.
        function fromVideo(video, pageAllowed, last) {
            if (isAd(video.currentSrc || video.src)) return behindAd(video, pageAllowed)
            const sources = [...video.querySelectorAll("source")].map(e => addressOf(e) || e.getAttribute("data-src"))
            const src = video.currentSrc || addressOf(video) || sources.find(Boolean) || video.getAttribute("data-src")
            const file = withPage(src)
            if (file) return file + others(file, [video.getAttribute("data-src"), ...sources])
            if (!pageAllowed || !(last || src || video.srcObject)) return file
            const link = withPage(video.closest("a[href]")?.href)
            if (link) return link.split("#")[0]
            const found = streams(video)
            // A whole file, as chats have them, and not a stream.
            const whole = !task?.live && !video.mediaKeys && /^blob:/.test(src || "") && !found.includes("&grabbit-stream=") && handOver(src)
            return whole || (/^blob:/.test(src || "") && !/&grabbit-(?:stream=|locked)/.test(found) && inRanges()) || address + found
        }

        // A player without a list can get one whole file a part at a time. Then the browser has asked for the same address again and
        // again. With a second one there, that can be the sound, or another film.
        function inRanges() {
            try {
                const times = new Map(), loaded = document.defaultView.performance.getEntriesByType("resource")
                if (loaded.length >= 250) return ""  // The browser has stopped counting, so this can be an earlier film.
                for (const e of loaded) {
                    if (/^(?:fetch|xmlhttprequest)$/.test(e.initiatorType) && (/^(?:video|audio)\//i.test(e.contentType) || isFile(e.name, FILM_FILE, SOUND_FILE, /\.(?:m4s|ts|cmf[va])$/i)) && !AD_PATH.test(e.name)) times.set(e.name, (times.get(e.name) || 0) + 1)
                }
                const [[link, count]] = times
                return times.size === 1 && count > 1 && isFile(link, FILM_FILE) ? withPage(link) : ""
            } catch (e) { return "" }
        }

        // The other files a video can be played from: another format, or another size for another screen. The browser
        // takes the first that will do. save.py takes the best.
        function others(file, links) {
            const found = new Set(links.map(link => withPage(link).split("#")[0]))
            found.delete(file.split("#")[0])
            return [...found].filter(link => link && !/\.(?:m3u8|mpd)$/i.test(new URL(link).pathname)).slice(0, 6)
                .map(link => "&grabbit-file=" + encodeURIComponent(link)).join("")
        }

        // A video in pieces plays from blob:, and says nothing about where it came from. The page had to
        // load a list of the pieces first, and the browser remembers that address. Every list the page
        // loaded or names goes along, with the length of this video, so save.py can tell which one it is.
        // Some players never say the length, and that of an advertisement is no help. Then it is 0.
        // Of a video the browser holds the key to (DRM), only that it is locked. save.py then says so.
        const LOCKED = "&grabbit-locked"
        function streams(video, length = 0) {
            const view = document.defaultView
            const seconds = isFinite(video?.duration) && video.duration > 0 ? video.duration : length
            if (!view) return ""
            if (video?.mediaKeys) return from + LOCKED
            if (task?.live) return from  // Reading the whole page takes time. That is for when it's let go.
            const lists = new Set()
            const add = (href, sure) => {
                try {
                    const u = new URL(href, address)
                    u.hash = ""
                    // Some servers put the pieces under the list: /film.m3u8/piece-1.ts
                    const inside = /^(.*?\.(?:m3u8|mpd))\/./i.exec(u.pathname)
                    if (inside) { u.pathname = inside[1]; u.search = "" }
                    if (u.protocol === "https:" && (sure || /\.(?:m3u8|mpd)$/i.test(u.pathname) || /[?&(]format=(?:m3u8|mpd)/i.test(u.pathname + u.search))
                        && u.href.length < 3000 && !AD_PATH.test(u.href)) lists.add(u.href)
                } catch (e) {}
            }
            // A video can name its own list in an attribute, or its player can. That one goes first: the page can have
            // another film just as long.
            for (let e = video, n = 0; e && n < 8; n++) {
                for (const a of e.attributes || []) if (/^(?:https:)?\/\/\S+$/.test(a.value)) add(a.value)
                e = e.parentElement || e.getRootNode?.().host
            }
            let full = false
            try {
                // The newest first: the video being watched was most likely the last to start.
                const loaded = [...view.performance.getEntriesByType("resource")]
                full = loaded.length >= 250
                // The address doesn't always say that it's a list, but the server does.
                for (const e of loaded.reverse()) add(e.name, /mpegurl|dash\+xml/i.test(e.contentType || ""))
            } catch (e) {}
            // Pages with a lot in them fill up the browser's memory of what was loaded.
            const text = document.documentElement.innerHTML.replace(/\\u002f/gi, "/").replace(/\\\//g, "/")
                .replace(/\\u0026|&amp;/gi, "&").replace(/&quot;/g, '"')  // In an attribute, an address ends there.
            for (const m of text.matchAll(/https:\/\/[^\s"'<>\\]{1,2000}?\.(?:m3u8|mpd)\b[^\s"'<>\\]*/gi)) add(m[0])
            const named = [...lists]
            const unsure = full || !named.length
            // The player itself knows what it plays, so that comes first. The extension's script can't see it, and
            // runs once more as part of the page when it sees &grabbit-more.
            lists.clear()
            if (unsure && video) for (const url of askPlayer(video)) add(url)
            // Then what was loaded, and last what the page only names: a front page can name all its films, and only 16 go along.
            for (const url of named) lists.add(url)
            return from + "&grabbit-length=" + seconds.toFixed(2)
                + [...lists].slice(0, 16).map(url => "&grabbit-stream=" + encodeURIComponent(url)).join("") + (unsure ? "&grabbit-more" : "")
        }

        // Addresses of streams in what a player keeps on its own elements, or in the page's variables that
        // are named like one. Only reads plain values: nothing in the page is run.
        function askPlayer(video) {
            const view = document.defaultView
            const found = new Set(), seen = new Set(), queue = []
            const look = (value, depth) => {
                if (typeof value === "string") {
                    if (value.length < 3000 && /^(?:https:)?\/\/[^\s"'<>]+(?:\.(?:m3u8|mpd)|format=(?:m3u8|mpd))/i.test(value)) found.add(value)
                } else if (value && typeof value === "object" && depth < 8 && !seen.has(value) && seen.size < 20000) {
                    seen.add(value)
                    if (value === view || value.nodeType) return
                    queue.push([value, depth])
                }
            }
            const own = (object, depth) => {
                let names = []
                try { names = Object.getOwnPropertyNames(object) } catch (e) {}
                for (const name of names.slice(0, 400)) {
                    try {
                        const value = Object.getOwnPropertyDescriptor(object, name)?.value
                        if (value !== undefined) look(value, depth + 1)
                    } catch (e) {}
                }
                try { if (object instanceof view.Map || object instanceof view.Set) for (const v of object.values()) look(v, depth + 1) } catch (e) {}
            }
            for (let e = video, n = 0; e && n < 8; n++) {
                for (const a of e.attributes || []) look(a.value, 0)
                own(e, 0)
                e = e.parentElement || e.getRootNode?.().host
            }
            for (const name of Object.getOwnPropertyNames(view)) {
                if (!/player|hls|dash|video|shaka/i.test(name) || /^(?:HTML|on|Video|RTC|Media)/.test(name)) continue
                try { look(Object.getOwnPropertyDescriptor(view, name)?.value, 0) } catch (e) {}
            }
            const until = Date.now() + 300
            while (queue.length && found.size < 12 && Date.now() < until) own(...queue.shift())
            return found
        }

        // Google's advertising player lies on top of the site's own, with a video of its own.
        function isAd(src) {
            try { return AD_HOST.test(new URL(src).hostname) } catch (e) { return false }
        }

        // The video an ad plays in front of, or else the page.
        function behindAd(ad, pageAllowed) {
            const box = ad.getBoundingClientRect ? ad.getBoundingClientRect() : {}
            const x = box.left + box.width / 2, y = box.top + box.height / 2
            const own = videosIn(document).filter(e => {
                const r = e.getBoundingClientRect()
                return e !== ad && !isAd(e.currentSrc || e.src) && r.left <= x && x <= r.right && r.top <= y && y <= r.bottom
            })
            const found = own.map(e => fromVideo(e, pageAllowed)).find(Boolean)
            return found || (pageAllowed ? address + streams(null) : "")
        }

        // The post on one of these sites that a link leads to, also by way of an address that only names it, such
        // as Outlook's and Google's (…?url=https%3A%2F%2F…). Grabbit follows a short link itself.
        function leadsTo(href, sites, short) {
            let u
            try { u = new URL(href, address) } catch (e) { return "" }
            const links = [u.href]
            // Firefox doesn't let an extension loop over them.
            u.searchParams.forEach(value => { if (/^https?:\/\//.test(value)) links.push(value) })
            for (let link of links) {
                link = link.replace(/^http:/, "https:")
                for (const s of sites) {
                    const post = normalize(s, link)
                    if (post) return post
                    if (!short || !s.short) continue
                    try { u = new URL(link) } catch (e) { continue }
                    const host = u.hostname.toLowerCase().replace(PREFIX, "")
                    if (s.short.some(r => full(r.host, host) && full(r.url, u.pathname))) return link.split("#")[0]
                }
            }
            return ""
        }

        // A video that isn't on the page until someone presses play: a link to YouTube around its still, or a box
        // that only says which video it is for.
        const VIDEO_SITES = SITES.filter(s => /^(?:YT|VM|TikTok)$/.test(s.key))
        const VIDEO_LINK = /(?:https?:)?\/\/(?:[\w-]+\.)*(?:youtube(?:-nocookie)?\.com|youtu\.be|vimeo\.com|tiktok\.com)\/[^\s"'<>\\]+/g
        function waiting(element) {
            const anchor = element.closest("a[href]"), link = leadsTo(anchor?.href, VIDEO_SITES)
            // A link in a text, as in a mail, leads to the video's own page. That has no use for this one.
            if (link) return link + (/\S/.test(anchor.textContent) && !anchor.querySelector("img, picture, svg, video") ? "" : from)
            // A Wistia player, the new kind and the old. Its video can also be asked for by its number.
            for (let e = element; e; e = e.getRootNode().host) {
                const box = e.closest("wistia-player[media-id], [class*='wistia_async_']")
                const id = box && (box.getAttribute("media-id") || /wistia_async_(\w+)/.exec(box.getAttribute("class"))?.[1])
                if (/^\w{10}$/.test(id || "")) return "https://fast.wistia.net/embed/iframe/" + id + from
            }
            for (const e of around(element, 5)) {
                const kind = /^lite-(youtube|vimeo)/i.exec(e.tagName)?.[1].toLowerCase() || e.getAttribute("data-plyr-provider")
                const id = kind && (e.getAttribute("videoid") || e.getAttribute("data-plyr-embed-id"))
                if (id && /^[\w-]+$/.test(id)) {
                    const found = leadsTo(kind === "vimeo" ? "https://vimeo.com/" + id : "https://www.youtube.com/watch?v=" + id, VIDEO_SITES)
                    if (found) return found + from
                }
                const named = new Set()
                for (const { name, value } of e.attributes) {
                    // Addresses in JSON have \/ for /, and an <iframe> in an attribute has &amp; for &.
                    if (!name.startsWith("data-") || value.length > 20000) continue
                    for (const [found] of value.replace(/\\\//g, "/").replace(/&amp;/g, "&").matchAll(VIDEO_LINK)) named.add(leadsTo(found, VIDEO_SITES))
                }
                named.delete("")
                if (named.size === 1) return [...named][0] + from
                if (named.size) return ""  // Several. Don't guess.
            }
            return ""
        }
        // The video the page is about, when nobody has pressed play and its still is what is under the pointer. Many pages
        // tell search engines where the file is. The others only say that there is one, and then save.py looks at the
        // page. The still goes along, in case there is no video to get.
        function ownVideo(element, still) {
            const anchor = element.closest("a[href]")
            if (anchor && withPage(anchor.href) !== withPage(page)) return ""
            const videos = described(/VideoObject/)
            if (!videos.length) return ""
            const name = link => String(link || "").split(/[?#]/)[0].split("/").filter(part => part.length > 7).pop()
            const shows = v => !!name(still) && [v.thumbnailUrl, v.thumbnail, v.image].flat().some(x => name(x?.contentUrl || x?.url || x) === name(still))
            const own = videos.length === 1 ? videos[0] : videos.find(shows)
            // A player fits on the screen. An article about a video doesn't, and the pictures in it are only pictures.
            const size = e => e.getBoundingClientRect(), most = (document.defaultView?.innerHeight || 0) * 1.1
            const player = e => !(size(e).height > most) && /player|playback|play-?button|video/i.test([e.tagName, e.id, e.getAttribute("class"), e.getAttribute("aria-label")].join(" "))
            const small = still && size(taken || element).width
            if (!own || !(shows(own) || !(small && small < 200) && around(element, 8).some(player))) return ""
            // The photo of an article can be named as the still of a video in the text. That video has its own player, somewhere else.
            // One over the page, that waits there out of sight or has gone down in the corner, is the one behind this still.
            const post = leadsTo(own.embedUrl, SITES), plain = link => withPage(link).split(/[?#]/)[0], here = size(taken || element)
            const elsewhere = [...document.querySelectorAll("iframe, video, video source")].some(e => {
                const src = addressOf(e) || e.getAttribute("data-src"), r = size(e.closest("video") || e), [x, y] = middle(r)
                return (post ? leadsTo(src, SITES) === post : plain(src) && [own.embedUrl, own.contentUrl].map(plain).includes(plain(src)))
                    && r.width > 100 && r.height > 60 && (Math.abs(x - middle(here)[0]) > here.width / 2 || Math.abs(y - middle(here)[1]) > here.height / 2)
                    && !around(e, 12).some(a => document.defaultView.getComputedStyle(a).position === "fixed")
            })
            if (elsewhere) return ""
            const picture = still ? "&grabbit-image=" + encodeURIComponent(still.split("#")[0]) : ""
            const file = withPage(own.contentUrl)
            if (file && isFile(file, FILM_FILE)) return file + picture
            const time = /^P(?:\d+D)?T(?:(\d+)H)?(?:(\d+)M)?(?:([\d.]+)S)?$/.exec(own.duration) || []
            const seconds = (+time[1] || 0) * 3600 + (+time[2] || 0) * 60 + (+time[3] || 0)
            return post ? post + from : page + streams(null, seconds).replace("&grabbit-more", "") + picture
        }

        // YouTube's own still of a video, on another site.
        const STILL = /^https:\/\/(?:i\d?\.ytimg\.com|img\.youtube\.com)\/vi(?:_webp)?\/([\w-]{11})\//

        // A player from another site inside the page: YouTube or Vimeo in an article. A site Grabbit
        // knows gives its post. Any other player is a page for yt-dlp to try. Small frames are ads and
        // buttons. The page goes along, since some videos only play on the page they were made for.
        function fromFrame(frame) {
            const src = addressOf(frame) || frame.getAttribute("data-src")
            const link = withPage(src)
            if (!link) return ""
            if (isAd(src)) return /^imasdk\./.test(new URL(src).hostname) ? behindAd(frame, !site) : ""
            const post = leadsTo(src, SITES)
            if (post) return post + from
            const box = frame.getBoundingClientRect ? frame.getBoundingClientRect() : {}
            return box.width >= 300 && box.height >= 160 ? link + IN_FRAME : ""
        }

        function fromMedia(e, pageAllowed) {
            return e.tagName === "image" ? withPage(e.href?.baseVal) : e.tagName === "IMG" ? playingBehind(e, pageAllowed) || bestImage(e) : e.tagName === "IFRAME" ? fromFrame(e) : fromVideo(e, pageAllowed)
        }

        // The picture that was taken from under something else, for the outline.
        let taken = null
        const take = (e, found) => {
            if (found) taken = e
            return found
        }

        // A picture of a sound: how loud it is from start to end, or which tones it has. Or its wave, on top of a picture.
        function isWave(element, file) {
            const named = /^https:/.test(file) ? new URL(file).pathname.split("/").pop() : ""
            return [named, ...[...around(element, 6), ...around(taken, 2)].flatMap(e => [e.getAttribute("class"), e.id])]
                .some(text => /wave(?![a-z])|waveform|spectr(?:al|ogram|um)|_spec_/i.test(text || ""))
        }

        // The arrow on a video or its still, when it is a picture of its own. It isn't what was pointed at, so it
        // only counts if nothing is behind it.
        let arrow = ""
        const PLAY = /(?:^|[^a-z]|big|icon|btn|button|video)play(?:$|[^a-z]|btn|button|icon|arrow|circle)|^(?:spill av|se video)/i
        function isPlay(element, file) {
            const box = element.getBoundingClientRect ? element.getBoundingClientRect() : {}
            if (!(Math.max(box.width, box.height) <= 240)) return false
            const named = /^https:/.test(file) ? new URL(file).pathname.split("/").pop().replace(/\.\w+$/, "") : ""
            const words = [element, ...around(element, 3).slice(1)].filter((e, i) => !i || /^(?:A|BUTTON)$/.test(e.tagName))
                .flatMap(e => [e.getAttribute("aria-label"), e.getAttribute("title"), e.getAttribute("alt"), e.getAttribute("class")])
            return [named, ...words].some(text => PLAY.test(text || ""))
        }

        function styleOf(element) {
            const view = document.defaultView
            return view && view.getComputedStyle ? view.getComputedStyle(element) : element.style
        }

        function backgroundOf(element) {
            const style = styleOf(element)
            const image = () => /url\(/.test(style?.backgroundImage) ? style.backgroundImage : onEmpty(element) || ""
            const found = tooSmall(element) ? "" : drawnOn(element, style) || inStyle(image())
            if (found && isTiled(element, style, found)) return ""
            if (!found || !isPlay(element, found)) return found
            arrow = arrow || found
            return ""
        }

        // Old pages lay a strip of a few dots side by side behind everything. How large it is, only the picture itself knows.
        function isTiled(element, style, found) {
            const { backgroundRepeat = "", backgroundSize = "" } = style || {}, link = found.split("#")[0], r = element.getBoundingClientRect()
            if (!/^repeat/.test(backgroundRepeat)) return false
            if (/^\S+(?: \S+)?$/.test(backgroundSize) && backgroundSize.includes("px")) return backgroundSize.split(" ").some((side, n) => /px$/.test(side) && parseFloat(side) < 64 && parseFloat(side) * 1.5 < [r.width, r.height][n])
            if (task === true || task?.shelf || !/^https:/.test(link) || !/^(?:auto(?: auto)?)?$/.test(backgroundSize)) return false
            // Nobody waits while the rabbit moves. It is known the next time.
            if (task?.live && !read.has(link)) {
                const picture = new document.defaultView.Image()
                read.set(link, "")
                picture.onload = () => read.set(link, [picture.naturalWidth, picture.naturalHeight])
                picture.src = link
            }
            const [width, height] = filesOf([link], "size")[0] || []
            return Math.min(width, height) < 64 && (width * 1.5 < r.width || height * 1.5 < r.height)
        }

        // Whether the background is drawn in its own size, or much smaller than the element. In a link over all of a picture
        // that is an arrow at the edge, or a magnifying glass.
        function isSmallOn(element) {
            const { backgroundImage, backgroundPosition, backgroundRepeat, backgroundSize = "" } = styleOf(element) || {}, r = element.getBoundingClientRect()
            // One that starts at the corner or outside is the large picture, that a shop moves along with the pointer.
            if (/^-\S+px|px -\S+px$|^0px 0px$/.test(backgroundPosition)) return false
            const [width, height = width] = /^[\d.]+px(?: [\d.]+px)?$/.test(backgroundSize) ? backgroundSize.split(" ").map(parseFloat) : /^(?:auto(?: auto)?)?$/.test(backgroundSize) ? [0] : []
            return /url\(/.test(backgroundImage) && backgroundRepeat === "no-repeat" && width * 2 < r.width && height * 2 < r.height
        }

        // The picture that a style sheet puts in place of what is in an element, or in the box before or after it. With
        // words next to it, it's a sign that belongs to them.
        function drawnBy(style) {
            const content = style?.content || ""
            return /^(?:url|(?:-webkit-)?image-set)\(/.test(content)
                && !/\)\s*(?:url\(|"|[a-z-]+\()/.test(content.replace(/"(?:[^"\\]|\\.)*"/g, '""')) ? content : ""
        }

        // An icon that is hidden has no size, so it has to be known.
        function drawnOn(element, style = styleOf(element)) {
            const image = drawnBy(style), box = image && element.getBoundingClientRect?.()
            return box && Math.min(box.width, box.height) >= 64 ? inStyle(image) : ""
        }

        function inStyle(image) {
            const m = /url\(\s*(['"]?)(.*?)\1\s*\)/.exec(image)
            if (!m) return ""
            // image-set() holds the same picture for screens with more and more dots.
            const set = [...image.matchAll(/url\(\s*(['"]?)(.*?)\1\s*\)\s*([\d.]+)(?:dppx|x)/g)].sort((a, b) => b[3] - a[3])
            const link = set[0]?.[2] || m[2]
            // Icons and patterns are often written into the style sheet too, but they are short.
            return asPicture(withPage(link)) || svgData(link) || (ONLY_HERE.test(link) && (link.startsWith("blob:") || link.length > 20000) ? link : "")
        }

        // Many pages put it on the empty box before or after what is in an element, to shade or move it on its own.
        // One of those can also be an icon, or a pattern over everything.
        function onEmpty(element) {
            const view = document.defaultView, r = element.getBoundingClientRect?.()
            if (!view?.getComputedStyle || !r?.width) return ""
            const boxes = ["::before", "::after"].map(name => view.getComputedStyle(element, name))
            const most = style => parseFloat(style.width) * parseFloat(style.height) * 2 > r.width * r.height
            // In a line of text the browser doesn't tell how large it is, and then it is nearly always an icon.
            const drawn = boxes.find(style => drawnBy(style) && style.opacity !== "0" && style.display !== "none" && style.visibility !== "hidden"
                && most(style) && Math.min(parseFloat(style.width), parseFloat(style.height)) >= 64)
            if (drawn && inStyle(drawn.content)) return drawn.content
            return boxes.find(style => /url\(/.test(style.backgroundImage) && style.content !== "none" && style.opacity !== "0" && fills(style) && most(style))?.backgroundImage
        }

        // One picture, and not a pattern.
        function fills(style) {
            return /no-repeat/.test(style.backgroundRepeat || "repeat") || /cover|contain|100%/.test(style.backgroundSize || "auto")
        }

        // The only sound in a small box around the pointer, like a sound effect with its name, its wave and a button.
        // Its file is in the player, in the player's own attributes, behind the download button, or in what the page
        // tells search engines. The name goes along, since such files are often only called 1489.mp3.
        const SOUND_LINK = /^(?:https?:)?\/[^\s"'<>{}]+\.(?:mp3|m4a|aac|wav|aiff?|flac|ogg|opus)(?:\?[^\s"'<>]*)?$/i
        function soundAt(element) {
            const track = trackAt(element)
            if (track) return track
            const known = knownSounds()
            let found = null
            for (const e of around(element, 12)) {
                if (!e.getBoundingClientRect || e.getBoundingClientRect().height > 360) break
                const sounds = soundsIn(e, known)
                if (sounds.length > 1) break
                if (!sounds.length) continue
                found = { box: e, link: sounds[0].link, name: sounds[0].name || nameIn(e) }
                if (found.name) break
            }
            // The page about one sound, pointed at in its player.
            const own = !found && known.get(location.pathname)
            const player = own && around(element, 6).find(e => /wave|player|audio/i.test(e.getAttribute("class") || ""))
            if (player) found = { box: player, ...own }
            const path = found && new URL(found.link).pathname
            const about = found && !found.name && [...document.querySelectorAll("meta[content]")].some(e => e.content.endsWith(path))
            const name = found && (found.name || (about ? document.querySelector("meta[property='og:audio:title'], meta[property='og:title']")?.content : ""))
            return found ? take(found.box, found.link + from + (name ? "&grabbit-name=" + encodeURIComponent(name) : "")) : ""
        }

        // One of the tracks the page lists for search engines among its own elements, each with its name and files, like the
        // Internet Archive. It's the one in the row under the pointer, or else the one that is in the player around it.
        function trackAt(element) {
            const plain = text => (text || "").replace(/\s+/g, " ").trim()
            const tracks = [...document.querySelectorAll("[itemtype$='/AudioObject']")].filter(e => !e.querySelector("[itemscope]")).map(e => ({
                name: plain(e.querySelector("[itemprop=name]")?.content),
                links: [...e.querySelectorAll("[itemprop=associatedMedia], [itemprop=contentUrl]")].map(e => withPage(e.href || e.content).split("#")[0]).filter(link => SOUND_LINK.test(link))
            })).filter(track => track.links.length)
            if (!tracks.length) return ""
            let track = null
            for (const e of around(element, 4)) {
                const texts = new Set([e, ...[...e.querySelectorAll("*")].slice(0, 200)].map(e => plain(e.textContent)))
                const named = tracks.filter(({ name }) => name && texts.has(name))
                if (named.length === 1) track = named[0]
                if (named.length) break
            }
            const root = element.getRootNode(), file = link => link.split("/").pop()
            if (!track && root.host) {
                const heard = [...root.querySelectorAll("audio, video")].map(e => file(e.currentSrc || e.src || "")).filter(Boolean)
                track = tracks.find(({ links }) => links.some(link => heard.includes(file(link)))) || (tracks.length === 1 ? tracks[0] : null)
            }
            if (!track) return ""
            // The same track in several sizes: the plainest name is the largest one. Not every program opens ogg.
            const [link] = track.links.sort((a, b) => /\.(?:ogg|opus)$/i.test(a) - /\.(?:ogg|opus)$/i.test(b) || a.length - b.length)
            return take(element, link + from + (track.name ? "&grabbit-name=" + encodeURIComponent(track.name.slice(0, 80)) : ""))
        }

        // The same sound can be there in several formats. Not every program opens ogg.
        function soundsIn(box, known) {
            const found = new Map(), rank = link => /\.(?:wav|aiff?|flac)$/i.test(link) ? 2 : /\.(?:ogg|opus)$/i.test(link) ? 0 : 1
            const add = (href, name) => {
                const link = withPage(href).split("#")[0]
                if (!link) return
                const path = new URL(link).pathname, same = path.replace(/(?:[-_](?:lq|hq|preview))?\.\w+$/, "")
                if (!found.has(same) || rank(path) > found.get(same).rank) found.set(same, { link, name, rank: rank(path) })
            }
            for (const e of [box, ...box.querySelectorAll("*")].slice(0, 3000)) {
                if (/^(?:AUDIO|SOURCE|A)$/.test(e.tagName) && SOUND_FILE.test((e.src || e.href || "").split("?")[0])) add(e.src || e.href)
                for (const { value } of e.attributes) {
                    if (value.length < 1000 && SOUND_LINK.test(value)) add(value)
                    // What the page has written down for its own player.
                    if (/^\s*[[{]/.test(value) && value.length < 5000) for (const [, link] of value.replace(/\\\//g, "/").matchAll(/"(https:[^"]+)"/g)) if (SOUND_LINK.test(link)) add(link)
                }
                const sound = e.tagName === "A" && known.get(e.pathname)
                if (sound) add(sound.link, sound.name)
            }
            return [...found.values()]
        }

        // The page of each sound the page tells search engines about, its file and its name.
        function knownSounds() {
            const found = new Map()
            for (const { url, contentUrl, name } of described(/Audio|Music/)) {
                const link = SOUND_LINK.test(contentUrl) && withPage(String(contentUrl).replace(/^http:/, "https:")).split("#")[0]
                if (!link) continue
                try { found.set(new URL(url || page, page).pathname, { link, name: String(name || "").slice(0, 80) }) } catch (e) { /* No address. */ }
            }
            return found
        }

        // What the page tells search engines about, of one kind.
        function described(kind) {
            const found = []
            const read = data => {
                if (!data || typeof data !== "object") return
                if (kind.test(data["@type"])) found.push(data)
                Object.values(data).forEach(read)
            }
            for (const script of document.querySelectorAll('script[type="application/ld+json"]')) {
                try { read(JSON.parse(script.textContent)) } catch (e) { /* Not JSON after all. */ }
            }
            return found
        }

        function nameIn(box) {
            const titles = box.querySelectorAll("h1, h2, h3, h4, h5, [class*=title i], [class*=name i], [class*=description i], a[href], p")
            const texts = [...titles].map(e => (e.getAttribute("title") || e.textContent).replace(/\s+/g, " ").trim())
            return (texts.find(text => text.length > 2 && text.length < 200 && !/^(?:play|download|last ned|spill av|share|del|free|\d[\d:.,]*)\b/i.test(text)) || "").slice(0, 80)
        }

        // The element and a few of its parents, below <body>.
        function around(element, count) {
            const list = []
            for (let e = element; e && list.length < count; e = e.parentElement) {
                if (e === document.body || e === document.documentElement) break
                list.push(e)
            }
            return list
        }

        // All that lies in a place, the topmost first, also inside web components.
        function stack(x, y, root = document, seen = new Set()) {
            for (const e of root.elementsFromPoint?.(x, y) || []) {
                if (seen.has(e)) continue
                const within = shadowOf(e)
                if (within && within !== root && !seen.has(within)) stack(x, y, within, seen.add(within))
                seen.add(e)
            }
            return [...seen].filter(e => e.tagName)
        }

        const middle = box => [box.left + box.width / 2, box.top + box.height / 2]

        // Of pictures in the same place, one on top of the element doesn't count when there is one below that is closer to it
        // in the page: a slide that comes in over the next one has its own picture.
        function beneath(element, all, found) {
            const at = all.indexOf(element), own = []
            for (let e = element; e; e = outOf(e)) own.push(e)
            const far = e => { while (e && !own.includes(e)) e = outOf(e); return own.indexOf(e) }
            const least = Math.min(...found.filter(e => all.indexOf(e) > at).map(far))
            return found.filter(e => all.indexOf(e) > at || far(e) <= least)
        }

        // The part of it that shows. A box around it can cut it off, as with the slides on each side in a carousel.
        function seen(e, r = e.getBoundingClientRect()) {
            const view = document.defaultView, box = { left: r.left, top: r.top, right: r.left + r.width, bottom: r.top + r.height }
            let { position } = view.getComputedStyle(e)
            for (let a = parentOf(e); a && a !== document.body && a !== document.documentElement && position !== "fixed"; a = parentOf(a)) {
                const style = view.getComputedStyle(a)
                if (position === "absolute" && style.position === "static") continue  // It isn't placed in that one.
                position = style.position
                // Words, and what has no box of its own, cut nothing off, whatever the style sheet says.
                if (!/hidden|clip|auto|scroll/.test(style.overflowX) || /^(?:inline|contents)$/.test(style.display)) continue
                const own = a.getBoundingClientRect()
                box.left = Math.max(box.left, own.left); box.right = Math.min(box.right, own.left + own.width)
                box.top = Math.max(box.top, own.top); box.bottom = Math.min(box.bottom, own.top + own.height)
            }
            return box
        }
        function shownOf(e) {
            const { left, top, right, bottom } = seen(e)
            return { left, top, right, bottom, width: Math.max(right - left, 0), height: Math.max(bottom - top, 0) }
        }
        function isCutOff(e) {
            const { left, top, right, bottom } = seen(e)
            return right - left < 2 || bottom - top < 2
        }
        // Of two that lie in the same place, whether the first is on top of the other: the style sheet can say so, whatever
        // the order they come in.
        function isAbove(a, b) {
            const all = new Set(), level = e => { const style = document.defaultView.getComputedStyle(e); return style.position === "static" ? 0 : +style.zIndex || 0 }
            for (let e = b; e; e = parentOf(e)) all.add(e)
            while (parentOf(a) && !all.has(parentOf(a))) a = parentOf(a)
            while (b && parentOf(b) !== parentOf(a)) b = parentOf(b)
            return Boolean(b) && level(a) > level(b)
        }

        // The middle of a box, or of what shows of it when that is outside the window: the browser finds nothing there.
        function middleShown(box) {
            const { innerWidth, innerHeight } = document.defaultView, [x, y] = middle(box)
            const shown = (at, from, to, most) => (at < 0 || at >= most) && from < most && to > 0 ? (Math.max(from, 0) + Math.min(to, most)) / 2 : at
            return [shown(x, box.left, box.left + box.width, innerWidth), shown(y, box.top, box.top + box.height, innerHeight)]
        }
        // Where the pointer is in a box, or the middle of it when only the browser knows. One that is larger than the window
        // can have several pictures, and then the middle of what shows is rather another one. In a list that scrolls, the middle
        // can be cut off, and something else on the page lies there. So then it's the middle of what is left of it.
        function spotIn(box, element) {
            const { x, y } = task?.at || {}, { innerWidth, innerHeight } = document.defaultView
            if (x >= box.left && x <= box.right && y >= box.top && y <= box.bottom) return [x, y]
            const { left, top, right, bottom } = seen(element, box), [across, down] = middle(box)
            if (left < right && top < bottom && (across < left || across > right || down < top || down > bottom)) return middleShown({ left, top, width: right - left, height: bottom - top })
            return box.width <= innerWidth && box.height <= innerHeight ? middleShown(box) : middle(box)
        }

        // A picture or player under a layer on top of it (a caption, a play button, a shade).
        // Only when the layer isn't much larger, so a big box with a picture in it doesn't count.
        function underneath(element) {
            if (!document.elementsFromPoint || !element.getBoundingClientRect) return []
            const box = element.getBoundingClientRect()
            if (!box.width || !box.height) return []
            const spot = spotIn(box, element), all = stack(...spot)
            // Where the rabbit was let go, a smaller one counts as well, when it can be seen through all that lies on it.
            const exact = task?.at && spot[0] === task.at.x && spot[1] === task.at.y
            const clear = e => all.slice(0, all.indexOf(e)).every(on => on.contains(e) || /^(?:IMG|VIDEO)$/.test(on.tagName)
                || (style => CLEAR.test(style.backgroundColor) && !/url\(/.test(style.backgroundImage))(document.defaultView.getComputedStyle(on)))
            return beneath(element, all, all.filter(e => {
                if (!/^(?:IMG|VIDEO|IFRAME|image)$/.test(e.tagName) || !isShowing(e) || barOver(e, element)) return false
                const own = e.getBoundingClientRect()
                return own.width * own.height * 2 >= box.width * box.height || exact && Math.min(own.width, own.height) >= LEAST && clear(e)
            }))
        }

        // The box a layer covers: its own, or that of the card it is in. A link in a card often covers
        // the whole card with an empty ::after, and then its own box is only the text.
        function covers(element) {
            const view = document.defaultView
            if (view && view.getComputedStyle) {
                const stretched = ["::before", "::after"].some(pseudo => {
                    const style = view.getComputedStyle(element, pseudo)
                    return style.position === "absolute" && style.content && !/^(?:none|normal)$/.test(style.content)
                })
                if (stretched) {
                    for (const e of around(element, 12)) {
                        if (view.getComputedStyle(e).position !== "static") return e.getBoundingClientRect()
                    }
                }
            }
            return element.getBoundingClientRect()
        }

        // Whether that ::after is over all of the box, and not an underline or an arrow drawn the same way.
        function isStretched(link, box) {
            const own = link.getBoundingClientRect(), all = box.width * box.height, larger = all / (own.width * own.height)
            return larger > 1.1 && ["::before", "::after"].some(pseudo => {
                const style = document.defaultView.getComputedStyle(link, pseudo), part = parseFloat(style.width) * parseFloat(style.height) / all
                // Words that are most of the card are a link almost as large. Then it has to be over all of it.
                return style.position === "absolute" && (larger > 1.5 ? !(part < 0.5) : part > 0.9)
            })
        }

        // The box a link covers when it does that with an empty element in it, and not an ::after. Then the pointer is on that one.
        function stretchedIn(link, element) {
            const own = link.getBoundingClientRect(), box = element.getBoundingClientRect()
            return box.width * box.height > own.width * own.height * 1.5 && !element.textContent.trim() && !element.querySelector("img, video, picture") ? box : null
        }

        // The browser leaves out what doesn't react to the pointer.
        function isSilent(e) {
            return document.defaultView?.getComputedStyle(e).pointerEvents === "none" || Boolean(e.closest("[inert]"))
        }

        // The picture or video that fills most of the layer's box. Unlike underneath(), it also finds
        // pictures that don't react to the pointer (pointer-events: none). The one showing wins when
        // several lie on top of each other, like the slides of a carousel. Of two side by side it's the one the pointer is
        // on. When only the browser knows where that is, it can be either, and then it is none of them.
        let either = false
        function covered(element, skip) {
            if (!element.getBoundingClientRect) return null
            const box = covers(element)
            if (!box.width || !box.height) return null
            for (const parent of around(element, 12)) {
                const least = box.width * box.height * 0.4, fits = []
                for (const e of parent.querySelectorAll("img, video")) {
                    const r = e.getBoundingClientRect(), own = { e, right: r.left + r.width, bottom: r.top + r.height, left: r.left, top: r.top }
                    const width = Math.min(own.right, box.left + box.width) - Math.max(r.left, box.left)
                    const height = Math.min(own.bottom, box.top + box.height) - Math.max(r.top, box.top)
                    if (e === skip || width <= 0 || height <= 0 || width * height < least || !isShowing(e) || barOver(e, element) || isCutOff(e)) continue
                    fits.push({ ...own, size: width * height })
                }
                if (!fits.length) continue
                const best = fits.reduce((a, b) => b.size > a.size || (b.size === a.size && !isAbove(a.e, b.e)) ? b : a), at = task?.at
                const beside = fits.some(a => Math.min(a.right, best.right) - Math.max(a.left, best.left) < 2 || Math.min(a.bottom, best.bottom) - Math.max(a.top, best.top) < 2)
                if (!beside) return best.e
                either = !at
                return at ? fits.filter(a => a.left <= at.x && at.x < a.right && a.top <= at.y && at.y < a.bottom).pop()?.e ?? null : null
            }
            return null
        }

        // The only picture in a box, with nothing else there, under a layer over all of it that is much wider.
        function alone(element) {
            const box = element.getBoundingClientRect(), parent = around(element, 12).find(e => e.querySelector("img, video, iframe, canvas"))
            const [e, more] = parent?.querySelectorAll("img, video, iframe, canvas") || [], r = e?.getBoundingClientRect()
            return r && !more && !element.contains(e) && !parent.textContent.trim() && Math.min(r.width, r.height) >= 100 && isShowing(e) && !isCutOff(e) && !barOver(e, element)
                && r.left > box.left - 1 && r.top > box.top - 1 && r.right < box.right + 1 && r.bottom < box.bottom + 1 ? e : null
        }

        const overCard = element => element.closest("a[href]") || element.closest("button, [role=button]")

        // The picture of a card with a link stretched over all of it, text and price included: the only
        // large one in there. Several about as large are for the pointer to choose between, and it can't
        // through the link.
        function ofCard(element) {
            const view = document.defaultView
            const link = element.closest && overCard(element)
            if (!link || !link.getBoundingClientRect || !view?.getComputedStyle) return null
            const empty = stretchedIn(link, element), box = empty || covers(link)
            if (!(empty || isStretched(link, box)) && (!link.matches("a[href]") || link.textContent.trim() || link.querySelector("img, video, picture"))) return null
            // A small one, like the face of whoever wrote it, only when the card has no large one.
            for (const least of [LEAST, 64]) for (const parent of around(link, 12).slice(1)) {
                const inside = [...parent.querySelectorAll("img, video")].map(e => ({ e, r: e.getBoundingClientRect() })).filter(({ e, r }) => {
                    const width = Math.min(r.left + r.width, box.left + box.width) - Math.max(r.left, box.left)
                    const height = Math.min(r.top + r.height, box.top + box.height) - Math.max(r.top, box.top)
                    return width > 0 && height > 0 && width * height * 2 > r.width * r.height && Math.max(r.width, r.height) >= least && isShowing(e) && !isCutOff(e)
                }).sort((a, b) => b.r.width * b.r.height - a.r.width * a.r.height)
                if (!inside.length) continue
                const [{ e, r }, next] = inside
                // A chart or a map that is larger than it is what the card is about.
                if (least < LEAST && [...parent.querySelectorAll("svg, canvas")].some(on => size(on) > size(e) && !tooSmall(on, LEAST) && isShowing(on) && !isCutOff(on))) return null
                const apart = next && (Math.abs(next.r.left - r.left) > r.width / 2 || Math.abs(next.r.top - r.top) > r.height / 2)
                return apart && next.r.width * next.r.height * 2 > r.width * r.height ? null : e
            }
            return null
        }

        // A background picture under a layer that isn't in it, or on a box further out: a large picture with
        // its title in several boxes on top. Never the wallpaper of the whole page, or a pattern.
        function backdrop(element, most = Infinity) {
            if (!document.defaultView?.getComputedStyle || !element.getBoundingClientRect) return ""
            const all = covers(element)
            // The picture can be the smaller half of a card, with the link's own words on it.
            return isStretched(element, all) && backdropIn(all, element, most) || backdropIn(shownOf(element), element, most)
        }
        function backdropIn(box, element, most) {
            const view = document.defaultView
            if (!box.width || !box.height) return ""
            const below = stack(...spotIn(box, element)), [x, y] = spotIn(box, element)
            const silent = [...new Set(around(element, 3).flatMap(e => [...e.querySelectorAll("*")]))].slice(0, 400).filter(e => {
                const r = e.getBoundingClientRect()
                return r.left <= x && x <= r.right && r.top <= y && y <= r.bottom && isSilent(e)
            })
            for (const e of new Set([...silent.reverse(), ...below, ...stack(...middle(box)), ...around(element, 12)])) {
                if (e === document.body || e === document.documentElement) continue
                const r = e.getBoundingClientRect(), style = view.getComputedStyle(e)
                if (style.position === "fixed" || r.height > view.innerHeight * 1.1 || barOver(e, element)) continue
                if (r.width * r.height * 2 < box.width * box.height || r.width * r.height > most || !isShowing(e)) continue
                if (/url\(/.test(style.backgroundImage) && !fills(style)) continue
                const found = take(e, backgroundOf(e))
                if (found) return found
            }
            return ""
        }

        // A drawing on top of a picture or video that is rather part of that: an arrow in the middle of it, or
        // a decoration across it, pointed at where nothing is drawn. A logo in the corner is still a logo.
        function isSign(element, drawn, pageAllowed) {
            const below = [...underneath(drawn), covered(drawn)].find(e => e && fromMedia(e, pageAllowed))
            if (!below) return false
            const a = drawn.getBoundingClientRect(), b = below.getBoundingClientRect()
            if (element === drawn && a.width * a.height * 4 > b.width * b.height) return true
            return Math.abs(a.left + a.width / 2 - b.left - b.width / 2) < b.width / 10
                && Math.abs(a.top + a.height / 2 - b.top - b.height / 2) < b.height / 10
        }

        // The videos in an element, also inside players built from web components.
        function videosIn(root) {
            return [...root.querySelectorAll("*")].flatMap(e =>
                e.tagName === "VIDEO" ? [e] : shadowOf(e) ? videosIn(shadowOf(e)) : [])
        }

        // A video that plays where a picture is: its still, left on the page behind or in front of it, or
        // the picture on its play button, or an arrow in the middle of it.
        function playingBehind(img, pageAllowed) {
            const box = img.getBoundingClientRect ? img.getBoundingClientRect() : {}
            if (!box.width || !box.height) return ""
            const button = img.closest("button, [role=button]")
            for (const e of around(img, 8)) {
                for (const video of videosIn(e)) {
                    const r = video.getBoundingClientRect()
                    const inside = r.left <= box.left + 4 && r.top <= box.top + 4 && r.right >= box.right - 4 && r.bottom >= box.bottom - 4
                    const same = inside && r.width * r.height < box.width * box.height * 1.3
                    const middle = inside && box.width * box.height * 16 < r.width * r.height
                        && Math.abs(box.left + box.width / 2 - r.left - r.width / 2) < r.width / 10
                        && Math.abs(box.top + box.height / 2 - r.top - r.height / 2) < r.height / 10
                    if (!(same ? video.currentTime > 0 : inside && (button || (middle && img.tagName !== "IMG")))) continue
                    const style = document.defaultView?.getComputedStyle(video)
                    if (style && (style.opacity === "0" || style.visibility === "hidden")) continue
                    const found = fromVideo(video, pageAllowed)
                    if (found) return found
                }
            }
            return ""
        }

        // The drawing under the pointer, or the only one in the link or button that is.
        function drawingAt(element) {
            const own = element.closest("svg") ? drawing(element) : cutOut(element)
            if (own || element.closest("svg")) return own
            const inside = element.querySelectorAll("svg")
            return inside.length === 1 && !element.querySelector("img, video, iframe") && around(element, 1).length
                && element.closest("a, button, [role=button], [role=img]") ? drawing(inside[0]) : ""
        }

        // The only logo in a small box, when it doesn't react to the pointer. What lies in a button there is that one's sign.
        function silentIn(element) {
            const { width, height } = element.getBoundingClientRect()
            if (!width || Math.max(width, height) > 400) return ""
            const [logo, more] = [...element.querySelectorAll("img, svg")].filter(e => {
                const link = e.closest("a, button, [role=button]")
                return !e.parentElement.closest("svg") && !tooSmall(e, 32) && isShowing(e) && !isCutOff(e) && (link === element || !element.contains(link))
            })
            return logo && !more && isSilent(logo) ? take(logo, logo.tagName === "IMG" ? bestImage(logo) : drawing(logo)) : ""
        }

        // The only drawing in the middle of a small card, below a layer with buttons to copy it. Pages with icons have those.
        function belowButtons(element) {
            const card = around(element, 3).find(e => { const { width, height } = e.getBoundingClientRect(); return Math.min(width, height) >= 64 && Math.max(width, height) <= 400 && e.querySelector("button, [role=button], [role=menuitem]") })
            const found = card ? [...new Set(stack(...middle(card.getBoundingClientRect())).map(e => e.closest("svg")).filter(e => e && !card.contains(e)))] : []
            return found.length === 1 && !tooSmall(found[0], DRAWING) && isShowing(found[0]) ? take(found[0], drawing(found[0])) : ""
        }

        // A picture search shows small copies of pictures on other sites, and knows where each of them is: Google in
        // the link it puts under the pointer, Bing next to the picture, DuckDuckGo in the address when one is open.
        const SEARCH = /(?:^|\.)(google|bing|duckduckgo)\.[a-z.]{2,6}$/i.exec(location.hostname)?.[1].toLowerCase()
        // The picture, with the page it is on as #grabbit-from=, instead of the search.
        function original(link, on) {
            const href = withPage(String(link || "").replace(/^http:/, "https:"))
            return href && /^https?:/.test(on || "") ? href.split(FROM)[0] + FROM + encodeURIComponent(on.split("#")[0]) : href
        }
        function searched(element) {
            if (SEARCH === "google") {
                const tile = element.closest("[data-docid]")
                const link = element.closest("a[href*='/imgres?']") || tile?.querySelector("a[href*='/imgres?']")
                const about = link ? new URL(link.href, location.href).searchParams : new Map()
                return original(about.get("imgurl") || (tile && googled().get(tile.dataset.docid)), about.get("imgrefurl") || tile?.dataset.lpage)
            }
            if (SEARCH === "bing") {
                const tile = element.closest("[m], [data-m]") || element.closest(".imgpt, .iuscp")?.querySelector("[m]")
                const about = binged(tile)
                if (about) return about
                // The open one is in a frame over the others, that belongs to the page.
                const box = element.getBoundingClientRect()
                try { element = inside(element.contentDocument, box.left, box.top) } catch (e) { return "" }
                return element ? searched(element) : ""
            }
            const open = SEARCH === "duckduckgo" && element.closest("aside") && new URLSearchParams(location.search).get("iai")
            return open ? original(open) : ""
        }
        function binged(tile) {
            try {
                const about = JSON.parse(tile.getAttribute("m") || tile.getAttribute("data-m"))
                return original(about.murl, about.purl)
            } catch (e) { return "" }
        }
        // Google's pictures by their number, from the page's own data. It doesn't have those that came on the way down.
        function googled(sizes = new Map()) {
            const found = new Map()
            for (const script of document.scripts || []) {
                for (const m of script.textContent.matchAll(/"([\w-]+)",\["https:[^"]*",\d+,\d+\],\["(https?:[^"]+)",(\d+),(\d+)\]/g)) {
                    try { found.set(m[1], JSON.parse('"' + m[2] + '"')); sizes.set(m[1], [+m[4], +m[3]]) } catch (e) { /* Not text after all. */ }
                }
            }
            return found
        }

        function generic(element, pageAllowed) {
            if (!element || !element.closest) return ""
            const elsewhere = SEARCH && searched(element) || pageAllowed && waiting(element)
            if (elsewhere) return elsewhere
            const found = atPointer(element, pageAllowed)
            const sound = pageAllowed && found && isWave(element, found) && soundAt(element)
            if (sound) return sound
            // Only instead of a picture, a locked video, or nothing.
            const locked = found.endsWith(LOCKED) ? LOCKED : ""
            const own = pageAllowed && !/&grabbit-(?:length|frame|file)|^(?!https:)./.test(found) && !(found && isFile(found, FILM_FILE, SOUND_FILE, LINKED_FILE, LINKED_SOUND, LINKED_PICTURE, PAPER)) && ownVideo(element, locked ? "" : found)
            if (own) return own + locked
            const still = pageAllowed && STILL.exec(found)
            return still ? "https://www.youtube.com/watch?v=" + still[1] + from : found
        }

        function atPointer(element, pageAllowed) {
            const map = pageAllowed && mapAt(element)
            if (map) { shownBy.set(CANVAS, [map]); return take(map, CANVAS) }
            // 1. A link to a picture or video file. Often the full size of the picture it holds.
            // Or a page about it that is only named like a file, as on GitHub, so the picture goes along.
            const anchor = element.closest("a[href]")
            const link = mediaLink(anchor?.href)
            if (link && isFile(link, FILM_FILE, LINKED_FILE)) return link  // Never its still.
            if (link) {
                const inside = anchor.querySelectorAll("img")
                const shown = element.closest("img") || (inside.length === 1 ? inside[0] : null)
                const file = shown ? bestImage(shown).split("#")[0] : ""
                return file.startsWith("https:") && file !== link.split("#")[0] ? link + "&grabbit-image=" + encodeURIComponent(file) : link
            }
            // 2. A picture.
            const img = element.closest("img, input[type=image]") || element.closest("picture")?.querySelector("img")
            const picture = img ? bestImage(img) : ""
            const behind = picture && playingBehind(img, pageAllowed)
            if (behind) return behind
            // One that doesn't show, like the next slide, can lie on top of the one that does.
            arrow = picture && (isPlay(img, picture) || !isShowing(img)) ? picture : ""
            const meant = picture && !arrow && standsFor(img, picture)
            if (meant) return take(meant, bestImage(meant))
            if (picture && !arrow) return picture
            const object = element.closest("object, embed")
            const file = object ? mediaLink(object.getAttribute("data") || object.getAttribute("src")) : ""
            if (file) return file
            // 3. A video.
            const video = element.closest("video")
            const playing = video && isShowing(video) ? fromVideo(video, pageAllowed) : ""
            if (playing) return playing
            const paper = element.tagName === "IFRAME" && withPage(element.getAttribute("src"))
            if (paper && isFile(paper, PAPER)) return paper
            if (element.tagName === "IFRAME" && element.getAttribute("src") !== "") return fromFrame(element)
            const audio = element.closest("audio")
            const heard = audio?.currentSrc || audio?.src || audio?.querySelector("source[src]")?.src
            const sound = withPage(heard) || (pageAllowed && /^(?:blob:|data:audio\/)/i.test(heard || "") ? task?.live ? page + from : handOver(heard) : "")
            if (sound) return sound
            // A logo or an illustration. One in a button is rather a sign on top of something else, like the
            // arrow on a video, so that waits until nothing else was found. On sites Grabbit knows, drawings are
            // the site's own buttons.
            const drawn = pageAllowed && element.closest("svg")
            if (drawn && !tooSmall(drawn) && !element.closest("button, [role=button]") && !isSign(element, drawn, pageAllowed)) {
                const own = soundAt(element) || drawing(element)
                if (own) return own
            }
            const cut = pageAllowed && !element.closest("button, [role=button]") && cutOut(element)
            if (cut && !isSign(element, element, pageAllowed)) return take(element, cut)
            const open = pageAllowed && inGallery(element), large = open && fromMedia(open, pageAllowed)
            if (large) return take(open, large)
            // 4. A background picture on the element or a parent.
            either = false
            const layer = covered(element, arrow && img)
            const below = either ? [] : [...underneath(element), layer].filter(e => e && !(arrow && e === img))
            for (const e of around(element, 4)) {
                const found = isShowing(e) && backgroundOf(e)
                // Something shown until the real picture has loaded in front of it doesn't count. Nor does a sign on top of one.
                const front = found && below.find(m => (e.contains(m) || isSmallOn(e)) && isShowing(m) && fromMedia(m, pageAllowed))
                if (found) return front ? take(front, fromMedia(front, pageAllowed)) : take(e, playingBehind(e, pageAllowed) || found)
            }
            // 5. A picture or video under a layer on top of it.
            for (const e of below) {
                const found = take(e, fromMedia(e, pageAllowed))
                if (found) return found
            }
            // 6. The only video in a box around the pointer, like a player with its controls.
            // One that doesn't show can be a preview that waits for the pointer, so that counts last.
            let unseen = null
            for (const e of around(element, 5)) {
                const videos = e.querySelectorAll("video")
                if (videos.length === 1 && (barOver(videos[0], element) || !isNear(videos[0], element, e))) break
                if (videos.length === 1 && isShowing(videos[0])) return pageAllowed && trackAt(element) || fromVideo(videos[0], pageAllowed, true)
                if (videos.length === 1) unseen ||= videos[0]
                if (videos.length > 1) break
                const frames = videos.length ? [] : [...e.querySelectorAll("iframe")].filter(fromFrame)
                if (frames.length === 1 && !isNear(frames[0], element, e)) break
                if (frames.length === 1) return fromFrame(frames[0])
                if (frames.length > 1) break
            }
            const near = pageAllowed ? soundAt(element) : ""
            if (near) return near
            // 7. The picture of a card with a link over all of it, or a background further down or out.
            const card = ofCard(element), only = card ? null : alone(element), over = overCard(element), all = card && (stretchedIn(over, element) || covers(over)), own = card?.getBoundingClientRect()
            // A name or a logo on top of a large background isn't what that link is about.
            const most = card ? all.width * all.height * 1.3 : 0
            const wide = card && own.width * own.height * 4 < all.width * all.height ? backdrop(element, most) : ""
            const found = wide || (card && take(card, fromMedia(card, pageAllowed))) || backdrop(element) || (only && take(only, fromMedia(only, pageAllowed))) || (pageAllowed ? drawingAt(element) || silentIn(element) || belowButtons(element) : "") || arrow
            // 8. What is painted on a <canvas>: a chart, a map, a drawing.
            const layers = found || !pageAllowed ? [] : canvases(element)
            // The page can paint its own picture there, bent or moving, and keep the real one out of sight.
            const alike = e => e.tagName === "IMG" && size(e) * 2 > size(element) && size(element) * 2 > size(e) && !barOver(e, element)
            const real = layers.length && stack(...spotIn(element.getBoundingClientRect(), element)).find(alike)
            const last = found || (real && take(real, bestImage(real))) || (unseen ? fromVideo(unseen, pageAllowed, true) : "")
            // A map under a link over all of it.
            const under = !last && !layers.length && pageAllowed && stack(...spotIn(element.getBoundingClientRect(), element)).map(e => e.closest(MAP)).find(e => e && size(e) * 2 > size(element) && mapAt(e))
            if (last || !(layers.length || under)) return last
            shownBy.set(CANVAS, under ? [under] : layers)
            return under ? take(under, CANVAS) : CANVAS
        }

        // The large picture in a gallery that is open over the page. After "next" the pointer is still on the arrow. That is
        // beside the picture, and on top of what the page has there. A button can also be a small copy of a picture.
        function inGallery(element) {
            const button = element.closest("button, [role=button]"), view = document.defaultView
            if (!button?.parentElement || !view?.getComputedStyle || backgroundOf(element) || backgroundOf(button)) return null
            const over = e => e.matches("dialog[open], [aria-modal=true]") || (style => style.position === "fixed" && style.zIndex >= 100)(view.getComputedStyle(e))
            const gallery = around(button.parentElement, 12).filter(over).pop()
            const all = [...gallery?.querySelectorAll("img, video") || []].filter(e => {
                const r = e.getBoundingClientRect()
                return Math.min(r.width, r.height) >= 200 && isShowing(e) && stack(...middle(r)).includes(e)
            })
            return all.length === 1 ? all[0] : null
        }

        // Web components keep their content in a shadow root, where :hover on the page only finds the
        // component itself. Goes to the element inside, and tries each component on the way out.
        function anywhere(pointed, pageAllowed) {
            // One without a box of its own can still have the picture inside.
            const outer = withBox(pointed)
            let element = outer
            for (let inner = pointed, root; (root = shadowOf(inner));) {
                inner = inside(root)
                if (inner) element = withBox(inner)
            }
            while (element) {
                const found = generic(element, pageAllowed)
                // The arrow on the play button of a player built from web components.
                const player = pageAllowed && /^data:image\/svg/.test(found) && element.closest("button, [role=button]") && videoInside(outer)
                if (found) return player ? fromVideo(player, pageAllowed, true) || found : found
                element = element.getRootNode ? element.getRootNode().host : null
            }
            const hidden = pageAllowed && videoInside(outer)
            return hidden ? fromVideo(hidden, pageAllowed, true) : ""
        }

        // What the pointer is on, inside the web components there.
        function innermost(element) {
            for (let inner; (inner = shadowOf(element) && inside(shadowOf(element)));) element = inner
            return element
        }

        // Whether an element can be part of the player there: on the video, or on a bar with buttons just above or below it.
        // On a small page, the box around them both can be the whole article. A drawing is something of its own.
        function isNear(video, element, around) {
            const r = video.getBoundingClientRect(), own = element.getBoundingClientRect(), [x, y] = task?.at ? spotIn(own, element) : middle(own)
            if (!r.width || !r.height) {  // One that waits. Then the box tells how far away it can be.
                const box = around.getBoundingClientRect(), view = document.defaultView
                return box.width * box.height * 2 <= view?.innerWidth * view?.innerHeight
            }
            const [side, bar] = element.closest("canvas") ? [0, 0] : [20, Math.max(40, Math.min(100, r.height * 0.3))]
            return x >= r.left - side && x <= r.left + r.width + side && y >= r.top - bar && y <= r.top + r.height + bar
        }

        // The only video under the pointer in a player built from web components, each inside the next.
        function videoInside(element) {
            if (!element?.getBoundingClientRect) return null
            const box = element.getBoundingClientRect()
            const x = box.left + box.width / 2, y = box.top + box.height / 2
            for (const e of around(element, 5)) {
                const found = [...(shadowOf(e) ? videosIn(shadowOf(e)) : []), ...videosIn(e)].filter(v => {
                    const r = v.getBoundingClientRect()
                    return r.width * r.height * 2 >= box.width * box.height && r.left <= x && x <= r.right && r.top <= y && y <= r.bottom && !barOver(v, element)
                })
                if (found.length) return found.length === 1 ? found[0] : null
            }
            return null
        }

        // What the page says about a picture or a film: the words under it, whose it is, and who may use it. save.py
        // writes that into the file. Only what can't be about another one: this climbs out until there is one more.
        const WORDS = "figcaption, [itemprop=caption], [class*=caption i], [class*=bildetekst i]"
        const WHOSE = "[class*=credit i], [class*=photographer i], [class*=fotograf i], [itemprop=creditText], [itemprop=copyrightHolder]"
        const MADE_BY = "[class*=byline i], [class*=attribution i], [class~=author i]"
        // "Foto: Kari", "Photo by Kari", "Image source, NTB" and "Foto Kari", but not a button with "Bild vergrößern" on it.
        const LABEL = { test: text => /^\W*(?:(?:foto|photo|bild|image|illustra|grafi|credit)\p{L}*(?:\s+\p{L}+)?\s*(?:[:\/©,…]|\.{3}|\bby\b)|©|(?:getty|reuters|afp|epa|ap|ntb|scanpix|pa media|shutterstock)\b)/iu.test(text)
            || /^\W*(?:[Ff]oto|[Pp]hoto|[Cc]redit|FOTO|PHOTO|CREDIT)\p{L}*\s+(?!Gal)\p{Lu}/u.test(text) }
        const textOf = e => (e?.innerText ?? e?.textContent ?? "").replace(/\s+/g, " ").trim()
        // A link can't end in a full stop or a bracket, as save.py sees it.
        const encoded = text => encodeURIComponent(text).replace(/[!'()*.]/g, c => "%" + c.charCodeAt().toString(16))
        const LONG = 1800  // More than this around a picture is the whole article.
        const plain = value => typeof value === "string" ? value.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim() : ""
        // A file's name without the size in it, which is all that differs between two copies.
        const bareName = link => {
            try { link = new URL(link, address) } catch (e) { return "" }
            const name = link.pathname.split("/").filter(part => part.length > 7).pop() || ""
            return name.replace(/[_-](?:(?:[whrq]|fp[xy])[\d.]+|\d+x\d+)(?=[._-]|$)|^\d+px-|\.\w{3,4}$/gi, "")
        }
        const isCopy = (a, b) => Boolean(a && b) && (a === b || (bareName(a).length > 7 && bareName(a) === bareName(b)))
        let listed = null
        function saidAbout(element, link) {
            try { return aboutIt(element, link) } catch (e) { return "" }  // The picture is what counts.
        }
        function aboutIt(element, link) {
            const own = link.split("#")[0], found = {}
            const img = element?.closest?.("img, video") || element?.closest?.("picture")?.querySelector("img") || element
            const keep = (name, text, most) => { if (!found[name] && text && text.length <= most) found[name] = text }
            // What it tells search engines.
            listed ||= described(/ImageObject/)
            for (const { url, contentUrl, caption, creditText, creator, author, copyrightNotice, license } of listed) {
                if (![url, contentUrl].flat().some(one => typeof one === "string" && isCopy(one, own))) continue
                const name = who => [who].flat().map(one => plain(one?.name || one)).filter(one => one && !/^https?:/.test(one)).join(", ")
                keep("credit", plain(creditText), 200)
                keep("author", name(creator) || name(author), 120)
                keep("rights", plain(copyrightNotice) || plain(license), 300)
                keep("caption", plain(caption), 2000)
            }
            // Wikimedia's own page about a file has it in a table.
            if (img?.closest?.(".fullImageLink")) {
                const cell = name => document.querySelector('[id="fileinfotpl_' + name + '"] + td')
                const licence = ["short", "link"].map(name => textOf(document.querySelector(".licensetpl_" + name))).filter(Boolean).join(", ")
                keep("author", textOf(cell("aut")), 120)
                keep("caption", textOf(cell("desc")?.querySelector(".description") || cell("desc")).replace(/^\p{L}+: /u, ""), 2000)
                if (licence) found.rights = licence
            }
            // One that waits for the real picture, or a dot, isn't another picture.
            const isOther = e => e !== img && !e.contains(img) && !(e.tagName === "IMG" && (tooSmall(e, 100) || isSpacer(e) || /placeholder/i.test(e.src)
                || [e.currentSrc, e.src, candidates(e.getAttribute("srcset"))[0]?.url].some(src => isCopy(src, own))))
            let box = img
            for (let n = 0; box?.querySelectorAll && n < 8 && box !== document.body; n++, box = parentOf(box)) {
                if ([...box.querySelectorAll("img, video")].some(isOther)) break
                const all = n && box.textContent.length < 4 * LONG ? textOf(box) : ""  // How it shows takes long to find out.
                if (n && !all && box.textContent.length >= 4 * LONG || all.length > LONG) break
                const under = [...box.querySelectorAll(WORDS)], texts = under.map(textOf).filter(Boolean)
                const inWords = e => under.some(one => one.contains(e))
                const maker = [...box.querySelectorAll("[itemprop=author], [itemprop=creator]")].find(inWords)
                const by = [...box.querySelectorAll(MADE_BY)].filter(e => !(maker && e.contains(maker)) && (inWords(e) || LABEL.test(textOf(e))))
                const whose = [...box.querySelectorAll(WHOSE), ...by].map(textOf).filter(Boolean)
                keep("author", textOf(maker), 120)
                // Without a name for it in the page's code, a line that is nothing but that.
                keep("credit", whose[0] || (!texts.length && box.tagName === "FIGURE" && LABEL.test(all) ? all : ""), 200)
                keep("caption", texts.find(text => text !== found.credit), 2000)
                const free = box.querySelector("[itemprop=license], a[rel~=license]")
                keep("rights", free ? free.href || textOf(free) : "", 300)
                if (found.caption && (found.credit || found.author)) break
            }
            // Written for those who can't see it, so it says what is in it. Often it's only the name of the file.
            const alt = plain(img?.getAttribute?.("alt"))
            if (alt.split(" ").length > 2 && !/\.\w{3,4}$|\d{6}/.test(alt)) keep("caption", alt, 2000)
            return Object.entries(found).map(([name, text]) => "&grabbit-" + name + "=" + encoded(text)).join("")
        }

        // Every picture on the page, in the order it has them, as <file>#<as shown>#<what the page says about it>. Only
        // the first is always there. Icons, avatars and drawings stay out. So do pictures the page hasn't put in yet:
        // many pages do that on the way down.
        const LEAST = 100, MOST_PICTURES = 500
        function pictures(shelf = {}) {
            const { all = new Map(), shown = new Set(), files = new Set(), given = new WeakMap() } = shelf, links = new Set(), further = all.size > 0
            // The same file in another cut or size, by a name that is long enough to be its own.
            const fileOf = link => isFile(link, PICTURE_FILE) && bareName(link).length > 7 ? link.split("?")[0] : link
            let { length = 0 } = shelf
            const add = (link, picture, element, tile = element, size) => {
                if (!link.startsWith("https:") || isPage(link) || all.size >= MOST_PICTURES) return
                const bare = link.split("#")[0], own = (picture?.startsWith("https:") ? picture : link).split("#")[0]
                if (shown.has(own) || shown.has(bare)) return
                // It was given before the page had put in the large one. A list can also use an element again for the next picture.
                if (further && (files.has(fileOf(own)) || (element && isCopy(given.get(element), own)))) return
                let entry = bare + (picture && own !== bare ? "#" + own : "")
                if (length + entry.length > MOST / 2) return
                const about = element ? saidAbout(element, picture || link) : ""
                if (about && length + entry.length + about.length < MOST / 2) entry += (entry === bare ? "##" : "#") + about
                length += entry.length
                shown.add(own).add(bare)
                files.add(fileOf(own))
                links.add(entry)
                if (element) given.set(element, own)
                all.set(entry, { bare, own, size, element: tile && new WeakRef(tile), ...(task.shelf && smallest(tile, own)) })
            }
            // Where the browser has the picture from, if it shows it. Or else one that is large enough to look at, and no larger.
            const smallest = (element, own) => {
                const img = element?.tagName === "IMG" || !SEARCH ? element : element?.querySelector("img")
                // A background that shows. The address in the style is a whole one, and in quotes.
                if (img?.tagName !== "IMG") return { src: own, loaded: Boolean(img?.offsetWidth) && document.defaultView.getComputedStyle(img).backgroundImage.includes(`"${own}"`) }
                const copies = SETS.flatMap(name => candidates(img.getAttribute(name))).filter(c => c.width).sort((a, b) => a.width - b.width)
                const better = withPage(copies.find(c => c.width >= 320)?.url) || later(img, true)
                // A few dots that keep the place are no use to look at. The browser says they're as many as the page promised.
                const few = (copies.find(c => withPage(c.url).split("#")[0] === img.currentSrc)?.width ?? img.naturalWidth) < 200
                const loaded = img.naturalWidth > 16, waiting = !img.complete && /^https:/.test(img.currentSrc)  // Until someone comes there.
                if (img.currentSrc && (loaded || waiting) && !(few && better)) return { src: img.currentSrc, loaded }
                return { src: (better || (!img.complete && /^https:/.test(img.src) && img.src) || own).split("#")[0] }
            }
            // The picture a lazy page has yet to show, instead of the empty one in its place.
            const later = (img, small) => {
                if (img.naturalWidth >= 64) return ""
                const [url] = lazyOf(img)
                return url ? withPage(filled(img, url, small)) : ""
            }
            // A copy of a few dots, stretched or hidden, that keeps the place for the only other picture in the same box.
            const waits = img => {
                const box = img.getBoundingClientRect(), wide = img.naturalWidth
                if (!wide || Math.max(wide, img.naturalHeight) > LEAST || (box.width && box.width < wide * 2)) return false
                const others = around(img, 4).slice(1).map(e => [...e.querySelectorAll("img")].filter(other => other !== img)).find(found => found.length)
                const own = others?.length === 1 && others[0].getBoundingClientRect(), [x, y] = middle(box)
                return own && (others[0].naturalWidth || Infinity) > wide * 2 && own.width >= LEAST && bestImage(others[0]) && (!box.width
                    || own.left < x && x < own.left + own.width && own.top < y && y < own.top + own.height)
            }
            // One that has a larger one of its own to show later is another picture, like the one a shop shows under the pointer.
            const onlyCopy = img => waits(img) && !later(img) && bestImage(img).split("#")[0] === withPage(img.currentSrc || img.src).split("#")[0]
            // The name of the site, or a line between two things: no higher than a line or two of text. One that hasn't come yet
            // can be that low as well, for as long as it takes.
            const isLow = img => {
                const { width, height } = img.getBoundingClientRect(), side = Math.min(width, height)
                return side > 0 && side < 40 && img.naturalWidth > 0 && !later(img)
            }
            // It didn't come, and doesn't show. Pages count visits with those.
            const nothing = e => e.complete && e.currentSrc && !e.naturalWidth && !e.getBoundingClientRect().width && !later(e)
            const coversAll = ({ backgroundSize, width, height }) => /cover/.test(backgroundSize)
                && ![width, height].some(side => /px$/.test(side) && parseFloat(side) > 0 && parseFloat(side) < LEAST)
            const look = root => {
                for (const e of root.querySelectorAll("*")) {
                    const within = shadowOf(e)
                    if (within) look(within)
                    if (e.tagName === "IMG") {
                        if (onlyCopy(e) || nothing(e) || e.closest(ASK_BOXES)) continue
                        const anchor = mediaLink(e.closest("a[href]")?.href)
                        const full = anchor && isFile(anchor, PICTURE_FILE) ? anchor : ""
                        // A small one in a link to the file itself is a thumbnail, not an icon.
                        // Before it is put in, a lazy one can be a dot.
                        if (tooSmall(e, full ? 40 : LEAST) && !(later(e) && tooSmall(e, 3))) continue
                        if (!full && isLow(e)) continue
                        const picture = bestImage(e)
                        // The large set of links wins, unless all there is, is the empty one.
                        const best = !SETS.some(name => e.getAttribute(name)) && later(e) || picture
                        if (best && !standsFor(e, best)) add(full || best, best, e)
                    } else if (!/^(?:SCRIPT|STYLE|HEAD|META|LINK|SOURCE|VIDEO|AUDIO|IFRAME)$/i.test(e.tagName) && e.namespaceURI !== SVG) {
                        // Behind a line of text it is an icon, however long the line.
                        const box = e.getBoundingClientRect ? e.getBoundingClientRect() : {}
                        if (box.width && Math.min(box.width, box.height) < LEAST) continue
                        // One that is hidden has no box. The page's own style says so of a menu or a button, and of a slide it's in the element.
                        // Many pages have that in their own style as well. Then it covers all of the slide, however large that is.
                        if (!box.width && e.checkVisibility && !e.style?.backgroundImage && !coversAll(styleOf(e))) continue
                        const found = backgroundOf(e)
                        if (found && !e.closest(ASK_BOXES)) add(found, "", e)
                    }
                }
            }
            const media = link => isFile(link, SOUND_FILE, FILM_FILE) ? "other" : "image"
            // A picture search: the pictures, not the small copies of them.
            const sizes = new Map(), where = SEARCH === "google" ? googled(sizes) : new Map()
            if (where.size) for (const tile of document.querySelectorAll("[data-docid]")) add(original(where.get(tile.dataset.docid)), "", null, tile, sizes.get(tile.dataset.docid))
            if (SEARCH === "bing") for (const tile of document.querySelectorAll("[m]")) add(binged(tile), "", null, tile)
            const searched = shelf.searched || links.size > 0
            if (!searched) look(document)
            Object.assign(shelf, { all, shown, files, given, length, searched })
            return { title: document.title || "", links: [...links] }
        }
        if (task === true || task?.shelf) return pictures(task.shelf)

        const pageHost = location.hostname.toLowerCase().replace(PREFIX, "")
        const site = SITES.find(s => isOn(s, pageHost, location.pathname)) || SITES.find(homeOf)
        // Known sites first. If they find nothing, the picture or video under the pointer. Only
        // unknown sites may fall back to the page for a video: on known sites that page isn't a post.
        if (task?.moment) return moment(task)
        if (isAd(location.href)) return ""  // Inside the advertising player's own frame.
        // Inside the frame of a cookie box. The page around it says so as well, when it knows that the pointer is there.
        if (document.defaultView !== document.defaultView?.parent && asksIn(location.href)) return task?.live ? "" : page + from + "&grabbit-consent"
        const post = site && known(site)
        let found = post || anywhere(pointed, !site)
        // A document that is open on its own. The browser shows it with a reader of its own, and the page has nothing to point at.
        if (!found && !site && document.contentType === "application/pdf" && (found = withPage(page))) pointed ||= document.documentElement
        // And in a page it takes the pointer with it, so Chrome says that nothing there has it.
        if (!found && !site && !pointed && !task?.at && !task?.live) {
            const papers = [...document.querySelectorAll("iframe, embed, object")].map(e => [e, withPage(e.getAttribute("src") || e.getAttribute("data"))]).filter(([e, link]) => link && isFile(link, PAPER) && !tooSmall(e, 150) && isShowing(e))
            if (papers.length === 1) [[pointed, found]] = papers
        }
        // A link to a post, in a mail or a chat. The post's site has no use for the page it is on.
        if (!found && !site) found = leadsTo(pointed?.closest?.("a[href]")?.href, SITES, true)
        // A box that asks about cookies is in the way. A mark on the page's address says so, and Grabbit tells why.
        // The player of a site Grabbit knows is never one, but often has the name of the film as its title.
        const on = innermost(pointed), player = on?.tagName === "IFRAME" && !asksIn(on.src) && leadsTo(on.src, SITES)
        if (!post && !player && !(found && taken) && asksFirst(on, found)) {
            return task?.live || !page.startsWith("https:") ? "" : page + from + "&grabbit-consent"
        }
        // The browser doesn't tell the page when the pointer goes on into another site's player: the page
        // still thinks it is on what it passed last. So the extension looks inside there too.
        if (!post && found.includes(FROM) && !found.includes(IN_FRAME) && pointed.tagName !== "IFRAME"
            && [...pointed.querySelectorAll("iframe")].some(fromFrame)) found += IN_FRAME
        // A shot can be visible in the browser while the downloader cannot read its page.
        // Only use the actual upload under the pointer, never an avatar or a video poster.
        const pattern = site?.capture?.mediaPattern
        if (post && pattern && pointed) {
            const media = pointed.closest("img, video") || underneath(pointed)[0]
            const file = media?.tagName === "IMG" ? bestImage(media)
                : media?.tagName === "VIDEO" ? fromVideo(media, false) : ""
            if (file && new RegExp(pattern).test(file)) {
                found = file.split("#")[0] + "#grabbit-from=" + encodeURIComponent(post)
            }
        }
        // The same in a post: only the frame itself knows whether the pointer went into the video there.
        if (post && site.capture?.frame && pointed && pointed.tagName !== "IFRAME"
            && [...pointed.querySelectorAll("iframe")].some(e => new RegExp(site.capture.frame).test(e.src))) found += from + IN_FRAME
        // The browser can show a larger one than save.py gets to see. It is fetched if that turns out to be so.
        if (post && site.capture?.larger && pointed) {
            const media = [pointed.closest("img"), ...underneath(pointed)].find(e => e?.tagName === "IMG" && new RegExp(site.capture.larger).test(e.currentSrc))
            if (media) found += from + "&grabbit-image=" + encodeURIComponent(media.currentSrc)
        }
        // A web component can be without a size of its own, and then it's what is in it.
        const shown = !post && taken || (!post && pointed && !size(pointed) ? innermost(pointed) : pointed)
        let part = null
        try { part = task?.one && site?.several && post && found === post && pointed ? partAt() : null } catch (e) {}
        if (task?.live) return { link: found, on: shown, post: Boolean(post), kind: found && kindOf(found) }
        // Grabbit has drawn a ring around it already when it was let go there. The rest of the post stays out of it when only
        // this one is saved.
        // One that is to be taken as it shows gets it afterwards.
        const onScreen = found === CANVAS && handOver(found).includes(AS_SHOWN)
        if (!task?.at && !onScreen) part && site.alone ? flash(document, part, "data:,") : flash(document, shown, found)
        const own = found === CANVAS || (ONLY_HERE.test(found) && !found.includes(FROM)) ? handOver(found) : found
        // What the page says about it goes along, for save.py to write in the file.
        const told = /^https:/.test(own) && own.includes(FROM) && (isFile(own, PICTURE_FILE, FILM_FILE) || /&grabbit-(?:picture|length=)/.test(own))
        const about = told ? saidAbout(shown, own) : ""
        if (task?.one && site?.several && post && own === post) {
            let one = ""
            try { one = pointed ? oneOf(post, part) : "" } catch (e) {}  // Then it's the whole post.
            return one ? post + FROM + encodeURIComponent(post) + one : post
        }
        // Too large to hand over. save.py looks for it on the page, and says why when it isn't there.
        return (heavy && (!own || own.split("#")[0] === page) ? (own || page + from) + "&grabbit-heavy=" + Math.round(heavy / 1e6) : own) + about
    }

    // Waits for the files that a drawing needs, for a moment, and then finds it again. Never while the page stands still: one
    // that doesn't come would hold up all of it. now: there is no waiting for the answer, so it does without them.
    const read = new Map()
    function whenRead(find, now, end = Date.now() + 1500) {
        try { return find() } catch (e) {
            if (!e?.unread) throw e
            const have = (link, found) => e.read.set(link, found || "")
            if (now || Date.now() >= end) {
                for (const link of e.unread) have(link)
                return whenRead(find, now, end)
            }
            // One that is only there for a moment: right after the page has painted, a few times over. Nothing is painted in a window that is hidden.
            if (e.paint) return new Promise(done => {
                let left = 4
                const late = setTimeout(done, 300), look = () => {
                    const found = e.paint()
                    if (!found && --left) return e.view.requestAnimationFrame(look)
                    clearTimeout(late)
                    done(found)
                }
                e.view.requestAnimationFrame(look)
            }).then(found => { have(e.unread[0], found); return whenRead(find, now, end) })
            return Promise.all(e.unread.map(link => new Promise(done => {
                if (e.kind === "size") {
                    const picture = new e.view.Image()
                    setTimeout(done, end - Date.now())
                    picture.onload = () => done(have(link, [picture.naturalWidth, picture.naturalHeight]))
                    picture.onerror = () => done(have(link))
                    return void (picture.src = link)
                }
                const request = new e.view.XMLHttpRequest(), left = setTimeout(() => request.abort(), end - Date.now())
                request.onloadend = () => {
                    clearTimeout(left)
                    const file = request.status === 200 && request.response
                    if (!file || !e.kind) return done(have(link, file))
                    if (e.kind === "dots") return e.view.createImageBitmap(file).then(dots => done(have(link, dots)), () => done(have(link)))
                    const reader = new e.view.FileReader()
                    reader.onloadend = () => done(have(link, /^data:image\//.test(reader.result) ? reader.result : ""))
                    reader.readAsDataURL(file)
                }
                try {
                    request.open("GET", link)
                    request.responseType = e.kind ? "blob" : "text"
                    request.send()
                } catch (error) { done(have(link)) }
            }))).then(() => whenRead(find, now, end))
        }
    }

    // What is inside a web component. A page can close it to other scripts, but the browser opens it for extensions. Aside
    // and the page's own world don't have that. Firefox would open its own video player too, so only for the elements of a page.
    function shadowOf(e) {
        if (!e || e.shadowRoot) return e?.shadowRoot
        if (!e.localName?.includes("-")) return null
        try {
            return (typeof chrome === "object" && chrome.dom?.openOrClosedShadowRoot?.(e)) || e.openOrClosedShadowRoot || null
        } catch { return null }
    }

    // What the pointer is on. Pages without a doctype only match links with a bare :hover, so it needs company. The checkbox
    // of a label counts as well when the pointer is somewhere on the label, and can come after the picture there.
    function hoveredIn(root) {
        const all = [...root.querySelectorAll(":hover:not(x-none)")], last = all.pop()
        // A <dialog> can shut off the rest of the page. When it's in a web component, the page doesn't say that the pointer is on that.
        if (!last) return [...root.querySelectorAll("*")].find(e => shadowOf(e) && hoveredIn(shadowOf(e)))
        const other = last?.labels?.length ? all.filter(e => !e.contains(last)).pop() : null
        return other && [...last.labels].some(label => label.contains(other)) ? other : last
    }

    // Words can be in an element without a box of its own (display: contents). Then the one around it has the place.
    function withBox(e) {
        while (e?.parentElement && !e.matches("a[href]") && e.ownerDocument.defaultView?.getComputedStyle(e).display === "contents") e = e.parentElement
        return e
    }

    // The picture that an area of an image map is on.
    function mapped(document, area) {
        const name = area.closest("map")?.name
        return name && [...document.querySelectorAll("img[usemap]")].find(e => e.getAttribute("usemap") === "#" + name) || area
    }

    const parentOf = e => e.parentElement || e.getRootNode().host || null
    // The same, but what a page puts in a web component is inside the boxes of that, as it shows.
    const outOf = e => e.assignedSlot || parentOf(e)
    // Can be seen through, as browsers write colours.
    const CLEAR = /^transparent$|^rgba\(.*, 0(?:\.[0-4]\d*)?\)$|\/ 0(?:\.[0-4]\d*)?\)$/

    // A header stays where it is when the page is scrolled, and hides what goes under it. So does a box with a question.
    // That one, when on is a part of it. on is what lies on top of e.
    function barOver(e, on) {
        const own = new Set()
        for (let a = e; a; a = outOf(a)) own.add(a)
        // A gallery that is open over the page often has what dims the page in a box beside the picture.
        const view = e.ownerDocument.defaultView, whole = r => r.width * r.height > view.innerWidth * view.innerHeight * 0.8
        let solid = false
        for (let a = on; a && !own.has(a); a = outOf(a)) {
            const style = a.ownerDocument.defaultView.getComputedStyle(a), asks = a.matches("dialog[open], [aria-modal=true]")
            solid ||= !CLEAR.test(style.backgroundColor)
            if (solid ? asks || /^(?:fixed|sticky)$/.test(style.position) : (asks || a.matches("[role=dialog]")) && whole(a.getBoundingClientRect())) return a
        }
        return null
    }

    // Whether e is part of a box that asks about cookies. Most of them say so in a name. When nothing was found, the
    // words will do, with a button to answer. found: that is what would be taken, and then only the frame of such a
    // box counts, or a small sign in it. A page can have such a name on all of it, long after the question was answered.
    function asksFirst(e, found) {
        if (!e) return false
        if (e.tagName === "IFRAME" && (asksIn(e.src) || ASKS.test([e.id, e.name, e.title].join(" ")))) return true
        if (found) {
            const r = e.getBoundingClientRect()
            if (Math.max(r.width, r.height) > 200) return false
        }
        const page = e.ownerDocument, whole = a => !a || a === page.body || a === page.documentElement
        const named = a => !whole(a) && (found ? ASKER : ASKS).test([a.localName, a.id, a.getAttribute("class"), a.getAttribute("aria-label")].join(" "))
        let sure = false
        for (let a = e; !whole(a); a = parentOf(a)) {
            sure ||= named(a)
            const style = page.defaultView.getComputedStyle(a)
            if (!/^(?:fixed|sticky)$/.test(style.position) && !a.matches("dialog[open], [aria-modal=true]")) continue
            // What dims the page is often next to the box, in something with the name.
            if (sure || named(a.parentElement) || named(a.getRootNode().host)) return true
            return !found && asksItself(a)
        }
        return false
    }
    // The question about cookies, and a button to answer it. Links to the terms don't count: many pages have those in a menu
    // or an app that also stays where it is.
    function asksItself(box) {
        if (box.textContent.length > 5000 || !COOKIES.test(box.textContent)) return false
        const words = box.ownerDocument.createTreeWalker(box, 4)
        let said = ""
        while (words.nextNode()) if (!words.currentNode.parentElement.closest("a[href], script, style")) said += words.currentNode.data + " "
        return COOKIES.test(said) && [...box.querySelectorAll("button, [role=button], input[type=button], input[type=submit], a:not([href]), a[href^='#'], a[href^='javascript:']")]
            .some(b => ANSWER.test((b.value || b.textContent).trim().slice(0, 60)) && b.checkVisibility?.() !== false)
    }
    // Whether the page in a frame is such a box. What comes after the ? says nothing: players are told about consent too.
    function asksIn(href) {
        try {
            const { hostname, pathname } = new URL(href)
            return /(?:^|[./])(?:cmp|(?:cookie-?)?consent|privacy-?(?:mgmt|manager|center))(?=[./]|$)|\b(?:trustarc|cookiebot|privacy-mgmt)\./i.test(hostname + pathname)
        } catch (e) { return false }
    }
    const ASKER = /onetrust|optanon|cookiebot|usercentrics|didomi|sp_message|trustarc|truste-|iubenda|osano|klaro|cookieyes|qc-cmp|fast-?cmp|borlabs|cookie-?law|cookie-?information|coi-?(?:banner|overlay)|cmp-(?:app-container|components-modal)/i
    const ASKS = new RegExp(ASKER.source + "|consent|samtykke|(?:cookies?|gdpr)[-_ ]?(?:banner|notice|bar|box|popup|modal|dialog|message|wall|overlay|info|policy|settings|manager|control|disclaimer)(?![-_ ]?page)", "i")
    // They stay in the page, with logos in them, long after the question was answered.
    const ASK_BOXES = "#onetrust-consent-sdk, #CybotCookiebotDialog, #didomi-host, #qc-cmp2-container, #iubenda-cs-banner"
    const COOKIES = /cookie|informasjonskaps|samtykke|consent/i
    const ANSWER = /(?<!\p{L})(?:(?:accept(?:er|era|eren)?|agree|allow|reject|decline|refuse[rz]?|got it|godta|aksepter|avvis|afvis|tillat|godkänn|tillåt)(?!\p{L})|avslå|samtykk|akzept|ablehn|zustimm|aceptar|rechaz|accett|rifiut)|^ok(?!\p{L})/iu

    // The link is the file one of the videos here plays.
    function playsHere(document, link) {
        return Array.from(document.querySelectorAll("video")).some(e => link.startsWith((e.currentSrc || e.src || "-") + "#"))
    }

    // Whether link can be the still of a player that waits: it fills the page, or something here says that it plays.
    function maybeStill(document, pointed, link) {
        const view = document.defaultView, r = outlined(document, pointed, link)?.getBoundingClientRect()
        return !(r && r.width * r.height * 2 < view.innerWidth * view.innerHeight)
            || /video|audio|m3u8|(?<!dis)play|<(?:i?frame|object|embed)\b/i.test(document.documentElement.innerHTML)
    }

    // What belongs together with what was taken: the box around the pointer that mentions the post or file (its id,
    // or the file name), else the picture or video under the pointer, else null, when the page was taken.
    function outlined(document, pointed, link) {
        const view = document.defaultView, root = document.documentElement
        const width = view.innerWidth, height = view.innerHeight
        const rect = e => e && e.getBoundingClientRect ? e.getBoundingClientRect() : null
        const visible = r => r && r.width >= 24 && r.height >= 24 && r.bottom > 0 && r.right > 0
            && r.top < height && r.left < width

        let id = "", page = false
        try {
            const u = new URL(link.split("#")[0])
            id = u.searchParams.get("v") || u.pathname.split("/").filter(Boolean).pop() || ""
            page = u.href === view.location.href.split("#")[0]
        } catch (e) {}
        const mentions = e => id.length >= 3 && (
            Array.from(e.attributes || []).some(a => a.value.includes(id)) ||
            Array.from(e.querySelectorAll ? e.querySelectorAll("a[href]") : []).some(a => a.href.includes(id)))

        let target = null
        for (let e = pointed, depth = 0; e && e !== document.body && e !== root && depth < 12;
             e = e.parentElement, depth++) {
            const r = rect(e)
            if (r && r.width * r.height > width * height * 0.9) break  // As big as the page.
            if (visible(r) && mentions(e)) { target = e; break }
        }
        if (!target && !page && pointed && pointed.closest) {
            const media = pointed.closest("img, video, picture, audio, svg, canvas")
            target = visible(rect(media)) ? media : visible(rect(pointed)) ? pointed : null
        }
        return target
    }

    // Outlines what was grabbed for half a second, so it is clear what the shortcut took. A layer
    // fixed on top of the page: it never moves anything or takes a click, and is removed after.
    // The whole window when the page was taken.
    function flash(document, pointed, link) {
        try {
            const view = document.defaultView
            const root = document.documentElement
            if (!link || !view || !view.requestAnimationFrame || !root) return
            const width = view.innerWidth, height = view.innerHeight
            const inset = 3, r = outlined(document, pointed, link)?.getBoundingClientRect()
            let left = inset, top = inset, right = width - inset, bottom = height - inset
            if (r) {
                left = Math.max(r.left, inset); top = Math.max(r.top, inset)
                right = Math.min(r.right, width - inset); bottom = Math.min(r.bottom, height - inset)
            }

            for (const old of root.querySelectorAll(':scope > div[data-grabbit-flash][aria-hidden="true"]')) old.remove()
            const ring = document.createElement("div")
            ring.setAttribute("data-grabbit-flash", "")
            ring.setAttribute("aria-hidden", "true")
            const style = {
                all: "initial", display: "block", position: "fixed", visibility: "visible",
                left: left + "px", top: top + "px", width: Math.max(0, right - left) + "px",
                height: Math.max(0, bottom - top) + "px", margin: "0", padding: "0", "box-sizing": "border-box",
                border: "2px solid #0a84ff", "border-radius": "6px", background: "rgba(10, 132, 255, 0.08)",
                "box-shadow": "0 0 0 4px rgba(10, 132, 255, 0.22)", "pointer-events": "none",
                "z-index": "2147483647", opacity: "0", transition: "opacity 120ms ease-out",
            }
            for (const [name, value] of Object.entries(style)) ring.style.setProperty(name, value, "important")
            // The system accent colour where the browser knows it. Ignored where it doesn't.
            ring.style.setProperty("border-color", "AccentColor", "important")
            view.setTimeout(() => ring.remove(), 620)
            root.appendChild(ring)
            view.requestAnimationFrame(() => ring.style.setProperty("opacity", "1", "important"))
            view.setTimeout(() => {
                ring.style.setProperty("transition", "opacity 300ms ease-in", "important")
                ring.style.setProperty("opacity", "0", "important")
            }, 260)
        } catch (e) {}  // Showing it must never stop the grab.
    }
    // </core>

    // <follow>
    // The rabbit has been pulled out of the menu bar, and can be let go on something here. Tells what it is over each
    // time that changes: what kind of thing it is, and where. Grabbit draws on top of everything itself, so nothing
    // is changed in the page. Runs in every frame. One that is inside another page tells that page, which knows where
    // the frame is, and may have a better answer.
    // tell gets { id, at, screen, time, ratio, thing }: where the pointer is in the page and on the screen, when that
    // was if the browser says so, how many of the screen's dots there are to the page's, and
    // { key, kind, box, round, behind } or null.
    function follow(SITES, id, tell) {
        if (globalThis.grabbitLeave?.id === id) return
        globalThis.grabbitLeave?.()  // One rabbit at a time.
        const view = window, root = document.documentElement, mark = Math.random().toString(36).slice(2, 8)
        let at = null, where = null, element = null, inner = null, lookedAt = 0, thing = null, number = 0, saidAt = 0, said = "", leaving = 0
        let turns = 0, dropped = false, put = false, asked = 0, corner = null, density = 2, inFrame = null, silent = 0
        // The screen's dots to one of the page's, and how many points that is.
        const ratio = () => devicePixelRatio * (view.visualViewport?.scale || 1), scale = () => devicePixelRatio / density

        // The picture or video itself, out of the post or the card it is in: the one the pointer is on, or else the
        // largest. The card, when there is no large one. null for the whole page: a post that is open, with the pointer
        // on none of its pictures.
        function loot({ link, on, post }) {
            // Too small to get a ring is still what was meant, when it's the file itself.
            const target = outlined(document, on, link) || (!post && on?.closest?.("img, video, audio, svg, canvas"))
            if (/^(?:img|video|canvas|svg|audio|iframe|object|embed)$/i.test(target?.tagName)) return target
            const size = e => { const r = e.getBoundingClientRect(); return r.width * r.height }
            const largest = (box, least) => {
                const all = []
                const look = root => {
                    for (const e of root.querySelectorAll("*")) {
                        const within = shadowOf(e)
                        if (within) look(within)
                        if (!/^(?:VIDEO|IMG)$/.test(e.tagName)) continue
                        const r = e.getBoundingClientRect(), over = r.left <= at.x && at.x <= r.right && r.top <= at.y && at.y <= r.bottom && !barOver(e, element)
                        if (!target && !over && e.tagName === "IMG") continue
                        if (r.width < 60 || r.height < 60 || r.width * r.height < (target || !over ? least : 10000)) continue
                        if (r.right <= 0 || r.bottom <= 0 || r.left >= innerWidth || r.top >= innerHeight) continue
                        if (e.checkVisibility && !e.checkVisibility({ opacityProperty: true, visibilityProperty: true })) continue
                        all.push({ e, area: r.width * r.height, over })
                    }
                }
                look(box)
                return all.sort((a, b) => b.over - a.over || b.area - a.area)[0]?.e
            }
            if (!target) return largest(document, innerWidth * innerHeight * 0.05)
            // On the words, the picture can be next to them. It is the right one when it leads to the same.
            for (let box = target, n = 0; box && box !== document.body && box !== root && n < 5; box = parentOf(box), n++) {
                const one = largest(box, size(box) * 0.15)
                if (one && (!n || leads(one) === link)) return one
            }
            return target
        }
        function leads(e) {
            const r = e.getBoundingClientRect(), middle = { x: r.left + r.width / 2, y: r.top + r.height / 2 }
            try { return resolve(SITES, location, document, e, { at: middle, live: true }).link } catch (e) { return "" }
        }

        // In the words Grabbit uses for it. The element knows, when the link doesn't.
        function kindOf({ link, on, kind }, e) {
            if (kind) return kind
            if (e?.tagName === "AUDIO") return "sound"
            return /^(?:VIDEO|IFRAME)$/.test(e?.tagName) || on?.tagName === "IFRAME" || link.split("#")[0] === location.href.split("#")[0] ? "video" : "picture"
        }

        // The box without what is under such bars, at the top or at the bottom. There can be two of them in a row.
        function uncovered(e, [left, top, width, height]) {
            let from = top, to = top + height
            const bar = y => {
                const on = document.elementFromPoint(left + width / 2, y), r = on && barOver(e, on)?.getBoundingClientRect()
                return r && r.left <= left + 2 && r.right >= left + width - 2 ? r : null
            }
            for (let n = 0, r; n < 3 && (r = bar(from + 1)) && r.bottom > from; n++) from = r.bottom
            for (let n = 0, r; n < 3 && (r = bar(to - 1)) && r.top < to; n++) to = r.top
            return to - from < 8 ? [left, top, width, height] : [left, from, width, to - from]
        }

        // Where it shows: not what is outside the window, or cut off by a box around it.
        function boxOf(one) {
            let [left, top, right, bottom] = [0, 0, innerWidth, innerHeight]
            const cut = r => { left = Math.max(left, r.left); top = Math.max(top, r.top); right = Math.min(right, r.right); bottom = Math.min(bottom, r.bottom) }
            if (one.e) cut(one.e.getBoundingClientRect())
            const whole = [left, top, right - left, bottom - top]
            for (const e of one.around) cut(e.getBoundingClientRect())
            // Something placed outside the box it belongs to isn't cut off after all.
            const box = right - left < whole[2] / 4 || bottom - top < whole[3] / 4 ? whole : [left, top, right - left, bottom - top]
            if (!one.e) return box
            // What lies over it is only looked for when it has moved: on a large page the browser takes a while to tell.
            if (one.at !== box.join()) [one.at, one.free] = [box.join(), uncovered(one.e, box)]
            return one.free
        }

        function describe(found) {
            const e = loot(found), kind = kindOf(found, e), around = []
            let behind = "", round = 0
            const radius = (style, w, h) => parseFloat(style.borderTopLeftRadius) * (/%/.test(style.borderTopLeftRadius) ? Math.min(w, h) / 100 : 1) || 0
            for (let a = e && parentOf(e); a && a !== document.body && a !== root; a = parentOf(a)) {
                if (view.getComputedStyle(a).overflowX !== "visible") around.push(a)
            }
            const one = { e, kind, around, frame: found.link.includes("&grabbit-frame") }, box = one.box = boxOf(one)
            for (const a of e ? [e, ...around] : []) {
                const r = a.getBoundingClientRect()
                if (a === e || (Math.abs(r.width - box[2]) < 3 && Math.abs(r.height - box[3]) < 3)) round = Math.max(round, radius(view.getComputedStyle(a), r.width, r.height))
            }
            // The page's own colour there, for the empty place that is left.
            for (let a = e && parentOf(e) || document.body; a && !behind; a = parentOf(a)) {
                const colour = view.getComputedStyle(a).backgroundColor
                if (!CLEAR.test(colour)) behind = colour
            }
            const same = thing && thing.e === e && thing.kind === kind
            return Object.assign(one, { key: same ? thing.key : mark + ++number, round: Math.min(round, box[2] / 2, box[3] / 2), behind })
        }

        // last: it was let go here. Then it's what the shortcut takes, whether it was lit or not.
        function look(on, last) {
            const now = performance.now(), before = inner
            inner = shadowOf(on) ? deepest(at.x, at.y) : on
            if (on === element && inner === before && now - lookedAt < 400 && (thing || !last)) {
                if (thing) thing.box = boxOf(thing)
                return
            }
            element = on
            lookedAt = now
            let found = null
            try { found = on && resolve(SITES, location, document, on, { at, live: true }) } catch (e) {}
            try { thing = found?.link ? describe(found) : null } catch (e) { thing = null }
            // Found under what the pointer is on.
            if (!last && thing?.e && found.on !== on && barOver(thing.e, on)) thing = null
        }

        // from: what the page in a frame here has found. turns counts how often something was scrolled, so a picture
        // of the page from before that isn't used.
        function say(free, from) {
            const one = from?.thing && (!thing || thing.frame) ? from.thing : thing
            const own = one?.box.slice(2).some(n => n <= 0) ? null : one  // It has been scrolled out of the window.
            const what = { grabbit: id, at: [at.x, at.y], ...where, turns: turns + (from?.turns || 0), dropped, free,
                thing: own && { key: own.key, kind: own.kind, box: own.box.map(n => Math.round(n * 10) / 10), round: own.round, behind: own.behind } }
            const state = JSON.stringify([what.thing, what.turns, dropped, free]), now = performance.now()
            // Something new at once, and otherwise now and then, for where the page is on the screen.
            if (state === said && now - saidAt < 60) return
            said = state
            saidAt = now
            send(what)
        }
        const send = what => view === view.parent ? tell(what) : view.parent.postMessage(what, "*")
        // A frame that came, or was loaded again, after the rabbit was out has none of this, and not every browser says that
        // the pointer went in there. So when nothing is heard any more, it's put in the new ones too. More than once, since
        // a frame may still be loading.
        const again = () => send({ grabbit: id, again: true })
        function listen(wait = 150) {
            clearTimeout(silent)
            if (!put && !dropped && wait < 5000) silent = setTimeout(() => { if (view.length) again(); listen(wait * 3) }, wait)
        }

        // The link for what it was let go on, and where that is now. Grabbit asks a moment later, and by then the page can
        // have moved on, and have something else in that place. Only found once, and not before the page has told: the
        // rabbit is to be off with it at once. Outside the page, on the toolbar, someone has changed their mind.
        function keep() {
            const on = element, { x, y } = at, inside = deepest(x, y) || on, from = inside?.getBoundingClientRect()
            let kept = null
            const got = globalThis.grabbitGot = () => {
                if (kept) return kept
                let link = ""
                try { link = on ? resolve(SITES, location, document, on, { at: { x, y }, one: true }) : "" } catch (e) { if (e?.unread) throw e }
                return kept = { link, own: playsHere(document, link) }
            }
            // On the page itself, and not on a frame in it.
            got.here = ![on, inside].some(e => /^(?:i?frame|object|embed)$/i.test(e?.tagName))
            // null when it's gone, or out of the window.
            got.place = () => {
                const now = inside?.isConnected ? inside.getBoundingClientRect() : null
                const to = now && { x: x + now.left - from.left, y: y + now.top - from.top }
                return to && to.x >= 0 && to.y >= 0 && to.x < innerWidth && to.y < innerHeight ? to : null
            }
            setTimeout(() => whenRead(got))
        }
        function deepest(x, y) {
            let on = document.elementFromPoint(x, y)
            for (let e = on; e && (e = shadowOf(e)?.elementFromPoint(x, y)) && e !== on;) on = e
            return on
        }

        // Out of the page, or on its way into a frame in it, which then tells.
        function leave() {
            if (put || dropped) return
            clearTimeout(leaving)
            delete globalThis.grabbitAt
            leaving = setTimeout(() => {
                element = thing = null
                said = ""
                send({ grabbit: id, out: true })
            }, 90)
        }

        function move(e, free = false) {
            if (put && !free) return
            clearTimeout(leaving)
            inFrame = null
            at = globalThis.grabbitAt = { x: e.clientX, y: e.clientY }
            if (!free) spot(e)
            // In Firefox everything in a drag has the time it began, so there Grabbit has to do without.
            const time = view.mozInnerScreenX === undefined ? Date.now() - Math.max(0, performance.now() - e.timeStamp) : undefined
            where = { screen: [e.screenX, e.screenY], time, ratio: ratio() }
            look(document.elementFromPoint(at.x, at.y) || e.target, free || dropped)
            say(free)
            listen()
            if (free || dropped) keep()
        }

        // Before the page hears about it. One that takes files must not think that this is one.
        const heard = {
            dragenter: e => { e.stopImmediatePropagation(); move(e) },
            dragover: e => {
                e.stopImmediatePropagation()
                move(e)
                if (thing) { e.preventDefault(); e.dataTransfer.dropEffect = "move" }
            },
            dragleave: e => { e.stopImmediatePropagation(); if (!e.relatedTarget) leave() },
            drop: e => { e.stopImmediatePropagation(); e.preventDefault(); dropped = true; move(e) },
            // It was let go before this was here to hear about it, and the pointer moves on. That says where the page is.
            pointermove: e => spot(e),
            scroll: () => { turns++; if (at && thing) { thing.box = boxOf(thing); say(false) } },
            message: e => {
                if (e.data?.grabbit !== id || !e.source || e.source === view) return
                e.stopImmediatePropagation()
                const what = JSON.parse(JSON.stringify(e.data))  // Firefox lets nobody change what another page has sent.
                // From the page this frame is in: the place, when only that knew it. It can ask more than once.
                if (what.place) return e.source === view.parent && !put && settle(...what.place, what.screen)
                if (what.again) return again()
                // What it says comes a little late, and by then the pointer can be on something else here.
                if (what.out) return inFrame === e.source && leave()
                if (what.time < where?.time || (dropped && !what.dropped)) return
                const frame = frameOf(document, e.source)
                if (!frame || (put && !what.free)) return
                inFrame = e.source
                clearTimeout(leaving)
                clearTimeout(asked)
                // From its places to the ones here.
                const [left, top, size] = insideOf(frame)
                at = globalThis.grabbitAt = { x: left + what.at[0] * size, y: top + what.at[1] * size }
                where = { screen: what.screen, time: what.time, ratio: ratio() }
                look(frame)
                if (what.thing) {
                    const [x, y, w, h] = what.thing.box, l = Math.max(0, left + x * size), t = Math.max(0, top + y * size)
                    what.thing.box = uncovered(frame, [l, t, Math.min(innerWidth, left + (x + w) * size) - l, Math.min(innerHeight, top + (y + h) * size) - t])
                    what.thing.round *= size
                }
                dropped ||= what.dropped
                say(what.free, what)
                listen()
                if (what.free || dropped) keep()
            },
        }
        function frameOf(root, source) {
            for (const e of root.querySelectorAll("iframe, frame, object, embed")) if (e.contentWindow === source) return e
            for (const e of root.querySelectorAll("*")) {
                const found = shadowOf(e) && frameOf(shadowOf(e), source)
                if (found) return found
            }
            return null
        }

        // Where the page in a frame begins, and how much larger it shows here.
        function insideOf(frame) {
            const r = frame.getBoundingClientRect(), style = view.getComputedStyle(frame), size = r.width / frame.offsetWidth || 1
            return [r.left + (frame.clientLeft + parseFloat(style.paddingLeft)) * size, r.top + (frame.clientTop + parseFloat(style.paddingTop)) * size, size]
        }

        // Where the page begins on the screen, as the pointer knows it.
        function spot(e) { corner = [e.screenX, e.screenY, e.clientX, e.clientY] }

        // Let go before this was here, or before the browser had heard that there was something to take. Then Grabbit knows
        // the place on the screen, and where the window is. The page fills it below the toolbar, next to a panel if there is one.
        // The pointer knows better, if it moved. It also knows on which side the panel is, so that waits a moment for it, and
        // then for what the browser says the pointer is on. If nothing says so, the panel is on the left.
        globalThis.grabbitPlace = ([x, y], [left, top, width, height], dots, tries = 0) => {
            if (dropped) return
            density = dots
            const side = width - innerWidth * scale(), panel = side > 30, edge = panel ? 0 : side / 2
            if (panel && !corner && view.mozInnerScreenX === undefined) {
                put = true  // What comes late from the drag doesn't count.
                const on = from => (e => e?.matches(":hover") && !e.querySelector(":hover") || false)(deepest((x - from) / scale(), innerHeight - (top + height - y) / scale()))
                const [first, second] = [on(left), on(left + side)]
                if (first !== second) corner = [first ? left : left + side, top + height - innerHeight * scale(), 0, 0]
                else if (tries < 6) { asked = setTimeout(globalThis.grabbitPlace, 50, [x, y], [left, top, width, height], dots, tries + 1); return }
            }
            let page = view.mozInnerScreenX !== undefined ? [view.mozInnerScreenX * scale(), view.mozInnerScreenY * scale()]
                : [left + (panel ? side : edge), top + height - innerHeight * scale() - edge]
            // Some browsers make up where the window is. But with their tools open below the page, it does begin higher up.
            const [across, down] = corner ? [corner[0] - corner[2] * scale(), corner[1] - corner[3] * scale()] : []
            if (across > left - 4 && across < left + side + 4 && (Math.abs(down - page[1]) < 60 || (down > top + 30 && down < page[1]))) page = [across, down]
            settle((x - page[0]) / scale(), (y - page[1]) / scale(), [x, y])
        }
        function settle(x, y, screen) {
            put = true
            said = ""
            clearTimeout(leaving)
            clearTimeout(silent)
            const here = () => move({ clientX: x, clientY: y, screenX: screen[0], screenY: screen[1], timeStamp: performance.now() }, true)
            const on = deepest(x, y)
            if (!on?.contentWindow || !/^I?FRAME$/.test(on.tagName)) return here()
            // The page in the frame knows better, if it answers. One that is silent may be new, and gets a little longer.
            const [left, top, size] = insideOf(on), place = [(x - left) / size, (y - top) / size]
            const ask = n => {
                if (n === 6) return here()
                asked = setTimeout(ask, 60, n + 1)
                on.contentWindow?.postMessage({ grabbit: id, place, screen }, "*")
                if (n === 1 || n === 3) again()
            }
            ask(0)
        }
        globalThis.grabbitLeave = left => {
            if (left && left !== id) return  // Another one is out already.
            for (const timer of [leaving, asked, silent, end]) clearTimeout(timer)
            for (const [name, act] of Object.entries(heard)) view.removeEventListener(name, act, true)
            for (const name of ["grabbitAt", "grabbitGot", "grabbitPlace", "grabbitLeave"]) delete globalThis[name]
        }
        globalThis.grabbitLeave.id = id
        const end = setTimeout(globalThis.grabbitLeave, 90000)
        for (const [name, act] of Object.entries(heard)) view.addEventListener(name, act, true)
        if (view === view.parent) tell({ grabbit: id, here: true, ratio: devicePixelRatio })
    }
    // </follow>

    // <shelf>
    // Save All Pictures: the window to pick from is open, and this stays in the page until it's closed. The answer
    // is {title, links, sizes, more}: what resolve() gives, the width and height of each (0, 0 when that isn't sure), and
    // whether there is more further down. After that Grabbit asks for small copies, and for the rest of the page. tell gets
    // {small: [[link, the copy as data:, or "" for one that can't be shown]]}, {fetch: {link, src, loaded}} for one that the
    // page can't read itself (see file()), {links, sizes} for new ones on the way down, and {end, more} when that is over, with
    // hidden when the page doesn't show, and left when it has made itself into another one.
    // Nothing is clicked on, and nothing is changed in the page. Only its place is, for as long as the rabbit goes down.
    async function shelf(SITES, id, tell) {
        if (id && globalThis.grabbitShelf?.id === id) return grabbitShelf.page  // Asked twice, because the page was slow.
        globalThis.grabbitShelf?.leave()
        const AT_ONCE = 6, MOST = 500, LONGEST = 90000, STILL = 4
        const known = {}, wait = ms => new Promise(done => setTimeout(done, ms))

        // How large the file behind each link is. Only when the browser has that very file: a page can promise a copy that is
        // 3840 wide, and have none that is wider than 1080. In a srcset the browser counts in other dots than the file has.
        const measured = src => new Promise((done, failed) => {
            const copy = new Image()
            copy.onload = () => done([copy.naturalWidth, copy.naturalHeight])
            copy.onerror = failed
            copy.src = src
        })
        // An address that says it's a smaller copy. save.py often finds the large one behind it (see larger() there), so how
        // large the copy is says nothing about what will be saved.
        const COPY = /\/\/[^/]*\b(?:staticflickr|googleusercontent|ggpht|media-amazon|gr-assets|ebayimg|scdn|sndcdn|twimg|ytimg|artstation|dribbble|pixabay|futurecdn|bbci|guim|nyt|tate|metmuseum|clevelandart|wikiart|bstatic|sanity|midjourney)\.|\/dynamic\/|[?&,_\/](?:w|h|s|c|q|width|height|wid|size|resize|fit|quality|imwidth)[-_=:]?\d{2,4}(?=\W|_|$)|[?&](?:resize|crop|fit)=|[-_\/=]\d{2,4}x(?:\d{2,4})?(?=\W|_)|thumb|[-_\/](?:x?small|medium)[-_.\/]/i
        const sizeOf = async ({ bare, own: shown, element, size }) => {
            const img = element?.deref(), link = /\/wiki\/[^/]+:/.test(bare) ? shown : bare  // Not the page about a file.
            if (size) return size
            if (img?.tagName !== "IMG" || /\.svg(?:$|\?)/i.test(link)) return null
            // Wikimedia makes them in the width that is in the name, and says what shape the original has.
            const { fileWidth, fileHeight } = img.dataset, wide = /\.wikimedia\.org\/.+\/(\d+)px-[^/]+$/.exec(link.split("?")[0])?.[1]
            if (wide && fileWidth && fileHeight) return [+wide, Math.round(wide * fileHeight / fileWidth)]
            if (!(img.naturalWidth > 16) || img.currentSrc.split("#")[0] !== link || COPY.test(link)) return null
            return img.srcset || img.closest("picture") ? measured(img.currentSrc) : [img.naturalWidth, img.naturalHeight]
        }
        const look = async () => {
            const { title, links } = resolve(SITES, location, document, null, { shelf: known })
            const late = wait(250), sizes = await Promise.all(links.map(link => Promise.race([sizeOf(known.all.get(link)).catch(() => null), late])))
            // One of a few dots keeps the place for the real one.
            return { title, links, sizes: sizes.map(size => size && Math.max(...size) >= 100 ? size : [0, 0]) }
        }

        // Small copies. Those that were asked for last are first: they are the ones that show now.
        let asked = [], ready = [], working = 0, timer = 0
        const hand = (link, copy) => {
            ready.push([link, copy])
            timer ||= setTimeout(() => { timer = 0; tell({ small: ready.splice(0) }) }, 30)
        }
        // The window shows them larger when they are few, and gives a wide one two places. The same as in Sources/PageSource.swift.
        const longest = (width, height) => known.all.size <= 2 ? 1280 : known.all.size <= 6 || width > height * 2 ? 800 : 320
        const paint = async (picture, width, height, drawing) => {
            const less = Math.min(drawing ? Infinity : 1, longest(width, height) / Math.max(width, height)), size = n => Math.max(1, Math.round(n * less))
            const canvas = new OffscreenCanvas(size(width), size(height)), paper = canvas.getContext("2d", { willReadFrequently: true })
            paper.imageSmoothingQuality = "high"
            paper.drawImage(picture, 0, 0, canvas.width, canvas.height)
            const dots = paper.getImageData(0, 0, canvas.width, canvas.height), clean = new OffscreenCanvas(canvas.width, canvas.height)
            // One you can see through stays that way.
            const clear = new Uint32Array(dots.data.buffer).some(dot => dot >>> 24 < 255)
            // Firefox lets an extension read any picture, but only makes files of what was put there by hand.
            clean.getContext("2d").putImageData(dots, 0, 0)
            const file = await clean.convertToBlob({ type: clear ? "image/webp" : "image/jpeg", quality: 0.8 })
            return new Promise(done => {
                const reader = new FileReader()
                reader.onloadend = () => done(reader.result || "")
                reader.readAsDataURL(file)
            })
        }
        const fromFile = async file => {
            const picture = await createImageBitmap(file).catch(() => null)
            if (picture) return paint(picture, picture.width, picture.height).finally(() => picture.close())
            // A drawing only opens as an element. It may say nothing but its shape, and then it has no size of its own.
            const drawing = new DOMParser().parseFromString(await file.text(), "image/svg+xml").documentElement
            if (drawing.localName !== "svg") return ""
            const [width, height] = (drawing.getAttribute("viewBox") || "").trim().split(/[\s,]+/).slice(2).map(Number)
            if (width && height) { drawing.setAttribute("width", width); drawing.setAttribute("height", height) }
            const img = new Image()
            img.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(new XMLSerializer().serializeToString(drawing))
            await img.decode()
            return paint(img, img.naturalWidth, img.naturalHeight, true)
        }
        const lanes = [Promise.resolve(), Promise.resolve()]
        let large = 0
        const copyOf = async (link, { element, src, loaded }) => {
            const img = element?.deref()?.closest("img") || element?.deref()?.querySelector?.("img")
            loaded ||= img?.naturalWidth > 16 && img.currentSrc === src  // Someone has been there since.
            const own = /^https?:/.test(src) && new URL(src).origin === location.origin, firefox = typeof cloneInto === "function"
            // The file opens beside the page. Painted from the page, a large photo holds everything there up while it opens.
            // Two at a time: open, one can take 200 MB. A site's own service worker would have answered with whatever it likes.
            if (loaded && own && !firefox && performance.getEntriesByName(src)[0]?.encodedBodySize > 1e6) {
                const lane = large++ % 2
                const copy = await (lanes[lane] = lanes[lane].then(async () => {
                    if (navigator.serviceWorker?.controller) return ""  // Throws on a page that may not have one.
                    const answer = await fetch(src, { cache: "only-if-cached", mode: "same-origin", signal: AbortSignal.timeout(8000) })
                    return answer.ok && await fromFile(await answer.blob())
                }).catch(() => ""))  // Then from the page.
                if (copy) return copy
            }
            // The page's own, one that is written into it, or any in Firefox, which is where cloneInto is.
            if (loaded && img?.currentSrc === src && (firefox || own || img.crossOrigin !== null || /^(?:data|blob):/.test(src))) {
                try { return await paint(img, img.naturalWidth, img.naturalHeight, /\.svg(?:$|[?#])/i.test(src)) } catch (e) { /* It came from another site after all. */ }
            }
            // The browser kept it when the page showed it. Most sites let the page read it from there, and don't hear of it.
            if (loaded) try {
                const answer = await fetch(src, { cache: "force-cache", signal: AbortSignal.timeout(8000) })
                if (answer.ok) return await fromFile(await answer.blob())
            } catch (e) { /* This one doesn't. */ }
            tell({ fetch: { link, src, loaded } })
            return null
        }
        const work = async () => {
            working++
            for (let link; (link = asked.shift());) {
                const copy = await copyOf(link, known.all.get(link)).catch(() => "")
                if (copy !== null) hand(link, copy)
            }
            working--
        }
        const small = links => {
            asked = [...links.filter(link => known.all.has(link)), ...asked]
            for (const link of links) if (!known.all.has(link)) hand(link, "")
            while (working < AT_ONCE && asked.length) work()
        }
        const file = async (link, type, text) => hand(link, text && await fromFile(new Blob([Uint8Array.from(atob(text), c => c.charCodeAt())], { type })).catch(() => "") || "")

        // What moves when someone goes down the page: the page itself, or the part of it with the most below.
        const lane = () => {
            const root = document.scrollingElement || document.documentElement, view = innerWidth * innerHeight
            const below = e => e.scrollHeight - e.clientHeight - e.scrollTop, moves = e => /auto|scroll|overlay/.test(getComputedStyle(e).overflowY)
            const locked = [document.documentElement, document.body].some(e => e && /hidden|clip/.test(getComputedStyle(e).overflowY)) && !moves(root)
            const all = root && !locked && below(root) > 10 ? [root] : []
            const go = from => {
                for (const e of from.querySelectorAll("*")) {
                    const within = shadowOf(e)
                    if (within) go(within)
                    if (e !== root && e.scrollHeight > e.clientHeight + 10 && e.clientWidth * e.clientHeight > view / 4 && below(e) > 10 && moves(e)) all.push(e)
                }
            }
            go(document)
            return all.sort((a, b) => below(b) * b.clientWidth - below(a) * a.clientWidth)[0]
        }
        const more = () => known.all.size < MOST && Boolean(lane())

        // A page can make itself into another one. Many also write how far down someone is in their own address, but then it's
        // the same place in the history. That has room for 50, so counting them isn't enough.
        const now = () => [globalThis.navigation?.currentEntry?.key ?? history.length, location.pathname + location.search]
        const first = now(), moved = () => now().every((part, n) => part !== first[n])

        // Down the page, a little less than what shows at a time, and no faster than the pictures come. Then back to where it was.
        let going = null
        const browse = async () => {
            if (going) return
            const trip = going = {}, way = lane(), began = Date.now()
            const place = way?.scrollTop, mark = way && document.elementFromPoint(innerWidth / 2, innerHeight / 3), top = mark?.getBoundingClientRect().top
            const goes = () => !trip.over && !trip.taken && !document.hidden && !moved() && known.all.size < MOST && Date.now() - began < LONGEST
            const move = (top, behavior = "instant") => way.scrollTo({ top, behavior })
            // Someone who goes down the page themselves is there because they want to be.
            const taken = e => { if (e.isTrusted && (e.type !== "keydown" || /^(?: |Arrow|Page|Home|End)/.test(e.key))) trip.taken = true }
            const hands = ["wheel", "touchmove", "keydown", "pagehide"], heard = { capture: true, passive: true }
            for (const name of hands) addEventListener(name, taken, heard)
            const waits = () => [...document.images].some(e => {
                if (e.complete) return false
                const box = e.getBoundingClientRect()
                return box.width > 60 && box.bottom > 0 && box.top < innerHeight
            })
            let still = 0
            if (way && goes() && known.reached > place) move(known.reached)
            while (way && goes() && still < STILL) {
                const from = way.scrollTop, height = way.scrollHeight
                move(from + way.clientHeight * 0.8, matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth")
                for (let last = -1, n = 0; goes() && n < 12 && last !== way.scrollTop; n++) { last = way.scrollTop; await wait(100) }
                for (let n = 0; goes() && n < 10 && (n < 2 || waits()); n++) await wait(100)
                if (moved()) break
                const { links, sizes } = await look()
                tell({ links, sizes })
                // At the bottom. A page that has more often gets it when someone comes there, and that takes a while.
                still = way.scrollTop > from + 1 || way.scrollHeight > height + 1 || links.length ? 0 : still + 1
                if (still) await wait(400)
            }
            for (const name of hands) removeEventListener(name, taken, heard)
            if (!moved()) known.reached = way?.scrollTop
            const back = async () => {
                move(place)
                await wait(50)
                // Again, since the last step can be on its way still. Whoever was at the top wants to see what came there.
                move(place && mark?.isConnected ? way.scrollTop + mark.getBoundingClientRect().top - top : place)
            }
            if (way && !trip.taken && !moved()) {
                await back()
                // Chrome keeps the step it was on when the page was hidden, and takes it when the page shows again.
                if (document.hidden) document.addEventListener("visibilitychange", () => setTimeout(() => { if (!going && !moved()) back() }, 50), { once: true })
            }
            going = null
            const end = { end: true, more: !moved() && still < STILL && more(), ...(moved() ? { left: true } : document.hidden && { hidden: true }) }
            tell(end)
            return end
        }
        const stop = () => { if (going) going.over = true }
        const leave = () => { stop(); asked = []; tell = () => {}; if (globalThis.grabbitShelf === mine) delete globalThis.grabbitShelf }
        const page = look().then(found => ({ ...found, more: more() }))
        const mine = globalThis.grabbitShelf = { id, page, small, file, browse, stop, leave }
        return page
    }
    // </shelf>

    if (/*WHOLE PAGE*/false || again) {
        // What it tells waits here until Grabbit asks.
        let told = [], wake = () => {}
        const page = shelf(SITES, "", what => { told.push(what); wake() })
        grabbitShelf.heard = async most => {
            if (!told.length) await new Promise(done => { wake = done; setTimeout(done, most) })
            return told.splice(0)
        }
        return page.then(page => "PAGE:" + JSON.stringify({ page: location.href, ...page }))
    }
    if (pull) {
        // Grabbit asks what is new since the last time, and gets the answer when there is something.
        let news = { number: 0 }, wake = () => {}
        if (globalThis.grabbitLeave?.id === pull) return
        if (window === window.parent) globalThis.grabbitHeard = (last, most) => new Promise(done => {
            wake = () => { if (news.number > last) done(news) }
            setTimeout(done, most, null)
            wake()
        })
        // again is only a wish, and what it was over still counts.
        return follow(SITES, pull, what => {
            news = { ...(what.again ? news : what), again: (news.again || 0) + (what.again ? 1 : 0), number: news.number + 1 }
            wake()
        })
    }
    // <pick>
    // Runs in the page, and with what that found (outside) in each of its frames. at is the place where the rabbit
    // was let go, or true for the one that follow() remembers. That has kept what was there, too.
    return whenRead(() => {
        const place = at === true ? globalThis.grabbitAt : at, got = at === true && globalThis.grabbitGot?.()
        const hovered = at ? place && document.elementFromPoint(place.x, place.y) : hoveredIn(document)
        if (typeof outside !== "string") return got ? got.link : resolve(SITES, location, document, hovered, outside || { ...(place && { at: place }), one: true })
        // In a frame: also how deep it is, and whether the pointer is in it. An advertisement in a frame of
        // its own can be in the way, so then it is about the video that fills the frame.
        let depth = 0
        for (let w = window; w !== w.parent; w = w.parent) depth++
        const page = location.href.split("#")[0]
        const filling = outside.startsWith(page + "#") && Array.from(document.querySelectorAll("video")).find(e => {
            const r = e.getBoundingClientRect()
            return r.width * r.height * 2 > innerWidth * innerHeight
        })
        const on = hovered || filling
        const link = !depth ? "" : got ? got.link : on ? resolve(SITES, location, document, on, { ...(place && { at: place }), one: true }) : ""
        // A player that hasn't started shows a picture. Then its own page is the better answer, and the picture goes along for
        // when there is no video there. A frame with nothing but a picture file in it is no player.
        const own = got ? got.own : playsHere(document, link), asks = /&grabbit-consent$/.test(link)
        const picture = !link.startsWith("data:image/png,#") && /^(?:data:image\/|https:[^?#]*\.(?:jpe?g|png|webp|gif|avif|heic|heif|tiff?|bmp|ico|jxl|svg|psd|psb|jp2|tga|exr|dng|eps|ai|pdf)(?:\?[^#]*)?#)|&grabbit-picture/i.test(link)
        const still = outside && !own && (picture ? link.split("#")[0] !== page && maybeStill(document, on, link) : link.startsWith(page + "#") && !/&grabbit-(?:length=|locked)/.test(link))
        const shown = !still ? "" : picture ? link.split("#")[0] : decodeURIComponent(/&grabbit-image=([^&]*)/.exec(link)?.[1] || "")
        return { depth, over: Boolean(hovered), link: still || asks ? "" : link, still: shown.startsWith("https:") ? shown : "",
            ...(asks && { asks }), ...(got && { got: true }) }
    }, now)
    // </pick>
}

// <inside>
// The frame that the pointer is in comes first: the innermost one, and before that one where the rabbit was let go. One
// that it only passed may think it's still there, since Firefox doesn't tell it.
function grabbitNearest(a, b) { return Boolean(b.got) - Boolean(a.got) || b.depth - a.depth }
// The answer from that frame. A post there, like a Vimeo video, may only play on the page it was made for, so that goes along.
function grabbitInside(answers, page) {
    const found = answers.filter(r => r && r.depth && r.link)
    const over = found.filter(r => r.over).sort(grabbitNearest)[0]
    // The box about cookies is another site's, and the page itself may not have heard that the pointer went in there.
    if (!over && page.startsWith("https:") && answers.some(r => r?.over && r.asks)) {
        return page.split("#")[0] + "#grabbit-from=" + encodeURIComponent(page.split("#")[0]) + "&grabbit-consent"
    }
    const link = (over || found.find(r => !r.over))?.link || ""
    return !link || link.startsWith("data:") || link.includes("#grabbit-from=") ? link
        : link + "#grabbit-from=" + encodeURIComponent(page.split("#")[0])
}
// None of them had a better answer than the frame's own address. This is what it showed there.
function grabbitStill(answers, link) {
    const still = answers.filter(r => r?.over && r.still).sort(grabbitNearest)[0]?.still
    return still && !link.includes("&grabbit-image=") ? link + "&grabbit-image=" + encodeURIComponent(still) : link
}
// Save Video Frame: which of the frames has the video that was meant. Each has told about its own.
function grabbitShowing(frames) {
    const found = frames.map((video, at) => ({ ...video, at })).filter(video => video.size)
    return found.sort((a, b) => b.over - a.over || (a.over && b.depth - a.depth) || b.size - a.size)[0]?.at ?? -1
}
// Save All Pictures: whether the browser may fetch a small copy that the page can't read, with the login it has. The
// page says where it is, and has no business on the local network. Neither has Grabbit, see guard.py.
function grabbitMayFetch(link) {
    try {
        const { protocol, hostname } = new URL(link)
        return protocol === "https:" && /\.[^.]*[a-z][^.]*\.?$/i.test(hostname) && !/\.(?:local|localhost|internal|intranet|lan|home|corp|private|home\.arpa)\.?$/i.test(hostname)
    } catch (e) { return false }
}
// A drawing with pictures from other sites in it, or words in a font of the page's. The page can't read those, and a file
// shows nothing from elsewhere, so they are put in here. read gives one as data:, or nothing. kind: image, font or css.
async function grabbitWhole(link, read) {
    if (typeof link !== "string" || !/^data:image\/svg\+xml;charset=utf-8,/.test(link)) return link
    let room = 60e6 - link.length  // grabbit-host takes 64 MB.
    const get = async (address, kind) => grabbitMayFetch(address) && await read(address, kind).catch(() => "") || ""
    const [file, ...about] = link.split("#"), parts = file.split(/(%3Cimage%20.*?%3E)/s), had = new Map()
    const [fonts] = await Promise.all([grabbitFonts(link, get).catch(() => ""), ...parts.map(async (part, n) => {
        const [, src] = n % 2 && /href%3D%22(https%3A%2F%2F.+?)%22/.exec(part) || []
        if (!src || (!had.has(src) && had.size > 9)) return
        if (!had.has(src)) had.set(src, get(decodeURIComponent(src).replace(/&amp;/g, "&"), "image"))
        const picture = await had.get(src)
        // The site says what kind it is, and could say more than that.
        if (/^data:image\/[\w.+-]+;base64,/.test(picture) && (room -= picture.length * 1.1) > 0) parts[n] = part.replace(src, () => encodeURIComponent(picture))
    })])
    const whole = parts.join(""), style = fonts && encodeURIComponent("<style>" + fonts + "</style>")
    return [style && style.length < room ? whole.replace(/%3Csvg.*?%3E/s, root => root + style) : whole, ...about].join("#").replace(/&grabbit-fonts=[^&]*/, "")
}
// The fonts for the words in a drawing, as a style sheet with the files in it. A page can have a hundred files for a font,
// and only those that have the letters, the weight and the slant are wanted. See fontsOf().
async function grabbitFonts(link, get) {
    const said = /&grabbit-fonts=([^&]*)/.exec(link)?.[1]
    if (!said) return ""
    const { words, faces, sheets } = JSON.parse(decodeURIComponent(said)), text = data => atob(data.slice(data.indexOf(",") + 1))
    const until = Date.now() + 3000, soon = work => {
        let timer
        return Promise.race([work, new Promise(done => { timer = setTimeout(done, until - Date.now()) })]).finally(() => clearTimeout(timer))
    }
    const inSheet = async (address, more) => {
        // Cut up, and not searched for from each place it could begin: a file made to be slow would stop all of Grabbit here.
        const css = text(await get(address, "css")).split("/*").map((part, n) => n ? part.slice((part.indexOf("*/") + 1 || part.length) + 1) : part).join("")
        for (const part of css.split(/@font-face\s*\{/i).slice(1)) {
            const block = part.slice(0, part.indexOf("}") + 1 || part.length).replace("}", "")
            const of = name => new RegExp("(?:^|[;\\s])" + name + "\\s*:\\s*((?:url\\([^)]*\\)|[^;])+)", "gi")
            const [family, weight, slant, range, src] = ["font-family", "font-weight", "font-style", "unicode-range", "src"].map(name => [...block.matchAll(of(name))].pop()?.[1].trim() || "")
            faces.push([family.replace(/["']/g, "").toLowerCase(), weight, slant, range, src, address])
        }
        // One that only brings in another one.
        if (more) await Promise.all([...css.matchAll(/@import\s+(?:url\()?\s*["']?([^"')\s;]+)/gi)].slice(0, 4).map(([, other]) => inSheet(new URL(other, address).href)))
    }
    await soon(Promise.all(sheets.map(address => inSheet(address, true).catch(() => {}))))

    // Read once: a Japanese font is in hundreds of files, with a hundred ranges each.
    const read = new Map(), has = (range, letter) => {
        if (range && !read.has(range)) read.set(range, range.split(",").map(part => {
            const [from, to = from] = part.trim().replace(/^U\+/i, "").split("-")
            return [parseInt(from.replace(/\?/g, "0"), 16), parseInt(to.replace(/\?/g, "F"), 16)]
        }))
        return !range || read.get(range).some(([from, to]) => letter >= from && letter <= to)
    }
    // As the browser chooses: the slant first, then the nearest weight, a heavier one for heavy words and a lighter one for light.
    const far = ([, weight, slant], wanted, leans) => {
        const [least, most = least] = (weight || "400").replace("normal", "400").replace("bold", "700").split(" ").map(Number)
        const off = wanted < least ? least - wanted : wanted > most ? most - wanted : 0
        const wrong = wanted > 500 ? off < 0 : wanted < 400 ? off > 0 : off > 0 ? wanted + off > 500 && 2 : off < 0
        return (/italic|oblique/.test(slant) === leans ? 0 : 10000) + wrong * 1000 + Math.abs(off)
    }
    // A chart can have a thousand words, and nearly all of them look the same.
    const chosen = new Set(), looks = new Map()
    for (const [families, weight, slant, said] of words) {
        const look = JSON.stringify([families, weight, slant])
        looks.set(look, (looks.get(look) || "") + said)
    }
    for (const [look, said] of looks) {
        const [families, weight, slant] = JSON.parse(look)
        let letters = [...new Set(said + said.toUpperCase() + said.toLowerCase())].map(letter => letter.codePointAt())
        for (const family of families) {
            const own = faces.filter(face => face[0] === family && letters.some(letter => has(face[3], letter))), least = Math.min(...own.map(face => far(face, +weight, /italic|oblique/.test(slant))))
            // Of two that say the same, the last one counts.
            const best = [...new Map(own.filter(face => far(face, +weight, /italic|oblique/.test(slant)) === least).map(face => [face.slice(1, 4).join(), face])).values()]
            for (const face of best) chosen.add(face)
            letters = letters.filter(letter => !best.some(face => has(face[3], letter)))
        }
    }
    const KINDS = { wOF2: "woff2", wOFF: "woff", "\0\x01\0\0": "ttf", true: "ttf", OTTO: "otf" }, plain = (text, right) => right.test(text) ? text : ""
    let size = 0
    const all = await Promise.all([...chosen].slice(0, 10).map(async ([family, weight, slant, range, src, base]) => {
        for (const [, , url, format] of src.matchAll(/url\(\s*(["']?)(.*?)\1\s*\)(?:\s*format\(\s*["']?([\w-]+))?/g)) {
            if (/embedded|svg|collection/.test(format) || /\.(?:eot|svg)(?:$|[?#])/i.test(url)) continue
            const file = url.startsWith("data:") ? url : await soon(get(new URL(url, base).href.split("#")[0], "font")) || ""
            const bytes = file.slice(file.indexOf(",") + 1).trim()
            if (!/;base64,/.test(file.slice(0, 200)) || /[^\w+/=]/.test(bytes)) continue
            const kind = KINDS[atob(bytes.slice(0, 8)).slice(0, 4)]
            if (!kind || (size += bytes.length) > 12e6) continue
            return `@font-face{font-family:"${family.replace(/["\\<>&\n]/g, "")}";font-weight:${plain(weight, /^[\w .]+$/) || "normal"};font-style:${plain(slant, /^[\w .-]+$/) || "normal"};${range && plain(range, /^[U+\dA-F?,\s-]+$/i) && "unicode-range:" + range + ";"}src:url(data:font/${kind};base64,${bytes})}`
        }
        return ""
    }))
    return all.join("")
}
// What is taken as it shows, because nobody can read it: see asShown(). What lies over it and isn't a part of it goes out of
// sight first, and so do the buttons on it, and all that comes from another page: nobody asked for that. Gives where it is in
// the window. Runs in the page or frame it is on, and then in those around it, where it is the frame.
async function grabbitReady(around) {
    const { element, box } = globalThis.grabbitShot || {}, hidden = new Map()
    if (!element?.isConnected || (around && globalThis.grabbitBack)) return null
    globalThis.grabbitBack?.()  // What is out of sight for another one would stay there.
    for (const e of document.querySelectorAll("div[data-grabbit-flash]")) e.remove()
    const place = () => {
        const r = box(), left = Math.max(r.left, 0), top = Math.max(r.top, 0)
        return [left, top, Math.min(r.right, innerWidth) - left, Math.min(r.bottom, innerHeight) - top]
    }
    const at = place(), [left, top, width, height] = at
    if (width < 24 || height < 24) return null
    // Names and pins on a canvas can be beside it in the page, in a box of the same size. A map has its own inside.
    const area = e => { const r = e.getBoundingClientRect(); return r.width * r.height }, outOf = e => e.parentElement || e.getRootNode().host
    let home = element
    while (element.localName === "canvas" && outOf(home) && outOf(home) !== document.body && area(outOf(home)) < area(element) * 1.3) home = outOf(home)
    const part = e => home.contains(e) || home.getRootNode().host?.contains(e), own = new Set()
    for (let e = element; e; e = outOf(e)) own.add(e)  // All that it is in, also out of web components.
    const hide = e => { if (!hidden.has(e) && hidden.size < 200) hidden.set(e, ["opacity", "transition"].map(name => [name, e.style.getPropertyValue(name), e.style.getPropertyPriority(name)])) }
    for (const e of new Set([document, home.getRootNode()].flatMap(all => [...all.querySelectorAll("iframe, object, embed")]))) {
        const r = e.getBoundingClientRect()
        if (e !== element && r.right > left && r.bottom > top && r.left < left + width && r.top < top + height) hide(e)
    }
    // The buttons on it, but not who made the map, how far a kilometre is, or a pin that can be pressed.
    const stays = "[class*=attribution], [class*=attrib], [class*=scale], [class*=marker i], .gm-style [role=button]"
    for (const e of home.querySelectorAll("button, [role=button], input, select, .leaflet-control, .ol-control, .maplibregl-ctrl, .mapboxgl-ctrl, .gm-svpc")) if (!e.matches(stays) && !e.querySelector("canvas")) hide(e)
    for (let n = 0; n < 280; n++) {
        for (let on of document.elementsFromPoint(left + width * (n % 20 + 0.5) / 20, top + height * (Math.floor(n / 20) + 0.5) / 14)) {
            if (own.has(on)) break
            if (part(on)) continue
            while (outOf(on) && !own.has(outOf(on))) on = outOf(on)
            hide(on)
        }
    }
    for (const e of hidden.keys()) { e.style.setProperty("transition", "none", "important"); e.style.setProperty("opacity", "0", "important") }
    const back = globalThis.grabbitBack = () => {
        clearTimeout(late)
        for (const [e, all] of hidden) { for (const one of all) e.style.setProperty(...one); if (!e.getAttribute("style")) e.removeAttribute("style") }
        delete globalThis.grabbitBack
        return element.isConnected ? place() : null
    }
    const late = setTimeout(back, 3000)  // Whatever happens to the one who asked.
    if (hidden.size) await new Promise(done => { setTimeout(done, 200); requestAnimationFrame(() => requestAnimationFrame(done)) })
    let depth = 0
    for (let w = window; w !== w.parent; w = w.parent) depth++
    return { box: at, depth, inner: [innerWidth, innerHeight] }
}
// All is back in sight. Gives where it is now: one that has moved meanwhile isn't what the picture shows.
function grabbitDone() { return globalThis.grabbitBack?.() ?? null }
// The way to it from the window. Runs in all the frames at once: the one that has it calls to the one around it, and that one
// calls further out. There is nobody to wait for without a call. Only so it is known which frame it is: several can have the same size, and the browser doesn't always
// tell a page that the pointer is in a frame from another site.
async function grabbitWhere(call) {
    const { offsetLeft = 0, offsetTop = 0, scale = 1 } = globalThis.visualViewport || {}, found = e => [...e.querySelectorAll("iframe, object")]
    const inShadows = root => [...root.querySelectorAll("*")].flatMap(e => e.shadowRoot ? [...found(e.shadowRoot), ...inShadows(e.shadowRoot)] : [])
    let depth = 0, frame = null
    for (let w = window; w !== w.parent; w = w.parent) depth++
    const hear = event => {
        if (event.data !== call) return
        event.stopImmediatePropagation()
        const from = e => e.contentWindow === event.source
        frame ||= found(document).find(from) || inShadows(document).find(from) || null
    }
    addEventListener("message", hear, true)
    for (let n = 0; n < 8 && call; n++) {
        if (depth && (frame || globalThis.grabbitBack)) parent.postMessage(call, "*")
        await new Promise(done => setTimeout(done, 30))
    }
    removeEventListener("message", hear, true)
    const page = { depth, view: [innerWidth, offsetLeft, offsetTop, scale] }
    if (!frame) {
        if (!globalThis.grabbitBack) delete globalThis.grabbitShot  // Of another time.
        return page
    }
    const box = () => {
        const { left, top, right, bottom } = frame.getBoundingClientRect(), r = { left, top, right, bottom }
        for (let e = frame.parentElement; e && e !== document.body && e !== document.documentElement; e = e.parentElement) {
            if (!/hidden|clip|auto|scroll/.test(getComputedStyle(e).overflowX)) continue
            const own = e.getBoundingClientRect()
            Object.assign(r, { left: Math.max(r.left, own.left), top: Math.max(r.top, own.top), right: Math.min(r.right, own.right), bottom: Math.min(r.bottom, own.bottom) })
        }
        return r
    }
    globalThis.grabbitShot = { element: frame, box }
    const r = frame.getBoundingClientRect(), style = getComputedStyle(frame), size = (frame.offsetWidth && r.width / frame.offsetWidth) || 1, pad = side => parseFloat(style["padding" + side]) || 0
    return { ...page, frame: [r.left + (frame.clientLeft + pad("Left")) * size, r.top + (frame.clientTop + pad("Top")) * size, size] }
}
// The same place in the window, out of all the frames it is in, as parts of the window's width. null when one of them doesn't
// say. around: what grabbitReady() said in each of those.
function grabbitPlaced({ box: [left, top, width, height], depth }, pages, around = []) {
    while (depth-- > 0) {
        const frame = pages.find(page => page?.depth === depth && page.frame)?.frame, shown = around.find(one => one?.depth === depth)?.box
        if (!frame || !shown) return null
        const [x, y, size] = frame, right = Math.min(x + (left + width) * size, shown[0] + shown[2]), bottom = Math.min(y + (top + height) * size, shown[1] + shown[3]);
        [left, top] = [Math.max(x + left * size, shown[0]), Math.max(y + top * size, shown[1])];
        [width, height] = [right - left, bottom - top]
    }
    const [wide, x, y, scale] = pages.find(page => page?.depth === 0)?.view || []
    return wide && width > 24 && height > 24 ? [left - x, top - y, width, height].map(n => n * scale / wide) : null
}
// There was nothing to take. What the pointer was on, or (put) the place where the rabbit was let go, in the names the
// page has for it and never its words. Only for Grabbit's log on this Mac. Runs in the page.
function grabbitSeen(put) {
    const at = put && globalThis.grabbitAt
    let on = at ? document.elementFromPoint(at.x, at.y) : [...document.querySelectorAll(":hover:not(x-none)")].pop()
    for (let inner; (inner = on?.shadowRoot && (at ? on.shadowRoot.elementFromPoint(at.x, at.y) : [...on.shadowRoot.querySelectorAll(":hover")].pop())) && inner !== on;) on = inner
    if (!on) return "the pointer wasn't on the page"
    const name = e => [e.localName, ...[e.id && "#" + e.id, ...[...e.classList].slice(0, 2).map(c => "." + c)].filter(Boolean)].join("").slice(0, 60)
    const size = e => { const r = e.getBoundingClientRect(); return Math.round(r.width) + "x" + Math.round(r.height) }
    const around = []
    for (let e = on; e && around.length < 4; e = e.parentElement || e.getRootNode().host) around.push(name(e))
    const r = on.getBoundingClientRect(), under = document.elementsFromPoint(at ? at.x : r.left + r.width / 2, at ? at.y : r.top + r.height / 2)
        .filter(e => e !== on && /^(?:img|video|canvas|iframe|svg)$/.test(e.localName)).slice(0, 3)
    return size(on) + " " + around.join(" < ") + (under.length ? ", over " + under.map(e => size(e) + " " + name(e)).join(" and ") : "")
}
// Without the extension: Grabbit has the browser run this in the page, and gets one text back. See Sources/PageScript.swift.
// Only this page can be asked then, never another site's player in it. And the browser doesn't tell the page that the
// pointer went in there. So its place on the screen says which player that is. The player's address is often enough.
// where: [the pointer, the window, the screen's dots to a point], or null for a browser that does tell.
function grabbitAlone(SITES, where, moment) {
    const page = location.href.slice(0, 4096)
    if (moment) return JSON.stringify({ page, link: grabbitPick(SITES, { moment: "take", from: page.split("#")[0], asked: Date.now() }) })
    let at = null
    if (where) {
        const [[x, y], [left, top, width, height], dots] = where, scale = devicePixelRatio / dots, side = width - innerWidth * scale
        const place = { x: (x - left - side / 2) / scale, y: (y - top - height + side / 2) / scale + innerHeight }
        let on = document.elementFromPoint(place.x, place.y)
        for (let inner; (inner = on?.shadowRoot?.elementFromPoint(place.x, place.y)) && inner !== on;) on = inner
        // With a panel beside the page there is no telling on which side it is.
        if (side < 30 && on?.localName === "iframe" && !on.matches(":hover")) at = place
    }
    const link = grabbitPick(SITES, null, null, at, true).replace(/&grabbit-fonts=[^&]*|^data:image\/png,#.*/, "")  // Nobody to get them here, or to take a picture of the page.
    delete globalThis.grabbitShot
    return JSON.stringify({ page, link, seen: link ? "" : grabbitSeen() })
}
// </inside>

// The link for what the pointer is on, or for the place where the rabbit was let go.
const find = async (tab, at) => grabbitWhole(await shot(tab, await point(tab, at)), async (src, kind) => {
    const answer = await fetch(src, { redirect: "error", credentials: "omit", signal: AbortSignal.timeout(2000) }), type = answer.headers.get("content-type") || ""
    return answer.ok && (/^(?:font|css)$/.test(kind) || /^image\//.test(type)) && !(answer.headers.get("content-length") > 1e7) && "data:" + type.split(";")[0] + ";base64," + Buffer.from(await answer.arrayBuffer()).toString("base64")
})
// What can only be taken as it shows. Asked for just a part, Aside gives the top left corner of the page in that size, wherever
// the part is. So this is a picture of all of it, and &grabbit-cut= says which part Grabbit cuts out, as parts of its width.
const shot = async (tab, link) => {
    if (typeof link !== "string" || !link.startsWith("data:image/png,#")) return link
    const frames = [tab, ...tab.frames().slice(1, 60)], ask = (act, one) => Promise.all(frames.map(f => Promise.race([f.evaluate(act, one), sleep(800)]).catch(() => null)))
    try {
        const ready = (await ask(grabbitReady)).filter(Boolean).sort((a, b) => b.depth - a.depth)[0], pages = ready ? await ask(grabbitWhere, ready.depth ? String(Math.random()) : "") : []
        const around = ready?.depth ? await ask(grabbitReady, true) : [], part = ready && grabbitPlaced(ready, pages, around)
        const picture = part && await Promise.race([tab.screenshot({ type: "png" }), sleep(3000)])
        if (!picture) return ""
        // Someone can have scrolled meanwhile. Then there is something else in that place.
        const now = await ask(grabbitDone), was = [ready, ...around].filter(Boolean).map(one => one.box)
        if (!was.every(box => now.some(other => other?.every((n, i) => Math.abs(n - box[i]) < 1.5)))) return ""
        return "data:image/png;base64," + Buffer.from(picture).toString("base64") + "#" + link.split("#")[1].replace("&grabbit-shot", "&grabbit-shown") + "&grabbit-cut=" + part.map(n => n.toFixed(5)).join()
    } catch (e) { return "" } finally { await ask(grabbitDone) }
}
const point = async (tab, at) => {
    let link = await tab.evaluate(pick, { at })
    if (typeof link !== "string" || link.startsWith("PAGE:") || (link && !link.includes("&grabbit-frame"))) return link
    try {
        const late = new Promise(done => setTimeout(done, 1200))
        const answers = await Promise.all(tab.frames().slice(1, 60).map(f =>
            Promise.race([f.evaluate(pick, { outside: link, at }), late]).catch(() => null)))
        link = grabbitInside(answers, tab.url()) || grabbitStill(answers, link)
    } catch (e) {}  // Another player in the way must never stop the grab.
    return link
}

// For the log, when that was nothing.
const seen = async (tab, put) => ({ page: tab.url(), seen: await Promise.race([tab.evaluate(grabbitSeen, put), sleep(400)]).catch(() => "") || "" })

const files = /*FILES*/null
const videoFrame = /*MOMENT*/false
let link = ""
if (pull) {
    // The rabbit is out. This runs in a session that stays open until it's back. Grabbit then asks what it is over, with
    // hear(), and for the link with grab(). A number says which page. See Sources/Lookout.swift.
    const watched = [], photos = []
    const everywhere = (one, act, about) => Promise.race([Promise.all(one.frames().slice(1, 40).map(f => f.evaluate(act, about).catch(() => null))), sleep(200)])
    // One that is stuck doesn't answer at all, and must not hold up the others.
    const listen = async one => { await Promise.race([one.evaluate(pick, { pull }), sleep(800)]); await everywhere(one, pick, { pull }) }

    // The tab in front in each window. One can be opened while the rabbit is held over it.
    globalThis.look = async () => {
        const now = (await listBrowserTabs()).filter(one => one.active).sort((a, b) => b.focusedWindow - a.focusedWindow).slice(0, 6)
        await Promise.all(now.filter(one => !watched.some(old => old.id === one.targetId)).map(async one => {
            const page = { id: one.targetId, last: 0, tab: null, seen: null, name: "", since: 0, shown: "", photo: "", taken: 0, turns: 0, again: 0 }
            watched.push(page)
            try { await listen(page.tab = await attachBrowserTab(one.targetId)) } catch (e) {
                page.tab = null
                console.log("GRABBIT-HEARD:" + JSON.stringify({ error: "unreadable", tab: watched.indexOf(page) }))
            }
        }))
        // The one in front, while the rabbit is on its way there.
        const front = watched.find(page => page.tab && page.id === now[0]?.targetId)
        if (front && !front.taken) await photograph(front, 400)
        console.log("GRABBIT-WATCHING")
    }

    // A picture of all that shows on the page, in Aside's own folder for this session until the rabbit is back. Grabbit
    // cuts what it takes out of that. Asked for just a part, Aside moves the page for a moment, and that shows.
    const photograph = async (page, most) => {
        Object.assign(page, { photo: "", taken: Date.now(), turns: page.seen?.turns || 0 })
        const picture = await Promise.race([page.tab.screenshot({ type: "jpeg" }).catch(() => null), sleep(most)])
        if (!picture) return
        const file = path.join(pwd, `grabbit-${photos.length + 1}.jpg`)
        photos.push(file)
        await fs.writeFile(file, picture).then(() => { page.photo = file }, () => null)
    }

    // What is new, or nothing when that's how it is for a moment. And where to find a picture of what it stays over.
    globalThis.hear = async () => {
        const pages = watched.filter(page => page.tab), waits = pages.some(page => page.name !== page.shown)
        const [page, news] = await Promise.race([sleep(400).then(() => []), ...pages.map(page =>
            page.tab.evaluate(([last, most]) => globalThis.grabbitHeard ? globalThis.grabbitHeard(last, most) : "gone", [page.last, waits ? 40 : 150])
                .catch(() => sleep(150).then(() => null)).then(news => [page, news]))])
        if (news === "gone") { page.last = page.taken = page.again = 0; await listen(page.tab).catch(() => sleep(100)); return }  // It was loaded again.
        if (news) {
            const { grabbit, number, again, ...sight } = news, thing = news.thing
            // A frame there is new. The ones that have it already do nothing.
            if (again !== page.again) await everywhere(page.tab, pick, { pull })
            const name = thing ? [thing.key, news.turns, ...thing.box.map(Math.round)].join() : ""
            if (name !== page.name) page.since = Date.now()
            Object.assign(page, { last: number, seen: news, name, again })
            console.log("GRABBIT-HEARD:" + JSON.stringify({ ...sight, tab: watched.indexOf(page) }))
        }
        for (const page of pages) {
            const { seen, name, since, shown } = page, thing = seen?.thing, age = Date.now() - page.taken
            if (!thing) { page.shown = name; continue }
            const moving = thing.kind === "video"
            if (name === shown && !(moving && age > 1200)) continue
            if (Date.now() - since < 60 && !seen.dropped && !seen.free) continue
            if (!page.photo || page.turns !== seen.turns || age > (moving ? 1200 : 5000)) await photograph(page, 900)
            page.shown = name
            if (page.photo) console.log("GRABBIT-LOOT:" + JSON.stringify({ tab: watched.indexOf(page), key: thing.key, file: page.photo, box: thing.box.map(n => n * seen.ratio) }))
        }
    }

    // It was let go before the page was listening, or before the browser knew that there was something to take. Then only
    // Grabbit knows the place: on the screen, and in which window. all is how many Aside has in that place. When that is
    // more than there are here, one of them is private, and only the one in use will do.
    globalThis.place = async (at, frame, dots, all) => {
        const [tabs, ...is] = await Promise.all([listBrowserTabs().catch(() => []),
            ...watched.map(({ tab }) => tab && Promise.race([isIn(tab, frame).catch(() => false), sleep(300).then(() => "stuck")]))])
        const used = inUse(tabs), there = watched.filter((_, n) => is[n] === true)
        const right = there.find(({ id }) => used.some(one => one.targetId === id)) ?? (all > 1 || there.length > 1 ? null : there[0])
        // Two that it does know, and either could be in front. Or one is stuck. Nothing is said, so Grabbit asks for another try.
        if (!right && (is.includes("stuck") || (there.length > 1 && all <= there.length))) return
        const done = await right?.tab.evaluate(where => Boolean(globalThis.grabbitPlace) && (globalThis.grabbitPlace(...where), true), [at, frame, dots]).catch(() => false)
        const kept = !there.length && used.length && !used.some(one => one.active)
        if (!done) console.log("GRABBIT-HEARD:" + JSON.stringify(kept ? { error: "unreadable", tab: -1, window: frame } : { known: false }))
    }
    // The file itself can be the link, and Aside cuts off what is longer than this.
    let text = ""
    const MOST = 32000
    globalThis.piece = from => console.log(text.slice(from, from + MOST))
    globalThis.grab = async n => {
        const { id, tab } = watched[n]
        try { text = await find(tab, true) || "" } catch (e) {
            if ((await listBrowserTabs()).some(one => one.targetId === id)) throw e
            return console.log("GRABBIT-LINK:" + JSON.stringify({ length: 0, closed: true }))  // The tab, meanwhile.
        }
        console.log("GRABBIT-LINK:" + JSON.stringify({ length: text.length, ...(!text && await seen(tab, true)) }) + "\n" + text.slice(0, MOST))
    }
    globalThis.leave = () => Promise.all([...photos.map(file => fs.rm(file, { force: true }).catch(() => null)), ...watched.map(async ({ tab }) => {
        const bye = id => { globalThis.grabbitLeave?.(id); delete globalThis.grabbitHeard }
        await tab?.evaluate(bye, pull).catch(() => null)
        if (tab) await everywhere(tab, bye, pull)
    })])
    await look()
} else if (shelfPage) {
    // The window to pick from is open. This runs in a session of its own that stays open as long, and Grabbit asks with
    // shelf([[what, about], …]): see shelf() above. The answer is in a file in Aside's own folder for this session, since
    // Aside cuts off what is long. Grabbit has read it before it asks again. See Sources/PageSource.swift.
    const file = path.join(pwd, "grabbit-shelf.json"), is = page => location.href === page && Boolean(globalThis.grabbitShelf), there = page => location.href === page
    const answers = (one, act) => Promise.race([one.evaluate(act, shelfPage), sleep(800)]).catch(() => false)
    const open = []
    let id = "", waiting = [], late = null, left = false
    for (const { targetId } of (await listBrowserTabs()).filter(one => one.active).slice(0, 12)) try { open.push([await attachBrowserTab(targetId), targetId]) } catch (e) {}
    for (const act of [is, there]) for (const one of open) if (!tab && await answers(one[0], act)) {
        [tab, id] = one
        if (act === there) await tab.evaluate(pick, { again: true })
    }
    // A picture from another site that the page can't read. Its own scripts may see what is said in the page here, so this
    // goes to Grabbit as it is, and never back there. With the login only when the page has shown it already.
    let ready = []
    const fetched = async ({ link, src, loaded }) => {
        let copy = ""
        try {
            const answer = grabbitMayFetch(src) && await fetch(src, { redirect: "error", credentials: loaded ? "include" : "omit", signal: AbortSignal.timeout(8000) })
            const type = answer?.headers.get("content-type") || ""
            if (answer?.ok && /^image\//.test(type) && !(answer.headers.get("content-length") > 45e6)) copy = "data:" + type + ";base64," + Buffer.from(await answer.arrayBuffer()).toString("base64")
        } catch (e) {}
        ready.push([link, copy])
    }
    globalThis.shelf = async asked => {
        waiting.push(...asked)
        late ||= tab.evaluate(asked => {
            if (!globalThis.grabbitShelf) return null  // Another page is open there now.
            for (const [what, about] of asked) grabbitShelf[what](about)
            return grabbitShelf.heard(200)
        }, waiting.splice(0)).catch(() => null).then(told => ({ told }))
        // One that is busy tells the next time. One that was closed may never do.
        const answer = await Promise.race([late, sleep(2500)])
        if (!answer && (await listBrowserTabs()).some(one => one.targetId === id)) return
        late = null
        for (const one of answer?.told ?? []) if (one.fetch) fetched(one.fetch)
        const told = answer?.told ? answer.told.filter(one => !one.fetch) : [{ gone: true }]
        if (ready.length) told.unshift({ small: ready.splice(0) })
        if (!told.length || left) return
        await fs.writeFile(file, JSON.stringify(told))
        console.log("GRABBIT-SHELF:" + file)
    }
    globalThis.leave = async () => {
        left = true
        await Promise.all([Promise.race([tab?.evaluate(() => { globalThis.grabbitShelf?.leave() }), sleep(500)]).catch(() => null), fs.rm(file, { force: true }).catch(() => null)])
    }
    console.log(tab ? "GRABBIT-SHELF" : "GRABBIT-GONE")
} else if (videoFrame) {
    // The page may be busy. The frames only get a moment, so that starts when it answers.
    const asked = Date.now()
    await tab.evaluate(() => true)
    // Another player in the way must never stop the grab.
    const late = new Promise(done => setTimeout(done, 1200)), frames = [tab, ...tab.frames().slice(1, 60)]
    const seen = await Promise.all(frames.map(f => Promise.race([f.evaluate(pick, { outside: { moment: "look" } }), late]).catch(() => null)))
    const right = frames[grabbitShowing(seen)]
    if (right) link = await right.evaluate(pick, { outside: { moment: "take", from: tab.url().split("#")[0], asked } })
} else if (files) {
    for (const file of files.filter(file => file.startsWith("https://"))) {
        const answer = await fetch(file).catch(() => null)
        const type = (answer?.headers.get("content-type") || "").split(";")[0].trim().toLowerCase()
        if (!answer?.ok || !/^(?:(?:image|video|audio)\/|\w+\/octet-stream$)/.test(type) || answer.headers.get("content-length") > 45e6) continue
        const bytes = await answer.arrayBuffer().catch(() => null)
        if (!bytes?.byteLength || bytes.byteLength > 45e6) continue
        console.log("GRABBIT:data:" + type + ";base64," + Buffer.from(bytes).toString("base64"))
        break
    }
} else {
    link = await find(tab)
    if (!link) console.log("GRABBIT-SEEN:" + JSON.stringify(await seen(tab)))
}
if (typeof link === "string" && link.startsWith("PAGE:")) console.log("GRABBIT-" + link)
if (typeof link === "string" && /^(?:https:\/\/|data:)/.test(link)) console.log("GRABBIT:" + link)
