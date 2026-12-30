# Licenses

## Grabbit

Copyright © 2026 Marcus Wilter. Grabbit's own code (the app, the browser extension, `save.py`, `capture.js` and the site files) is under the GNU General Public License, version 3, in `LICENSE`. The source is at https://github.com/wiltrus/grabbit.

These are not covered by that license, and all rights to them are reserved:

- the name Grabbit
- the rabbit logo, as in `assets/` and wherever it appears in the app, the pictures in `docs/images/` and the website
- the films about Grabbit, and their music and sounds

You may pass on Grabbit unchanged, with its name and logo. If you publish your own version, give it another name and another logo, and don't make it look like it comes from Grabbit. Saying that it is based on Grabbit is fine.

Versions up to and including 0.8.0 were released under the MIT License. Parts others contributed before the change came in under it too, so its text is at the end of this file.

## Third-party software

The Grabbit app from the DMG also carries the programs below. They run as separate programs that Grabbit starts, except mutagen, which `save.py` loads. Each keeps its own license, and none of them is changed. The exact versions and download addresses are in `scripts/tools.json`.

| Program | What Grabbit uses it for | License | Source |
|---|---|---|---|
| Python 3.12 (python-build-standalone) | Runs Grabbit's download engine | PSF License 2.0 and the licenses of the libraries it includes | https://github.com/astral-sh/python-build-standalone, https://www.python.org |
| yt-dlp | Downloads video | The Unlicense (public domain) | https://github.com/yt-dlp/yt-dlp |
| yt-dlp-ejs | Handles YouTube player scripts | Unlicense, MIT and ISC | https://github.com/yt-dlp/ejs |
| QuickJS-ng | Runs the YouTube scripts | MIT (see `Contents/Resources/QuickJS-LICENSE.txt`) | https://github.com/quickjs-ng/quickjs |
| gallery-dl | Downloads images and galleries | GNU GPL v2 | https://codeberg.org/mikf/gallery-dl |
| mutagen | Writes the title and the credit in videos and sounds | GNU GPL v2 or later | https://github.com/quodlibet/mutagen |
| requests, urllib3, idna, certifi, charset-normalizer | Used by gallery-dl | Apache 2.0, MIT, BSD-3-Clause, MPL 2.0, MIT | https://pypi.org |
| FFmpeg, with x264, dav1d and OpenSSL inside | Joins video and audio, converts VP9 to H.264 | GNU GPL v3 or later (x264 GPL v2 or later, dav1d BSD-2-Clause, OpenSSL Apache 2.0, see `Contents/Resources/FFmpeg-LICENSES.txt`) | https://ffmpeg.org/download.html#get-sources, https://code.videolan.org/videolan/x264, https://code.videolan.org/videolan/dav1d, https://github.com/openssl/openssl. Built by `scripts/fetch-tools.py` in the Grabbit repository, https://github.com/wiltrus/grabbit |

## GPL programs

gallery-dl, mutagen, FFmpeg and x264 are under the GNU General Public License. You may get their complete source code, for the exact versions in this app, from the addresses above. If an address stops working, open an issue in the Grabbit repository and the source will be provided for at least three years after the release that carried it.

The full license texts are at https://www.gnu.org/licenses/gpl-2.0.txt, https://www.gnu.org/licenses/gpl-3.0.txt, https://docs.python.org/3/license.html and in the folders of each package inside the app (`Contents/Resources/vendor`, `Contents/Resources/python`).

## The MIT License, for the parts named under Grabbit

```
MIT License

Copyright (c) 2026 Marcus Wilter

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
