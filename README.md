<p align="center"><a href="https://wiltrus.github.io/grabbit/"><img src="assets/icon-1024.png" width="120" alt="Grabbit: a rabbit in a bandit mask running off with a file"></a></p>

<h1 align="center">Grabbit</h1>

<p align="center"><b>Point at a picture, a video or a sound in your browser, press ⌃⌥S, and it's saved on your Mac.</b><br>
A free menu-bar app for macOS 13 and later.</p>

<p align="center"><a href="https://github.com/wiltrus/grabbit/releases/latest"><b>Download</b></a> &nbsp;·&nbsp; <a href="https://wiltrus.github.io/grabbit/"><b>Website</b></a> &nbsp;·&nbsp; <a href="docs/guide.md"><b>Guide</b></a></p>

https://github.com/user-attachments/assets/532b2388-da6c-4c20-9a81-769d2b383025

<p align="center">The crew does it in 86 seconds, with sound. <a href="https://wiltrus.github.io/grabbit/"><b>Try a grab yourself on the website.</b></a></p>

## Two ways to grab

**Point and press ⌃⌥S.** The file lands in your Grabbit folder, and the rabbit gets a green check mark.

<p align="center"><img src="docs/images/demo.gif" width="640" alt="Point at a picture on a web page, press ⌃⌥S, and the picture lands in your Grabbit folder with a green check mark"></p>

**Or pull the rabbit down from the menu bar.** What it can take lights up under it. Let go, and it runs off with the file.

<p align="center"><img src="docs/images/pull.gif" width="640" alt="The rabbit is pulled down from the menu bar and let go on a picture. It runs off with it, and leaves a note that says IOU 1 picture"></p>

## What it takes

- **Pictures**, at the largest size Grabbit can find. SVG, HEIC and TIFF too.
- **Videos**, as H.264 MP4 that opens in Premiere and QuickTime.
- **Sounds**, with their name, as WAV when the site has one.
- **Whole posts**, with every picture of a carousel: Instagram, X/Twitter, Reddit, YouTube, Vimeo, Pinterest, Behance, TikTok, Facebook, LinkedIn, Threads, Bluesky, Mastodon, Dribbble and ArtStation.
- **One picture from a video**, the one it shows when you press ⌃⌥⇧S.
- **All pictures on a page**, from the menu.

## Get it

1. [Download Grabbit](https://github.com/wiltrus/grabbit/releases/latest). Pick **Apple silicon** if Apple menu → About This Mac shows an Apple M-series chip, otherwise **Intel**.
2. Open the file, drag Grabbit onto **Applications**, then open Grabbit from Applications.
3. If your Mac says it can’t verify Grabbit, click **Done**. If you trust the download, go to System Settings → Privacy & Security, click **Open Anyway** next to Grabbit and confirm.
4. Follow the short welcome: choose a folder and connect your browser.

| Browser | Setup |
|---|---|
| Chrome, Arc, Brave, Edge, Vivaldi, Opera, Dia, Comet | Once, in the welcome or under **Settings…** → **Set Up…** |
| Firefox | The same, again after each Firefox restart |
| Aside | None |
| Safari | None. It takes the page in front, not what you point at |
| Any other app | None. Copy a link or a picture and choose **Save from Clipboard** |

## Good to know

- DRM-protected video can't be saved, and live streams only when the broadcast is over.
- Pictures and videos for sale are saved as you see them, with the watermark.
- Some posts need you to be logged in. Turn on **Use login** in Settings, and Grabbit borrows your browser's cookies while it downloads.
- The browser extension only talks to Grabbit on your Mac, and reads a page only when you ask it to take something.
- Grabbit is for collecting references you're allowed to keep. Respect copyright and each site's terms, and don't republish other people's work without permission. You are responsible for what you download.

[The guide](docs/guide.md) has the rest: finding your files again, every setting, what each site gives you, and how to uninstall.

## For developers

Build from source, tests, layout and releases: [docs/development.md](docs/development.md). Support for another site takes one small JSON file: [docs/adding-a-site.md](docs/adding-a-site.md).

## License

Copyright © 2026 Marcus Wilter. Grabbit's code is free software under the [GNU General Public License, version 3](LICENSE). You may use it, change it and pass it on. If you pass on a changed version, its code has to be open under the same license.

**The name Grabbit, the rabbit logo, the films, and their music and sounds are not covered by that license.** You may pass on Grabbit unchanged, with its name and logo. Your own version needs another name and another logo. Ask before you use the films, the music or the sounds.

Versions up to and including 0.8.0 were released under the MIT License. The download also carries Python, yt-dlp, gallery-dl, QuickJS-ng and FFmpeg under their own licenses, see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
