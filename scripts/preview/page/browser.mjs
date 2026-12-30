// Checks the window to pick pictures from in a real browser that shows nothing, on made-up pages: the extension, the real
// grabbit-host and the app's own side of it (main.swift here). Run by check.sh.
//   node browser.mjs <page-check> <grabbit-host> <extension> <1 to 4: which part> [Firefox's program, or aside]
// 3 and 4 are with the real window over the page.
// aside is not the real one, which can't run without a window. It's Chrome, with a tool in place of Aside's that runs what
// it is given with the names a script has there.
import { spawn, execFileSync } from "node:child_process"
import { createServer, request } from "node:https"
import { createHash, createPublicKey } from "node:crypto"
import { connect, createServer as createLine } from "node:net"
import { createInterface } from "node:readline"
import { mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs"
import * as fs from "node:fs/promises"
import { tmpdir } from "node:os"
import path, { join } from "node:path"
import vm from "node:vm"
import { deflateSync, inflateSync } from "node:zlib"

const [checkProgram, hostProgram, extension, half, other] = process.argv.slice(2), aside = other === "aside", firefox = aside ? null : other, sleep = ms => new Promise(done => setTimeout(done, ms))
const home = mkdtempSync(join(tmpdir(), "grabbit-hylla-")), profile = join(home, "profile")
let wrong = 0
const check = (right, what, about = "") => { console.log((right ? "ok   " : "FAIL ") + what + (right ? "" : "  " + JSON.stringify(about).slice(0, 600))); if (!right) wrong++; return right }

// MARK: Pictures

const crcs = Array.from({ length: 256 }, (_, n) => { for (let k = 0; k < 8; k++) n = n & 1 ? 0xedb88320 ^ (n >>> 1) : n >>> 1; return n >>> 0 })
const crc = bytes => { let c = ~0; for (const b of bytes) c = crcs[(c ^ b) & 255] ^ (c >>> 8); return ~c >>> 0 }
const part = (name, body) => {
    const length = Buffer.alloc(4), sum = Buffer.alloc(4), all = Buffer.concat([Buffer.from(name), body])
    length.writeUInt32BE(body.length); sum.writeUInt32BE(crc(all))
    return Buffer.concat([length, all, sum])
}
/** A picture of one colour, or half of it clear. */
function png(width, height, [r, g, b], clear = false) {
    const row = Buffer.alloc(1 + width * 4), head = Buffer.alloc(13)
    for (let x = 0; x < width; x++) row.set([r, g, b, clear && x < width / 2 ? 0 : 255], 1 + x * 4)
    head.writeUInt32BE(width); head.writeUInt32BE(height, 4); head.set([8, 6, 0, 0, 0], 8)
    return Buffer.concat([Buffer.from("89504e470d0a1a0a", "hex"), part("IHDR", head), part("IDAT", deflateSync(Buffer.concat(Array(height).fill(row)))), part("IEND", Buffer.alloc(0))])
}
/** No two of 500 are alike. */
const colourOf = n => [n * 37 % 256, n * 91 % 256, 120 + (n >> 8) * 60]
/** The width of one of those, and its number, from the colour. */
function readPng(file) {
    const bytes = readFileSync(file), body = []
    for (let at = 8; at < bytes.length; at += 12 + bytes.readUInt32BE(at)) if (bytes.toString("latin1", at + 4, at + 8) === "IDAT") body.push(bytes.subarray(at + 8, at + 8 + bytes.readUInt32BE(at)))
    const colour = [...inflateSync(Buffer.concat(body)).subarray(1, 4)]
    return [bytes.readUInt32BE(16), Array.from({ length: 500 }, (_, n) => n).find(n => same(colourOf(n), colour))]
}
const gif = Buffer.from("47494638396178007800f00000ff000000ff0021ff0b4e45545343415045322e300301000000", "hex")
const svg = shape => `<svg xmlns="http://www.w3.org/2000/svg" ${shape}><rect width="100%" height="100%" fill="#0a0"/></svg>`

// MARK: The sites

// asked: how often each address was, and with which login. shop is where the pages are. cdn lets pages read its pictures,
// closed doesn't, member only shows them to those who are logged in, and picky only on the shop's own pages.
const asked = []
const site = createServer({ key: "", cert: "" }, answer)
function answer(question, reply) {
    const host = question.headers.host.split(":")[0], { pathname, searchParams } = new URL(question.url, "https://x")
    asked.push({ host, path: question.url, cookie: question.headers.cookie || "", referer: question.headers.referer || "" })
    const send = (type, body, more = {}, status = 200) => { reply.writeHead(status, { "content-type": type, ...more }); reply.end(body) }
    if (pages[pathname]) return send("text/html", "<!doctype html><meta charset=utf-8>" + pages[pathname].html, { "set-cookie": "who=me; Secure; SameSite=None; Path=/", ...pages[pathname].headers })
    if (pathname === "/login") return send("text/html", "<p>", { "set-cookie": "who=me; Secure; SameSite=None; Path=/" })
    if (host === "member.example" && !/who=me/.test(question.headers.cookie || "")) return send("text/html", "Log in", {}, 403)
    if (host === "picky.example" && !question.headers.referer) return send("text/html", "No", {}, 403)
    const more = { "cache-control": "max-age=600", ...(host === "cdn.example" && { "access-control-allow-origin": "*" }) }
    const [, width, height, name] = /^\/(\d+)by(\d+)\/(.+)$/.exec(pathname) || []
    if (/\.svg$/.test(name || pathname)) return send("image/svg+xml", svg(searchParams.get("shape") || 'viewBox="0 0 40 20"'), more)
    if (!width) return send("text/plain", "not here", {}, 404)
    const n = +(/\d+/.exec(name)?.[0] || 0), body = png(+width, +height, colourOf(n), /clear/.test(name))
    setTimeout(send, +(searchParams.get("wait") || 0), "image/png", body, more)
}
let port = 0
const at = (host, path) => `https://${host}.example:${port}${path}`
const pages = {}

function makePages() {
    const grid = "<style>body{margin:0}img{display:block;width:300px;height:200px;margin:10px}</style>"
    const img = (host, path, more = "") => `<img src="${at(host, path)}" ${more}>`
    pages["/kinds"] = { html: `<title>Kinds</title>${grid}
        ${img("cdn", "/900by600/1.png")}${img("shop", "/600by900/2.png")}${img("closed", "/900by600/3.png")}${img("member", "/900by600/4.png")}
        ${img("cdn", "/800by400/clear5.png")}${img("shop", "/6.svg")}${img("closed", "/7.svg")}${img("closed", "/8.svg?shape=" + encodeURIComponent('width="24" height="24"'))}
        ${img("cdn", "/404/9.png")}${img("closed", "/200by100/10.png")}
        <img src="${at("cdn", "/400by300/11.png")}" srcset="${at("cdn", "/400by300/11.png")} 400w, ${at("cdn", "/900by675/11large.png")} 3840w" sizes="10px">
        <img src="${at("cdn", "/700by500/12.png")}" srcset="${at("cdn", "/700by500/12.png")} 2000w" sizes="300px">
        <div style="width:300px;height:200px;background-image:url(${at("member", "/900by600/13.png")})"></div>
        <img data-src="${at("closed", "/900by600/14.png")}" style="width:300px;height:200px">
        <img data-src="https://192.168.1.77/secret15.png"><img data-src="https://printer.local/secret16.png">
        <img src="${at("closed", "/visit17?0")}" style="display:none">
        <div id="onetrust-consent-sdk" style="display:none"><img src="${at("closed", "/300by200/asks18.png")}"></div>` }
    // The same under the strictest rules a page can have.
    pages["/strict"] = { html: pages["/kinds"].html, headers: { "content-security-policy": "default-src 'none'; img-src https:; style-src 'unsafe-inline'; connect-src 'none'; script-src 'none'" } }
    // More of it on the way down, up to a number, and those that have been passed are taken away.
    const endless = (most, more = "") => `<title>Endless</title>${grid}<div id=all></div><script>
        let n = 0; const all = document.getElementById("all"), most = ${most}
        const add = () => { for (let i = 0; i < 8 && n < most; i++, n++) { const box = document.createElement("div"); box.style.height = "210px"; box.dataset.n = n; all.append(box) } show() }
        const show = () => { for (const box of all.children) { const r = box.getBoundingClientRect(), near = r.bottom > -400 && r.top < innerHeight + 400
            if (near && !box.firstChild) { const img = new Image(); img.loading = "lazy"; img.src = "${at("cdn", "/900by600/n")}" + box.dataset.n + ".png"; box.append(img) } else if (!near) box.replaceChildren() } }
        addEventListener("scroll", () => { show(); if (scrollY + innerHeight > document.documentElement.scrollHeight - 100) setTimeout(add, 700); ${more} })
        add()</script>` 
    pages["/endless"] = { html: endless(40, `history.replaceState(null, "", "/endless?at=" + Math.round(scrollY))`) }
    pages["/bar"] = { html: endless(100000, `if (!window.bar) { window.bar = document.createElement("div"); bar.style.height = "48px"; document.body.prepend(bar) }`) }
    pages["/forever"] = { html: endless(100000) }
    const list = (from, to) => Array.from({ length: to - from }, (_, i) => img("cdn", `/900by600/n${from + i}.png`, "loading=lazy")).join("")
    pages["/inside"] = { html: `<title>Inside</title><style>html,body{height:100%;overflow:hidden}main{height:100%;overflow-y:auto}nav{position:fixed;right:0;width:100px;height:100%;overflow:auto}</style>${grid}<nav><p style="height:90000px"></nav><main id=main>${list(0, 20)}</main>
        <script>const main = document.getElementById("main"); let more = 0; main.addEventListener("scroll", () => { if (!more && main.scrollTop > 2000) { more = 1; main.insertAdjacentHTML("beforeend", ${JSON.stringify(list(20, 24))}) } })</script>` }
    pages["/snap"] = { html: `<title>Snap</title><style>html{scroll-snap-type:y mandatory;scroll-behavior:smooth}section{height:100vh;scroll-snap-align:start}</style>${grid}${Array.from({ length: 5 }, (_, i) => `<section>${img("cdn", `/900by600/n${i}.png`, "loading=lazy")}</section>`).join("")}` }
    pages["/short"] = { html: `<title>Short</title>${grid}${img("cdn", "/900by600/1.png")}` }
    pages["/many"] = { html: `<title>Many</title>${grid}${list(0, 500).replaceAll("900by600", "450by300")}` }
    pages["/thumbs"] = { html: `<title>Thumbs</title>${grid}${[[1, "/1600by1067/n1.png"], [2, "/1600by1067/n2.png"], [3, "/gone/n3.png"]].map(([n, large]) => `<a href="${at("cdn", large)}">${img("cdn", `/300by200/n${n}.png`)}</a>`).join("")}` }
    pages["/one"] = { html: `<title>One</title>${grid}${img("cdn", "/1600by1200/n1.png")}` }
    pages["/wide"] = { html: `<title>Wide</title>${grid}${img("cdn", "/2400by700/n1.png")}${list(2, 14)}` }
    pages["/other"] = { html: `<title>Other</title>${grid}${list(50, 90)}` }
}

// MARK: The browsers

const env = { ...process.env, HOME: home, CFFIXED_USER_HOME: home }, started = []
process.on("exit", () => { for (const one of started) one.kill("SIGKILL") })  // Also when this stops halfway.
const manifest = more => JSON.stringify({ name: "no.wiltrus.grabbit", description: "Grabbit", path: hostProgram, type: "stdio", ...more })

async function chrome(tries = 2) {
    mkdirSync(join(profile, "NativeMessagingHosts"), { recursive: true })
    writeFileSync(join(profile, "NativeMessagingHosts/no.wiltrus.grabbit.json"), manifest({ allowed_origins: ["chrome-extension://dmhcohnnkblkdpkflpahappaelgnlgpi/"] }))
    const app = spawn("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", ["--headless=new", "--user-data-dir=" + profile, "--no-first-run", "--use-mock-keychain", "--mute-audio", "--window-size=1200,900",
        "--ignore-certificate-errors-spki-list=" + pin, "--host-resolver-rules=MAP *.example 127.0.0.1", "--remote-debugging-pipe", "--enable-unsafe-extension-debugging", "about:blank"], { stdio: ["ignore", "ignore", "ignore", "pipe", "pipe"], env })
    started.push(app)
    let count = 0, left = Buffer.alloc(0)
    const waiting = new Map()
    app.stdio[4].on("data", data => {
        left = Buffer.concat([left, data])
        for (let end; (end = left.indexOf(0)) >= 0; left = left.subarray(end + 1)) { const told = JSON.parse(left.subarray(0, end)); waiting.get(told.id)?.(told); waiting.delete(told.id) }
    })
    const send = (method, params = {}, sessionId) => new Promise(done => { waiting.set(++count, done); app.stdio[3].write(JSON.stringify({ id: count, method, params, sessionId }) + "\0") })
    const loaded = await Promise.race([send("Extensions.loadUnpacked", { path: extension }), sleep(20000)])
    // Now and then Chrome never gets as far as writing a file. It takes two seconds when it does.
    if (!loaded) { app.kill("SIGKILL"); if (tries > 1) return chrome(tries - 1); throw new Error("Chrome didn't start") }
    if (loaded.error) throw new Error(loaded.error.message)
    const tabs = new Map()
    let front = null
    const run = async (tab, code) => { const { result, error } = await send("Runtime.evaluate", { expression: code, awaitPromise: true, returnByValue: true }, tab.session); if (error || result.exceptionDetails) throw new Error(error?.message || result.exceptionDetails.text + " " + result.exceptionDetails.exception?.description); return result.result.value }
    return {
        name: "com.google.Chrome",
        async open(url) {  // In the same window, as a tab.
            const { targetId } = (await send("Target.createTarget", { url: "about:blank" })).result, tab = { targetId, session: (await send("Target.attachToTarget", { targetId, flatten: true })).result.sessionId }
            tabs.set(targetId, tab)
            await this.show(tab); await this.go(tab, url)
            return tab
        },
        tabs, front: () => front,
        go: async (tab, url) => { await send("Page.navigate", { url }, tab.session); await sleep(900) },
        show: tab => { front = tab; return send("Target.activateTarget", { targetId: tab.targetId }) },
        shut: tab => { tabs.delete(tab.targetId); return send("Target.closeTarget", { targetId: tab.targetId }) },
        run,
        wheel: (tab, by) => send("Input.dispatchMouseEvent", { type: "mouseWheel", x: 300, y: 300, deltaX: 0, deltaY: by }, tab.session),
        renew: () => send("Extensions.loadUnpacked", { path: extension }),
        quit() { tabs.clear(); app.kill(); return this.gone ??= new Promise(done => app.on("exit", done)) },
    }
}

async function gecko() {
    const hosts = join(home, "Library/Application Support/Mozilla/NativeMessagingHosts")
    mkdirSync(hosts, { recursive: true }); mkdirSync(profile, { recursive: true })
    writeFileSync(join(hosts, "no.wiltrus.grabbit.json"), manifest({ allowed_extensions: ["grabbit@wiltrus.no"] }))
    const door = 20000 + Math.floor(Math.random() * 20000), prefs = {
        "marionette.port": door, "network.dns.localDomains": "shop.example,cdn.example,closed.example,member.example,picky.example", "network.trr.mode": 5, "app.update.enabled": false, "app.normandy.enabled": false,
        "network.captive-portal-service.enabled": false, "network.connectivity-service.enabled": false, "toolkit.telemetry.enabled": false, "datareporting.policy.dataSubmissionEnabled": false, "datareporting.healthreport.uploadEnabled": false,
        "browser.safebrowsing.malware.enabled": false, "browser.safebrowsing.phishing.enabled": false, "browser.safebrowsing.downloads.enabled": false, "services.settings.server": "http://127.0.0.1:1/v1", "extensions.getAddons.cache.enabled": false,
        "extensions.systemAddon.update.enabled": false, "extensions.update.enabled": false, "browser.region.network.url": "", "browser.topsites.contile.enabled": false, "browser.newtabpage.enabled": false, "media.gmp-manager.url": "http://127.0.0.1:1/", "browser.shell.checkDefaultBrowser": false,
        "dom.push.connection.enabled": false, "browser.aboutwelcome.enabled": false, "messaging-system.askForFeedback": false, "network.cookie.cookieBehavior": 0, "browser.tabs.remote.separatePrivilegedMozillaWebContentProcess": false,
        // Whatever is left goes nowhere.
        "network.proxy.type": 1, "network.proxy.http": "127.0.0.1", "network.proxy.http_port": 1, "network.proxy.ssl": "127.0.0.1", "network.proxy.ssl_port": 1, "network.proxy.no_proxies_on": ".example", ...JSON.parse(process.env.PREFS || "{}"),
    }
    writeFileSync(join(profile, "user.js"), Object.entries(prefs).map(([name, value]) => `user_pref(${JSON.stringify(name)}, ${JSON.stringify(value)});`).join("\n"))
    const app = spawn(firefox, ["--headless", "--no-remote", "--marionette", "--profile", profile, "--width", "1200", "--height", "900"], { stdio: "ignore", env: { ...env, MOZ_CRASHREPORTER_DISABLE: "1", MOZ_REMOTE_ALLOW_SYSTEM_ACCESS: "1" } })
    started.push(app)
    let socket, left = Buffer.alloc(0), count = 0
    const waiting = new Map()
    for (let n = 0; n < 100 && !socket; n++) { await sleep(200); socket = await new Promise(done => { const one = connect(door, "127.0.0.1", () => done(one)); one.on("error", () => done(null)) }) }
    if (!socket) throw new Error("Firefox didn't start")
    socket.on("data", data => {
        left = Buffer.concat([left, data])
        for (let colon; (colon = left.indexOf(58)) > 0;) {
            const length = +left.subarray(0, colon)
            if (left.length < colon + 1 + length) return
            const told = JSON.parse(left.subarray(colon + 1, colon + 1 + length)); left = left.subarray(colon + 1 + length)
            if (told[0] === 1) { waiting.get(told[1])?.(told); waiting.delete(told[1]) }
        }
    })
    const send = (name, params = {}) => new Promise((done, failed) => {
        waiting.set(++count, ([, , error, result]) => error ? failed(new Error(name + ": " + error.message)) : done(result))
        const text = JSON.stringify([0, count, name, params]); socket.write(Buffer.byteLength(text) + ":" + text)
    })
    const { capabilities } = await send("WebDriver:NewSession", { acceptInsecureCerts: true })
    await send("Addon:Install", { path: extension, temporary: true })
    // Someone who sets it up is asked to allow it on all sites. This is that click.
    await send("Marionette:SetContext", { value: "chrome" })
    await send("WebDriver:ExecuteAsyncScript", { args: [], script: `const done = arguments[0]; const { ExtensionPermissions } = ChromeUtils.importESModule("resource://gre/modules/ExtensionPermissions.sys.mjs")
        ExtensionPermissions.add("grabbit@wiltrus.no", { permissions: [], origins: ["<all_urls>"] }, WebExtensionPolicy.getByID("grabbit@wiltrus.no").extension).then(() => done(1), e => done(String(e)))` })
    await send("Marionette:SetContext", { value: "content" })
    const to = tab => send("WebDriver:SwitchToWindow", { handle: tab, focus: false })
    return {
        name: "org.mozilla.firefox", old: parseInt(capabilities.browserVersion) < 129,
        async open(url) { const { handle } = await send("WebDriver:NewWindow", { type: "tab", focus: true }); await send("WebDriver:SwitchToWindow", { handle, focus: true }); await this.go(handle, url); return handle },
        go: async (tab, url) => { await to(tab); await send("WebDriver:Navigate", { url }); await sleep(900) },
        show: tab => send("WebDriver:SwitchToWindow", { handle: tab, focus: true }),
        shut: async tab => { await to(tab); await send("WebDriver:CloseWindow") },
        run: async (tab, code) => { await to(tab); return (await send("WebDriver:ExecuteScript", { script: `return (${code})`, args: [] })).value },
        quit: () => { app.kill(); return new Promise(done => app.on("exit", done)) },
    }
}

// Aside's tool: one line of JSON for each question, and the names that a script has there. Each line is a session of its own,
// with a folder for its files. Its own fetch isn't the page's.
const sessions = []
async function standIn(browser) {
    const fetch = (link, { credentials, redirect }) => new Promise((done, failed) => {
        const { host, pathname, search } = new URL(link)
        request({ host: "127.0.0.1", port, path: pathname + search, headers: { host, ...(credentials === "include" && { cookie: "who=me" }) }, rejectUnauthorized: false }, answer => {
            if (redirect === "error" && answer.headers.location) return failed(new TypeError("redirected"))
            const parts = []
            answer.on("data", part => parts.push(part)).on("end", () => done(new Response(Buffer.concat(parts), { status: answer.statusCode, headers: { "content-type": answer.headers["content-type"] } })))
        }).on("error", failed).end()
    })
    const inside = tab => ({ url: () => tab.url, frames: () => [null], evaluate: async (act, about) => browser.run(tab, `(${act})(${JSON.stringify(about) ?? ""})`) })
    const line = createLine(one => {
        const pwd = join(home, "session" + sessions.length), printed = []
        sessions.push(pwd); mkdirSync(pwd)
        const context = vm.createContext({ console: { log: text => printed.push(String(text)) }, Buffer, URL, AbortSignal, setTimeout, clearTimeout, sleep, fetch, fs, path, pwd,
            listBrowserTabs: async () => [...browser.tabs.keys()].map(targetId => ({ targetId, active: browser.front()?.targetId === targetId, focusedWindow: true })),
            attachBrowserTab: async id => inside(browser.tabs.get(id)), attachActiveBrowserTab: async () => inside(browser.front()) })
        one.on("error", () => {})
        createInterface({ input: one }).on("line", async text => {
            const { id, method, params } = JSON.parse(text)
            if (method !== "tools/call") return id && one.write(JSON.stringify({ jsonrpc: "2.0", id, result: {} }) + "\n")
            printed.length = 0
            const isError = await vm.runInContext(`(async () => {${params.arguments.code}\n})()`, context).then(() => false, error => { printed.push(error.stack); return true })
            // Aside cuts off what is longer.
            one.write(JSON.stringify({ jsonrpc: "2.0", id, result: { isError, content: [{ type: "text", text: printed.join("\n").slice(0, 32000) }] } }) + "\n")
        })
    })
    await new Promise(done => line.listen(join(home, "line"), done))
    line.unref()
    writeFileSync(join(home, "aside"), `#!/bin/sh\nexec /usr/bin/nc -U "${join(home, "line")}"\n`, { mode: 0o755 })
    const root = new URL("../../..", import.meta.url).pathname, sites = readdirSync(root + "sites").filter(name => name.endsWith(".json")).map(name => JSON.parse(readFileSync(root + "sites/" + name, "utf8")))
    writeFileSync(join(home, "capture.js"), readFileSync(root + "capture.js", "utf8").replace("/*SITES*/[]", () => JSON.stringify(sites)))
}

// MARK: The window

/** Has save.py save this. right: whether these are the files, numbered from 1, and how wide they are. */
async function saved(picked) {
    const program = spawn("python3", ["-I", "-B", new URL("save.py", import.meta.url).pathname, port], { env, stdio: ["pipe", "pipe", "inherit"] })
    program.stdin.end(JSON.stringify(picked))
    let said = ""
    for await (const part of program.stdout) said += part
    try {
        const answer = JSON.parse(said), sizes = answer.files.map(readPng), named = answer.files.map(file => +/^\d{3}/.exec(path.basename(file))?.[0])
        return { ...answer, sizes, right: (numbers, wide) => same(named, upTo(numbers.length + 1).slice(1)) && same(sizes.map(one => one[1]), numbers) && (!wide || same(sizes.map(one => one[0]), wide)) }
    } catch { return { right: () => false, said } }
}
const right = one => { const n = +/n(\d+)/.exec(one.entry)[1]; return colourOf(n).every((value, i) => Math.abs(value - one.colour[i]) < 12) }
const all = now => now.seen?.length > 0 && now.seen.every(one => one.is === "picture")
const until = async (enough, ms = 8000) => {
    for (let now, end = Date.now() + ms; ; await sleep(60)) if (enough(now = await ask("state")) || Date.now() > end) return now
}
const shows = ({ told, look, save, small }) => [told, look ?? "", save, small ?? ""].join(" | ")

async function withWindow(tab, list, endings) {
    const start = async (path, pick = "") => {
        if (path) await browser.go(tab, at("shop", path))
        await list()
        await ask("window")
        return pick ? ask("pick " + pick) : ask("state")
    }
    // Look for More, with two that are picked.
    const looks = async (path = "/forever") => {
        await start(path, "1 3")
        await ask("look")
        return until(now => now.pictures > 16)
    }
    const kept = now => same(now.picked, [1, 3]) && now.save === "Save 2"
    let now
    if (endings) return ends()

    // 500 of them, up and down as fast as it goes. Then all the way, and each has to be the right one.
    now = await start("/many")
    let began = Date.now()
    check(now.pictures === 500 && now.save === "Save All 500", "500 on the shelves", now.save)
    for (let n = 0; n < 120; n++) { tell("roll " + (n % 7 === 6 ? "end" : (n * 7919) % now.high)); waits.push(() => {}); await sleep(8) }
    now = await until(all)
    check(all(now) && now.seen.every(right), "all that can be seen come, after going up and down fast", now.seen)
    console.log(`     after ${Date.now() - began} ms`)
    const seen = new Set(), wrong = []
    began = Date.now()
    for (let y = 0; y < now.high; y += 400) {
        await ask("roll " + y)
        now = await until(all, 5000)
        for (const one of now.seen) { seen.add(one.place); if (one.is !== "picture" || !right(one)) wrong.push([one.place, one.is, one.colour]) }
    }
    check(seen.size === 500 && !wrong.length, "each of the 500 is shown, and is the right one", [seen.size, wrong])
    console.log(`     after ${Date.now() - began} ms, with ${now.memory} MB`)
    now = await ask("save")
    const every = await saved({ page: at("shop", "/many"), title: "Many", links: now.answer })
    check(every.right(upTo(500)), "all 500 are saved, in the order of the page", [every.message, every.files?.length])
    // The small one is on the shelf, and what it links to is saved.
    now = await start("/thumbs")
    now = await until(all)
    check(now.pictures === 3 && all(now), "small ones in a link to the large one", now.seen)
    now = await ask("save")
    const large = await saved({ page: at("shop", "/thumbs"), title: "Thumbs", links: now.answer })
    check(large.right([1, 2, 3], [1600, 1600, 300]), "the large ones are saved, and the small one where there is none", [large.message, large.sizes])

    // One alone fills the window, and a wide one gets two places.
    for (const path of ["/one", "/wide"]) {
        now = await start(path)
        now = await until(all)
        check(all(now) && now.seen[0].dots > 1.5, path + ": the large one is as sharp as the others", now.seen.map(one => one.dots))
        await ask("shut")
    }

    now = await looks()
    check(now.look === "Stop" && /^Looking… \d+ more$/.test(now.told) && kept(now), "on the way down", shows(now))
    await ask("look")
    now = await until(now => !now.looking)
    check(now.look === "Look for More" && /^Found \d+ more$/.test(now.told) && kept(now), "stopped", shows(now))
    await ask("roll end")
    now = await until(all)
    check(all(now) && now.seen.every(right), "the new ones come too", now.seen)
    // One of the first, one that came later, and in the wrong order.
    await ask(`pick ${now.pictures - 1} 0`)
    const last = now.pictures - 1
    now = await ask("save")
    check(!now.open && same(now.answer.map(entry => +/n(\d+)/.exec(entry)[1]), [0, 1, 3, last]), "saved are those that were picked, in the order of the page", now.answer)
    const page = at("shop", "/forever"), files = await saved({ page, title: "Endless", links: now.answer })
    check(files.right([0, 1, 3, last]) && /^Saved 4 pictures from shop\.example to Grabbit\/.+_Endless$/.test(files.message), "and those are the files", files)
    const again = await saved({ page, title: "Endless", links: [...now.answer, at("cdn", "/900by600/n77.png")] })
    check(again.right([0, 1, 3, last, 77]) && /^Saved 1 more picture /.test(again.message), "the same page again the same day: only the new one, after the others", again)
    await sleep(300)
    check(await browser.run(tab, "scrollY") === 0 && await browser.run(tab, "typeof grabbitShelf") === "undefined", "and the page is as it was")

    now = await start("/inside")
    await ask("look")
    now = await until(now => !now.looking, 20000)
    check(!now.look && now.told === "Found 4 more", "the bottom", shows(now))
    await ask("shut")

    // What someone sees after each way it can end.
    async function ends() {
    for (const [what, act, back, goesOn] of [
        ["another tab is opened", async () => { const other = await browser.open(at("shop", "/short")); return async () => { await browser.shut(other); await browser.show(tab); await sleep(500) } }, 0, true],
        ["someone scrolls the page", () => browser.wheel(tab, -300), 1, true],
        ["the page is loaded again", () => browser.go(tab, at("shop", "/forever")), 0, false],
        ["the page makes itself into another one", () => browser.run(tab, "history.pushState(null, '', '/elsewhere')"), 1, false],
        ["another page is opened there", () => browser.go(tab, at("shop", "/other")), 0, false],
        ["the extension is loaded again", () => browser.renew(), 0, false],
    ]) {
        if (!browser.wheel && what === "someone scrolls the page" || (aside || !browser.renew) && /extension/.test(what)) continue
        await looks()
        const after = await act(), since = Date.now()
        now = await until(now => !now.looking, 25000)
        const took = Date.now() - since
        check(!now.looking && /^Found \d+ more$/.test(now.told) && kept(now) && (now.look === "Look for More") === goesOn && took < (goesOn ? 20000 : 4000), what + ": it ends, and nothing that was picked is lost", shows(now) + ` after ${took} ms`)
        if (typeof after === "function") await after()
        await sleep(300)
        let place
        for (let n = 0; n < 50 && ((place = await browser.run(tab, "scrollY")) > 0) !== Boolean(back); n++) await sleep(100)
        check((place > 0) === Boolean(back), what + ": the page is where it should be", place)
        await ask("shut")
        if (/extension/.test(what)) await sleep(1500)
    }

    // With nothing found on the way, it has to say why, and not that this was all.
    now = await start("/forever")
    const other = await browser.open(at("shop", "/short"))
    await ask("look")
    now = await until(now => !now.looking, 9000)
    check(now.look === "Look for More" && now.told === "Let the page show behind this window", "a page that is hidden", shows(now))
    await browser.shut(other); await browser.show(tab); await sleep(300)
    await ask("look")
    now = await until(now => now.pictures > 16)
    check(now.pictures > 16, "and when it's in sight again, it goes on", shows(now))
    await ask("shut")
    now = await start("/forever")
    await browser.go(tab, at("shop", "/other"))
    await ask("look")
    now = await until(now => !now.looking, 9000)
    check(!now.look && now.told === "The page isn’t open any more", "a page that was left before that", shows(now))
    await ask("shut")

    // The browser quits.
    await looks()
    const since = Date.now()
    await browser.quit()
    now = await until(now => !now.looking, 25000)
    check(!now.look && /^Found/.test(now.told) && kept(now) && Date.now() - since < 4000, "the browser quits", shows(now) + ` after ${Date.now() - since} ms`)
    now = await ask("save")
    check(now.answer?.length === 2, "and what was picked can still be saved", now.answer)
    }
}

// MARK: The checks

const key = join(home, "key.pem"), cert = join(home, "cert.pem")
execFileSync("/usr/bin/openssl", ["req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", key, "-out", cert, "-days", "2", "-subj", "/CN=shop.example"], { stdio: "ignore" })
// Chrome keeps nothing from a site with a certificate it has to look past, so this one is right for it.
const pin = createHash("sha256").update(createPublicKey(readFileSync(cert)).export({ type: "spki", format: "der" })).digest("base64")
site.setSecureContext({ key: readFileSync(key), cert: readFileSync(cert) })
await new Promise(done => site.listen(0, "127.0.0.1", done))
port = site.address().port
makePages()

const appSide = spawn(checkProgram, [], { env, stdio: ["pipe", "pipe", "inherit"] })
started.push(appSide)
const heard = [], waits = []
createInterface({ input: appSide.stdout }).on("line", line => { const told = JSON.parse(line); waits.length ? waits.shift()(told) : heard.push(told) })
const tell = line => appSide.stdin.write(line + "\n"), hear = () => heard.length ? Promise.resolve(heard.shift()) : new Promise(done => waits.push(done))
const ask = line => { tell(line); return Promise.race([hear(), sleep(40000).then(() => ({ late: line }))]) }
const nameOf = ({ entry }) => entry.split("#")[0].split("/").pop(), numbers = list => list.map(one => +/n(\d+)/.exec(one.entry)?.[1]), upTo = n => Array.from({ length: n }, (_, i) => i)
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b)

await sleep(300)
const browser = await (firefox ? gecko() : chrome())
try {
    await sleep(1500)
    if (aside) await standIn(browser)
    const list = () => ask(aside ? "aside " + home : "pictures " + browser.name)
    let tab = await browser.open(at("member", "/login"))
    if (half === "1") {
    for (const kind of ["/kinds", "/strict"]) {
        await browser.go(tab, at("shop", kind))
        const before = await browser.run(tab, "document.documentElement.outerHTML")
        const { pictures, title, source, ...about } = await list()
        if (!check(Array.isArray(pictures) && title === "Kinds" && source, kind + ": the pictures, and somewhere to get small ones", { pictures, ...about }) && !Array.isArray(pictures)) break
        const sizes = Object.fromEntries(pictures.map(one => [nameOf(one).split("?")[0], one.size.join("x")]))
        check(sizes["1.png"] === "900x600" && sizes["2.png"] === "600x900" && sizes["10.png"] === "200x100" && sizes["12.png"] === "700x500", kind + ": the size of the file, and not what a srcset says", sizes)
        check(["6.svg", "7.svg", "11large.png", "13.png", "14.png"].every(name => sizes[name] === "0x0"), kind + ": no size when it isn't sure", sizes)
        check(!Object.keys(sizes).includes("visit17"), kind + ": not one that never came and never shows, which is how pages count visits", Object.keys(sizes))
        check(!Object.keys(sizes).includes("asks18.png"), kind + ": and not the logo in the box about cookies, which stays there unseen", Object.keys(sizes))
        // What a page could do to listen in.
        if (aside) await browser.run(tab, "grabbitShelf.file = () => { globalThis.seenFiles = true }")
        asked.length = 0
        const { missing, small, largest } = await ask("small"), gone = missing.map(entry => nameOf({ entry }))
        // A script of Aside's is one of the page's own, and the strict page lets those open nothing. A drawing needs that, and
        // one from another site needs the page to make it small.
        const strict = aside && kind === "/strict", lost = [...strict ? ["6.svg"] : [], ...aside ? ["7.svg", "8.svg"] : [], "9.png", "secret15.png", "secret16.png"]
        check(largest === 320 && gone.every(name => lost.includes(name.split("?")[0])) && gone.length >= 3, kind + ": small copies of all but one that isn't there and those on the local network", { gone, largest })
        const again = asked.filter(one => one.host === "cdn.example" && /\/(?:1|clear5|12)\.png/.test(one.path)).length + asked.filter(one => one.host === "shop.example").length
        // Old Firefox doesn't let the extension read what the page shows, and keeps one for each way to ask.
        if (!browser.old && !strict) check(again === 0, kind + ": nobody was asked again for what the browser had", asked)
        console.log(`     ${small.length} copies, the first after ${small[0]} ms, the last after ${small.at(-1)} ms`)
        if (aside) check(!(await browser.run(tab, "globalThis.seenFiles")), kind + ": the page never gets what it couldn't read")
        await ask("close")
        check(await browser.run(tab, "document.documentElement.outerHTML") === before, kind + ": nothing is changed in the page")
    }
    const { small, missing } = (await browser.go(tab, at("shop", "/short")), (await list()), await ask("scroll")).scroll === "nothing further down" ? await ask("small") : {}
    check(small?.length === 1 && missing.length === 0, "a page with nothing further down can't be scrolled")
    await ask("close")

    await browser.go(tab, at("shop", "/endless"))
    await browser.run(tab, "scrollTo({ top: 260, behavior: 'instant' })")
    let first = await list(), down = await ask("scroll")
    check(first.canScroll && same(numbers(down.all), upTo(40)), "every picture once and in order, also when the page takes away those it has passed", numbers(down.all || []))
    check(down.canScroll === false && Math.abs(await browser.run(tab, "scrollY") - 260) < 2, "the bottom is the end, and the page is where it was", await browser.run(tab, "scrollY"))
    down = await ask("small")
    check(down.missing.length === 0 && down.small.length === 40, "small copies of those that are gone from the page too", down)
    await ask("close")
    await browser.go(tab, at("shop", "/snap"))
    const start = await browser.run(tab, "scrollY")
    first = await list(); down = await ask("scroll")
    check(first.canScroll && down.all?.length === 5 && down.ms > 5000 && await browser.run(tab, "scrollY") === start, "one that jumps to the next part by itself", [down, start])
    await ask("close")
    } else if (half === "3" || half === "4") {
    await withWindow(tab, list, half === "4")
    } else {
    let down
    const looks = async () => {
        const found = await list()
        if (!found.canScroll) check(false, "the page is read, and goes on further down", found)
        tell("scroll")
    }
    await browser.go(tab, at("shop", "/forever"))
    await list(); down = await ask("scroll 3")
    const some = down.all.length
    check(down.canScroll && down.ms < 4500 && same(numbers(down.all), upTo(some)) && await browser.run(tab, "scrollY") === 0, "it stops when it's told to", down.ms)
    down = await ask("scroll 3")
    check(down.all.length > some && same(numbers(down.all), upTo(down.all.length)), "and goes on from there the next time", numbers(down.all))
    tell("scroll"); await sleep(1500)
    const next = await browser.open(at("shop", "/other"))
    down = await Promise.race([hear(), sleep(8000)])  // A tab behind only gets a moment each second.
    check(down?.canScroll === true, "it stops when someone opens another tab", down)
    await browser.shut(next); await browser.show(tab); await sleep(500)
    tell("scroll"); await sleep(1500)
    await browser.go(tab, at("shop", "/other"))
    down = await Promise.race([hear(), sleep(5000)])
    check(down?.canScroll === false && !numbers(down.all).some((n, i) => n !== i), "and when another page is opened there, without any of its pictures", down)
    down = await ask("small 3")
    check(down.missing?.length === 3, "nothing hangs when the page is gone", down)
    await ask("close")

    await browser.go(tab, at("shop", "/forever"))
    await looks(); await sleep(1500)
    await browser.run(tab, "history.pushState(null, '', '/elsewhere')")
    down = await Promise.race([hear(), sleep(5000)])
    check(down?.canScroll !== undefined && await browser.run(tab, "scrollY") > 0, "a page that makes itself into another one", down)
    await ask("close")

    await browser.go(tab, at("shop", "/forever"))
    await looks(); await sleep(1500)
    const another = await browser.open(at("shop", "/inside"))
    await Promise.race([hear(), sleep(8000)])
    await browser.show(tab); await sleep(300); tell("scroll"); await sleep(800); await browser.shut(tab)
    down = await Promise.race([hear(), sleep(5000)])
    check(down?.canScroll === false, "the tab is closed on the way", down)
    await ask("close"); tab = another; await browser.show(tab); await sleep(300)

    const first = await list(); down = await ask("scroll")
    check(first.canScroll && same(numbers(down.all), upTo(24)) && await browser.run(tab, "document.getElementById('main').scrollTop") === 0, "a page where only a part of it moves", [first.canScroll, numbers(down.all || [])])
    await ask("close")
    await browser.go(tab, at("shop", "/bar"))
    await list(); await ask("scroll 2")
    check(await browser.run(tab, "scrollY") === 0, "from the top it goes back to the top, also when the page has put something there", await browser.run(tab, "scrollY"))
    await ask("close")
    await browser.go(tab, at("shop", "/forever"))
    await looks(); await sleep(1200); await ask("close"); await sleep(900)
    const rest = await browser.run(tab, "scrollY"); await sleep(900)
    check(rest === await browser.run(tab, "scrollY") && heard.length === 0, "all of it stops when the window is closed", [rest, heard])
    }
    if (aside) { await sleep(1500); check(sessions.length > 2 && sessions.every(folder => !readdirSync(folder).length), "nothing is left in Aside's folders", sessions.map(folder => readdirSync(folder))) }
} catch (error) {
    check(false, "ran to the end", String(error.stack))
}
appSide.kill()
await browser.quit()
site.closeAllConnections(); site.close()
// Firefox makes folders for downloads and documents there, and macOS sees to it that nobody deletes one with such a name.
execFileSync("/bin/chmod", ["-N", ...readdirSync(home).map(name => join(home, name))])
rmSync(home, { recursive: true, force: true, maxRetries: 10, retryDelay: 200 })
process.exit(wrong ? 1 : 0)
