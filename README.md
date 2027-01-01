<p align="center"><a href="https://wiltrus.github.io/grabbit/"><img src="assets/icon-1024.png" width="120" alt="Grabbit: a rabbit in a bandit mask running off with a file"></a></p>

<h1 align="center">Grabbit</h1>

<p align="center"><b>A free Mac app that downloads pictures, videos and sounds from any website.</b><br>
Point at it in your browser, press ⌃⌥S, and it's saved. macOS 13 and later.</p>

<p align="center"><a href="https://github.com/wiltrus/grabbit/releases/latest"><b>Download</b></a> &nbsp;·&nbsp; <a href="https://wiltrus.github.io/grabbit/"><b>Website</b></a> &nbsp;·&nbsp; <a href="docs/guide.md"><b>Guide</b></a></p>

https://github.com/user-attachments/assets/532b2388-da6c-4c20-9a81-769d2b383025

<p align="center">The crew does it in 86 seconds, with sound. <a href="https://wiltrus.github.io/grabbit/"><b>Try a grab yourself on the website.</b></a></p>

<p align="center"><b>New: Grabbit 1.0.</b> Paste a whole haul at once, pick the pictures you want from a page, and let the rabbit update itself. <a href="https://github.com/wiltrus/grabbit/releases/tag/v1.0.0"><b>See what's new</b></a></p>

## Two ways to grab

**Point and press ⌃⌥S.** The file lands in your Grabbit folder, and the rabbit gets a green check mark.

<p align="center"><img src="docs/images/demo.gif" width="640" alt="Point at a picture on a web page, press ⌃⌥S, and the picture lands in your Grabbit folder with a green check mark"></p>

**Or pull the rabbit down from the menu bar.** What it can take lights up under it. Let go, and it runs off with the file.

<p align="center"><img src="docs/images/pull.gif" width="640" alt="The rabbit is pulled down from the menu bar and let go on a picture. It runs off with it, and leaves a note that says IOU 1 picture"></p>

**Took a few in a row? Press ⌃⌥C** to copy them all, and paste them where you're working.

<p align="center"><img src="docs/images/copy.gif" width="640" alt="Four pictures on a web page are grabbed one after the other, and the rabbit in the menu bar gets a check mark for each. ⌃⌥C copies them all, and ⌘V puts all four in a chat at once"></p>

## What it takes

- **Pictures**, at the largest size Grabbit can find. SVG, HEIC and TIFF too. WebP is saved as JPEG or PNG, which every program opens.
- **Videos**, as H.264 MP4 that opens in Premiere and QuickTime.
- **Sounds**, with their name, as WAV when the site has one.
- **Whole posts**, with every picture of a carousel: Instagram, X/Twitter, Reddit, YouTube, Vimeo, Pinterest, Behance, TikTok, Facebook, LinkedIn, Threads, Bluesky, Mastodon, Flickr, Tumblr, Dribbble and ArtStation. Or only the picture you point at, if you choose that in Settings.
- **One picture from a video**, the one it shows when you press ⌃⌥⇧S.
- **Only the sound of a video**, when you press ⌃⌥⌘S. The title is in the file name.
- **All pictures on a page**, or just the ones you pick. See below.
- **The credit.** The photographer, the caption and a link to the page are written in the file, when the page has them. Both this and JPEG for WebP can be turned off in Settings.

**Want several pictures from one page?** Click the rabbit in the menu bar and choose **All Pictures…**. Click the ones you want, and only those are saved.

<p align="center"><img src="docs/images/all-pictures.gif" width="640" alt="A web page with six pictures. All Pictures… is chosen in the rabbit's menu, a window shows the six, three of them are clicked, and those three land in the Grabbit folder"></p>

Want it tidy? Turn on **Sort into folders** in Settings, under **Files**, and pictures, videos, sounds and graphics get a folder each.

Inside are [yt-dlp](https://github.com/yt-dlp/yt-dlp), [gallery-dl](https://codeberg.org/mikf/gallery-dl) and FFmpeg, so it also works as a yt-dlp GUI for Mac. No Terminal and no Homebrew, and download fixes arrive by themselves every week.

## How to

<p align="center"><img src="docs/images/one-trip.jpg" width="640" alt="A person in overalls and a rabbit balaclava pushes a wheelbarrow with a towering pile of colorful framed pictures"></p>

**Video**

- [Download YouTube videos](https://wiltrus.github.io/grabbit/youtube-video-downloader-mac/) and Shorts as MP4, up to 4K
- [Download a video from any website](https://wiltrus.github.io/grabbit/download-video-from-website-mac/), also when it's embedded in an article
- [Download TikTok videos](https://wiltrus.github.io/grabbit/tiktok-downloader-mac/) and photo slideshows
- [Download Twitter (X) videos and photos](https://wiltrus.github.io/grabbit/twitter-video-downloader-mac/)
- [Save a still frame from a video](https://wiltrus.github.io/grabbit/save-frame-from-video-mac/), without the play button on top

**Pictures**

- [Download Instagram reels and carousels](https://wiltrus.github.io/grabbit/instagram-downloader-mac/), every picture in one go
- [Download Pinterest images in full size](https://wiltrus.github.io/grabbit/pinterest-image-downloader-mac/), not the copy in the feed
- [Download Behance projects](https://wiltrus.github.io/grabbit/behance-image-downloader-mac/), all the images in order
- [Save all images from a website](https://wiltrus.github.io/grabbit/save-all-images-from-website-mac/) into one folder
- [Download an SVG from a website](https://wiltrus.github.io/grabbit/download-svg-from-website/), with its colors
- [Save an image when right-click won't](https://wiltrus.github.io/grabbit/right-click-disabled-save-image/)

**Coming from something else?** Here's Grabbit next to [Downie](https://wiltrus.github.io/grabbit/downie-alternative-mac/) and [yt-dlp in Terminal](https://wiltrus.github.io/grabbit/yt-dlp-gui-mac/), with what each does best.

## Get it

1. [Download Grabbit](https://github.com/wiltrus/grabbit/releases/latest). Pick **Apple silicon** if Apple menu → About This Mac shows an Apple chip, otherwise **Intel**.
2. Open the file, drag Grabbit onto **Applications**, then open Grabbit from Applications.
3. Your Mac stops it the first time, because Apple hasn't checked Grabbit. If you trust the download, this is how you get past it. The window you dragged Grabbit from shows the same three steps.
   - Click **Done** (or **OK**), even if **Move to Trash** is the blue one.
   - Double-click **Privacy & Security** in the window you dragged Grabbit from, and click **Open** if your Mac asks. Under **Security**, click **Open Anyway**.
   - Click **Open Anyway** (or **Open**) once more, and type your Mac password, or an administrator's if the Mac isn't yours.
4. Follow the short welcome: choose a folder and connect your browser.

| Browser | Setup |
|---|---|
| Chrome, Brave, Edge, Vivaldi, Opera, Dia, Comet | Once, in the welcome or under **Settings…** → **Browser** → **Set Up…** |
| Firefox | The same, again after each Firefox restart |
| Aside | None |
| Safari | None. Open the picture or video on its own first, then press ⌃⌥S |
| Any other app | None. Copy a link or a picture and choose **Save from Clipboard** |

## Good to know

- DRM-protected video can't be saved, and live streams only when the broadcast is over.
- Pictures and videos for sale are saved as you see them, with the watermark.
- Some posts need you to be logged in, like those from private accounts on Instagram. Turn on **Use login** in Settings, under **Browser**, and Grabbit borrows your browser's cookies while it downloads.
- In Safari you can't pull out one picture from a video or see all the pictures on a page. That needs one of the other browsers.
- Grabbit updates itself, a day after a new version came out and while you're away from your Mac. Turn that off in Settings, and you get a notification instead.
- The browser extension reads a page only when you ask it to take something, and what it finds stays on your Mac. When a site turns Grabbit away, your browser gets the file instead, logged in as you are there.
- Grabbit is for collecting references you're allowed to keep. Respect copyright and each site's terms, and don't republish other people's work without permission. You are responsible for what you download.

Something wrong, or an idea? Click the rabbit → **Help** → **Report a Bug…** or **Suggest an Idea…**.

[The guide](docs/guide.md) has the rest: finding your files again, every setting, what each site gives you, and how to uninstall.

## For developers

Build from source, tests, layout and releases: [docs/development.md](docs/development.md). Support for another site takes one small JSON file: [docs/adding-a-site.md](docs/adding-a-site.md).

## License

Copyright © 2026 Marcus Wilter. Grabbit's code is free software under the [GNU General Public License, version 3](LICENSE). You may use it, change it and pass it on. If you pass on a changed version, its code has to be open under the same license.

**The name Grabbit, the rabbit logo, the films, and their music and sounds are not covered by that license.** You may pass on Grabbit unchanged, with its name and logo. Your own version needs another name and another logo. Ask before you use the films, the music or the sounds.

Versions up to and including 0.8.0 were released under the MIT License. The download also carries Python, yt-dlp, gallery-dl, QuickJS-ng and FFmpeg under their own licenses, see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
