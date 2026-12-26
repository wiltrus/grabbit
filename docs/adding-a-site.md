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
| `download.methods` | Downloaders to try, in order: `gallery` (gallery-dl), `video` (yt-dlp), `direct` (plain file). Default: `gallery`, then `video`. |
| `download.sound` | `true` to also save sound, when a post holds no picture or video. |
| `download.videoArgs` | Extra yt-dlp arguments, for example a `--referer`. |
| `download.compatibleArgs` | Extra yt-dlp arguments used when Settings has "Compatible" quality. |
| `short` | Short links and share links that lead to a post, such as `pin.it/…`: a list of `{ "host": …, "url": … }`, matched like the rules below. Grabbit asks where they lead first, and then uses the rules. |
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

A `links` entry is a CSS selector, or `{ "sel": "...", "up": "a" }` to take the closest `a` around the match. Set `singleLinkInCard` to `true` to save only when the card holds exactly one post link (used for Instagram).

## Any other site
Sites without a file still work. When no site file matches the page, or a site's rules find nothing under the pointer, `capture.js` looks for, in order:

1. A link to a picture or video file (`.jpg`, `.png`, `.webp`, `.gif`, `.avif`, `.heic`, `.tif`, `.svg`, `.mp4`, `.mov`, `.webm`, `.m4v`), or to sound (`.mp3`, `.m4a`, `.wav`, `.aif`, `.flac`, `.ogg` and more).
2. A picture: the largest candidate in its `srcset` and its `<picture>` sources, else its own link. Icons and avatars under 64 px are skipped when their size is known, SVG drawings under 24 px.
3. A video: the file it plays. If it streams from a `blob:` link, the page instead, but only on sites without a file. See "Videos in pieces" below.
4. A sound player, or an SVG drawing that is part of the page.
5. A CSS background picture on the element or a few of its parents.
6. A picture or video under a layer on top of it, or the only video in a player around the pointer.
7. A drawing in a button, or the only one in the link or button under the pointer.

A playing video wins over its own still and over the arrow on its play button. An advertisement in front of a video gives the video behind it.

### Videos in pieces
Most news sites and video services play a list of small pieces (HLS or DASH). The link then carries the page, the length of the video, and every list the page has loaded or names: `#grabbit-from=<page>&grabbit-length=<seconds>&grabbit-stream=<list>…`. `save.py` picks the list that is as long as the video, so it isn't an advertisement or another video on the page, and falls back to yt-dlp on the page. Locked videos (DRM) and live broadcasts are left alone.

Two endings tell the extension to look further. `&grabbit-frame`: the pointer is on another site's player, so the same script runs inside that frame. `&grabbit-more`: the browser had forgotten what the page loaded, so the script runs once more as part of the page, where it can read what the player keeps.

With only a copied link, or in Safari, `save.py` tries yt-dlp first and then the one video the page names in its HTML.

Drawings in the page only count on sites without a file. They have no address, so `capture.js` writes the drawing itself into the link, as `data:image/svg+xml`, with its colours from the page's style sheet and the symbols and gradients it uses. Scripts are left out.

Otherwise nothing is saved. A found file gets the page added as `#grabbit-from=<page>`. Fragments never reach servers. `save.py` sends the page as the Referer, since many picture servers refuse downloads without it. When a picture sits in a link named like a file, the picture is added too, as `&grabbit-image=<link>`: some of those links lead to a page about the file, and then `save.py` saves the picture instead.

`save.py` tries the site files first. Any other https link is downloaded with curl if it is a picture or video file (by its name, or else by what the server says it is) and checked with `file` afterwards. Anything else goes to yt-dlp's generic extractor. Files are named `Web_` plus 16 characters of the link's SHA-256, so the same file is only saved once.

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
