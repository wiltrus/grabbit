// Firefox has both namespaces. Its browser.* returns promises everywhere.
const ext = globalThis.browser ?? globalThis.chrome
const ALL_SITES = { origins: ["<all_urls>"] }
const status = document.getElementById("status")
const title = document.getElementById("title")
const detail = document.getElementById("detail")
const allow = document.getElementById("allow")
const retry = document.getElementById("retry")

function render(state) {
    allow.hidden = true
    if (state?.connected) {
        status.className = "status ok"
        title.textContent = "Connected to Grabbit"
        detail.textContent = "Point at a picture or video and press Grabbit's shortcut (⌃⌥S unless you changed it), " +
            "or pull the rabbit down from the menu bar and drop it there."
        retry.hidden = true
        return
    }
    status.className = "status bad"
    title.textContent = "Grabbit app not found"
    const missingHost = /not found|forbidden|native messaging host|no such native application/i.test(state?.error || "")
    detail.textContent = missingHost
        ? "Open the Grabbit app once. Then click Try again."
        : (state?.error || "Open the Grabbit app, then try again.")
    retry.hidden = false
}

// Firefox installs the extension without access to websites until you allow it.
function renderNoAccess() {
    status.className = "status bad"
    title.textContent = "Grabbit can't read pages yet"
    detail.textContent = "Allow it on all sites so it can see the post under your pointer. " +
        "It reads pages only while you use Grabbit."
    allow.hidden = false
    retry.hidden = true
}

async function refresh() {
    let access = true
    try { access = await ext.permissions.contains(ALL_SITES) } catch {}
    if (!access) return renderNoAccess()
    ext.runtime.sendMessage("status").then(render, () => render(null))
}

allow.addEventListener("click", () => {
    // Must be called straight from the click, or the browser refuses.
    ext.permissions.request(ALL_SITES).then(refresh, refresh)
})
retry.addEventListener("click", () => {
    title.textContent = "Connecting…"
    ext.runtime.sendMessage("reconnect").finally(() => setTimeout(refresh, 800))
})
refresh()
