// Run locally by Aside when the hotkey is pressed.
// Prints GRABBIT:<link> for the post, picture or video under the pointer, or nothing if there is none.
// The link is https, or data:image/svg+xml for a drawing that is part of the page.
// For Save All Pictures on Page, Grabbit turns on WHOLE PAGE below. Then it prints
// GRABBIT-PAGE:{page, title, links} instead, and never a GRABBIT: line.
//
// The sites come from the sites/*.json files. Grabbit puts them in place of /*SITES*/[] before
// the script runs. See docs/adding-a-site.md.
const tab = await attachActiveBrowserTab()
const link = await tab.evaluate(() => {
    const SITES = /*SITES*/[]

    // <core>
    // tests/capture.test.mjs runs everything between the core markers.
    // wholePage is only for Save All Pictures on Page, a command of its own. Then the answer is
    // {title, links} for every picture, and the pointer doesn't matter.
    function resolve(SITES, location, document, pointed, wholePage) {
        const PREFIX = /^(?:www|mobile|old|new|m)\./
        const full = (pattern, text) => new RegExp("^(?:" + pattern + ")$").test(text)
        const expand = (template, m) => template.replace(/\$(\d)/g, (_, n) => (m[+n] || ""))

        // Same rules as save.py: returns the canonical link, or "" if the site doesn't recognise it.
        function normalize(site, href) {
            if (!href) return ""
            let u
            try { u = new URL(href, location.href) } catch (e) { return "" }
            if (u.protocol !== "https:") return ""
            const host = u.hostname.toLowerCase().replace(PREFIX, "")
            for (const rule of site.rules) {
                if (!full(rule.host, host)) continue
                const m = new RegExp("^(?:" + rule.url + ")$").exec(u.pathname + (rule.query ? u.search : ""))
                if (m) return expand(rule.canonical.replace("$h", host), m)
            }
            return ""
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
            if (capture.preferCurrent && current) return current
            if (!pointed) return current

            // 1. A link right under the pointer.
            const direct = normalize(site, pointed.closest("a[href]")?.href)
            if (direct) return direct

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

        // Any other site: the picture or video under the pointer. Never just the page, unless a
        // video plays there, so Grabbit doesn't save junk.
        const MEDIA_FILE = /\.(?:jpe?g|png|webp|gif|avif|heic|heif|tiff?|svg|mp4|mov|webm|m4v|mp3|m4a|aac|wav|aiff?|flac|ogg|opus)$/i
        const SOUND_FILE = /\.(?:mp3|m4a|aac|wav|aiff?|flac|ogg|opus)$/i
        const SVG = "http://www.w3.org/2000/svg", XLINK = "http://www.w3.org/1999/xlink"
        const page = location.href.split("#")[0]
        const from = "#grabbit-from=" + encodeURIComponent(page)

        // An https file link with the page added as #grabbit-from=. Fragments never reach servers.
        // save.py sends the page as the Referer, which many picture servers want.
        function withPage(href) {
            if (!href) return ""  // new URL(undefined) would make a link to "/undefined".
            let u
            try { u = new URL(href, location.href) } catch (e) { return "" }
            if (u.protocol !== "https:") return ""  // Also skips data: and blob: links.
            u.hash = ""
            return u.href + from
        }

        function mediaLink(href) {
            const found = withPage(href)
            if (found && SOUND_FILE.test(new URL(found).pathname) && pointed?.closest("img, picture, video")) return ""
            return found && MEDIA_FILE.test(new URL(found).pathname) ? found : ""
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
        // grabbit-host takes a message of 1 MB at most.
        const MOST = 900000

        // A picture written into the page as data:image/svg+xml instead of a link to a file.
        function svgData(url) {
            return /^data:image\/svg\+xml[;,]/i.test(url || "") && url.length < MOST ? url.replace(/#/g, "%23") + from : ""
        }

        // A drawing that is part of the page, like most logos, as a file of its own. What the page's style
        // sheet says about it is written into it, and what it borrows from elsewhere in the page (<use>,
        // gradients) comes along. "" when it borrows from another file, which can't be read from here.
        function drawing(element) {
            const view = document.defaultView
            let root = element.closest("svg")
            while (root?.parentElement?.closest("svg")) root = root.parentElement.closest("svg")
            if (!root || !view || tooSmall(root, DRAWING)) return ""
            const INHERITED = ["fill", "fill-rule", "fill-opacity", "stroke", "stroke-width", "stroke-linecap",
                "stroke-linejoin", "stroke-miterlimit", "stroke-dasharray", "stroke-dashoffset", "stroke-opacity", "color",
                "clip-rule", "visibility", "font-family", "font-size", "font-weight", "font-style", "letter-spacing", "text-anchor"]
            const OWN = { opacity: "1", display: "", "stop-color": "rgb(0, 0, 0)", "stop-opacity": "1", "clip-path": "none",
                mask: "none", filter: "none", "mix-blend-mode": "normal", "vector-effect": "none" }
            const local = value => value.replace(/url\((["']?)[^"')]*#([^"')]+)\1\)/g, "url(#$2)")
            const copy = root.cloneNode(true)
            const originals = [root, ...root.querySelectorAll("*")], copies = [copy, ...copy.querySelectorAll("*")]
            if (originals.length > 5000) return ""
            originals.forEach((e, i) => {
                const style = view.getComputedStyle(e), above = i ? view.getComputedStyle(e.parentElement) : null
                const set = (name, value) => { if (value) copies[i].setAttribute(name, local(value)) }
                for (const name of INHERITED) {
                    const value = style.getPropertyValue(name)
                    if (copies[i].hasAttribute(name) || value !== above?.getPropertyValue(name)) set(name, value)
                }
                // The drawing itself can be faded by the pointer on it.
                for (const name in OWN) {
                    const value = style.getPropertyValue(name)
                    if (i && (name === "display" ? value === "none" : value !== OWN[name])) set(name, value)
                }
                const moved = style.getPropertyValue("transform")
                if (i && moved && moved !== "none" && !copies[i].hasAttribute("transform") && /^matrix\(/.test(moved)) set("transform", moved)
                copies[i].removeAttribute("style")
                copies[i].removeAttribute("class")
            })
            const box = root.getBoundingClientRect()
            const width = box.width || parseFloat(root.getAttribute("width")) || 0
            const height = box.height || parseFloat(root.getAttribute("height")) || 0
            if (!copy.hasAttribute("viewBox") && width && height) {
                copy.setAttribute("viewBox", `0 0 ${parseFloat(root.getAttribute("width")) || width} ${parseFloat(root.getAttribute("height")) || height}`)
            }
            if (width && height) { copy.setAttribute("width", +width.toFixed(2)); copy.setAttribute("height", +height.toFixed(2)) }
            // What it points to outside itself, and what that points to.
            const missing = () => {
                const names = new Set()
                for (const e of [copy, ...copy.querySelectorAll("*")]) {
                    for (const a of e.attributes) {
                        for (const m of a.value.matchAll(/url\(\s*["']?#([^"')]+)/g)) names.add(m[1])
                        if (a.localName !== "href" || /^(?:a|image)$/i.test(e.localName) || !a.value) continue
                        const [file, name] = a.value.split("#")
                        if (file && new URL(file, location.href).href !== page) return null
                        if (name) { names.add(name); a.value = "#" + name }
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
                    const other = (root.getRootNode().getElementById?.(name)) || document.getElementById(name)
                    if (!other || other.contains(root)) continue
                    let defs = [...copy.children].find(e => e.localName === "defs" && e.hasAttribute("data-borrowed"))
                    if (!defs) {
                        defs = document.createElementNS(SVG, "defs")
                        defs.setAttribute("data-borrowed", "")
                        copy.prepend(defs)
                    }
                    defs.append(other.cloneNode(true))
                    added = true
                }
                if (!added) break
            }
            // Nothing in it may run when the file is opened.
            for (const e of copy.querySelectorAll("script, style, iframe")) e.remove()
            for (const e of [copy, ...copy.querySelectorAll("*")]) {
                for (const a of [...e.attributes]) {
                    if (/^on/i.test(a.name) || /^\s*javascript:/i.test(a.value)) e.removeAttributeNode(a)
                }
                if (e.localName === "image") {
                    const href = e.getAttribute("href") || e.getAttributeNS(XLINK, "href")
                    if (href && !/^data:/i.test(href)) e.setAttribute("href", new URL(href, location.href).href)
                }
            }
            if (!copy.querySelector("path, rect, circle, ellipse, line, polyline, polygon, text, image, use")) return ""
            const text = encodeURIComponent(new view.XMLSerializer().serializeToString(copy))
            return text.length < MOST ? "data:image/svg+xml;charset=utf-8," + text + from : ""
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

        // The largest version of a picture: the <source>s of its <picture>, its own srcset, then the
        // link the browser shows and the ones lazy-loading scripts keep.
        function bestImage(img) {
            const sets = [...sourcesOf(img), img]
                .flatMap(e => [...candidates(e.getAttribute("srcset")), ...candidates(e.getAttribute("data-srcset"))])
            const plain = [img.currentSrc, img.getAttribute("data-src"), img.getAttribute("data-original"), img.src]
                .map(url => ({ url, width: 0, density: 0 }))
            let best = null
            for (const c of [...sets, ...plain]) {
                if (!c.url || !withPage(c.url)) continue
                if (!best || (c.width || c.density) > (best.width || best.density)) best = c
            }
            const data = best ? "" : svgData(img.currentSrc || img.src)
            const least = data || /\.svg(?:[?#]|$)/i.test(best?.url || "") ? DRAWING : 64
            if ((!best && !data) || ((best?.width || 0) < 64 && tooSmall(img, least))) return ""
            return data || withPage(best.url)
        }

        // A file the video plays, or else the page, where yt-dlp may find it. Streams play from blob:
        // links. In a list of videos, the page is the one the video links to. A video that hasn't started
        // loading may be a preview in front of a picture, so it only counts as a last resort.
        function fromVideo(video, pageAllowed, last) {
            const src = video.currentSrc || video.src || video.querySelector("source[src]")?.src
                || video.getAttribute("data-src")
            const file = withPage(src)
            if (file || !pageAllowed || !(last || src || video.srcObject)) return file
            const link = withPage(video.closest("a[href]")?.href)
            return link ? link.split("#")[0] : location.href
        }

        // A player from another site inside the page: YouTube or Vimeo in an article. A site Grabbit
        // knows gives its post. Any other player is a page for yt-dlp to try. Small frames are ads and
        // buttons. The page goes along, since some videos only play on the page they were made for.
        function fromFrame(frame) {
            const src = frame.src || frame.getAttribute("data-src")
            const link = withPage(src)
            if (!link) return ""
            for (const s of SITES) {
                const post = normalize(s, src)
                if (post) return post + "#grabbit-from=" + encodeURIComponent(page)
            }
            const box = frame.getBoundingClientRect ? frame.getBoundingClientRect() : {}
            return box.width >= 300 && box.height >= 160 ? link : ""
        }

        function fromMedia(e, pageAllowed) {
            return e.tagName === "IMG" ? bestImage(e) : e.tagName === "IFRAME" ? fromFrame(e) : fromVideo(e, pageAllowed)
        }

        function backgroundOf(element) {
            const view = document.defaultView
            const style = view && view.getComputedStyle ? view.getComputedStyle(element) : element.style
            const m = /url\(\s*(['"]?)(.*?)\1\s*\)/.exec(style?.backgroundImage || "")
            return m && !tooSmall(element) ? withPage(m[2]) || svgData(m[2]) : ""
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

        // A picture or player under a layer on top of it (a caption, a play button, a shade).
        // Only when the layer isn't much larger, so a big box with a picture in it doesn't count.
        function underneath(element) {
            if (!document.elementsFromPoint || !element.getBoundingClientRect) return []
            const box = element.getBoundingClientRect()
            if (!box.width || !box.height) return []
            return document.elementsFromPoint(box.left + box.width / 2, box.top + box.height / 2).filter(e => {
                if (!/^(?:IMG|VIDEO|IFRAME)$/.test(e.tagName)) return false
                const own = e.getBoundingClientRect()
                return own.width * own.height * 2 >= box.width * box.height
            })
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

        // The picture or video that fills most of the layer's box. Unlike underneath(), it also finds
        // pictures that don't react to the pointer (pointer-events: none). The one showing wins when
        // several lie on top of each other, like the slides of a carousel.
        function covered(element) {
            if (!element.getBoundingClientRect) return null
            const box = covers(element)
            if (!box.width || !box.height) return null
            const showing = e => !e.checkVisibility || e.checkVisibility({ opacityProperty: true, visibilityProperty: true })
            for (const parent of around(element, 12)) {
                let best = null, most = box.width * box.height * 0.4
                for (const e of parent.querySelectorAll("img, video")) {
                    const r = e.getBoundingClientRect()
                    const width = Math.min(r.left + r.width, box.left + box.width) - Math.max(r.left, box.left)
                    const height = Math.min(r.top + r.height, box.top + box.height) - Math.max(r.top, box.top)
                    if (width <= 0 || height <= 0 || width * height < most || !showing(e)) continue
                    best = e
                    most = width * height
                }
                if (best) return best
            }
            return null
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

        // The drawing under the pointer, or the only one in the link or button that is.
        function drawingAt(element) {
            if (element.closest("svg")) return drawing(element)
            const inside = element.querySelectorAll("svg")
            return inside.length === 1 && !element.querySelector("img, video, iframe") && around(element, 1).length
                && element.closest("a, button, [role=button], [role=img]") ? drawing(inside[0]) : ""
        }

        function generic(element, pageAllowed) {
            if (!element || !element.closest) return ""
            // 1. A link to a picture or video file. Often the full size of the picture it holds.
            // Or a page about it that is only named like a file, as on GitHub, so the picture goes along.
            const anchor = element.closest("a[href]")
            const link = mediaLink(anchor?.href)
            if (link && /\.(?:mp4|mov|webm|m4v)$/i.test(new URL(link).pathname)) return link  // Never its still.
            if (link) {
                const inside = anchor.querySelectorAll("img")
                const shown = element.closest("img") || (inside.length === 1 ? inside[0] : null)
                const file = shown ? bestImage(shown).split("#")[0] : ""
                return file && file !== link.split("#")[0] ? link + "&grabbit-image=" + encodeURIComponent(file) : link
            }
            // 2. A picture.
            const img = element.closest("img") || element.closest("picture")?.querySelector("img")
            const picture = img ? bestImage(img) : ""
            if (picture) return picture
            const object = element.closest("object, embed")
            const file = object ? mediaLink(object.getAttribute("data") || object.getAttribute("src")) : ""
            if (file) return file
            // 3. A video.
            const video = element.closest("video")
            const playing = video ? fromVideo(video, pageAllowed) : ""
            if (playing) return playing
            if (element.tagName === "IFRAME") return fromFrame(element)
            const audio = element.closest("audio")
            const sound = audio ? withPage(audio.currentSrc || audio.src || audio.querySelector("source[src]")?.src) : ""
            if (sound) return sound
            // A logo or an illustration. One in a button is rather a sign on top of something else, like the
            // arrow on a video, so that waits until nothing else was found. On sites Grabbit knows, drawings are
            // the site's own buttons.
            const drawn = pageAllowed && element.closest("svg")
            if (drawn && !tooSmall(drawn) && !element.closest("button, [role=button]") && !isSign(element, drawn, pageAllowed)) {
                const own = drawing(element)
                if (own) return own
            }
            // 4. A background picture on the element or a parent.
            for (const e of around(element, 4)) {
                const found = backgroundOf(e)
                if (found) return found
            }
            // 5. A picture or video under a layer on top of it.
            for (const e of [...underneath(element), covered(element)]) {
                const found = e && fromMedia(e, pageAllowed)
                if (found) return found
            }
            // 6. The only video in a box around the pointer, like a player with its controls.
            for (const e of around(element, 5)) {
                const videos = e.querySelectorAll("video")
                if (videos.length === 1) return fromVideo(videos[0], pageAllowed, true)
                if (videos.length > 1) break
                const frames = videos.length ? [] : [...e.querySelectorAll("iframe")].map(fromFrame).filter(Boolean)
                if (frames.length === 1) return frames[0]
                if (frames.length > 1) break
            }
            return pageAllowed ? drawingAt(element) : ""
        }

        // Web components keep their content in a shadow root, where :hover on the page only finds the
        // component itself. Goes to the element inside, and tries each component on the way out.
        function anywhere(element, pageAllowed) {
            for (let inner = element; inner && inner.shadowRoot;) {
                inner = [...inner.shadowRoot.querySelectorAll(":hover")].pop()
                if (inner) element = inner
            }
            while (element) {
                const found = generic(element, pageAllowed)
                if (found) return found
                element = element.getRootNode ? element.getRootNode().host : null
            }
            return ""
        }

        // Every picture on the page, in the order it has them, as plain file links. Icons, avatars and
        // drawings stay out. So do pictures the page hasn't put in yet: many pages do that on the way down.
        const LEAST = 100, MOST_PICTURES = 500
        function pictures() {
            const links = new Set(), shown = new Set()
            let length = 0
            const add = (link, picture) => {
                if (!link.startsWith("https:") || links.size >= MOST_PICTURES) return
                const bare = link.split("#")[0], own = (picture || link).split("#")[0]
                if (shown.has(own) || shown.has(bare)) return
                const entry = bare + (picture && own !== bare ? "#" + own : "")
                if (length + entry.length > MOST / 2) return
                length += entry.length
                shown.add(own).add(bare)
                links.add(entry)
            }
            // The picture a lazy page has yet to show, instead of the empty one in its place.
            const later = img => {
                if (img.naturalWidth >= 64) return ""
                const name = ["data-src", "data-original", "data-lazy-src", "data-lazy"].find(n => img.getAttribute(n))
                return name ? withPage(img.getAttribute(name)) : ""
            }
            const look = root => {
                for (const e of root.querySelectorAll("*")) {
                    if (e.shadowRoot) look(e.shadowRoot)
                    if (e.tagName === "IMG") {
                        const anchor = mediaLink(e.closest("a[href]")?.href)
                        const full = anchor && media(anchor) === "image" ? anchor : ""
                        // A small one in a link to the file itself is a thumbnail, not an icon.
                        // Before it is put in, a lazy one can be a dot.
                        if (tooSmall(e, full ? 40 : LEAST) && !(later(e) && tooSmall(e, 3))) continue
                        const picture = bestImage(e)
                        // The large set of links wins, unless all there is, is the empty one.
                        const best = !e.getAttribute("srcset") && !e.getAttribute("data-srcset") && later(e) || picture
                        if (best) add(full || best, best)
                    } else if (!/^(?:SCRIPT|STYLE|HEAD|META|LINK|SOURCE|VIDEO|AUDIO|IFRAME)$/i.test(e.tagName) && e.namespaceURI !== SVG) {
                        // Behind a line of text it is an icon, however long the line.
                        const box = e.getBoundingClientRect ? e.getBoundingClientRect() : {}
                        if (box.width && Math.min(box.width, box.height) < LEAST) continue
                        const found = backgroundOf(e)
                        if (found) add(found)
                    }
                }
            }
            const media = link => SOUND_FILE.test(new URL(link).pathname) || /\.(?:mp4|mov|webm|m4v)$/i.test(new URL(link).pathname)
                ? "other" : "image"
            look(document)
            return { title: document.title || "", links: [...links] }
        }
        if (wholePage === true) return pictures()

        const pageHost = location.hostname.toLowerCase().replace(PREFIX, "")
        const site = SITES.find(s => s.rules.some(r => full(r.host, pageHost)))
        // Known sites first. If they find nothing, the picture or video under the pointer. Only
        // unknown sites may fall back to the page for a video: on known sites that page isn't a post.
        const post = site && known(site)
        let found = post || anywhere(pointed, !site)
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
        flash(document, pointed, found)
        return found
    }

    // Outlines what was grabbed for half a second, so it is clear what the shortcut took. A layer
    // fixed on top of the page: it never moves anything or takes a click, and is removed after.
    // Picks the box around the pointer that mentions the post or file (its id, or the file name),
    // else the picture or video under the pointer, else the whole window when the page was taken.
    function flash(document, pointed, link) {
        try {
            const view = document.defaultView
            const root = document.documentElement
            if (!link || !view || !view.requestAnimationFrame || !root) return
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
                const media = pointed.closest("img, video, picture, audio, svg")
                target = visible(rect(media)) ? media : visible(rect(pointed)) ? pointed : null
            }

            const inset = 3, r = rect(target)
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

    if (/*WHOLE PAGE*/false) return "PAGE:" + JSON.stringify({ page: location.href, ...resolve(SITES, location, document, null, true) })
    const hovered = Array.from(document.querySelectorAll(":hover")).pop()
    return resolve(SITES, location, document, hovered)
})
if (typeof link === "string" && link.startsWith("PAGE:")) console.log("GRABBIT-" + link)
if (typeof link === "string" && /^(?:https:\/\/|data:image\/svg\+xml)/.test(link)) console.log("GRABBIT:" + link)
