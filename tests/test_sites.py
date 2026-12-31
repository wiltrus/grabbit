"""Run with: python3 -m unittest discover -s tests"""
import base64
import contextlib
import importlib.util
import io
import json
import os
import re
import tempfile
import time
import unittest
from unittest import mock
from pathlib import Path
from urllib.parse import quote

HOME = tempfile.TemporaryDirectory(prefix="grabbit-home-")  # No test may find a login in a browser on this Mac.
os.environ["HOME"] = HOME.name
ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("save", ROOT / "save.py")
save = importlib.util.module_from_spec(spec)
spec.loader.exec_module(save)
CASES = json.loads((ROOT / "tests/urls.json").read_text())


class Sites(unittest.TestCase):
    def test_urls(self):
        for case in CASES:
            with self.subTest(url=case["url"]):
                post = save.parse(case["url"])
                if case["key"] is None:
                    self.assertIsNone(post)
                else:
                    self.assertIsNotNone(post)
                    self.assertEqual(post["key"], case["key"])
                    self.assertEqual(post["source"], case["canonical"])

    def test_canonical_links_are_recognised_again(self):
        for case in CASES:
            if case["key"] is None:
                continue
            with self.subTest(url=case["url"]):
                again = save.parse(case["canonical"])
                self.assertIsNotNone(again)
                self.assertEqual(again["key"], case["key"])
                self.assertEqual(again["source"], case["canonical"])

    def test_short_links_are_followed_first(self):
        for url in ("https://www.threads.net/t/Dg6dD0wkdD8", "https://www.threads.com/t/Dg6dD0wkdD8/", "https://www.tiktok.com/t/ZT8abc/",
                    "https://nb-no.facebook.com/share/p/1AbC/"):
            with self.subTest(url=url):
                self.assertTrue(save.is_short(url))

    def test_site_files(self):
        files = sorted((ROOT / "sites").glob("*.json"))
        self.assertTrue(files)
        for path in files:
            with self.subTest(site=path.name):
                site = json.loads(path.read_text())
                self.assertTrue(site["name"] and site["key"] and site["rules"])
                for rule in site["rules"]:
                    for field in ("host", "url", "id", "canonical"):
                        self.assertIn(field, rule)
                    re.compile(rule["host"])
                    re.compile(rule["url"])
                    self.assertIn(rule.get("method", "direct"), ("direct", "gallery", "video", "page"))
                download = site.get("download", {})
                methods = download.get("methods", []) + [r["method"] for r in site["rules"] if "method" in r]
                for method in methods:
                    self.assertIn(method, ("gallery", "video", "direct", "page"))
                if "page" in methods:
                    self.assertIn(download.get("page"), save.PAGES)
                for link in site.get("short", []) + site.get("many", []):
                    self.assertTrue(re.compile(link["host"]) and re.compile(link["url"]))
                capture = site.get("capture", {})
                for link in capture.get("links", []):
                    self.assertTrue(isinstance(link, str) or "sel" in link)
                    if isinstance(link, dict) and "attr" in link:
                        re.compile(link.get("match", "^(.+)$"))
                        self.assertTrue(link["url"].startswith(("https://", "/")))  # "/" is on the page's own site.

    def test_every_site_has_a_test_case(self):
        covered = {save.parse(c["url"])["site"]["name"] for c in CASES if c["key"]}
        self.assertEqual(covered, {s["name"] for s in save.SITES})

    def test_failure_reasons(self):
        cases = {
            "ERROR: This format is DRM protected": "drm",
            "ERROR: ffmpeg not found. Please install": "ffmpeg",
            "Sign in to confirm you're not a bot": "login",
            "Private video": "private",
            "HTTP Error 404: Not Found": "missing",
            "curl: (22) The requested URL returned error: 403": "refused",
            "HTTP Error 403: Forbidden. Please log in": "login",
            "video: 1 does not pass filter (!is_live), skipping ..": "live",
            "AbortExtraction: You've been blocked by network security.": "blocked",
            # A post with only text. Reddit's own address said so, and gallery-dl was then turned away.
            "Found no pictures or videos in this post\nYou've been blocked by network security.": "nomedia",
            "HTTP Error 429: Too Many Requests": "ratelimit",
            "ERROR: [youtube] a: Video unavailable. This content isn't available, try again later. The current session has been rate-limited by "
            "YouTube for up to an hour. It is recommended to use `-t sleep` to add a delay between video requests to avoid exceeding the rate limit.": "ratelimit",
            "ERROR: [youtube] a: Video unavailable. YouTube is requiring a captcha challenge before playback": "check",
            "curl: (22) The requested URL returned error: 522": "ratelimit",
            "Temporary failure in name resolution": "network",
            "curl: (6) Could not resolve host: example.com": "network",
            # What it says when a firewall is in the way, or a proxy that isn't running.
            "curl: (7) Failed to connect to example.com port 443 after 3 ms: Couldn't connect to server": "network",
            # What curl, yt-dlp and gallery-dl say when it ends in the middle of a file.
            "curl: (18) transfer closed with 726674 bytes remaining to read": "network",
            "ERROR: [download] Got error: 443634 bytes read, 1069779 more expected. Giving up after 1 retries": "network",
            "[downloader.http][warning] ('Connection broken: IncompleteRead(5 bytes read)', IncompleteRead(5 bytes read))": "network",
            "ERROR: [vimeo] 1: This request has been blocked due to its TLS fingerprint. Install a required impersonation dependency if possible, or else "
            "if you are okay with compromising your security/cookies, try replacing \"https:\" with \"http:\" in the input URL.": "refused",
            # Offline. Vimeo then goes on to gallery-dl, which doesn't know the site.
            "Failed to resolve 'player.vimeo.com' ([Errno 8] nodename nor servname provided, or not known)\n"
            "[gallery-dl][error] Unsupported URL 'https://vimeo.com/1'": "network",
            "curl: (56) Failure writing output to destination, passed 8192 returned 0": "full",
            "ERROR: unable to write data: [Errno 28] No space left on device": "full",
            "Found only sound": "sound",
            "ERROR: [youtube] x: Video unavailable. The uploader has not made this video available in your country": "geo",
            "ERROR: [x] 1: This video is not available from your location due to geo restriction": "geo",
            "ERROR: [generic] a: Unable to download webpage: HTTP Error 451: Forbidden (caused by <HTTPError 451: Forbidden>)": "geo",
            "curl: (22) The requested URL returned error: 451": "geo",
            "ERROR: [NRK] ABCD12345678: NRK har ikke rettigheter til å vise dette programmet utenfor Norge\n"
            "You might want to use a VPN or a proxy server (with --proxy) to workaround.": "geo",
            "[pinterest][error] NotFoundError: Requested pin could not be found\nERROR: Unsupported URL: https://www.pinterest.com/": "missing",
            "ERROR: [Imgur] 21yMxCS: 21yMxCS is not a video or animated image": "unsupported",
            "something else": "failed",
        }
        for text, reason in cases.items():
            with self.subTest(text=text):
                self.assertEqual(save.explain([text], [])[0], reason)
        self.assertEqual(save.explain([], ["yt-dlp"])[0], "tool")

    def test_what_the_site_says_is_passed_on(self):
        def says(text):
            return save.explain([text], [])
        self.assertEqual(says("ERROR: [NRK] ABCD12345678: NRK said: Kommer om 10 dager"), ("failed", "NRK says: Kommer om 10 dager."))
        self.assertEqual(says("WARNING: x\nERROR: [Coub] 1: Coub said: <b>Not</b>  ready.\nmore"), ("failed", "Coub says: Not ready."))
        self.assertEqual(says("ERROR: [x] 1: Site said: " + "very long " * 50)[1], "Site says: " + "very long " * 13 + "very long…")
        # A reason Grabbit knows comes first, with what to do about it.
        self.assertEqual(says("ERROR: [vk] 1: vk said: You have to log in")[0], "login")
        self.assertEqual(says("ERROR: nobody said: anything at all")[1], "nobody says: anything at all.")
        self.assertEqual(says("she said: hello")[1], "Could not download this post.")

    def test_every_reason_says_what_to_do(self):
        # Nothing helps against these.
        final = {"nosound", "nomedia", "hidden", "geo", "local", "toolarge", "sound", "filetype", "drm"}
        advice = re.compile(r"Try again|try again|[Pp]ick |[Cc]hoose |Check |Grab it |Point at |Download Grabbit")
        for reason, _, message in save.FAILURES:
            if reason not in final:
                with self.subTest(reason=reason, message=message):
                    self.assertRegex(message, advice)

    def test_the_name_of_the_save_folder_is_no_reason(self):
        with mock.patch.object(save, "ROOT", Path("/Users/a/Private/log in")):
            self.assertEqual(save.explain(["ERROR: broken: '/Users/a/Private/log in/.grabbit-1/v/1.mp4'"], [])[0], "failed")


if __name__ == "__main__":
    unittest.main()


class Cookies(unittest.TestCase):
    """The browser login is only used when the user picked a browser in Settings."""

    def commands(self, config):
        import tempfile
        post = save.parse("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
        post["methods"] = ["gallery", "video"]
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(save, "gallery_command", lambda: ["gallery-dl"]), \
                mock.patch.object(save, "tool", lambda name: name):
            commands, _ = save.build_commands(post, tmp, config)
            return [cmd() if callable(cmd) else cmd for cmd, _ in commands]

    def test_off_by_default(self):
        for config in ({}, {"cookiesFrom": ""}, {"cookiesFrom": None}, {"cookiesFrom": "netscape; rm -rf"}):
            for cmd in self.commands(config):
                self.assertFalse([a for a in cmd if a.startswith("--cookies")])

    def test_skipped_when_browser_is_missing(self):
        # Choosing a browser that isn't installed used to fail every download with "needs a login".
        with mock.patch.object(save, "has_cookies", lambda browser: False):
            for cmd in self.commands({"cookiesFrom": "chromium"}):
                self.assertFalse([a for a in cmd if a.startswith("--cookies")])

    def test_grabbit_reads_the_login_itself(self):
        # Never --cookies-from-browser: macOS can ask for the Keychain password then, and the downloaders are
        # stopped after 15 seconds without anything arriving. Read once, not once for each downloader.
        for browser in save.COOKIE_STORES:
            asked = []
            with self.subTest(browser), mock.patch.object(save, "has_cookies", lambda b: True), \
                    mock.patch.object(save, "only_one", lambda *a: save.nullcontext()), \
                    mock.patch.object(save, "site_cookies", lambda path, urls, b: asked.append(urls) or b + ".txt"):
                gallery, unasked, video = self.commands({"cookiesFrom": browser.capitalize()})
                self.assertFalse([a for a in unasked if a.startswith("--cookies")])  # YouTube, the quick way.
                commands = [gallery, video]
                for cmd in commands:
                    self.assertEqual(cmd[cmd.index("--cookies") + 1], browser + ".txt")
                    self.assertNotIn("--cookies-from-browser", cmd)
                    self.assertTrue(cmd[-1].startswith("https://"))  # The link is still the last argument.
                self.assertEqual(len(asked), 1)

    def test_every_choice_in_settings_can_be_read(self):
        source = (ROOT / "Sources/Settings.swift").read_text()
        choices = re.findall(r'\("[A-Z]\w+", "([a-z]+)", "', source)
        self.assertGreater(len(choices), 10)
        self.assertEqual(sorted(choices), sorted(save.COOKIE_STORES))

    def test_the_advice_names_the_setting(self):
        """Settings has a row called Browser too, with a button that adds the extension. That is no help here."""
        self.assertIn('row("Use login"', (ROOT / "Sources/Settings.swift").read_text())
        advice = [message for _, _, message in save.FAILURES if "you're logged in" in message]
        self.assertEqual(len(advice), 3)
        for message in advice:
            self.assertIn("under Browser → Use login in Grabbit's settings", message)
        for message in (message for _, _, message in save.FAILURES if "Settings" in message or "Use login" in message):
            self.assertIn("Browser → Use login", message)

    def test_advice_when_a_browser_is_picked_already(self):
        ask = lambda config, reason="login": save.login_advice(reason, "Pick a browser.", config, "Instagram")
        self.assertEqual(ask({}), "Pick a browser.")
        self.assertEqual(ask({"cookiesFrom": "chrome"}, "missing"), "Pick a browser.")
        with mock.patch.object(save, "has_cookies", lambda b: True):
            self.assertIn("even with your login from Chrome", ask({"cookiesFrom": "chrome"}))
            self.assertIn("Open it in Arc", ask({"cookiesFrom": "arc"}, "check"))
            self.assertIn("Check that you can see it in Chrome", ask({"cookiesFrom": "chrome"}, "private"))
        with mock.patch.object(save, "has_cookies", lambda b: False):
            self.assertIn("found no login in Chrome", ask({"cookiesFrom": "chrome"}))
            self.assertIn("Full Disk Access", ask({"cookiesFrom": "safari"}))

    def test_a_private_window_keeps_the_login_out(self):
        with tempfile.TemporaryDirectory() as home, mock.patch.object(save, "SUPPORT", Path(home)):
            saved = Path(home, "config.json")
            with mock.patch.dict(os.environ, {"GRABBIT_NO_LOGIN": "1"}):
                saved.write_text('{"cookiesFrom": "chrome"}')
                config = save.load_config()
                self.assertEqual(save.cookie_args(config, "https://www.instagram.com/p/x/"), [])
                self.assertIn("isn't used in a private window", save.login_advice("login", "Pick a browser.", config, "Instagram"))
                self.assertEqual(save.login_advice("missing", "Gone.", config, "Instagram"), "Gone.")
                saved.write_text('{"cookiesFrom": ""}')
                self.assertEqual(save.login_advice("login", "Pick a browser.", save.load_config(), "Instagram"), "Pick a browser.")
            saved.write_text('{"cookiesFrom": "chrome"}')
            self.assertEqual(save.load_config()["cookiesFrom"], "chrome")

    def test_instagram_401_means_login(self):
        text = "[instagram][error] HttpError: '401 Unauthorized' for 'https://www.instagram.com/api/v1/media/1/info/'"
        self.assertEqual(save.explain([text], [])[0], "login")

    def test_a_post_without_media_is_not_a_missing_post(self):
        # A tweet with only text, whose card links to a page that is gone: gallery-dl found the tweet.
        card = ["[twitter][info] No results for https://x.com/NatGeo/status/1",
                "ERROR: [generic] 2i7sJmZ: Unable to download webpage: HTTP Error 404: Not Found"]
        self.assertEqual(save.explain(card, [])[0], "nomedia")
        # A tweet that is gone says so itself, and yt-dlp's "No video could be found" must not hide it.
        gone = ["[twitter][error] 'Unavailable'", "ERROR: [twitter] 1: No video could be found in this tweet"]
        self.assertEqual(save.explain(gone, [])[0], "missing")
        # A login problem stays a login problem.
        self.assertEqual(save.explain(["No results for https://x.com/a", "HttpError: '401 Unauthorized'"], [])[0], "login")
        gone = "[tiktok][error] https://www.tiktok.com/@a/video/7: Requested post not available\n[tiktok][info] No results for https://www.tiktok.com/@a/video/7"
        self.assertEqual(save.explain([gone, "ERROR: [TikTok] 7: Your IP address is blocked from accessing this post"], [])[0], "missing")

    def test_letters_in_a_video_id_are_not_drm(self):
        text = "ERROR: [youtube] a1DrmXyz_90: Video unavailable"
        self.assertEqual(save.explain([text], [])[0], "missing")
        self.assertEqual(save.explain(["ERROR: [x] 1: This video is DRM protected"], [])[0], "drm")

    def test_only_this_sites_cookies(self):
        self.assertEqual(save.site_domain("https://www.instagram.com/p/x/"), "instagram.com")
        self.assertEqual(save.site_domain("https://www.bbc.co.uk/x"), "bbc.co.uk")
        # The page and the player in it, and nobody else.
        import http.cookiejar, tempfile, types

        def cookie(domain):
            return http.cookiejar.Cookie(0, "a", "1", None, False, domain, True, True, "/", True, True, None, False, None, None, {})

        class Jar(http.cookiejar.MozillaCookieJar):
            pass

        reader = types.SimpleNamespace(
            _get_chromium_based_browser_settings=None, CHROMIUM_BASED_BROWSERS=set(), YDLLogger=lambda: None,
            YoutubeDLCookieJar=Jar, extract_cookies_from_browser=lambda browser, logger: [
                cookie(d) for d in (".example.com", "www.example.com", ".player.net", ".notexample.com", ".bank.com")])
        # The browser's files can't be read the quick way here, so yt-dlp is asked.
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "vendor_with", lambda p: None), \
                mock.patch.object(save, "chromium_cookies", side_effect=OSError), \
                mock.patch.dict("sys.modules", {"yt_dlp": types.SimpleNamespace(cookies=reader)}):
            path = save.site_cookies(tmp + "/c.txt", ["https://www.example.com/a", "https://cdn.player.net/b"], "chrome")
            found = [line.split("\t")[0].removeprefix("#HttpOnly_") for line in Path(path).read_text().splitlines() if "\t" in line]
        self.assertEqual(sorted(found), [".example.com", ".player.net", "www.example.com"])

    def test_unreadable_cookies_are_not_a_login_problem(self):
        text = 'ERROR: could not find chromium cookies database in "/Users/x/Library/Application Support/Chromium"'
        self.assertEqual(save.explain([text], [])[0], "cookies")


class Extension(unittest.TestCase):
    """scripts/build-extension.py turns capture.js and sites/ into a loadable extension."""

    def test_build(self):
        import subprocess, sys, tempfile
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "extension"
            subprocess.run([sys.executable, "-I", str(ROOT / "scripts/build-extension.py"), str(out)],
                           check=True, capture_output=True)
            manifest = json.loads((out / "manifest.json").read_text())
            self.assertEqual(manifest["manifest_version"], 3)
            # Bumped by hand in both places for a release.
            self.assertEqual(manifest["version"], (ROOT / "VERSION").read_text().strip())
            self.assertIn("nativeMessaging", manifest["permissions"])
            core = (out / "generated/core.js").read_text()
            self.assertIn("function grabbitPick(SITES, outside, tell, at, now)", core)
            self.assertIn("function grabbitFollow(SITES, id)", core)
            self.assertIn("function resolve(", core)
            sites = (out / "generated/sites.js").read_text()
            names = {json.loads(p.read_text())["name"] for p in (ROOT / "sites").glob("*.json")}
            for name in names:
                self.assertIn(f'"name": "{name}"', sites)

    def test_a_release_stops_when_the_extension_has_another_version(self):
        import os, shutil, subprocess, tempfile
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("scripts/release.sh", "extension/manifest.json", "Sources/News.swift"):
                (Path(tmp) / name).parent.mkdir(exist_ok=True)
                shutil.copy(ROOT / name, Path(tmp) / name)
            version = (ROOT / "VERSION").read_text().strip()
            for version, certificate, said in (("99.10.0", tmp, "extension/manifest.json says"),
                                               (version, "", "Set GRABBIT_CERTIFICATE"), (version, tmp, "build-app.sh")):
                (Path(tmp) / "VERSION").write_text(version + "\n")
                run = subprocess.run(["/bin/zsh", "-f", str(Path(tmp) / "scripts/release.sh")], capture_output=True, text=True,
                                     env={**os.environ, "GRABBIT_CERTIFICATE": certificate})
                self.assertNotEqual(run.returncode, 0)  # There is nothing to build there.
                self.assertIn(said, run.stdout + run.stderr)

    def test_firefox_build(self):
        import subprocess, sys, tempfile, zipfile
        with tempfile.TemporaryDirectory() as tmp:
            out, xpi = Path(tmp) / "extension-firefox", Path(tmp) / "grabbit.xpi"
            subprocess.run([sys.executable, "-I", str(ROOT / "scripts/build-extension.py"), "--firefox",
                            "--xpi", str(xpi), str(out)], check=True, capture_output=True)
            manifest = json.loads((out / "manifest.json").read_text())
            chrome = json.loads((ROOT / "extension/manifest.json").read_text())
            self.assertEqual(manifest["manifest_version"], 3)
            self.assertEqual(manifest["version"], chrome["version"])
            self.assertEqual(manifest["permissions"], chrome["permissions"])
            self.assertEqual(manifest["host_permissions"], ["<all_urls>"])
            self.assertNotIn("key", manifest)
            self.assertNotIn("minimum_chrome_version", manifest)
            self.assertEqual(manifest["background"],
                             {"scripts": ["generated/core.js", "generated/sites.js", "background.js"]})
            for script in manifest["background"]["scripts"]:
                self.assertTrue((out / script).is_file(), script)
            gecko = manifest["browser_specific_settings"]["gecko"]
            self.assertEqual(gecko["id"], "grabbit@wiltrus.no")
            self.assertEqual(gecko["strict_min_version"], "128.0")
            self.assertEqual(gecko["data_collection_permissions"], {"required": ["none"]})
            # The app allows exactly this id in Firefox's host manifest.
            swift = (ROOT / "Sources/BrowserBridge.swift").read_text()
            self.assertIn(f'firefoxExtensionID = "{gecko["id"]}"', swift)
            with zipfile.ZipFile(xpi) as archive:
                names = set(archive.namelist())
                self.assertIn("manifest.json", names)
                self.assertIn("generated/core.js", names)
                self.assertEqual(json.loads(archive.read("manifest.json")), manifest)
            # The Chrome build is unchanged by the Firefox one.
            chrome_out = Path(tmp) / "extension"
            subprocess.run([sys.executable, "-I", str(ROOT / "scripts/build-extension.py"), str(chrome_out)],
                           check=True, capture_output=True)
            built = json.loads((chrome_out / "manifest.json").read_text())
            self.assertEqual(built["background"], {"service_worker": "background.js"})
            self.assertIn("key", built)
            self.assertNotIn("browser_specific_settings", built)

    def test_the_extension_has_the_version_of_the_app(self):
        # background.js reloads itself when its manifest and its code (from VERSION) differ.
        manifest = json.loads((ROOT / "extension/manifest.json").read_text())
        self.assertEqual(manifest["version"], (ROOT / "VERSION").read_text().strip())

    def test_extension_id_matches_key(self):
        import base64, hashlib
        key = json.loads((ROOT / "extension/manifest.json").read_text())["key"]
        digest = hashlib.sha256(base64.b64decode(key)).hexdigest()[:32]
        extension_id = digest.translate(str.maketrans("0123456789abcdef", "abcdefghijklmnop"))
        swift = (ROOT / "Sources/BrowserBridge.swift").read_text()
        self.assertIn(f'extensionID = "{extension_id}"', swift)


class Codec(unittest.TestCase):
    def test_compatible_formats(self):
        for url in ("https://x.com/NASA/status/123", "https://vimeo.com/1248920630"):
            with self.subTest(url=url), tempfile.TemporaryDirectory() as tmp, \
                    mock.patch.object(save, "ytdlp_command", return_value=["yt-dlp"]):
                post = save.parse(url)
                for quality in ("compatible", "best"):
                    commands, _ = save.build_commands(post, tmp, {"quality": quality})
                    video = next(cmd for cmd, sub in commands if sub == "v")
                    if quality == "compatible":
                        self.assertEqual(video[video.index("-S") + 1], "vcodec:h264,res:1080,acodec:m4a")
                    else:
                        self.assertNotIn("-S", video)

    def test_conversion(self):
        for codec in ("vp9", "av1", "h264"):
            with mock.patch.object(save, "video_codec", return_value=codec):
                self.assertEqual(save.needs_conversion(Path("clip.mp4")), codec != "h264")
        for old in ("a.ogv", "a.AVI", "a.wmv", "a.mpg"):  # No one asks what is in these.
            self.assertTrue(save.needs_conversion(Path(old)))
        for audio, expected in (("opus", "aac"), ("aac", "copy")):
            # The chip first, for reading too, and then for writing alone. When it says no, libx264 does it, and only what that
            # says counts.
            # With a small picture, libx264 is as quick, and makes a smaller file.
            for answers, encoders, size in (([0], ["h264_videotoolbox"], "1080x1920"), ([187, 187, 0], ["h264_videotoolbox", "h264_videotoolbox", "libx264"], "1280x720"),
                                            ([0], ["libx264"], "854x480")):
                with self.subTest(audio=audio, answers=answers, size=size), mock.patch.object(save.subprocess, "run") as run:
                    told = mock.Mock(stderr="  Stream #0:0: Video: vp9 (Profile 0) (vp09 / 0x39307076), yuv420p(tv, bt709), "
                                            f"{size}, 25 fps\n  Stream #0:1: Audio: {audio}, 48000 Hz")
                    run.side_effect = [told, *(mock.Mock(returncode=n) for n in answers)]
                    save.compatible_copy("clip.webm", "clip.mp4")
                    tries = run.call_args_list[1:]
                    self.assertEqual([cmd.args[0][cmd.args[0].index("-c:v") + 1] for cmd in tries], encoders)
                    self.assertEqual([cmd.kwargs["check"] for cmd in tries], [name == "libx264" for name in encoders])
                    for (cmd,), _ in tries:
                        self.assertEqual(cmd[cmd.index("-pix_fmt") + 1], "yuv420p")
                        self.assertEqual(cmd[cmd.index("-c:a") + 1], expected)
                        self.assertIn("-xerror", cmd)
                    run.side_effect = [told, mock.Mock(returncode=0)]
                    save.compatible_copy("clip.mpg", "clip.mp4")
                    self.assertNotIn("-xerror", run.call_args.args[0])  # A picture that can't be read is no reason to give up.
        for told, target, expected in (("vorbis, 44100 Hz, stereo, fltp", "a.m4a", "aac"), ("flac, 44100 Hz, stereo, s16", "a.wav", "pcm_s16le"),
                                       ("flac, 96000 Hz, stereo, s32 (24 bit)", "a.wav", "pcm_s24le")):
            with mock.patch.object(save.subprocess, "run") as run:
                run.return_value.stderr = "  Stream #0:0: Audio: " + told
                save.compatible_sound("a.x", target)
                cmd = run.call_args.args[0]
                self.assertEqual(cmd[cmd.index("-c:a") + 1], expected)

    def test_codec_from_ffmpeg(self):
        text = ("Input #0, matroska,webm, from 'a.webm':\n"
                "  Stream #0:0(eng): Video: vp9 (Profile 0), yuv420p(tv), 1920x1080, SAR 1:1, 25 fps\n"
                "  Stream #0:1(eng): Audio: opus, 48000 Hz, stereo, fltp\n")
        self.assertEqual(save.codec_from_ffmpeg(text), "vp9")
        self.assertEqual(save.codec_from_ffmpeg("  Stream #0:0[0x1](und): Video: h264 (High)"), "h264")
        self.assertEqual(save.codec_from_ffmpeg("  Stream #0:0: Audio: aac"), "")


class Generic(unittest.TestCase):
    """Links no site file knows: picture and video files, and pages for yt-dlp to try."""
    IMAGE = "https://cdn.example.net/photos/a.jpg"
    PAGE = "https://www.example.com/story?id=1"
    FROM = IMAGE + "#grabbit-from=https%3A%2F%2Fwww.example.com%2Fstory%3Fid%3D1"

    def test_split_page(self):
        self.assertEqual(save.split_page(self.FROM), (self.IMAGE, self.PAGE))
        self.assertEqual(save.split_page(self.IMAGE), (self.IMAGE, None))
        self.assertEqual(save.split_page(self.IMAGE + "#grabbit-from=javascript%3Aalert(1)"), (self.IMAGE, None))

    def test_parse_still_knows_only_site_files(self):
        self.assertIsNone(save.parse(self.FROM))
        # Known sites win, also with the page added.
        self.assertEqual(save.parse("https://i.redd.it/abc_123.jpg#grabbit-from=https%3A%2F%2Fx.com%2F")["key"],
                         "RedditImg_abc_123")

    def test_key_and_name(self):
        post = save.generic(self.FROM)
        key = "Web_" + __import__("hashlib").sha256(self.IMAGE.encode()).hexdigest()[:16]
        self.assertEqual(post["key"], key)
        self.assertEqual(save.generic(self.IMAGE)["key"], key)  # Same file, same key.
        self.assertEqual(post["site"]["name"], "example.com")  # The page, not the picture server.
        self.assertEqual(save.generic(self.IMAGE)["site"]["name"], "cdn.example.net")
        self.assertEqual(post["source"], self.PAGE)  # Where the file came from.
        self.assertEqual(save.generic(self.IMAGE)["source"], self.IMAGE)
        self.assertEqual(post["media"], self.IMAGE)
        self.assertEqual(post["referer"], self.PAGE)

    def test_methods(self):
        self.assertEqual(save.generic(self.FROM)["methods"], ["file"])
        self.assertEqual(save.generic("https://example.com/Clip.MP4")["methods"], ["file", "video"])
        self.assertEqual(save.generic(self.PAGE)["methods"], ["video"])
        self.assertEqual(save.generic("https://example.com/img?id=3", "image/jpeg")["methods"], ["file"])
        self.assertEqual(save.generic("https://example.com/v?id=3", "video/mp4")["methods"], ["file", "video"])
        self.assertEqual(save.generic(self.PAGE, "text/html")["methods"], ["video"])
        self.assertIsNone(save.generic("http://example.com/a.jpg"))
        self.assertIsNone(save.generic("ftp://example.com/a.jpg"))

    def test_generic_post_asks_the_server(self):
        old = save.content_type
        asked = []
        save.content_type = lambda url, referer=None: asked.append((url, referer)) or "image/png"
        try:
            self.assertEqual(save.generic_post("https://example.com/img?id=3")["methods"], ["file"])
            self.assertEqual(save.generic_post(self.FROM)["methods"], ["file"])
        finally:
            save.content_type = old
        self.assertEqual(asked, [("https://example.com/img?id=3", None)])  # Not for a .jpg.

    def test_content_type(self):
        from unittest import mock
        answers = iter(["405 text/html", "206 image/webp; charset=binary"])
        run = lambda cmd, **kw: mock.Mock(stdout=next(answers))
        with mock.patch.object(save.subprocess, "run", run):
            self.assertEqual(save.content_type(self.IMAGE), "image/webp")
        # A server that sends the first question to its front page, and then a real page.
        answers = iter(["200 text/html", "206 image/jpeg", "200 text/html", "200 text/html; charset=utf-8"])
        with mock.patch.object(save.subprocess, "run", run):
            self.assertEqual(save.content_type(self.IMAGE), "image/jpeg")
            self.assertEqual(save.content_type(self.IMAGE), "text/html")
        with mock.patch.object(save.subprocess, "run", lambda cmd, **kw: mock.Mock(stdout="404 text/html")):
            self.assertEqual(save.content_type(self.IMAGE), "")

    def commands(self, url, config=None):
        import tempfile
        old = save.ytdlp_command
        save.ytdlp_command = lambda: ["yt-dlp"]
        try:
            with tempfile.TemporaryDirectory() as tmp:
                post = save.generic(url)
                post["methods"] = ["file", "video"]
                commands, missing = save.build_commands(post, tmp, config or {})
        finally:
            save.ytdlp_command = old
        self.assertEqual(missing, [])
        return {sub: cmd for cmd, sub in commands}

    def test_commands_with_page(self):
        commands = self.commands(self.FROM)
        curl = commands["f"]
        self.assertEqual(curl[0], "/usr/bin/curl")
        self.assertIn("-fsSL", curl)
        self.assertEqual(curl[curl.index("--max-filesize") + 1], "2G")
        self.assertEqual(curl[curl.index("-e") + 1], "https://www.example.com/")  # Only the site, as in a browser.
        self.assertIn("Safari", curl[curl.index("-A") + 1])
        self.assertEqual(curl[-1], self.IMAGE)  # Without the fragment.
        ytdlp = commands["v"]
        self.assertEqual(ytdlp[ytdlp.index("--referer") + 1], "https://www.example.com/")
        self.assertIn("--playlist-items", ytdlp)
        # An mp4 before an avi, and an avi before nothing. Never the list of a film's parts.
        self.assertRegex(ytdlp[ytdlp.index("-f") + 1], r"^bv\*(\[ext!~='\^\(\?:mpd\|m3u8\|avi\|[^/]+\])\+ba/b\1/bv\*(\[ext!~='\^\(\?:mpd\|m3u8\)\$'\])\+ba/b\2$")
        self.assertEqual(ytdlp[-1], self.IMAGE)

    def test_commands_without_page(self):
        commands = self.commands(self.PAGE, {"quality": "best"})
        self.assertNotIn("-e", commands["f"])
        self.assertNotIn("--referer", commands["v"])
        self.assertNotIn("-S", commands["v"])
        self.assertEqual(commands["v"][-1], self.PAGE)
        self.assertIn("-S", self.commands(self.PAGE, {"quality": "compatible"})["v"])

    def test_name_by_type(self):
        import tempfile
        png = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "download").write_bytes(png)
            save.name_by_type(folder)
            self.assertEqual([p.name for p in folder.iterdir()], ["download.png"])
            (folder / "download.png").unlink()
            (folder / "download").write_text("<!doctype html><html><body>Forbidden</body></html>")
            save.name_by_type(folder)
            self.assertEqual(list(folder.iterdir()), [])

    def test_failure_reasons(self):
        self.assertEqual(save.explain(["curl: (63) Maximum file size exceeded"], [])[0], "toolarge")
        self.assertEqual(save.explain(["ERROR: Unsupported URL: https://example.com/"], [])[0], "unsupported")
        # The words in an address say nothing, unless that is where it was sent to log in.
        for word in ("cookies", "private-tour", "403", "deleted-scenes"):
            self.assertEqual(save.explain([f"ERROR: Unsupported URL: https://example.com/{word}"], [])[0], "unsupported", word)
        for login in ("https://example.com/login?next=1", "https://accounts.example.com/x", "https://example.com/wp-login.php"):
            self.assertEqual(save.explain([f"ERROR: Unsupported URL: {login}"], [])[0], "login", login)
        self.assertEqual(save.explain(["ERROR: [generic] HTTP Error 503: Service Unavailable"], [])[0], "ratelimit")
        self.assertEqual(save.explain(["WARNING: ffprobe not found\nERROR: Unsupported URL: https://example.com/"], [])[0], "unsupported")
        self.assertIn("--globoff", save.file_command("https://example.com/photo[1].jpg", None, "/nowhere"))

    def test_an_http_link_is_fetched_over_https(self):
        with mock.patch.object(save, "save_link", side_effect=lambda url: save.result(True, url)), \
                tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "ROOT", Path(tmp)):
            self.assertEqual(save.main("url", b"http://example.com/a.jpg")["message"], "https://example.com/a.jpg")
            self.assertFalse(save.main("url", b"http://a.com/ https://b.com/")["ok"])

    def test_only_the_open_page(self):
        """The app marks the address of the open page. The mark never goes further, and a page with
        nothing on it is explained instead of asking the user to point better."""
        seen = []
        answer = lambda ok, reason: lambda url: seen.append(url) or save.result(ok, "original", reason=reason)
        for link, ok, reason, expected in (
                ("https://x.com/home#grabbit-page", False, "unsupported", "page"),
                ("https://x.com/home#grabbit-page=extension", False, "failed", "page"),
                ("https://x.com/home#grabbit-page", False, "network", "network"),
                ("https://x.com/home#grabbit-page", True, None, None),
                ("https://x.com/home", False, "unsupported", "unsupported"),
                ("https://x.com/NASA/status/1#grabbit-page", False, "nomedia", "nomedia")):
            with self.subTest(link), mock.patch.object(save, "save_post", answer(ok, reason)):
                out = save.save_link(link)
                self.assertEqual(out["reason"], expected)
                self.assertEqual("extension" in out["message"], link.endswith("=extension"))
                # In Safari they may well point at a picture, and that can be opened too.
                self.assertEqual("Open the post, picture or video itself" in out["message"], expected == "page")
                # And there is a way to take it without. Only Safari has no better one.
                self.assertEqual("Copy Image Address" in out["message"], expected == "page" and not link.endswith("=extension"))
        self.assertFalse(any("grabbit" in url for url in seen))
        # The extension is there, but the page didn't answer it. The address is used only when it is a post.
        seen.clear()
        with mock.patch.object(save, "save_post", answer(True, None)):
            for page in ("https://example.com/article", "https://www.youtube.com/", "https://x.com/home"):
                with self.subTest(page):
                    out = save.save_link(page + "#grabbit-page=busy")
                    self.assertEqual((out["ok"], out["reason"], out["page"]), (False, "timeout", page))
            self.assertEqual(seen, [])
            for page in ("https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=5", "https://x.com/NASA/status/1"):
                self.assertTrue(save.save_link(page + "#grabbit-page=busy")["ok"])
            self.assertEqual(seen, ["https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=5", "https://x.com/NASA/status/1"])

    def test_too_large_for_the_browser(self):
        """A file only the page has, too large to hand over. The page may have it some other way. If not, that is why."""
        link = "https://chat.example/#/room#grabbit-from=https%3A%2F%2Fchat.example%2F&grabbit-length=8.00&grabbit-more&grabbit-heavy=135"
        for ok, reason, expected in ((True, None, None), (False, "unsupported", "toolarge"), (False, "login", "toolarge")):
            asks = {} if ok else {"ask": ["https://chat.example/#/room"]}
            with self.subTest(reason), mock.patch.object(save, "save_post", lambda url: {**save.result(ok, "original", reason=reason), **asks}):
                out = save.save_link(link)
                self.assertEqual((out["ok"], out["reason"], out.get("ask")), (ok, expected, None))
                self.assertEqual(out["message"], "original" if ok else "The file is 135 MB, and only the page has it. "
                                 "Use the page's own download button.")

    def test_a_locked_video(self):
        """The browser holds the key to it (DRM). Some players ask for a key they never use, so the page gets its chance."""
        page = "https://play.example/film/1"
        link = page + "#grabbit-from=https%3A%2F%2Fplay.example%2Ffilm%2F1&grabbit-locked"
        locked = "This video is DRM protected, so it can't be downloaded."
        for reason in (None, "unsupported", "failed", "nomedia", "login", "geo", "live", "timeout", "drm", "full", "toolarge", "tool", "ffmpeg", "network"):
            own = reason in (None, "full", "toolarge", "tool", "ffmpeg", "network")  # There was a video after all, or nobody could look.
            asks = {"ask": [page]} if reason == "login" else {}
            with self.subTest(reason), mock.patch.object(save, "save_post", lambda url: {**save.result(not reason, "original", reason=reason), **asks}):
                out = save.save_link(link)
                self.assertEqual((out["ok"], out["reason"], out["message"], out.get("ask")),
                                 (not reason, reason if own else "drm", "original" if own else locked, None))
                self.assertEqual(out["page"], None if own else page)
        # The browser isn't asked for the page as if it were a file, also when its address has more after a #.
        post = save.generic("https://play.example/#/film/1#grabbit-from=https%3A%2F%2Fplay.example%2F&grabbit-locked")
        self.assertEqual(post["methods"], ["video"])
        self.assertEqual(save.for_browser(post, "https://play.example/#/film/1#grabbit-from=https%3A%2F%2Fplay.example%2F&grabbit-locked"), [])
        # A picture opened on its own is its own page, and can be behind a login as well.
        for link in ("https://a.example/logo.svg", "https://a.example/logo"):
            url = link + "#grabbit-from=" + quote(link, safe="") + "&grabbit-picture"
            self.assertEqual(save.for_browser(save.generic(url), url)[-1:], [link])
            self.assertEqual(save.for_browser(save.generic(link + ".mp4"), link + ".mp4"), [])

    def test_a_page_with_many_videos(self):
        pages = {"https://www.youtube.com": ("", "/", "/@NASA", "/@NASA/videos", "/channel/UC1", "/playlist?list=PL1", "/results?search_query=x"),
                 "https://tv.nrk.no": ("", "/", "/serie/exit", "/serie/exit/sesong/2", "/serie/dagsrevyen/sesong/202612/", "/kategori/humor")}
        posts = ("https://www.instagram.com/nasa/?hl=en", "https://www.instagram.com/explore/tags/art/", "https://x.com/home", "https://x.com/NASA/media",
                 "https://www.tiktok.com/@nasa", "https://www.tiktok.com/", "https://vimeo.com/nasa", "https://vimeo.com/channels/staffpicks",
                 "https://www.behance.net/adobe", "https://www.pinterest.com/nasa/space/", "https://www.pinterest.com/nasa/space/moon/", "https://no.pinterest.com/search/pins/?q=x",
                 "https://www.bbc.co.uk/sounds", "https://www.bbc.co.uk/sounds/brand/p02nq0gn",
                 "https://www.facebook.com/NASA", "https://www.facebook.com/profile.php?id=1", "https://www.reddit.com/r/EarthPorn/top/",
                 "https://old.reddit.com/user/nasa", "https://bsky.app/profile/nytimes.com", "https://www.threads.com/@nasa",
                 "https://dribbble.com/shots/popular", "https://www.artstation.com/someone", "https://www.linkedin.com/company/nasa/posts/?feedView=all")
        with mock.patch.object(save, "download", side_effect=AssertionError("must not download")):
            for site, paths in pages.items():
                for path in paths:
                    with self.subTest(site + path):
                        self.assertIn("many videos", save.save_link(site + path)["message"])
            for link in posts:
                with self.subTest(link):
                    self.assertIn("many ", save.save_link(link)["message"])
        # Not a page that may hold one post, and never a post.
        for link in ("https://www.youtube.com/clip/Ugkx", "https://www.youtube.com/watch", "https://www.facebook.com/watch/", "https://www.facebook.com/video.php?v=1",
                     "https://vimeo.com/ondemand/film", "https://www.tiktok.com/@nasa/live",
                     "https://www.pinterest.com/pin/x/", "https://cdna.artstation.com/p/assets/a.jpg", "https://tv.nrk.no/direkte/nrk1",
                     *(case["canonical"] for case in CASES if case["key"])):
            with self.subTest(link):
                self.assertIsNone(save.listed(link, "many"))

    def test_copied_media_link_is_accepted(self):
        import tempfile
        old_download, old_root, old_local = save.download, save.ROOT, save.is_local
        save.download = lambda post: save.result(True, post["key"])
        save.is_local = lambda host: False  # No DNS lookups in tests.
        try:
            with tempfile.TemporaryDirectory() as tmp:
                save.ROOT = Path(tmp)
                answer = save.main("url", ("Look: " + self.IMAGE + ".").encode())
        finally:
            save.download, save.ROOT, save.is_local = old_download, old_root, old_local
        self.assertTrue(answer["ok"])
        self.assertTrue(answer["message"].startswith("Web_"))

    def test_servers_learn_no_more_than_from_a_browser(self):
        mail = "https://outlook.office.com/mail/inbox/id/AAQk?x=1"
        self.assertEqual(save.referrer(mail, "https://cdn.example.net/a.png"), "https://outlook.office.com/")
        self.assertEqual(save.referrer(mail, "https://outlook.office.com/a.png"), mail)
        self.assertEqual(save.referrer(mail, "https://outlook.office.com/a.png", "https://cdn.example.net/a.png"), "https://outlook.office.com/")
        self.assertEqual(save.referrer(mail, "https://outlook.office.com.example.net/a.png"), "https://outlook.office.com/")
        self.assertIsNone(save.referrer(None, "https://cdn.example.net/a.png"))

    def test_referer_has_no_line_break(self):
        # $ in a regex also matches before a final newline, which would go into the Referer header.
        self.assertEqual(save.split_page(self.IMAGE + "#grabbit-from=https%3A%2F%2Fa.com%2F%0A"), (self.IMAGE, None))

    def test_curl_stays_on_the_web(self):
        curl = self.commands(self.FROM)["f"]
        self.assertEqual(curl[curl.index("--proto") + 1], "=https")  # Counts for where it is sent on to as well.
        from unittest import mock
        seen = []
        with mock.patch.object(save.subprocess, "run", lambda cmd, **kw: seen.append(cmd) or mock.Mock(stdout="200 image/png")):
            save.content_type(self.IMAGE)
        self.assertEqual(seen[0][seen[0].index("--proto") + 1], "=https")


class Links(unittest.TestCase):
    """What main() does with the text it gets."""

    def link(self, text):
        import tempfile
        from unittest import mock
        got = []
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(save, "ROOT", Path(tmp)), \
                mock.patch.object(save, "save_link", lambda url: got.append(url) or save.result(True, "")):
            save.main("url", text.encode())
        return got[0]

    def test_trailing_punctuation(self):
        self.assertEqual(self.link("See https://example.com/a.jpg."), "https://example.com/a.jpg")
        self.assertEqual(self.link("(https://example.com/a.jpg)."), "https://example.com/a.jpg")
        for text in ("Se «https://example.com/a.jpg».", "“https://example.com/a.jpg”", "„https://example.com/a.jpg“", "‘https://example.com/a.jpg’", "https://example.com/a.jpg…"):
            self.assertEqual(self.link(text), "https://example.com/a.jpg", text)
        self.assertEqual(self.link("https://en.wikipedia.org/wiki/Jeopardy!"), "https://en.wikipedia.org/wiki/Jeopardy!")
        for own in ("https://example.com/«a»", "https://example.com/?q=“a”"):  # Opened in the link, and closed there.
            for text in (own, own + ".", f"«{own}»", f"“{own}”"):
                self.assertEqual(self.link(text), own, text)
        # A bracket that belongs to the link stays.
        wiki = "https://en.wikipedia.org/wiki/Mercury_(planet)"
        self.assertEqual(self.link(wiki), wiki)
        self.assertEqual(self.link("(" + wiki + ")"), wiki)
        page = "https://example.com/a.jpg#grabbit-from=" + "https%3A%2F%2Fen.wikipedia.org%2Fwiki%2FMercury_(planet)"
        self.assertEqual(self.link(page), page)
        # The full stop is the page's own. A link from capture.js is never part of a sentence.
        page = "https://example.com/a.jpg#grabbit-from=" + "https%3A%2F%2Fen.wikipedia.org%2Fwiki%2FApple_Inc."
        self.assertEqual(self.link(page), page)

    def follow(self, link, hops):
        """long_link() with a web where each address sends curl on to the next. Also what was asked for."""
        asked = []

        def curl(cmd, **kwargs):
            asked.append(cmd[-1])
            return mock.Mock(stdout=hops.get(cmd[-1], ""))

        with mock.patch.object(save.subprocess, "run", curl), mock.patch.object(save, "is_local", lambda host: host == "router"):
            return save.long_link(link), asked

    def test_short_links_lead_to_the_post(self):
        share = "https://www.instagram.com/share/p/BAKO-f_Mje"
        post = "https://www.instagram.com/p/DDwv5NgM0XU/?igsh=ZGUz"
        self.assertEqual(self.follow(share, {share: post}), (post, [share]))
        # Stops at the post. The next address could be a page that asks for a login.
        share, post = "https://www.facebook.com/share/p/15aELd8KgeK/", "https://www.facebook.com/permalink.php?story_fbid=pfbid0Gc&id=615"
        self.assertEqual(self.follow(share, {share: post, post: "https://www.facebook.com/login/"}), (post, [share]))
        # Over an address nobody knows.
        pin, on = "https://pin.it/3FjHo9YqN", "https://api.pinterest.com/url_shortener/3FjHo9YqN/redirect/"
        post = "https://www.pinterest.com/pin/172896073190938748/sent/?invite_code=1"
        self.assertEqual(self.follow(pin, {pin: on, on: post})[0], post)

    def test_a_short_link_that_leads_nowhere_stays(self):
        share = "https://vm.tiktok.com/ZM686Q4ER/"
        for hops in ({}, {share: "https://www.tiktok.com/?_r=1"}, {share: "https://router/"}, {share: "ftp://example.com/"},
                     {share: share}):
            with self.subTest(hops=hops):
                found, asked = self.follow(share, hops)
                self.assertEqual(found, share)
                self.assertLess(len(asked), 6)

    def test_other_links_are_not_asked_about(self):
        for link in ("https://www.instagram.com/p/ABC123/", "https://example.com/share/1", "https://www.facebook.com/NASA/posts/12"):
            self.assertEqual(self.follow(link, {}), (link, []))

    def test_keys_are_safe_file_names(self):
        site = {"name": "Loose", "key": "Loose", "rules": [
            {"host": "loose\\.example", "url": "/(.+)", "id": "$1", "canonical": "https://loose.example/$1"}]}
        old = save.SITES
        save.SITES = [site]
        try:
            post = save.parse("https://loose.example/../../evil/*?.jpg")
        finally:
            save.SITES = old
        self.assertNotIn("/", post["key"])
        self.assertNotIn("*", post["key"])
        self.assertNotIn(".", post["key"])
        self.assertTrue(post["key"].startswith("Loose_"))


class LocalNetwork(unittest.TestCase):
    """A page picks the link, so it must not make Grabbit fetch from this Mac or the local network."""

    def resolves(self, *addresses):
        from unittest import mock
        infos = [(socket_family(a), 1, 6, "", (a, 443)) for a in addresses]
        return mock.patch.object(save.socket, "getaddrinfo", lambda *a, **kw: infos)

    def test_names_and_addresses(self):
        for host in ("localhost", "LOCALHOST.", "app.localhost", "printer.local"):
            self.assertTrue(save.is_local(host), host)
        for address in ("127.0.0.1", "10.1.2.3", "172.20.0.1", "192.168.1.1", "169.254.169.254",
                        "0.0.0.0", "::1", "fd00::1", "fe80::1%en0", "::ffff:192.168.1.1"):
            with self.resolves(address):
                self.assertTrue(save.is_local("example.com"), address)
        # Public addresses, and the ones VPNs and proxies hand out for public sites.
        for address in ("93.184.216.34", "2606:2800:220:1::1", "198.18.0.5", "100.100.1.1"):
            with self.resolves(address):
                self.assertFalse(save.is_local("example.com"), address)
        with self.resolves("93.184.216.34", "127.0.0.1"):
            self.assertTrue(save.is_local("example.com"))
        # Old ways to write 127.0.0.1, as curl reads them. No lookup needed.
        with self.resolves("93.184.216.34"):
            for host in ("0177.0.0.1", "0x7f.1", "2130706433", "127.1"):
                self.assertTrue(save.is_local(host), host)
        self.assertFalse(save.is_local(None))
        self.assertFalse(save.is_local(""))

    def test_unknown_name_is_not_local(self):
        from unittest import mock
        def fail(*a, **kw):
            raise OSError("nodename nor servname provided")
        with mock.patch.object(save.socket, "getaddrinfo", fail):
            self.assertFalse(save.is_local("does-not-exist.example"))

    def test_local_links_are_refused_before_any_request(self):
        import tempfile
        from unittest import mock
        asked = []
        with tempfile.TemporaryDirectory() as tmp, self.resolves("192.168.1.1"), \
                mock.patch.object(save, "ROOT", Path(tmp)), \
                mock.patch.object(save, "content_type", lambda *a: asked.append(a) or ""), \
                mock.patch.object(save, "download", lambda post: asked.append(post) or save.result(True, "")):
            for link in ("https://router.example/admin.jpg#grabbit-from=https%3A%2F%2Fevil.example%2F",
                         "https://router.example/status"):
                answer = save.main("url", link.encode())
                self.assertFalse(answer["ok"])
                self.assertEqual(answer["reason"], "local")
        self.assertEqual(asked, [])

    def test_known_sites_are_not_looked_up(self):
        from unittest import mock
        with mock.patch.object(save, "is_local", lambda host: self.fail("looked up " + host)), \
                mock.patch.object(save, "download", lambda post: save.result(True, post["key"])):
            self.assertEqual(save.save_link("https://www.youtube.com/watch?v=dQw4w9WgXcQ")["message"], "YT_dQw4w9WgXcQ")


def socket_family(address):
    import socket
    return socket.AF_INET6 if ":" in address else socket.AF_INET


class Publishing(unittest.TestCase):
    """Saved files appear in the save folder whole, and never replace one that is there."""

    def test_hard_link(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            src, dest = Path(tmp) / "src.jpg", Path(tmp) / "dest.jpg"
            src.write_bytes(b"new")
            save.publish(src, dest)
            self.assertEqual(dest.read_bytes(), b"new")
            (Path(tmp) / "src2.jpg").write_bytes(b"other")
            save.publish(Path(tmp) / "src2.jpg", dest)
            self.assertEqual(dest.read_bytes(), b"new")

    def test_drive_without_hard_links(self):
        # exFAT drives and network shares: os.link fails with "Operation not supported".
        import errno, tempfile
        from unittest import mock
        def no_links(*a):
            raise OSError(errno.ENOTSUP, "Operation not supported")
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(save.os, "link", no_links):
            src, dest = Path(tmp) / "src.jpg", Path(tmp) / "dest.jpg"
            src.write_bytes(b"new")
            save.publish(src, dest)
            self.assertEqual(dest.read_bytes(), b"new")
            other = Path(tmp) / "other.jpg"
            other.write_bytes(b"other")
            save.publish(other, dest)
            self.assertEqual(dest.read_bytes(), b"new")  # Not replaced.
            # A pasted image, too.
            with mock.patch.object(save, "ROOT", Path(tmp)):
                answer = save.save_image(b"\x89PNG data")
            self.assertTrue(answer["ok"])
            saved = Path(answer["files"][0])
            self.assertEqual(saved.read_bytes(), b"\x89PNG data")
            self.assertEqual(saved.stat().st_mode & 0o777, 0o644)
            self.assertEqual([p.name for p in Path(tmp).glob(".image-*")], [])

    def test_missing_ffmpeg_keeps_the_video(self):
        from unittest import mock
        def missing(*a, **kw):
            raise FileNotFoundError(2, "No such file or directory: 'ffmpeg'")
        with mock.patch.object(save, "video_codec", missing):
            self.assertFalse(save.needs_conversion(Path("clip.mp4")))


class Stopping(unittest.TestCase):
    """When the app gives up on a run (SIGTERM), the downloaders stop too and nothing is left behind."""

    def test_sigterm_stops_downloader_and_cleans_up(self):
        import subprocess, sys, tempfile, textwrap, time
        with tempfile.TemporaryDirectory() as home:
            folder = Path(home) / "saved"
            script = textwrap.dedent(f"""
                import importlib.util, signal, sys
                spec = importlib.util.spec_from_file_location("save", {str(ROOT / "save.py")!r})
                save = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(save)
                save.ROOT = __import__("pathlib").Path({str(folder)!r})
                save.ROOT.mkdir()
                save.IDLE_SECONDS = 60
                post = save.generic("https://example.com/a.jpg")
                # A downloader that never finishes, and says where it runs.
                save.build_commands = lambda post, tmp, config: ([(["/bin/sh", "-c",
                    "echo $$ > pid; mkdir -p f; while :; do echo x >> f/download; sleep 0.1; done"], "f")], [])
                signal.signal(signal.SIGTERM, save.stop)
                try:
                    save.download(post)
                except save.Stopped:
                    print("stopped")
            """)
            proc = subprocess.Popen([sys.executable, "-I", "-c", script], stdout=subprocess.PIPE,
                                    text=True, env={"HOME": home, "PATH": "/usr/bin:/bin"})
            pid_files = []
            for _ in range(100):
                pid_files = list(folder.glob(".grabbit-*/pid")) if folder.exists() else []
                if pid_files and pid_files[0].read_text().strip():
                    break
                time.sleep(0.05)
            self.assertTrue(pid_files, "the downloader didn't start")
            child = int(pid_files[0].read_text())
            proc.terminate()
            out, _ = proc.communicate(timeout=10)
            self.assertEqual(out.strip(), "stopped")
            time.sleep(0.2)
            with self.assertRaises(ProcessLookupError):
                __import__("os").kill(child, 0)
            self.assertEqual(list(folder.iterdir()), [])


class Pictures(unittest.TestCase):
    def test_pinterest_thumbnail_tries_the_original_first(self):
        self.assertEqual(save.larger("https://i.pinimg.com/474x/65/78/d8/abc.jpg"),
                         ["https://i.pinimg.com/originals/65/78/d8/abc.jpg"])
        self.assertEqual(save.larger("https://i.pinimg.com/236x/aa/bb/cc/abc.jpg"),
                         ["https://i.pinimg.com/originals/aa/bb/cc/abc.jpg"])
        self.assertEqual(save.larger("https://example.com/474x/abc.jpg"), [])
        post = save.generic("https://i.pinimg.com/474x/65/78/d8/abc.jpg")
        with tempfile.TemporaryDirectory() as tmp:
            commands, _ = save.build_commands(post, tmp, {})
        self.assertEqual([c[-1] for c, _ in commands],
                         ["https://i.pinimg.com/originals/65/78/d8/abc.jpg",
                          "https://i.pinimg.com/474x/65/78/d8/abc.jpg"])

    def test_code_hosts_give_the_file_and_not_the_page_about_it(self):
        for page, file in (
                ("https://github.com/o/r/blob/main/docs/hero.gif", "https://github.com/o/r/raw/main/docs/hero.gif"),
                ("https://github.com/o/r/blob/main/a.png?raw=true", "https://github.com/o/r/raw/main/a.png"),
                ("https://gitlab.com/g/s/r/-/blob/main/a.png", "https://gitlab.com/g/s/r/-/raw/main/a.png"),
                ("https://codeberg.org/o/r/src/branch/main/a.png", "https://codeberg.org/o/r/raw/branch/main/a.png")):
            self.assertEqual(save.generic(page)["media"], file)
        for link in ("https://github.com/o/r/blob/main/save.py", "https://example.com/o/r/blob/main/a.gif"):
            self.assertEqual(save.file_behind(link), link)

    def test_the_picture_under_the_pointer_goes_along(self):
        link = "https://example.com/File:a.gif#grabbit-from=https%3A%2F%2Fexample.com%2Fp"
        shown = link + "&grabbit-image=https%3A%2F%2Fcdn.example.net%2Fa.gif%3Fx%3D1%26y%3D2"
        self.assertEqual(save.split_page(shown), save.split_page(link))
        with mock.patch.object(save, "is_local", return_value=False):
            self.assertEqual(save.shown_picture(shown), "https://cdn.example.net/a.gif?x=1&y=2")
        self.assertIsNone(save.shown_picture(link))
        for bad in ("https%3A%2F%2F192.168.1.1%2Fa.gif", "http%3A%2F%2Fexample.com%2Fa.gif", "file%3A%2F%2F%2Fa.gif"):
            self.assertIsNone(save.shown_picture(link + "&grabbit-image=" + bad))

    def test_a_preview_must_be_the_picture_the_link_names(self):
        self.assertTrue(save.same_picture("https://upload.wikimedia.org/thumb/3/30/Cat%2003.jpg/960px-Cat_03.jpg",
                                          "https://commons.wikimedia.org/wiki/File:Cat_03.jpg"))
        self.assertFalse(save.same_picture("https://opengraph.githubassets.com/9638/o/r", "https://a.com/o/r/hero.gif"))

    def test_page_about_a_picture_gives_its_picture(self):
        with tempfile.TemporaryDirectory() as tmp:
            page = Path(tmp) / "download"
            page.write_text('<html><head><meta property="og:image" content="/img/full.jpg?a=1&amp;b=2">')
            with mock.patch.object(save, "is_local", return_value=False):
                self.assertEqual(save.page_picture(page, "https://commons.wikimedia.org/wiki/File:X.jpg"),
                                 "https://commons.wikimedia.org/img/full.jpg?a=1&b=2")
            page.write_text('<meta content="https://cdn.example.com/p.png" name="twitter:image">')
            with mock.patch.object(save, "is_local", return_value=False):
                self.assertEqual(save.page_picture(page, "https://example.com/"), "https://cdn.example.com/p.png")
            page.write_text('<meta property="og:image" content="http://insecure.example.com/p.png">')
            self.assertIsNone(save.page_picture(page, "https://example.com/"))
            page.write_text('<meta property="og:image" content="https://192.168.1.1/p.png">')
            self.assertIsNone(save.page_picture(page, "https://example.com/"))
            page.write_text("<p>no picture</p>")
            self.assertIsNone(save.page_picture(page, "https://example.com/"))


class MoreSites(unittest.TestCase):
    """TikTok, Facebook, LinkedIn, Threads, Dribbble and ArtStation."""

    def test_methods_per_link(self):
        cases = {
            "https://www.tiktok.com/@nasa/video/7720719284049022221": ["video", "gallery"],
            "https://www.tiktok.com/@nasa/photo/7720374260904037646": ["gallery"],
            "https://vm.tiktok.com/ZMabc123/": ["video", "gallery"],
            "https://www.facebook.com/reel/1167305395752889": ["video"],
            "https://www.facebook.com/watch/?v=452499129200583": ["video"],
            "https://www.facebook.com/photo/?fbid=1726643318831037": ["gallery"],
            "https://www.facebook.com/NASA/posts/pfbid02Z98C4": ["gallery", "video"],
            "https://www.linkedin.com/feed/update/urn:li:activity:7539091194685865985/": ["page", "video"],
            "https://www.threads.com/@nasa/post/DgqUeutEh_9": ["page"],
            "https://www.instagram.com/p/DgqSvVqn29N/": ["gallery", "page", "video"],
            "https://dribbble.com/shots/27998324": ["page"],
            "https://www.artstation.com/artwork/XaG1Aa": ["gallery"],
        }
        for url, methods in cases.items():
            with self.subTest(url=url):
                self.assertEqual(save.parse(url)["methods"], methods)

    def test_linkedin_slug_with_dash_in_suffix(self):
        post = save.parse("https://www.linkedin.com/posts/a_fun-activity-ideas-activity-7539710996236374017-7-d_")
        self.assertEqual(post["key"], "LinkedIn_7539710996236374017")

    def test_larger_artstation(self):
        base = "https://cdnb.artstation.com/p/assets/images/images/105/033/351/20261221071347/{}/tooth-wu-1.jpg?1797858827"
        self.assertEqual(save.larger(base.format("small_square")),
                         [base.format("8k"), base.format("4k"), base.format("large")])
        self.assertEqual(save.larger(base.format("4k")), [base.format("8k")])
        self.assertEqual(save.larger(base.format("8k")), [])
        plain = "https://cdna.artstation.com/p/assets/images/images/012/345/678/medium/a.png"
        self.assertEqual(save.larger(plain), [plain.replace("/medium/", "/8k/"), plain.replace("/medium/", "/4k/"),
                                              plain.replace("/medium/", "/large/")])
        # Covers are cropped thumbnails of their own, with no larger sizes.
        self.assertEqual(save.larger("https://cdnb.artstation.com/p/assets/covers/images/105/024/095/small_square/x.jpg"), [])

    def test_larger_stills_type_and_figures(self):
        film = "https://assets.mubicdn.net/images/film/198/image-"
        for size in ("w448", "w1504_overlaid", "w856_two_one"):
            self.assertEqual(save.larger(f"{film}{size}.jpg?1745489495"), [film + "original.jpg"])
        self.assertEqual(save.larger(film + "original.jpg"), [])
        type_ = "https://assets.fontsinuse.com/static/use-media-items/226/225468/"
        for size in ("thumb/69b5d770/@2x/", "thumb/69b5d770/", "upto-700xauto/69b5d770/@2x/"):
            self.assertEqual(save.larger(type_ + size + "a%20b.jpeg"), [type_ + "full-1000x1000/69b5d770/a%20b.jpeg"])
        self.assertEqual(save.larger(type_ + "full-1000x1000/69b5d770/a.jpeg"), [])
        figure = "springer-static/image/art%3A10.1038%2Fs41586-021-03819-2/MediaObjects/41586_2021_3819_Fig1_HTML.png"
        for path in (figure, "nature-cms/uploads/cms/pages/2913/a.jpg", "magazine-assets/d41586-026-03321-7/a.jpg"):
            self.assertEqual(save.larger(f"https://media.springernature.com/w735h400/{path}?as=webp"),
                             [f"https://media.springernature.com/{size}/{path}" for size in ("original", "full")])
        self.assertEqual(save.larger("https://media.springernature.com/original/" + figure), [])
        # It's Nice That stops at 1600 when it isn't asked for a size, and at 1920 when it is.
        for asked in ("?class=w828", "?class=w1920", ""):
            self.assertEqual(save.larger("https://m.itsnicethat.com/original_images/a.jpg" + asked), ["https://m.itsnicethat.com/original_images/a.jpg?class=w1920"])

    def test_larger_older_uses_of_type(self):
        for size in ("thumb/69b56dd3/1", "thumb/69b56dd3/@2x", "upto-700xauto/69b56dd3/1"):
            self.assertEqual(save.larger(f"https://assets.fontsinuse.com/use-media/137406/{size}/jpeg/a%20b.webp"),
                             ["https://assets.fontsinuse.com/use-media/137406/full-1000x1000/69b56dd3/@2x/jpeg/a%20b.webp"])
        self.assertEqual(save.larger("https://assets.fontsinuse.com/use-media/137406/full-1000x1000/69b56dd3/@2x/jpeg/a.webp"), [])

    def test_larger_smugmug(self):
        photo = "https://photos.smugmug.com/Weddings/A-B/i-9f2JVVS/1/MjfL42Fj/"
        # The photographer decides how large one can be had. Asked for the original, the server sends that one.
        self.assertEqual(save.larger(photo + "X3/A%20%233-L-X3.jpg"), [photo + "O/A%20%233-L-O.jpg"])
        self.assertEqual(save.larger(photo + "M/a-M.jpg"), [photo + "O/a-O.jpg"])
        self.assertEqual(save.larger(photo + "O/a-O.jpg"), [])

    def test_larger_cargo(self):
        self.assertEqual(save.larger("https://freight.cargo.site/w/1250/i/Z1899185232/a.png"), ["https://freight.cargo.site/t/original/i/Z1899185232/a.png"])
        self.assertEqual(save.larger("https://freight.cargo.site/w/1000/q/75/i/c989a5/a.jpg"), ["https://freight.cargo.site/t/original/i/c989a5/a.jpg"])
        self.assertEqual(save.larger("https://freight.cargo.site/t/original/i/Z1899185232/a.png"), [])

    def test_larger_creative_boom(self):
        picture = "https://media.creativeboom.com/ede1e85c-b40f-4268-b3a7-dc995aa958d3/"
        for size in ("small", "medium"):
            self.assertEqual(save.larger(f"{picture}conversions/a937972220b2-{size}.webp"),
                             [picture + "a937972220b2.jpg", picture + "a937972220b2.png", picture + "conversions/a937972220b2-large.webp"])
        self.assertEqual(save.larger(picture + "a937972220b2.png"), [])

    def test_larger_wikimedia(self):
        name = "Earthrise_-_Apollo_8_%289460163430%29.jpg"
        original = "https://upload.wikimedia.org/wikipedia/commons/3/30/" + name
        for host in ("upload.wikimedia.org", "thumb.wikimedia.org"):
            self.assertEqual(save.larger(f"https://{host}/wikipedia/commons/thumb/3/30/{name}/960px-{name}?utm_source=x"),
                             [original])
        self.assertEqual(save.larger(f"https://upload.wikimedia.org/wikipedia/en/thumb/a/a8/X.png/250px-X.png"),
                         ["https://upload.wikimedia.org/wikipedia/en/a/a8/X.png"])
        self.assertEqual(save.larger(original), [])
        # A thumbnail of something else, like a page of a PDF, has no original to name.
        self.assertEqual(save.larger("https://upload.wikimedia.org/wikipedia/commons/thumb/a/ab/X.pdf/page1-220px-X.pdf.jpg"), [])

    def test_larger_wordpress(self):
        base = "https://www.nasa.gov/wp-content/uploads/2026/12/hrk01034"
        self.assertEqual(save.larger(base + ".jpg?resize=2000,1334"), [base + ".jpg"])
        self.assertEqual(save.larger(base + "-1024x683.jpg"), [base + ".jpg"])
        # With a size after it as well, the name can be the picture's own.
        self.assertEqual(save.larger(base + "-1024x683.webp?ssl=1"), [base + ".webp", base + "-1024x683.webp"])
        self.assertEqual(save.larger(base + ".jpg"), [])
        self.assertEqual(save.larger("https://example.com/images/photo-1024x683.jpg"), [])

    def test_larger_picture_hosts(self):
        cases = {
            "https://images.unsplash.com/photo-1?w=400&q=60": "https://images.unsplash.com/photo-1",
            "https://m.media-amazon.com/images/I/61S4._AC_UY654_FMwebp_QL65_.jpg": "https://m.media-amazon.com/images/I/61S4.jpg",
            "https://live.staticflickr.com/65535/557_75ee_w.jpg": "https://live.staticflickr.com/65535/557_75ee_b.jpg",
            "https://live.staticflickr.com/65535/557_75ee.jpg": "https://live.staticflickr.com/65535/557_75ee_b.jpg",
            "https://i.imgur.com/abc_d.webp?maxwidth=520": "https://i.imgur.com/abc.jpg",
            "https://images-assets.nasa.gov/image/PIA12235/PIA12235~thumb.jpg": "https://images-assets.nasa.gov/image/PIA12235/PIA12235~orig.jpg",
            "https://miro.medium.com/v2/resize:fit:700/format:webp/1*a.png": "https://miro.medium.com/v2/1*a.png",
            "https://res.cloudinary.com/x/image/upload/f_auto,w_300/t_Big/v17/Dir/a.jpg":
                "https://res.cloudinary.com/x/image/upload/v17/Dir/a.jpg",
            "https://res.cloudinary.com/x/images/c_scale,w_448/f_auto,q_auto:eco/v17/Dir/a.jpg?_i=AA":
                "https://res.cloudinary.com/x/images/v17/Dir/a.jpg",
            "https://media.wired.com/photos/6b1c/16:9/w_1280,c_limit/a.jpg": "https://media.wired.com/photos/6b1c/master/pass/a.jpg",
            "https://static.wixstatic.com/media/a~mv2.png/v1/fill/w_5,h_5/x.png": "https://static.wixstatic.com/media/a~mv2.png",
            "https://shop.example.com/cdn/shop/files/a_400x.jpg?v=1": "https://shop.example.com/cdn/shop/files/a.jpg",
            "https://static.example.com/uploads/2026/a-1024x1024.jpg": "https://static.example.com/uploads/2026/a.jpg",
            "https://is1-ssl.mzstatic.com/image/thumb/Music/v4/f0/a.jpg/600x600bb.webp":
                "https://is1-ssl.mzstatic.com/image/thumb/Music/v4/f0/a.jpg/9999x9999bb-100.jpg",
            "https://media1.tenor.com/m/sDJOSypTeC4AAAAd/a-b.gif": "https://media1.tenor.com/m/sDJOSypTeC4AAAAC/a-b.gif",
            "https://media.tenor.com/msot-keDVJIAAAP1/a-b.mp4": "https://media.tenor.com/msot-keDVJIAAAAC/a-b.gif",
            "https://cdn-images.dzcdn.net/images/cover/2e0/264x264-000000-80-0-0.jpg":
                "https://cdn-images.dzcdn.net/images/cover/2e0/1900x1900-000000-100-0-0.jpg",
            "https://lastfm-img.freetls.fastly.net/i/u/500x500/51214507c81379cd2ae8a0d77f1e0f29.jpg":
                "https://lastfm-img.freetls.fastly.net/i/u/51214507c81379cd2ae8a0d77f1e0f29.jpg",
            "https://media.themoviedb.org/t/p/w440_and_h660_face/f.jpg": "https://media.themoviedb.org/t/p/original/f.jpg",
            "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/1/ss_0a.600x338.jpg?t=1":
                "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/1/ss_0a.1920x1080.jpg",
            "https://i.guim.co.uk/img/media/5b26/190_0_4109_3289/master/4109.jpg?width=460&s=none":
                "https://media.guim.co.uk/5b26/190_0_4109_3289/4109.jpg",
            "https://static.nike.com/a/images/f_auto/dpr_2.0,cs_srgb/w_1425/99670642-88c4-45eb-9faa-1855013849a6/a.jpg":
                "https://static.nike.com/a/images/99670642-88c4-45eb-9faa-1855013849a6/a.jpg",
            "https://assets.adidas.com/images/w_766,h_766,f_auto/6c65a604317b4c32b868febd817b6fea_9366/A_hover_model.jpg":
                "https://assets.adidas.com/images/6c65a604317b4c32b868febd817b6fea_9366/A_hover_model.jpg",
            "https://ae-pic-a1.aliexpress-media.com/kf/S47.jpg_480x480q75.jpg_.avif": "https://ae-pic-a1.aliexpress-media.com/kf/S47.jpg",
            "https://image.civitai.com/xG1/13175e0b-8796-45c7-b6f7-a21d8602af79/anim=false,width=800/1.jpeg":
                "https://image.civitai.com/xG1/13175e0b-8796-45c7-b6f7-a21d8602af79/original=true/1.jpeg",
            "https://d13mryl9xv19vu.cloudfront.net/e8d0_sm_motion.webp": "https://d13mryl9xv19vu.cloudfront.net/e8d0_md_motion.webp",
            "https://dm.savee-cdn.com/asset-video/w420/6b2b.mp4": "https://dm.savee-cdn.com/asset-video/original/6b2b.mp4",
            "https://i-p.rmcdn.net/5f2b/1/image-a.png?w=827&e=webp&nll=true": "https://i-p.rmcdn.net/5f2b/1/image-a.png",
            "https://dynamic-media-cdn.tripadvisor.com/media/photo-o/2f/a.jpg?w=300&h=300&s=1":
                "https://dynamic-media-cdn.tripadvisor.com/media/photo-o/2f/a.jpg",
            "https://images.lensculture.com/image/13175e0b-8796-45c7-b6f7-a21d8602af79/quality=75,height=636":
                "https://images.lensculture.com/dynamic/13175e0b-8796-45c7-b6f7-a21d8602af79/fit=scale-down,width=9999",
            "https://media.ntslive.co.uk/crop/770x770/a-1_1766620800.jpeg": "https://media.ntslive.co.uk/resize/3000x3000/a-1_1766620800.jpeg",
            "https://cdn2.suno.ai/image_13175e0b-8796-45c7-b6f7-a21d8602af79.jpeg":
                "https://cdn2.suno.ai/image_large_13175e0b-8796-45c7-b6f7-a21d8602af79.jpeg",
            "https://cf.bstatic.com/xdata/images/hotel/square240/7.webp?k=8f2a&o=": "https://cf.bstatic.com/xdata/images/hotel/max1280x900/7.webp?k=8f2a&o=",
            "https://www.moviestillsdb.com/i/160x/abc1/the-film-sm.jpg": "https://www.moviestillsdb.com/i/500x/abc1/the-film-lg.jpg",
            "https://1.bp.blogspot.com/-a/Xb/AAA/w640-h480/a.jpg": "https://1.bp.blogspot.com/-a/Xb/AAA/s0/a.jpg",
            "https://blogger.googleusercontent.com/img/b/R29/AVvXsE/s320-rw/a.png": "https://blogger.googleusercontent.com/img/b/R29/AVvXsE/s0/a.png",
            "https://webimg.blob.core.windows.net/kremmerhuset/prodimages/cardthumb/1.jpg":
                "https://webimg.blob.core.windows.net/kremmerhuset/prodimages/big/1.jpg",
            "https://preview.redd.it/a-title-with-words-v0-k3x9abcd.jpeg?width=640&auto=webp&s=0f": "https://i.redd.it/k3x9abcd.jpeg",
            "https://preview.redd.it/k3x9abcd.png?width=640&s=0f": "https://i.redd.it/k3x9abcd.png",
            "https://files.slack.com/files-tmb/T01-F02-0f3a/a_picture_720.png": "https://files.slack.com/files-pri/T01-F02/a_picture.png",
            "https://pbs.twimg.com/media/Gabc-1_x?format=png&name=small": "https://pbs.twimg.com/media/Gabc-1_x?format=png&name=orig",
            "https://pbs.twimg.com/media/Gabc-1_x.jpg:large": "https://pbs.twimg.com/media/Gabc-1_x?format=jpg&name=orig",
            "https://media.discordapp.net/attachments/1/2/a.png?ex=6b&is=6a&hm=0f&=&format=webp&width=550&height=310":
                "https://cdn.discordapp.com/attachments/1/2/a.png?ex=6b&is=6a&hm=0f",
            "https://i.imgur.com/AbC12_lq.mp4": "https://i.imgur.com/AbC12.mp4",
            # Sound effects.
            "https://assets.mixkit.co/active_storage/sfx/1489/1489-preview.mp3": "https://assets.mixkit.co/active_storage/sfx/1489/1489.wav",
            "https://sound-effects-media.bbcrewind.co.uk/mp3/NHU10217728.mp3": "https://sound-effects-media.bbcrewind.co.uk/wav/NHU10217728.wav",
            "https://cdn.freesound.org/previews/167/167563_634166-lq.ogg": "https://cdn.freesound.org/previews/167/167563_634166-hq.mp3",
            "https://images.metmuseum.org/CRDImages/ep/web-large/DP-42549-001.jpg":
                "https://images.metmuseum.org/CRDImages/ep/original/DP-42549-001.jpg",
            "https://collectionapi.metmuseum.org/api/collection/v1/iiif/436535/2383011/main-image":
                "https://collectionapi.metmuseum.org/api/collection/v1/iiif/436535/2383011/source",
            "https://uploads7.wikiart.org/images/edvard-munch/self-portrait-i-1896.jpg!Portrait.jpg":
                "https://uploads7.wikiart.org/images/edvard-munch/self-portrait-i-1896.jpg",
            "https://media.tate.org.uk/art/images/work/N/N01/N01981_7.jpg": "https://media.tate.org.uk/art/images/work/N/N01/N01981_10.jpg",
            "https://openaccess-cdn.clevelandart.org/1958.39/1958.39_web.jpg":
                "https://openaccess-cdn.clevelandart.org/1958.39/1958.39_print.jpg",
            "https://static01.nyt.com/images/2026/12/25/multimedia/a-kczm/a-kczm-threeByTwoMediumAt2X.jpg?quality=75":
                "https://static01.nyt.com/images/2026/12/25/multimedia/a-kczm/a-kczm-superJumbo.jpg",
            "https://ems.dimu.org/image/022uMWqFHQUw?dimension=250x250": "https://ems.dimu.org/image/022uMWqFHQUw?dimension=1200x1200",
            "https://static.visitnorway.com/images/jlrwvnbf/production/7696b39908e27dd7f0c864491bd7a5f434422fd3-3000x2000.jpg?w=9":
                "https://cdn.sanity.io/images/jlrwvnbf/production/7696b39908e27dd7f0c864491bd7a5f434422fd3-3000x2000.jpg",
            "https://images.are.na/" + base64.b64encode(b'{"bucket":"arena_images","key":"4847/original_75.jpeg","edits":{"resize":{}}}').decode():
                "https://d2w9rnfcy7mm78.cloudfront.net/4847/original_75.jpeg",
            "https://cdn.pixabay.com/photo/2026/12/06/13/54/a-166_640.jpg": "https://cdn.pixabay.com/photo/2026/12/06/13/54/a-166_1280.jpg",
            # Shops.
            "https://images.matas.dk/trs/s730//Assets_v3/700001-800000/760785/a_x2.jpg": "https://images.matas.dk/Assets_v3/700001-800000/760785/a_x2.jpg",
            "https://productimages.biltema.com/v1/Image/article/medium/37676/2": "https://productimages.biltema.com/v1/Image/article/xlarge/37676/2",
            "https://www.apotek1.no/wcsstore/ApoProductMaster/media/7a0b6f50-8080-45de-8b9a-2ffce402b860/1200/1000":
                "https://www.apotek1.no/wcsstore/ApoProductMaster/media/7a0b6f50-8080-45de-8b9a-2ffce402b860",
            "https://www.japanphoto.no/hclstore/JapanPhotoStore/imageserver/500/500/scale/p/a.webp":
                "https://www.japanphoto.no/hclstore/JapanPhotoStore/imageserver/1200/1200/scale/p/a.webp",
            "https://images.cdn.europe-west1.gcp.commercetools.com/b0c1af64-23c6-499f-8892-0976d37c1c31/default-DnR9Xeqh-large.jpg":
                "https://images.cdn.europe-west1.gcp.commercetools.com/b0c1af64-23c6-499f-8892-0976d37c1c31/default-DnR9Xeqh.jpg",
            "https://next-media.elkjop.com/image/dv_web_D18/1082793/a-tv.jpg?w=1200&q=75": "https://next-media.elkjop.com/image/dv_web_D18/1082793/a-tv.jpg?w=3840&q=75",
            "https://assets.ellosgroup.com/i/ellos/b?$eg$&n=ell_7016300-02_Ff_M0110161&mw=748&fmt=webp": "https://assets.ellosgroup.com/i/ellos/ell_7016300-02_Ff_M0110161",
            "https://images.auctionet.com/thumbs/medium_item_5467091_677e.jpg": "https://images.auctionet.com/uploads/item_5467091_677e.jpg",
            "https://images.auctionet.com/thumbs/large_1x_theme_0b856.png": "https://images.auctionet.com/uploads/theme_0b856.png",
            # Magazines and recipes.
            "https://cdn.mos.cms.futurecdn.net/8Yu6SMTxPjuhn3ZfnB7Nxm-1920-80.jpg.webp": "https://cdn.mos.cms.futurecdn.net/8Yu6SMTxPjuhn3ZfnB7Nxm.jpg",
            "https://cdn.mos.cms.futurecdn.net/v2/t:0,l:0,cw:9,ch:5,q:80,w:9/8Yu6SMTxPjuhn3ZfnB7Nxm.jpg": "https://cdn.mos.cms.futurecdn.net/8Yu6SMTxPjuhn3ZfnB7Nxm.jpg",
            "https://images.matprat.no/5ljq2n8za8-square__w=450/julestemning.webp": "https://images.matprat.no/5ljq2n8za8-square__w=1920/julestemning.jpg",
            "https://images.criterion.com/spotlight_images/4245-aa50/I7ltCM01_w700.png": "https://images.criterion.com/spotlight_images/4245-aa50/I7ltCM01_original.png",
            "https://cdn.getyourguide.com/image/format=auto%2Cwidth=240%2Cdpr=2/location_img/60096d567dae3.jpeg":
                "https://cdn.getyourguide.com/location_img/60096d567dae3.jpeg",
            "https://yt3.ggpht.com/abc-D_e=s88-c-k-c0x00ffffff-no-rj": "https://yt3.ggpht.com/abc-D_e=s0",
            "https://lh3.googleusercontent.com/ci/AC-_w=w1184-c-h720-fcrop64=1,13450000f7a6ffff-rw-v1":
                "https://lh3.googleusercontent.com/ci/AC-_w=s0",
            # Without a size at the end, Google sends 512 pixels.
            "https://lh3.googleusercontent.com/ci/AC-_w": "https://lh3.googleusercontent.com/ci/AC-_w=s0",
            "https://play-lh.googleusercontent.com/0_G5=w1052-h592-rw": "https://play-lh.googleusercontent.com/0_G5=s0",
            "https://i.ytimg.com/vi_webp/dQw4w9WgXcQ/hqdefault.webp": "https://i.ytimg.com/vi/dQw4w9WgXcQ/maxresdefault.jpg",
            "https://a0.muscache.com/im/pictures/hosting/Hosting-1/original/b697.png?im_w=1920":
                "https://a0.muscache.com/pictures/hosting/Hosting-1/original/b697.png",
            "https://sm.ign.com/t/ign_nordic/news/c/call-of-du/call-of-duty_1jgg.320.jpg": "https://sm.ign.com/ign_nordic/news/c/call-of-du/call-of-duty_1jgg.jpg",
            "https://sm.mashable.com/t/mashable_in/article/m/a/a_2vc1.640.jpg": "https://sm.mashable.com/mashable_in/article/m/a/a_2vc1.jpg",
            "https://www.svtstatic.se/image/wide/480/27379161/1686136607?format=auto": "https://www.svtstatic.se/image/original/default/27379161/1686136607",
        }
        for link, best in cases.items():
            with self.subTest(link=link):
                self.assertEqual(save.larger(link), [best])
        # Hosts with several answers, best first.
        several = {
            "https://images.finncdn.no/dynamic/480w/item/1/a-b": ["https://images.finncdn.no/dynamic/original/item/1/a-b",
                                                                  "https://images.finncdn.no/dynamic/1600w/item/1/a-b"],
            # The same servers as Finn's, in Sweden, Denmark and Finland.
            "https://images.blocketcdn.se/dynamic/480x480c/item/1/a-b": ["https://images.blocketcdn.se/dynamic/original/item/1/a-b",
                                                                         "https://images.blocketcdn.se/dynamic/1600w/item/1/a-b"],
            "https://images.dbastatic.dk/dynamic/480x480c/item/1/a-b": ["https://images.dbastatic.dk/dynamic/original/item/1/a-b",
                                                                        "https://images.dbastatic.dk/dynamic/1600w/item/1/a-b"],
            "https://img.tori.net/dynamic/default/item/1/a-b": ["https://img.tori.net/dynamic/original/item/1/a-b",
                                                                "https://img.tori.net/dynamic/1600w/item/1/a-b"],
            "https://i.scdn.co/image/ab67616d00001e020017d5726d9b61484d120d8a": [
                "https://i.scdn.co/image/ab67616d000082c10017d5726d9b61484d120d8a",
                "https://i.scdn.co/image/ab67616d0000b2730017d5726d9b61484d120d8a"],
            "https://images.adsttc.com/media/images/6b2c/746f/70ad/ec25/a404/6743/newsletter/a.jpg?1798": [
                f"https://images.adsttc.com/media/images/6b2c/746f/70ad/ec25/a404/6743/{size}/a.jpg" for size in ("original", "large_jpg")],
            "https://i1.sndcdn.com/artworks-gN-Fr7-t500x500.jpg": [
                "https://i1.sndcdn.com/artworks-gN-Fr7-original.jpg", "https://i1.sndcdn.com/artworks-gN-Fr7-original.png",
                "https://i1.sndcdn.com/artworks-gN-Fr7-t1080x1080.jpg"],
            "https://i.ebayimg.com/thumbs/images/g/wlcAAeSwFTRrH~RI/s-l500.webp": [
                "https://i.ebayimg.com/images/g/wlcAAeSwFTRrH~RI/s-l2400.webp", "https://i.ebayimg.com/images/g/wlcAAeSwFTRrH~RI/s-l1600.webp"],
            "https://r2.gear4music.com/media/141/1412461/215/preview.jpg": [
                "https://r2.gear4music.com/media/141/1412461/1200/preview.jpg", "https://r2.gear4music.com/media/141/1412461/600/preview.jpg"],
            "https://thumbs.static-thomann.de/thumb/padthumb600x600/pics/bdb/_47/478597/14923760_800.jpg": [
                "https://bdbo1.thomann.de/thumb/orig/pics/bdbo/14923760.jpg", "https://bdbo1.thomann.de/thumb/bdb3000/pics/bdbo/14923760.jpg"],
            "https://media.crystallize.com/pltn/24/9/22/281/@1366/359_5441d1fe.avif": [
                "https://media.crystallize.com/pltn/24/9/22/281/359_5441d1fe.jpg", "https://media.crystallize.com/pltn/24/9/22/281/359_5441d1fe.png"],
            "https://th.wallhaven.cc/small/k8/k8rgd6.jpg": ["https://w.wallhaven.cc/full/k8/wallhaven-k8rgd6.jpg",
                                                            "https://w.wallhaven.cc/full/k8/wallhaven-k8rgd6.png"],
            "https://ichef.bbci.co.uk/news/1536/cpsprodpb/52b2/live/a.jpg.webp": [
                "https://ichef.bbci.co.uk/news/raw/cpsprodpb/52b2/live/a.jpg", "https://ichef.bbci.co.uk/news/2048/cpsprodpb/52b2/live/a.jpg"],
            "https://cdn.midjourney.com/a272c087-30c3-406d-aad0-e1f9e4f08c29/0_3_384_N.webp?method=shortest": [
                "https://cdn.midjourney.com/a272c087-30c3-406d-aad0-e1f9e4f08c29/0_3.png",
                "https://cdn.midjourney.com/a272c087-30c3-406d-aad0-e1f9e4f08c29/0_3.jpeg"],
            "https://dm.savee-cdn.com/asset-image/w420/6b2b.avif": ["https://dm.savee-cdn.com/asset-image/original/6b2b.jpg",
                                                                    "https://dm.savee-cdn.com/asset-image/original/6b2b.avif"],
            "https://assets.mixkit.co/videos/28294/28294-360.mp4": [
                f"https://assets.mixkit.co/videos/28294/28294-{size}.mp4" for size in (2160, 1080, 720)],
            "https://cdn.pixabay.com/video/2026/12/20/397223_tiny.mp4": [
                f"https://cdn.pixabay.com/video/2026/12/20/397223_{size}.mp4" for size in ("large", "medium", "small")],
            "https://cdn.coverr.co/videos/a-street-4051/360p.mp4": [
                f"https://cdn.coverr.co/videos/a-street-4051/{size}p.mp4" for size in (2160, 1080, 720)],
            "https://videos.pexels.com/video-files/7565438/7565438-sd_360_640_25fps.mp4": [
                "https://www.pexels.com/download/video/7565438/" + size for size in ("", "?h=1080&w=1920", "?h=1920&w=1080")],
            "https://video.wixstatic.com/video/11062b_0f/480p/mp4/file.mp4": [
                f"https://video.wixstatic.com/video/11062b_0f/{size}p/mp4/file.mp4" for size in (1080, 720)],
        }
        for link, best in several.items():
            with self.subTest(link=link):
                self.assertEqual(save.larger(link), best)
        # Only what is larger than this one.
        self.assertEqual(save.larger("https://assets.mixkit.co/videos/28294/28294-1080.mp4"), ["https://assets.mixkit.co/videos/28294/28294-2160.mp4"])
        self.assertEqual(save.larger("https://i.ebayimg.com/images/g/a/s-l1600.jpg"), ["https://i.ebayimg.com/images/g/a/s-l2400.jpg"])
        # Already the largest, a video, and a host whose query is signed.
        for link in ("https://i.imgur.com/abc.jpg", "https://res.cloudinary.com/x/video/upload/w_300/v17/a.mp4",
                     "https://cdn.sanity.io/images/jlrwvnbf/production/7696b39908e27dd7f0c864491bd7a5f434422fd3-3000x2000.jpg",
                     "https://images.are.na/not-json", "https://images.are.na/" + base64.b64encode(b'{"key":"../a"}').decode(),
                     "https://akamai.vgc.no/v2/images/a?w=2160&s=abc", "https://static.example.com/uploads/a.jpg?v=2",
                     "https://pbs.twimg.com/profile_images/1/a_400x400.jpg", "https://assets.mixkit.co/videos/28294/28294-2160.mp4/a",
                     "https://i.ebayimg.com/images/g/a/s-l2400.jpg", "https://cdn.mos.cms.futurecdn.net/8Yu6SMTxPjuhn3ZfnB7Nxm.jpg",
                     "https://assets.ellosgroup.com/i/ellos/2551_Block_Mob", "https://images.auctionet.com/uploads/item_5467091_677e.jpg",
                     "https://media.crystallize.com/pltn/26/11/14/2e103269/a.jpg", "https://cdn.getyourguide.com/location_img/60096d567dae3.jpeg"):
            with self.subTest(link=link):
                self.assertEqual(save.larger(link), [])

    def test_pictures_named_in_a_resizer(self):
        cases = {
            "https://example.com/_next/image?url=%2Fa.jpg&w=640": "https://example.com/a.jpg",
            "https://example.com/cdn-cgi/image/width=640,quality=75/media/a.jpg": "https://example.com/media/a.jpg",
            "https://example.com/_ipx/w_640&f_webp/media/a.jpg": "https://example.com/media/a.jpg",
            "https://cdn.example.com/image/fetch/w_600,f_auto/https%3A%2F%2Fexample.org%2Fa.jpg%3Fv%3D1": "https://example.org/a.jpg?v=1",
            "https://cdn.example.com/fit/https:/example.org/a.jpg": "https://example.org/a.jpg",
            "https://example.com/thumb.php?src=http://example.org/a.jpg&w=90": "https://example.org/a.jpg",
            "https://imgs.search.brave.com/zsKg/rs:fit:500:0:1:0/g:ce/aHR0cHM6Ly9leGFt/cGxlLm9yZy9hLmpw/Zz93PTk": "https://example.org/a.jpg?w=9",
            "https://example.com/insecure/fit/300/aHR0cDovL2V4YW1wbGUub3JnL2EuanBn.webp": "https://example.org/a.jpg",
            "https://images-ext-1.discordapp.net/external/0fXy_-/%3Fw%3D9/https/example.org/a.jpg?width=400": "https://example.org/a.jpg?w=9",
            "https://images-ext-1.discordapp.net/external/0fXy_-/https/router.local/a.jpg": None,
            "https://example.com/aHR0cNotReally/a": None,
            "https://example.com/show?u=user&image=big": None,  # Names no picture.
            "https://example.com/a.jpg?w=640": None,
            "https://example.com/proxy?url=https://router.local/a.jpg": None,
            "https://example.com/proxy?url=ftp://example.org/a.jpg": None,
            "https://example.com/proxy?url=https://[domain]/a.jpg": None,  # Someone forgot to fill it in.
        }
        with mock.patch.object(save, "is_local", lambda host: host == "router.local"):
            for link, original in cases.items():
                with self.subTest(link=link):
                    self.assertEqual(save.made_from(link), original)
            self.assertEqual(save.larger("https://example.com/_next/image?url=https://[domain]/a.jpg&w=640"), [])

    def test_a_resizer_is_known_by_what_it_names(self):
        # Without asking the server, which can call a picture text.
        with mock.patch.object(save, "is_local", return_value=False), mock.patch.object(save, "content_type", side_effect=AssertionError):
            post = save.generic_post("https://imgs.search.brave.com/zsKg/rs:fit:500:0:1:0/g:ce/aHR0cHM6Ly9leGFt/cGxlLm9yZy9hLmpw/Zz93PTk")
        self.assertEqual(post["perhaps"], ["https://example.org/a.jpg", "https://example.org/a.jpg?w=9"])

    def test_guesses_for_any_site(self):
        cases = {
            "https://example.com/a.jpg?w=640&q=75&v=3": ["https://example.com/a.jpg?v=3"],
            "https://example.com/a.jpg?width=640&s=0ab1c2d3e4f5": [],  # Signed.
            "https://example.com/a.jpg?width=640&s=1200&h=0ab1c2d3e4f5": ["https://example.com/a.jpg?h=0ab1c2d3e4f5"],
            "https://example.com/a.jpg?$large$&v=3": ["https://example.com/a.jpg?v=3"],
            "https://example.com/a.jpg?twic=v1/resize=400": ["https://example.com/a.jpg"],
            "https://example.com/a.jpg?tr=w-400&updatedAt=1": ["https://example.com/a.jpg?updatedAt=1"],
            "https://images.stream.schibsted.media/users/vgtv/images/1ae5.jpg?t[]=764x430q50": ["https://images.stream.schibsted.media/users/vgtv/images/1ae5.jpg"],
            "https://example.com/a.jpg": [],
            "https://example.com/image/upload/c_fill,w_400/q_auto/v1/a.jpg": ["https://example.com/image/upload/v1/a.jpg"],
            "https://example.com/image/upload/f_auto,q_auto:best/if_w_gt_1920,w_1920/a_b.jpg": ["https://example.com/image/upload/a_b.jpg"],
            "https://res.cloudinary.com/x/image/upload/x_3,w_70,c_crop,g_xy_center/c_pad,d_missing.jpg,w_38/Auto%2Fa.jpg": [
                "https://res.cloudinary.com/x/image/upload/Auto%2Fa.jpg"],
            "https://img.example.com/images/c_crop,w_650,h_464/q_auto/f_auto/site/2026/a_1.jpg": ["https://img.example.com/images/site/2026/a_1.jpg"],
            "https://example.com/image/cache/catalog/demo/a_1-500x500.jpg": ["https://example.com/image/catalog/demo/a_1.jpg",
                                                                            "https://example.com/image/cache/catalog/demo/a_1.jpg"],
            "https://example.com/media/pages/work/0f3a-17/a-1200x.jpg": ["https://example.com/media/pages/work/0f3a-17/a.jpg"],
            "https://example.com/media/a-800x600-crop.jpg": ["https://example.com/media/a.jpg"],
            "https://example.com/files/a_1920x1080.png": ["https://example.com/files/a.png"],
            "https://cms.example.com/medium_a_photo_0f3a5c7e9b.jpg": ["https://cms.example.com/a_photo_0f3a5c7e9b.jpg"],
            "https://static.boredpanda.com/blog/wp-content/uploads/2026/12/a-b-6b34a02__700.jpg": [
                "https://static.boredpanda.com/blog/wp-content/uploads/2026/12/a-b-6b34a02.jpg"],
            "https://ucarecdn.example.com/13175e0b-8796-45c7-b6f7-a21d8602af79/-/preview/600x600/-/quality/smart/a.jpg": [
                "https://ucarecdn.example.com/13175e0b-8796-45c7-b6f7-a21d8602af79/"],
            "https://ik.example.com/site/tr:w-400,h-300/a.jpg": ["https://ik.example.com/site/a.jpg"],
            "https://eu.example.com/AbC/resize=fit:crop,height:400,width:600/output=format:webp/0Xy": ["https://eu.example.com/AbC/0Xy"],
            "https://shop.example.com/1234-home_default/a-shoe.jpg": ["https://shop.example.com/1234/a-shoe.jpg"],
            "https://example.com/sites/default/files/styles/wide/public/2026/a.jpg.webp?itok=x": [
                "https://example.com/sites/default/files/2026/a.jpg?itok=x"],
            "https://example.com/media/catalog/product/cache/0123456789abcdef0123456789abcdef/a/b/a.jpg": [
                "https://example.com/media/catalog/product/a/b/a.jpg"],
            "https://example.com/content/images/size/w600/2026/a.jpg": ["https://example.com/content/images/2026/a.jpg"],
            "https://example.com/f/1/a.jpg/m/800x600/filters:quality(70)": ["https://example.com/f/1/a.jpg"],
            "https://example.com/content/dam/a.png/_jcr_content/renditions/cq5dam.web.1280.1280.jpeg": ["https://example.com/content/dam/a.png"],
            "https://example.com/globalassets/a.png/DesktopWebP": ["https://example.com/globalassets/a.png"],
            "https://example.com/_/image/1031b804:9c08e9/block-620-349/a.jpg": ["https://example.com/_/image/1031b804:9c08e9/full/a.jpg"],
            "https://example.com/images/A_b.2e16d0ba.fill-554x554.png": ["https://example.com/original_images/A_b.png"],
            "https://example.com/images/A_b.width-1200.format-webp.webp": ["https://example.com/original_images/A_b.png",
                                                                          "https://example.com/original_images/A_b.jpg"],
            "https://example.com/wp-content/uploads/2026/a-scaled.jpg": ["https://example.com/wp-content/uploads/2026/a.jpg"],
            "https://www.example.no/?imageId=77&width=600&height=300": ["https://www.example.no/?imageId=77&width=4000&format=jpg"],
            "https://example.org/iiif/2/ab/full/843,/0/default.jpg": [
                f"https://example.org/iiif/2/ab/full/{size}/0/default.jpg" for size in ("max", "full", "!3000,3000")],
            "https://www.nb.no/services/image/resolver/URN:NBN:no-nb_1/full/0,200/0/native.jpg": [
                f"https://www.nb.no/services/image/resolver/URN:NBN:no-nb_1/full/{size}/0/native.jpg" for size in ("max", "full", "!3000,3000")],
            "https://a.scene7.com/is/image/x/y?$preset$&wid=400": ["https://a.scene7.com/is/image/x/y?scl=1&fmt=jpeg&qlt=95",
                                                                 "https://a.scene7.com/is/image/x/y?fmt=jpeg&qlt=95"],
            "https://a.scene7.com/is/image/x/y?$preset$&fmt=png-alpha&wid=400": ["https://a.scene7.com/is/image/x/y?scl=1&fmt=png-alpha",
                                                                               "https://a.scene7.com/is/image/x/y?fmt=png-alpha"],
            "https://shop.imgix.net/a.jpg?w=640&fit=crop": ["https://shop.imgix.net/a.jpg", "https://shop.imgix.net/a.jpg?w=8000&fit=max&q=95"],
            "https://shop.imgix.net/a.jpg?w=640&s=0ab1c2d3e4f5": [],
            "https://example.com/a.jpg?x-oss-process=image/resize,w_400": ["https://example.com/a.jpg"],
            "https://example.com/a.jpg?imageMogr2/thumbnail/500x": ["https://example.com/a.jpg"],
            "https://example.com/a.jpg?imageView2/2/w/500/q/70/format/avif": ["https://example.com/a.jpg"],
            "https://example.com/s3/files/styles/wide/s3/2026/a.jpg.webp?itok=x": ["https://example.com/s3/files/2026/a.jpg?itok=x"],
            "https://i1.adis.ws/i/canon/a?w=940&fmt=webp": ["https://i1.adis.ws/i/canon/a?w=8000&upscale=false"],
            # Those who sell pictures show a sample.
            "https://plus.unsplash.com/premium_photo-1?w=2000&q=60": [],
            "https://img.freepik.com/premium-photo/a.jpg?w=740": [],
            "https://media.istockphoto.com/id/1/photo/a.jpg?w=0&k=20": [],
        }
        for link, guesses in cases.items():
            with self.subTest(link=link):
                self.assertEqual(save.perhaps_larger(link), guesses)
        # What a resizer names comes first, with what is known about where that is.
        with mock.patch.object(save, "is_local", return_value=False):
            self.assertEqual(save.perhaps_larger("https://example.com/cdn-cgi/image/width=640/https://i.imgur.com/abc_d.webp?w=9"),
                             ["https://i.imgur.com/abc.jpg", "https://i.imgur.com/abc_d.webp",
                              "https://example.com/cdn-cgi/image/quality=95/https://i.imgur.com/abc_d.webp"])

    def test_a_sound_gets_a_name(self):
        page = "#grabbit-from=https%3A%2F%2Fexample.com%2Fwhoosh"
        cases = {
            "https://example.com/sfx/1489-preview.mp3" + page + "&grabbit-name=Air%20woosh": "Web_Air_woosh_",
            "https://example.com/sfx/1489.mp3" + page + "&grabbit-name=Jet_Whoosh.WAV": "Web_Jet_Whoosh_",
            "https://example.com/sfx/1.mp3" + page + "&grabbit-name=Vind%2C%20i%20havna%20%E2%80%93%20b%C3%B8lger%20" + "og%20regn%20" * 9:
                "Web_Vind_i_havna_bolger_og_regn_og_regn_og_regn_og_regn_og_regn_",
            "https://example.com/2026/Large-hand-bell_ringing.mp3" + page: "Web_Large_hand_bell_ringing_",
            "https://example.com/sfx/audio_b3087a581e.mp3" + page: "Web_",
            "https://example.com/sfx/1.mp3" + page + "&grabbit-name=..%2F..%2Fetc": "Web_etc_",
            "https://example.com/a-nice-photo.jpg" + page + "&grabbit-name=Air": "Web_",  # Only sounds.
        }
        for link, start in cases.items():
            with self.subTest(link=link):
                self.assertRegex(save.generic(link)["key"], "^" + start + "[0-9a-f]{16}$")

    def test_guesses_for_a_video(self):
        cases = {
            "https://example.com/media/a_720p.mp4": ["https://example.com/media/a_1080p.mp4"],
            "https://example.com/media/540/a-360.mp4?v=2": ["https://example.com/media/540/a-1080.mp4?v=2"],
            "https://res.cloudinary.com/x/video/upload/w_300,q_auto/f_auto/v17/a.mp4": ["https://res.cloudinary.com/x/video/upload/v17/a.mp4"],
            "https://example.com/media/a-1720.mp4": [],
            "https://example.com/media/a_1080p.mp4": [],
            "https://assets.mixkit.co/videos/28294/28294-360.mp4": [],  # What is known isn't guessed at.
            "https://static.vecteezy.com/system/a_720p.mp4": [],  # Sold.
        }
        for link, guesses in cases.items():
            with self.subTest(link=link):
                self.assertEqual(save.perhaps_larger_video(link), guesses)

    def test_larger_nextjs(self):
        def link(source):
            return "https://example.com/_next/image?url=" + quote(source, safe="") + "&w=640&q=75"
        self.assertEqual(save.larger(link("/pictures/a.jpg")), ["https://example.com/pictures/a.jpg"])
        self.assertEqual(save.larger(link("https://images.ctfassets.net/a.jpg?w=9")),
                         ["https://images.ctfassets.net/a.jpg", "https://images.ctfassets.net/a.jpg?w=9"]
                         if not save.is_local("images.ctfassets.net") else [])
        for bad in ("https://192.168.1.1/a.jpg", "https://localhost/a.jpg", "http://example.org/a.jpg", ""):
            with self.subTest(bad=bad):
                self.assertEqual(save.larger(link(bad)), [])

    def test_larger_dribbble(self):
        self.assertEqual(save.larger("https://cdn.dribbble.com/userupload/50019095/file/60e39aac.png?crop=0x0-1600x1200&resize=400x300"),
                         ["https://cdn.dribbble.com/userupload/50019095/file/60e39aac.png"])
        self.assertEqual(save.larger("https://cdn.dribbble.com/users/1/screenshots/2/media/abc.png?compress=1&resize=400x300"),
                         ["https://cdn.dribbble.com/users/1/screenshots/2/media/abc.png"])
        self.assertEqual(save.larger("https://cdn.dribbble.com/users/1/screenshots/2/shot_1x.png"),
                         ["https://cdn.dribbble.com/users/1/screenshots/2/shot.png"])
        self.assertEqual(save.larger("https://cdn.dribbble.com/userupload/50019095/file/60e39aac.png"), [])
        self.assertEqual(save.larger("https://cdn.dribbble.com/assets/logo.svg?x=1"), [])

    def test_generic_dribbble_picture_tries_the_original_first(self):
        post = save.generic("https://cdn.dribbble.com/userupload/1/file/a.png?resize=400x300#grabbit-from="
                            "https%3A%2F%2Fdribbble.com%2Fshots%2Fpopular")
        with tempfile.TemporaryDirectory() as tmp:
            commands, _ = save.build_commands(post, tmp, {})
        self.assertEqual([c[-1] for c, _ in commands], ["https://cdn.dribbble.com/userupload/1/file/a.png",
                                                       "https://cdn.dribbble.com/userupload/1/file/a.png?resize=400x300"])


LINKEDIN_IMAGES = """<html><head><script type="application/ld+json">{"@context":"http://schema.org",
"@type":"SocialMediaPosting","image":[{"url":"https://media.licdn.com/dms/image/v2/A/image-shrink_1280/0/1?e=1&amp;t=x","@type":"ImageObject"},
{"url":"https://media.licdn.com/dms/image/v2/B/image-shrink_1280/0/2?e=1","@type":"ImageObject"}]}</script></head>
<body><img data-delayed-url="https://media.licdn.com/dms/image/v2/C/company-logo_100_100/0/3"></body></html>"""

LINKEDIN_VIDEO = """<script type="application/ld+json">{"@type":"VideoObject",
"contentUrl":"https://dms.licdn.com/playlist/vid/v2/VID1/mp4-640p-30fp-crf28/mp4-640p-30fp-crf28/0/1?e=1"}</script>
<video data-sources="[{&quot;src&quot;:&quot;https://dms.licdn.com/playlist/vid/v2/VID1/mp4-640p-30fp-crf28/x/0/1?e=1&quot;,&quot;type&quot;:&quot;video/mp4&quot;,&quot;data-bitrate&quot;:1001934},
{&quot;src&quot;:&quot;https://dms.licdn.com/playlist/vid/v2/VID1/mp4-720p-30fp-crf28/x/0/2?e=1&quot;,&quot;type&quot;:&quot;video/mp4&quot;,&quot;data-bitrate&quot;:1002603}]"></video>
<video data-sources="[{&quot;src&quot;:&quot;https://dms.licdn.com/playlist/vid/v2/OTHER/mp4-1080p/x/0/3&quot;}]"></video>"""

THREADS = """<script type="application/json" data-sjs>{"require":[["x",{"thread_items":[{"post":{
"code":"OTHER","image_versions2":{"candidates":[{"url":"https://scontent.cdninstagram.com/other.jpg","width":1080,"height":1080}]}}},
{"post":{"code":"CAROUSEL1","carousel_media":[
 {"image_versions2":{"candidates":[{"url":"https://scontent.cdninstagram.com/a-640.jpg","width":640,"height":800},
                                    {"url":"https://scontent.cdninstagram.com/a-1080.jpg","width":1080,"height":1350}]},"video_versions":null},
 {"image_versions2":{"candidates":[{"url":"https://scontent.cdninstagram.com/b-poster.jpg","width":640,"height":640}]},
  "video_versions":[{"type":101,"url":"https://scontent.cdninstagram.com/b-480.mp4","width":480,"height":480},
                    {"type":102,"url":"https://scontent.cdninstagram.com/b-960.mp4","width":960,"height":960}]}]}}]}]]}</script>
<script type="application/json">{"text":{"code":"TEXTONLY","image_versions2":{"candidates":[]},"video_versions":null,"carousel_media":null}}</script>"""

DRIBBBLE = """<script>
//<![CDATA[
window.__INITIAL_STATE__ = {"componentName":"contentBlocksApp","props":{"contentBlocks":{"results":[
{"contentType":"image","userUploadsAttributes":[{"fileDetails":{"id":"userupload/1/file/a.png"},
 "originalUrl":"https://cdn.dribbble.com/userupload/1/file/a.png","largeVideoUrl":null}]},
{"contentType":"video","userUploadsAttributes":[{"fileDetails":{"id":"userupload/2/file/b.mp4"},
 "originalUrl":"https://cdn.dribbble.com/userupload/2/file/b.mp4","largeVideoUrl":"https://cdn.dribbble.com/userupload/2/file/large-b.mp4"}]},
{"contentType":"image","userUploadsAttributes":[{"fileDetails":{"id":"userupload/3/file/c.jpg"}}]},
{"contentType":"text","content":{"text":"x"}}]}}};
//]]>
</script>"""


class PageReaders(unittest.TestCase):
    """The readers for sites Grabbit reads the post page of."""

    def test_linkedin_pictures(self):
        self.assertEqual(save.linkedin_media(LINKEDIN_IMAGES, "https://www.linkedin.com/feed/update/urn:li:activity:1/"),
                         [["https://media.licdn.com/dms/image/v2/A/image-shrink_1280/0/1?e=1&amp;t=x"],
                          ["https://media.licdn.com/dms/image/v2/B/image-shrink_1280/0/2?e=1"]])
        one = LINKEDIN_IMAGES.replace('"image":[', '"image":').replace(',\n{"url":"https://media.licdn.com/dms/image/v2/B/image-shrink_1280/0/2?e=1","@type":"ImageObject"}]', "")
        self.assertEqual(len(save.linkedin_media(one, "")), 1)

    def test_linkedin_video_largest_first(self):
        self.assertEqual(save.linkedin_media(LINKEDIN_VIDEO, ""), [[
            "https://dms.licdn.com/playlist/vid/v2/VID1/mp4-720p-30fp-crf28/x/0/2?e=1",
            "https://dms.licdn.com/playlist/vid/v2/VID1/mp4-640p-30fp-crf28/x/0/1?e=1",
            "https://dms.licdn.com/playlist/vid/v2/VID1/mp4-640p-30fp-crf28/mp4-640p-30fp-crf28/0/1?e=1"]])

    def test_linkedin_text_post(self):
        self.assertEqual(save.linkedin_media('<script type="application/ld+json">{"@type":"SocialMediaPosting"}</script>', ""), [])
        self.assertEqual(save.linkedin_media("<html></html>", ""), [])

    def test_threads_carousel(self):
        found = save.threads_media(THREADS, "https://www.threads.com/@nasa/post/CAROUSEL1")
        self.assertEqual(found, [
            ["https://scontent.cdninstagram.com/a-1080.jpg", "https://scontent.cdninstagram.com/a-640.jpg"],
            ["https://scontent.cdninstagram.com/b-960.mp4", "https://scontent.cdninstagram.com/b-480.mp4"]])
        self.assertEqual(save.threads_media(THREADS, "https://www.threads.com/@nasa/post/OTHER"),
                         [["https://scontent.cdninstagram.com/other.jpg"]])
        self.assertEqual(save.threads_media(THREADS, "https://www.threads.com/@nasa/post/TEXTONLY"), [])
        self.assertEqual(save.threads_media(THREADS, "https://www.threads.com/@nasa/post/MISSING"), [])

    def test_reddit(self):
        def page(**post):
            return json.dumps([{"data": {"children": [{"data": post}]}}, {}])
        self.assertEqual(save.reddit_media(page(url_overridden_by_dest="https://i.redd.it/a.jpg"), ""), [["https://i.redd.it/a.jpg"]])
        gallery = {"gallery_data": {"items": [{"media_id": "b"}, {"media_id": "a"}, {"media_id": "gone"}]}, "media_metadata": {
            "a": {"id": "a", "m": "image/png", "s": {"u": "https://preview.redd.it/a.png?width=9&amp;s=1"}},
            "b": {"id": "b", "m": "image/jpg", "s": {}}, "gone": {"status": "failed"}}}
        self.assertEqual(save.reddit_media(page(**gallery), ""), [
            ["https://i.redd.it/b.jpg"], ["https://i.redd.it/a.png", "https://preview.redd.it/a.png?width=9&s=1"]])
        self.assertEqual(len(save.reddit_media(page(crosspost_parent_list=[gallery]), "")), 2)
        for nothing in (page(is_video=True, url_overridden_by_dest="https://v.redd.it/a"), page(), "<html>", "[]"):
            self.assertEqual(save.reddit_media(nothing, ""), [])

    def test_dribbble_originals(self):
        self.assertEqual(save.dribbble_media(DRIBBBLE, "https://dribbble.com/shots/1"), [
            ["https://cdn.dribbble.com/userupload/1/file/a.png"],
            ["https://cdn.dribbble.com/userupload/2/file/b.mp4", "https://cdn.dribbble.com/userupload/2/file/large-b.mp4"],
            ["https://cdn.dribbble.com/userupload/3/file/c.jpg"]])

    def test_dribbble_older_shot(self):
        page = '<meta property="og:image" content="https://cdn.dribbble.com/users/1/screenshots/2/shot.png?resize=400x300&amp;vertical=center">'
        self.assertEqual(save.dribbble_media(page, "https://dribbble.com/shots/2"),
                         [["https://cdn.dribbble.com/users/1/screenshots/2/shot.png",
                           "https://cdn.dribbble.com/users/1/screenshots/2/shot.png?resize=400x300&vertical=center"]])
        self.assertEqual(save.dribbble_media("<html></html>", ""), [])

    def commands(self, url, config):
        post = save.parse(url)
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(save, "has_cookies", return_value=True), \
                mock.patch.object(save, "ytdlp_command", return_value=["yt-dlp"]):
            commands, missing = save.build_commands(post, tmp, config)
        return commands

    def test_page_command(self):
        commands = self.commands("https://www.threads.com/@nasa/post/DgqUeutEh_9", {"cookiesFrom": "chrome"})
        self.assertEqual(len(commands), 1)
        cmd, sub = commands[0]
        self.assertEqual(sub, "p")
        # -B: a compiled save.py inside the app would break its signature.
        self.assertEqual(cmd[1:3], ["-IB", "-c"])
        self.assertEqual(cmd[5:7], ["threads", "https://www.threads.com/@nasa/post/DgqUeutEh_9"])
        self.assertTrue(cmd[7].endswith("/p"))
        self.assertEqual(cmd[8:], [])  # Threads reads the page without the login.

    def test_dribbble_page_borrows_the_login(self):
        # Written before the reader starts: that process can be killed, and would leave the login behind.
        with mock.patch.object(save, "site_cookies", lambda path, url, browser: f"{browser} {path}"):
            cmd, _ = self.commands("https://dribbble.com/shots/27998324", {"cookiesFrom": "chrome"})[0]
        self.assertRegex(cmd[8], r"^chrome .*/grabbit-cookies-\w+\.txt$")
        self.assertEqual(cmd[9:], [])
        cmd, _ = self.commands("https://dribbble.com/shots/27998324", {})[0]
        self.assertEqual(cmd[8:], [])

    def test_linkedin_page_then_video(self):
        commands = self.commands("https://www.linkedin.com/feed/update/urn:li:activity:7539091194685865985/", {})
        self.assertEqual([sub for _, sub in commands], ["p", "v"])
        self.assertEqual(commands[1][0][-1], "https://www.linkedin.com/feed/update/urn:li:activity:7539091194685865985/")

    def test_page_main_saves_every_file(self):
        png = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
        asked = []
        real_run = save.subprocess.run

        def curl(cmd, **kw):
            if cmd[0] != "/usr/bin/curl":
                return real_run(cmd, **kw)  # `file`, which names what arrived.
            target = Path(cmd[cmd.index("-o") + 1])
            asked.append(cmd[-1])
            if "a-1080" in cmd[-1]:
                return mock.Mock(returncode=22, stderr="")  # The largest one fails, the next size is used.
            target.write_bytes(png)
            return mock.Mock(returncode=0)

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(save.subprocess, "run", curl), \
                mock.patch.object(save, "page_as_it_comes", lambda cmd, found: (found(THREADS), THREADS, 0, "")):
            code = save.page_main(["threads", "https://www.threads.com/@nasa/post/CAROUSEL1", tmp + "/p"])
            names = sorted(p.name for p in (Path(tmp) / "p").iterdir())
        self.assertEqual(code, 0)
        self.assertEqual(names, ["001.png", "002.png"])
        # Both at once, so in any order. But the next size only after the largest one failed.
        self.assertEqual(sorted(asked), ["https://scontent.cdninstagram.com/a-1080.jpg", "https://scontent.cdninstagram.com/a-640.jpg",
                                         "https://scontent.cdninstagram.com/b-960.mp4"])
        self.assertLess(asked.index("https://scontent.cdninstagram.com/a-1080.jpg"), asked.index("https://scontent.cdninstagram.com/a-640.jpg"))

    def test_page_main_says_how_far_it_has_come(self):
        """Only when it takes a while. A post can be hundreds of megabytes."""
        def curl(cmd, **kw):
            if cmd[0] == "/usr/bin/curl":
                target, answer = (Path(cmd[cmd.index(x) + 1]) for x in ("-o", "-D"))
                slow = "b-960" in cmd[-1]
                answer.write_text("HTTP/2 302 \r\ncontent-length: 5\r\n\r\nHTTP/2 200 \r\ncontent-length: 8\r\n\r\n")
                target.write_bytes(b"\0" * 4)
                time.sleep(1.3 if slow else 0)
                target.write_bytes(b"\0" * 8)
            return mock.Mock(returncode=0, stdout=b"image/png\n")

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(save.subprocess, "run", curl), contextlib.redirect_stdout(io.StringIO()) as said, \
                mock.patch.object(save, "page_as_it_comes", lambda cmd, found: (found(THREADS), THREADS, 0, "")):
            self.assertEqual(save.page_main(["threads", "https://www.threads.com/@nasa/post/CAROUSEL1", tmp + "/p"]), 0)
            self.assertEqual(sorted(p.name[:3] for p in (Path(tmp) / "p").iterdir()), ["001", "002"])  # What curl was told isn't one of them.
        self.assertEqual(save.progress_values(said.getvalue()), [75.0])

    def test_page_main_errors(self):
        def answer(code, text=""):
            return lambda cmd, found: (None, text + "\n" + code, 0, "")
        for code, text, reason in (("202", "", "check"), ("404", "", "missing"), ("200", "<html></html>", "nomedia")):
            with self.subTest(code=code), tempfile.TemporaryDirectory() as tmp, \
                    mock.patch.object(save, "page_as_it_comes", answer(code, text)), \
                    mock.patch("sys.stderr", new_callable=__import__("io").StringIO) as err:
                self.assertEqual(save.page_main(["dribbble", "https://dribbble.com/shots/1", tmp + "/p"]), 1)
                self.assertEqual(save.explain([err.getvalue()], [])[0], reason)

    def test_the_words_of_a_post_on_mastodon_and_threads(self):
        toot = json.dumps({"created_at": "2026-12-23T16:28:43.373Z", "content": '<p>Long cat &amp; dog<br/>is long</p><p><a href="https://a.example/x">#<span>Caturday</span></a></p>'})
        self.assertEqual(save.from_downloader(save.mastodon_words(toot, "https://mastodon.social/@a/117836567239385294")),
                         {"caption": "Long cat & dog is long #Caturday", "date": "2026-12-23"})
        page = ('<script type="application/json">{"a":[{"code":"ABC","quoted":1},{"code":"ABC","taken_at":1765497600,"caption":{"text":"Look up"}}]}</script>'
                '<script type="application/json">{"code":"NONE","taken_at":1765497600,"caption":null}</script>')
        self.assertEqual(save.from_downloader(save.threads_words(page, "https://www.threads.com/@nasa/post/ABC")), {"caption": "Look up", "date": "2025-12-12"})
        self.assertEqual(save.from_downloader(save.threads_words(page, "https://www.threads.com/@nasa/post/NONE")), {"date": "2025-12-12"})
        for reader in ("threads", "mastodon"):
            self.assertIn(reader, save.PAGE_WORDS)

    def test_instagram_in_an_article(self):
        """The page that shows a post inside an article has all of it, also for those who aren't logged in."""
        url = "https://www.instagram.com/p/DgqSvVqn29N/"
        self.assertEqual(save.page_address("instagram", url), url + "embed/captioned/")

        def page(post):
            return 'x,"contextJSON":' + json.dumps(json.dumps({"gql_data": {"shortcode_media": post}})) + "}]"
        about = {"owner": {"username": "nasa"}, "edge_media_to_caption": {"edges": [{"node": {"text": "Look \"up\""}}]}}
        picture, film = {"display_url": "https://a.example/1.jpg", "is_video": False}, {"display_url": "https://a.example/2.jpg", "is_video": True}
        several = {**about, **picture, "edge_sidecar_to_children": {"edges": [{"node": picture}, {"node": {**film, "video_url": "https://a.example/2.mp4"}}, {"node": film}]}}
        # Never the still instead of the video.
        self.assertEqual(save.instagram_media(page(several), url), [["https://a.example/1.jpg"], ["https://a.example/2.mp4"], []])
        self.assertEqual(save.STILLS["instagram"](page(several), url), [["https://a.example/1.jpg"], ["https://a.example/2.jpg"], ["https://a.example/2.jpg"]])
        self.assertEqual(save.instagram_media(page({**about, **film, "video_url": "https://a.example/2.mp4"}), url), [["https://a.example/2.mp4"]])
        self.assertEqual(save.from_downloader(words := save.instagram_words(page(several), url)), {"caption": 'Look "up"'})
        self.assertEqual(save.account_in(words), "nasa")
        # With one picture, there is only the page itself.
        one = ('"contextJSON":null<img class="EmbeddedMediaImage" alt="a" src="https://a.example/1.jpg?a=1&amp;b=2" srcset="x"/><div class="Caption">'
               '<a class="CaptionUsername" href="/nasa/">nasa</a><br /><br />Look<br />up <a href="/x">#sky</a><div class="CaptionComments">View all 7</div></div>')
        self.assertEqual(save.instagram_media(one, url), [["https://a.example/1.jpg?a=1&b=2"]])
        self.assertEqual({**save.instagram_words(one, url), **save.from_downloader(save.instagram_words(one, url))}["caption"], "Look up #sky")
        for private in ('"contextJSON":null', page(None), page({**about, **film})):
            with self.assertRaises(save.CantRead) as said:
                save.instagram_media(private, url)
            self.assertEqual(save.explain([str(said.exception)], [])[0], "login")

    def test_mastodon_hears_who_asks(self):
        """infosec.exchange and chaos.social turn away a program that says it is Chrome. The other sites want a browser."""
        for reader, url, name in (("mastodon", "https://chaos.social/@ordnung/116962465947247583", "Grabbit"),
                                  ("dribbble", "https://dribbble.com/shots/1", save.PAGE_AGENT)):
            asked = []
            with self.subTest(reader), tempfile.TemporaryDirectory() as tmp, mock.patch("sys.stderr"), \
                    mock.patch.object(save, "page_as_it_comes", lambda cmd, found: asked.append(cmd) or (None, "\n404", 0, "")):
                save.page_main([reader, url, tmp + "/p"])
            self.assertEqual(asked[0][asked[0].index("-A") + 1], name)


def flickr_page(*parts):
    export = {"main": [{"id": "9", "_flickrModelRegistry": "photo-models", "secret": "other"}, *parts,
                       {"_flickrModelRegistry": "license-models", "id": 7, "name": "No known copyright restrictions"}]}
    return "<script>var x = { modelExport: " + json.dumps(export) + ", auth: {} };</script>"


def flickr_photo(**more):
    return {"id": "14958818815", "_flickrModelRegistry": "photo-models", "secret": "abc", "title": "First Flight", "license": 7,
            "description": "In <a href='/x'>1903</a> &amp; later", "mediaType": "photo", "owner": {"id": "o", "username": "NASA on The Commons"},
            "sizes": {"data": {"n": {"data": {"url": "//live.staticflickr.com/1/14958818815_abc_n.jpg", "width": 320}},
                               "b": {"data": {"url": "//live.staticflickr.com/1/14958818815_abc_b.jpg", "width": 1024}},
                               "m": {"data": {"url": "//live.staticflickr.com/1/14958818815_abc.jpg", "width": 500}}}}, **more}


class Flickr(unittest.TestCase):
    URL = "https://www.flickr.com/photos/nasacommons/14958818815/"
    PICTURE = "https://live.staticflickr.com/1/14958818815_"
    MAY = {"id": "14958818815", "_flickrModelRegistry": "photo-engagement-models", "canDownload": True}

    def links(self, *parts, url=URL):
        """What the reader finds, and the pages it asked for."""
        asked = []
        embed = f'<img src="{self.PICTURE}abc_b.jpg"><img src="{self.PICTURE}def_6k.jpg"><img src="{self.PICTURE}def_k.jpg"><img src="{self.PICTURE[:-12]}9_x_6k.jpg">'
        with mock.patch.object(save, "read_page", lambda link: asked.append(link) or embed):
            return save.flickr_media(flickr_page(*parts), url), asked

    def test_the_largest_picture_first(self):
        links, asked = self.links(flickr_photo(), self.MAY)
        self.assertEqual(links, [[self.PICTURE + x for x in ("def_6k.jpg", "def_k.jpg", "abc_b.jpg", "abc.jpg", "abc_n.jpg")]])
        self.assertEqual(asked, ["https://embedr.flickr.com/photos/14958818815"])

    def test_only_what_the_page_shows_when_the_owner_says_no_to_downloads(self):
        for engagement in ({**self.MAY, "canDownload": False}, {**self.MAY, "id": "9"}):
            links, asked = self.links(flickr_photo(), engagement)
            self.assertEqual((links[0][0], asked), (self.PICTURE + "abc_b.jpg", []))
        # The browser showed a larger one. One of another picture doesn't count.
        shown = self.URL + "#grabbit-from=x&grabbit-image=" + save.quote(self.PICTURE + "def_h.jpg", safe="")
        self.assertEqual(self.links(flickr_photo(), url=shown)[0][0][0], self.PICTURE + "def_h.jpg")
        self.assertEqual(self.links(flickr_photo(), url=shown.replace("14958818815_", "9_"))[0][0][0], self.PICTURE + "abc_b.jpg")

    def test_a_video(self):
        links, asked = self.links(flickr_photo(mediaType="video"), self.MAY)
        self.assertEqual(links, [[self.URL + f"play/{size}/abc/" for size in ("1080p", "720p", "360p")]])
        self.assertEqual(asked, [])

    def test_a_private_picture(self):
        for page in (flickr_page(), "<html></html>", "modelExport: {broken"):
            with self.assertRaises(save.CantRead) as said:
                save.flickr_media(page, self.URL)
            self.assertEqual(save.explain([str(said.exception)], [])[0], "login")

    def test_words(self):
        dates = {"id": "14958818815", "_flickrModelRegistry": "photo-stats-models", "datePosted": "1409227200"}
        words = save.flickr_words(flickr_page(flickr_photo(), dates), self.URL)
        self.assertEqual({k: " ".join(v.split()) for k, v in words.items()},
                         {"uploader": "NASA on The Commons", "title": "First Flight", "description": "In 1903 & later",
                          "license": "No known copyright restrictions", "upload_date": "2014-08-28"})
        self.assertEqual(save.flickr_words(flickr_page(), self.URL)["uploader"], "nasacommons")

    def test_its_picture_server_is_told_that_curl_asks(self):
        self.assertEqual(save.agent(self.PICTURE + "def_6k.jpg"), [])
        self.assertEqual(save.agent(self.URL), ["-A", save.USER_AGENT])


def tumblr_image(name, *widths, **more):
    return {"type": "image", "media": [{"url": f"https://64.media.tumblr.com/{name}/s{w}.jpg", "width": w, "height": w} for w in widths], **more}


def tumblr_page(content, trail=(), layout=(), **more):
    post = {"objectType": "post", "id": "836268728316559360", "blog": {"name": "nasa"}, "timestamp": 1787702400,
            "content": content, "trail": list(trail), "layout": list(layout), **more}
    other = {"objectType": "post", "id": "1111111111", "blog": {"name": "b"}, "content": [tumblr_image("other", 500)]}
    state = {"PeeprRoute": {"initialTimeline": {"objects": [other, post]}}}
    return f'<script type="application/json" id="___INITIAL_STATE___">{json.dumps(state)}</script>'


class Tumblr(unittest.TestCase):
    URL = "https://www.tumblr.com/nasa/836268728316559360"
    TEXT = {"type": "text", "text": "Hello"}
    YOUTUBE = {"type": "video", "provider": "youtube", "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
               "poster": [{"url": "https://64.media.tumblr.com/still.jpg", "width": 480, "height": 360}]}
    FILM = {"type": "video", "provider": "tumblr", "url": "https://va.media.tumblr.com/a_480.mp4", "media": {"url": "https://va.media.tumblr.com/a_720.mp4"}}
    SOUND = {"type": "audio", "provider": "tumblr", "url": "https://a.tumblr.com/a.mp3", "media": {"url": "https://a.tumblr.com/a.mp3"}}

    def first(self, content, **more):
        return [links[0].split("tumblr.com/")[1] for links in save.tumblr_media(tumblr_page(content, **more), self.URL)]

    def test_all_pictures_and_videos_in_the_order_they_are_shown(self):
        content = [tumblr_image("a", 100, 2048, 540), self.TEXT, self.FILM, tumblr_image("b", 1280), self.YOUTUBE]
        self.assertEqual(self.first(content), ["a/s2048.jpg", "a_720.mp4", "b/s1280.jpg"])
        rows = [{"type": "rows", "display": [{"blocks": [3, 0]}, {"blocks": [1]}, {"blocks": [2, 99]}]}]
        self.assertEqual(self.first(content, layout=rows), ["b/s1280.jpg", "a/s2048.jpg", "a_720.mp4"])

    def test_a_reblog_has_what_it_shows(self):
        trail = [{"blog": {"name": "maker"}, "content": [tumblr_image("theirs", 500)], "post": {"timestamp": 1700000000}}]
        self.assertEqual(self.first([self.TEXT], trail=trail), ["theirs/s500.jpg"])
        self.assertEqual(self.first([tumblr_image("own", 500)], trail=trail), ["theirs/s500.jpg", "own/s500.jpg"])
        self.assertEqual(save.tumblr_words(tumblr_page([self.TEXT], trail=trail), self.URL),
                         {"uploader": "maker", "title": None, "description": "", "upload_date": "2023-11-14"})

    def test_without_pictures(self):
        for content in ([self.YOUTUBE], [self.TEXT, {"type": "link", "url": self.YOUTUBE["url"]}]):
            with self.assertRaises(save.Elsewhere) as at:
                self.first(content)
            self.assertEqual(str(at.exception), self.YOUTUBE["url"])
        card = {"type": "link", "url": "https://www.npr.org/1", "poster": [{"url": "https://64.media.tumblr.com/card.jpg", "width": 540, "height": 304}]}
        self.assertEqual(self.first([self.TEXT, card]), ["card.jpg"])
        self.assertEqual(self.first([card, self.SOUND]), ["a.mp3"])
        with self.assertRaises(save.CantRead) as said:
            self.first([self.TEXT])
        self.assertEqual(save.explain([str(said.exception)], [])[0], "nomedia")
        self.assertEqual(save.tumblr_media("<html></html>", self.URL), [])

    def test_words(self):
        content = [{**self.TEXT, "subtype": "heading1", "text": "Title"}, tumblr_image("a", 500), self.TEXT, {**self.TEXT, "text": "Bye"}]
        self.assertEqual(save.tumblr_words(tumblr_page(content), self.URL),
                         {"uploader": "nasa", "title": "Title", "description": "Hello\nBye", "upload_date": "2026-08-26"})

    def test_the_page_that_is_the_same_for_all_blogs(self):
        self.assertEqual(save.page_address("tumblr", "https://nasa.tumblr.com/post/836268728316559360"), self.URL)
        self.assertEqual(save.page_address("tumblr", self.URL), self.URL)

    def test_a_blog_with_an_address_of_its_own(self):
        tag = '<link rel="alternate" href="android-app://com.tumblr/tumblr/x-callback-url/blog?blogName=nevver%26postID=8371" />'
        link, asked = "https://thisisnthappiness.com/post/837180140905775104", []

        def on(url, page):
            with mock.patch.object(save, "read_page", lambda x: asked.append(x) or page):
                return save.on_tumblr(url)
        self.assertEqual(on(link + "/done-and-dusted", tag), "https://nevver.tumblr.com/post/837180140905775104")
        self.assertEqual(on(link, "<html></html>"), link)
        self.assertEqual(len(asked), 2)
        for other in ("https://example.com/post/12", "https://example.com/a/post/837180140905775104", "https://example.com/837180140905775104"):
            self.assertEqual(on(other, tag), other)
        self.assertEqual(len(asked), 2)  # Nobody else is asked.

    def read(self, landed, page, *jar, visitors=False):
        """page_main() with one answer from the web. Returns its exit code, what it left, what it said and how often it asked."""
        asked = []

        def ask(cmd, found):
            asked.append(cmd)
            let_in = visitors or "-b" in cmd or not jar
            return None, (page if let_in else "") + f"\n200 {landed if let_in else 'https://www.tumblr.com/login_required/nasa'}", 0, ""

        def run(cmd, **kwargs):
            Path(cmd[cmd.index("-o") + 1]).write_bytes(b"x")
            return mock.Mock(returncode=0)

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "page_as_it_comes", ask), \
                mock.patch.object(save.subprocess, "run", run), mock.patch.object(save, "name_by_type"), mock.patch.object(save.time, "sleep"), mock.patch("sys.stderr", new_callable=__import__("io").StringIO) as err:
            done = save.page_main(["tumblr", self.URL, tmp + "/p", *jar])
            left = {p.name: p.read_text() for p in Path(tmp).iterdir() if p.is_file() and "page" not in p.name}
        return done, left, err.getvalue(), len(asked)

    def test_page_main_keeps_the_words(self):
        done, left, _, _ = self.read(self.URL, tumblr_page([tumblr_image("a", 500), self.TEXT]))
        self.assertEqual((done, json.loads(left["words.json"])["uploader"]), (0, "nasa"))
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "words.json").write_text(left["words.json"])
            path = Path(tmp, "p", "001.jpg")
            known = save.known_about(save.parse(self.URL), tmp, "p", [path], save.account_from(tmp, "p"))[path]
        self.assertEqual(known, {"caption": "Hello", "date": "2026-08-26", "credit": "@nasa / Tumblr", "page": self.URL})

    def test_page_main_with_a_video_from_another_site(self):
        done, left, _, asked = self.read(self.URL, tumblr_page([self.YOUTUBE]))
        self.assertEqual((done, left["elsewhere"], asked), (1, self.YOUTUBE["url"], 1))

    def test_page_main_was_sent_to_a_login_page(self):
        """Threads and LinkedIn do that also when the post is gone, so it can't be said that it has no pictures."""
        for reader, url, landed in (("threads", "https://www.threads.com/@nasa/post/AAAAAAAAAAA", "https://www.threads.com/login/"),
                                    ("linkedin", "https://www.linkedin.com/feed/update/urn:li:activity:7000000000000000000/",
                                     "https://www.linkedin.com/signup/cold-join?session_redirect=https%3A%2F%2Fwww%2Elinkedin%2Ecom%2Ffeed")):
            for landed, reason in ((landed, "hidden"), (url, "nomedia")):
                with self.subTest(landed), tempfile.TemporaryDirectory() as tmp, mock.patch.object(save.time, "sleep"), \
                        mock.patch.object(save, "page_as_it_comes", lambda *_: (None, f"<html></html>\n200 {landed}", 0, "")), \
                        mock.patch("sys.stderr", new_callable=__import__("io").StringIO) as err:
                    self.assertEqual(save.page_main([reader, url, tmp + "/p"]), 1)
                    self.assertEqual(save.explain([err.getvalue()], [])[0], reason)

    def test_page_main_only_uses_the_login_when_it_must(self):
        done, _, said, asked = self.read("https://www.tumblr.com/login_required/nasa", "<html></html>")
        self.assertEqual((done, asked, save.explain([said], [])[0]), (1, 1, "login"))
        done, _, _, asked = self.read(self.URL, tumblr_page([tumblr_image("a", 500)]), "/cookies.txt")
        self.assertEqual((done, asked), (0, 2))
        done, _, _, asked = self.read(self.URL, tumblr_page([tumblr_image("a", 500)]), "/cookies.txt", visitors=True)
        self.assertEqual((done, asked), (0, 1))

    def test_the_link_is_followed_to_the_other_site(self):
        asked = []

        def alone(post):
            asked.append(post["key"])
            return save.result(False, "", reason="elsewhere") | {"elsewhere": self.YOUTUBE["url"]} if len(asked) == 1 else save.result(True, "Saved")
        with mock.patch.object(save, "download_alone", alone):
            self.assertEqual(save.save_post(self.URL)["message"], "Saved")
        self.assertEqual(asked, ["Tumblr_836268728316559360", "YT_dQw4w9WgXcQ"])

    def test_pages_with_many_posts(self):
        for link in ("https://www.flickr.com/", "https://www.flickr.com/photos/gsfc/albums/72177720307039066", "https://www.flickr.com/search/?text=x",
                     "https://www.flickr.com/groups/central/pool/", "https://www.tumblr.com/", "https://www.tumblr.com/nasa", "https://www.tumblr.com/dashboard",
                     "https://www.tumblr.com/nasa/archive", "https://www.tumblr.com/tagged/space", "https://nasa.tumblr.com/", "https://nasa.tumblr.com/tagged/space"):
            with self.subTest(link=link), mock.patch.object(save, "download_alone", side_effect=AssertionError):
                self.assertEqual(save.save_post(link)["message"], "This page has many posts. Open the one you want first.")


class Overrides(unittest.TestCase):
    """GRABBIT_SUPPORT and GRABBIT_FOLDER keep tests out of the real settings and save folder."""

    def test_environment(self):
        import subprocess, sys
        with tempfile.TemporaryDirectory() as tmp:
            support, folder = Path(tmp) / "support", Path(tmp) / "saved"
            support.mkdir()
            (support / "config.json").write_text(json.dumps({"folder": str(Path(tmp) / "from-config")}))
            script = ("import importlib.util, sys; spec = importlib.util.spec_from_file_location('s', sys.argv[1]); "
                      "m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); print(m.SUPPORT); print(m.ROOT)")
            run = lambda env: subprocess.run([sys.executable, "-I", "-c", script, str(ROOT / "save.py")],
                                             capture_output=True, text=True, env=env, check=True).stdout.split("\n")
            out = run({"HOME": tmp, "GRABBIT_SUPPORT": str(support), "GRABBIT_FOLDER": str(folder)})
            self.assertEqual(out[:2], [str(support), str(folder)])
            out = run({"HOME": tmp, "GRABBIT_SUPPORT": str(support)})
            self.assertEqual(out[:2], [str(support), str(Path(tmp) / "from-config")])
