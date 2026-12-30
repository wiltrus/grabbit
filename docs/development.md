# Development

## From source

```
git clone https://github.com/wiltrus/grabbit.git
cd grabbit
./install.sh
```

This builds Grabbit with Python, yt-dlp, gallery-dl and ffmpeg inside and puts it in `~/Applications`. It needs Xcode's command-line tools (`xcode-select --install`). The first time it also builds ffmpeg, which takes a few minutes. Run it again to update. Your settings are kept.

## Tests and builds

```
python3 -I -m unittest discover -s tests     # link rules, downloads with stand-ins, updates, extension build
python3 -I scripts/live-check.py --no-login  # real downloads into a temporary folder (needs Python 3.11+)
cd tests && npm install && npm test          # the pointer logic, on small fake pages
scripts/build-app.sh --no-tools              # quick build into build/Grabbit.app
scripts/build-app.sh                         # build with all tools bundled
scripts/clean-mac-check.sh                   # bundled tools with an empty home; LIVE=1 adds real downloads
scripts/check-engine.sh                      # the app's side of progress and Cancel, settings and history
scripts/check-update.sh                      # updates small stand-ins for Grabbit, from a stand-in for GitHub
scripts/check-start.sh                       # starts the built app with old, damaged and missing files, without showing it
scripts/check-shelf.sh                       # the window for all the pictures on a page, with a made-up page
scripts/check-sack.sh                        # the sack under the rabbit: what goes in, out and away, with a made-up mouse
scripts/preview/page/check.sh                # pictures from a page to the app, in Chrome without a window, and as Aside does it
scripts/render-previews.sh                   # every window and the menu-bar icon offscreen, and a check of the keys
scripts/readme-images.sh                     # the README's demo and pictures (needs ffmpeg)
scripts/newer-tools.py                    # which of the bundled tools have a newer version; --update takes them in
scripts/news.sh                              # the films in the window after an update (needs ffmpeg)
```

## Layout

| Path | What it is |
|---|---|
| `Sources/` | The Swift menu-bar app |
| `Host/` | `grabbit-host`, the small helper browsers start to talk to the app. Both sign what they say, see `Sources/SignedCenter.swift` |
| `extension/` | The browser extension. `scripts/build-extension.py` adds the rules from `capture.js` and `sites/` |
| `save.py` | The download engine. A build with the tools runs `save.pyc`, made from it, so a change to the one inside the app does nothing until you build again |
| `guard.py` | Runs inside yt-dlp and gallery-dl, and keeps them and ffmpeg away from the local network |
| `capture.js` | Finds the post under the pointer, also while the rabbit is pulled down, and all the pictures on a page. Shared by Aside and the extension |
| `sites/` | One file per site, see [adding a site](adding-a-site.md) |
| `.github/ISSUE_TEMPLATE/` | The forms behind Help in the menu. `Sources/Help.swift` fills them in, and the names have to match (`tests/test_help.py`). An email address for those without GitHub goes there too, in `Help.email` |
| `scripts/` | Build, release and notarization |

## Releases

After an update, a small window shows what is new, once: a short film, a title and one sentence for each new thing, at most three. Add it to the top of the list in `Sources/News.swift`, with the version it comes in, and draw the film in `scripts/news/<name>/main.swift`, with what is in `scripts/news/Film.swift`. The README and the text of a release show some of them as GIFs from `docs/images`, 720 pixels wide with 20 pictures a second. An update with nothing on the list only gets a notification, so leave fixes out. `scripts/release.sh` stops if the list has something for a later version, or if `extension/manifest.json` has another version than `VERSION`.

`scripts/release.sh` builds one DMG per processor type into `build/`. It needs the certificate below, and stops without it. The disk image's window is made by `scripts/dmg/`: `background.html` is the picture and `layout.py` places the icons, so change the two together. It never publishes anything. The exact versions of the bundled tools, with checksums, are in `scripts/tools.json`. A security fix in one of them reaches people only with a new Grabbit, so it lists those that have a newer version first. `scripts/newer-tools.py --update` writes them into the file.

Grabbit is signed with a certificate of its own, from `scripts/certificate.sh`. Point `GRABBIT_CERTIFICATE` at its folder, which is never in this repo. It isn't one from Apple, so the first opening is the same as without it. But macOS remembers what Grabbit may do from one version to the next, and a Grabbit that updates itself takes nothing signed with another one. `scripts/certificate.txt` has its fingerprint. A build from source without it works, but never updates itself. **Before moving to an Apple Developer ID**, one version has to come out that is signed with the old certificate and accepts both (`UpdateFiles.identity`).

From 1.0 on, Macs put a new version in place by themselves a day after it came out, unless that is turned off. To stop a bad one, delete the release or mark it as a pre-release within that day.

Upload all four files it makes: the two DMGs, `Grabbit-<version>.sha256`, which the update needs, and `Grabbit-<version>.count`. Each Mac fetches the last one once a week (`Sources/Count.swift`), so its number of downloads on GitHub is the number of Macs in use with that version. Without it nobody is counted, and nothing else happens.
