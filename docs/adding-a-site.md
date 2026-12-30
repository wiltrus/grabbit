# Adding a site

Every site is one JSON file in `sites/`. No code changes needed. Grabbit reads these files in two places:

- `capture.js` finds the post under the pointer (runs in the browser).
- `save.py` recognises the link and downloads it.

Both use the same rules, and `tests/urls.json` checks that they agree.

You can also put a file in `~/Library/Application Support/Grabbit/sites/` to add or replace a site on your own Mac without rebuilding. A file there with the same name as a bundled one replaces it.

## The file

```json
{
  "name": "Behance",
  "key": "Behance",
  "download": { "methods": ["gallery", "video"] },
  "rules": [
    {
      "host": "behance\\.net",
      "url": "/gallery/(\\d+)(?:/[^/]*)?/?",
      "id": "$1",
      "canonical": "https://www.behance.net/gallery/$1"
    }
  ],
  "capture": {
    "cards": ["[class*='ProjectCover']"],
    "links": ["a[href*='/gallery/']"]
  }
}
```

### Top level
| Field | Meaning |
|---|---|
| `name` | Shown in messages, like "Saved 1 from Behance". |
| `key` | Prefix of saved file names (`2026-12-21_Behance_123_01.jpg`). Also how Grabbit knows it already has a post. |
| `download.methods` | Downloaders to try, in order: `gallery` (gallery-dl), `video` (yt-dlp), `direct` (plain file), `page` (what the post's own page says, see below). Default: `gallery`, then `video`. |
| `download.page` | For the method `page`: which of the readers in `save.py` knows that page (`PAGES` there). A new reader is the one thing here that takes code. |
| `download.sound` | `true` to also save sound, when a post holds no picture or video. |
| `download.videoArgs` | Extra yt-dlp arguments, for example a `--referer`. |
| `download.compatibleArgs` | Extra yt-dlp arguments used when Settings has "Compatible" quality. |
| `download.soundArgs` | Extra yt-dlp arguments for **Save Sound**. TikTok lists the song a video uses as a sound of its own, without what is said in the video, so there Grabbit takes the sound out of the video. |
| `short` | Short links and share links that lead to a post, such as `pin.it/…`: a list of `{ "host": …, "url": … }`, matched like the rules below. Grabbit asks where they lead first, and then uses the rules. |
| `at` | How a link to the post says where in the video to start, with `$1` for the seconds: `&t=$1s` on YouTube. **Save Video Frame** saves that link with the picture. |
| `part` | The only pages at the address that are this site, as a pattern for the path, when the rest is something else: `"/sounds(?:/.*)?"` for BBC Sounds. |
| `several` | `true` when a post can hold several pictures. With **Save every picture in a post** off, only the one under the pointer is saved. Without this the site always gives the whole post. |
| `place` | How a link to the post says which one it is about, with the number as group 1: `[?&]img_index=(\\d+)` on Instagram. |
| `many` | Pages with many posts, such as a profile or a playlist: a list like `short`. When someone pastes one, Grabbit asks them to open the post they want instead of taking the first one. |

### `rules`
The first rule that matches wins. A link matches when `host` and `url` both match completely. The host has `www.`, `m.`, `mobile.`, `old.` and `new.` removed first. Only `https` links count.

| Field | Meaning |
|---|---|
| `host` | Regular expression for the host name. |
| `url` | Regular expression for the path. Groups are numbered from 1. |
| `query` | `true` to match the path plus `?query` (YouTube needs this). |
| `id` | The post's id, built from groups: `$1`, `$2` … `$0` is the whole matched path. |
| `canonical` | The clean link that is downloaded and saved as the source. `$h` is the host, for a site with many servers (Mastodon). |
| `videoUrl` | Optional. A different link to give yt-dlp. |
| `key` | Optional. Overrides the file-name prefix for this rule. |
| `method` | Optional. Use one method only, for this rule. |

Use only syntax that works in both Python and JavaScript: groups, `(?:…)`, `\w`, `\d`, character classes, `|`, `(?!…)`. No named groups.

### `capture` (the pointer)
When you press the shortcut, Grabbit looks at the page you're on, in this order:

1. A link right under the pointer.
2. The open page, if `preferCurrent` is `true` and it is a post.
3. The post container ("card") under the pointer. `cards` are CSS selectors for it. Inside the card, `cardAttribute` (an attribute holding the link) is tried, then each of `links`.
4. The open page.

A `links` entry is a CSS selector, or `{ "sel": "...", "up": "a" }` to take the closest `a` around the match. Set `singleLinkInCard` to `true` to save only when the card holds exactly one post link (used for Instagram). `slides` is the element around each picture of a carousel, for a site that moves them sideways with `translateX`: then its place in the post can be counted.

A `links` entry can also have `"attr"` with `"match"` and `"url"`, to build the link from an attribute: the first group of `match` goes into `url` as `$1`. With `"own": true` only links to the same host count, for blogs that also link to the posts they got from others.

Some sites need one of these too:

| Field | Meaning |
|---|---|
| `home` | For blogs with an address of their own. An entry like in `links`, for the element that says what the blog is called on the site. Its links are then read as if they were on that host (used for Tumblr). |
| `frame` | A regex for the address of a frame with a video from another site. Its first group is the link to the video, which is saved instead of the post. |
| `mediaPattern` | A regex for the site's own files. If the picture or video under the pointer matches, that file is saved, with the post as its source (used for Dribbble). |
| `larger` | A regex for pictures that are larger than what `save.py` gets to see. If the browser shows one, it goes along as `&grabbit-image=` (used for Flickr). |

## Any other site
Sites without a file still work. When no site file matches the page, or a site's rules find nothing under the pointer, `capture.js` looks for, in order:

1. A link to a picture or video file (`.jpg`, `.png`, `.webp`, `.gif`, `.avif`, `.heic`, `.tif`, `.svg`, `.mp4`, `.mov`, `.webm`, `.m4v`), or to sound (`.mp3`, `.m4a`, `.wav`, `.aif`, `.flac`, `.ogg` and more).
2. A picture: the largest candidate in its `srcset` and its `<picture>` sources, else its own link. Icons and avatars under 64 px are skipped when their size is known, SVG drawings under 24 px.
3. A video: the file it plays. If it streams from a `blob:` link, the page instead, but only on sites without a file. See "Videos in pieces" below.
4. A sound player, or an SVG drawing that is part of the page.
5. A CSS background picture on the element or a few of its parents.
6. A picture or video under a layer on top of it, or the only video in a player around the pointer.
7. The only sound in a small box around the pointer, like a sound effect with its name and a play button.
8. The picture of a card with a link over all of it, or a background further out.
9. A drawing in a button, or the only one in the link or button under the pointer.
10. What is painted on a canvas, like a chart or a map.

A playing video wins over its own still. So does the video a page tells search engines about, before anyone has pressed play. The arrow on a play button only counts when nothing is behind it. An advertisement in front of a video gives the video behind it. In a picture search (Google, Bing, DuckDuckGo) the picture itself is saved, from the page it is on.

Drawings in the page only count on sites without a file. They have no address, so `capture.js` writes the drawing itself into the link, as `data:image/svg+xml`, with its colours from the page's style sheet and the symbols and gradients it uses. Scripts are left out. What only the page has, from a `blob:` link or a canvas, goes along the same way.

Otherwise nothing is saved.

### What goes along with the link
A found file gets the page added as `#grabbit-from=<page>`, and after it what else `save.py` needs to know. Fragments never reach servers.

| Ending | Meaning |
|---|---|
| `&grabbit-picture` | It is a picture, though the link doesn't say so. The server isn't asked first. |
| `&grabbit-image=<link>` | The picture under the pointer, when it sits in a link named like a file, or is the still of a video. Saved if the link turns out to be a page, or has no video. |
| `&grabbit-file=<link>` | Another size or format of the same video. |
| `&grabbit-name=<text>` | What the page calls a sound, for the file name. |
| `&grabbit-length=`, `&grabbit-stream=` | A video in pieces, see below. |
| `&grabbit-at=<seconds>` | **Save Video Frame**: how far into the video the picture is. With `&grabbit-live` it is the time of day, `&grabbit-auto` means the player picks the quality, `&grabbit-late=<seconds>` that the page was busy and answered that long after the shortcut. |
| `&grabbit-locked` | The browser holds the key to the video (DRM). `save.py` gives the page a chance, since some players ask for a key they never use, and says that the video is locked if nothing is there. **Save Video Frame** says so at once. |
| `&grabbit-caption=`, `&grabbit-credit=`, `&grabbit-author=`, `&grabbit-rights=` | What the page says about the picture. `save.py` writes it in the file. |
| `&grabbit-consent` | A box that asks about cookies is in the way. The app says so, and saves nothing. |
| `&grabbit-heavy=<MB>` | Only the page has the file, and it is too large for the browser to hand over. `save.py` looks for it on the page, and says why if it isn't there. |
| `&grabbit-one=<number>` | The one of the post's pictures that is under the pointer, and its place if the page tells. The picture itself is in `&grabbit-image`, and `&grabbit-video` means it is a video. `save.py` only cares when **Save every picture in a post** is off. It lists the post, finds the picture by a name in its address that none of the others has, or else by its place, and downloads that one. If neither tells, it saves the picture under the pointer as from any other page. |
| `&grabbit-frame`, `&grabbit-more` | For the extension, which then looks further: inside the frame under the pointer, or once more as part of the page, where it can read what the player keeps. |

### Videos in pieces
Most news sites and video services play a list of small pieces (HLS or DASH). The link then carries the page, the length of the video, and every list the page has loaded or names: `#grabbit-from=<page>&grabbit-length=<seconds>&grabbit-stream=<list>…`. `save.py` picks the list that is as long as the video, so it isn't an advertisement or another video on the page, and falls back to yt-dlp on the page. Locked videos (DRM) and live broadcasts are left alone.

With only a copied link, or in Safari, `save.py` tries yt-dlp first and then the one video the page names in its HTML.

### The largest version
Pages show small copies. `save.py` knows two ways to a larger one:

- **Known** (`larger()`): how a picture host names its sizes, like `s-l1600` on eBay. Tried first, best first. Most are one line in `SIZED_BY_PATH`, or the host's name in `SIZED_BY_QUERY` if the original comes without the `?query`.
- **Guesses** (`perhaps_larger()`): what resizers have in common on any site, like `?w=640` or `/cdn-cgi/image/width=640/`. They are fetched together with the picture on the page, at most three. The largest wins only if it shows the same: `alike()` compares them as small grey squares, also when the page's copy is cut or turned.

To add a host, add its line and a link with the expected answer to `test_larger_picture_hosts` in `tests/test_sites.py`.

A video with several files gets the start of each read first, and the best one that Settings allows is saved. The Internet Archive's own file list says which one that is. Films in old formats (`.ogv`, `.avi`, `.wmv`, `.flv`, `.mpg` …) are converted to MP4. A `.flac` becomes a WAV, and an `.ogg` an M4A.

### How files are fetched
`save.py` tries the site files first. Any other https link is downloaded with curl if it is a picture, video or sound file (by its name, or else by what the server says it is) and checked with `file` afterwards. Anything else goes to yt-dlp's generic extractor. Files are named `Web_` plus 16 characters of the link's SHA-256, so the same file is only saved once.

curl asks like a browser on that page would. Servers on the page's own site get its address, and all others only which site it is. What is turned away gets one more try over HTTP/2. If a site still says no, the extension or Aside fetches the file in your browser, where you may be logged in, and hands it over. Wikimedia's servers want to know who asks, and get one picture at a time from a whole page.

Links to this Mac and the local network are refused, since a page decides which link Grabbit gets. yt-dlp and gallery-dl read pages on their own and go where those say, so `guard.py` runs inside them and refuses the same addresses, also for the ffmpeg that yt-dlp starts.

A site file is still worth writing when a site has posts: it saves the whole post (all pictures, the best video) instead of one file.

## Test it
1. Add cases to `tests/urls.json`: links that should match (with the expected `key` and `canonical`) and links that should not (`"key": null`).
2. If the pointer logic needs a card, add a small page to `tests/capture.test.mjs`.
3. Run:

```
python3 -I -m unittest discover -s tests
cd tests && npm install && npm test
```

Every site must have at least one case in `tests/urls.json`. The test fails otherwise.
