// Run locally by Aside when the hotkey is pressed.
// Prints GRABBIT:<link> for the post, picture or video under the pointer, or nothing if there is none.
//
// The sites come from the sites/*.json files. Grabbit puts them in place of /*SITES*/[] before
// the script runs. See docs/adding-a-site.md.
const tab = await attachActiveBrowserTab()
const link = await tab.evaluate(() => {
    const SITES = /*SITES*/[]

    // <core>
    // tests/capture.test.mjs runs everything between the core markers.
    function resolve(SITES, location, document, pointed) {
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
                if (m) return expand(rule.canonical, m)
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
        const MEDIA_FILE = /\.(?:jpe?g|png|webp|gif|avif|mp4|mov|webm|m4v)$/i
        const page = location.href.split("#")[0]

        // An https file link with the page added as #grabbit-from=. Fragments never reach servers.
        // save.py sends the page as the Referer, which many picture servers want.
        function withPage(href) {
            let u
            try { u = new URL(href, location.href) } catch (e) { return "" }
            if (u.protocol !== "https:") return ""  // Also skips data: and blob: links.
            u.hash = ""
            return u.href + "#grabbit-from=" + encodeURIComponent(page)
        }

        function mediaLink(href) {
            const found = withPage(href)
            return found && MEDIA_FILE.test(new URL(found).pathname) ? found : ""
        }

        // Icons and avatars. Without layout (and in tests) sizes are unknown, so only known sizes count.
        function tooSmall(element) {
            const box = element.getBoundingClientRect ? element.getBoundingClientRect() : {}
            const width = box.width || +element.getAttribute("width") || element.naturalWidth || 0
            const height = box.height || +element.getAttribute("height") || element.naturalHeight || 0
            const side = Math.max(width, height)
            return side > 0 && side < 64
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

        // The largest version of a picture: its own srcset, the <source>s of its <picture>, then the
        // link the browser shows and the ones lazy-loading scripts keep.
        function bestImage(img) {
            const sets = [img, ...(img.closest("picture")?.querySelectorAll("source") || [])]
                .flatMap(e => [...candidates(e.getAttribute("srcset")), ...candidates(e.getAttribute("data-srcset"))])
            const plain = [img.currentSrc, img.getAttribute("data-src"), img.getAttribute("data-original"), img.src]
                .map(url => ({ url, width: 0, density: 0 }))
            let best = null
            for (const c of [...sets, ...plain]) {
                if (!c.url || !withPage(c.url)) continue
                if (!best || (c.width || c.density) > (best.width || best.density)) best = c
            }
            if (!best || (best.width < 64 && tooSmall(img))) return ""
            return withPage(best.url)
        }

        // A file the video plays, or else the page, where yt-dlp may find it. Streams play from blob: links.
        function fromVideo(video, pageAllowed) {
            const src = video.currentSrc || video.src || video.querySelector("source[src]")?.src
            return withPage(src) || (pageAllowed ? location.href : "")
        }

        function backgroundOf(element) {
            const view = document.defaultView
            const style = view && view.getComputedStyle ? view.getComputedStyle(element) : element.style
            const m = /url\(\s*(['"]?)(.*?)\1\s*\)/.exec(style?.backgroundImage || "")
            return m && !tooSmall(element) ? withPage(m[2]) : ""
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
                if (!/^(?:IMG|VIDEO)$/.test(e.tagName)) return false
                const own = e.getBoundingClientRect()
                return own.width * own.height * 2 >= box.width * box.height
            })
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
            // 3. A video.
            const video = element.closest("video")
            if (video) return fromVideo(video, pageAllowed)
            // 4. A background picture on the element or a parent.
            for (const e of around(element, 4)) {
                const found = backgroundOf(e)
                if (found) return found
            }
            // 5. A picture or video under a layer on top of it.
            for (const e of underneath(element)) {
                const found = e.tagName === "IMG" ? bestImage(e) : fromVideo(e, pageAllowed)
                if (found) return found
            }
            // 6. The only video in a box around the pointer, like a player with its controls.
            for (const e of around(element, 5)) {
                const videos = e.querySelectorAll("video")
                if (videos.length === 1) return fromVideo(videos[0], pageAllowed)
                if (videos.length > 1) break
            }
            return ""
        }

        const pageHost = location.hostname.toLowerCase().replace(PREFIX, "")
        const site = SITES.find(s => s.rules.some(r => full(r.host, pageHost)))
        // Known sites first. If they find nothing, the picture or video under the pointer. Only
        // unknown sites may fall back to the page for a video: on known sites that page isn't a post.
        const post = site && known(site)
        let found = post || generic(pointed, !site)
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
                const media = pointed.closest("img, video, picture")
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

    const hovered = Array.from(document.querySelectorAll(":hover")).pop()
    return resolve(SITES, location, document, hovered)
})
if (typeof link === "string" && /^https:\/\//.test(link)) console.log("GRABBIT:" + link)
