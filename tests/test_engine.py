"""File names, duplicates, progress and the result fields the app keeps in its history.
Run with: python3 -m unittest discover -s tests"""
import ast
import base64
import contextlib
import errno
import gzip
import hashlib
import http.server
import importlib.util
import io
import json
import math
import os
import re
import shlex
import shutil
import signal
import stat
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.parse
import zlib
from pathlib import Path
from unittest import mock

HOME = tempfile.TemporaryDirectory(prefix="grabbit-home-")  # No test may find a login in a browser on this Mac.
os.environ["HOME"] = HOME.name
ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("save_engine", ROOT / "save.py")
save = importlib.util.module_from_spec(spec)
spec.loader.exec_module(save)


def AS_IT_CAME():
    """The settings for tests that look at what was fetched: nothing is written in the files, or made of them."""
    return {"details": False, "commonPictures": False}


def the_page(text, after="", code=0):
    """In place of page_as_it_comes(): this page, whole at once."""
    def page(cmd, found):
        answer = "</script>" in text and found(text)
        return (answer, text, 0, "") if answer else (None, text + after, code, "")
    return mock.patch.object(save, "page_as_it_comes", page)


class Source(unittest.TestCase):
    @unittest.skipUnless(Path("/Library/Developer/CommandLineTools/usr/bin/python3").exists(), "Apple's Python isn't here")
    def test_the_python_from_apple_can_read_it(self):
        """A build without the tools runs save.py with that one, which is older than the one inside Grabbit."""
        run = subprocess.run(["/usr/bin/python3", "-I", "-c", "import ast, sys; ast.parse(open(sys.argv[1]).read())", str(ROOT / "save.py")],
                             capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr[-300:])

    def test_no_name_is_used_twice(self):
        """Python keeps the last of two functions with the same name, and says nothing. Two branches had one each."""
        tree = ast.parse((ROOT / "save.py").read_text())
        names = [node.name for node in tree.body if isinstance(node, (ast.FunctionDef, ast.ClassDef))]
        names += [target.id for node in tree.body if isinstance(node, ast.Assign) for target in node.targets if isinstance(target, ast.Name)]
        self.assertEqual(sorted(names), sorted(set(names)))


class Naming(unittest.TestCase):
    def test_default_name_is_unchanged(self):
        self.assertEqual(save.file_stem("Instagram_C0ffee", 1, None, "date", "2026-12-21"),
                         "2026-12-21_Instagram_C0ffee_01")
        # An account is only used when the naming asks for it.
        self.assertEqual(save.file_stem("Instagram_C0ffee", 2, "natgeo", "date", "2026-12-21"),
                         "2026-12-21_Instagram_C0ffee_02")

    def test_account_namings(self):
        self.assertEqual(save.file_stem("Instagram_C0ffee", 1, "natgeo", "date-account", "2026-12-21"),
                         "2026-12-21_@natgeo_Instagram_C0ffee_01")
        self.assertEqual(save.file_stem("YouTube_abc", 3, "@RickAstleyYT", "account-date", "2026-12-21"),
                         "@RickAstleyYT_2026-12-21_YouTube_abc_03")
        # Without a known account, the default name.
        self.assertEqual(save.file_stem("Web_1234", 1, None, "date-account", "2026-12-21"),
                         "2026-12-21_Web_1234_01")
        # An unknown naming falls back to the default.
        self.assertEqual(save.file_stem("Web_1234", 1, "x", "nonsense", "2026-12-21"), "2026-12-21_Web_1234_01")

        self.assertEqual(save.file_stem("IG_abc", 1, "x", [], "2026-12-21"), "2026-12-21_IG_abc_01")

    def test_account_tag_is_a_plain_file_name(self):
        self.assertEqual(save.account_tag("@natgeo"), "natgeo")
        self.assertEqual(save.account_tag("u/spez"), "spez")
        self.assertEqual(save.account_tag("Rick Astley"), "Rick_Astley")
        self.assertEqual(save.account_tag("Bjørn Ærøskøbing"), "Bjorn_AEroskobing")
        self.assertEqual(save.account_tag("Café/../*?"), "Cafe")
        self.assertEqual(save.account_tag("..."), None)
        self.assertEqual(save.account_tag(""), None)
        self.assertEqual(save.account_tag(None), None)
        self.assertLessEqual(len(save.account_tag("a" * 200)), 40)

    def test_duplicates_are_found_under_every_naming(self):
        key = "Instagram_C0ffee"
        for naming in save.NAMINGS:
            for account in (None, "natgeo", "nat_geo_travel", "Rick Astley"):
                with self.subTest(naming=naming, account=account), tempfile.TemporaryDirectory() as tmp:
                    folder = Path(tmp)
                    name = save.file_stem(key, 1, account, naming, "2026-01-02") + ".jpg"
                    (folder / name).write_bytes(b"x")
                    self.assertEqual([p.name for p in save.already_saved(folder, key)], [name])

    def test_post_id_containing_another_post_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "2026-01-02_@someone_IG_abc_IG_xyz_01.jpg"
            path.write_bytes(b"old")
            self.assertEqual(save.already_saved(root, "IG_abc_IG_xyz"), [path])
            self.assertEqual(save.already_saved(root, "IG_xyz"), [])
            # The same name could also have come from the account someone_IG_abc.
            source = save.plistlib.dumps(["https://instagram.com/p/xyz/"]).hex().encode()
            with mock.patch.object(subprocess, "check_output", return_value=source):
                self.assertEqual(save.already_saved(root, "IG_xyz"), [path])
                self.assertEqual(save.already_saved(root, "IG_abc_IG_xyz"), [])

    def test_duplicates_ignore_other_posts_and_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for name in ("2026-01-02_Instagram_C0ffee2_01.jpg",    # another post
                         "2026-01-02_Foo_Instagram_C0ffee_01.jpg",  # another key that ends the same
                         "2026-01-02_Instagram_C0ffee_01.json",     # not a picture or video
                         "Instagram_C0ffee_01.jpg",                 # no date
                         "notes_Instagram_C0ffee_01.jpg"):
                (folder / name).write_bytes(b"x")
            (folder / "2026-01-02_Instagram_C0ffee_02.jpg").write_bytes(b"")  # empty
            self.assertEqual(save.already_saved(folder, "Instagram_C0ffee"), [])
            (folder / "2026-01-02_Instagram_C0ffee_01.jpg").write_bytes(b"x")
            (folder / "@natgeo_2026-01-03_Instagram_C0ffee_02.mp4").write_bytes(b"x")
            self.assertEqual([p.name for p in save.already_saved(folder, "Instagram_C0ffee")],
                             ["2026-01-02_Instagram_C0ffee_01.jpg", "@natgeo_2026-01-03_Instagram_C0ffee_02.mp4"])


class Accounts(unittest.TestCase):
    def test_account_in_metadata(self):
        # yt-dlp: YouTube handle, Instagram's username is in "channel" (uploader_id is a number).
        self.assertEqual(save.account_in({"uploader_id": "@RickAstleyYT", "uploader": "Rick Astley"}), "@RickAstleyYT")
        self.assertEqual(save.account_in({"uploader_id": "1234567", "channel": "natgeo", "uploader": "Nat Geo"}), "natgeo")
        self.assertEqual(save.account_in({"uploader_id": "UCuAXFkgsw1L7xaCfnd5JJOw", "uploader": "Rick Astley"}),
                         "Rick Astley")
        self.assertEqual(save.account_in({"uploader_id": None, "channel": None, "uploader": "spez"}), "spez")
        # gallery-dl: Instagram, X, Pinterest, Behance, Reddit.
        self.assertEqual(save.account_in({"username": "natgeo", "owner_id": "123"}), "natgeo")
        # The handle, and not the display name, which each of them has under the name the other one uses for the handle.
        tiktok = {"uploader_id": "7664638705177150477", "channel": "NASA", "uploader": "nasa", "webpage_url": "https://www.tiktok.com/@nasa/video/7720719284049022221"}
        self.assertEqual(save.account_in(tiktok), "nasa")
        instagram = {"uploader_id": "528817151", "channel": "nasa", "uploader": "NASA", "webpage_url": "https://www.instagram.com/p/Dg0iHhQK_Q9/"}
        self.assertEqual(save.account_in(instagram), "nasa")
        self.assertEqual(save.account_in({"uploader": "Kari", "webpage_url": "https://[broken"}), "Kari")
        self.assertEqual(save.account_in({"author": {"name": "jack", "nick": "Jack"}}), "jack")
        self.assertEqual(save.account_in({"pinner": {"username": "pinfan", "full_name": "Pin Fan"}}), "pinfan")
        self.assertEqual(save.account_in({"owners": [{"username": "studio", "display_name": "Studio"}]}), "studio")
        self.assertEqual(save.account_in({"author": "[deleted]"}), None)
        # The Internet Archive: an email address goes neither in the file nor in its name.
        self.assertEqual(save.account_in({"uploader_id": "ola@example.net", "uploader": "ola@example.net", "creator": "Ola Nordmann"}), "Ola Nordmann")
        self.assertEqual(save.account_in({"uploader_id": "@ola@example.social"}), "@ola@example.social")
        self.assertEqual(save.account_in({"uploader_id": "https://example.com/person", "channel": "person"}), "person")
        # Cut in the middle of an emoji. The whole one stays.
        self.assertEqual(save.account_in({"uploader": "Kari \U0001f600 \ud83d"}), "Kari \U0001f600")
        self.assertEqual(save.account_in({"uploader_id": "\ud83d", "uploader": "Kari"}), "Kari")
        self.assertEqual(save.account_in({}), None)
        self.assertEqual(save.account_in(["not", "a", "dict"]), None)

    def test_account_from_downloader_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(save.account_from(tmp))
            (Path(tmp) / "g").mkdir()
            (Path(tmp) / "g" / "1.jpg.json").write_text(json.dumps({"username": "fromgallery"}))
            self.assertEqual(save.account_from(tmp), "fromgallery")
            # yt-dlp's file wins, and a broken line doesn't stop it.
            (Path(tmp) / save.ACCOUNT_FILE).write_text('not json\n{"uploader_id": "@handle"}\n')
            self.assertEqual(save.account_from(tmp), "@handle")
            self.assertEqual(save.account_from(tmp, "g"), "fromgallery")
            self.assertEqual(save.account_from(tmp, "v"), "@handle")
            self.assertIsNone(save.account_from(tmp, "f"))

    def test_a_page_reader_takes_the_account_from_the_link(self):
        self.assertEqual(save.account_in_link("https://www.threads.com/@natgeo/post/abc"), "natgeo")
        self.assertEqual(save.account_in_link("https://bsky.app/profile/nytimes.com/post/3n5f6zkhwwn2b"), "nytimes.com")
        self.assertIsNone(save.account_in_link("https://bsky.app/profile/did:plc:a4pqq234yw7fqbddawjo7y35/post/3n5f6zkhwwn2b"))
        self.assertIsNone(save.account_in_link("https://www.linkedin.com/feed/update/urn:li:activity:1/"))
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "ROOT", Path(tmp)), \
                mock.patch.object(save, "load_config", AS_IT_CAME), \
                mock.patch.object(save, "build_commands",
                                  return_value=([(["/bin/sh", "-c", "mkdir -p p; printf a > p/1.jpg"], "p")], [])), \
                mock.patch.object(save, "with_extras", lambda cmd, sub: cmd):
            answer = save.download(save.parse("https://www.threads.com/@natgeo/post/abc"))
        self.assertEqual((answer["ok"], answer["account"]), (True, "natgeo"))

    def test_downloaders_are_asked(self):
        ytdlp = ["yt-dlp", "--ignore-config", "-o", "v/%(autonumber)s.%(ext)s", "https://youtu.be/x"]
        cmd = save.with_extras(ytdlp, "v")
        self.assertEqual(cmd[-1], "https://youtu.be/x")
        self.assertIn("--progress-template", cmd)
        self.assertIn("--newline", cmd)
        self.assertIn("--print-to-file", cmd)
        self.assertEqual(save.with_extras(["gallery-dl", "-D", "g", "https://x"], "g"),
                         ["gallery-dl", "-D", "g", "--write-metadata", "https://x"])
        curl = ["/usr/bin/curl", "-o", "f/download", "https://x/a.jpg"]
        self.assertEqual(save.with_extras(curl, "f"), curl)
        self.assertEqual(ytdlp[-1], "https://youtu.be/x")  # The original is left alone.


class Progress(unittest.TestCase):
    def test_progress_values(self):
        self.assertEqual(save.progress_values("GRABBIT-PROGRESS 42.1\n[download] x\nGRABBIT-PROGRESS 100.0"),
                         [42.1, 100.0])
        self.assertEqual(save.progress_values("GRABBIT-PROGRESS NA\nGRABBIT-PROGRESS 7"), [7.0])
        self.assertEqual(save.progress_values("GRABBIT-PROGRESS 140"), [100.0])
        self.assertEqual(save.progress_values("nothing here"), [])

    def test_how_much_of_a_plain_file_has_come(self):
        """From a real server, that first sends curl on to another address, and then takes its time."""
        class Slow(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path == "/film":
                    self.send_response(302)
                    self.send_header("Location", "/there")
                    self.send_header("Content-Length", "5")
                    self.end_headers()
                    self.wfile.write(b"moved")
                    return
                self.send_response(200)
                if self.path == "/there":
                    self.send_header("Content-Length", "400000")
                self.end_headers()
                for _ in range(8):
                    self.wfile.write(b"x" * 50000)
                    self.wfile.flush()
                    time.sleep(.22)

            def log_message(self, *_):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Slow)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        for path, says in (("film", True), ("unknown", False)):
            told = []
            with tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "tell", lambda kind, value: told.append(float(value))):
                file = Path(tmp) / "f"
                code, _, err = save.run_download(["/usr/bin/curl", "-q", "-fsSL", "-o", str(file), f"http://127.0.0.1:{server.server_port}/{path}"],
                                                 tmp, time.monotonic() + 10)
                self.assertEqual((code, err, file.stat().st_size), (0, "", 400000))
            self.assertEqual((bool(told), told), (says, sorted(told)))
            self.assertTrue(not says or 25 < told[0] < told[-1] <= 100, told)

    def test_run_download_passes_progress_on(self):
        script = ("mkdir -p v; for p in 0.0 12.5 12.9 50.0 NA 100.0; do "
                  "echo \"GRABBIT-PROGRESS $p\"; echo data >> v/file; sleep 0.05; done; "
                  "echo 'ERROR: something' >&2")
        told = []
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(save, "tell", lambda kind, value="": told.append((kind, value))):
            code, _, err = save.run_download(["/bin/sh", "-c", script], tmp, time.monotonic() + 10)
        self.assertEqual(code, 0)
        # One line per whole percent, and the error output stays apart from it.
        self.assertEqual(told, [("GRABBIT-PROGRESS", "0.0"), ("GRABBIT-PROGRESS", "12.5"),
                                ("GRABBIT-PROGRESS", "50.0"), ("GRABBIT-PROGRESS", "100.0")])
        self.assertIn("ERROR: something", err)
        self.assertNotIn("GRABBIT-PROGRESS", err)

    def test_the_percentage_never_goes_back(self):
        """yt-dlp fetches the sound after the picture, and changes its mind about how large a video in pieces is."""
        script = "for p in 7.1 1.7 38.4 37.2 100.0 0.2 60.0 100.0; do echo \"GRABBIT-PROGRESS $p\"; done"
        told = []
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "tell", lambda kind, value="": told.append(value)):
            save.run_download(["/bin/sh", "-c", script], tmp, time.monotonic() + 10)
        self.assertEqual(told, ["7.1", "38.4", "100.0"])

    def test_cancel_during_launch_reaps_the_child(self):
        launch = subprocess.Popen
        children = []

        def cancel(*args, **kwargs):
            children.append(launch(*args, **kwargs))
            signal.raise_signal(signal.SIGTERM)
            return children[-1]

        previous = signal.signal(signal.SIGTERM, save.stop)
        try:
            with tempfile.TemporaryDirectory() as tmp, mock.patch.object(subprocess, "Popen", cancel):
                with self.assertRaises(save.Stopped):
                    save.run_download(["/bin/sleep", "10"], tmp, time.monotonic() + 20)
                self.assertIsNotNone(children[0].poll())
        finally:
            signal.signal(signal.SIGTERM, previous)
            for child in children:
                if child.poll() is None:
                    child.kill()
                    child.wait()

    def test_cancel_twice(self):
        """Someone who quits after Cancel, or presses it again. That stopped the clean-up, and a hidden folder was left."""
        previous = signal.signal(signal.SIGTERM, save.stop)
        self.addCleanup(signal.signal, signal.SIGTERM, previous)
        for held in False, True:  # The first one can come while something is finished first.
            done = []
            signal.signal(signal.SIGTERM, save.stop)
            with self.subTest(held=held), self.assertRaises(save.Stopped), contextlib.ExitStack() as after:
                after.callback(lambda: (signal.raise_signal(signal.SIGTERM), done.append("cleaned up")))
                with save.defer_stop() if held else contextlib.nullcontext():
                    signal.raise_signal(signal.SIGTERM)
            self.assertEqual(done, ["cleaned up"])

    def test_cancel_just_as_the_download_ends(self):
        # macOS then says that Grabbit isn't allowed to stop it. That came instead of the cancel, and the next tool was started.
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(save.Stopped):
            with save.downloader(["/usr/bin/true"], tmp, None, None) as proc:
                time.sleep(0.3)
                proc.poll = lambda: None  # It hadn't ended when Grabbit looked.
                raise save.Stopped()

    def test_cancel_while_reading_the_login(self):
        # Reading cookies can wait for the Keychain, and goes on without them after an error.
        with mock.patch.object(save, "has_cookies", return_value=True), \
                mock.patch.object(save, "cookie_file"), mock.patch.object(save, "only_one", lambda *a: save.nullcontext()), \
                mock.patch.object(save, "site_cookies", side_effect=save.Stopped):
            with self.assertRaises(save.Stopped):
                save.cookie_args({"cookiesFrom": "aside"}, "https://example.com/")

    def test_old_files_do_not_extend_a_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "previous-page.html").write_text("old")
            deadline = time.monotonic() + 3
            _, end, _ = save.run_download(["/usr/bin/true"], tmp, deadline)
            self.assertEqual(end, deadline)

    def test_working_on_what_has_arrived_may_take_time(self):
        # ffmpeg moves the index of a finished video to the front. It doesn't grow meanwhile, and on a slow drive
        # that takes longer than the limit for a quiet downloader.
        said = "echo 'GRABBIT-WORKING started'; sleep 1.2; echo 'GRABBIT-WORKING finished'"
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "IDLE_SECONDS", 0.5):
            code, _, _ = save.run_download(["/bin/sh", "-c", said], tmp, time.monotonic() + 0.5)
            self.assertEqual(code, 0)
            # And then the limit is back, for the next file.
            with self.assertRaises(save.subprocess.TimeoutExpired):
                save.run_download(["/bin/sh", "-c", said + "; sleep 5"], tmp, time.monotonic() + 0.5)
        self.assertIn("postprocess:GRABBIT-WORKING %(progress.status)s", save.with_extras(["yt-dlp", "url"], "v"))

    def test_quiet_downloader_still_times_out(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "IDLE_SECONDS", 0.5), \
                mock.patch.object(save, "tell", lambda *a: None):
            with self.assertRaises(save.subprocess.TimeoutExpired):
                # Progress lines alone are not progress: no file grows.
                save.run_download(["/bin/sh", "-c", "while :; do echo 'GRABBIT-PROGRESS 1'; sleep 0.1; done"],
                                  tmp, time.monotonic() + 0.5)

    def test_a_picture_that_stops_does_not_take_the_others_with_it(self):
        """The reader of a post's page gives up on it by itself, a little later than for one file alone."""
        # Between one limit and two, and well away from both: a busy Mac sees the file late.
        wait = "import time; open('a', 'w').write('x'); time.sleep(2.4)"
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "IDLE_SECONDS", 1.5):
            with self.assertRaises(save.subprocess.TimeoutExpired):
                save.run_download([sys.executable, "-c", wait], tmp, time.monotonic() + 10)
            Path(tmp, "a").unlink()
            code, _, _ = save.run_download([sys.executable, "-c", wait, save.PAGE_RUNNER], tmp, time.monotonic() + 10)
            self.assertEqual(code, 0)
        self.assertIn(save.PAGE_RUNNER, save.page_command("mastodon", "https://mastodon.social/@a/1", "/nowhere", []))

    def test_engine_prints_progress_on_stderr_only(self):
        code = ("import importlib.util, sys\n"
                f"spec = importlib.util.spec_from_file_location('s', {str(ROOT / 'save.py')!r})\n"
                "s = importlib.util.module_from_spec(spec); spec.loader.exec_module(s)\n"
                "s.tell(s.PROGRESS, '42.0'); print('{}')\n")
        run = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, timeout=30)
        self.assertEqual(run.stdout, "{}\n")
        self.assertEqual(run.stderr, "GRABBIT-PROGRESS 42.0\n")


class Results(unittest.TestCase):
    def test_queued_image_keeps_its_original_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            support = root / "Library/Application Support/Grabbit"
            support.mkdir(parents=True)
            (support / "config.json").write_text(json.dumps({"folder": str(root / "new")}))
            output = subprocess.check_output([sys.executable, "-I", str(ROOT / "save.py"), "png", str(root / "old")],
                                             input=b"image", env={"HOME": tmp, "PATH": "/usr/bin:/bin"})
            path = Path(json.loads(output)["files"][0])
            self.assertEqual(path.parent, root / "old")
            self.assertEqual(path.read_bytes(), b"image")

    def test_result_has_history_fields(self):
        answer = save.result(True, "Saved", ["/a.jpg"], page="https://example.com/p", site="example.com",
                             account="someone")
        self.assertEqual(answer, {"ok": True, "message": "Saved", "files": ["/a.jpg"], "reason": None,
                                  "page": "https://example.com/p", "site": "example.com", "account": "someone", "credit": None})
        # Older fields keep their meaning, and the new ones are always there.
        self.assertEqual(set(save.result(False, "No")), {"ok", "message", "files", "reason", "page", "site", "account", "credit"})

    def test_a_settings_file_that_makes_no_sense(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "SUPPORT", Path(tmp)):
            for text in ("[1, 2]", "null", "{", '"x"'):
                (Path(tmp) / "config.json").write_text(text)
                self.assertEqual(save.load_config()["quality"], "compatible")

    def test_sweep_only_removes_old_leftovers_of_our_own(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "ROOT", Path(tmp)):
            root, old = Path(tmp), time.time() - 25 * 3600
            keep = [".grabbit-abcd1234", ".grabbit-notes", ".grabbit-6F9619FF-8B86-D011-B42D-00C04FC964FF",
                    "grabbit-abcdefgh", ".git", ".image-raw", "2026-12-21_Web_a_01.jpg"]
            for name in keep + [".grabbit-old_dir1", ".grabbit-link1234"]:
                if name != ".grabbit-link1234":
                    (root / name).mkdir()
                    (root / name / "file").write_text("x")
            (root / ".image-abcdefg1").write_text("x")
            (root / ".grabbit-link1234").symlink_to(root / ".git")
            for path in root.iterdir():
                if path.name != ".grabbit-abcd1234":  # This one is running now.
                    save.os.utime(path, (old, old), follow_symlinks=False)
            save.sweep()
            self.assertEqual({p.name for p in root.iterdir()}, set(keep) | {".grabbit-link1234"})
            self.assertTrue((root / ".git/file").exists())

    def test_sweep_on_a_drive_that_takes_the_notes_with_the_file(self):
        """exFAT and FAT: ._1.jpg goes when 1.jpg does, and Python up to 3.12 then stops halfway."""
        unlink = os.unlink

        def like_fat(name, **more):
            unlink(name, **more)
            with contextlib.suppress(OSError):  # Whichever of the two is listed first here.
                unlink(name[2:] if name.startswith("._") else "._" + name, **more)

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "ROOT", Path(tmp)):
            (left := Path(tmp, ".grabbit-abcd1234")).mkdir()
            for name in ("0.jpg", "._0.jpg", "1.jpg", "._1.jpg"):
                (left / name).write_text("x")
            os.utime(left, (0, 0))
            with mock.patch.object(save.os, "unlink", like_fat):
                save.sweep()
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_sound_is_saved_where_it_was_asked_for(self):
        import wave
        tiktok = save.parse("https://www.tiktok.com/@nasa/video/7720719284049022221")
        for post, ok in ((save.generic("https://example.com/song"), True), (tiktok, False)):
            def commands(post, tmp, config):
                with wave.open(tmp + "/sound.wav", "wb") as f:
                    f.setnchannels(1), f.setsampwidth(2), f.setframerate(8000), f.writeframes(bytes(800))
                return [(["/bin/sh", "-c", "mkdir v; cp sound.wav v/1.wav"], "v")], []
            with self.subTest(ok=ok), tempfile.TemporaryDirectory() as tmp, \
                    mock.patch.object(save, "ROOT", Path(tmp)), mock.patch.object(save, "build_commands", commands), \
                    mock.patch.object(save, "load_config", AS_IT_CAME), \
                    mock.patch.object(save, "with_extras", lambda cmd, sub: cmd):
                answer = save.download(post)
                self.assertEqual((answer["ok"], answer["reason"]), (ok, None if ok else "sound"))
                if ok:  # And found again.
                    self.assertTrue(save.download(post)["message"].startswith("Already in"))

    def shell(self, *scripts, link="https://example.com/page", kinds=None, folder=None):
        """What came of a download where each command is a line for the shell."""
        def commands(post, tmp, config):
            return [(["/bin/sh", "-c", "mkdir -p v f; " + script, *more], sub) for script, sub, *more in scripts], []
        with contextlib.ExitStack() as stack:
            if not folder:
                folder = Path(stack.enter_context(tempfile.TemporaryDirectory()))
            for name, what in {"ROOT": folder, "build_commands": commands, "load_config": AS_IT_CAME, "needs_conversion": lambda p: False,
                               "with_extras": lambda cmd, sub: cmd, **({"mime_type": kinds} if kinds else {})}.items():
                stack.enter_context(mock.patch.object(save, name, what))
            answer = save.download(save.generic(link))
            return answer, [Path(f).read_text() for f in answer["files"]], sorted(p.name for p in folder.glob("*"))

    def test_what_macos_writes_next_to_a_file_is_not_one_of_them(self):
        # On exFAT and FAT drives: "._1.mp4" next to "1.mp4", and it goes when that one does.
        kinds = lambda p: "video/mp4" if not p.name.startswith("._") else "application/octet-stream"
        answer, texts, _ = self.shell(("echo film > v/1.mp4; echo x > v/._1.mp4", "v"), kinds=kinds)
        self.assertEqual((answer["ok"], texts), (True, ["film\n"]))
        answer, texts, _ = self.shell(("echo film > f/download; echo x > f/._download", "f"), kinds=kinds)
        self.assertEqual((answer["ok"], texts), (True, ["film\n"]))

    def test_a_video_with_a_piece_missing_says_so(self):
        # The second time, without the flag, it goes on from where it was.
        first = 'case "$*" in *abort*) echo half > v/1.part; echo "ERROR: fragment 3 not found, unable to continue" >&2; exit 1;; esac; '
        gap = first + 'cat v/1.part > v/1.mp4; rm v/1.part; echo "[download] fragment not found; Skipping fragment 3 ..."'
        kinds = lambda p: "video/mp4"
        answer, texts, _ = self.shell((gap, "v", "x", save.WHOLE), kinds=kinds)
        self.assertEqual((answer["ok"], answer["reason"], texts), (True, "partial", ["half\n"]))
        self.assertIn("Some of the video didn't come through.", answer["message"])
        said = "Unable to download video: [Errno 2] No such file or directory: 'v/1.part-Frag2'"
        answer, *_ = self.shell((gap.replace("fragment 3 not found, unable to continue", said), "v", "x", save.WHOLE), kinds=kinds)
        self.assertEqual((answer["ok"], answer["reason"]), (True, "partial"))
        # It only took its time.
        answer, texts, _ = self.shell((first + "mv v/1.part v/1.mp4", "v", "x", save.WHOLE), kinds=kinds)
        self.assertEqual((answer["ok"], answer["reason"], answer["message"][:7]), (True, None, "Saved 1"))
        # yt-dlp says that it failed when a piece didn't come, also after it made a film of the rest.
        answer, texts, _ = self.shell((gap + "; exit 1", "v", "x", save.WHOLE), kinds=kinds)
        self.assertEqual((answer["ok"], answer["reason"], texts), (True, "partial", ["half\n"]))
        for left in "mv v/1.mp4 v/1.f1.mp4", 'echo "ERROR: Postprocessing: Conversion failed!" >&2':
            answer, texts, _ = self.shell((f"{gap}; {left}; exit 1", "v", "x", save.WHOLE), kinds=kinds)
            self.assertEqual((answer["ok"], texts), (False, []))
        # Nothing came, and nothing will.
        nothing = first.replace("echo half >", ": >") + "echo film > v/1.mp4"
        self.assertFalse(self.shell((nothing, "v", "x", save.WHOLE), kinds=kinds)[0]["ok"])
        # One that couldn't keep up gets to send them one at a time.
        cmd = ["yt-dlp", "--concurrent-fragments", "8", save.WHOLE, "link"]
        self.assertEqual(save.without_it(cmd, "HTTP Error 404: Not Found"), ["yt-dlp", "--concurrent-fragments", "8", "link"])
        self.assertEqual(save.without_it(cmd, "HTTP Error 503: Busy")[-3:], ["--concurrent-fragments", "1", "link"])
        with mock.patch.object(save, "ytdlp_command", return_value=["yt-dlp"]):
            commands = save.build_commands(save.generic("https://example.com/film"), "/nowhere", {})[0]
        self.assertEqual([save.WHOLE in cmd for cmd, sub in commands if sub == "v"], [True])

    def test_a_list_on_a_server_that_yt_dlp_knows(self):
        # It looks for a page with a video there, and finds none. The list was read already, and is all it needs.
        page, a_list = "https://example.com/page", "https://cdn.screen9.example/a.m3u8"
        link = page + "#grabbit-from=" + urllib.parse.quote(page, safe="") + "&grabbit-length=15.00&grabbit-stream=" + urllib.parse.quote(a_list, safe="")
        script = 'case "$*" in "--ies generic https:"*) echo film > v/1.mp4;; *) echo "ERROR: [{}] t: Failed to obtain m3u8 URL" >&2; exit 1;; esac'
        for name, asked, ok in (("Screen9", a_list, True), ("generic", a_list, False), ("Screen9", page, False)):
            with self.subTest(name=name, asked=asked), mock.patch.object(save, "video_codec", return_value="h264"):
                answer, texts, _ = self.shell((script.format(name), "v", "x", asked), link=link, kinds=lambda p: "video/mp4")
                self.assertEqual((answer["ok"], texts), (ok, ["film\n"] if ok else []))

    def test_a_link_that_does_not_say_what_it_holds(self):
        for kind, ok in (("video/mp4", True), ("image/png", True), ("application/pdf", False)):
            with self.subTest(kind=kind):
                answer, _, names = self.shell(("echo x > v/1.unknown_video", "v"), kinds=lambda p, kind=kind: kind)
                self.assertEqual((answer["ok"], [n[-4:] for n in names]), (ok, [save.EXTENSIONS[kind]] if ok else []))

    def test_a_drive_that_was_pulled_out_is_not_a_full_one(self):
        said = "echo 'curl: (23) Failure writing output to destination' >&2; exit 23"
        self.assertEqual(self.shell((said, "f"))[0]["reason"], "full")
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "drive"
            for words, sub in (said, "f"), ("echo 'ERROR: unable to write data' >&2; exit 1", "v"):
                with self.subTest(sub):
                    folder.mkdir()
                    self.assertEqual(self.shell((f"rm -r '{folder}'; {words}", sub), folder=folder)[0]["reason"], "folder")
            # What had come can be gone too, and then the file isn't there.
            with mock.patch.multiple(save, ROOT=folder, download=mock.Mock(side_effect=FileNotFoundError(2, "No such file", str(folder / "1.mp4")))):
                self.assertRaises(FileNotFoundError, save.save_post, "https://example.com/film.mp4")
                folder.mkdir()
                self.assertEqual(save.save_post("https://example.com/film.mp4")["reason"], "failed")

    def test_a_drive_that_was_pulled_out_while_the_downloader_waits(self):
        """curl on an exFAT drive goes on without a word. Grabbit said that the connection was at fault."""
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "IDLE_SECONDS", 0.5):
            folder = Path(tmp) / "drive"
            folder.mkdir()
            self.assertEqual(self.shell(("exec sleep 20", "f"), folder=folder)[0]["reason"], "timeout")
            self.assertEqual(self.shell((f"rm -r '{folder}'; exec sleep 20", "f"), folder=folder)[0]["reason"], "folder")

    def test_curl_that_cannot_write_says_so(self):
        """On a full exFAT drive it only finds out as it closes the file, and then prints nothing."""
        full = subprocess.CompletedProcess([], 23)
        real = save.downloader
        for script, code, said in (("exit 23", 23, True), ("exit 22", 22, False)):
            with self.subTest(script), tempfile.TemporaryDirectory() as tmp, \
                    mock.patch.object(save, "downloader", lambda cmd, *rest: real(["/bin/sh", "-c", script], *rest)):
                got, _, err = save.run_download(save.file_command("https://example.com/a.jpg", None, Path(tmp) / "a"), tmp, time.monotonic() + 9)
                self.assertEqual((got, save.explain([err], [])[0] == "full"), (code, said))
        # One of the pictures of a post, and one of those on a page.
        items, errors = [["https://example.com/1"]], io.StringIO()
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(save.PAGES, {"linkedin": (lambda text, url: items, False)}), \
                mock.patch.object(subprocess, "run", return_value=full), mock.patch.object(save, "tell"), the_page("page", "\n200"), contextlib.redirect_stderr(errors):
            save.page_main(["linkedin", "https://example.com/post", tmp + "/p"])
        self.assertEqual(save.explain([errors.getvalue()], [])[0], "full")
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(save, "downloader", lambda cmd, tmp, *rest: real(["/bin/sh", "-c", f"echo '23 {tmp}/0' >&2"], tmp, *rest)):
            with mock.patch.object(save, "tell"):
                came, err = save.fetch_pictures({"0": "https://example.com/1.jpg"}, None, tmp, 0, 1)
        self.assertEqual((came, save.explain([err], [])[0]), ([], "full"))

    def test_when_nobody_knows_why_there_is_still_something_to_try(self):
        link, page = "https://example.com/a", "#grabbit-from=https%3A%2F%2Fexample.com%2Fpage"
        strange = ("echo 'curl: (22) The requested URL returned error: 418' >&2; exit 22", "f")
        for ending, advice in ((".jpg", "Copy the picture in your browser and choose Save from Clipboard."),
                               (".mp4", "Try again. If that doesn't help, click Update next to Download tools in Grabbit's settings, under General.")):
            with self.subTest(ending):
                answer = self.shell(strange, link=link + ending + page)[0]
                self.assertEqual((answer["reason"], answer["message"]), ("failed", "Could not download this post. " + advice))
        # What the site said is the whole reason.
        said = self.shell(("echo 'ERROR: [NRK] 1: NRK said: Kommer om 10 dager' >&2; exit 1", "v"))[0]
        self.assertEqual(said["message"], "NRK says: Kommer om 10 dager.")
        # Something in Grabbit itself went wrong, and then a newer yt-dlp is no help.
        for error in FileNotFoundError(2, "No such file", "x"), OSError(5, "Input/output error"), subprocess.CalledProcessError(1, "ffmpeg"):
            with self.subTest(error=error), tempfile.TemporaryDirectory() as tmp, \
                    mock.patch.multiple(save, ROOT=Path(tmp), download=mock.Mock(side_effect=error)):
                self.assertIn("choose Report a Bug under Help", save.save_post(link + ".mp4")["message"])

    def test_no_room_to_put_a_film_together(self):
        """That takes as much room again, and yt-dlp only says that it failed. Everything was fetched once more, and then
        Grabbit didn't know why either."""
        post, failed = save.generic("https://example.com/page"), "echo film > v/1.f1.mp4; echo 'ERROR: Postprocessing: Conversion failed!' >&2; exit 1"
        room = lambda free: mock.patch.object(save.shutil, "disk_usage", return_value=mock.Mock(total=10 ** 9, free=free))
        for free, reason in ((1000, "full"), (17592185999360, "full"), (10 ** 8, "failed")):
            with self.subTest(free=free), room(free):
                answer, _, left = self.shell((failed, "v"))
                self.assertEqual((answer["reason"], left), (reason, []))
        # What it was made of is kept when it can't be converted, and then it's said why.
        for free, why in ((1000, "There wasn't room on the disk to convert it"), (10 ** 8, "A file couldn't be converted")):
            with self.subTest(free=free), room(free), tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "ROOT", Path(tmp)), \
                    mock.patch.object(save, "build_commands", return_value=([(["/bin/sh", "-c", "mkdir v; echo film > v/1.webm"], "v")], [])), \
                    mock.patch.object(save, "with_extras", lambda cmd, sub: cmd), mock.patch.object(save, "load_config", AS_IT_CAME), \
                    mock.patch.object(save, "needs_conversion", return_value=True), mock.patch.object(save, "tell"), \
                    mock.patch.object(save, "compatible_copy", side_effect=subprocess.CalledProcessError(1, "ffmpeg")), \
                    mock.patch.object(save, "mime_type", return_value="video/webm"), mock.patch.object(save, "other_sound", return_value=None):
                answer = save.download(post)
                self.assertEqual((answer["ok"], answer["reason"]), (True, "original"))
                self.assertIn(why, answer["message"])
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "sound_in", return_value=("opus", 2)), mock.patch.object(save, "tell"), \
                mock.patch.object(save, "compatible_sound", side_effect=subprocess.CalledProcessError(1, "ffmpeg")):
            film = Path(tmp) / "1.webm"
            film.write_bytes(b"film")
            with room(1000), self.assertRaises(OSError) as caught:
                save.just_sound(film, tmp, 1)
            self.assertEqual(caught.exception.errno, errno.ENOSPC)
            with room(10 ** 8), self.assertRaises(subprocess.CalledProcessError):
                save.just_sound(film, tmp, 1)

    def test_the_chip_reads_only_the_films_it_reads_as_well_as_ffmpeg_does(self):
        """Of a damaged AV1 film it makes a damaged picture and says that all is well. Then the original would be thrown away."""
        for film, chip in (("vp9 (Profile 0), yuv420p(tv, bt709)", True), ("vp9 (Profile 2), yuv420p10le(tv)", False), ("av1 (Main), yuv420p(tv)", False)):
            with self.subTest(film), mock.patch.object(save, "probe", return_value=f"Stream #0:0: Video: {film}, 1920x1080, 25 fps"), \
                    mock.patch.object(save.subprocess, "run", return_value=mock.Mock(returncode=0)) as run:
                save.compatible_copy("a.webm", "b.mp4")
                self.assertEqual("-hwaccel" in run.call_args[0][0], chip)

    def test_when_the_chip_cannot_read_a_film_it_still_writes_it(self):
        """It gives up when the picture changes size without a key frame. Without it, writing takes five times as long."""
        for size, ways in (("1920x1080", [(True, True), (False, True), (False, False)]), ("640x360", [(False, False)])):
            with self.subTest(size), mock.patch.object(save, "probe", return_value=f"Stream #0:0: Video: vp9 (Profile 0), yuv420p(tv), {size}, 25 fps"), \
                    mock.patch.object(save.subprocess, "run", side_effect=[mock.Mock(returncode=x) for x in [1] * (len(ways) - 1) + [0]]) as run:
                save.compatible_copy("a.webm", "b.mp4")
                self.assertEqual([("-hwaccel" in x[0][0], "h264_videotoolbox" in x[0][0]) for x in run.call_args_list], ways)

    def crowded(self, came, convert, free, config=None, about=""):
        """A post with this one file, on a drive with so much room. Returns the answer, and whether it was downloaded."""
        post, asked = save.generic("https://example.com/a.webm#grabbit-from=https%3A%2F%2Fexample.com%2Fpage" + about), []
        room = save.shutil.disk_usage("/")

        def commands(*args):
            asked.append(1)
            return [(["/bin/sh", "-c", 'mkdir v; cp "$0" v/1' + came.suffix, str(came)], "v")], []

        with mock.patch.multiple(save, ROOT=self.folder, load_config=lambda: config or {}, build_commands=commands, with_extras=lambda cmd, sub: cmd,
                                 compatible_copy=convert, video_codec=lambda p: "vp9", probe=lambda p: "", tell=mock.DEFAULT), \
                mock.patch.object(save.shutil, "disk_usage", return_value=room._replace(free=free)):
            return save.download(post), bool(asked)

    def test_what_there_was_no_room_to_convert_is_converted_the_next_time(self):
        """It said that it was here already, and stayed a film Premiere can't open."""
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        film = Path(self.enterContext(tempfile.TemporaryDirectory()), "film.webm")
        film.write_bytes(b"\x1a\x45\xdf\xa3 film")
        fails = mock.Mock(side_effect=subprocess.CalledProcessError(1, "ffmpeg"))
        works = mock.Mock(side_effect=lambda path, target: Path(target).write_bytes(b"\0\0\0\x18ftypmp42" + path.read_bytes()))
        names = lambda: sorted(p.suffix for p in self.folder.iterdir())
        about = "&grabbit-credit=Kari%20Nordmann"
        answer, asked = self.crowded(film, fails, 1000, about=about)
        self.assertEqual((answer["reason"], asked, names()), ("original", True, [".webm"]))
        self.assertTrue(answer["message"].endswith("There wasn't room on the disk to convert it, so you got the original. Free up some space, and grab it again."))
        old = Path(answer["files"][0])
        subprocess.run(["/usr/bin/xattr", "-w", "com.apple.metadata:_kMDItemUserTags", "red", str(old)], check=True)
        # Still no room. It isn't asked for from the site again.
        answer, asked = self.crowded(film, fails, 1000, about=about)
        self.assertEqual((answer["ok"], answer["reason"], asked, names()), (True, "original", False, [".webm"]))
        self.assertIn("There still isn't room on the disk to convert it.", answer["message"])
        # Someone who wants everything as it came, gets that.
        answer, asked = self.crowded(film, works, 10 ** 9, {"quality": "original"}, about=about)
        self.assertEqual((answer["message"][:10], answer["reason"], asked, names(), works.called), ("Already in", None, False, [".webm"], False))
        # Now there is.
        with mock.patch.object(save, "write_in") as write_in:
            answer, asked = self.crowded(film, works, 10 ** 9, about=about)
        self.assertEqual((answer["ok"], answer["reason"], asked, names()), (True, None, False, [".mp4"]))
        self.assertIn("Converted it in ", answer["message"])
        new = Path(answer["files"][0])
        self.assertEqual((new, new.read_bytes()[-4:]), (old.with_suffix(".mp4"), b"film"))
        self.assertEqual([said["credit"] for said in write_in.call_args[0][0].values()], ["Kari Nordmann"])
        # It is the same thing in Finder: where it's from, and what someone marked it with.
        self.assertEqual(save.note(new, "-p", name="com.apple.metadata:_kMDItemUserTags"), "red")
        self.assertIsNotNone(save.note(new, "-p", name="com.apple.metadata:kMDItemWhereFroms"))
        # And that was that.
        answer, asked = self.crowded(film, works, 10 ** 9, about=about)
        self.assertEqual((answer["message"][:10], answer["files"], asked, works.call_count), ("Already in", [str(new)], False, 1))

    def test_what_can_not_be_converted_is_only_tried_once_more(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        film = Path(self.enterContext(tempfile.TemporaryDirectory()), "film.webm")
        film.write_bytes(b"\x1a\x45\xdf\xa3 film")
        fails = mock.Mock(side_effect=subprocess.CalledProcessError(1, "ffmpeg"))
        self.crowded(film, fails, 1000)
        for tries in 2, 2:
            answer, asked = self.crowded(film, fails, 10 ** 9)
            self.assertEqual((answer["message"][:10], answer["reason"], asked, fails.call_count), ("Already in", None, False, tries))
        self.assertEqual([p.suffix for p in self.folder.iterdir()], [".webm"])

    def test_a_film_locked_in_finder_waits_until_it_is_unlocked(self):
        """It was converted each time it was grabbed, and never got its place. Then both of them were there."""
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        film = Path(self.enterContext(tempfile.TemporaryDirectory()), "film.webm")
        film.write_bytes(b"\x1a\x45\xdf\xa3 film")
        old = Path(self.crowded(film, mock.Mock(side_effect=subprocess.CalledProcessError(1, "ffmpeg")), 1000)[0]["files"][0])
        works = mock.Mock(side_effect=lambda path, target: Path(target).write_bytes(b"\0\0\0\x18ftypmp42"))
        self.addCleanup(lambda: old.exists() and os.chflags(old, 0))
        os.chflags(old, stat.UF_IMMUTABLE)
        for _ in range(2):
            answer, asked = self.crowded(film, works, 10 ** 9)
            self.assertEqual((answer["message"][:10], answer["files"], asked, works.called), ("Already in", [str(old)], False, False))
        os.chflags(old, 0)
        self.assertIn("Converted it in ", self.crowded(film, works, 10 ** 9)[0]["message"])
        self.assertEqual([p.suffix for p in self.folder.iterdir()], [".mp4"])

    def test_the_converted_one_never_takes_the_place_of_another_file(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        film = Path(self.enterContext(tempfile.TemporaryDirectory()), "film.webm")
        film.write_bytes(b"\x1a\x45\xdf\xa3 film")
        old = Path(self.crowded(film, mock.Mock(side_effect=subprocess.CalledProcessError(1, "ffmpeg")), 1000)[0]["files"][0])
        # Put there by someone else, with a name Grabbit doesn't take for its own.
        other, real = old.with_suffix(".mp4"), save.already_saved
        other.write_text("mine")
        with mock.patch.object(save, "already_saved", lambda *args, **more: [p for p in real(*args, **more) if p != other]):
            answer, _ = self.crowded(film, lambda path, target: Path(target).write_bytes(b"film"), 10 ** 9)
        self.assertEqual((answer["message"][:10], other.read_text(), old.read_bytes()[-4:]), ("Already in", "mine", b"film"))
        self.assertEqual(len(list(self.folder.iterdir())), 2)

    def test_more_after_the_end_of_a_packed_file_is_not_a_full_drive(self):
        """curl ends with 23 for that too. Then the browser gets to try, which doesn't mind."""
        packed = gzip.compress(b"<svg xmlns='http://www.w3.org/2000/svg'/>") + b"\r\n"

        class Generous(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Encoding", "gzip")
                self.send_header("Content-Length", str(len(packed)))
                self.end_headers()
                self.wfile.write(packed)

            def log_message(self, *args):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Generous)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        link = f"http://127.0.0.1:{server.server_port}/a.svg"
        room = save.shutil.disk_usage("/")
        for free, reason in (room.free, "failed"), (0, "full"):  # On a full drive curl can't write down the answer.
            with self.subTest(free), tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "WEB_ONLY", ["--globoff"]), \
                    mock.patch.object(save.shutil, "disk_usage", return_value=room._replace(free=free)), mock.patch.object(save, "tell"):
                code, _, err = save.run_download(save.file_command(link, None, Path(tmp) / "a"), tmp, time.monotonic() + 9)
                self.assertEqual((code, save.explain([err], [])[0]), (23, reason))
                came, err = save.fetch_pictures({"0": link}, None, tmp, 0, 1)
                if came:  # The curl in macOS 27 takes it.
                    continue
                self.assertEqual((came, save.explain([err], [])[0]), ([], reason))
        # And for one of the pictures of a post. page_main() only fetches https, so the link is made that after the check.
        said = "curl: (23) Failed writing received data to disk/application"
        for free, reason in (room.free, "failed"), (0, "full"):
            errors = io.StringIO()
            with self.subTest(free), tempfile.TemporaryDirectory() as tmp, \
                    mock.patch.dict(save.PAGES, {"linkedin": (lambda text, url: [["https" + link[4:]]], False)}), the_page("page", "\n200"), \
                    mock.patch.object(save, "file_command", lambda link, *rest: ["/usr/bin/curl", "-q", "-sS", "--compressed", "-o", str(rest[1]), "http" + link[5:]]), \
                    mock.patch.object(save.shutil, "disk_usage", return_value=room._replace(free=free)), contextlib.redirect_stderr(errors):
                self.assertEqual(save.page_main(["linkedin", "https://example.com/post", tmp + "/p"]), 1)
                self.assertIn(said, errors.getvalue())
                self.assertEqual(save.explain([errors.getvalue()], [])[0], reason)

    def test_a_small_file_that_unpacks_to_a_huge_one(self):
        """curl's own limit is for what is sent."""
        packed = gzip.compress(b"\xff\xd8\xff" + bytes(30_000_000))

        class Packed(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                body = packed if self.path == "/large" else b"\xff\xd8\xffsmall"
                self.send_response(200)
                if body is packed:
                    self.send_header("Content-Encoding", "gzip")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Packed)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        link = f"http://127.0.0.1:{server.server_port}/"
        for most, reason in ((20_000_000, "toolarge"), (40_000_000, None)):
            with self.subTest(most), tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "WEB_ONLY", ["--globoff"]), \
                    mock.patch.object(save, "MOST_FILE", most), mock.patch.object(save, "tell"):
                code, _, err = save.run_download(save.file_command(link + "large", None, Path(tmp) / "a"), tmp, time.monotonic() + 9)
                self.assertEqual((bool(code), code and save.explain([err], [])[0] or None), (bool(reason), reason))
                came, err = save.fetch_pictures({"0": link + "large"}, None, tmp, 0, 1)
                self.assertEqual((came, came == [] and save.explain([err], [])[0] or None), ([] if reason else ["0"], reason))

    def test_the_drive_of_the_mac_never_gets_full(self):
        """Nor from a video without an end. macOS needs some room, also to delete."""
        room = save.shutil.disk_usage("/")
        for free, home, full in ((19, None, True), (21, None, False), (19, "/dev", False)):  # That one is a drive of its own.
            with self.subTest(free=free, home=home), tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "LEFT_FREE", 20), \
                    mock.patch.object(save.Path, "home", return_value=Path(home or tmp)), \
                    mock.patch.object(save.shutil, "disk_usage", return_value=room._replace(free=free)):
                film = f"printf 012345678901234567890123456789 > a; sleep {9 if full else .3}"
                code, _, err = save.run_download(["/bin/sh", "-c", film], tmp, time.monotonic() + 9)
                self.assertEqual((bool(code), save.explain([err], [])[0]), (full, "full" if full else "failed"))

    def test_another_kind_of_file_and_empty_pages_say_so(self):
        post = save.generic("https://example.com/page")
        for script, reason in (("mkdir v; echo '%PDF-1.4' > v/1.pdf", "filetype"), ("mkdir v; echo hi > v/1.txt", "filetype"),
                               ("true", "unsupported")):
            def commands(post, tmp, config):
                return [(["/bin/sh", "-c", script], "v")], []
            with self.subTest(reason=reason), tempfile.TemporaryDirectory() as tmp, \
                    mock.patch.object(save, "ROOT", Path(tmp)), mock.patch.object(save, "build_commands", commands), \
                    mock.patch.object(save, "load_config", AS_IT_CAME), \
                    mock.patch.object(save, "with_extras", lambda cmd, sub: cmd):
                self.assertEqual(save.download(post)["reason"], reason)

    def download(self, folder, naming, account):
        post = save.generic("https://example.com/a.jpg#grabbit-from=https%3A%2F%2Fexample.com%2Fpage")

        def commands(post, tmp, config):
            meta = f"echo '{json.dumps({'uploader_id': account})}' > {save.ACCOUNT_FILE}; " if account else ""
            return [(["/bin/sh", "-c", meta + "mkdir -p v; printf 'x' > v/00001.mp4"], "v")], []

        with mock.patch.object(save, "ROOT", folder), mock.patch.object(save, "build_commands", commands), \
                mock.patch.object(save, "load_config", lambda: {"naming": naming}), \
                mock.patch.object(save, "needs_conversion", lambda p: False), \
                mock.patch.object(save, "publish", lambda p, dest, url=None: save.os.link(p, dest)), \
                mock.patch.object(save, "with_extras", lambda cmd, sub: cmd), \
                mock.patch.object(save, "day", lambda: "2026-12-21"):
            return save.download(post), post

    def test_download_reports_page_site_and_account(self):
        with tempfile.TemporaryDirectory() as tmp:
            answer, post = self.download(Path(tmp), "date-account", "@someone")
            self.assertTrue(answer["ok"], answer)
            self.assertEqual(answer["page"], "https://example.com/page")
            self.assertEqual(answer["site"], "example.com")
            self.assertEqual(answer["account"], "@someone")
            self.assertEqual([Path(f).name for f in answer["files"]],
                             [f"2026-12-21_@someone_{post['key']}_01.mp4"])
            # The same post again is found, though the naming has changed since.
            again, _ = self.download(Path(tmp), "date", None)
            self.assertTrue(again["message"].startswith("Already in"))
            self.assertEqual(again["files"], answer["files"])
            self.assertEqual(again["page"], "https://example.com/page")

    def test_occupied_destination_does_not_report_the_wrong_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            post = save.generic("https://example.com/a.jpg")
            occupied = root / ("2026-12-21_" + post["key"] + "_01.mp4")
            occupied.touch()  # Also exercises the collision path on case-sensitive file systems.
            answer, _ = self.download(root, "date", None)
            self.assertEqual(Path(answer["files"][0]).read_bytes(), b"x")
            self.assertEqual(occupied.read_bytes(), b"")
            again, _ = self.download(root, "date", None)
            self.assertEqual(again["files"], answer["files"])

    def test_cancel_during_conversion_leaves_no_partial_post(self):
        post = save.parse("https://instagram.com/p/abc/")
        commands = [(["/bin/sh", "-c", "mkdir g; echo a > g/1.jpg; echo b > g/2.mp4"], "g")]
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "ROOT", Path(tmp)), \
                mock.patch.object(save, "build_commands", return_value=(commands, [])), \
                mock.patch.object(save, "with_extras", lambda cmd, sub: cmd), \
                mock.patch.object(save, "needs_conversion", lambda p: p.suffix == ".mp4"), \
                mock.patch.object(save, "tell"), mock.patch.object(save, "compatible_copy", side_effect=save.Stopped):
            with self.assertRaises(save.Stopped):
                save.download(post)
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_a_video_that_cannot_be_converted_is_kept_as_it_came(self):
        post = save.parse("https://instagram.com/p/abc/")
        commands = [(["/bin/sh", "-c", "mkdir g; echo b > g/1.webm"], "g")]

        def broken(path, target):
            target.write_text("half")
            raise subprocess.CalledProcessError(1, "ffmpeg")

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "ROOT", Path(tmp)), \
                mock.patch.object(save, "build_commands", return_value=(commands, [])), \
                mock.patch.object(save, "with_extras", lambda cmd, sub: cmd), \
                mock.patch.object(save, "needs_conversion", lambda p: True), \
                mock.patch.object(save, "tell"), mock.patch.object(save, "compatible_copy", broken):
            answer = save.download(post)
            self.assertTrue(answer["ok"])
            self.assertEqual(answer["reason"], "original")
            self.assertEqual([(p.suffix, p.read_text()) for p in Path(tmp).iterdir()], [(".webm", "b\n")])

    def test_cancel_right_after_saving_still_reports_the_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            answer = save.result

            def late_cancel(*args, **kwargs):
                signal.raise_signal(signal.SIGTERM)
                return answer(*args, **kwargs)

            previous = signal.signal(signal.SIGTERM, save.stop)
            try:
                with mock.patch.object(save, "result", late_cancel):
                    saved, _ = self.download(Path(tmp), "date", None)
            finally:
                signal.signal(signal.SIGTERM, previous)
            self.assertTrue(saved["ok"])
            self.assertEqual([str(p) for p in Path(tmp).iterdir()], saved["files"])

    def test_download_without_account_uses_the_default_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            answer, post = self.download(Path(tmp), "account-date", None)
            self.assertIsNone(answer["account"])
            self.assertEqual([Path(f).name for f in answer["files"]], [f"2026-12-21_{post['key']}_01.mp4"])


class Trouble(unittest.TestCase):
    """What the app hears when saving can't work, through the program itself. Nothing here uses the network."""

    def answer(self, data, folder, mode="url", breaks="pass"):
        """breaks: Python that runs first, to make something fail."""
        start = f"import errno, runpy, sys, tempfile; {breaks}; sys.argv = sys.argv[1:]; runpy.run_path(sys.argv[0], run_name='__main__')"
        with tempfile.TemporaryDirectory() as support:
            run = subprocess.run([sys.executable, "-I", "-c", start, str(ROOT / "save.py"), mode, str(folder)], input=data,
                                 capture_output=True, env={"HOME": support, "GRABBIT_SUPPORT": support})
        return json.loads(run.stdout)

    def test_a_locked_folder_is_named_as_the_reason(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "locked"
            folder.mkdir(mode=0o555)
            for data, mode in ((b"https://192.0.2.1/a.jpg", "url"), (b"data:image/svg+xml,<svg><path/></svg>", "url"), (b"x", "png")):
                with self.subTest(data=data):
                    self.assertEqual(self.answer(data, folder, mode)["reason"], "folder")
            folder.chmod(0o755)

    def test_a_full_disk_is_named_as_the_reason(self):
        full = "f = lambda *a, **k: (_ for _ in ()).throw(OSError(errno.ENOSPC, 'x')); tempfile.TemporaryDirectory = tempfile.mkstemp = f"
        with tempfile.TemporaryDirectory() as tmp:
            for data, mode in ((b"https://192.0.2.1/a.jpg", "url"), (b"data:image/svg+xml,<svg><path/></svg>", "url"), (b"x", "png")):
                with self.subTest(data=data):
                    self.assertEqual(self.answer(data, tmp, mode, full)["reason"], "full")

    def test_the_unexpected_still_gives_an_answer(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(self.answer(b"https://exa\x00mple.com/a.jpg", tmp)["reason"], "failed")
            # Not about a post: the app shows this answer after Update Download Tools.
            broken = "from pathlib import Path; real = Path.is_dir; Path.is_dir = lambda p: 1 / 0 if p.name == 'vendor' else real(p)"
            self.assertEqual(self.answer(b"", tmp, "update", broken)["reason"], "update")


class PartialPosts(unittest.TestCase):
    """A post of several files where only some come through. The downloader is a shell stand-in."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.post = save.parse("https://instagram.com/p/abc/")

    def grab(self, numbers, count=None, code=0, day="2026-12-21", error=None, junk={}):
        script = "mkdir -p g; " + "".join(f"printf '%s' '{text}' > g/{name}; " for name, text in junk.items())
        if error:
            script += f"echo '{error}' >&2; "
        for n in numbers:
            script += f"printf 'picture {n}' > g/{n}.jpg; "
            if count:
                script += f"""printf '{{"count": {count}}}' > g/{n}.jpg.json; """
        commands = [(["/bin/sh", "-c", script + f"exit {code}"], "g")]
        with mock.patch.object(save, "ROOT", self.folder), mock.patch.object(save, "load_config", AS_IT_CAME), \
                mock.patch.object(save, "build_commands", return_value=(commands, [])), \
                mock.patch.object(save, "with_extras", lambda cmd, sub: cmd), \
                mock.patch.object(save, "day", lambda: day):
            return save.download(self.post)

    def saved(self):
        return sorted(p.read_text() for p in self.folder.iterdir())

    def test_the_rest_is_fetched_by_a_later_grab(self):
        first = self.grab([1, 2, 4], count=5, code=4)
        self.assertEqual(first["message"], f"Saved 3 of 5 from Instagram to {self.folder.name}. "
                                           "Grab it again to try the rest.")
        self.assertEqual(first["reason"], "partial")
        # Still short the next day: nothing is saved twice.
        again = self.grab([1, 2, 3, 4], count=5, code=4, day="2026-12-22")
        self.assertIn("Saved 4 of 5 ", again["message"])
        self.assertEqual(len(self.saved()), 4)
        whole = self.grab([1, 2, 3, 4, 5], count=5, day="2026-12-22")
        self.assertEqual(whole["message"], f"Saved 5 from Instagram to {self.folder.name}")
        self.assertEqual(self.saved(), [f"picture {n}" for n in range(1, 6)])
        self.assertEqual(sorted(whole["files"]), sorted(str(p) for p in self.folder.iterdir()))
        self.assertEqual(sorted(p.stem[-2:] for p in self.folder.iterdir()), ["01", "02", "03", "04", "05"])
        self.assertTrue(self.grab([1], count=5)["message"].startswith("Already in"))

    def test_a_few_words_instead_of_a_picture(self):
        """Some servers call that a picture, and gallery-dl then does too, or gives it another ending and says nothing."""
        page, words = "<!doctype html><title>Log in</title><h1>Log in</h1>", '{"error": "expired"}'
        for junk in ({"2.jpg": words}, {"2.html": page}, {"2.jpg": page}):
            with self.subTest(junk=junk):
                out = self.grab([1, 3], count=3, junk=junk)
                self.assertEqual((out["reason"], out["message"]), ("partial", f"Saved 2 of 3 from Instagram to {self.folder.name}. Grab it again to try the rest."))
                self.assertEqual(self.saved(), ["picture 1", "picture 3"])
                self.setUp()
        self.assertEqual(self.grab([], junk={"1.jpg": words})["reason"], "filetype")
        self.assertEqual(self.saved(), [])

    def test_the_files_have_the_order_of_the_post(self):
        """Facebook's and Instagram's are named by a number that isn't their place."""
        def grab(folder, about):
            script = "mkdir -p g; " + "".join(f"printf 'picture {name}' > g/{name}.jpg; " + (f"printf '%s' '{json.dumps(x)}' > g/{name}.jpg.json; " if x else "")
                                              for name, x in about.items())
            with mock.patch.object(save, "ROOT", folder), mock.patch.object(save, "load_config", AS_IT_CAME), \
                    mock.patch.object(save, "build_commands", return_value=([(["/bin/sh", "-c", script], "g")], [])), \
                    mock.patch.object(save, "with_extras", lambda cmd, sub: cmd):
                return [Path(f).read_text().removeprefix("picture ") for f in save.download(self.post)["files"]]

        for about, order in (({"1002": {"num": 1}, "999": {"num": 2}, "1001": {"num": 3}}, ["1002", "999", "1001"]),
                             ({f"a_{n:02}": {"num": n} for n in range(1, 102)}, [f"a_{n:02}" for n in range(1, 102)]),
                             ({"b": {"num": 1}, "a": {"num": 1}}, ["a", "b"]),  # Two posts in one.
                             ({"b": {"num": 1}, "a": {"id": 1}}, ["a", "b"]), ({"b": None, "a": None}, ["a", "b"])):
            with self.subTest(first=list(about)[:3]), tempfile.TemporaryDirectory() as tmp:
                self.assertEqual(grab(Path(tmp), about), order)

    def test_what_had_come_is_kept_when_the_rest_never_does(self):
        """A site that asks for a pause gets one from gallery-dl, and nothing more comes."""
        pause = "echo '[twitter][info] Waiting for 10 minutes until 11:25:19 (rate limit)' >&2; exec sleep 30"
        eight = "mkdir -p g; " + "".join(f"""printf 'picture {n}' > g/{n}.jpg; printf '{{"count": 10, "num": {n}}}' > g/{n}.jpg.json; """ for n in range(1, 9))
        for script, reason, said in ((eight + pause, "partial", "Saved 8 of 10 from Instagram to Refs. The site is limiting requests. Try again in a few minutes."),
                                     (pause, "ratelimit", "The site is limiting requests. Try again in a few minutes."),
                                     ("exec sleep 30", "timeout", save.SILENT)):
            with self.subTest(reason=reason), tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "ROOT", Path(tmp)), \
                    mock.patch.object(save, "load_config", AS_IT_CAME), mock.patch.object(save, "folder_name", lambda *_: "Refs"), \
                    mock.patch.object(save, "build_commands", return_value=([(["/bin/sh", "-c", script], "g")], [])), \
                    mock.patch.object(save, "with_extras", lambda cmd, sub: cmd), \
                    mock.patch.multiple(save, START_SECONDS=1, IDLE_SECONDS=1):
                answer = save.download(self.post)
                self.assertEqual((answer["reason"], answer["message"], len(list(Path(tmp).iterdir()))), (reason, said, 8 if "8" in said else 0))

    def test_a_missing_part_does_not_ask_for_another_try(self):
        gone = self.grab([1, 2, 3], count=4, code=4,
                         error="[youtube] abc: Video unavailable. This video is no longer available")
        self.assertEqual(gone["message"], f"Saved 3 of 4 from Instagram to {self.folder.name}. "
                                          "The rest is private, gone or needs a login, so grabbing it again won't help.")
        self.assertEqual(gone["reason"], "partial")
        private = self.grab([1, 2, 3, 4], count=5, code=4, day="2026-12-22",
                            error="[vimeo] 1: Unable to download webpage: HTTP Error 401: Unauthorized")
        self.assertIn("grabbing it again won't help", private["message"])
        # A dropped connection is worth another try.
        slow = self.grab([1, 2, 3, 4], count=5, code=4, day="2026-12-23", error="Connection reset by peer")
        self.assertTrue(slow["message"].endswith("Grab it again to try the rest."))

    def test_a_downloader_error_without_a_count_is_said(self):
        first = self.grab([1, 2], code=4)
        self.assertIn("Saved 2 from Instagram", first["message"])
        self.assertIn("Some files didn't come through.", first["message"])
        self.assertIn("Saved 3 from", self.grab([1, 2, 3])["message"])
        self.assertTrue(self.grab([1, 2, 3])["message"].startswith("Already in"))

    def test_a_whole_post_is_not_marked(self):
        # An error after every file arrived changes nothing.
        self.assertIsNone(self.grab([1, 2], count=2, code=4)["reason"])
        self.assertTrue(self.grab([1, 2], count=2)["message"].startswith("Already in"))

    def test_parts_the_downloader_skips_are_not_missing(self):
        # ArtStation counts embeds that gallery-dl leaves out, and exits 0.
        first = self.grab([1, 2], count=3)
        self.assertEqual(first["message"], f"Saved 2 from Instagram to {self.folder.name}")
        self.assertTrue(self.grab([1, 2], count=3)["message"].startswith("Already in"))

    def test_page_readers_say_how_many_the_post_has(self):
        def run(cmd, **kwargs):
            return subprocess.CompletedProcess(cmd, 22)  # No file comes.

        items = [["https://example.com/1"], ["https://example.com/2"]]
        with mock.patch.dict(save.PAGES, {"linkedin": (lambda text, url: items, False)}), \
                mock.patch.object(save, "file_command", lambda link, referer, target: ["get", link]), \
                mock.patch.object(save, "name_by_type"), mock.patch.object(subprocess, "run", run), the_page("page", "\n200"):
            save.page_main(["linkedin", "https://example.com/post", str(self.folder / "p")])
        self.assertEqual(save.expected_files(self.folder, "p"), 2)


class PicturePages(unittest.TestCase):
    """A link to a page about a picture (Wikimedia's File: pages) saves the picture the page names."""
    THUMB = "https://upload.wikimedia.org/wikipedia/commons/thumb/3/30/X.jpg/960px-X.jpg"
    ORIGINAL = "https://upload.wikimedia.org/wikipedia/commons/3/30/X.jpg"

    def save(self, original, direct=False):
        asked = []
        page = "https://commons.wikimedia.org/wiki/File:X.jpg"

        def run(cmd, tmp, deadline):
            link = cmd[-1]
            if link != page:
                asked.append(link)
            body = {page: "html", self.THUMB: "thumb", self.ORIGINAL: original}[link]
            if body != "missing":
                Path(cmd[cmd.index("-o") + 1]).write_text(body)
            return (18 if body in ("missing", "partial") else 0), deadline, ""

        def kind(path):
            return "text/html" if path.read_text() == "html" else "image/jpeg"

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "ROOT", Path(tmp)), \
                mock.patch.object(save, "run_download", run), mock.patch.object(save, "mime_type", kind), \
                mock.patch.object(save, "load_config", AS_IT_CAME), \
                mock.patch.object(save, "page_picture", return_value=self.THUMB) as preview:
            answer = save.download(save.generic(self.THUMB if direct else page))
            if direct:
                preview.assert_not_called()
            self.assertTrue(answer["ok"])
            self.assertEqual(Path(answer["files"][0]).read_text(), "original" if original == "original" else "thumb")
        return answer, asked

    def test_a_card_about_the_site_is_not_the_picture(self):
        """GitHub's preview is a card about the whole project. The picture under the pointer is right."""
        page, shown = "https://example.com/o/r/hero.gif", "https://cdn.example.com/raw/hero.gif"
        card = "https://cards.example.com/9638/o/r"

        def run(cmd, tmp, deadline):
            Path(cmd[cmd.index("-o") + 1]).write_text({page: "html", shown: "shown", card: "card"}[cmd[-1]])
            return 0, deadline, ""

        link = page + "#grabbit-from=https%3A%2F%2Fexample.com%2F&grabbit-image=https%3A%2F%2Fcdn.example.com%2Fraw%2Fhero.gif"
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "ROOT", Path(tmp)), \
                mock.patch.object(save, "run_download", run), mock.patch.object(save, "is_local", return_value=False), \
                mock.patch.object(save, "mime_type", lambda p: "text/html" if p.read_text() == "html" else "image/gif"), \
                mock.patch.object(save, "page_picture", return_value=card):
            answer = save.download(save.generic(link))
            self.assertEqual([Path(f).read_text() for f in answer["files"]], ["shown"])

    def test_a_login_page_instead_of_the_file(self):
        """It names a picture of its own: the site's logo."""
        logo, asked = "https://cdn.example.com/logo.png", []

        def run(cmd, tmp, deadline):
            asked.append(cmd[-1])
            Path(cmd[cmd.index("-o") + 1]).write_text("logo" if cmd[-1] == logo else "html")
            return 0, deadline, ""

        for link, right in (("https://work.example.com/files/photo.jpg", False), ("https://work.example.com/files/film.mp4", False),
                            ("https://work.example.com/files/logo.jpg", True), ("https://work.example.com/pictures/7", True),
                            # What was pointed at is a picture on another page, and then one in pieces, for which capture.js gives the page itself.
                            ("https://work.example.com/7#grabbit-from=https%3A%2F%2Fwork.example.com%2F&grabbit-picture", False),
                            ("https://work.example.com/7#grabbit-from=https%3A%2F%2Fwork.example.com%2F7&grabbit-picture", True)):
            asked.clear()
            with self.subTest(link=link), tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "ROOT", Path(tmp)), \
                    mock.patch.object(save, "run_download", run), \
                    mock.patch.object(save, "mime_type", lambda p: "text/html" if p.read_text() == "html" else "image/png"), \
                    mock.patch.object(save, "page_picture", return_value=logo):
                self.assertEqual((save.download(save.generic(link, "image/jpeg"))["ok"], logo in asked), (right, right))

    def test_an_html_response_is_not_the_original(self):
        for direct in (True, False):
            with self.subTest(direct=direct):
                _, asked = self.save("html", direct)
                self.assertEqual(asked, [self.ORIGINAL, self.THUMB])

    def test_a_truncated_original_is_not_saved(self):
        self.save("partial")

    def test_the_original_is_fetched_instead_of_the_thumbnail(self):
        answer, asked = self.save("original")
        self.assertEqual((answer["ok"], len(answer["files"])), (True, 1))
        self.assertEqual(asked, [self.ORIGINAL])

    def test_the_thumbnail_is_the_fallback(self):
        answer, asked = self.save("missing")
        self.assertEqual((answer["ok"], len(answer["files"])), (True, 1))
        self.assertEqual(asked, [self.ORIGINAL, self.THUMB])


class Streams(unittest.TestCase):
    """Videos in pieces: finding the right list among the ones a page loaded."""
    PAGE = "https://example.com/story"
    FROM = "#grabbit-from=" + urllib.parse.quote(PAGE, safe="")
    WHOLE = "#EXTM3U\n#EXTINF:10.0,\na.ts\n#EXTINF:{},\nb.ts\n#EXT-X-ENDLIST\n"
    MASTER = "#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1\n\nlow.m3u8\n#EXT-X-STREAM-INF:BANDWIDTH=2\nhigh.m3u8\n"

    def link(self, length, *streams):
        return self.PAGE + self.FROM + f"&grabbit-length={length}" + "".join(
            "&grabbit-stream=" + urllib.parse.quote(s, safe="") for s in streams) + "&grabbit-more"

    def match(self, files, length, joined=""):
        with mock.patch.object(save, "read_playlists", lambda links, referer: {x: files.get(x, "") for x in links}), \
             mock.patch.object(save, "join_parts", return_value=joined):
            return save.matching_streams([x for x in files if "low" not in x], length, self.PAGE, "/nowhere")

    def test_the_link_from_the_page(self):
        url = self.link("38.20", "https://cdn.example.com/a.m3u8?x=1&y=2")
        self.assertEqual(save.shown_streams(url), (["https://cdn.example.com/a.m3u8?x=1&y=2"], 38.2))
        self.assertEqual(save.split_page(url), (self.PAGE, self.PAGE))
        post = save.generic(url)
        self.assertEqual((post["methods"], post["source"], post["media"]), (["stream", "video"], self.PAGE, self.PAGE))
        # Two videos on a page are two files. Without streams, the name is as it always was.
        self.assertNotEqual(post["key"], save.generic(self.link("12.00", "https://cdn.example.com/a.m3u8"))["key"])
        self.assertEqual(save.generic(self.link("12.00"))["key"], save.generic(self.PAGE)["key"])
        for bad in (self.link("nan", "https://a.example/1.m3u8"), self.link("x", "https://a.example/1.m3u8"),
                    self.link("5", "file:///etc/passwd"), self.link("5", "http://a.example/1.m3u8"), self.PAGE):
            self.assertEqual(save.shown_streams(bad), ([], 0), bad)

    def test_the_picture_keeps_its_own_part(self):
        url = self.PAGE + self.FROM + "&grabbit-image=https%3A%2F%2Fcdn.example.com%2F1.jpg&grabbit-frame"
        with mock.patch.object(save, "is_local", return_value=False):
            self.assertEqual(save.shown_picture(url), "https://cdn.example.com/1.jpg")

    def test_length(self):
        self.assertEqual(save.playlist_length(self.WHOLE.format("5.5")), 15.5)
        self.assertEqual(save.playlist_length(self.WHOLE.format("5").replace("#EXT-X-ENDLIST", "")), 0)  # Live.
        self.assertEqual(save.playlist_length('<?xml version="1.0"?><MPD type="static" mediaPresentationDuration="PT1H2M3.5S">'), 3723.5)
        self.assertEqual(save.playlist_length('<MPD type="dynamic" mediaPresentationDuration="PT3S">'), 0)
        self.assertEqual(save.playlist_length("<html>PT3S</html>"), 0)

    def test_the_one_as_long_as_the_video(self):
        c = "https://cdn.example.com/"
        files = {c + "ad/high.m3u8": self.WHOLE.format("5"), c + "f/all.m3u8": self.MASTER, c + "f/low.m3u8": self.WHOLE.format("28.2"),
                 c + "f/high.m3u8": self.WHOLE.format("28.2")}
        # The list with every quality, not the one for a single quality.
        self.assertEqual(self.match(files, 38.4), ([c + "f/all.m3u8"], True, False))
        self.assertEqual(self.match(files, 100), ([], False, False))
        # Without a length, only if everything on the page is the same video, and never for certain.
        self.assertEqual(self.match(files, 0), ([], False, False))
        del files[c + "ad/high.m3u8"]
        self.assertEqual(self.match(files, 0), ([c + "f/all.m3u8"], False, False))

    def test_two_videos_of_almost_the_same_length(self):
        c = "https://cdn.example.com/"
        files = {c + "other.m3u8": self.WHOLE.format("5.4"), c + "right.m3u8": self.WHOLE.format("5")}
        self.assertEqual(self.match(files, 15)[0][0], c + "right.m3u8")
        keys = {save.generic(self.link(length, c + "a.m3u8"))["key"] for length in ("7.60", "8.00", "8.40")}
        self.assertEqual(len(keys), 3)

    def test_parts_live_and_a_detour(self):
        c = "https://cdn.example.com/"
        parts = {c + "sound.m3u8": self.WHOLE.format("5"), c + "picture.m3u8": self.WHOLE.format("5")}
        self.assertEqual(self.match(parts, 15, "/tmp/both.json"), (["/tmp/both.json"], True, False))
        self.assertFalse(self.match(parts, 15, c + "picture.m3u8")[1])
        self.assertTrue(self.match({c + "a.m3u8": "#EXTM3U\n#EXTINF:5,\na.ts\n"}, 0)[2])
        detour = {c + "find": '{"location":"https://cdn.example.com/low.mpd"}',
                  c + "low.mpd": '<MPD mediaPresentationDuration="PT15S">'}
        self.assertEqual(self.match(detour, 15)[0], [c + "low.mpd"])

    def test_picture_and_sound_become_one_list(self):
        texts = {"https://c.example/v/1.m3u8": self.WHOLE.format("5"), "https://c.example/s/1.m3u8": self.WHOLE.format("5")}
        fetched = lambda links, referer: {x: b"v" if "/v/" in x else b"s" for x in links}
        told = lambda path: ("Stream #0:0: Video: h264 (High), yuv420p, 1280x720 [SAR 1:1]" if Path(path).read_bytes() == b"v"
                             else "Stream #0:0: Audio: aac (LC)")
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(save, "fetch_all", fetched), mock.patch.object(save, "probe", told):
            link = save.join_parts(texts, self.PAGE, folder)
            self.assertEqual([(f["format_id"], f["url"]) for f in json.loads(Path(link).read_text())["formats"]],
                             [("sound", "https://c.example/s/1.m3u8"), ("picture", "https://c.example/v/1.m3u8")])
            self.assertEqual(save.join_parts({"https://c.example/s/1.m3u8": texts["https://c.example/s/1.m3u8"]}, self.PAGE, folder), "")

    def test_a_video_the_page_names(self):
        named = lambda text: save.named_in_page(text, self.PAGE)
        link = named('<script>{"src":"https:\\/\\/c.example\\/a.m3u8?x=1\\u0026y=2"}</script>')
        self.assertEqual(save.shown_streams(link), (["https://c.example/a.m3u8?x=1&y=2"], 0))
        self.assertEqual(named('<iframe src="https://www.youtube.com/embed/dQw4w9WgXcQ?rel=0"></iframe>'),
                         "https://www.youtube.com/embed/dQw4w9WgXcQ" + self.FROM)
        self.assertEqual(named('<SCRIPT type="application/ld+json">{"@type":"VideoObject","contentUrl":"/film.mp4"}</SCRIPT>'),
                         "https://example.com/film.mp4" + self.FROM)
        # Al Jazeera only names the player. A page that names itself says nothing.
        video = '<script type="application/ld+json">{"@type":"VideoObject","embedUrl":"%s"}</script>'
        player = "https://players.brightcove.net/665003303001/6tKQRAx7lu_default/index.html?videoId=6410292513112"
        self.assertEqual(named(video % player), player + self.FROM)
        self.assertEqual([named(video % x) for x in (self.PAGE, "http://a.example/1", "")] + [named(video % player + video % "https://a.example/1")], [""] * 4)
        # Two players: nobody knows which. And a loose file could be anything.
        self.assertEqual(named('https://www.youtube.com/embed/dQw4w9WgXcQ https://www.youtube.com/embed/aaaaaaaaaaa'), "")
        self.assertEqual(named('<a href="https://c.example/loop.mp4">'), "")
        # An address nobody filled in says nothing about the other.
        meta = '<meta property="og:video" content="https://%s/film.mp4">'
        self.assertEqual(named(meta % "[domain]" + meta % "c.example"), "https://c.example/film.mp4" + self.FROM)

    def test_sites_with_an_answer_of_their_own(self):
        self.assertEqual(save.asks_player("https://www.tv2.no/video/sport/knust/20376801"), ("tv2", "20376801"))
        self.assertEqual(save.asks_player("https://www.tv2.no/video/asset/0AUNgtlh6k-20376814"), ("tv2", "20376814"))
        self.assertEqual(save.asks_player("https://www.tv2.no/video/sport/knust/0AUNgtlh6k-20376814/"), ("tv2", "20376814"))
        self.assertEqual(save.asks_player("https://tv.vg.no/video/422266"), ("vgtv", "422266"))
        self.assertEqual(save.asks_player("https://www.vgtv.no/video/66279/marte"), ("vgtv", "66279"))
        self.assertEqual(save.asks_player("https://tv.vg.no/dokumentar/rival?id=327249"), ("vgtv", "327249"))
        for other in ("https://www.tv2.no/nyheter/20376801", "https://www.vg.no/video/422266", "https://tv.vg.no/?id=../1",
                      "https://www.tv2.no/video/tittel-2026/"):
            self.assertIsNone(save.asks_player(other), other)
        locked = {"streamUrls": {"hls": "https://c.example/a.m3u8"}, "streamConfiguration": {"properties": ["encrypted"]}}
        for answer, found in ((locked, save.LOCKED), ({**locked, "streamConfiguration": {"properties": []}}, "a.m3u8"), ([], "")):
            with mock.patch.object(save, "read_page", return_value=json.dumps(answer)):
                link = save.video_named_by("https://tv.vg.no/video/422266")
                self.assertTrue(found in link and bool(link) == bool(found), link)
        # Nothing is wrong with the network then, so nothing else is tried.
        with mock.patch.object(save, "read_page", return_value=json.dumps(locked)), mock.patch.object(save, "download_alone") as tried:
            out = save.save_post("https://tv.vg.no/video/422266")
        self.assertEqual((out["ok"], out["reason"], out["message"]), (False, "drm", save.LOCKED))
        tried.assert_not_called()

    def test_a_page_without_an_end(self):
        """curl counts what it is sent, and a page can be packed small. Grabbit reads so much of it and no more."""
        real = subprocess.Popen
        for says, most, kept in (("while True: sys.stdout.write('a' * 1000)", 5000, "a" * 5000), ("sys.stdout.write('a page')", 5000, "a page")):
            with self.subTest(says), mock.patch.object(save, "MOST_TEXT", most), \
                    mock.patch.object(subprocess, "Popen", lambda cmd, **kwargs: real([sys.executable, "-Ic", "import sys\n" + says], **kwargs)):
                self.assertEqual(save.read_page("https://a.example/"), kept)

    def test_only_a_no_is_asked_about_again(self):
        """Not a page that is gone, and not a server with too much to do."""
        real = subprocess.Popen
        for code, status, times in (("403", 22, 2), ("404", 22, 1), ("429", 22, 1), ("000", 28, 1), ("403", 0, 1)):
            asked = []
            says = f"import sys\nsys.stdout.write('{code}')\nsys.exit({status})"
            with self.subTest(code, status=status), mock.patch.object(subprocess, "Popen", lambda cmd, **kwargs: asked.append(cmd) or real([sys.executable, "-Ic", says], **kwargs)):
                self.assertEqual((save.read_page("https://a.example/"), len(asked)), ("" if status else code, times))


class OddPlaylists(unittest.TestCase):
    @contextlib.contextmanager
    def at_once(self, name):
        """Fails after a few seconds. What is tried here used to go on for hours."""
        def late(*_):
            raise AssertionError("still at it")
        with self.subTest(name):
            before = signal.signal(signal.SIGALRM, late)
            signal.alarm(4)
            try:
                yield
            finally:
                signal.alarm(0)
                signal.signal(signal.SIGALRM, before)

    def test_a_line_that_goes_on_and_on_is_read_at_once(self):
        """Written to keep Grabbit busy, or by accident: each "# " used to double the time."""
        long, many = "# " * 60, 50_000
        for text in (f"#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1\n{long}", f"#EXTM3U\n#EXTINF:9,\n{long}\n#EXT-X-ENDLIST", "<MPD " * many,
                     "#EXTM3U\n" + "#EXT-X-STREAM-INF:\n" * many, "#EXTM3U\n#EXTINF:9,\n" + "#EXTINF:0,\n" * many + "#EXT-X-ENDLIST"):
            with self.at_once(text[:40]), mock.patch.object(save, "read_playlists", lambda links, referer: {x: text for x in links}), \
                    mock.patch.object(save, "fetch_all", lambda links, referer: {}):
                save.matching_streams(["https://a.example/1.m3u8"], 9, "https://a.example/", tempfile.gettempdir())

    def test_a_page_that_never_ends_a_tag_is_read_at_once(self):
        for tag in ("<meta ", '<meta name="og:image" ', "<script ", '<script type="application/json">', "<"):
            text = tag * 30_000
            with self.at_once(tag), tempfile.NamedTemporaryFile("w") as page:
                page.write(text)
                page.flush()
                self.assertIsNone(save.page_picture(page.name, "https://a.example/"))
                self.assertEqual(save.named_in_page(text, "https://a.example/"), "")
                save.from_downloader({"title": text})

    def test_the_first_list_is_found_past_the_remarks(self):
        asked = []
        def read(links, referer):
            asked.extend(links)
            return {x: "#EXTM3U\r\n#EXT-X-STREAM-INF:BANDWIDTH=1\r\n# a remark\r\n\r\nlow/1.m3u8\r\n" if "all" in x else "" for x in links}
        with mock.patch.object(save, "read_playlists", read):
            save.matching_streams(["https://a.example/all.m3u8"], 9, "https://a.example/", tempfile.gettempdir())
        self.assertIn("https://a.example/low/1.m3u8", asked)


class SiteFiles(unittest.TestCase):
    def test_a_broken_one_of_ones_own_does_not_stop_the_others(self):
        good = {"name": "My site", "key": "Mine", "rules": [{"host": "mine\\.example", "url": "/(\\d+)", "id": "$1", "canonical": "https://mine.example/$1"}]}
        rule = good["rules"][0]
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "SUPPORT", Path(tmp)):
            before = len(save.load_sites())
            (Path(tmp) / "sites").mkdir()
            for bad in ([], "text", {}, {"name": "x", "key": "X"}, {**good, "key": None}, {**good, "rules": [{**rule, "host": "("}]}, {**good, "download": []},
                        {**good, "rules": [{k: v for k, v in rule.items() if k != "canonical"}]}, {**good, "short": [{"host": "x"}]}):
                (Path(tmp) / "sites/mine.json").write_text(json.dumps(bad))
                with self.subTest(bad=bad), contextlib.redirect_stderr(None):
                    self.assertEqual(len(save.load_sites()), before)
            (Path(tmp) / "sites/mine.json").write_text(json.dumps(good))
            self.assertEqual(len(save.load_sites()), before + 1)


class FolderName(unittest.TestCase):
    def test_folders_of_the_same_name_are_told_apart(self):
        with mock.patch.object(save, "ROOT", Path("/work/salmon/Images")):
            for recent, name in ((["/work/salmon/Images", "/work/horses/Images"], "salmon/Images"),
                                 (["/old/salmon/Images"], "work/salmon/Images"),
                                 (["/work/salmon/Images", "/work/Video"], "Images"), (None, "Images")):
                with mock.patch.object(save, "load_config", lambda: {"recentFolders": recent}):
                    self.assertEqual(save.folder_name(), name)


class Drives:
    def disk(self, name="disk", kind="MS-DOS"):
        """A drive of its own, that nobody sees."""
        at = self.top / name
        at.mkdir()
        run = lambda *command: subprocess.run(["/usr/bin/hdiutil", *command], capture_output=True)
        run("create", "-size", "20m", "-fs", kind, "-volname", "GRABBIT", f"{at}.dmg")
        if run("attach", "-nobrowse", "-noautoopen", "-mountpoint", str(at), f"{at}.dmg").returncode:
            self.skipTest("could not make a drive")
        self.addCleanup(run, "detach", "-force", str(at))
        return at

    def fill(self, disk, left=0):
        """Leaves this many bytes, or none."""
        with contextlib.suppress(OSError), open(disk / "large", "wb", buffering=0) as file:
            for size in (1 << 20, 512):
                with contextlib.suppress(OSError):
                    while not left or shutil.disk_usage(disk).free > left:
                        file.write(bytes(size))


class SortedIntoFolders(Drives, unittest.TestCase):
    """Settings can sort what is saved into Pictures, Videos, Sounds and Graphics, or into folders someone chose."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.top = Path(temp.name)
        self.root = self.top / "Grabs"
        self.root.mkdir()
        self.config = {**AS_IT_CAME(), "sort": True, "sortedBefore": []}
        for name, value in (("ROOT", self.root), ("SUPPORT", self.top / "support"), ("load_config", lambda: self.config),
                            ("day", lambda: "2026-12-30"), ("with_extras", lambda cmd, sub: cmd)):
            patch = mock.patch.object(save, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def grab(self, *names, count=0, code=0, key="abc"):
        # A film has to begin like one, or it's taken for a page that came instead.
        film = r"\0\0\0\030ftypmp42\0\0\0\0mp42isom"
        script = "mkdir -p g; " + "".join(f"printf '{film if name.endswith('4') else ''}{name}' > g/{name}; " for name in names)
        script += "".join(f"""printf '{{"count": {count}, "num": {int(name[0])}}}' > g/{name}.json; """ for name in names if count)
        with mock.patch.object(save, "build_commands", return_value=([(["/bin/sh", "-c", script + f"exit {code}"], "g")], [])):
            return save.download(save.parse(f"https://instagram.com/p/{key}/"))

    def tree(self, folder=None):
        return sorted(str(p.relative_to(folder or self.root)) for p in (folder or self.root).rglob("*") if p.is_file())

    def named(self, folder, number, kind, key="abc"):
        return f"{folder}2026-12-30_IG_{key}_{number:02}.{kind}"

    def test_the_kinds(self):
        for name, kind in (("a.jpg", "pictures"), ("a.PNG", "pictures"), ("a.gif", "pictures"), ("a.heic", "pictures"), ("a.svg", "graphics"),
                           ("a.mp4", "videos"), ("a.mov", "videos"), ("a.webm", "videos"), ("a.mkv", "videos"), ("a.m4a", "sounds"), ("a.mp3", "sounds")):
            self.assertEqual(save.kind_of(name), kind, name)
        # The app has the same kinds and folders.
        self.assertEqual(dict(re.findall(r'\(name: "(\w+)", folder: "(\w+)"\)', (ROOT / "Sources/Config.swift").read_text())), save.KINDS)
        # Everything Grabbit saves has a kind that says what it is.
        self.assertEqual({k for k in save.MEDIA if save.kind_of("a" + k) == "videos"}, save.MEDIA - save.GENERIC_IMAGE)

    def test_nothing_is_sorted_before_someone_asks(self):
        for said in (None, False, "yes", 1):
            self.config["sort"] = said
            self.config["sortFolders"] = {"pictures": str(self.top)}
            self.assertEqual(save.place_for("pictures"), self.root)
        self.assertEqual(self.grab("1.jpg", "2.mp4")["message"], "Saved 2 from Instagram to Grabs")
        self.assertEqual(self.tree(), [self.named("", 1, "jpg"), self.named("", 2, "mp4")])

    def test_each_kind_has_its_folder(self):
        out = self.grab("1.jpg", "2.mp4", "3.jpg")
        self.assertEqual(self.tree(), [self.named("Pictures/", 1, "jpg"), self.named("Pictures/", 3, "jpg"), self.named("Videos/", 2, "mp4")])
        # In the order of the post, wherever they are.
        self.assertEqual([Path(f).name[-6:] for f in out["files"]], ["01.jpg", "02.mp4", "03.jpg"])
        self.assertEqual(out["message"], "Saved 3 from Instagram to Grabs")
        again = self.grab("1.jpg", "2.mp4", "3.jpg")
        self.assertEqual((again["message"], again["files"]), ("Already in Grabs", out["files"]))
        self.assertEqual(self.grab("1.mp4", key="film")["message"], "Saved 1 from Instagram to Grabs/Videos")
        self.assertEqual(self.grab("1.mp4", key="film")["message"], "Already in Grabs/Videos")
        self.assertFalse((self.root / "Sounds").exists())  # Only when there is something to put in it.

    def test_what_was_saved_before_is_found_after_a_change(self):
        for before, after in ((False, True), (True, False)):
            key = f"was{before}"
            self.config["sort"] = before
            first = self.grab("1.jpg", "2.mp4", key=key)
            self.config["sort"] = after
            again = self.grab("1.jpg", "2.mp4", key=key)
            self.assertEqual((again["message"][:10], again["files"]), ("Already in", first["files"]))

    def test_the_rest_of_a_post_that_only_partly_came(self):
        first = self.grab("1.jpg", "2.mp4", count=3, code=4)
        self.assertEqual((first["reason"], first["message"]), ("partial", "Saved 2 of 3 from Instagram to Grabs. Grab it again to try the rest."))
        whole = self.grab("1.jpg", "2.mp4", "3.mp4", count=3)
        self.assertEqual((whole["ok"], whole["reason"], len(whole["files"])), (True, None, 3))
        self.assertEqual(self.tree(), [self.named("Pictures/", 1, "jpg"), self.named("Videos/", 2, "mp4"), self.named("Videos/", 3, "mp4")])

    def test_the_rest_comes_with_the_films_in_a_folder_of_their_own(self):
        """The films are numbered as they came, and what has that number in the post was taken for one of them."""
        own, other = self.top / "Films", self.top / "Other"
        own.mkdir(), other.mkdir()
        self.config["sortFolders"] = {"videos": str(own)}
        names = "1.jpg", "2.jpg", "3.mp4", "4.jpg"
        self.assertEqual(self.grab("1.jpg", "3.mp4", count=4, code=4)["reason"], "partial")
        whole = self.grab(*names, count=4)
        self.assertEqual((whole["message"], len(whole["files"])), ("Saved 4 from Instagram to Grabs/Pictures and Films", 4))
        self.assertEqual({Path(f).read_bytes()[-5:] for f in whole["files"]}, {name.encode() for name in names})
        # In another project, where only the film is here already.
        with mock.patch.object(save, "ROOT", other):
            self.assertEqual({Path(f).read_bytes()[-5:] for f in self.grab(*names, count=4)["files"]}, {name.encode() for name in names})

    def test_a_file_that_was_locked_or_away_when_the_rest_came(self):
        """It still says that the rest is missing. All but that one were saved again, each time."""
        names = "1.jpg", "2.jpg", "3.jpg"
        first = Path(self.grab(*names[:2], count=3, code=4)["files"][0])
        os.chflags(first, stat.UF_IMMUTABLE)
        self.addCleanup(os.chflags, first, 0)
        whole = self.grab(*names, count=3)
        self.assertEqual((whole["message"], len(whole["files"])), ("Saved 3 from Instagram to Grabs/Pictures", 3))
        self.assertEqual({save.note(f, "-p") for f in whole["files"][1:]}, {"-"})
        again = self.grab(*names, count=3)
        self.assertEqual((again["message"], again["files"]), ("Already in Grabs/Pictures", whole["files"]))
        # On a drive that was taken out, and is back.
        own = self.top / "Films"
        own.mkdir()
        self.config["sortFolders"] = {"videos": str(own)}
        names = "1.jpg", "2.mp4", "3.jpg"
        self.grab(*names[:2], count=3, code=4, key="away")
        own.rename(self.top / "Out")
        self.assertEqual(len(self.grab(*names, count=3, key="away")["files"]), 3)
        (self.top / "Out").rename(own)
        self.assertEqual(self.grab(*names, count=3, key="away")["message"], "Already in Grabs/Pictures, Films and Grabs/Videos")
        # Someone has changed one of them in a program that doesn't keep the note. The rest is still missing.
        for file in self.grab("1.jpg", "2.jpg", count=3, code=4, key="edited")["files"][:1]:
            save.note(file, "-d")
        self.assertIn(b"3.jpg", [Path(f).read_bytes() for f in self.grab("1.jpg", "2.jpg", "3.jpg", count=3, key="edited")["files"]])

    def test_a_folder_of_ones_own(self):
        own = self.top / "Films"
        own.mkdir()
        self.config["sortFolders"] = {"videos": str(own), "pictures": "", "sounds": None, "rockets": "/x"}
        self.assertEqual(self.grab("1.mp4")["message"], "Saved 1 from Instagram to Films")
        self.assertEqual(self.tree(own), [self.named("", 1, "mp4")])
        self.assertEqual(self.grab("1.jpg", "2.mp4", key="both")["message"], "Saved 2 from Instagram to Grabs/Pictures and Films")
        self.assertEqual(self.grab("1.mp4")["message"], "Already in Films")
        # A folder that isn't there, like on a drive that was taken out, or one that nobody can write in. Never made again.
        for gone in (self.top / "Gone", self.top / "Locked"):
            if gone.name == "Locked":
                gone.mkdir(mode=0o500)
            self.config["sortFolders"] = {"videos": str(gone)}
            self.assertEqual(self.grab("1.mp4", key=gone.name)["message"], "Saved 1 from Instagram to Grabs/Videos")
        self.assertFalse((self.top / "Gone").exists())
        self.config["sortFolders"] = ["nonsense"]
        self.assertEqual(save.place_for("videos"), self.root / "Videos")

    def test_a_file_in_the_way(self):
        (self.root / "Videos").write_text("mine")
        self.assertEqual(self.grab("1.mp4")["message"], "Saved 1 from Instagram to Grabs")
        self.assertEqual((self.root / "Videos").read_text(), "mine")

    def test_a_folder_on_another_drive(self):
        disk = self.disk()
        self.config["sortFolders"] = {"videos": str(disk)}
        out = self.grab("1.jpg", "2.mp4", count=3, code=4)
        self.assertEqual([Path(f).parent for f in out["files"]], [self.root / "Pictures", disk])
        film = Path(out["files"][1])
        self.assertTrue(film.read_bytes().endswith(b"isom2.mp4"))
        self.assertTrue(save.note(film, "-p"))  # What Grabbit has to know about it came along.
        self.assertIn("instagram.com", subprocess.run(["/usr/bin/xattr", "-p", "com.apple.metadata:kMDItemWhereFroms", str(film)],
                                                      capture_output=True, text=True, errors="replace").stdout)
        self.assertEqual([p.name for p in disk.iterdir() if p.name.startswith(".grabbit")], [])
        # One that has no room left: the film was fetched, so it's kept where there is.
        real = save.shutil.copyfile
        def full(source, target, **more):
            if str(target).startswith(str(disk)):
                raise OSError(errno.ENOSPC, "No space left on device")
            return real(source, target, **more)
        with mock.patch.object(save.shutil, "copyfile", full):
            self.assertEqual(self.grab("1.mp4", key="big")["message"], "Saved 1 from Instagram to Grabs/Videos")
        self.assertEqual([p.name for p in disk.iterdir() if p.name.startswith(".grabbit")], [])

    def test_a_drive_that_is_taken_out_on_the_way(self):
        """The film was lost, and the next grab said that it was here: the picture had got its place."""
        disk, real, names = self.disk(kind="HFS+"), shutil.copyfile, ("1.jpg", "2.mp4", "3.mp4")
        own = disk / "Films"
        self.config["sortFolders"] = {"videos": str(own)}
        for last in "1.mp4", "2.mp4":  # After the first film was copied there, and after both.
            own.mkdir()
            def out(source, target, last=last):
                real(source, target)
                if Path(target).name == last:
                    own.rename(disk / last)
                return target
            with self.subTest(last), mock.patch.object(save.shutil, "copyfile", out):
                first = self.grab(*names, key=last[0])
                self.assertEqual((first["message"], len(first["files"])), ("Saved 3 from Instagram to Grabs", 3))
                self.assertEqual([Path(f).read_bytes()[-5:].decode() for f in first["files"]], list(names))
                self.assertEqual(self.grab(*names, key=last[0])["message"], "Already in Grabs")

    def test_two_names_for_the_same_folder(self):
        """Each file was found twice there, and a post with one left to fetch was said to be all here."""
        (self.root / "Videos").mkdir()
        for name, leads_to in (("link", self.root / "Videos"), ("top", self.root), ("VIDEOS", None)):
            own = self.top / name if leads_to else self.root / name
            if leads_to:
                own.symlink_to(leads_to)
            elif not own.exists():
                continue  # A drive that tells large letters from small ones.
            with self.subTest(name):
                self.config["sortFolders"] = {"videos": str(own)}
                first = self.grab("1.mp4", "2.mp4", count=3, code=4, key=name)
                again = self.grab("1.mp4", "2.mp4", count=3, code=4, key=name)
                self.assertEqual((again["reason"], again["message"], again["files"]), ("partial", first["message"], first["files"]))
                self.assertEqual(len(again["files"]), 2)

    def test_a_folder_in_a_locked_one(self):
        """It stopped every grab, also of pictures."""
        locked = self.top / "Locked"
        (locked / "Films").mkdir(parents=True)
        locked.chmod(0)
        self.addCleanup(locked.chmod, 0o700)
        self.config["sortFolders"] = {"videos": str(locked / "Films")}
        self.assertEqual(self.grab("1.jpg", "2.mp4")["message"], "Saved 2 from Instagram to Grabs")
        # One of the four can be locked too.
        (self.root / "Sounds").mkdir(mode=0o500)
        self.assertEqual(save.place_for("sounds"), self.root)

    def test_found_where_it_went_before(self):
        """After someone chose another folder of their own, went back to the save folder, or stopped sorting."""
        one, two = self.top / "One", self.top / "Two"
        one.mkdir(), two.mkdir()
        self.config["sortFolders"] = {"videos": str(one)}
        first = self.grab("1.mp4")
        # As the app writes it.
        for sort, own in ((True, {"videos": str(two)}), (True, {}), (False, {})):
            self.config.update(sort=sort, sortFolders=own, sortedBefore=[str(one), "", 7, "x"])
            again = self.grab("1.mp4")
            self.assertEqual((again["message"], again["files"]), ("Already in One", first["files"]))
        self.config.update(sort=False, sortFolders={"videos": str(one)}, sortedBefore=[])
        self.assertEqual(self.grab("1.mp4")["message"], "Already in One")

    def test_as_before_for_those_who_never_sort(self):
        """Someone can have a folder named Videos in there, and have moved films to it."""
        self.config["sort"] = False
        del self.config["sortedBefore"]
        first = Path(self.grab("1.mp4")["files"][0])
        (self.root / "Videos").mkdir()
        first.rename(self.root / "Videos" / first.name)
        self.assertEqual(self.grab("1.mp4")["message"], "Saved 1 from Instagram to Grabs")
        self.assertEqual(save.places(), [self.root])

    def test_a_post_in_two_projects(self):
        """The films of both go in the same folder. The pictures of the post are only in the first one."""
        own, other = self.top / "Films", self.top / "Other"
        own.mkdir(), other.mkdir()
        self.config["sortFolders"] = {"videos": str(own)}
        names = "1.jpg", "2.mp4", "3.jpg"
        self.grab(*names)
        with mock.patch.object(save, "ROOT", other):
            out = self.grab(*names)
            self.assertEqual((out["message"], len(out["files"])), ("Saved 3 from Instagram to Other/Pictures and Films", 3))
            self.assertEqual(self.tree(other), [self.named("Pictures/", 1, "jpg"), self.named("Pictures/", 3, "jpg")])
            self.assertEqual(self.grab(*names)["message"], "Already in Other/Pictures and Films")
        self.assertEqual(self.tree(own), [self.named("", 2, "mp4")])  # Not twice.
        self.assertEqual(self.grab(*names)["message"], "Already in Grabs/Pictures and Films")
        # When only some of it comes the second time.
        self.grab(*names, key="part")
        with mock.patch.object(save, "ROOT", other):
            some = self.grab(*names[:2], count=3, code=4, key="part")
            self.assertEqual((some["message"][:13], some["reason"], len(some["files"])), ("Saved 2 of 3 ", "partial", 2))
            self.assertEqual(len(self.grab(*names, count=3, key="part")["files"]), 3)
            self.assertEqual(self.tree(other / "Pictures")[2:], [self.named("", 1, "jpg", "part"), self.named("", 3, "jpg", "part")])
        self.assertEqual(self.grab(*names, key="part")["message"], "Already in Grabs/Pictures and Films")
        self.assertEqual(self.tree(own), [self.named("", 2, "mp4"), self.named("", 2, "mp4", "part")])
        # What someone has thrown away doesn't come back in the same one.
        self.grab(*names, key="gone")
        shutil.rmtree(self.root / "Pictures")
        self.assertEqual(self.grab(*names, key="gone")["message"], "Already in Films")

    def test_a_post_in_two_projects_when_the_films_go_in_the_first_one(self):
        """The folder for them can be in a save folder, or be one. The pictures never came to the second project."""
        names = "1.jpg", "2.mp4", "3.jpg"
        for own in self.root / "Films", self.root, self.root / "Videos":
            with self.subTest(own.name):
                own.mkdir(exist_ok=True)
                other = self.top / f"Other {own.name}"
                other.mkdir()
                # The last one was there already when someone chose it.
                self.config["sortFolders"] = {"videos": str(own)} if own.name != "Videos" else {}
                self.grab(*names, key=own.name)
                self.config["sortFolders"] = {"videos": str(own)}
                with mock.patch.object(save, "ROOT", other):
                    out = self.grab(*names, key=own.name)
                    self.assertEqual((out["message"], len(out["files"])), (f"Saved 3 from Instagram to {other.name}/Pictures and {own.name}", 3))
                    self.assertEqual(self.grab(*names, key=own.name)["message"], f"Already in {other.name}/Pictures and {own.name}")
                self.assertEqual(self.grab(*names, key=own.name)["message"], "Already in Grabs")
                self.assertEqual(self.tree(own).count(self.named("", 2, "mp4", own.name)), 1)

    def test_a_whole_post_when_another_project_only_got_some_of_it(self):
        """The pictures of both projects go in the same folder now. This one has had all of the post since before that."""
        names = "1.jpg", "2.jpg", "3.jpg"
        other = self.top / "Other"
        other.mkdir()
        self.config["sort"] = False
        first = self.grab(*names)
        with mock.patch.object(save, "ROOT", other):
            self.assertEqual(self.grab("2.jpg", "3.jpg", count=3, code=4)["reason"], "partial")
            self.config.update(sort=True, sortFolders={"pictures": str(other)})
        again = self.grab(*names)
        self.assertEqual((again["message"], again["files"]), ("Already in Grabs", first["files"]))
        # The other one still gets the rest.
        with mock.patch.object(save, "ROOT", other):
            self.assertEqual(self.grab(*names, count=3)["message"][:5], "Saved")
        self.assertEqual((len(self.tree(other)), len(self.tree())), (3, 3))

    def test_two_folders_with_the_same_name(self):
        self.config["sortFolders"] = {"pictures": str(self.top / "a/Loot"), "videos": str(self.top / "b/Loot")}
        (self.top / "a/Loot").mkdir(parents=True), (self.top / "b/Loot").mkdir(parents=True)
        self.assertEqual(self.grab("1.jpg", "2.mp4")["message"], "Saved 2 from Instagram to Loot")
        self.assertEqual(self.grab("1.jpg", "2.mp4", "3.svg", key="more")["message"], "Saved 3 from Instagram to Loot and Grabs/Graphics")

    def test_two_projects_take_turns_with_the_same_post(self):
        """They can have a folder for films or pictures in common, and it was saved there twice."""
        turns = []
        page = json.dumps({"page": "https://example.com/a", "links": ["https://example.com/a.png"]}).encode()
        with mock.patch.object(save, "only_one", lambda file, name: turns.append((file, name)) or contextlib.nullcontext()), \
                mock.patch.object(save, "fetch_pictures", return_value=([], "")), mock.patch.object(save, "is_local", return_value=False):
            for root in self.root, self.top / "Other":
                root.mkdir(exist_ok=True)
                with mock.patch.object(save, "ROOT", root), mock.patch.object(save, "download"):
                    save.download_alone(save.parse("https://instagram.com/p/abc/")), save.save_page(page)
        self.assertEqual((turns[:2], len(set(turns))), (turns[2:], 2))

    def test_a_link_to_a_full_drive(self):
        disk = self.disk(kind="ExFAT")
        (self.root / "Videos").symlink_to(disk)
        self.assertEqual(self.grab("1.mp4")["message"], "Saved 1 from Instagram to Grabs/Videos")
        real = save.shutil.copyfile
        def full(source, target, **more):
            if str(target).startswith(str(self.root / "Videos")):
                raise OSError(errno.ENOSPC, "No space left on device")
            return real(source, target, **more)
        with mock.patch.object(save.shutil, "copyfile", full):
            self.assertEqual(self.grab("1.mp4", key="big")["message"], "Saved 1 from Instagram to Grabs")

    def test_a_copied_picture_that_does_not_fit(self):
        disk = self.disk(kind="ExFAT")
        self.config["sortFolders"] = {"pictures": str(disk)}
        self.fill(disk, left=200_000)
        self.assertEqual(save.save_image(b"\x89PNG" + bytes(900_000))["message"], "Saved image to Grabs/Pictures")
        self.assertEqual(save.save_image(b"\x89PNG" + bytes(900))["message"], "Saved image to disk")
        # There can be room for the picture, but not for its name.
        real = os.rename
        def rename(source, target):
            if Path(target).parent == disk:
                raise OSError(errno.ENOSPC, "No space left on device")
            real(source, target)
        with mock.patch.object(save.os, "rename", rename):
            self.assertEqual(save.save_image(b"\x89PNG" + bytes(800))["message"], "Saved image to Grabs/Pictures")
        self.assertEqual([p for folder in (self.root, disk) for p in folder.rglob(".[!_]*") if p.name[:2] in (".g", ".i")], [])

    def test_a_copied_picture(self):
        out = save.save_image(b"\x89PNG data")
        self.assertEqual((out["message"], Path(out["files"][0]).parent), ("Saved image to Grabs/Pictures", self.root / "Pictures"))
        self.config["sort"] = False
        self.assertEqual(save.save_image(b"\x89PNG data")["message"], "Already in Grabs/Pictures")

    def test_a_drive_on_the_network_that_stopped_answering(self):
        """It would keep every grab waiting, also those that go somewhere else."""
        start, asked = subprocess.Popen, []

        def silent(cmd, **more):
            asked.append(cmd)
            return start(["/bin/sleep", "9"], **more)

        gone = "/Volumes/A drive that went away"
        self.config.update(sortFolders={"pictures": gone + "/Pictures", "videos": str(self.top)}, sortedBefore=[gone + "/Old"])
        self.addCleanup(save.answers.cache_clear)
        with mock.patch.object(save, "DRIVE_SECONDS", .2), mock.patch.object(save.subprocess, "Popen", silent):
            began = time.monotonic()
            self.assertEqual((save.place_for("pictures"), save.place_for("videos")), (self.root / "Pictures", self.top))
            self.assertNotIn(gone, " ".join(map(str, [*save.places(), *save.own_folders()])))
            with mock.patch.object(save, "ROOT", Path(gone, "Grabs")):
                self.assertEqual(save.main("png", b"x")["reason"], "folder")
            self.assertLess(time.monotonic() - began, 3)
        self.assertEqual(asked, [["/bin/test", "-d", gone]])  # Asked once.
        # One that has been taken out answers at once, and the folder is as it was.
        save.answers.cache_clear()
        self.assertEqual(save.own_folders(), [Path(gone, "Pictures"), self.top, Path(gone, "Old")])

    def test_what_a_crash_left(self):
        own = self.top / "Films"
        self.config["sortFolders"] = {"videos": str(own)}
        for folder in (self.root, self.root / "Pictures", own):
            (left := folder / ".grabbit-abcd1234").mkdir(parents=True)
            os.utime(left, (0, 0))
        save.sweep()
        self.assertEqual([p for p in self.top.rglob(".grabbit-*")], [])


class PageAgain(unittest.TestCase):
    def test_gallery_dl_runs_again_after_a_crash(self):
        script = "echo x >> runs; [ $(wc -l < runs) = 2 ] && mkdir g && echo a > g/1.jpg && exit 0; " \
                 "echo '[error] An unexpected error occurred: KeyError' >&2; exit 1"
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "ROOT", Path(tmp)), \
                mock.patch.object(save, "build_commands", return_value=([(["/bin/sh", "-c", script], "g")], [])), \
                mock.patch.object(save, "with_extras", lambda cmd, sub: cmd):
            answer = save.download(save.parse("https://instagram.com/p/abc/"))
        self.assertEqual((answer["ok"], len(answer["files"])), (True, 1))

    def test_what_is_worth_another_try(self):
        page = "for 'https://www.artstation.com/projects/V8G8Wn.json'"
        for sub, err, again in (("g", f"[artstation][error] HttpError: '403 Forbidden' {page}", True),
                                ("g", f"[artstation][error] ChallengeError: Cloudflare challenge (403 Forbidden) {page}", True),
                                ("g", "[bluesky][error] HttpError: '403 Forbidden' for 'https://example.com/a'", False),
                                # One file of several, in a later gallery-dl that is made in another way.
                                ("g", "[pinterest][error] AttributeError: 'dict' object has no attribute 'find'", True),
                                ("v", "Unable to download webpage: HTTP Error 401: Unauthorized", True),
                                ("v", "Unable to download webpage: HTTPSConnectionPool(host='x'): Read timed out. (read timeout=12.0)", True),
                                ("v", "Unable to download webpage: [Errno 8] nodename nor servname provided", False),
                                ("v", "Unable to download webpage: HTTP Error 404: Not Found", False),
                                ("g", "ConnectionError: ('Connection aborted.', RemoteDisconnected('Remote end closed connection', None))", True),
                                ("p", "curl: (28) Operation too slow. Less than 1 bytes/sec transferred the last 12 seconds", True),
                                ("p", "curl: (28) Connection timed out after 8002 milliseconds", True),
                                ("f", "curl: (28) Connection timed out after 8002 milliseconds", False),
                                ("p", "An unexpected error occurred", False)):
            self.assertEqual(save.flaky(sub, err), again, err)

    def test_a_connection_that_is_cut_is_named_as_the_reason(self):
        """Two tools are asked about Vimeo, and one of them doesn't know it. On other sites that can be the answer to all but browsers."""
        cut = "ERROR: [vimeo] 1: Unable to download JSON metadata: ('Connection aborted.', RemoteDisconnected('Remote end closed connection'))"
        for link, reason in ("https://vimeo.com/1231885912", "network"), ("https://www.example.com/a-boat", "unsupported"):
            with self.subTest(link), tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "ROOT", Path(tmp)), \
                    mock.patch.object(save, "run_download", lambda cmd, tmp, deadline: (1, deadline, cut + "\n[gallery-dl][error] Unsupported URL 'x'")), \
                    mock.patch.object(save, "build_commands", return_value=([(["v"], "v")], [])), mock.patch.object(save, "with_extras", lambda cmd, sub: cmd):
                self.assertEqual(save.download(save.parse(link) or save.generic(link))["reason"], reason)

    def test_there_is_time_to_ask_twice(self):
        """For the ones that read a page first. A file that says nothing is left to the browser sooner."""
        given = {}
        def run(cmd, tmp, deadline):
            given[cmd[0]] = round(deadline - time.monotonic())
            return 1, deadline, "no"
        for sub in "gvpf":
            with tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "ROOT", Path(tmp)), mock.patch.object(save, "run_download", run), \
                    mock.patch.object(save, "build_commands", return_value=([([sub], sub)], [])), mock.patch.object(save, "with_extras", lambda cmd, sub: cmd):
                save.download(save.parse("https://vimeo.com/1231885912"))
        self.assertEqual(given, {"g": save.START_SECONDS, "v": save.START_SECONDS, "p": save.START_SECONDS, "f": save.IDLE_SECONDS})
        self.assertGreater(save.START_SECONDS, 2 * save.ANSWER_SECONDS)

    def test_the_video_downloader_runs_again_after_a_401_from_the_page(self):
        script = "echo x >> runs; [ $(wc -l < runs) = 2 ] && mkdir v && printf '\\0film' > v/1.mp4 && exit 0; " \
                 "echo 'ERROR: [vimeo] 1: Unable to download webpage: HTTP Error 401: Unauthorized' >&2; exit 1"
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "ROOT", Path(tmp)), \
                mock.patch.object(save, "build_commands", return_value=([(["/bin/sh", "-c", script], "v")], [])), \
                mock.patch.object(save, "with_extras", lambda cmd, sub: cmd), \
                mock.patch.object(save, "needs_conversion", return_value=False):
            answer = save.download(save.parse("https://vimeo.com/1231885912"))
        self.assertEqual((answer["ok"], len(answer["files"])), (True, 1))

    def test_a_401_from_the_video_page_is_given_up_after_three_tries(self):
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as counter:
            script = f"echo x >> {counter}/runs; echo 'Unable to download webpage: HTTP Error 401: Unauthorized' >&2; exit 1"
            with mock.patch.object(save, "ROOT", Path(tmp)), \
                    mock.patch.object(save, "build_commands", return_value=([(["/bin/sh", "-c", script], "v")], [])), \
                    mock.patch.object(save, "with_extras", lambda cmd, sub: cmd):
                answer = save.download(save.parse("https://vimeo.com/1231885912"))
            self.assertEqual((Path(counter) / "runs").read_text().split(), ["x"] * 3)
        self.assertFalse(answer["ok"])
        self.assertEqual(answer["reason"], "login")

    def test_another_facebook_post_is_not_saved(self):
        for found, ok in (("pcb.222", False), ("pcb.111", True), ("a.333", False)):  # An album: could be anyone's.
            script = "mkdir g && echo a > g/1.jpg && echo '{\"set_id\": \"%s\"}' > g/1.jpg.json" % found
            with self.subTest(found=found), tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "ROOT", Path(tmp)), \
                    mock.patch.object(save, "build_commands", return_value=([(["/bin/sh", "-c", script], "g")], [])), \
                    mock.patch.object(save, "with_extras", lambda cmd, sub: cmd), \
                    mock.patch.object(save, "facebook_post", return_value=("111", None, "")), \
                    mock.patch.object(save, "cookie_args", return_value=[]):
                answer = save.download(save.parse("https://www.facebook.com/NASA/posts/111"))
                self.assertEqual((answer["ok"], answer["reason"]), (ok, None if ok else "wrongpost"))

    def test_a_facebook_post_with_several_videos_says_so(self):
        for more, message in ((save.MORE_FILMS, ". This is the first of several videos in the post."), ("", "")):
            with tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "ROOT", Path(tmp)), \
                    mock.patch.object(save, "build_commands", return_value=([(["/bin/sh", "-c", "mkdir v && printf '\\0film' > v/1.mp4", "link"], "v")], [])), \
                    mock.patch.multiple(save, with_extras=lambda cmd, sub: cmd, load_config=AS_IT_CAME, cookie_args=lambda *a: [], needs_conversion=lambda path: False), \
                    mock.patch.object(save, "facebook_post", return_value=("111", "", "https://www.facebook.com/watch/?v=8" + more)):
                answer = save.download(save.parse("https://www.facebook.com/NASA/posts/111"))
                self.assertEqual((answer["ok"], answer["message"]), (True, f"Saved 1 from Facebook to {Path(tmp).name}{message}"))

    def test_the_right_facebook_post_on_the_second_try(self):
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as counter:
            script = f"echo x >> {counter}/runs; n=$(wc -l < {counter}/runs); mkdir g; echo a > g/1.jpg; " \
                     "[ $n = 1 ] && id=222 || id=111; echo \"{\\\"set_id\\\": \\\"pcb.$id\\\"}\" > g/1.jpg.json"
            with mock.patch.object(save, "ROOT", Path(tmp)), mock.patch.object(save, "has_cookies", lambda b: b == "chrome"), \
                    mock.patch.object(save, "load_config", lambda: {"cookiesFrom": "chrome"}), \
                    mock.patch.object(save, "build_commands", return_value=([(["/bin/sh", "-c", script], "g")], [])), \
                    mock.patch.object(save, "with_extras", lambda cmd, sub: cmd), \
                    mock.patch.object(save, "facebook_post", return_value=("111", None, "")), \
                    mock.patch.object(save, "cookie_args", return_value=[]):
                answer = save.download(save.parse("https://www.facebook.com/NASA/posts/111"))
            self.assertEqual((Path(counter) / "runs").read_text().split(), ["x"] * 2)
        self.assertEqual((answer["ok"], len(answer["files"])), (True, 1))

    def test_a_facebook_page_holds_other_posts_too(self):
        def photo(i):
            return {"media": {"__typename": "Photo", "id": str(i)}}

        def page(*stories, story_id="111"):
            token = save.base64.b64encode(f"S:_I9:{story_id}:{story_id}".encode()).decode()
            return (f'<script type="application/json">{json.dumps({"route": {"storyID": token}})}</script>'
                    f'<script type="application/json">{json.dumps({"feed": stories})}</script>')

        friend = {"post_id": "999", "attachments": [photo(1), photo(2), photo(3)]}
        number, pfbid = "https://www.facebook.com/NASA/posts/111", "https://www.facebook.com/NASA/posts/pfbid0abc"
        for source in (number, pfbid):
            with self.subTest(source=source):
                one = page(friend, {"post_id": "111", "attachments": [photo(7), {"x": photo(7)}]})
                self.assertEqual(save.facebook_story(one, source), ("111", ["7"], []))
                self.assertEqual(save.facebook_story(page(friend), source), ("111", None, None))
                self.assertEqual(save.facebook_story(page(friend, {"post_id": "111", "attachments": []}), source), ("111", [], []))
                film = {"post_id": "111", "attachments": [{"media": {"__typename": "Video", "id": "8"}}]}
                self.assertEqual(save.facebook_story(page(friend, film), source), ("111", [], ["8"]))
                shared = {"post_id": "111", "attachments": [], "attached_story": {"post_id": "222", "attachments": [photo(4), photo(5)]}}
                self.assertEqual(save.facebook_story(page(friend, shared), source), ("222", ["4", "5"], []))
        self.assertEqual(save.facebook_story("<html>", pfbid), (None, None, None))

    def test_a_video_from_the_feed_is_not_the_post(self):
        """yt-dlp takes the first video on the page of a post, so it's only given a video that is the post's own."""
        def page(*attachments):
            feed = [{"post_id": "999", "attachments": [{"media": {"__typename": "Video", "id": "5"}}]},
                    {"post_id": "111", "attachments": list(attachments)}]
            return f'<script type="application/json">{json.dumps(feed)}</script>'

        def media(kind, i):
            return {"media": {"__typename": kind, "id": str(i)}}

        def sends_on(to):
            return f'<html><meta http-equiv="refresh" content="0;url={to}" /></html>'

        www, source = "https://www.facebook.com", "https://www.facebook.com/NASA/posts/111"
        for text, landed, links in (
                (page(media("GenericAttachmentMedia", 3)), source, ("", "")),  # A link to another site.
                (page(media("Video", 8)), source, ("", www + "/watch/?v=8")),
                (page(media("Video", 8), media("Video", 9)), source, ("", www + "/watch/?v=8" + save.MORE_FILMS)),
                (page(media("Photo", 7)), source, (www + "/photo/?fbid=7", "")),
                (page(media("Photo", 7), media("Photo", 6)), source, (www + "/media/set/?set=pcb.111&photos=7,6", "")),
                (sends_on(www + "/NASA/videos/a-title/8/?a=1&amp;b=2"), source, ("", www + "/watch/?v=8")),
                ("<html>", www + "/reel/8/", ("", www + "/reel/8")),
                ("<html>", source, (None, "")), ("<html>", www + "/login/?next=x", (None, ""))):
            with self.subTest(text=text[-80:], landed=landed), the_page(text, "\n" + landed):
                self.assertEqual(save.facebook_post(source, [])[1:], links)

    def test_a_facebook_post_without_anything_to_save(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "ROOT", Path(tmp)), \
                mock.patch.object(save, "build_commands", return_value=([(["false", "x"], "g"), (["false", "x"], "v")], [])), \
                mock.patch.object(save, "facebook_post", return_value=("111", "", "")), \
                mock.patch.object(save, "cookie_args", return_value=[]):
            self.assertEqual(save.download(save.parse("https://www.facebook.com/NASA/posts/111"))["reason"], "nomedia")

    def test_only_the_set_of_the_post_is_trusted(self):
        for number, set_id, wrong in (("111", "pcb.111", False), ("111", "pcb.222", True), (None, "pcb.222", True),
                                      ("111", "a.5", True), (None, None, True)):
            with self.subTest(number=number, set_id=set_id), tempfile.TemporaryDirectory() as tmp:
                (Path(tmp) / "g").mkdir()
                (Path(tmp) / "g/1.jpg.json").write_text(json.dumps({"set_id": set_id}))
                self.assertEqual(save.another_post(tmp, number), wrong)

    def test_an_svg_is_saved(self):
        script = "mkdir -p f && echo '<?xml version=\"1.0\"?><svg xmlns=\"http://www.w3.org/2000/svg\"></svg>' > f/download"
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "ROOT", Path(tmp)), \
                mock.patch.object(save, "build_commands", return_value=([(["/bin/sh", "-c", script], "f")], [])), \
                mock.patch.object(save, "with_extras", lambda cmd, sub: cmd):
            answer = save.download(save.generic("https://example.com/logo.svg"))
        self.assertEqual((answer["ok"], [Path(f).suffix for f in answer["files"]]), (True, [".svg"]))

    def test_what_is_a_drawing(self):
        yes = (b"<svg/>", b"\xef\xbb\xbf<svg >", b"\n\n<!-- a --><!-- b -->\n<svg>", b"<?xml version='1.0'?>\n<svg\n>",
               b'<!DOCTYPE svg PUBLIC "a" "b" [<!ENTITY x "y">]>\n<svg>')
        no = (b"", b"<html><svg></svg>", b"<!DOCTYPE html><svg>", b"<svgx>", b"<!-- <svg> -->", b"<!-- x -->" * 1500 + b"<html>")
        for data in yes + no:
            with self.subTest(data=data[:40]):
                self.assertEqual(save.is_svg(data), data in yes)

    def test_a_drawing_from_the_page(self):
        svg = '<svg xmlns="http://www.w3.org/2000/svg"><text>Blåbær #1</text></svg>'
        page = "#grabbit-from=https%3A%2F%2Fwww.example.com%2Fa"
        links = ["data:image/svg+xml;charset=utf-8," + urllib.parse.quote(svg, safe="") + page,
                 "data:image/svg+xml;base64," + save.base64.b64encode(svg.encode()).decode() + page]
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "ROOT", Path(tmp)):
            first, again = (save.main("url", link.encode()) for link in links)
            self.assertEqual((first["ok"], first["site"], first["page"]), (True, "example.com", "https://www.example.com/a"))
            self.assertEqual(Path(first["files"][0]).read_text(), svg)
            self.assertEqual((again["files"], again["message"][:7]), (first["files"], "Already"))
            self.assertFalse(save.main("url", b"data:image/svg+xml,hello" + page.encode())["ok"])
            self.assertEqual([p.suffix for p in Path(tmp).iterdir()], [".svg"])

    def test_a_file_the_browser_hands_over(self):
        """A picture with no address of its own, and one from a site that turned Grabbit away."""
        picture = drawing(640, 480)
        text = "data:image/jpeg;base64," + save.base64.b64encode(picture).decode()  # What it says it is doesn't matter.
        page = "#grabbit-from=https%3A%2F%2Fchat.example.com%2Froom%3Fid%3D1"
        link = "https://files.example.net/private/whole.png" + page
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "ROOT", Path(tmp)), \
                mock.patch.object(save, "load_config", AS_IT_CAME):
            first, again = (save.main("url", (text + page).encode()) for _ in range(2))
            self.assertEqual((first["ok"], first["site"], first["page"]), (True, "chat.example.com", "https://chat.example.com/room?id=1"))
            saved = Path(first["files"][0])
            self.assertEqual((saved.read_bytes(), saved.suffix, again["message"][:7]), (picture, ".png", "Already"))
            # The other one is known by its own address from then on.
            asked = save.main("url", (text + "#grabbit-link=" + urllib.parse.quote(link, safe="")).encode())
            self.assertEqual((asked["ok"], asked["site"], asked["page"]), (True, "chat.example.com", "https://chat.example.com/room?id=1"))
            self.assertNotEqual(asked["files"], first["files"])
            self.assertEqual(save.main("url", link.encode())["message"][:7], "Already")
            for junk in ("data:text/html;base64,PGh0bWw+", "data:image/png;base64,####", "data:,", "data:"):
                with self.subTest(junk=junk):
                    self.assertFalse(save.main("url", (junk + page).encode())["ok"])
            self.assertEqual(len(list(Path(tmp).iterdir())), 2)

    def test_the_picture_a_video_shows(self):
        """Save Video Frame: named after the video and how far into it that was."""
        text = lambda width, height, seed=1: "data:image/png;base64," + save.base64.b64encode(drawing(width, height, seed)).decode()
        since = lambda page, rest: "#grabbit-from=" + urllib.parse.quote(page, safe="") + rest
        video = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "ROOT", Path(tmp)), mock.patch.object(save, "load_config", AS_IT_CAME):
            grab = lambda link: save.main("url", link.encode())
            where = " to " + Path(tmp).name
            names = lambda out: [re.sub(r"^[\d-]{10}_", "", Path(f).name) for f in out["files"]]
            first = grab(text(1920, 1080) + since(video, "&grabbit-at=83.46&grabbit-auto"))
            self.assertEqual((first["ok"], first["message"], first["site"], first["page"]),
                             (True, f"Saved the picture at 1:23 from YouTube{where}. 1920 × 1080.", "YouTube", video + "&t=83s"))
            self.assertEqual(names(first), ["YT_dQw4w9WgXcQ_1m23s46_01.png"])
            self.assertEqual(Path(first["files"][0]).read_bytes(), drawing(1920, 1080))
            # The same moment again, and another one. The video itself isn't here yet.
            self.assertEqual(grab(text(1920, 1080) + since(video, "&grabbit-at=83.46&grabbit-auto"))["message"][:7], "Already")
            other = grab(text(640, 360) + since(video, "&grabbit-at=83.50&grabbit-auto"))
            self.assertEqual(names(other), ["YT_dQw4w9WgXcQ_1m23s50_01.png"])
            self.assertTrue(other["message"].endswith("640 × 360. Pick a higher quality in the player for a sharper one."), other["message"])
            self.assertEqual(save.already_saved(Path(tmp), "YT_dQw4w9WgXcQ"), [])
            # A file has only one quality, and an unknown page no address for a moment.
            plain = grab(text(640, 360) + since("https://www.example.com/film", "&grabbit-at=3723.05"))
            self.assertEqual((plain["message"], plain["page"], plain["site"]),
                             (f"Saved the picture at 1:02:03 from example.com{where}. 640 × 360.", "https://www.example.com/film", "example.com"))
            self.assertRegex(names(plain)[0], r"^Web_[0-9a-f]{16}_1h02m03s05_01\.png$")
            live = grab(text(1280, 720) + since(video, "&grabbit-at=52325.00&grabbit-live&grabbit-auto"))
            self.assertEqual((names(live), live["page"]), (["YT_dQw4w9WgXcQ_14h32m05s00_01.png"], video))
            self.assertEqual(grab(text(1280, 720) + since("https://vimeo.com/76979871", "&grabbit-at=9.00"))["page"], "https://vimeo.com/76979871#t=9s")
            for late, said in (("3.8", "4 seconds"), ("1.1", "1 second")):
                slow = grab(text(1280, 720) + since(video, f"&grabbit-at=7.0{late[0]}&grabbit-late={late}&grabbit-auto"))
                self.assertEqual(slow["message"].partition("720. ")[2], f"The page was busy, so it's from {said} after you pressed. "
                                 "Pause the video first for the exact picture.")
            locked = grab("https://films.example.com/1" + since("https://films.example.com/1", "&grabbit-at=12.00&grabbit-locked"))
            self.assertEqual((locked["ok"], locked["reason"], locked["message"]), (False, "drm", "This video is DRM protected, so its picture can't be saved."))
            self.assertFalse(grab("data:image/png;base64,AAAA" + since(video, "&grabbit-at=1.00"))["ok"])
            self.assertEqual(len(list(Path(tmp).iterdir())), 7)

    def test_two_videos_on_a_page_that_are_as_far(self):
        since = "#grabbit-from=" + urllib.parse.quote("https://example.com/two", safe="") + "&grabbit-at=0.00"
        one, two = (f"data:image/png;base64,{save.base64.b64encode(drawing(320, 240, seed)).decode()}{since}".encode() for seed in (1, 2))
        for config in (AS_IT_CAME, dict):  # With and without the words in the file, which change it.
            with tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "ROOT", Path(tmp)), mock.patch.object(save, "load_config", config):
                names = [[Path(f).stem[-10:] for f in save.main("url", data)["files"]] for data in (one, two, one, two)]
                self.assertEqual(names, [["0m00s00_01"], ["0m00s00_02"], ["0m00s00_01"], ["0m00s00_02"]])

    def test_how_far_into_a_video(self):
        for seconds, said, name in ((0, "0:00", "0m00s00"), (9.99, "0:09", "0m09s99"), (1.996, "0:01", "0m02s00"), (83.46, "1:23", "1m23s46"),
                                    (59.05, "0:59", "0m59s05"), (3600, "1:00:00", "1h00m00s00"), (36125.1, "10:02:05", "10h02m05s10")):
            self.assertEqual((save.clock(seconds), save.clock(seconds, True)), (said, name))

    def test_the_picture_from_a_video_on_another_site(self):
        """The browser shows it, but lets no page read it. So it comes from the file."""
        film, page = "https://cdn.example.net/film.mp4", "https://example.com/films"
        asked = []
        def grab(link=film, at="1.00", fetched=True, first=True):
            asked.clear()
            def fetch(cmd, folder, deadline):
                if "-o" not in cmd:  # Then it's the picture itself, on its way to the folder.
                    return download(cmd, folder, deadline)
                asked.append(cmd[-1])
                if fetched:
                    Path(cmd[cmd.index("-o") + 1]).write_bytes(b"\0\0\0\x18ftypmp42" + b"\0" * 64)
                return (0, "", "") if fetched else (22, "", "curl: (22) The requested URL returned error: 404")
            def run(cmd, **how):
                if cmd[0] != "/bin/ffmpeg":
                    return real(cmd, **how)
                if "framecrc" in cmd:  # 25 pictures a second, for two seconds.
                    return mock.Mock(stdout="#tb 0: 1/25\n" + "".join(f"0, {n}, {n}, 1, 9, 0x0\n" for n in range(50)) if first else "")
                self.assertFalse([part for part in cmd if "://" in part])  # It only reads the file.
                asked.append(cmd[cmd.index("-ss") + 1])
                Path(cmd[-1]).write_bytes(drawing(800, 800))
                return mock.Mock(returncode=0)
            real, download = subprocess.run, save.run_download
            with tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "ROOT", Path(tmp)), mock.patch.object(save, "load_config", AS_IT_CAME), \
                    mock.patch.object(save, "run_download", fetch), mock.patch.object(save, "is_local", lambda host: host == "router.local"), \
                    mock.patch.object(save, "probe", return_value="Video: h264, 800x800, 25 fps, 25 tbr"), \
                    mock.patch.object(save, "tool", lambda name: "/bin/" + name), mock.patch.object(save.subprocess, "run", run):
                return save.main("url", (link + "#grabbit-from=" + urllib.parse.quote(page, safe="") + "&grabbit-at=" + at).encode())

        out = grab()
        self.assertEqual((out["ok"], out["message"][:36], out["message"][-10:]), (True, "Saved the picture at 0:01 from examp", "800 × 800."), out)
        self.assertEqual((asked, out["page"]), ([film, "0.999500"], page))  # The picture that begins at 1.00.
        self.assertIn("2 seconds after you pressed", grab(at="1.00&grabbit-late=2.0")["message"])
        self.assertTrue(grab(at="0.00")["ok"])
        self.assertEqual(asked, [film, "0.000000"])
        # Past the last picture that one, and in a file that doesn't say when each is shown the first.
        self.assertTrue(grab(at="9.00")["ok"])
        self.assertEqual(asked, [film, "1.959500"])
        self.assertTrue(grab(at="9.00", first=False)["ok"])
        self.assertEqual(asked, [film, "0.000000"])
        gone = grab(fetched=False)
        self.assertEqual((gone["ok"], gone["reason"], gone.get("ask")), (False, "missing", None))
        self.assertFalse(grab("https://router.local/film.mp4")["ok"])
        self.assertEqual(asked, [])

    @unittest.skipUnless(save.tool("ffmpeg"), "needs ffmpeg")
    def test_the_last_picture_when_the_sound_goes_on(self):
        """The browser keeps showing it. The first one is something else."""
        with tempfile.TemporaryDirectory() as tmp:
            film, saved = Path(tmp, "film.mp4"), Path(tmp, "saved")
            saved.mkdir()
            subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", "color=red:s=320x240:r=25:d=2", "-f", "lavfi", "-i", "color=blue:s=320x240:r=25:d=2",
                            "-f", "lavfi", "-i", "sine=d=6", "-filter_complex", "[0][1]concat", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(film)], check=True)
            link = "https://cdn.example.net/film.mp4#grabbit-from=https%3A%2F%2Fexample.com%2F&grabbit-at="
            real = save.run_download
            for at, blue in (("1.00", False), ("3.00", True), ("5.90", True)):
                def fetch(cmd, folder, deadline):
                    if "-o" not in cmd:
                        return real(cmd, folder, deadline)
                    Path(cmd[cmd.index("-o") + 1]).write_bytes(film.read_bytes())
                    return 0, deadline, ""
                with mock.patch.object(save, "ROOT", saved), mock.patch.object(save, "load_config", AS_IT_CAME), \
                        mock.patch.object(save, "run_download", fetch), mock.patch.object(save, "is_local", lambda host: False):
                    out = save.main("url", (link + at).encode())
                dot = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", out["files"][0], "-vf", "scale=1:1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                                     capture_output=True, check=True).stdout
                self.assertEqual(dot[2] > dot[0], blue, at)

    @unittest.skipUnless(save.tool("ffmpeg"), "needs ffmpeg")
    def test_the_picture_the_browser_shows_and_not_the_next(self):
        """The one that began last, as Chrome shows them, also when a video doesn't have as many each second."""
        with tempfile.TemporaryDirectory() as tmp:
            film = Path(tmp, "film.mp4")
            for rate, some, times in (("25", "1", {0: 0, 0.0399: 0, 0.04: 1, 0.9993: 24, 1.0375: 25, 9: 49}),
                                      ("30000/1001", "1", {0.033366: 1, 0.5: 14, 0.9: 26, 1.000999: 29, 1.001: 30}),
                                      ("25", "lt(n,20)+gt(n,40)", {0.75: 18, 0.9: 19, 1.6: 19, 1.65: 41})):
                subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=black:s=64x64:r={rate}:d=2", "-vf",
                                f"geq=lum='16+4*N':cb=128:cr=128,select='{some}'", "-fps_mode", "vfr", "-c:v", "libx264", "-crf", "1", str(film)], check=True)
                for at, number in times.items():
                    with self.subTest(rate=rate, some=some, at=at):
                        dot, _ = self.shown(film, at)
                        self.assertEqual(round(dot[0] * 219 / 255 / 4), number)
            # The last picture is cut short. Then one from a little before, and not the first.
            cut = Path(tmp, "cut.mp4")
            subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", "color=black:s=64x64:r=25:d=2", "-vf",
                            "geq=lum='if(between(Y,16,48),16+4*N,random(1)*200)':cb=128:cr=128", "-c:v", "libx264", "-bf", "0", "-crf", "1",
                            "-movflags", "+faststart", str(cut)], check=True)
            cut.write_bytes(cut.read_bytes()[:-500])
            dot, _ = self.shown(cut, 9)
            self.assertAlmostEqual(dot[0] * 219 / 255 / 4, 37, delta=1)
            # A part of a broadcast can keep its times. The player then starts at 5 seconds, and not at 0.
            subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-itsoffset", "5", "-i", str(film), "-c", "copy", "-copyts", f"{tmp}/late.mp4"], check=True)
            for at, number in {5: 0, 5.5: 12, 6.65: 41}.items():
                with self.subTest(late=at):
                    dot, _ = self.shown(Path(tmp, "late.mp4"), at)
                    self.assertEqual(round(dot[0] * 219 / 255 / 4), number)

    @unittest.skipUnless(save.tool("ffmpeg"), "needs ffmpeg")
    def test_the_colours_the_browser_shows(self):
        """As in HD when the video doesn't say, unless it is small, and without the mark of a film, which makes the picture
        darker. What is small was measured in Chrome 159 on a Mac, and depends on how the video is packed."""
        h264, vp8 = ["-c:v", "libx264", "-crf", "1"], ["-c:v", "libvpx", "-b:v", "9M", "-qmin", "0", "-crf", "4"]
        hevc = ["-c:v", "libx265", "-x265-params", "log-level=none", "-crf", "1", "-tag:v", "hvc1"]
        with tempfile.TemporaryDirectory() as tmp:
            for size, codec, written in (("1280x720", h264, "bt709"), ("854x480", h264, "bt709"), ("640x480", h264, "smpte170m"),
                                         ("360x640", h264, "bt709"), ("960x540", hevc, "smpte170m"), ("1280x720", hevc, "bt709"),
                                         ("960x540", vp8, "smpte170m"), ("1280x720", vp8, "bt709")):
                film = Path(tmp, "film.webm" if codec is vp8 else "film.mp4")
                for mark in ("unknown", "bt709"):
                    with self.subTest(size=size, codec=codec[1], mark=mark):
                        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=0x19e680:s={size}:r=25:d=1", "-vf",
                                        f"scale=out_color_matrix={written if mark == 'unknown' else mark}:out_range=tv:flags=accurate_rnd+full_chroma_int,format=yuv420p,"
                                        f"setparams=colorspace={mark}:color_primaries={mark}:color_trc={mark}", *codec, str(film)], check=True)
                        self.assertEqual("bt709" in save.probe(film), mark == "bt709")
                        dot, saved = self.shown(film, 0.5)
                        self.assertLessEqual(max(abs(a - b) for a, b in zip(dot, b"\x19\xe6\x80")), 1, list(dot))
                        said = save.probe(saved)
                        self.assertNotRegex(said, r"bt709/bt709|\(pc, gbr/unknown/bt709|/bt709,")

    @unittest.skipUnless(save.tool("ffmpeg"), "needs ffmpeg")
    def test_a_film_with_points_that_are_not_square(self):
        """Old television and DV. The browser shows it wide, and says that it is 1024 × 576."""
        with tempfile.TemporaryDirectory() as tmp:
            film = Path(tmp, "film.mp4")
            for size, points, shown in (("720x576", "64/45", (1024, 576)), ("720x480", "8/9", (720, 540)), ("320x240", "1", (320, 240)), ("320x240", "0", (320, 240))):
                with self.subTest(size=size, points=points):
                    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc=s={size}:r=25:d=1", "-vf", f"setsar={points}",
                                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(film)], check=True)
                    _, saved = self.shown(film, 0.5)
                    self.assertEqual(tuple(save.picture_sizes([saved])[saved]), shown)

    def shown(self, film, at):
        """What Save Video Frame gives from this film, on another site: one of its dots, and the file."""
        real, folder = save.run_download, Path(tempfile.mkdtemp(dir=film.parent))
        def fetch(cmd, tmp, deadline):
            if "-o" not in cmd:
                return real(cmd, tmp, deadline)
            Path(cmd[cmd.index("-o") + 1]).write_bytes(film.read_bytes())
            return 0, deadline, ""
        with mock.patch.object(save, "ROOT", folder), mock.patch.object(save, "load_config", AS_IT_CAME), \
                mock.patch.object(save, "run_download", fetch), mock.patch.object(save, "is_local", lambda host: False):
            out = save.main("url", f"https://cdn.example.net/film.mp4#grabbit-from=https%3A%2F%2Fexample.com%2F&grabbit-at={at:.6f}".encode())
        return subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", out["files"][0], "-vf", "crop=1:1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                              capture_output=True, check=True).stdout, Path(out["files"][0])

    def test_the_browser_is_asked_for_what_a_site_refused(self):
        page = "#grabbit-from=https%3A%2F%2Fwork.example.com%2Fboard"
        def ask(link, reason="refused", ok=False):
            answer = {"ok": ok, "reason": reason, "message": "", "files": []}
            with mock.patch.object(save, "download_alone", return_value=answer), mock.patch.object(save, "named_post", return_value=None), \
                    mock.patch.object(save, "content_type", return_value="text/html"):
                return save.main("url", link.encode()).get("ask")

        self.assertEqual(ask("https://files.example.net/a.png" + page), ["https://files.example.net/a.png"])
        self.assertEqual(ask("https://files.example.net/view?id=7" + page, "login"), ["https://files.example.net/view?id=7"])
        # The original first, and the picture that was shown last.
        self.assertEqual(ask("https://work.example.com/wp-content/uploads/a-300x200.jpg" + page, "missing"),
                         ["https://work.example.com/wp-content/uploads/a.jpg", "https://work.example.com/wp-content/uploads/a-300x200.jpg"])
        self.assertEqual(ask("https://work.example.com/file.png" + page + "&grabbit-image=https%3A%2F%2Ffiles.example.net%2Fsmall.png"),
                         ["https://work.example.com/file.png", "https://files.example.net/small.png"])
        # Some servers never answer anything but a browser.
        self.assertEqual(ask("https://files.example.net/a.png" + page, "timeout"), ["https://files.example.net/a.png"])
        # Not when it came, when the disk is full, or for what isn't one file: a page, a player, a post.
        self.assertIsNone(ask("https://files.example.net/a.png" + page, None, ok=True))
        self.assertIsNone(ask("https://files.example.net/a.png" + page, "full"))
        self.assertIsNone(ask("https://files.example.net/a.png"))
        self.assertIsNone(ask("https://work.example.com/board" + page))
        self.assertIsNone(ask("https://player.example.net/1" + page + "&grabbit-frame"))
        self.assertIsNone(ask("https://work.example.com/film" + page + "&grabbit-length=9.00&grabbit-more"))
        self.assertIsNone(ask("https://www.instagram.com/p/ABC123/", "login"))

    def test_a_still_when_its_video_cannot_be_had(self):
        page, film = "https://example.com/film", "https://example.com/film.mp4"
        still = "https://cdn.example.com/stills/one.jpg"
        def grab(link, works, reason="unsupported", player=False):
            asked = []
            def download(post):
                asked.append(post["media"])
                ok = post["media"] in works
                return save.result(ok, works[post["media"]] if ok else "No video here.", [Path("x")] if ok else [], None if ok else reason)
            link += "#grabbit-from=https%3A%2F%2Fexample.com%2Ffilm" + ("&grabbit-length=9.00" if link == page else "") + \
                "&grabbit-image=https%3A%2F%2Fcdn.example.com%2Fstills%2Fone.jpg"
            with mock.patch.object(save, "download_alone", download), mock.patch.object(save, "named_post", return_value=player), \
                    mock.patch.object(save, "is_local", return_value=False):
                out = save.save_post(link)
            return asked, out["ok"], out["message"], out["reason"], out.get("ask")

        saved = {page: "Saved the video.", still: "Saved the picture."}
        self.assertEqual(grab(page, saved), ([page], True, "Saved the video.", None, None))
        # It plays, so there is a video, also when nobody can find its file.
        self.assertEqual(grab(page, {}), ([page, still], False, save.PUT_TOGETHER, "unsupported", None))
        self.assertEqual(grab(page, {still: "Saved the picture."}),
                         ([page, still], True, save.PUT_TOGETHER + " Saved its picture instead.", "still", None))
        with mock.patch.object(save, "download_alone", lambda post: save.result(False, "No video here.", reason="unsupported")), \
                mock.patch.object(save, "named_post", return_value=None), mock.patch.object(save, "is_local", return_value=False):
            for length, message in ((4.08, save.PUT_TOGETHER), (0, "No video here.")):
                self.assertEqual(save.save_post(f"{page}#grabbit-from=https%3A%2F%2Fexample.com%2Ffilm&grabbit-length={length:.2f}&grabbit-more")["message"], message)
        for reason in ("drm", "live", "login", "timeout"):
            self.assertEqual(grab(page, {still: "Saved the picture."}, reason),
                             ([page, still], True, "No video here. Saved its picture instead.", "still", None))
        self.assertEqual(grab(page, {still: "Already in Downloads."}), ([page, still], True, "Already in Downloads.", None, None))
        # The page's player has the video, or says why it can't be had.
        player = {"media": "https://player.example.net/1"}
        self.assertEqual(grab(page, {player["media"]: "Saved the video."}, player=player)[:3], ([page, player["media"]], True, "Saved the video."))
        # A file that is gone, or its server: the page first, and then what the browser can get.
        for reason in "missing", "network", "ratelimit":
            self.assertEqual(grab(film, {page: "Saved the video."}, reason), ([film, page], True, "Saved the video.", None, None))
        self.assertEqual(grab(film, {}, "missing"), ([film, page], False, "No video here.", "missing", [film, still]))
        self.assertEqual(grab(film, {still: "Saved the picture."}, "drm")[1:4], (True, "No video here. Saved its picture instead.", "still"))

    def test_a_picture_in_a_frame_without_a_video(self):
        still, frame = "https://cdn.example.com/one.jpg", "https://frame.example.net/embed/7"
        link = frame + "#grabbit-from=https%3A%2F%2Fexample.com%2F&grabbit-frame&grabbit-image=https%3A%2F%2Fcdn.example.com%2Fone.jpg"

        def grab(reason, works=True):
            def download(post):
                if post["media"] == frame:
                    return save.result(False, "No video here.", reason=reason)
                self.assertEqual((post["media"], post["methods"]), (still, ["file"]))
                return save.result(works, "Saved 1 from example.com to x" if works else "No.", ["x"] if works else [], None if works else "login")
            with mock.patch.object(save, "download_alone", download), mock.patch.object(save, "named_post", return_value=None), \
                    mock.patch.object(save, "is_local", return_value=False):
                answer = save.save_post(link)
            return answer["ok"], answer["message"], answer["reason"], answer.get("ask")

        self.assertEqual(grab("unsupported"), (True, "Saved 1 from example.com to x. Found no video there, so you got the picture.", "still", None))
        self.assertEqual(grab("drm"), (True, "No video here. Saved its picture instead.", "still", None))
        # The browser has the login for the picture, too.
        self.assertEqual(grab("unsupported", works=False), (False, "No.", "login", [still]))
        self.assertEqual(grab("drm", works=False), (False, "No video here.", "drm", None))

    def check_page(self, answers, **patches):
        """A site that asks for a browser check, and what its page answers each time."""
        post, calls = save.parse("https://dribbble.com/shots/123"), []

        def run(cmd, tmp, deadline):
            calls.append(cmd)
            now = answers[min(len(calls), len(answers)) - 1]
            if now:
                return 1, "", now if isinstance(now, str) else "ERROR: dribbble.com asked for a browser check"
            (Path(tmp) / "p").mkdir()
            (Path(tmp) / "p/1.png").write_bytes(b"x")
            return 0, "", ""

        times = iter(range(1000))
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "ROOT", Path(tmp)), \
                mock.patch.object(save, "load_config", lambda: {**AS_IT_CAME(), "cookiesFrom": "chrome"}), \
                mock.patch.object(save, "has_cookies", lambda b: True), \
                mock.patch.object(save, "cookie_args", return_value=["--cookies", "x"]), \
                mock.patch.object(save, "cookies_changed", lambda b: next(times)), \
                mock.patch.object(save, "run_download", run), mock.patch.object(save.time, "sleep"), \
                mock.patch.object(save.subprocess, "run", return_value=mock.Mock(returncode=0)) as opened:
            answer = save.download(post)
        return answer, calls, [c.args[0] for c in opened.call_args_list if "open" in c.args[0][0]]

    def test_a_browser_check_is_passed_in_the_browser(self):
        answer, calls, opened = self.check_page([True, True, False])
        self.assertTrue(answer["ok"])
        self.assertEqual(len(calls), 3)
        self.assertEqual(opened, [["/usr/bin/open", "-g", "-b", "com.google.Chrome", "https://dribbble.com/shots/123"]])

    def test_the_one_that_waited_for_its_turn_does_not_give_up(self):
        busy, clock = "HTTP Error 429", iter(range(0, 1000, 2))
        with mock.patch.object(save.time, "monotonic", lambda: next(clock)):
            answer, calls, opened = self.check_page([True, busy, busy, False])
        self.assertTrue(answer["ok"])
        # The first one has opened the page already.
        self.assertEqual((len(calls), opened), (4, []))

    def test_too_many_requests_right_after_the_check_passes(self):
        answer, calls, opened = self.check_page([True, "HTTP Error 429", "HTTP Error 429", False])
        self.assertEqual((answer["ok"], len(calls), len(opened)), (True, 4, 1))
        answer, calls, opened = self.check_page([True, "HTTP Error 404", False])
        self.assertEqual((answer["reason"], len(calls)), ("missing", 2))

    def test_the_picture_of_a_link_in_a_post(self):
        def bluesky(embed):
            return save.bluesky_media(json.dumps({"thread": {"post": {"embed": embed}}}), "")
        card = {"uri": "https://nytimes.com/a", "thumb": "https://cdn.bsky.app/a"}
        self.assertEqual(bluesky({"external": card}), [["https://cdn.bsky.app/a"]])
        self.assertEqual(bluesky({"media": {"external": card}, "record": {}}), [["https://cdn.bsky.app/a"]])
        self.assertEqual(bluesky({"external": dict(card, uri="https://media.tenor.com/x/a.gif?hh=1")}),
                         [["https://media.tenor.com/x/a.gif?hh=1", "https://cdn.bsky.app/a"]])
        # yt-dlp takes the video.
        self.assertEqual(bluesky({"external": dict(card, uri="https://youtu.be/dQw4w9WgXcQ")}), [])
        self.assertEqual([bluesky(None), bluesky({"images": []}), save.bluesky_media("<html>", "")], [[], [], []])
        self.assertEqual(save.mastodon_media('{"media_attachments": [], "card": {"image": "https://a.b/c.webp"}}', ""),
                         [["https://a.b/c.webp"]])
        self.assertEqual(save.mastodon_media('{"media_attachments": [{"url": "https://a.b/1.jpg", "remote_url": null}], '
                                             '"card": {"image": "https://a.b/c.webp"}}', ""), [["https://a.b/1.jpg"]])
        self.assertEqual([save.mastodon_media(t, "") for t in ("[]", '{"card": null}', "<html>")], [[], [], []])

    def test_no_check_opens_nothing(self):
        answer, calls, opened = self.check_page([False])
        self.assertEqual((answer["ok"], len(calls), opened), (True, 1, []))

    def test_the_same_post_twice_at_once_takes_turns(self):
        import threading
        order = []
        with tempfile.TemporaryDirectory() as tmp:
            script = ("import importlib.util, sys, time\nfrom pathlib import Path\n"
                      f"s = importlib.util.spec_from_file_location('s', {str(ROOT / 'save.py')!r}); m = importlib.util.module_from_spec(s)\n"
                      "s.loader.exec_module(m); m.SUPPORT = Path(sys.argv[1])\n"
                      "with m.only_one('x.lock', sys.argv[2]):\n print('in', flush=True); time.sleep(0.6); print('out', flush=True)")

            def go(name):
                p = subprocess.Popen([sys.executable, "-I", "-c", script, tmp, name], stdout=subprocess.PIPE, text=True)
                for line in p.stdout:
                    order.append((name, line.strip()))
                p.stdout.close(), p.wait()

            for names, apart in ((("a", "a"), True), (("a", "b"), False)):
                order.clear()
                threads = [threading.Thread(target=go, args=(n,)) for n in names]
                [t.start() for t in threads], [t.join() for t in threads]
                self.assertEqual([w for _, w in order] == ["in", "out", "in", "out"], apart, order)

    def test_a_radio_station_is_a_live_stream(self):
        """It sends sound for as long as someone listens, as some cameras do with pictures. Fetched, it would go on for three hours."""
        heads = {"/radio": {"Content-Type": "audio/mpeg", "icy-br": "128"}, "/camera": {"Content-Type": "multipart/x-mixed-replace; boundary=x"},
                 "/file": {"Content-Type": "audio/mpeg", "icy-name": "Radio", "Content-Length": "40014"}}

        class Station(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                for name, value in heads[self.path].items():
                    self.send_header(name, value)
                self.end_headers()
                with contextlib.suppress(OSError):  # Grabbit hung up.
                    self.wfile.write(b"ID3\3\0\0\0\0\0\0\xff\xfb\x90\x64")
                    for _ in range(4 if self.path == "/file" else 100):
                        self.wfile.write(bytes(10000))
                        time.sleep(.1)

            def log_message(self, *_):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Station)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        post = save.generic("https://example.com/p1.mp3#grabbit-from=https%3A%2F%2Fexample.com%2F")
        for path, reason in (("/radio", "live"), ("/camera", "live"), ("/file", None)):

            def commands(post, tmp, config):
                Path(tmp, "f").mkdir()
                return [(["/usr/bin/curl", "-q", "-fsS", "-o", tmp + "/f/download", f"http://127.0.0.1:{server.server_port}{path}"], "f"),
                        (["/bin/sh", "-c", "echo 'ERROR: yt-dlp was asked too' >&2; exit 1"], "v")], []

            with self.subTest(path), tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "ROOT", Path(tmp)), \
                    mock.patch.object(save, "load_config", AS_IT_CAME), mock.patch.object(save, "build_commands", commands), \
                    mock.patch.object(save, "with_extras", lambda cmd, sub: cmd):
                began = time.monotonic()
                answer = save.download(post)
                self.assertEqual((answer["ok"], answer["reason"], len(list(Path(tmp).iterdir()))), (not reason, reason, 0 if reason else 1), answer)
                self.assertLess(time.monotonic() - began, 5)

    def test_a_live_stream_is_explained(self):
        script = "echo '[download] x does not pass filter (!is_live), skipping ..'"
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "ROOT", Path(tmp)), \
                mock.patch.object(save, "build_commands", return_value=([(["/bin/sh", "-c", script], "v")], [])), \
                mock.patch.object(save, "with_extras", lambda cmd, sub: cmd):
            answer = save.download(save.parse("https://vimeo.com/1231885912"))
        self.assertEqual((answer["ok"], answer["reason"]), (False, "live"))

    def test_a_downloaders_exit_code_reaches_grabbit(self):
        # gallery-dl's main() returns its exit code, and doesn't exit with it.
        with tempfile.TemporaryDirectory() as tmp:
            package = Path(tmp) / "gallery_dl"
            package.mkdir()
            (package / "__init__.py").write_text("def main(): return 4")
            with mock.patch.object(save, "vendor_with", lambda name: Path(tmp)):
                self.assertEqual(subprocess.run(save.gallery_command()).returncode, 4)

    def test_a_page_without_the_post_is_fetched_again(self):
        fetched = []

        def page(cmd, found):
            fetched.append(cmd)
            return None, ("post" if len(fetched) == 2 else "other") + "\n200", 0, ""

        def read(text, url):
            return [["https://example.com/1"]] if text == "post" else []

        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(save.PAGES, {"linkedin": (read, False)}), \
                mock.patch.object(save, "name_by_type"), mock.patch.object(save.time, "sleep"), mock.patch.object(save, "page_as_it_comes", page), \
                mock.patch.object(subprocess, "run", lambda cmd, **kwargs: subprocess.CompletedProcess(cmd, 0)):
            self.assertEqual(save.page_main(["linkedin", "https://example.com/post", tmp + "/p"]), 0)
            self.assertEqual(len(fetched), 2)


class Quick(unittest.TestCase):
    """What makes a grab take less time must give the same as before."""

    def test_the_rest_of_a_page_is_not_waited_for(self):
        story = lambda text: re.findall(r"story \d", text)
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp, "server")
            script.write_text("printf '<script>nothing</scr'; sleep 0.1; printf 'ipt><script>story 1</script>'; exec sleep 9\n")
            began = time.monotonic()
            self.assertEqual(save.page_as_it_comes(["/bin/sh", str(script)], story),
                             (["story 1"], "<script>nothing</script><script>story 1</script>", 0, ""))
            self.assertLess(time.monotonic() - began, 5)
            # Without it, the page comes whole, and what went wrong with it.
            script.write_text("printf '<p>story 1</p>'; echo 'curl: (28) Operation too slow' >&2; exit 28\n")
            self.assertEqual(save.page_as_it_comes(["/bin/sh", str(script)], story), (None, "<p>story 1</p>", 28, "curl: (28) Operation too slow\n"))
            # Cancel doesn't wait for a server that is silent.
            script.write_text("printf '<script></script>'; exec sleep 9\n")
            began = time.monotonic()
            with self.assertRaises(save.Stopped):
                save.page_as_it_comes(["/bin/sh", str(script)], lambda text: save.stop(None, None))
            self.assertLess(time.monotonic() - began, 5)

    # As much of gallery-dl as TOGETHER uses. Each file takes a while, and ends up as its name and what was fetched.
    GALLERY = """
import os, sys, time, types
class PathFormat:
    realdirectory = "post/"
    def build_filename(self, kwdict): return kwdict["name"]
class config:
    set = lambda *a: None
class Out:
    def success(self, path): print(path)
class DownloadJob:
    def __init__(self):
        self.pathfmt, self.downloaders, self.status, self.out = PathFormat(), {}, 0, Out()
        self.extractor = types.SimpleNamespace(log=types.SimpleNamespace(error=lambda text, *more: print(text % more, file=sys.stderr)))
    def handle_url(self, url, kwdict):
        self.pathfmt.name = self.pathfmt.realdirectory + kwdict["name"]
        if os.path.exists(self.pathfmt.name): return print("skipped", url)
        for n in range(4):
            time.sleep(kwdict.get("wait", 0.3) / 4)
            self.out.progress(400, n * 100, 0)
        if url == "gone": self.status |= 4; return
        if url == "full": raise OSError(28, "No space left on device")
        if not os.path.isdir(self.pathfmt.realdirectory): time.sleep(0.1); os.makedirs(self.pathfmt.realdirectory)  # As the real one.
        with open(self.pathfmt.name, "x") as f: f.write(url)
        self.out.success(self.pathfmt.name)
    def handle_finalize(self): print("finished", sorted(os.listdir("post")) if os.path.isdir("post") else [])
class extractor: modules = ["artstation", "twitter", "vimeo"]
def main():
    from gallery_dl import job
    one = job.DownloadJob()
    for url, kwdict in eval(sys.argv[1]): one.handle_url(url, kwdict); kwdict.clear()
    one.handle_finalize(); print(extractor.modules); return one.status
"""

    def together(self, files, link="https://x.com/a/status/1"):
        with tempfile.TemporaryDirectory() as tmp:
            package = Path(tmp, "vendor", "gallery_dl")
            package.mkdir(parents=True), Path(tmp, "out").mkdir()
            (package / "__init__.py").write_text(self.GALLERY)
            (package / "job.py").write_text("from gallery_dl import DownloadJob\n")
            began = time.monotonic()
            run = subprocess.run([sys.executable, "-IB", "-c", save.guarded(save.TOGETHER), str(package.parent), repr(files), link], cwd=Path(tmp, "out"),
                                 capture_output=True, text=True)
            return run, {p.name: p.read_text() for p in Path(tmp, "out").glob("post/*")}, time.monotonic() - began

    def test_the_files_of_a_post_come_together(self):
        files = [(f"https://example.com/{i}", {"name": f"{i}.jpg"}) for i in range(8)]
        run, came, took = self.together(files)
        self.assertEqual(came, {f"{i}.jpg": f"https://example.com/{i}" for i in range(8)}, run.stderr)
        self.assertLess(took, 1.8)  # One after the other: 2.4 seconds.
        self.assertEqual((run.returncode, run.stdout.splitlines()[-1]), (0, "['twitter', 'artstation', 'vimeo']"))
        self.assertIn("['0.jpg', '1.jpg'", run.stdout)  # Not finished before all of them were there.

    def test_a_post_that_takes_a_while_says_how_far_it_has_come(self):
        run, came, _ = self.together([(f"https://example.com/{i}", {"name": f"{i}.jpg", "wait": wait}) for i, wait in enumerate((0, 1.2, 1.6, 2))])
        told = save.progress_values(run.stdout)
        self.assertEqual((len(came), told, told[-1]), (4, sorted(set(told)), 100), run.stderr)
        self.assertTrue(25 < told[0] < 100, told)

    def test_a_long_post_on_x_that_mentions_someone(self):
        reader = """
class TwitterExtractor:
    def _transform_tweet(self, tweet):
        note = tweet.get("note_tweet")
        return [u["name"] for u in note["note_tweet_results"]["result"]["entity_set"]["user_mentions"]] if note else "short"
"""
        main = """
def main():
    from gallery_dl.extractor.twitter import TwitterExtractor
    long = {"note_tweet": {"note_tweet_results": {"result": {"entity_set": {"user_mentions": [{"screen_name": "nasa"}, {"screen_name": "a", "name": "A"}]}}}}}
    print([TwitterExtractor()._transform_tweet(x) for x in (long, {})])
"""
        with tempfile.TemporaryDirectory() as tmp:
            (package := Path(tmp, "gallery_dl", "extractor")).mkdir(parents=True)
            (package / "twitter.py").write_text(reader), (package / "__init__.py").write_text("modules = []\n")
            (package.parent / "__init__.py").write_text(main), (package.parent / "config.py").write_text("")
            (package.parent / "job.py").write_text("class DownloadJob: pass\n")
            for code in (save.package_in(Path(tmp), "gallery_dl")[3], save.guarded(save.TOGETHER)):
                run = subprocess.run([sys.executable, "-IB", "-c", code, tmp, "https://x.com/a/status/1"], capture_output=True, text=True)
                self.assertEqual(run.stdout, "[['nasa', 'A'], 'short']\n", run.stderr)

    def test_a_known_post_with_nothing_in_it(self):
        """The video tool follows the link in a post and finds no video there. That says nothing when the other one stumbled."""
        nothing = "echo 'ERROR: Unsupported URL: https://example.com/' >&2; exit 1"
        for first, reason, message in (("exit 0", "nomedia", "This post has no pictures or videos to save."),
                                       ("echo \"An unexpected error occurred: KeyError - 'name'\" >&2; exit 1", "failed", save.FAILED + " Try again." + save.NEWER_TOOLS)):
            commands = [(["/bin/sh", "-c", first], "g"), (["/bin/sh", "-c", nothing], "v")]
            with self.subTest(reason), tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "ROOT", Path(tmp)), \
                    mock.patch.object(save, "build_commands", return_value=(commands, [])), mock.patch.object(save, "with_extras", lambda cmd, sub: cmd):
                answer = save.download(save.parse("https://x.com/a/status/1"))
            self.assertEqual((answer["reason"], answer["message"]), (reason, message))

    def test_the_same_song_in_every_part_of_a_story_comes_once(self):
        files = [("https://example.com/song", {"name": "song.mp3"}), ("https://example.com/1", {"name": "1.jpg", "wait": 0}),
                 ("https://example.com/song", {"name": "song.mp3"})]
        run, came, _ = self.together(files)
        self.assertEqual((run.returncode, came), (0, {"song.mp3": "https://example.com/song", "1.jpg": "https://example.com/1"}), run.stderr)
        self.assertIn("skipped https://example.com/song", run.stdout)

    def test_one_that_does_not_come_is_said_and_the_others_stay(self):
        run, came, _ = self.together([("a", {"name": "a.jpg"}), ("gone", {"name": "b.jpg"}), ("full", {"name": "c.jpg"})])
        self.assertEqual((run.returncode, came), (4 | 128, {"a.jpg": "a"}))
        self.assertEqual(save.explain([run.stderr], [])[0], "full")
        run, came, _ = self.together([], link="https://example.com")  # Nothing to fetch.
        self.assertEqual((run.returncode, came), (0, {}), run.stderr)

    # Facebook, as far as the real gallery-dl looks. It writes down what was asked for, and turns away what is in GONE.
    FACEBOOK = """
import os, sys, time, types
from gallery_dl.extractor import facebook
def request(self, url, **more):
    with open(os.environ["ASKED"], "a") as f: f.write(url + "\\n")
    time.sleep(0.2)
    photo = url.partition("fbid=")[2].partition("&")[0]
    if photo and (os.environ["GONE"] == "all" or photo + "\\n" in os.environ["GONE"] and open(os.environ["ASKED"]).read().count(url) == 1): url = self.root + "/login/"
    n = int(photo or 0)
    text = '"mediaSetToken":"pcb.5"{"__typename":"Photo","id":"1"' + "".join(f'photo\\\\/?fbid={x}' for x in (1, 2, 3)) if not photo else (
        f'"__isNode":"Photo","id":"{n}" "url":"https:\\\\/\\\\/www.facebook.com\\\\/photo\\\\/?fbid={n}&set=pcb.5" ,"image":{{"uri":"https://a.example/{n}.jpg","'
        + os.environ["OWNER"] + f' "nextMediaAfterNodeId":{{"__typename":"Photo","id":"{n % 6 + 1}"')
    return types.SimpleNamespace(url=url, text=text, content=text.encode())
facebook.FacebookExtractor.request = request
"""

    def facebook(self, link, gone="", owner='"owner":{"__typename":"User","name":"NASA"', more=()):
        """What gallery-dl finds there, what it asked for, and how long it took."""
        vendor = Path(sys.executable).parents[3] / "vendor"
        if not (vendor / "gallery_dl").is_dir():
            self.skipTest("only with the Python and the gallery-dl inside Grabbit")
        with tempfile.TemporaryDirectory() as tmp:
            began = time.monotonic()
            run = subprocess.run([sys.executable, "-IB", "-c", save.guarded(self.FACEBOOK + save.TOGETHER), str(vendor), "--config-ignore", "-j", *more, link],
                                 capture_output=True, text=True, env={"HOME": tmp, "ASKED": tmp + "/asked", "GONE": gone, "OWNER": owner})
            took = time.monotonic() - began
            asked = [x.removeprefix("https://www.facebook.com") for x in Path(tmp, "asked").read_text().splitlines()]
        self.assertEqual(run.returncode, 0, run.stderr)
        return [(x[1], x[2]["num"]) for x in json.loads(run.stdout) if x[0] == 3], asked, took

    def test_the_pages_of_a_facebook_post_come_together(self):
        every = [(f"https://a.example/{n}.jpg", n) for n in range(1, 7)]
        link = "https://www.facebook.com/media/set/?set=pcb.5"
        # The post told of four, the page with all of them shows three, and the last two only have each other's number.
        found, asked, took = self.facebook(link + "&photos=1,2,3,4")
        self.assertEqual((found, len(asked), len(set(asked))), (every, 7, 7))
        self.assertLess(took, 1.5)
        self.assertEqual(self.facebook(link)[0], every)
        # One that is turned away is asked for once more, on its own, and the ones after it aren't asked for in vain.
        found, asked, _ = self.facebook(link + "&photos=1,2,3,4,5,6", gone="2\n")
        self.assertEqual((found, asked.count("/photo/?fbid=2&set=pcb.5")), (every, 2))
        # When Facebook wants a login, that is said after the four that were on their way, and not after forty.
        found, asked, _ = self.facebook(link + "&photos=" + ",".join(map(str, range(1, 40))), gone="all")
        self.assertEqual((found, len(asked) <= 7), ([], True), asked)

    def test_one_picture_of_a_facebook_post_leaves_the_pages_after_it(self):
        link = "https://www.facebook.com/media/set/?set=pcb.5&photos=" + ",".join(map(str, range(1, 40)))
        found, asked, _ = self.facebook(link, more=["--range", "2"])
        self.assertEqual((found, sorted(re.findall(r"fbid=(\d+)", " ".join(asked))), len(asked)), ([("https://a.example/2.jpg", 2)], ["1", "2", "3"], 4))

    def test_one_picture_on_facebook_takes_one_page(self):
        link = "https://www.facebook.com/photo/?fbid=4"
        self.assertEqual(self.facebook(link)[:2], ([("https://a.example/4.jpg", 1)], ["/photo/?fbid=4&set="]))
        found, asked, _ = self.facebook(link, owner="")  # It doesn't say whose it is.
        self.assertEqual((found, asked[-1]), ([("https://a.example/4.jpg", 1)], "/media/set/?set=pcb.5"))

    # Pinterest and its pictures, as far as the real gallery-dl sees. It writes down what is asked and what is answered.
    PINTEREST = """
import io, json, os, time, urllib3
from requests.adapters import HTTPAdapter
picture = b"\\x89PNG\\r\\n\\x1a\\n" + bytes(range(256)) * 9999
def send(self, request, **more):
    url = request.url.partition("?")[0]
    def told(what):
        with open(os.environ["ASKED"], "a") as f: f.write(what + " " + url.rpartition("/")[2] + "\\n")
    told("asked"); time.sleep(0.3); told("answered")
    body = {"https://www.pinterest.com/resource/PinResource/get/": json.dumps({"resource_response": {"data": {
            "id": "5", "images": {"orig": {"url": "https://i.pinimg.com/originals/a.png"}}}}}).encode(),
            "https://i.pinimg.com/originals/a.png": picture}.get(url)
    if open(os.environ["ASKED"]).read().count("asked " + os.environ["GONE"]) == 1 and url.endswith("/" + os.environ["GONE"]): body = None
    return self.build_response(request, urllib3.HTTPResponse(io.BytesIO(body or b"no"), {"Content-Length": str(len(body or b"no"))}, 200 if body else 403, preload_content=False))
HTTPAdapter.send = send
"""

    def test_the_picture_comes_while_pinterest_says_what_it_is(self):
        vendor = Path(sys.executable).parents[3] / "vendor"
        if not (vendor / "gallery_dl").is_dir():
            self.skipTest("only with the Python and the gallery-dl inside Grabbit")
        picture = b"\x89PNG\r\n\x1a\n" + bytes(range(256)) * 9999
        usual = ["asked ", "answered ", "asked a.png", "answered a.png"]
        for early, gone, order in (("a.png", "-", ["asked", "asked", "answered", "answered"]),  # Both at once, and the picture only once.
                                   ("b.png", "-", []),
                                   ("a.png", "a.png", ["asked", "asked", "answered", "answered", "asked a.png", "answered a.png"]),
                                   (None, "-", usual)):
            with self.subTest(early=early, gone=gone), tempfile.TemporaryDirectory() as tmp:
                told = ["-o", "early=https://i.pinimg.com/originals/" + early] if early else []
                run = subprocess.run([sys.executable, "-IB", "-c", save.guarded(self.PINTEREST + save.TOGETHER), str(vendor), "--config-ignore",
                                      "-D", tmp + "/out", *told, "https://www.pinterest.com/pin/5/"], capture_output=True, text=True, cwd=tmp,
                                     env={"HOME": tmp, "ASKED": tmp + "/asked", "GONE": gone})
                self.assertEqual(run.returncode, 0, run.stderr)
                self.assertEqual([p.read_bytes() == picture for p in Path(tmp, "out").iterdir()], [True])  # To the last byte.
                said = Path(tmp, "asked").read_text().splitlines()
                if early == "b.png":  # That one can come before or after the other is asked for.
                    self.assertEqual(sorted(said), sorted(x + y for x in ("asked ", "answered ") for y in ("", "a.png", "b.png")))
                else:
                    self.assertEqual([x[:len(y)] for x, y in zip(said, order, strict=True)], order)

    def test_a_picture_that_comes_slowly_is_waited_for(self):
        """What comes early must be seen coming, or it is taken for a server that says nothing."""
        vendor = Path(sys.executable).parents[3] / "vendor"
        if not (vendor / "gallery_dl").is_dir():
            self.skipTest("only with the Python and the gallery-dl inside Grabbit")
        slow = self.PINTEREST.replace("io.BytesIO(body or b\"no\")", "Slow(body or b\"no\")") + """
class Slow(io.BytesIO):
    def read(self, size=-1):
        if len(self.getvalue()) > 1 << 20: time.sleep(0.1)
        return super().read(size)
"""
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "IDLE_SECONDS", 2), \
                mock.patch.dict(os.environ, {"HOME": tmp, "ASKED": tmp + "/asked", "GONE": "-"}):
            code, _, err = save.run_download([sys.executable, "-IB", "-c", save.guarded(slow + save.TOGETHER), str(vendor), "--config-ignore", "-D", tmp + "/out",
                                              "-o", "early=https://i.pinimg.com/originals/a.png", "https://www.pinterest.com/pin/5/"], tmp, time.monotonic() + 2)
            self.assertEqual((code, [p.name for p in Path(tmp, "out").iterdir()]), (0, ["pinterest_5.png"]), err)
            self.assertEqual(Path(tmp, "asked").read_text().count("asked a.png"), 1)

    def test_which_picture_from_pinterest_comes_early(self):
        link, own = "https://www.pinterest.com/pin/5/", "https://i.pinimg.com/originals/ab/cd/ef/x.png"
        for shown, more, expected in ((own, {}, own), ("https://i.pinimg.com/736x/ab/cd/ef/x.png", {}, own), (own, {"only_sound": True}, None),
                                      ("https://i.pinimg.com/videos/thumbnails/originals/ab/x.jpg", {}, None), (None, {}, None)):
            (cmd, *_), *_ = self.commands(link, on_page=shown, **more)
            self.assertEqual([x.removeprefix("early=") for x in cmd if x.startswith("early=")], [expected] if expected else [])

    def test_only_what_grabbit_knows_is_fetched_together(self):
        plain = ["gallery-dl", "https://x.com/a"]
        with mock.patch.object(save, "vendor_with", lambda package: None):  # The one from Homebrew.
            self.assertIs(save.together(plain), plain)
        with mock.patch.object(save, "vendor_with", lambda package: Path("/v")):
            cmd = [*save.gallery_command(), "--config-ignore", "https://x.com/a"]
            self.assertEqual(save.together(cmd), [*cmd[:3], save.guarded(save.TOGETHER), *cmd[4:]])
            self.assertEqual(save.together(plain), plain)

    def commands(self, link, config=None, **more):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "ytdlp_command", lambda: ["yt-dlp"]), \
                mock.patch.object(save, "gallery_command", lambda: ["gallery-dl"]), \
                mock.patch.object(save, "cookie_args", lambda *a: ["--cookies", "c.txt"] if (config or {}).get("cookiesFrom") else []):
            commands, _ = save.build_commands({**(save.parse(link) or save.generic(link)), **more}, tmp, config or {})
            return [(cmd() if callable(cmd) else cmd, sub, callable(cmd)) for cmd, sub in commands]

    def test_youtube_is_asked_the_quick_way_first(self):
        link = "https://www.youtube.com/watch?v=jNQXAC9IVRw"
        for config in ({}, {"cookiesFrom": "chrome"}):
            (quick, _, _), (usual, _, later) = self.commands(link, config)
            self.assertEqual((quick[-3:], later), ([*save.UNASKED, link], True))  # The login isn't read until it's needed.
            self.assertEqual([x for x in quick if x not in save.UNASKED], [x for x in usual if x not in ("--cookies", "c.txt")])
            self.assertEqual("--cookies" in usual, "cookiesFrom" in config)
            self.assertEqual((save.unasked(quick), save.unasked(usual)), (True, False))
        (quick, *_), _ = self.commands(link, {"quality": "best"}, only_sound=True)
        self.assertEqual(quick[-3:-1], save.UNASKED)
        # The quick way has no surround sound, and with a login, the best can be something only that gives.
        for config in ({"quality": "best"}, {"quality": "best", "cookiesFrom": "chrome"}):
            (only, *_), = self.commands(link, config)
            self.assertEqual(("--cookies" in only, save.unasked(only)), ("cookiesFrom" in config, False))
        (only, *_), = [c for c in self.commands("https://vimeo.com/1231885912") if c[1] == "v"]
        self.assertFalse(save.unasked(only))

    # yt-dlp's own way of asking, with another program to solve the puzzle: it says whether it had to read the player.
    PUZZLE = """
import json, types
from yt_dlp import YoutubeDL
from yt_dlp.extractor.youtube.jsc._builtin.ejs import EJSBaseJCP
from yt_dlp.extractor.youtube.jsc.provider import JsChallengeRequest, JsChallengeType, NChallengeInput
class Solver(EJSBaseJCP):
    JS_RUNTIME_NAME = PROVIDER_NAME = "test"
    ie, logger, asked = YoutubeDL({"quiet": True}).get_info_extractor("Youtube"), types.SimpleNamespace(info=lambda text: None), []
    def __init__(self): pass
    def _get_player(self, video_id, player_url): return player_url
    def _construct_stdin(self, player, preprocessed, requests): return json.dumps([player, preprocessed])
    def _run_js_runtime(self, text):
        player, kept = json.loads(text)
        self.asked.append(["read", "kept"][kept])
        if player.endswith("bad") and kept: return '{"type": "result", "responses": [{"type": "error", "error": "no"}]}'
        if player.endswith("worse") and kept: return '{"type": "error", "error": "no"}'
        if player.endswith("never"): return '{"type": "error", "error": "no"}'
        return json.dumps({"type": "result", "responses": [{"type": "result", "data": {"a": "b"}}], "preprocessed_player": player})
for player in eval(sys.argv[1]):
    try: print([x.response.output.results for x in Solver()._real_bulk_solve([JsChallengeRequest(JsChallengeType.N, NChallengeInput(player, ["a"]))] * bool(player))], end=" ")
    except Exception as e: print(type(e).__name__, end=" ")
    print(*Solver.asked); Solver.asked.clear()
"""

    def test_youtubes_player_is_read_once(self):
        vendor = Path(sys.executable).parents[3] / "vendor"
        if not (vendor / "yt_dlp").is_dir():
            self.skipTest("only with the Python and the yt-dlp inside Grabbit")
        right = "[{'a': 'b'}]"
        with tempfile.TemporaryDirectory() as home:
            Path(home, ".cache/yt-dlp/grabbit-2020.01.01").mkdir(parents=True)
            Path(home, ".cache/yt-dlp/youtube-nsig").mkdir()
            def solve(*players, link="https://www.youtube.com/watch?v=jNQXAC9IVRw"):
                run = subprocess.run([sys.executable, "-IB", "-c", save.guarded(save.READ_ONCE + self.PUZZLE), str(vendor), repr(players), link],
                                     capture_output=True, text=True, env={"HOME": home})
                self.assertEqual(run.returncode, 0, run.stderr)
                return run.stdout.splitlines()

            self.assertEqual(solve(""), ["[] "])  # Nothing it knows how to solve.
            self.assertEqual(solve("one", "one"), [right + " read", right + " kept"])
            self.assertEqual(solve("one", "two"), [right + " kept", right + " read"])  # Also the next time Grabbit is asked.
            # When what was kept is of no use, the player is read again.
            self.assertEqual(solve("bad", "bad", "worse", "worse"), [right + " read", right + " kept read"] * 2)
            self.assertEqual(solve("never", "never"), ["JsChallengeProviderError read"] * 2)
            folder, = Path(home, ".cache/yt-dlp").glob("grabbit-*")  # The one for the older version is gone.
            self.assertTrue(Path(home, ".cache/yt-dlp/youtube-nsig").is_dir())
            solve("three", "four", "five")
            self.assertEqual(len(list(folder.iterdir())), save.PLAYERS_KEPT)
            self.assertEqual(solve("five", "one"), [right + " kept", right + " read"])
            next(folder.glob("*five*")).write_text("{")  # Half a file.
            self.assertEqual(solve("five", "five"), [right + " read", right + " kept"])
            # Not for others: it takes time to read all that yt-dlp has about YouTube.
            self.assertEqual(solve("five", link="https://vimeo.com/76979871"), [right + " read"])

    def test_a_later_yt_dlp_that_keeps_the_player_in_another_way(self):
        """The weekly update can bring one. Then the player is read each time, and the puzzle is still solved."""
        vendor = Path(sys.executable).parents[3] / "vendor"
        if not (vendor / "yt_dlp").is_dir():
            self.skipTest("only with the Python and the yt-dlp inside Grabbit")
        later = "from yt_dlp.cache import Cache\nCache._get_cache_fn = lambda self, section, key: ''\n"
        with tempfile.TemporaryDirectory() as home:
            run = subprocess.run([sys.executable, "-IB", "-c", save.guarded(later + save.READ_ONCE + self.PUZZLE), str(vendor), "['one', 'one']",
                                  "https://www.youtube.com/watch?v=jNQXAC9IVRw"], capture_output=True, text=True, env={"HOME": home})
        self.assertEqual(run.stdout.splitlines(), ["[{'a': 'b'}] read"] * 2, run.stderr)

    def test_what_the_quick_way_says_does_not_count(self):
        """It has no login and few videos for children. The usual way answers for both, and is only made ready when it's needed."""
        for first, then, ok, reason in (("mkdir v; printf '\\0film' > v/1.mp4", None, True, None),
                                        ("mkdir v; echo half > v/1.part; echo 'Sign in to confirm your age' >&2; exit 1", "ls v; mkdir v && printf '\\0film' > v/1.mp4", True, None),
                                        ("echo 'Sign in to confirm your age' >&2; exit 1", "echo 'Video unavailable' >&2; exit 1", False, "missing")):
            made = []
            def usual():
                made.append(1)
                return ["/bin/sh", "-c", then]
            commands = [(["/bin/sh", "-c", first, *save.UNASKED], "v"), (usual, "v")]
            with self.subTest(first=first), tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "ROOT", Path(tmp)), \
                    mock.patch.object(save, "build_commands", return_value=(commands, [])), mock.patch.object(save, "with_extras", lambda cmd, sub: cmd), \
                    mock.patch.object(save, "needs_conversion", return_value=False), mock.patch.object(save, "load_config", AS_IT_CAME):
                answer = save.download(save.parse("https://www.youtube.com/watch?v=jNQXAC9IVRw"))
            self.assertEqual((answer["ok"], answer["reason"], len(made)), (ok, reason, 0 if then is None else 1))

    def test_a_silent_network_is_said_once(self):
        """Without an answer from YouTube, the usual way isn't tried as well. It is when a video stops halfway."""
        for first, ok, times in (("exec sleep 9", False, 0), ("mkdir v; echo half > v/1.part; exec sleep 9", True, 1)):
            made = []
            def usual():
                made.append(1)
                return ["/bin/sh", "-c", "mkdir v && printf '\\0film' > v/1.mp4"]
            commands = [(["/bin/sh", "-c", first, *save.UNASKED], "v"), (usual, "v")]
            with self.subTest(first=first), tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "ROOT", Path(tmp)), \
                    mock.patch.object(save, "build_commands", return_value=(commands, [])), mock.patch.object(save, "with_extras", lambda cmd, sub: cmd), \
                    mock.patch.multiple(save, YOUTUBE_START_SECONDS=0.5, START_SECONDS=0.5, IDLE_SECONDS=0.5, load_config=AS_IT_CAME, needs_conversion=lambda path: False):
                answer = save.download(save.parse("https://www.youtube.com/watch?v=jNQXAC9IVRw"))
            self.assertEqual((answer["ok"], answer["reason"], len(made)), (ok, None if ok else "timeout", times))

    def test_the_site_itself_is_tried_first(self):
        for link, name in (("https://x.com/NASA/status/1", "twitter"), ("https://www.tiktok.com/@nasa/video/7720719284049022221", "tiktok"),
                           ("https://tv.nrk.no/program/MSUS23030415", "nrk"), ("https://vimeo.com/1231885912", "vimeo")):
            for _ in range(2):  # Twice in one go, as when a post is another one's video.
                cmd, = [cmd for cmd, sub, _ in self.commands(link) if sub == "v"]
                self.assertEqual([cmd[i + 1] for i, x in enumerate(cmd) if x == "--ies"], [name + ".*,default"])
        self.assertFalse(any("--ies" in cmd for cmd, *_ in self.commands("https://example.com/a/page")))

    def test_the_song_of_a_post_is_only_fetched_when_it_is_wanted(self):
        link = "https://www.tiktok.com/@nasa/photo/7720374260904037646"
        (cmd, *_), *_ = self.commands(link)
        self.assertEqual([eval(cmd[cmd.index("--filter") + 1], {"extension": x}) for x in ("jpg", "mp4", "", "mp3", "m4a")], [True, True, True, False, False])
        self.assertFalse(any("--filter" in cmd for cmd, *_ in self.commands(link, only_sound=True)))

    @unittest.skipUnless(sys.platform == "darwin", "needs macOS")
    def test_the_login_of_a_browser(self):
        """The same as yt-dlp reads, from a made-up browser: only for the site, and never what can't be read."""
        import ctypes, hashlib, sqlite3
        key = hashlib.pbkdf2_hmac("sha1", b"a password", b"saltysalt", 1003, 16)

        def hidden(host, value, version):
            data = (hashlib.sha256(host.encode()).digest() if version >= 24 else b"") + value
            out, size = ctypes.create_string_buffer(len(data) + 32), ctypes.c_size_t()
            ctypes.CDLL(None).CCCrypt(0, 0, 1, key, ctypes.c_size_t(16), b" " * 16, data, ctypes.c_size_t(len(data)), out,
                                      ctypes.c_size_t(len(data) + 32), ctypes.byref(size))
            return b"v10" + out.raw[:size.value]

        asked, real = [], subprocess.run
        def run(cmd, **kwargs):
            if cmd[0] != "/usr/bin/security":
                return real(cmd, **kwargs)
            asked.append(cmd[1:])
            return subprocess.CompletedProcess(cmd, 0, b"a password\n", b"")

        for version in (18, 24):
            with self.subTest(version=version), tempfile.TemporaryDirectory() as home:
                store = Path(home, "Library/Application Support/Aside/Default/Cookies")
                store.parent.mkdir(parents=True)
                with contextlib.closing(sqlite3.connect(store)) as db:
                    db.execute("CREATE TABLE meta (key, value)")
                    db.execute("INSERT INTO meta VALUES ('version', ?)", (str(version),))
                    db.execute("CREATE TABLE cookies (host_key, name, value, encrypted_value, path, expires_utc, is_secure)")
                    db.executemany("INSERT INTO cookies VALUES (?, ?, ?, ?, ?, ?, ?)", [
                        (".example.com", "login", "", hidden(".example.com", "hemmelig æ".encode(), version), "/", 13400000000000000, 1),
                        ("www.example.com", "plain", "open", b"", "/a", 0, 0), (".example.com", "broken", "", hidden(".example.com", b"\xff\xfe", version), "/", 0, 0),
                        ("notexample.com", "a", "", hidden("notexample.com", b"no", version), "/", 0, 0), (".bank.com", "a", "no", b"", "/", 0, 0)])
                    db.commit()
                target = Path(home, "c.txt")
                target.touch(0o600)
                with mock.patch.object(save.Path, "home", return_value=Path(home)), mock.patch.object(subprocess, "run", run), \
                        mock.patch.object(save, "vendor_with", side_effect=AssertionError("asked yt-dlp")):
                    path = save.site_cookies(target, ["https://www.example.com/post"], "aside")
                self.assertEqual(sorted(line.split("\t") for line in Path(path).read_text().splitlines()[2:]),
                                 [[".example.com", "TRUE", "/", "TRUE", "13400000000000000", "login", "hemmelig æ"],
                                  ["www.example.com", "FALSE", "/a", "FALSE", "0", "plain", "open"]])
        self.assertEqual(asked, [["find-generic-password", "-w", "-a", "Aside", "-s", "Aside Safe Storage"]] * 2)

    def test_every_browser_like_chrome_has_a_key(self):
        self.assertEqual(sorted(save.KEY_NAMES), sorted(set(save.COOKIE_STORES) - {"firefox", "safari"}))
        self.assertEqual({name: key for name, (_, key) in save.OWN_BROWSERS.items()}, {name: save.KEY_NAMES[name] for name in save.OWN_BROWSERS})

    @unittest.skipUnless(Path("/usr/bin/sips").exists(), "needs macOS")
    def test_what_a_picture_is(self):
        """Told from how it starts, without `file`, which must agree."""
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder, "a.png")
            source.write_bytes(drawing(64, 48))
            for kind in ("jpeg", "gif", "tiff"):
                subprocess.run(["/usr/bin/sips", "-s", "format", kind, str(source), "--out", str(Path(folder, "a." + kind))], capture_output=True, check=True)
            Path(folder, "a.webp").write_bytes(b"RIFF\x20\0\0\0WEBPVP8 " + bytes(30))
            Path(folder, "a.txt").write_text("hello"), Path(folder, "empty").touch()
            for path in Path(folder).iterdir():
                self.assertEqual(save.mime_type(path), subprocess.check_output(["file", "-b", "--mime-type", str(path)], text=True).strip(), path.name)

    @unittest.skipUnless(save.tool("ffmpeg"), "needs ffmpeg")
    def test_what_an_mp4_holds(self):
        """The name it starts with doesn't say. Sony's was taken for a sound, and Canon's for nothing at all."""
        picture, sound = ["-f", "lavfi", "-i", "testsrc=s=64x64:r=5:d=1"], ["-f", "lavfi", "-i", "sine=d=1"]
        with tempfile.TemporaryDirectory() as folder:
            data = {}
            for name, made in (("film.mp4", picture + sound), ("sound.mp4", sound), ("old.mov", picture)):
                subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", *made, f"{folder}/{name}"], check=True)
                data[name] = Path(folder, name).read_bytes()
            film, only, old = data.values()
            mp4 = lambda data, brand: data[:8] + brand + data[12:]
            for kind, holds in (*(("video/mp4", mp4(film, brand)) for brand in (b"isom", b"MSNV", b"XAVC", b"CAEP", b"cmfc", b"dby1")),
                                ("audio/mp4", mp4(only, b"isom")), ("audio/mp4", mp4(film, b"M4B ")),
                                # Before mp4, a MOV had no name at the start.
                                ("video/quicktime", b"\0\0\0\x08wide" + old[int.from_bytes(old[:4], "big"):]),
                                ("image/avif", b"\0\0\0\x18ftypmiaf\0\0\0\0avifmif1"), ("image/heic", b"\0\0\0\x18ftypmif1\0\0\0\0mif1heic"),
                                ("image/heic", b"\0\0\0\x18ftyphevc\0\0\0\0msf1hevc"),
                                # A raw picture from a Canon camera has its previews as films, and no film to play.
                                ("application/octet-stream", mp4(film, b"crx ")),
                                ("application/octet-stream", b"\0\0\0\x18ftypnone" + bytes(12)), ("application/octet-stream", bytes(40))):
                with self.subTest(kind, start=holds[4:12]):
                    Path(folder, "download").write_bytes(holds)
                    self.assertEqual(save.mime_type(Path(folder, "download")), kind)

    @unittest.skipUnless(Path("/usr/bin/sips").exists(), "needs macOS")
    def test_many_pictures_become_jpeg_at_once(self):
        """Two with the same name each get a copy, and one that can't be read doesn't stop the others."""
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder, "source.png")
            source.write_bytes(drawing(64, 48))
            subprocess.run(["/usr/bin/sips", "-s", "format", "avif", str(source), "--out", str(Path(folder, "00.avif"))], capture_output=True)
            if not Path(folder, "00.avif").exists():
                self.skipTest("this Mac can't make AVIF")
            data = Path(folder, "00.avif").read_bytes()
            pictures = [Path(folder, f"{i:02}.avif") for i in range(19)] + [Path(folder, "03.webp")]
            for path in pictures:
                path.write_bytes(data)
            pictures[8].write_bytes(data[:60])
            made = save.everyday_pictures(pictures)
            self.assertEqual({p.name: q.name for p, q in made.items()},
                             {**{f"{i:02}.avif": f"{i:02}.jpg" for i in range(19) if i != 8}, "03.webp": "03.webp.jpg"})
            self.assertEqual({save.mime_type(q) for q in made.values()}, {"image/jpeg"})
            self.assertEqual(sorted(p.name for p in Path(folder).iterdir()), sorted(["source.png", *(p.name for p in [*pictures, *made.values()])]))

    def test_a_vp8_in_the_colours_of_hd_keeps_them(self):
        """What is inside a VP8 always says old television, and then the reds and greens of the MP4 were off."""
        for colours, told in (("bt709", True), ("bt470bg/unknown/unknown", False)):
            said = f"Stream #0:0: Video: vp8, yuv420p(tv, {colours}, progressive), 640x360, SAR 1:1 DAR 16:9, 25 fps"
            with self.subTest(colours), mock.patch.object(save, "probe", return_value=said), \
                    mock.patch.object(save.subprocess, "run", return_value=mock.Mock(returncode=0)) as run:
                save.compatible_copy("a.webm", "b.mp4")
                self.assertEqual("setparams=colorspace=bt709" in " ".join(run.call_args.args[0]), told)

    def test_an_old_film_without_a_picture_is_a_sound(self):
        """WMA comes in the same box as WMV, and was kept as a film that nothing opens."""
        for told, becomes in (("Stream #0:0: Audio: wmav2 (a[1][0][0] / 0x0161), 48000 Hz, stereo, fltp, 128 kb/s", ".m4a"),
                              ("Stream #0:0: Audio: wmav2, 48000 Hz, stereo\nStream #0:1: Video: wmv2 (WMV2 / 0x32564D57), yuv420p, 640x360", None)):
            with self.subTest(becomes), mock.patch.object(save, "probe", return_value=told):
                self.assertEqual(save.other_sound(Path("a.wmv")), becomes)

    @unittest.skipUnless(Path("/usr/bin/sips").exists(), "needs macOS")
    def test_every_picture_a_browser_shows_is_one(self):
        """Browsers show BMP and ICO too, and some of them JPEG XL. Grabbit said that there was nothing there."""
        xl = base64.b64decode("/woIELASCAgQAFwASxLFgkWAHL0xqnCBCV0qDp901Te/5QM=")
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder, "source.png")
            source.write_bytes(drawing(64, 64))
            for kind in ("bmp", "ico"):
                subprocess.run(["/usr/bin/sips", "-s", "format", kind, str(source), "--out", str(Path(folder, "a." + kind))], capture_output=True)
            for kind, data in (("bmp", Path(folder, "a.bmp").read_bytes()), ("ico", Path(folder, "a.ico").read_bytes()), ("jxl", xl)):
                with self.subTest(kind), tempfile.TemporaryDirectory() as root, mock.patch.object(save, "ROOT", Path(root)), \
                        mock.patch.object(save, "load_config", AS_IT_CAME):
                    answer = save.save_handed(f"data:image/{kind};base64," + base64.b64encode(data).decode() + "#grabbit-from=https%3A%2F%2Fexample.com%2F")
                    self.assertTrue(answer["ok"], answer["message"])
                    saved = Path(answer["files"][0])
                    self.assertEqual((saved.suffix, saved.read_bytes()), ("." + kind, data))
                    self.assertEqual(save.kind_of(saved), "pictures")
                    self.assertEqual(save.generic(f"https://example.com/a.{kind}")["kind"], "image")
            # Few programs open JPEG XL, so with "Common formats" it's a JPEG or a PNG, like WebP.
            (picture := Path(folder, "b.jxl")).write_bytes(xl)
            if save.picture_sizes([picture]):  # From macOS 14.
                self.assertIn(save.everyday_pictures([picture])[picture].suffix, (".jpg", ".png"))

    def test_what_is_taken_as_it_shows_says_so(self):
        """A map, a 3D view or a canvas that nobody can read is a picture of the screen, and not a file from the site."""
        link = "data:image/png;base64," + base64.b64encode(drawing(64, 64)).decode() + "#grabbit-from=https%3A%2F%2Fexample.com%2Fmap"
        for more, says in (("&grabbit-shown", True), ("", False)):
            with self.subTest(more), tempfile.TemporaryDirectory() as root, mock.patch.object(save, "ROOT", Path(root)), mock.patch.object(save, "load_config", AS_IT_CAME):
                answer = save.save_handed(link + more)
                self.assertTrue(answer["ok"], answer["message"])
                self.assertEqual(answer["message"].endswith(". It's the picture as the page shows it."), says, answer["message"])
                self.assertNotIn("It's the picture", save.save_handed(link + more)["message"])  # Already there.

    @unittest.skipUnless(save.tool("ffmpeg") and Path("/usr/bin/sips").exists(), "needs ffmpeg and macOS")
    def test_only_the_part_asked_for_is_left_of_a_picture_of_the_page(self):
        """Aside gives a picture of the whole page. What else it shows can be private."""
        def page(other):  # 200 × 100: what is asked for is red, and lies 40 from the left and 30 down.
            rows = b"".join(b"\0" + b"".join(b"\xff\0\0" if 40 <= x < 140 and 30 <= y < 90 else other for x in range(200)) for y in range(100))
            chunk = lambda name, data: struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))
            return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">2I5B", 200, 100, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))
        link = lambda other, part: ("data:image/png;base64," + base64.b64encode(page(other)).decode()
                                    + "#grabbit-from=https%3A%2F%2Fexample.com%2Fmap&grabbit-shown&grabbit-cut=" + part)
        with tempfile.TemporaryDirectory() as root, mock.patch.object(save, "ROOT", Path(root)), mock.patch.object(save, "load_config", AS_IT_CAME):
            answer = save.save_handed(link(b"\0\0\xff", "0.20000,0.15000,0.50000,0.30000"))
            self.assertTrue(answer["ok"], answer["message"])
            file = Path(answer["files"][0])
            self.assertEqual(save.picture_sizes([file])[file], [100, 60])
            seen = subprocess.run([save.tool("ffmpeg"), "-v", "error", "-i", str(file), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
            self.assertEqual(set(zip(seen[::3], seen[1::3], seen[2::3])), {(255, 0, 0)})
            self.assertTrue(save.save_handed(link(b"\0\xff\0", "0.20000,0.15000,0.50000,0.30000"))["message"].startswith("Already in"))
            for part in ("0.9,0.45,0.5,0.3", "2,2,1,1", "0,0,0.01,0.01", "0.1.1,0,1,1"):
                with self.subTest(part):
                    self.assertFalse(save.save_handed(link(b"\0\0\xff", part))["ok"])
            with mock.patch.object(save, "tool", lambda name: None):
                self.assertFalse(save.save_handed(link(b"\xff\xff\0", "0.2,0.15,0.5,0.3"))["ok"])
            self.assertEqual(len([p for p in Path(root).rglob("*") if p.is_file() and not p.name.startswith(".")]), 1)

    @unittest.skipUnless(Path("/usr/bin/xattr").exists(), "needs macOS")
    def test_what_is_written_about_a_file_can_be_read_again(self):
        with tempfile.TemporaryDirectory() as folder:
            path, link = Path(folder, "bilde æ.jpg"), "https://example.com/å?a=1&b=2"
            path.write_bytes(b"x")
            save.note(path, "-w", "blåbær")
            self.assertEqual(save.note(path, "-p"), "blåbær")
            save.publish(path, Path(folder, "b.jpg"), link)
            raw = subprocess.check_output(["/usr/bin/xattr", "-px", "com.apple.metadata:kMDItemWhereFroms", str(Path(folder, "b.jpg"))], text=True)
            self.assertEqual(save.plistlib.loads(bytes.fromhex(raw)), [link])


class ManyVideos(unittest.TestCase):
    """A streaming video only gives the page it is on, and yt-dlp takes the first video there."""

    def grab(self, place, name="1.mp4"):
        def run(cmd, tmp, deadline):
            self.assertIn(save.PLACE_FILE, cmd)
            (Path(tmp) / "v").mkdir()
            (Path(tmp) / "v" / name).write_bytes(b"\0video")
            if place:
                (Path(tmp) / save.PLACE_FILE).write_text(place + "\n")
            return 0, deadline, ""

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "ROOT", Path(tmp)), \
                mock.patch.object(save, "content_type", lambda *a: "text/html"), \
                mock.patch.object(save, "ytdlp_command", lambda: ["yt-dlp"]), \
                mock.patch.object(save, "load_config", AS_IT_CAME), mock.patch.object(save, "folder_name", lambda *_: "Refs"), \
                mock.patch.object(save, "needs_conversion", lambda p: False), mock.patch.object(save, "run_download", run):
            out = save.download(save.generic_post("https://news.example/story"))
        self.assertTrue(out["ok"])
        return out["message"], out["reason"]

    def test_says_when_the_page_had_more(self):
        self.assertEqual(self.grab("1 6"), ("Saved 1 from news.example to Refs. This is the first of 6 videos on the page.", "first"))
        self.assertEqual(self.grab("1 NA"), ("Saved 1 from news.example to Refs. This is the first video on the page.", "first"))
        # An album on Bandcamp.
        self.assertEqual(self.grab("1 6", "1.mp3"), ("Saved 1 from news.example to Refs. This is the first of 6 sounds on the page.", "first"))
        with tempfile.TemporaryDirectory() as tmp:
            for place, said in (("1 6", " This is the first of 6 on the page."), ("1 NA", " This is the first one on the page.")):
                Path(tmp, save.PLACE_FILE).write_text(place)
                self.assertEqual(save.place_on_page(tmp, ""), said)

    def test_says_nothing_about_the_only_one(self):
        for place in ("NA NA", "1 1", "", "x"):
            self.assertEqual(self.grab(place), ("Saved 1 from news.example to Refs", None))


class WhatCame(unittest.TestCase):
    """What a server gives is looked at before Grabbit says that it saved a film."""
    PAGE = "#grabbit-from=" + urllib.parse.quote("https://films.example/spots", safe="")

    def grab(self, root, files, link="https://films.example/story", config=AS_IT_CAME, said="", **more):
        """files: what yt-dlp leaves, as {name: ffmpeg arguments or bytes}. said: what it says."""
        def run(cmd, tmp, deadline):
            (Path(tmp) / "v").mkdir(exist_ok=True)
            for name, made in files.items() if "yt-dlp" in cmd else ():
                if isinstance(made, bytes):
                    (Path(tmp) / "v" / name).write_bytes(made)
                else:
                    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", *made, str(Path(tmp) / "v" / name)], check=True)
            return 0 if "yt-dlp" in cmd and not said else 22, deadline, said if "yt-dlp" in cmd else ""

        with mock.patch.object(save, "ROOT", Path(root)), mock.patch.object(save, "load_config", config), \
                mock.patch.object(save, "folder_name", lambda *_: "Refs"), mock.patch.object(save, "content_type", lambda *a: "text/html"), \
                mock.patch.object(save, "ytdlp_command", lambda: ["yt-dlp"]), mock.patch.object(save, "is_local", lambda host: False), \
                mock.patch.object(save, "run_download", run), mock.patch.multiple(save, EXTRA=save.EXTRA, **more):
            return save.download(save.generic_post(link))

    def test_a_page_is_no_film(self):
        """A film that is gone or behind a login: many servers answer 200 with a page."""
        for data in (b"<!doctype html><title>Log in</title>", b'{"error": "expired"}', b"Not here any more."):
            for name in ("00001.mp4", "00001.mp3"):
                with self.subTest(data=data, name=name), tempfile.TemporaryDirectory() as tmp:
                    answer = self.grab(tmp, {name: data})
                    self.assertEqual((answer["ok"], answer["reason"], list(Path(tmp).iterdir())), (False, "unsupported", []))
        # But macOS doesn't know the films of every camera.
        with tempfile.TemporaryDirectory() as tmp:
            self.assertTrue(self.grab(tmp, {"00001.mp4": b"\0\0\0\x20ftypXAVC\0\0\2\0" + bytes(200)})["ok"])

    def test_a_sound_of_another_kind(self):
        """Someone who points at a song knows that there is no picture. It's a kind of sound that Grabbit can't save."""
        song = b"#!AMR\n" + bytes(40)
        for link, reason in (("https://example.com/a.mp3", "filetype"), ("https://example.com/page", "sound")):
            with self.subTest(link), tempfile.TemporaryDirectory() as tmp:
                self.assertEqual(self.grab(tmp, {"00001.amr": song}, link=link)["reason"], reason)

    def test_a_file_from_the_browser_that_is_something_else(self):
        """A song that only the page has. "Found nothing" wasn't true, when it can be heard."""
        for data, reason in ((b"#!AMR\n" + bytes(40), "filetype"), (b"", "unsupported")):
            with self.subTest(reason):
                self.assertEqual(save.save_handed("data:audio/amr;base64," + base64.b64encode(data).decode())["reason"], reason)

    def test_a_drawing_that_calls_svg_something_else(self):
        """Inkscape and XML tools write <s:svg> and <ns0:svg>, and browsers draw them."""
        inside = b'<%s:svg xmlns:%s="http://www.w3.org/2000/svg" width="9" height="9"/>'
        for data, answer in ((inside % (b"s", b"s"), True), (inside % (b"ns0", b"ns0"), True), (b"<?xml version='1.0'?>\n" + inside % (b"a.b-c", b"a.b-c"), True),
                             (inside.replace(b'"', b"'").replace(b" xmlns", b"\n  xmlns") % (b"s", b"s"), True),
                             (inside % (b"s", b"t"), False), (b'<s:svg xmlns:s="http://example.com/svg"/>', False), (b"<s:svg/>", False),
                             (b'<a:b xmlns:a="http://www.w3.org/2000/svg"/>', False), (b"<html><s:svg></s:svg>", False)):
            self.assertEqual(save.is_svg(data), answer, data)

    def test_an_ogg_with_vp8(self):
        """`file` only knows the older picture, and calls this one nothing at all."""
        page = lambda data: b"OggS\0\2" + bytes(20) + b"\1" + bytes([len(data)]) + data + bytes(99)
        with tempfile.TemporaryDirectory() as tmp:
            for data, kind in ((page(b"OVP80\1\1\0" + bytes(18)), "video/ogg"), (page(b"\x80theora" + bytes(30)), "video/ogg"), (page(b"OpusHead" + bytes(11)), "audio/ogg"),
                               (page(b"\1vorbis" + bytes(23)), "audio/ogg"), (page(b"nothing known")[:60], None)):
                path = Path(tmp, "a")
                path.write_bytes(data)
                self.assertEqual(save.EXTENSIONS.get(save.mime_type(path)), save.EXTENSIONS.get(kind), data[:40])

    def test_a_sound_written_in_the_page_without_base64(self):
        """Each byte is a sign of its own then, and not a letter in UTF-8."""
        import wave
        with tempfile.TemporaryDirectory() as tmp, mock.patch.multiple(save, ROOT=Path(tmp), load_config=AS_IT_CAME):
            sound = io.BytesIO()
            with wave.open(sound, "wb") as f:
                f.setnchannels(1), f.setsampwidth(2), f.setframerate(8000), f.writeframes(bytes(range(256)) * 9)
            answer = save.save_handed("data:audio/wav," + urllib.parse.quote(sound.getvalue()))
            self.assertEqual((answer["ok"], [Path(f).read_bytes() for f in answer["files"]]), (True, [sound.getvalue()]), answer)

    @unittest.skipUnless(save.tool("ffmpeg"), "needs ffmpeg")
    def test_a_list_with_only_sound_becomes_a_sound(self):
        """yt-dlp calls what it puts together an mp4 either way."""
        tone, picture = ["-f", "lavfi", "-i", "sine=d=1", "-c:a", "aac"], ["-f", "lavfi", "-i", "testsrc=s=64x64:d=1", "-c:v", "libx264", "-pix_fmt", "yuv420p"]
        for how, ending in ((tone, ".m4a"), (tone[:4] + picture[:4] + tone[4:] + picture[4:], ".mp4")):
            with self.subTest(ending), tempfile.TemporaryDirectory() as tmp:
                saved, = self.grab(tmp, {"00001.mp4": how}, link="https://radio.example/live.m3u8" + self.PAGE)["files"]
                self.assertEqual((Path(saved).suffix, save.kind_of(saved)), (ending, "sounds" if ending == ".m4a" else "videos"))

    @unittest.skipUnless(save.tool("ffmpeg"), "needs ffmpeg")
    def test_a_film_that_starts_with_sound_alone(self):
        """Some lists have a few hundredths of sound before the first picture. QuickTime opens those in black."""
        def about(path):
            """When the first picture and the first sound come, how many pictures there are, and what is in them."""
            run = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-copyts", "-i", str(path), "-map", "0:v", "-map", "0:a", "-c", "copy", "-f", "framemd5", "-"],
                                 capture_output=True, text=True, check=True).stdout
            scale = [eval(x) for x in re.findall(r"#tb \d: (\S+)", run)]
            rows = [line.split(",") for line in run.splitlines() if line[:1] in "01"]
            first = lambda n: next(int(r[2]) * scale[n] for r in rows if int(r[0]) == n and int(r[2]) >= 0)
            return first(0), first(1), [r[5].strip() for r in rows if r[0] == "0"]

        for late, changed in ((.04, True), (.12, True), (0, False), (1.5, False)):
            with self.subTest(late=late), tempfile.TemporaryDirectory() as tmp:
                path, other = Path(tmp, "a.mp4"), Path(tmp, "b.mp4")
                subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-itsoffset", str(late), "-f", "lavfi", "-i", "testsrc=s=64x64:r=25:d=2", "-f", "lavfi", "-i", "sine=d=2:r=48000",
                                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(path)], check=True)
                shutil.copy(path, other)
                self.assertEqual(save.put_right(path), path)
                if not changed:
                    self.assertEqual(path.read_bytes(), other.read_bytes())
                    continue
                (picture, _, pictures), (before, _, all_of_them) = about(path), about(other)
                self.assertAlmostEqual(before, late, delta=.002)
                self.assertAlmostEqual(picture, 0, delta=.001)
                self.assertEqual(pictures, all_of_them)
                self.assertEqual([p.name for p in sorted(Path(tmp).iterdir())], ["a.mp4", "b.mp4"])

    def test_a_page_saved_as_a_film_before_is_no_reason_to_stop(self):
        """0.9.0 did that. The film can still be had, next to it."""
        with tempfile.TemporaryDirectory() as tmp:
            film, = map(Path, self.grab(tmp, {"00001.mp4": b"\0film"})["files"])
            film.write_bytes(b"<!doctype html><title>GIF</title>")
            again = self.grab(tmp, {"00001.mp4": b"\0film"})
            self.assertEqual((again["message"][:7], [Path(f).read_bytes() for f in again["files"]]), ("Saved 1", [b"\0film"]))
            self.assertTrue(film.exists())
            self.assertEqual(self.grab(tmp, {"00001.mp4": b"\0film"})["message"][:10], "Already in")

    def test_a_site_that_answers_only_browsers(self):
        """401 without a word about a login, for a photo anyone can see. A login set in Settings is no help there."""
        for said, reason in (("ERROR: [generic] Unable to download webpage: HTTP Error 401: Unauthorized (caused by <HTTPError 401: Unauthorized>)", "refused"),
                             ("ERROR: HTTP Error 401: Unauthorized. Sign in to see this", "login")):
            with self.subTest(reason=reason), tempfile.TemporaryDirectory() as tmp:
                answer = self.grab(tmp, {}, said=said)
                self.assertEqual((answer["ok"], answer["reason"], "wants a login" in answer["message"]), (False, reason, reason == "refused"))

    def test_nobody_is_told_to_copy_a_video_as_a_picture(self):
        """A browser can copy a picture. Someone who tries that with a video gets nothing, or something else."""
        page, youtube = "#grabbit-from=https%3A%2F%2Ffilms.example%2F", "https://www.youtube.com/watch?v=jNQXAC9IVRw"

        def ask(link, mode="url", code=403):
            with tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "ROOT", Path(tmp)), mock.patch.object(save, "load_config", AS_IT_CAME), \
                    mock.patch.object(save, "run_download", lambda cmd, tmp, deadline: (22, deadline, f"ERROR: HTTP Error {code}: " + ("Forbidden" if code == 403 else "Unauthorized"))), \
                    mock.patch.object(save, "ytdlp_command", lambda: ["yt-dlp"]), mock.patch.object(save, "gallery_command", lambda: ["gallery-dl"]), \
                    mock.patch.object(save, "youtube_ready", lambda: True), mock.patch.object(save, "is_local", lambda host: False), \
                    mock.patch.object(save, "content_type", lambda *a: "text/html"), mock.patch.object(save, "named_post", lambda *a: None), \
                    mock.patch.object(save, "ONLY_SOUND", False):
                return save.main(mode, link.encode())

        for link, mode, code in ((youtube, "url", 403), (youtube, "sound", 403), ("https://vimeo.com/76979871", "url", 403),
                                 ("https://www.tiktok.com/@nasa/video/7720719284049022221", "url", 403),
                                 ("https://files.example/film.mp4" + page, "url", 403), ("https://files.example/film.mp4" + page, "url", 401),
                                 ("https://files.example/song.mp3" + page, "url", 403), ("https://films.example/story", "sound", 403),
                                 ("https://films.example/story" + page + "&grabbit-length=12.5&grabbit-stream=https%3A%2F%2Ffiles.example%2Fa.m3u8", "url", 403),
                                 # And for the picture a video shows.
                                 ("https://files.example/film.mp4" + page + "&grabbit-at=1.00", "url", 403)):
            with self.subTest(link=link, mode=mode, code=code):
                answer = ask(link, mode, code)
                self.assertEqual((answer["reason"], "opy the picture" in answer["message"], "Try again" in answer["message"]), ("refused", False, True), answer["message"])
        for link in ("https://files.example/photo.jpg" + page, "https://www.tiktok.com/@nasa/photo/7720719284049022221",
                     "https://films.example/story"):  # The last one can be either.
            self.assertIn("Copy the picture", ask(link)["message"])

    def test_what_ytdlp_says(self):
        self.assertEqual(save.explain(["ERROR: [youtube] jfKfPfyJRdk: This live stream recording is not available."], [])[0], "missing")
        self.assertEqual(save.explain(["ERROR: [bbc] c3n0019vj08do: Unable to extract playlist data; please report this issue"], [])[0], "unsupported")
        self.assertEqual(save.explain(["ERROR: [Tumblr] 837046255090810881: No video could be found in this post"], [])[0], "unsupported")
        # What was wrong with the post itself counts, and not what the next tool then says. All of these are from real links.
        for reason, *said in (
                ("missing", "ERROR: [TikTok] 7000000000000000000: Your IP address is blocked from accessing this post",
                 "[tiktok][error] https://www.tiktok.com/@nasa/video/7000000000000000000: Requested post not available\n"
                 "[tiktok][info] No results for https://www.tiktok.com/@nasa/video/7000000000000000000"),
                ("missing", "[behance][error] HttpError: '404 Not Found' for 'https://www.behance.net/gallery/999999999/a'",
                 "ERROR: [generic] 999999999: Unable to download webpage: HTTP Error 403: Forbidden (caused by <HTTPError 403: Forbidden>)"),
                ("missing", "ERROR: [TikTok] 1: Video not available, status code 10204"),
                ("login", "ERROR: [TikTok] 1: You do not have permission to view this post. Log into an account that has access"),
                ("private", "ERROR: [youtube] a: Join this channel to get access to members-only content like this video, and other exclusive perks."),
                ("private", "ERROR: [vimeo] 1: This video is protected by a password, use the --video-password option"),
                ("nomedia", "[twitter][info] No results for https://x.com/a/status/1", "ERROR: [generic] Unable to download webpage: HTTP Error 404: Not Found")):
            with self.subTest(said[0]):
                self.assertEqual(save.explain(said, [])[0], reason)

    @unittest.skipUnless(save.tool("ffmpeg"), "needs ffmpeg")
    def test_what_quicktime_cannot_open_is_put_in_something_it_can(self):
        picture, sound = ["-f", "lavfi", "-i", "testsrc=s=320x240:r=25:d=1"], ["-f", "lavfi", "-i", "sine=d=1"]
        film = picture + sound + ["-c:v", "libx264", "-pix_fmt", "yuv420p"]
        whole = lambda path: subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(path), "-map", "0:v:0", "-c", "copy", "-f", "h264", "-"],
                                            capture_output=True, check=True).stdout
        for name, made, ending, codecs in (("1.mkv", film + ["-c:a", "aac"], ".mp4", ("h264", "aac")), ("1.mkv", film + ["-c:a", "libopus"], ".mp4", ("h264", "aac")),
                                           ("1.webm", sound + ["-c:a", "libopus"], ".m4a", ("", "aac")), ("1.mkv", sound + ["-c:a", "aac"], ".m4a", ("", "aac"))):
            with self.subTest(name=name, made=made[-1]), tempfile.TemporaryDirectory() as tmp:
                saved, = map(Path, self.grab(tmp, {name: made})["files"])
                self.assertEqual((saved.suffix, save.video_codec(saved), save.sound_in(saved)[0]), (ending, *codecs))
                if codecs[0]:  # The picture is the same, frame by frame.
                    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", *made, f"{tmp}/{name}"], check=True)
                    self.assertEqual(whole(saved), whole(f"{tmp}/{name}"))
        # An mp4 can have those inside as well: HEVC by a name only other players know, and sound Premiere has none of.
        hevc = picture + sound + ["-c:v", "libx265", "-x265-params", "log-level=none", "-tag:v", "hev1", "-c:a", "aac", "-pix_fmt"]
        for made, kept, codecs in ((film + ["-c:a", "libopus"], False, ("h264", "aac")), (film + ["-c:a", "aac"], True, ("h264", "aac")),
                                   # QuickTime plays a film with MP3 in it without a sound.
                                   (film + ["-c:a", "libmp3lame"], False, ("h264", "aac")),
                                   (hevc + ["yuv420p"], False, ("hevc", "aac")), (hevc + ["yuv420p10le"], False, ("hevc", "aac")),
                                   (hevc + ["yuv420p", "-tag:v", "hvc1"], True, ("hevc", "aac")),
                                   # Nothing else is made worse on the way: neither a picture with more in it, nor sound that is fine.
                                   (film + ["-pix_fmt", "yuv422p10le", "-c:a", "libopus"], False, ("h264", "aac")),
                                   (hevc + ["yuv422p10le"], False, ("hevc", "aac")), (hevc + ["yuv420p", "-c:a", "eac3"], False, ("hevc", "eac3"))):
            with self.subTest(made=made[10:]), tempfile.TemporaryDirectory() as tmp:
                subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", *made, f"{tmp}/1.mp4"], check=True)
                pictures = lambda path: subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(path), "-map", "0:v:0", "-f", "framemd5", "-"],
                                                       capture_output=True, check=True).stdout.splitlines()[-25:]
                folder = Path(tmp, "saved")
                folder.mkdir()
                saved, = map(Path, self.grab(str(folder), {"1.mp4": Path(tmp, "1.mp4").read_bytes()})["files"])
                self.assertEqual((save.video_codec(saved), save.sound_in(saved)[0], b"hev1" in saved.read_bytes()), (*codecs, False))
                self.assertEqual((saved.read_bytes() == Path(tmp, "1.mp4").read_bytes(), pictures(saved)), (kept, pictures(f"{tmp}/1.mp4")))
        for name in ("1.avi", "1.wmv"):  # These don't say when each picture is shown.
            with self.subTest(name), tempfile.TemporaryDirectory() as tmp:
                saved, = self.grab(tmp, {name: film})["files"]
                pictures = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", saved, "-map", "0:v:0", "-fps_mode", "passthrough", "-f", "framecrc", "-"],
                                          capture_output=True, text=True, check=True).stdout
                times = [int(line.split(",")[2]) for line in pictures.splitlines() if not line.startswith("#")]
                self.assertEqual((len(times), {b - a for a, b in zip(times, times[1:])}), (25, {times[1] - times[0]}))
        with tempfile.TemporaryDirectory() as tmp:  # "Best available" is whatever came.
            self.assertEqual(Path(self.grab(tmp, {"1.mkv": film}, config=lambda: {**AS_IT_CAME(), "quality": "best"})["files"][0]).suffix, ".mkv")

    def test_two_videos_that_are_as_long(self):
        """The page and the length are the same for both. Which list of pieces they came from isn't."""
        def grab(root, *lists):
            link = "https://films.example/spots" + self.PAGE + "&grabbit-length=15.00" + "".join(
                "&grabbit-stream=" + urllib.parse.quote("https://cdn.example/" + x, safe="") for x in lists)
            answer = self.grab(root, {"1.mp4": b"\0film"}, link, video_codec=lambda path: "h264", read_playlists=lambda links, referer: {
                x: "#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1\nlow.m3u8" if "all" in x else "#EXTM3U\n#EXTINF:15,\n1.ts\n#EXT-X-ENDLIST" for x in links})
            return answer["message"][:10], answer["files"]

        with tempfile.TemporaryDirectory() as root:
            red, blue = grab(root, "red/all.m3u8?key=1"), grab(root, "blue/all.m3u8?key=2", "red/all.m3u8?key=2")
            self.assertEqual((red[0], blue[0]), ("Saved 1 fr", "Saved 1 fr"))
            self.assertNotEqual(red[1], blue[1])
            for lists, first in ((["red/all.m3u8?key=3"], red), (["blue/all.m3u8", "red/all.m3u8"], blue), (["exp=9~hmac=ab/red/all.m3u8"], red)):
                self.assertEqual(grab(root, *lists), ("Already in", first[1]))
            # One from before Grabbit wrote that down could be either.
            save.note(red[1][0], "-d", name=save.STREAM)
            self.assertEqual(grab(root, "green/all.m3u8"), ("Already in", red[1]))


class ToolUpdate(unittest.TestCase):
    """update() with a stand-in for pip."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.support = Path(temp.name)
        (self.support / "vendor").mkdir()
        (self.support / "vendor/old").touch()
        (self.support / "last-update").write_text("1")
        self.installed = []
        self.run = subprocess.run
        patch = mock.patch.multiple(save, SUPPORT=self.support, BUNDLED=False, ytdlp_command=lambda: ["y"],
                                    gallery_command=lambda: ["g"], downloader_versions=lambda: ["1", "1"])
        patch.start()
        self.addCleanup(patch.stop)

    def pip(self, cmd, code=0, works=True, env=None, **kwargs):
        if "pip" not in cmd:  # Whether the new tools start.
            return self.run(cmd, **kwargs)
        self.assertGreater(kwargs["timeout"], 0)
        self.assertIn("--no-cache-dir", cmd)  # It would stay in the home folder when Grabbit goes.
        target = Path(cmd[cmd.index("--target") + 1])
        self.installed.append(cmd[cmd.index("--target") + 2:])
        for package in ("yt_dlp", "gallery_dl", "yt_dlp-2027.1.2.dist-info"):
            (target / package).mkdir(parents=True, exist_ok=True)
            (target / package / "__init__.py").write_text(
                "def main(): print('2027.1.2')" if works or package != "gallery_dl" else "import something_new")
        (target / "yt_dlp-2027.1.2.dist-info/METADATA").write_text(
            "Requires-Dist: yt-dlp-ejs==0.9.1; extra == 'default'\n")
        return subprocess.CompletedProcess(cmd, code, "", "")

    def test_installs_the_solver_that_yt_dlp_names(self):
        with mock.patch.object(subprocess, "run", self.pip):
            self.assertTrue(save.update()["ok"])
        self.assertNotIn("yt-dlp-ejs", self.installed[0])
        self.assertEqual(self.installed[1], ["yt-dlp-ejs==0.9.1"])
        self.assertFalse((self.support / "vendor/old").exists())

    def test_what_the_app_has_as_new_takes_no_space(self):
        app = self.support / "app"
        app.mkdir()
        shutil.copy(ROOT / "guard.py", app)
        def pip(cmd, **kw):
            done = self.pip(cmd, **kw)
            if "pip" in cmd:
                for package in ("yt_dlp", "gallery_dl"):
                    (Path(cmd[cmd.index("--target") + 1]) / package / "version.py").write_text("__version__ = '2027.1.2'")
            return done
        for versions, left in (({"yt_dlp": "2027.1.2", "gallery_dl": "2027.1.2"}, set()), ({"yt_dlp": "2027.1.3", "gallery_dl": "2026.1"}, {"gallery_dl"}),
                               ({"yt_dlp": "2026.12.12", "gallery_dl": "2026.1"}, {"yt_dlp", "gallery_dl"})):
            for package, version in versions.items():
                (app / "vendor" / package).mkdir(parents=True, exist_ok=True)
                (app / "vendor" / package / "version.py").write_text(f"__version__ = '{version}'")
            with self.subTest(versions), mock.patch.object(save, "HERE", app), mock.patch.object(subprocess, "run", pip):
                self.assertTrue(save.update()["ok"])
                self.assertEqual({x.name for x in (self.support / "vendor").iterdir()} & {"yt_dlp", "gallery_dl"}, left)

    def test_an_updated_gallery_dl_finds_the_yt_dlp_of_the_app(self):
        """It leaves the videos of Reddit, X and Pinterest to yt-dlp, and update() keeps no copy of one the app has."""
        app = self.support / "app"
        for folder, package, code in ((app / "vendor", "yt_dlp", "who = 'the app'"), (app / "vendor", "gallery_dl", "who = 'the app'"),
                                      (self.support / "vendor", "gallery_dl", "who = 'updated'\ndef main():\n    import yt_dlp\n    print(who, yt_dlp.who)")):
            (folder / package).mkdir(parents=True)
            (folder / package / "__init__.py").write_text(code)
        shutil.copy(ROOT / "guard.py", app)
        with mock.patch.object(save, "HERE", app):
            run = subprocess.run([*save.package_in(self.support / "vendor", "gallery_dl"), "a"], capture_output=True, text=True)
        self.assertEqual(run.stdout.strip(), "updated the app", run.stderr[-300:])

    def test_settings_of_ones_own_for_pip_do_not_stop_it(self):
        """require-virtualenv = true is common, and would stop every update without a word."""
        def pip(cmd, env=None, **kw):
            return self.pip(cmd, code=0 if "pip" not in cmd or env and env["PIP_CONFIG_FILE"] == "/dev/null" else 3, **kw)
        with mock.patch.object(subprocess, "run", pip):
            self.assertTrue(save.update()["ok"])
        self.assertFalse((self.support / "vendor/old").exists())

    def test_failed_install_keeps_the_working_copy(self):
        with mock.patch.object(subprocess, "run", lambda cmd, **kw: self.pip(cmd, code=1, **kw)):
            self.assertFalse(save.update()["ok"])
        self.assertTrue((self.support / "vendor/old").exists())
        self.assertFalse((self.support / "vendor.new").exists())

    def test_new_tools_that_do_not_start_are_left_out(self):
        with mock.patch.object(subprocess, "run", lambda cmd, **kw: self.pip(cmd, works=False, **kw)):
            answer = save.update()
        self.assertEqual((answer["ok"], answer["message"]), (False, "Update failed. Try again later."))
        self.assertTrue((self.support / "vendor/old").exists())
        self.assertFalse((self.support / "vendor.new").exists())

    def test_waiting_for_a_download_gives_up_and_tries_later(self):
        with mock.patch.object(subprocess, "run", self.pip), mock.patch.object(save, "UPDATE_SECONDS", 1), \
                save.tool_lock(save.fcntl.LOCK_SH):
            answer = save.update()
        self.assertEqual(answer["message"], "Still downloading. The tools will update later.")
        self.assertTrue(answer["ok"])
        self.assertTrue((self.support / "vendor/old").exists())
        self.assertFalse((self.support / "vendor.new").exists())
        self.assertFalse((self.support / "last-update").exists())


def png(width, height, rows):
    chunk = lambda kind, data: len(data).to_bytes(4, "big") + kind + data + zlib.crc32(kind + data).to_bytes(4, "big")
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", width.to_bytes(4, "big") + height.to_bytes(4, "big") + b"\x08\0\0\0\0")
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def drawing(width, height, seed=1, part=(0, 0, 1, 1), turned=False, faint=False):
    """A PNG of a made-up scene, or of a part of it: left, top, right and bottom from 0 to 1."""
    def shade(x, y):
        spots = (((x - .5 - .3 * math.sin(seed * k * 7)) ** 2 + (y - .5 - .3 * math.cos(seed * k * 5)) ** 2) ** .5 for k in range(1, 5))
        light = int(127 + 120 * math.sin(seed + 3 * x) * math.cos(2 * seed * y)) // 2 + (90 if min(spots) < .16 else 0)
        return 215 + light // 9 if faint else light

    left, top, right, bottom = part
    rows = b""
    for y in range(0, height, 8):
        line = b""
        for x in range(0, width, 8):
            across, down = left + (x + 4) / width * (right - left), top + (y + 4) / height * (bottom - top)
            line += bytes([shade(down, 1 - across) if turned else shade(across, down)]) * min(8, width - x)
        rows += (b"\0" + line) * min(8, height - y)
    return png(width, height, rows)


class SaidAboutFiles(unittest.TestCase):
    """What the page says about a picture or a film goes in the file, and nothing else in it changes."""
    SAID = {"creator": ["Kari Nordmann"], "credit": "Kari Nordmann / NTB", "caption": "Æøå & <b> \"test\"", "page": "https://example.com/a?b=1&c=2"}

    def about(self, caption="", **more):
        found = save.described_by({"caption": caption, **more})
        return found.get("creator", []), found.get("credit", ""), found.get("caption", "")

    def test_who_took_it(self):
        """Lines as they were on news sites in December 2026."""
        for line, people, credit, caption in (
                ("Hilary Swank i New York i 2025. Foto: Chris Pizzello / AP / NTB", ["Chris Pizzello"], "Chris Pizzello / AP / NTB", "Hilary Swank i New York i 2025."),
                ("En vælger i Beograd. (Foto: © Andrej Isakovic, AFP/Ritzau Scanpix)", ["Andrej Isakovic"], "Andrej Isakovic, AFP/Ritzau Scanpix", "En vælger i Beograd."),
                ("A training site in Sudan [File: Bernat Armangue/AP]", ["Bernat Armangue"], "Bernat Armangue/AP", "A training site in Sudan"),
                ("At sea [Scott Sanfilippo/ScottsCruises.com via Reuters]", ["Scott Sanfilippo"], "Scott Sanfilippo/ScottsCruises.com via Reuters", "At sea"),
                ("Joe Biden speaks. (AP Photo/Evan Vucci)", ["Evan Vucci"], "AP Photo/Evan Vucci", "Joe Biden speaks."),
                ("A firefighter runs. REUTERS/Mike Blake", ["Mike Blake"], "REUTERS/Mike Blake", "A firefighter runs."),
                ("Smoke rises. Photo by Kevin Dietsch/Getty Images", ["Kevin Dietsch"], "Kevin Dietsch/Getty Images", "Smoke rises."),
                ("Slottet (Foto: Lise Åserud og Terje Pedersen / NTB)", ["Lise Åserud", "Terje Pedersen"], "Lise Åserud og Terje Pedersen / NTB", "Slottet"),
                ("Konge: Harald (89). Foto: Håkon Mosvold Larsen / NTB", ["Håkon Mosvold Larsen"], "Håkon Mosvold Larsen / NTB", "Konge: Harald (89)."),
                ("Barn. Foto: Khin Maung Win / AP Photo / NTB", ["Khin Maung Win"], "Khin Maung Win / AP Photo / NTB", "Barn."),
                ("Skrift. Illustrasjon: Marit Gustavsen / Foto: Tom Olsen / NRK", [], "Marit Gustavsen / Foto: Tom Olsen / NRK", "Skrift."),
                ("Yrker. Foto: Ill.foto: / NRK", [], "NRK", "Yrker."),
                ("Foto: Foto: Privat", [], "Privat", ""), ("Image source, Getty Images", [], "Getty Images", ""),
                ("Ferga. Foto: Ibestad kommune", [], "Ibestad kommune", "Ferga.")):
            self.assertEqual(self.about(line), (people, credit, caption), line)

    def test_nothing_is_guessed(self):
        """Who is in it isn't who took it, and a word like video or image says a lot of things."""
        for line in ("Bilde av Fride Sørensen (foto)", "Foto av Ola Nordmann på fjellet", "In this image, Donald Trump speaks to the press",
                     "VIDEO: Politiet rykket ut med flere patruljer.", "Final Images of Mars Show Cratered Landscape", "Bergen (arkivfoto)",
                     "Jens Stoltenberg (t.v.) og Jonas Gahr Støre (t.h.)", "Han tok et foto: en laks", "Prisveksten i år. Kilde: SSB"):
            self.assertEqual(self.about(line), ([], "", line))
        # Those who sell, lend or own it didn't take it. It still says who they are.
        for line in ("Polar Bears International", "CNN/imran kadir photography/Moment RF/Getty Images", "Bauchi State Government House/Handout/Reuters", "Ice Station",
                     "Courtesy Lauren Thomas", "Arapahoe County Sheriff's Office", "Taiwan Rail Transit Hub", "CNN / Warner Bros. Discovery", "Statens Vegvesen", "Røde Kors",
                     "Norsk Folkemuseum", "Mary Evans/Ronald Grant Archive"):
            self.assertEqual(self.about(credit=line), ([], line, ""), line)
        self.assertEqual(self.about(credit="Courtesy of Lauren Thomas"), ([], "Lauren Thomas", ""))
        for line in ("Kevin Dietsch/Getty Images/File", "AP Photo/Kevin Dietsch, File", "Cavan Images/Kevin Dietsch/Getty Images"):
            self.assertEqual(self.about(credit=line), (["Kevin Dietsch"], line, ""), line)
        # When isn't who.
        self.assertEqual(self.about("At the stadium in Yaoundé. Photo: 26 December 2026."), ([], "", "At the stadium in Yaoundé. Photo: 26 December 2026."))
        self.assertEqual(self.about(credit="December 26, 2026", caption="A boat."), ([], "", "A boat."))
        # Two pictures in one: nobody knows whose the file is.
        self.assertEqual(self.about("Foto: Ole Nilsen / AP. Foto: Bo Olsen / AFP")[0], [])
        self.assertEqual(self.about(credit="NTB", caption="Politiet. Foto: TT")[:2], ([], "TT"))  # The line people read.
        self.assertEqual(self.about(author="(Foto: NTNU)", caption="Isroser."), ([], "NTNU", "Isroser."))
        self.assertEqual(self.about(author="Lars Mæhlum", credit="Nusfjord"), (["Lars Mæhlum"], "Lars Mæhlum", ""))
        self.assertEqual(self.about(credit="Getty Images", caption="Getty Images Villagers walk."), ([], "Getty Images", "Villagers walk."))

    def test_the_link_brings_it(self):
        link = ("https://example.com/a.jpg#grabbit-from=https%3A%2F%2Fexample.com%2Fp&grabbit-picture&grabbit-caption=Et%20sted%2E%20%26%20mer"
                "&grabbit-credit=Foto%3A%20Kari%20Nordmann%20%2F%20NTB&grabbit-other=x")
        post = save.generic(link)
        self.assertEqual(post["about"], {"caption": "Et sted. & mer", "credit": "Foto: Kari Nordmann / NTB"})
        self.assertEqual(post["key"], save.generic(link.split("&grabbit-caption")[0])["key"])  # So it's still known the next time.
        self.assertEqual(save.said_as_sent(link), "&grabbit-caption=Et%20sted%2E%20%26%20mer&grabbit-credit=Foto%3A%20Kari%20Nordmann%20%2F%20NTB")
        self.assertEqual(save.said_in("&grabbit-caption=" + "a%20" * 3000)["caption"][-1], "…")

    def test_the_page_without_what_is_personal(self):
        for page, named in (("https://ola:hei@example.com/a?id=4&utm_source=x&fbclid=1&access_token=2#top", "https://example.com/a?id=4"),
                            ("https://example.com/a?sig=1&token=2", "https://example.com/a"), ("file:///Users/ola/a.html", ""), (None, ""),
                            ("https://example.com/a;jsessionid=1F?PHPSESSID=1&id=4&x-api-key=2&rlkey=3&X-Amz-Security-Token=4", "https://example.com/a?id=4"),
                            ("https://example.com/a?id=4;user[passwd]=1&next=%2Fb%3Faccess-token%3D2", "https://example.com/a?id=4"),
                            ("https://example.com/a;b?v=dQw4w9WgXcQ&passage=1&zipcode=2&viewkey=3",) * 2,
                            ("https://example.com/a?sid=1;q=b;c&d=&&e;ref=2", "https://example.com/a?q=b;c&d=&&e")):
            self.assertEqual(save.page_to_name(page), named)

    def written(self, name, data):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, name)
            path.write_bytes(data)
            save.write_in({path: self.SAID})
            once = path.read_bytes()
            save.write_in({path: self.SAID})
            self.assertEqual(path.read_bytes(), once, "twice changes nothing")
            self.assertEqual([p.name for p in Path(folder).iterdir()], [name])
            return once

    def test_png(self):
        before = drawing(64, 48)
        after = self.written("a.png", before)
        at = after.index(b"iTXt") - 4
        size = int.from_bytes(after[at:at + 4], "big") + 12
        self.assertEqual(after[:at] + after[at + size:], before)
        self.assertEqual(zlib.crc32(after[at + 4:at + size - 4]).to_bytes(4, "big"), after[at + size - 4:at + size])
        packet = after[at:at + size].decode(errors="ignore")
        for text in ("<rdf:li>Kari Nordmann</rdf:li>", "<photoshop:Credit>Kari Nordmann / NTB</photoshop:Credit>", "Æøå &amp; &lt;b&gt;", "?b=1&amp;c=2</dc:source>"):
            self.assertIn(text, packet)

    def jpeg(self, *segments):
        """The parts of a JPEG that matter here."""
        part = lambda kind, body: b"\xff" + bytes([kind]) + (len(body) + 2).to_bytes(2, "big") + body
        return b"\xff\xd8" + part(0xE0, b"JFIF\0\1\1\0\0\1\0\1\0\0") + b"".join(part(*s) for s in segments) + part(0xDA, b"\1\1\0\0\x3f\0") + b"pixels\xff\xd9"

    def test_jpeg_keeps_what_it_says(self):
        after = self.written("a.jpg", self.jpeg())
        self.assertEqual(after[:20], self.jpeg()[:20])
        self.assertTrue(after.endswith(self.jpeg()[20:]))
        self.assertIn(b"Kari Nordmann / NTB", after)
        own = (save.XMP_START + '<rdf:Description rdf:about="x"><dc:creator><rdf:Seq><rdf:li>Ola</rdf:li></rdf:Seq></dc:creator></rdf:Description>' + save.XMP_END).encode()
        after = self.written("b.jpg", self.jpeg((0xE1, save.XAP + own)))
        self.assertEqual((after.count(b"Kari Nordmann</rdf:li>"), after.count(b"Ola"), after.count(save.XAP)), (0, 1, 1))
        self.assertIn(b"photoshop:Credit>Kari Nordmann / NTB", after)
        # What news agencies write.
        field = lambda number, text: b"\x1c\2" + bytes([number]) + len(text.encode()).to_bytes(2, "big") + text.encode()
        block = field(80, "Åse Hansen") + field(110, "NTB")
        after = self.written("c.jpg", self.jpeg((0xED, b"Photoshop 3.0\0" + b"8BIM\4\4\0\0" + len(block).to_bytes(4, "big") + block)))
        self.assertIn("<rdf:li>Åse Hansen</rdf:li>".encode(), after)
        self.assertIn(b"<photoshop:Credit>NTB</photoshop:Credit>", after)

    def test_a_broken_file_is_kept_as_it_came(self):
        for name, data in (("a.jpg", b"\xff\xd8\xff\xe1\xff"), ("b.png", drawing(64, 48)[:40]), ("c.webp", b"RIFF\4\0\0\0WEBP"), ("d.mp4", b"\0\0\0\x18ftypmp42" + bytes(40)),
                           ("e.jpg", self.jpeg((0xE1, save.XAP + b"\xff\xfe not XMP")))):
            self.assertEqual(self.written(name, data), data, name)

    def test_the_picture_and_the_sound_of_a_film_stay(self):
        box = lambda kind, body: (len(body) + 8).to_bytes(4, "big") + kind + body
        film = box(b"ftyp", b"mp42\0\0\0\0mp42") + box(b"free", b"") + box(b"mdat", b"pictures and sound" * 9)
        with mock.patch.dict(sys.modules, {"mutagen": None, "mutagen.mp4": None}):  # Without it, only what goes last.
            after = self.written("a.mp4", film)
        self.assertEqual(after[:len(film)], film)
        self.assertEqual(after[len(film) + 4:len(film) + 24], b"uuid" + save.XMP_BOX)
        self.assertEqual(int.from_bytes(after[len(film):len(film) + 4], "big"), len(after) - len(film))
        self.assertIn(b"Kari Nordmann", after[len(film):])

    @unittest.skipUnless(save.tool("ffmpeg") and Path("/usr/bin/sips").exists(), "needs ffmpeg")
    def test_a_real_film(self):
        """The pictures and the sound are the same, bit for bit, wherever the film keeps its list of them."""
        with tempfile.TemporaryDirectory() as folder:
            for flags in ([], ["-movflags", "+faststart"]):
                path = Path(folder, "a.mp4")
                subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=320x240:r=25:d=2", "-f", "lavfi", "-i", "sine=d=2",
                                "-c:v", "libx264", "-c:a", "aac", *flags, str(path)], check=True)
                streams = lambda: subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(path), "-c", "copy", "-f", "md5", "-"],
                                                 capture_output=True, text=True, check=True).stdout
                before = streams()
                save.write_in({path: self.SAID})
                self.assertEqual(streams(), before)
                self.assertIn(b"Kari Nordmann", path.read_bytes())

    @unittest.skipUnless(Path("/usr/bin/sips").exists(), "needs macOS")
    def test_what_becomes_jpeg_and_png(self):
        """WebP can't be made here, so AVIF stands in for it, where this Mac can make that."""
        with tempfile.TemporaryDirectory() as folder:
            source, picture = Path(folder, "a.png"), Path(folder, "b.avif")
            source.write_bytes(drawing(320, 240))
            subprocess.run(["/usr/bin/sips", "-s", "format", "avif", str(source), "--out", str(picture)], capture_output=True)
            if not picture.exists():
                self.skipTest("this Mac can't make AVIF")
            made = save.everyday_pictures([source, picture])
            self.assertEqual({p.name: q.name for p, q in made.items()}, {"b.avif": "b.jpg"})
            self.assertEqual(save.mime_type(made[picture]), "image/jpeg")
            self.assertEqual(save.picture_sizes([made[picture]])[made[picture]], [320, 240])

    def test_a_picture_that_moves_or_can_not_be_read_stays(self):
        with tempfile.TemporaryDirectory() as folder:
            moving, broken = Path(folder, "a.webp"), Path(folder, "b.webp")
            moving.write_bytes(b"RIFF\x20\0\0\0WEBPVP8X\x0a\0\0\0\2" + bytes(9) + b"ANIM\6\0\0\0" + bytes(6))
            broken.write_bytes(b"RIFF\x20\0\0\0WEBPVP8 " + bytes(30))
            self.assertEqual(save.everyday_pictures([moving, broken]), {})
            self.assertEqual(sorted(p.name for p in Path(folder).iterdir()), ["a.webp", "b.webp"])

    @unittest.skipUnless(Path("/usr/bin/sips").exists(), "needs macOS")
    def test_a_small_file_with_a_huge_picture_stays(self):
        """One colour, 16000 × 16000 of it. macOS doesn't open it when the file is even smaller."""
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "a.webp")
            path.write_bytes(b"RIFF\x1a\x4e\0\0WEBPVP8L\x0e\x4e\0\0" + bytes.fromhex("2f7ffe9f0fa84791ebd1ff02") + bytes(19970))
            if not save.picture_sizes([path]):
                self.skipTest("this Mac can't open it")
            self.assertEqual(save.everyday_pictures([path]), {})

    def test_a_picture_without_loss_and_with_a_colour_profile(self):
        """The profile comes before what says how it was made. Lossless WebP becomes PNG, also with one."""
        part = lambda name, body: name + len(body).to_bytes(4, "little") + body + b"\0" * (len(body) % 2)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "a.webp")
            for kind, answer in ((b"VP8L", True), (b"VP8 ", False)):
                for before in (b"", part(b"VP8X", bytes(10)), part(b"VP8X", bytes(10)) + part(b"ICCP", b"VP8L" * 786 + b"x")):
                    path.write_bytes(b"RIFF\0\0\0\0WEBP" + before + part(kind, bytes(40)))
                    self.assertEqual(save.lossless(path), answer, (kind, len(before)))
            for cut in (0, 12, 14, 30, 48):  # Not whole.
                path.write_bytes((b"RIFF\0\0\0\0WEBP" + part(b"VP8X", bytes(10)) + part(b"ICCP", bytes(99)) + part(b"VP8L", bytes(9)))[:cut])
                self.assertFalse(save.lossless(path))

    def test_a_picture_that_moves_and_has_a_colour_profile(self):
        """The profile comes before what says that it moves, and the usual one for sRGB is 3 kB."""
        profile = bytes(3144)
        with tempfile.TemporaryDirectory() as folder:
            for moving in (True, False):
                webp, png = Path(folder, "a.webp"), Path(folder, "a.png")
                webp.write_bytes(b"RIFF\0\0\0\0WEBPVP8X\x0a\0\0\0" + bytes([0x20 | moving << 1]) + bytes(9)
                                 + b"ICCP" + len(profile).to_bytes(4, "little") + profile + (b"ANIM\6\0\0\0" + bytes(6)) * moving)
                png.write_bytes(drawing(8, 8)[:33] + b"\0\0\x0c\x48iCCP" + profile + bytes(4) + (b"\0\0\0\x08acTL" + bytes(12)) * moving + drawing(8, 8)[33:])
                self.assertEqual([save.moves(webp), save.moves(png)], [moving, moving])
            whole = webp.read_bytes()
            for cut in range(24):  # One that stopped on its way doesn't stop the others.
                webp.write_bytes(whole[:cut])
                self.assertEqual(save.everyday_pictures([webp]), {})

    def test_what_a_post_says(self):
        for meta, found in (
                ({"title": "Video by natgeo", "description": "A whale.", "upload_date": "20261220"}, {"caption": "A whale.", "date": "2026-12-20"}),
                ({"content": "Earth & <b>moon</b>", "date": "2026-12-21 10:00:00"}, {"caption": "Earth & moon", "date": "2026-12-21"}),
                ({"title": "1.3M views · 16K reactions | Tune in", "description": "Tune in today"}, {"caption": "Tune in today"}),
                ({"title": "Me at the zoo", "description": "Elephants", "license": "CC BY"}, {"title": "Me at the zoo", "caption": "Elephants", "rights": "CC BY"}),
                ({"title": "NASA - A crisp photo…", "description": "A crisp photo of Earth", "uploader": "NASA"}, {"caption": "A crisp photo of Earth"}),
                ({"text": "Late to the lake", "description": "A dog in the water", "date": "2026-12-23 18:00:22"}, {"caption": "Late to the lake", "date": "2026-12-23"}),
                ({"text": "", "description": "A dog in the water"}, {"caption": "A dog in the water"}),
                ({"title": "a " * 90}, {"caption": ("a " * 90).strip()}), ({"title": 4, "description": None}, {})):
            self.assertEqual(save.from_downloader(meta), found)

    def test_a_post_is_credited_to_its_account(self):
        post = {"site": {"name": "X (Twitter)", "key": "X"}, "source": "https://x.com/NASA/status/1"}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "a.jpg")
            Path(tmp, "a.jpg.json").write_text(json.dumps({"content": "Earth"}))
            known = save.known_about(post, tmp, "g", [path], "NASA")[path]
        self.assertEqual(known, {"caption": "Earth", "credit": "@NASA / X", "page": "https://x.com/NASA/status/1"})

    def test_the_song_of_a_pin_is_no_video_and_gives_no_name(self):
        """gallery-dl calls everything after the song by the name of the song."""
        post = save.parse("https://www.pinterest.com/pin/5/")
        song = {"title": "Summer nights", "audio_url": "https://a.example/a.mp3"}
        for first, given, expected in (({"title": "Nine cakes"}, {}, "Nine cakes"), (None, {"grid_title": "Cakes"}, "Cakes"), (None, {}, None)):
            with self.subTest(expected), tempfile.TemporaryDirectory() as tmp:
                told = ([("1.mp4", first)] if first else []) + [("2.mp3", song), ("3.mp4", {**song, **given}), ("4.mp4", {**song, **given})]
                for name, meta in told:
                    Path(tmp, name + ".json").write_text(json.dumps(meta))
                known = save.known_about(post, tmp, "g", [Path(tmp, name) for name, _ in told], None)
                self.assertEqual([known[Path(tmp, name)].get("title") for name, _ in told], ([expected] if first else []) + ["Summer nights"] + [expected] * 2)

    def test_how_many_sounds(self):
        for total, songs, said in ((8, 0, "the sound of 8 videos"), (9, 1, "the sound of 8 videos and the song"), (2, 1, "the sound of the video and the song"),
                                   (5, 2, "the sound of 3 videos and 2 songs"), (3, 3, "3 sounds")):
            self.assertEqual(save.sounds_of(total, songs), said)

    def test_a_video_from_another_site_is_credited_there(self):
        for link, credit, told in (("https://www.youtube.com/watch?v=jNQXAC9IVRw", "@jawed / YouTube", "@jawed / YouTube"),
                                   ("https://bsky.app/profile/a.com/post/3n5e5ipzppv2v", "@jawed / Bluesky", None)):
            script = f"echo '{json.dumps({'uploader_id': '@jawed', 'webpage_url': link})}' > {save.ACCOUNT_FILE}; mkdir v; printf '\\0film' > v/1.mp4"
            seen = []
            with self.subTest(link), tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "ROOT", Path(tmp)), \
                    mock.patch.object(save, "build_commands", return_value=([(["/bin/sh", "-c", script], "v")], [])), \
                    mock.patch.object(save, "write_in", lambda files: seen.extend(files.values())), \
                    mock.patch.multiple(save, with_extras=lambda cmd, sub: cmd, load_config=lambda: {}, needs_conversion=lambda path: False):
                answer = save.download(save.parse("https://bsky.app/profile/a.com/post/3n5e5ipzppv2v"))
            self.assertEqual((seen and seen[0]["credit"], answer["credit"], answer["account"]), (credit, told, "@jawed"))

    def test_the_picture_of_a_link_on_bluesky_has_the_words_of_the_post(self):
        post = {"site": {"name": "Bluesky", "key": "Bluesky"}, "source": "https://bsky.app/profile/a.com/post/1"}
        record = {"text": "Late to the lake", "createdAt": "2026-12-23T18:00:22Z"}
        for page, words in ((json.dumps({"thread": {"post": {"record": record}}}), {"caption": "Late to the lake", "date": "2026-12-23"}),
                            ('{"thread": {"post": []}}', {}), ("<html>", {}), (None, {})):
            with self.subTest(page=page), tempfile.TemporaryDirectory() as tmp:
                if page:
                    Path(tmp, "p-page.html").write_text(page)
                path = Path(tmp, "p", "001.jpg")
                self.assertEqual(save.known_about(post, tmp, "p", [path], "a.com")[path],
                                 {**words, "credit": "@a.com / Bluesky", "page": post["source"]})

    def test_a_grab_with_everything_on(self):
        data = drawing(320, 240)
        link = "https://example.com/a.png#grabbit-from=https%3A%2F%2Fexample.com%2Fp&grabbit-caption=Sted%2E%20Foto%3A%20Kari%20Nordmann%20%2F%20NTB"

        def run(cmd, tmp, deadline):
            for at, word in enumerate(cmd):
                if word == "-o":
                    Path(cmd[at + 1]).write_bytes(data)
            return 0, deadline, ""

        for config, inside in (({}, True), ({"details": False}, False)):
            with tempfile.TemporaryDirectory() as root, mock.patch.object(save, "ROOT", Path(root)), mock.patch.object(save, "load_config", lambda: config), \
                    mock.patch.object(save, "run_download", run), mock.patch.object(save, "is_local", lambda host: False):
                out = save.save_post(link)
                saved = Path(out["files"][0]).read_bytes()
            self.assertEqual((b"Kari Nordmann" in saved, saved == data), (inside, not inside))
            self.assertEqual(out["credit"], "Kari Nordmann / NTB")  # The history says so either way.


class OnlySound(unittest.TestCase):
    """Save Sound: the sound of a video, and never the picture."""
    POST = b"https://www.youtube.com/watch?v=jNQXAC9IVRw"

    def commands(self, link, **more):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "ytdlp_command", lambda: ["yt-dlp"]), \
                mock.patch.object(save, "gallery_command", lambda: ["gallery-dl"]), mock.patch.object(save, "cookie_args", lambda *a: []):
            return [cmd() if callable(cmd) else cmd for cmd, sub in save.build_commands({**save.parse(link), **more}, tmp, {})[0] if sub == "v"]

    def test_only_the_sound_is_asked_for(self):
        last = lambda cmd: cmd[len(cmd) - cmd[::-1].index("-f")] if "-f" in cmd else None
        youtube, tiktok = self.POST.decode(), "https://www.tiktok.com/@nasa/video/7720719284049022221"
        for sound in self.commands(youtube, only_sound=True):
            self.assertEqual((last(sound), "-S" in sound), (save.SOUND_FORMATS, False))
        # The song a TikTok video uses is a sound of its own there, without what is said in the video.
        self.assertEqual(last(self.commands(tiktok, only_sound=True)[0]), "b/ba")
        for link in (youtube, tiktok):  # The usual shortcut is as it was.
            for video in self.commands(link):
                self.assertEqual((last(video), "-S" in video), (None, True))

    def grab(self, root, files, link=POST, mode="sound", config=AS_IT_CAME, meta=None):
        """files: what the downloader leaves, as {name: ffmpeg arguments or bytes}. meta: what it knows about the post.
        Returns the answer and what was asked for."""
        asked = []

        def run(cmd, tmp, deadline):
            asked.append(cmd[-1])
            if meta:
                Path(tmp, save.ACCOUNT_FILE).write_text(json.dumps(meta))
            folder = Path(tmp, "v" if "yt-dlp" in cmd else "g" if "gallery-dl" in cmd else "f")
            folder.mkdir(exist_ok=True)
            for name, made in files.items():
                path = folder / ("download" if folder.name == "f" else name)
                if isinstance(made, bytes):
                    path.write_bytes(made)
                else:
                    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", *made, "-f", Path(name).suffix[1:], str(path)], check=True)
            return 0, deadline, ""

        with mock.patch.object(save, "ROOT", Path(root)), mock.patch.object(save, "load_config", config), \
                mock.patch.object(save, "run_download", run), mock.patch.object(save, "is_local", lambda host: False), \
                mock.patch.object(save, "ytdlp_command", lambda: ["yt-dlp"]), mock.patch.object(save, "gallery_command", lambda: ["gallery-dl"]), \
                mock.patch.object(save, "cookie_args", lambda *a: []), mock.patch.object(save, "ONLY_SOUND", False), \
                mock.patch.object(save, "youtube_ready", lambda: True):
            return save.main(mode, link), asked

    PICTURE = ["-f", "lavfi", "-i", "testsrc=s=320x240:r=25:d=1"]
    FILM = PICTURE + ["-f", "lavfi", "-i", "sine=d=1", "-c:v", "libx264"]
    SURROUND = PICTURE + ["-f", "lavfi", "-i", "anoisesrc=d=1", "-ac", "6", "-c:v", "libx264"]

    @staticmethod
    def heard(path):
        """The sound itself, as a number, and whether the file has a picture."""
        run = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(path), "-map", "0:a:0", "-c", "copy", "-f", "md5", "-"],
                             capture_output=True, text=True, check=True)
        return run.stdout, bool(save.video_codec(path))

    @unittest.skipUnless(save.tool("ffmpeg"), "needs ffmpeg")
    def test_what_comes_out(self):
        for name, made, ending, codec in (
                ("1.mp4", self.FILM + ["-c:a", "aac", "-ac", "2"], ".m4a", ("aac", 2)),
                ("1.mp4", self.FILM + ["-c:a", "aac", "-ac", "1"], ".m4a", ("aac", 1)),
                ("1.mp4", self.SURROUND + ["-c:a", "aac"], ".m4a", ("aac", 2)),
                ("1.mp4", self.FILM + ["-c:a", "libmp3lame", "-ac", "2"], ".mp3", ("mp3", 2)),
                ("1.mov", self.FILM + ["-c:a", "pcm_s24le", "-ac", "2"], ".wav", ("pcm_s24le", 2)),
                ("1.webm", ["-f", "lavfi", "-i", "sine=d=1", "-c:a", "libopus", "-ac", "2"], ".m4a", ("aac", 2))):
            with self.subTest(name=name, codec=codec, made=made[-1]), tempfile.TemporaryDirectory() as root:
                answer, _ = self.grab(root, {name: made})
                self.assertEqual(answer["message"], f"Saved the sound from YouTube to {Path(root).name}")
                saved, = map(Path, answer["files"])
                self.assertEqual((saved.name[10:], save.sound_in(saved), save.video_codec(saved)),
                                 ("_YT_jNQXAC9IVRw_Sound_01" + ending, codec, ""))

    @unittest.skipUnless(save.tool("ffmpeg"), "needs ffmpeg")
    def test_the_sound_is_the_same_as_in_the_video(self):
        """Bit for bit, also with what is known about it written in the file."""
        film = {"1.mp4": self.FILM + ["-c:a", "aac", "-ac", "2"]}
        with tempfile.TemporaryDirectory() as root:
            for config in (AS_IT_CAME, lambda: {"commonPictures": False}):
                sound, video = (self.grab(tempfile.mkdtemp(dir=root), film, mode=mode, config=config)[0]["files"][0] for mode in ("sound", "url"))
                self.assertEqual((self.heard(sound), self.heard(video)), ((self.heard(video)[0], False), (self.heard(sound)[0], True)))

    @unittest.skipUnless(save.tool("ffmpeg"), "needs ffmpeg")
    def test_the_video_and_its_sound_can_both_be_here(self):
        film = {"1.mp4": self.FILM + ["-c:a", "aac", "-ac", "2"]}
        with tempfile.TemporaryDirectory() as root:
            for modes in (("url", "sound"), ("sound", "url")):
                folder = tempfile.mkdtemp(dir=root)
                first, second, again = (self.grab(folder, film, mode=mode)[0] for mode in (*modes, modes[1]))
                said = {"url": "Saved 1 from YouTube", "sound": "Saved the sound from"}
                self.assertEqual([x["message"][:20] for x in (first, second)], [said[mode] for mode in modes])
                self.assertEqual(again["message"][:10], "Already in")
                self.assertEqual(sorted(p.suffix for p in Path(folder).iterdir()), [".m4a", ".mp4"])
                self.assertEqual(again["files"], second["files"])

    def test_the_title_in_the_name(self):
        youtube, web = save.parse(self.POST.decode()), {"site": {"key": "Web"}, "source": "https://example.com/news/a-boat-at-sea-1.234"}
        for said, post, account, tag in (
                ({"title": "Me at the zoo"}, youtube, "@jawed", "Me_at_the_zoo"),
                ({"title": "Fantorangen - 1. Fantorangen Rød"}, youtube, None, "Fantorangen_1_Fantorangen_Rod"),
                ({"title": "Roman’s vast reach / it's *big*?"}, youtube, None, "Romans_vast_reach_its_big"),
                ({"title": "../../etc/passwd"}, youtube, None, "etc_passwd"),
                ({"title": "1984"}, youtube, None, "1984"),
                ({"title": "word " * 30}, youtube, None, "_".join(["word"] * 12)),
                ({"title": "a" * 90}, youtube, None, "a" * 60),
                ({"caption": "In 2026, we sent four astronauts around the Moon https://t.co/x"}, youtube, "@nasa", "In_2026_we_sent_four_astronauts_around_the_Moon"),
                ({"title": "Видео 2"}, youtube, "@kanal", "kanal"),  # Not "2".
                ({"title": "ビデオ"}, youtube, None, None),
                ({}, youtube, "@nasa", "nasa"), ({}, youtube, None, None),
                ({"title": "x36xhzz"}, web, None, "a_boat_at_sea_1"),  # What a player calls its list of pieces.
                ({"title": "master"}, {**web, "source": "https://example.com/demo/"}, None, None),
                ({}, {**web, "source": "https://example.com/news/index.html"}, None, None),
                ({"title": "Brendan - Make It Clap"}, web, None, "Brendan_Make_It_Clap"),
                ({"title": "A boat in the wind (1)"}, web, None, "A_boat_in_the_wind"), ({"title": "🐇 (1)"}, web, None, "a_boat_at_sea_1")):
            with self.subTest(said=said):
                self.assertEqual(save.title_tag(said, post, account), tag)

    @unittest.skipUnless(save.tool("ffmpeg"), "needs ffmpeg")
    def test_a_sound_with_a_title_is_known_again(self):
        film, day = {"1.mp4": self.FILM + ["-c:a", "aac", "-ac", "2"]}, save.day()
        for title, tag in (("Me at the zoo", "Me_at_the_zoo"), ("Is Planet X real", "Is_Planet_X_real")):  # "_X_" is how a tweet's name starts.
            meta = {"title": title, "uploader_id": "@jawed"}
            for naming, name in (("date", f"{day}_{tag}"), ("date-account", f"{day}_@jawed_{tag}"), ("account-date", f"@jawed_{day}_{tag}")):
                with self.subTest(title=title, naming=naming), tempfile.TemporaryDirectory() as root:
                    grab = lambda mode, meta=meta: self.grab(root, film, mode=mode, meta=meta, config=lambda: {**AS_IT_CAME(), "naming": naming})[0]
                    first, video = grab("sound"), grab("url")
                    self.assertEqual(Path(first["files"][0]).name, name + "_YT_jNQXAC9IVRw_Sound_01.m4a")
                    # The video has the name it always had, and the sound isn't taken for it.
                    self.assertEqual(Path(video["files"][0]).name, name.removesuffix("_" + tag) + "_YT_jNQXAC9IVRw_01.mp4")
                    # Also when someone has given it another title since.
                    for again in (grab("sound"), grab("sound", {**meta, "title": "Another"})):
                        self.assertEqual((again["message"][:10], again["files"]), ("Already in", first["files"]))
        with tempfile.TemporaryDirectory() as root:  # From before the title was in the name.
            old = Path(root, f"{day}_YT_jNQXAC9IVRw_Sound_01.m4a")
            old.write_bytes(b"sound")
            self.assertEqual(self.grab(root, film, meta={"title": "Me at the zoo"})[0]["files"], [str(old)])

    @unittest.skipUnless(save.tool("ffmpeg"), "needs ffmpeg")
    def test_nothing_is_saved_without_sound(self):
        jpeg = b"\xff\xd8\xff\xe0" + bytes(99)
        post = b"https://x.com/NASA/status/2135098332821311956"
        for link, files in ((self.POST, {"1.mp4": self.PICTURE + ["-c:v", "libx264"]}), (post, {"1.jpg": jpeg, "2.jpg": jpeg})):
            with self.subTest(link=link), tempfile.TemporaryDirectory() as root:
                answer, _ = self.grab(root, files, link)
                self.assertEqual((answer["ok"], answer["reason"], answer["message"]), (False, "nosound", save.NO_SOUND))
                self.assertEqual(list(Path(root).iterdir()), [])

    @unittest.skipUnless(save.tool("ffmpeg"), "needs ffmpeg")
    def test_a_post_with_pictures_and_videos(self):
        film = self.FILM + ["-c:a", "aac", "-ac", "2"]
        with tempfile.TemporaryDirectory() as root:
            answer, _ = self.grab(root, {"1.jpg": b"\xff\xd8\xff\xe0" + bytes(99), "2.mp4": film, "3.mp4": self.PICTURE + ["-c:v", "libx264"], "4.mp4": film},
                                  b"https://x.com/NASA/status/2135098332821311956")
            self.assertEqual(answer["message"], f"Saved the sound of 2 videos from X (Twitter) to {Path(root).name}")
            self.assertEqual([Path(f).suffix for f in answer["files"]], [".m4a", ".m4a"])

    def test_a_picture_is_not_fetched(self):
        picture = b"https://example.com/a.jpg#grabbit-from=https%3A%2F%2Fexample.com%2Fp"
        with tempfile.TemporaryDirectory() as root:
            answer, asked = self.grab(root, {}, picture)
        self.assertEqual((answer["reason"], asked, answer.get("ask")), ("nosound", [], None))

    def test_the_still_of_a_video_is_no_help(self):
        """The usual shortcut saves it when there is no video to get."""
        link = b"https://example.com/film#grabbit-from=https%3A%2F%2Fexample.com%2Fp&grabbit-image=https%3A%2F%2Fexample.com%2Fstill.jpg"
        with tempfile.TemporaryDirectory() as root:
            answer, asked = self.grab(root, {}, link)
        self.assertEqual((answer["ok"], answer["message"]), (False, save.NO_SOUND))
        self.assertFalse([x for x in asked if "still" in x])

    @unittest.skipUnless(save.tool("ffmpeg"), "needs ffmpeg")
    def test_a_sound_is_saved_as_always(self):
        link = b"https://example.com/door_slam.wav#grabbit-from=https%3A%2F%2Fexample.com%2Fp"
        with tempfile.TemporaryDirectory() as root:
            sound, usual = (self.grab(root, {"1.wav": ["-f", "lavfi", "-i", "sine=d=1"]}, link, mode)[0] for mode in ("sound", "url"))
            self.assertEqual((sound["files"], usual["message"][:7]), (usual["files"], "Already"))
            self.assertNotIn("_Sound", sound["files"][0])


class LargestVersion(unittest.TestCase):
    """The step that fetches guesses together with the picture on the page, and keeps the best that shows the same."""
    PAGE = "https://example.com/thumb/a.png?w=240"
    WHOLE = "https://example.com/thumb/a.png"

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name) / "Grabs"
        self.folder.mkdir()

    def largest(self, *files):
        """Which of these it picks: 0 for the first guess, the last for the picture on the page."""
        folder, paths = Path(tempfile.mkdtemp(dir=self.folder.parent)), []
        for i, data in enumerate(files):
            paths.append(folder / str(i))
            if data is not None:
                paths[-1].write_bytes(data)
        best = save.largest(paths)
        return paths.index(best) if best else None

    def test_takes_the_largest_that_shows_the_same(self):
        small = drawing(240, 160)
        self.assertEqual(self.largest(drawing(960, 640), small), 0)
        self.assertEqual(self.largest(drawing(480, 320), drawing(960, 640), small), 1)
        # Another picture, a smaller one, and none at all.
        self.assertEqual(self.largest(drawing(960, 640, seed=2), small), 1)
        self.assertEqual(self.largest(drawing(120, 80), small), 1)
        self.assertEqual(self.largest(None, b"<html>Not found</html>", small), 2)
        # The page's own didn't come, so there is nothing to compare with.
        self.assertEqual(self.largest(None, drawing(960, 640), None), 1)
        self.assertIsNone(self.largest(None, None))

    def test_sites_cut_and_turn_their_copies(self):
        whole = drawing(960, 640)
        self.assertEqual(self.largest(whole, drawing(200, 200, part=(1 / 6, 0, 5 / 6, 1))), 0)
        self.assertEqual(self.largest(whole, drawing(240, 160, part=(.25, .25, .75, .75))), 0)
        # Anywhere, also between the places that are looked at first.
        for width, height, *part in ((240, 128, .452, .341, .952, .741), (154, 128, .56, .162, .88, .562)):
            self.assertEqual(self.largest(whole, drawing(width, height, part=part)), 0, part)
        for seed in (3, 4, 5, 6):
            self.assertEqual(self.largest(whole, drawing(200, 200, seed=seed)), 1, seed)
        self.assertEqual(self.largest(drawing(640, 960, turned=True), drawing(240, 160)), 0)

    def test_a_grey_sign_is_not_the_picture(self):
        """HAY sends a large one, that says there is no picture, to who asks for a size it doesn't have."""
        self.assertEqual(self.largest(drawing(960, 640, faint=True), drawing(240, 160)), 1)
        self.assertEqual(self.largest(drawing(960, 640, faint=True), drawing(480, 320), drawing(240, 160)), 1)
        self.assertEqual(self.largest(drawing(960, 640, faint=True), drawing(240, 160, faint=True)), 0)

    def test_thin_lines_count(self):
        """Most of a white picture with a thin frame falls between the few points that are compared."""
        def frame(side):
            ink = lambda at: any(edge <= at < edge + side // 120 for edge in (side // 20, side * 19 // 20))
            return png(side, side, b"".join(b"\0" + bytes(0 if ink(x) or ink(y) else 255 for x in range(side)) for y in range(side)))
        self.assertEqual(self.largest(frame(960), frame(240)), 0)

    def test_what_moves_is_not_swapped_for_a_still(self):
        frame = b"\x21\xf9\x04\0\0\0\0\0\x2c"
        moving = self.folder / "moving"
        for data, answer in ((b"GIF89a" + frame * 2, True), (b"GIF89a" + frame, False), (b"RIFF\0\0\0\0WEBPVP8X\0ANIM", True),
                             (b"RIFF\0\0\0\0WEBPVP8 ", False), (b"\x89PNG\r\n\x1a\n\0\0\0\x08acTL", True), (drawing(16, 16), False),
                             (b"\0\0\0\x1cftypavis", True), (b"\0\0\0\x1cftypavif", False)):
            with self.subTest(data=data[:30]):
                moving.write_bytes(data)
                self.assertEqual(save.moves(moving), answer)
        with mock.patch.object(save, "moves", lambda p: p.name == "1"):
            self.assertEqual(self.largest(drawing(960, 640), drawing(240, 160)), 1)

    def test_a_larger_one_that_stops_before_the_end(self):
        """Only the last lines are missing, and that is too little to look like another picture."""
        def spotted(side):
            """Large spots, with a grain in them that makes the file grow with every line."""
            rows = []
            for y in range(side):
                spots, dots = hashlib.shake_128(bytes([y * 16 // side])).digest(16), hashlib.shake_128(y.to_bytes(2, "big")).digest(side)
                rows.append(b"\0" + bytes(spots[x * 16 // side] * 7 // 8 + dots[x] % 9 for x in range(side)))
            return png(side, side, b"".join(rows))

        whole, shown = spotted(960), spotted(240)
        self.assertEqual(self.largest(whole, shown), 0)
        self.assertEqual(self.largest(whole[:len(whole) * 97 // 100], shown), 1)

    def test_a_drawing_beats_its_pictures(self):
        svg = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 9 9"><path d="M0 0h9v9z"/></svg>'
        self.assertEqual(self.largest(svg, drawing(240, 160)), 0)

    def grab(self, files, stalls=(), silent=False, page="", refuses=()):
        """Saves self.PAGE from a web with these files. refuses: "--http1.1", "--http2" or both."""
        self.asked, self.how = [], []

        def run(cmd, tmp, deadline):
            links = [a for before, a in zip([""] + cmd, cmd) if a.startswith("https://") and before != "-e"]
            targets = [Path(cmd[i + 1]) for i, a in enumerate(cmd) if a == "-o"]
            self.asked.append(links)
            self.how += [a for a in cmd if a.startswith("--http")]
            if self.how[-1] in refuses:
                number = {"--http1.1": 22, "--http2": 56}[self.how[-1]]
                return number, deadline, f"curl: ({number}) The requested URL returned error: 403\n" * len(links)
            for link, target in zip(links, targets):
                if link in files:
                    target.write_bytes(files[link])
            if len(links) in stalls:
                raise subprocess.TimeoutExpired(cmd, 15)
            if silent:
                return 28, deadline, "curl: (28) Connection timed out\n" * len(links)
            return (0 if all(link in files for link in links) else 56), deadline, "curl: (56) error: 404"

        with mock.patch.object(save, "ROOT", self.folder), mock.patch.object(save, "load_config", AS_IT_CAME), \
                mock.patch.object(save, "run_download", run), mock.patch.object(save, "is_local", return_value=False):
            return save.save_post(self.PAGE + page)

    def test_a_server_that_never_answers_is_asked_once(self):
        page = "#grabbit-from=https%3A%2F%2Fexample.com%2Fshop"
        out = self.grab({}, silent=True, page=page)
        self.assertEqual((out["ok"], out["reason"], self.asked), (False, "timeout", [[self.WHOLE, self.PAGE]]))
        with mock.patch.object(self, "PAGE", "https://example.com/a.svg"):  # Nothing to guess at.
            out = self.grab({}, silent=True, page=page)
        self.assertEqual((out["ok"], out["reason"], self.asked), (False, "timeout", [["https://example.com/a.svg"]]))

    def test_a_server_that_refuses_is_asked_over_http2(self):
        files, page = {self.WHOLE: drawing(960, 640), self.PAGE: drawing(240, 160)}, "#grabbit-from=https%3A%2F%2Fexample.com%2Fshop"
        # No use. The browser is next, and it isn't asked once more for each thing Grabbit tries.
        out = self.grab(files, page=page, refuses=("--http1.1", "--http2"))
        self.assertEqual((out["ok"], out["reason"], out["ask"]), (False, "refused", [self.PAGE]))
        self.assertEqual((self.how.count("--http2"), self.how[:2]), (1, ["--http1.1", "--http2"]))
        # Gone, or a server that doesn't answer at all. The same whichever way it is asked.
        for silent in (False, True):
            self.assertFalse(self.grab({}, silent=silent, page=page)["ok"])
            self.assertNotIn("--http2", self.how)
        out = self.grab(files, page=page, refuses=("--http1.1",))
        self.assertTrue(out["ok"], out)
        self.assertEqual((self.how, self.asked), (["--http1.1", "--http2"], [[self.WHOLE, self.PAGE]] * 2))
        self.assertEqual(Path(out["files"][0]).read_bytes(), drawing(960, 640))

    def test_a_grab_tries_the_guesses_together_with_the_page_s_own(self):
        out = self.grab({self.WHOLE: drawing(960, 640), self.PAGE: drawing(240, 160)})
        self.assertTrue(out["ok"], out)
        self.assertEqual(self.asked, [[self.WHOLE, self.PAGE]])
        self.assertEqual(Path(out["files"][0]).read_bytes(), drawing(960, 640))
        self.assertEqual([p.name for p in self.folder.iterdir()], [Path(out["files"][0]).name])

    def test_a_wrong_guess_or_none_gives_the_page_s_own(self):
        small = drawing(240, 160)
        for files in ({self.WHOLE: drawing(960, 640, seed=2), self.PAGE: small}, {self.PAGE: small}):
            out = self.grab(files)
            self.assertEqual(self.asked, [[self.WHOLE, self.PAGE]])
            self.assertEqual(Path(out["files"][0]).read_bytes(), small)
            Path(out["files"][0]).unlink()
        # All of them stalled: asks for the one on the page again, by itself.
        out = self.grab({self.PAGE: small}, stalls=(2,))
        self.assertEqual(self.asked, [[self.WHOLE, self.PAGE], [self.PAGE]])
        self.assertTrue(out["ok"], out)

    def test_nothing_there_says_so_once(self):
        out = self.grab({})
        self.assertFalse(out["ok"])
        self.assertEqual(self.asked, [[self.WHOLE, self.PAGE], [self.PAGE]])


class BestVideo(unittest.TestCase):
    """The step that reads the start of each version of a video, and picks the one to fetch."""

    MP4 = "\0\0\0\x18ftypmp42"

    def says(self, path):
        """What ffmpeg says about a file that holds "h264 1920x1080 30.0"."""
        codec, size, seconds = path.read_text().removeprefix(self.MP4).split()
        return (f"  Duration: 00:00:{seconds}, start: 0.000000, bitrate: 900 kb/s\n  Stream #0:0[0x1](und): Video: {codec} (High) "
                f"(avc1 / 0x31637661), yuv420p(tv, bt709, progressive), {size} [SAR 1:1 DAR 16:9], 890 kb/s, 25 fps, 25 tbr")

    def best(self, *versions, sure=0, compatible=True):
        """Which of these it picks: 0 for the first. The last is the one the page plays."""
        links = [f"https://example.com/{i}.mp4" for i in range(len(versions))]
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "probe", self.says):
            for i, about in enumerate(versions):
                if about is not None:
                    (Path(tmp) / str(i)).write_text(about)
            return links.index(save.best_video(links, sure, Path(tmp), compatible))

    def test_the_largest_that_fits_the_setting(self):
        versions = "h264 3840x2160 30.0", "h264 1920x1080 30.0", "h264 1280x720 30.0", "h264 640x360 30.0"
        self.assertEqual(self.best(*versions, sure=3), 1)
        self.assertEqual(self.best(*versions, sure=3, compatible=False), 0)
        self.assertEqual(self.best("h264 2160x3840 30.0", "h264 1080x1920 30.0", "h264 360x640 30.0", sure=2), 1)
        # All are larger than 1080p: the smallest of them.
        self.assertEqual(self.best("h264 3840x2160 30.0", "h264 2560x1440 30.0", sure=1), 1)

    def test_one_that_needs_no_conversion(self):
        self.assertEqual(self.best("vp9 1920x1080 30.0", "h264 1920x1080 30.0", "h264 640x360 30.0", sure=2), 1)
        self.assertEqual(self.best("h264 1920x1080 30.0", "vp9 1920x1080 30.0"), 0)
        self.assertEqual(self.best("h264 1920x1080 30.0", "vp9 1920x1080 30.0", compatible=False), 1)
        self.assertEqual(self.best("h264 640x360 30.0", "vp9 1920x1080 30.0"), 1)  # But not at any price.

    def test_a_guess_has_to_be_the_same_video(self):
        self.assertEqual(self.best("h264 1920x1080 30.2", "h264 640x360 30.0"), 0)
        self.assertEqual(self.best("h264 1920x1080 45.0", "h264 640x360 30.0"), 1)
        self.assertEqual(self.best("h264 1080x1920 30.0", "h264 640x360 30.0", sure=1), 1)
        # A page can play a sample of what is known to be the whole.
        self.assertEqual(self.best("h264 1920x1080 45.0", "h264 640x360 06.0", sure=1), 0)

    def test_what_did_not_come_or_does_not_say(self):
        self.assertEqual(self.best(None, "h264 1280x720 30.0", "h264 640x360 30.0", sure=2), 1)
        self.assertEqual(self.best(None, "h264 1280x720 30.0", None, sure=2), 1)
        self.assertEqual(self.best("h264 1280x720 30.0", None), 1)  # Only a guess, with nothing to compare it with.
        self.assertEqual(self.best(None, None, sure=1), 1)

    def grab(self, link, versions, config=None):
        """Saves a link from a web with these videos."""
        self.asked = []

        def run(cmd, tmp, deadline):
            if cmd[0] == "/bin/sh":  # The start of each.
                links = re.findall(r"(https://\S+?)'? \| /usr/bin/head -c 1000000 > ", cmd[2])
                targets = [Path(tmp) / "m" / str(i) for i in range(len(links))]
            else:
                links, targets = cmd[-1:], [Path(cmd[cmd.index("-o") + 1])]
            self.asked.append(links)
            for one, target in zip(links, targets):
                if one in versions:
                    target.write_text(self.MP4 + versions[one])
            return (0 if links[-1] in versions else 56), deadline, "" if links[-1] in versions else "curl: (56) error: 404"

        with tempfile.TemporaryDirectory() as root, mock.patch.object(save, "ROOT", Path(root)), \
                mock.patch.object(save, "load_config", lambda: {**AS_IT_CAME(), **(config or {})}), mock.patch.object(save, "run_download", run), \
                mock.patch.object(save, "is_local", lambda host: host == "router.local"), mock.patch.object(save, "probe", self.says), \
                mock.patch.object(save, "tool", lambda name: "/bin/" + name):
            out = save.save_post(link)
            return out, [Path(f).read_text().removeprefix(self.MP4) for f in out["files"]]

    def test_a_grab_fetches_only_the_best(self):
        large, small = "https://example.com/film_1080p.mp4", "https://example.com/film_720p.mp4"
        versions = {large: "h264 1920x1080 30.0", small: "h264 1280x720 30.0"}
        out, files = self.grab(small, versions)
        self.assertEqual((out["ok"], files, self.asked), (True, [versions[large]], [[large, small], [large]]), out)
        # The guess was wrong, and the one the page plays is all there is.
        out, files = self.grab(small, {small: versions[small]})
        self.assertEqual((out["ok"], files, self.asked), (True, [versions[small]], [[large, small], [small]]), out)
        # Nothing to choose between.
        out, files = self.grab(large, versions)
        self.assertEqual((files, self.asked), ([versions[large]], [[large]]))

    def test_the_other_files_of_a_player(self):
        shown, film, big = (f"https://example.com/{name}" for name in ("a.webm", "a.mp4", "a-big.mp4"))
        extra = "".join("&grabbit-file=" + urllib.parse.quote(x, safe="") for x in (film, "http://example.com/b.mp4", "https://router.local/c.mp4", big))
        link = shown + "#grabbit-from=https%3A%2F%2Fexample.com%2F" + extra
        with mock.patch.object(save, "is_local", lambda host: host == "router.local"):
            self.assertEqual(save.other_files(link), [film, big])
            self.assertEqual(save.other_files(shown), [])
        versions = {shown: "vp9 1920x1080 30.0", film: "h264 1920x1080 30.0", big: "h264 3840x2160 30.0"}
        self.assertEqual(self.grab(link, versions)[1], [versions[film]])
        self.assertEqual(self.grab(link, versions, {"quality": "best"})[1], [versions[big]])


class Wikimedia(unittest.TestCase):
    def test_a_picture_in_an_article(self):
        """The original, or else the widest copy. Not what the page about it shows, and one key for every size of it."""
        base, page = "https://thumb.wikimedia.org/wikipedia/commons/thumb/4/46/Fjord.jpg/", "https://en.wikipedia.org/wiki/File:Fjord.jpg"
        ask = lambda copy, link=page: save.generic(link + "#grabbit-from=https%3A%2F%2Fen.wikipedia.org%2Fwiki%2FFjord&grabbit-image="
                                                   + urllib.parse.quote(base + copy, safe=""))
        post = ask("3840px-Fjord.jpg")
        self.assertEqual((post["larger"], post["media"], post["methods"], post["source"]),
                         (["https://upload.wikimedia.org/wikipedia/commons/4/46/Fjord.jpg"], base + "3840px-Fjord.jpg", ["file"], "https://en.wikipedia.org/wiki/Fjord"))
        self.assertEqual({ask("330px-Fjord.jpg")["key"], save.generic(page)["key"]}, {post["key"]})
        # Not a page like that, or not Wikimedia's.
        self.assertEqual(ask("330px-Fjord.jpg", "https://example.com/fjord.jpg")["media"], "https://example.com/fjord.jpg")
        self.assertEqual(save.generic("https://wiki.example.com/wiki/File:A.jpg#grabbit-from=x&grabbit-image=https%3A%2F%2Fwiki.example.com%2Fa.jpg")["media"],
                         "https://wiki.example.com/wiki/File:A.jpg")

    def test_a_page_about_a_film_or_a_sound(self):
        """The film itself, not the still its page shows. The original of an old one is often the largest."""
        ask = lambda link: [save.generic(link)[x] for x in ("methods", "media", "video_url")]
        for host, names in (("commons.wikimedia.org", "File"), ("no.wikipedia.org", "Fil")):
            self.assertEqual(ask(f"https://{host}/wiki/{names}:Venus,_1.ogv"),
                             [["video", "file"], f"https://{host}/wiki/Special:FilePath/Venus,_1.ogv", "https://commons.wikimedia.org/wiki/File:Venus,_1.ogv"])
            self.assertEqual(ask(f"https://{host}/wiki/{names}:Bell.ogg")[:2], [["file", "video"], f"https://{host}/wiki/Special:FilePath/Bell.ogg"])
        self.assertEqual(ask("https://space.fandom.com/wiki/File:Venus.webm"),
                         [["file", "video"], "https://space.fandom.com/wiki/Special:FilePath/Venus.webm", "https://space.fandom.com/wiki/File:Venus.webm"])
        for file in ("https://commons.wikimedia.org/wiki/File:Fjord.jpg", "https://upload.wikimedia.org/wikipedia/commons/c/c8/Example.ogg"):
            self.assertEqual(ask(file)[1:], [file, file])
        self.assertIn("_Church_Bells_in_Oslo_", save.generic("https://no.wikipedia.org/wiki/Fil:Church_Bells_in_Oslo.ogg")["key"])
        film = save.generic("https://no.wikipedia.org/wiki/Fil:Venus.ogv")["site"]["download"]
        self.assertEqual(film["compatibleArgs"], ["-S", "res:1080,vext"])
        self.assertEqual(film["videoArgs"][-2:], ["-f", save.FILMS])
        self.assertNotIn("ogv", save.FILMS)

    def test_it_is_told_who_asks_and_gets_one_at_a_time(self):
        wiki, other = "https://thumb.wikimedia.org/wikipedia/commons/thumb/a/ab/A.jpg/1920px-A.jpg", "https://example.com/a.jpg"
        named = lambda cmd: save.USER_AGENT in " ".join(cmd)
        for link, browser in ((wiki, False), ("https://no.wikipedia.org/wiki/Oslo", False), (other, True), ("https://wikimedia.org.example.com/a.jpg", True)):
            self.assertEqual(named(save.file_command(link, None, "x")), browser, link)
            self.assertEqual(named(save.versions_command([link, link], None, "x")), browser, link)
            # When it asks for a break, the original is worth the wait.
            self.assertEqual("--retry" in save.file_command(link, None, "x"), not browser, link)
        self.assertTrue(named(save.versions_command([wiki, other], None, "x")))
        ran = []
        def run(cmd, tmp, out, errors):
            ran.append(("--parallel" in cmd, "--rate" in cmd, named(cmd), re.findall(r'url = "(.+)"', (Path(tmp) / "links").read_text())))
            return save.nullcontext(mock.Mock(poll=lambda: 0))
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "downloader", run):
            save.fetch_pictures({"0": wiki, "1": other, "2": wiki}, None, tmp, 0, 3)
            save.fetch_pictures({"0": wiki}, None, tmp, 0, 1)
        self.assertEqual(ran, [(True, False, True, [other]), (False, True, False, [wiki, wiki]), (False, True, False, [wiki])])


class AsBrowser(unittest.TestCase):
    PAGE = "https://www.example.com/a/story"

    def said(self, referer, *links):
        cmd = save.as_browser(referer, *links)
        said = {line.split(": ")[0].removeprefix("Sec-Fetch-"): line.split(": ")[1] for line in cmd if line.startswith("Sec-")}
        return said.get("Site"), said.get("Dest"), cmd[cmd.index("-e") + 1] if "-e" in cmd else None, "-A" in cmd

    def test_what_curl_says(self):
        for link, expected in (("https://www.example.com/a.jpg", ("same-origin", "image", self.PAGE, True)),
                               ("https://img.example.com/a.mp4", ("same-site", "video", "https://www.example.com/", True)),
                               ("https://cdn.example.net/a.mp3", ("cross-site", "audio", "https://www.example.com/", True)),
                               ("https://upload.wikimedia.org/a.jpg", (None, None, "https://www.example.com/", False))):
            self.assertEqual(self.said(self.PAGE, link), expected, link)
        self.assertEqual(self.said(None, "https://cdn.example.net/a.jpg"), (None, None, None, True))  # Only a link, copied.
        self.assertEqual(self.said(self.PAGE, "https://www.example.com/a.jpg", "https://cdn.example.net/a.jpg")[0], "cross-site")

    def test_over_http2(self):
        asos, other = "https://images.asos-media.com/products/a.jpg", "https://notasos.com/a.jpg"
        for links, expected in (((asos,), "--http2"), ((other,), "--http1.1"), ((asos, other), "--http1.1"), ((), "--http1.1")):
            self.assertEqual([a for a in save.as_browser(None, *links) if a.startswith("--http")], [expected], links)
            self.assertIn("=https", save.as_browser(None, *links))
        # Every one of them, in the words of curl 8.7.
        cmd, no, slow = ["curl", "-o", "0", "a", "-o", "1", "b"], "curl: (22) The requested URL returned error: 403\n", (
            "curl: (28) Operation too slow. Less than 1 bytes/sec transferred the last 8 seconds\n")
        for said, expected in ((no * 2, True), (no + slow, True), (no, False), (no + no.replace("403", "404"), False), ("", False),
                               ("curl: (52) Empty reply from server\ncurl: (56) Recv failure: Connection reset by peer\n", True),
                               ("curl: (18) transfer closed with 5 bytes remaining to read\n" * 2, True),
                               (no.replace("22", "56") * 2, True), ("curl: (6) Could not resolve host: a\n" * 2, False)):
            self.assertEqual(save.turned_away(cmd, said), expected, said)

    def test_a_whole_page_over_http2(self):
        """Only the servers that gave nothing are asked again. ASOS by itself, since it takes a while to say nothing."""
        asos, no, yes = "https://images.asos-media.com/a.jpg", "https://no.example.com/a.jpg", "https://yes.example.com/a.jpg"
        ran = []

        @contextlib.contextmanager
        def downloader(cmd, tmp, out, errors):
            links = re.findall(r'^url = "(.+)"$', (Path(tmp) / "links").read_text(), re.M)
            how, = [a for a in cmd if a.startswith("--http")]
            ran.append((how, links))
            for link, name in zip(links, re.findall(r'^output = "(.+)"$', (Path(tmp) / "links").read_text(), re.M)):
                refused = link == no and (how == "--http1.1" or "never" in ran[0])
                # On stdout curl keeps them until the end, and the bar stands still.
                self.assertEqual(cmd[cmd.index("-w") + 1][:9], "%{stderr}")
                errors.write(f"{22 if refused else 0} {name}\n".encode())
                errors.write(b"curl: (22) The requested URL returned error: 403\n" if refused else b"")
            errors.flush()
            yield mock.Mock(poll=lambda: 0)

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "downloader", downloader), mock.patch.object(save, "tell"):
            came, _ = save.fetch_pictures({"0": yes, "1": no, "2": asos}, self.PAGE, tmp, 0, 3)
            self.assertEqual(sorted(came), ["0", "1", "2"])
            self.assertEqual(ran, [("--http1.1", [yes, no]), ("--http2", [no]), ("--http2", [asos])])
            ran[:] = ["never"]
            came, said = save.fetch_pictures({"0": yes, "1": no}, self.PAGE, tmp, 0, 2)
        self.assertEqual((came, ran[1:]), (["0"], [("--http1.1", [yes, no]), ("--http2", [no])]))
        self.assertEqual(said, "curl: (22) The requested URL returned error: 403\n")  # Only what went wrong.
        self.assertEqual(save.explain([said], [])[0], "refused")
        # In the next round there can be more of them, and the bar still doesn't go back.
        told = []
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "downloader", downloader), mock.patch.object(save, "furthest", -1), \
                mock.patch.object(save, "tell", lambda kind, value: told.append(int(value))):
            for before, total in ((0, 2), (1, 4), (3, 4)):
                save.fetch_pictures({"0": yes}, self.PAGE, tmp, before, total)
        self.assertEqual(told, [50, 100])

    def test_a_link_stays_on_its_line(self):
        """A page makes the links, and curl reads them from a file with one setting on each line."""
        self.assertEqual(save.larger("https://pbs.twimg.com/media/ABC?format=jpg%0Ab"), ["https://pbs.twimg.com/media/ABC?format=jpg%0Ab&name=orig"])
        self.assertEqual(save.setting('a\n"b"\r\\c'), '"a\\n\\"b\\"\\r\\\\c"')

    def test_a_picture_that_does_not_say_so(self):
        """The server isn't asked first. And a web page is not the picture, so nothing is taken from it: the browser is next."""
        link, extra = "https://cdn.example.net/i/8f3a", "#grabbit-from=https%3A%2F%2Fwww.example.com%2Fa%2Fstory"
        with mock.patch.object(save, "content_type", side_effect=AssertionError), mock.patch.object(save, "is_local", return_value=False):
            post = save.generic_post(link + extra + "&grabbit-picture")
        self.assertEqual((post["kind"], post["methods"], post["media"]), ("image", ["file"], link))
        login = "<html><meta property='og:image' content='https://cdn.example.net/logo.png'></html>"
        script = f"mkdir -p f; echo \"{login}\" > f/download"
        for more, asked in (("&grabbit-picture", 0), ("", 1)):
            post, ran = save.generic(link + extra + more, "image/jpeg"), []
            real = save.run_download
            def run(cmd, tmp, deadline):
                ran.append(cmd)
                return real(["/bin/sh", "-c", script], tmp, deadline) if len(ran) == 1 else (22, deadline, "curl: (22) 404")
            with tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "ROOT", Path(tmp)), mock.patch.object(save, "run_download", run), \
                    mock.patch.object(save, "build_commands", return_value=([(["curl", link], "f")], [])), mock.patch.object(save, "with_extras", lambda cmd, sub: cmd):
                self.assertFalse(save.download(post)["ok"])
            self.assertEqual(any("logo.png" in " ".join(cmd) for cmd in ran), bool(asked))


class InternetArchive(unittest.TestCase):
    """Its player gets a small copy. Its list says what it is a copy of."""

    def best(self, link, files, compatible=True):
        listed = [{"name": n, "original": o, "source": "derivative" if o else "original", "width": str(w), "height": str(h), "size": str(int(mb * 1e6))}
                  for n, o, w, h, mb in files]
        listed = [{k: v for k, v in f.items() if v} for f in listed]
        with mock.patch.object(save, "read_page", return_value=json.dumps({"result": listed})) as read:
            out = save.archived("https://archive.org/serve/Item/" + link, compatible)
        if read.called:
            self.assertEqual(read.call_args.args, ("https://archive.org/metadata/Item/files",))
        return out and out.removeprefix("https://archive.org/download/Item/")

    def test_a_film(self):
        """From before mp4 only when it is much larger, and up to 1080p unless you want the best."""
        film = [("A b.mpeg", None, 640, 480, 306), ("A b_512kb.mp4", "A b.mpeg", 320, 240, 45), ("A b.ogv", "A b.mpeg", 400, 304, 46), ("other.mp4", None, 1920, 1080, 90)]
        self.assertEqual(self.best("A%20b_512kb.mp4", film + [("A b.mp4", "A b.mpeg", 640, 480, 68)]), "A%20b.mp4")
        self.assertEqual(self.best("A%20b_512kb.mp4", film), "A%20b.mpeg")
        large = [("N.mov", None, 3840, 2160, 900), ("N.ia.mp4", "N.mov", 960, 540, 9), ("N_1080.mp4", "N.mov", 1920, 1080, 40)]
        self.assertEqual(self.best("N.ia.mp4", large), "N_1080.mp4")
        self.assertEqual(self.best("N.ia.mp4", large, compatible=False), "N.mov")
        # As large as curl takes, and nothing better than what plays.
        self.assertIsNone(self.best("N.ia.mp4", [("N.mov", None, 1920, 1080, 11_000), ("N.ia.mp4", "N.mov", 960, 540, 9)]))
        self.assertIsNone(self.best("N.mp4", [("N.mp4", None, 1280, 720, 9), ("N.ia.mp4", "N.mp4", 1280, 720, 9)]))

    def test_a_sound(self):
        for original, expected in (("Bell.wav", "Bell.wav"), ("Bell.aiff", "Bell.aiff"), ("Bell.shn", "Bell.flac"), ("Bell.mp3", None)):
            files = [(original, None, 0, 0, 9), ("Bell.ogg", original, 0, 0, 1)]
            files += [("Bell.mp3", original, 0, 0, 1)] * (original != "Bell.mp3") + [("Bell.flac", original, 0, 0, 5)] * (original == "Bell.shn")
            self.assertEqual(self.best("Bell.mp3", files), expected, original)

    def test_other_links_and_other_answers(self):
        for link in ("https://archive.org/details/Item", "https://archive.org/download/Item/a.jpg", "https://example.com/download/Item/a.mp4"):
            with mock.patch.object(save, "read_page", side_effect=AssertionError):
                self.assertIsNone(save.archived(link, True))
        for answer in ("", "[]", "{}", '{"error": "no"}', '{"result": []}', '{"result": [{"size": 3}]}', '{"result": [{"name": "a.mp4", "size": "x"}]}'):
            with mock.patch.object(save, "read_page", return_value=answer):
                self.assertIsNone(save.archived("https://archive.org/download/Item/a.mp4", True), answer)

    def test_the_best_is_fetched_first(self):
        post = save.generic("https://archive.org/serve/Item/A_512kb.mp4#grabbit-from=https%3A%2F%2Farchive.org%2Fdetails%2FItem")
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "archived", return_value="https://archive.org/download/Item/A.mp4"):
            commands, _ = save.build_commands(post, tmp, {})
        self.assertEqual([(cmd[-1], sub) for cmd, sub in commands][:2],
                         [("https://archive.org/download/Item/A.mp4", "f"), ("https://archive.org/serve/Item/A_512kb.mp4", "f")])


FETCH = save.fetch_pictures


class Fetched:
    """Grabs from a web of these files, where curl is a stand-in: {link: bytes, or a list of what comes each time}."""

    def grab(self, link, files, mode="url", config=AS_IT_CAME, kind="", length=True):
        """kind: what the server says that it is, when Grabbit asks. length: whether it says how long the file is."""
        self.asked = []
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

        def run(cmd, tmp, deadline):
            links = [a for before, a in zip([""] + cmd, cmd) if a.startswith("https://") and before != "-e"]
            self.asked += links
            for x, target in zip(links, [Path(cmd[i + 1]) for i, a in enumerate(cmd) if a == "-o"]):
                data = files.get(x)
                if data := data.pop(0) if isinstance(data, list) else data:
                    target.write_bytes(data)
                    Path(tmp, "answer").write_text("HTTP/2 200\n" + f"content-length: {len(data)}\n" * length)
            return 0 if all(x in files for x in links) else 22, deadline, "" if links and links[-1] in files else "curl: (22) error: 404"

        with mock.patch.multiple(save, ROOT=self.root, load_config=config, run_download=run, is_local=lambda host: False, ONLY_SOUND=False,
                                 content_type=lambda *a: kind, ytdlp_command=lambda: ["yt-dlp"]):
            return save.main(mode, (link + "#grabbit-from=https%3A%2F%2Fexample.com%2Fp").encode())

    def names(self, answer):
        """The endings of what was saved, and that nothing else was left."""
        saved = [Path(f) for f in answer["files"]]
        self.assertEqual(sorted(p for p in self.root.rglob("*") if p.is_file()), sorted(saved))
        return [p.suffix for p in saved]


def a_tiff(*facts):
    """A TIFF of one grey dot. facts: more of what it says about itself, by number."""
    said = sorted([(256, 1), (257, 1), (258, 8), (259, 1), (262, 1), (273, 0), (279, 1), *((fact, 1) for fact in facts)])
    return b"II*\0\x08\0\0\0" + struct.pack("<H", len(said)) + b"".join(struct.pack("<HHII", fact, 4, 1, value) for fact, value in said) + bytes(5)


class ToWorkIn(Fetched, unittest.TestCase):
    """PSD, raw pictures, PDF and the like: kept exactly as they come, when the file itself is what someone points at."""
    PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\n" + b"2 0 obj<<>>endobj\n" * 30 + b"startxref\n0\n%%EOF\n"
    FILES = {"psd": b"8BPS\0\1" + bytes(6) + b"\0\3\0\0\0\1\0\0\0\1\0\x08\0\3" + bytes(40), "psb": b"8BPS\0\2" + bytes(6) + b"\0\3\0\0\0\1\0\0\0\1\0\x08\0\3" + bytes(40),
             "jp2": b"\0\0\0\x0cjP  \r\n\x87\n\0\0\0\x14ftypjp2 \0\0\0\0jp2 " + bytes(40), "exr": b"v/1\1\2\0\0\0channels\0chlist\0" + bytes(40),
             "tga": bytes([0, 0, 2]) + bytes(9) + b"\4\0\4\0\x18\0" + bytes(48), "dng": a_tiff(50706), "pdf": PDF, "ai": PDF,
             "eps": b"%!PS-Adobe-3.0 EPSF-3.0\n%%BoundingBox: 0 0 9 9\nshowpage\n%%EOF\n"}

    def test_the_file_itself(self):
        for config in (AS_IT_CAME, lambda: {}):  # Also when pictures are converted, and what is known about them is written in them.
            for kind, data in self.FILES.items():
                with self.subTest(kind):
                    answer = self.grab(f"https://example.com/work.{kind}", {f"https://example.com/work.{kind}": data}, config=config, kind="application/octet-stream")
                    self.assertEqual((answer["message"].partition(" to ")[0], self.names(answer)), ("Saved 1 from example.com", ["." + kind]))
                    self.assertEqual(Path(answer["files"][0]).read_bytes(), data)

    def test_an_ordinary_tiff_is_no_raw_picture(self):
        answer = self.grab("https://example.com/a.tif", {"https://example.com/a.tif": a_tiff()})
        self.assertEqual(self.names(answer), [".tif"])
        with tempfile.TemporaryDirectory() as tmp:  # Hardly begun, or with its facts nowhere.
            for data in (b"II*\0", b"MM\0*\0\0", b"II*\0\xff\xff\xff\xff", b"II*\0\x08\0\0\0\xff\xff"):
                Path(tmp, "a").write_bytes(data)
                self.assertFalse(save.is_dng(Path(tmp, "a")), data)

    def test_which_folder(self):
        for name, folder in (("a.psd", "pictures"), ("a.DNG", "pictures"), ("a.exr", "pictures"), ("a.pdf", "graphics"), ("a.ai", "graphics"), ("a.eps", "graphics"), ("a.svg", "graphics")):
            self.assertEqual(save.kind_of(name), folder, name)

    def test_a_page_with_such_a_name(self):
        """character.ai is a company, and a site can show a PDF on a page of its own."""
        page = b"<!doctype html><title>Log in</title><p>Not without a login"
        for name in ("ai", "pdf", "eps", "psd"):
            link = f"https://example.com/character.{name}"
            for kind in ("text/html", "application/pdf"):  # Honest or not.
                with self.subTest(name=name, kind=kind):
                    answer = self.grab(link, {link: page}, kind=kind)
                    self.assertEqual((answer["ok"], self.names(answer)), (False, []))

    def test_what_is_not_what_it_says(self):
        """`file` takes nearly anything for a TGA."""
        for data in (bytes([0, 0, 2]) + bytes(9) + b"\0\x04\0\x04\x18\0" + bytes(99), bytes(200), b"\0\0\2\0" + bytes(range(60)), b"PK\3\4" + bytes(60)):
            link = "https://example.com/a.tga"
            answer = self.grab(link, {link: data})
            self.assertEqual((answer["ok"], answer["reason"], self.names(answer)), (False, "filetype", []), data[:20])

    def test_the_small_picture_on_the_page_is_not_the_file(self):
        """It's what someone gets who doesn't look twice: a JPEG, and "Saved"."""
        link, shown = "https://example.com/work.psd", "https://example.com/small.jpg"
        for kind in ("psd", "pdf"):
            link = f"https://example.com/work.{kind}"
            answer = self.grab(link, {shown: drawing(240, 160)}, kind="application/pdf")
            self.assertFalse(answer["ok"])
        post = save.generic(link + "#grabbit-from=https%3A%2F%2Fexample.com%2Fp&grabbit-image=" + urllib.parse.quote(shown, safe=""), "application/pdf")
        self.assertNotIn(shown, save.for_browser(post, link))

    def test_a_guess_that_gives_what_a_picture_was_made_from(self):
        """A page of a PDF as a picture: the guess for a larger one can lead to all of the PDF."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for name, data in self.FILES.items():
            (Path(folder.name) / "download").write_bytes(data)
            save.name_by_type(Path(folder.name))
            self.assertEqual(list(Path(folder.name).iterdir()), [], name)


class OtherSounds(Fetched, unittest.TestCase):
    """The kinds of sound that macOS, Windows and music programs have for themselves."""
    MIDI = b"MThd\0\0\0\6\0\0\0\1\0\x60MTrk\0\0\0\4\0\xff\x2f\0"
    TONE = ["-f", "lavfi", "-i", "sine=d=1"]
    COMMON = staticmethod(lambda: {"details": False})  # Common formats, as when nothing is set.
    ORIGINAL = staticmethod(lambda: {"details": False, "quality": "original"})

    def made(self, ending, *how, apple=None):
        """apple: a kind of sound for its own afconvert, which knows more of them than the ffmpeg in Grabbit."""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "a" + ending)
            if apple:
                subprocess.run(["ffmpeg", "-nostdin", "-v", "error", *self.TONE, "-ar", "48000", tmp + "/b.wav"], check=True)
                subprocess.run(["/usr/bin/afconvert", "-f", "caff", "-d", apple, tmp + "/b.wav", str(path)], check=True)
                return path.read_bytes()
            subprocess.run(["ffmpeg", "-nostdin", "-v", "error", *how, str(path)], check=True)
            return path.read_bytes()

    def test_midi_is_a_sound(self):
        for config in (self.ORIGINAL, self.COMMON):
            for name in ("a.mid", "a.midi", "a"):
                with self.subTest(name):
                    link = "https://example.com/" + name
                    answer = self.grab(link, {link: self.MIDI}, config=config, kind="audio/midi")
                    self.assertEqual((self.names(answer), Path(answer["files"][0]).read_bytes()), ([".mid"], self.MIDI))
                    self.assertEqual(save.kind_of(answer["files"][0]), "sounds")

    @unittest.skipUnless(save.tool("ffmpeg"), "needs ffmpeg")
    def test_caf(self):
        """What is in it stays as it was, in a file that Premiere can open too."""
        for apple, ending, codec in (("LEI16", ".wav", "pcm_s16le"), ("BEI24", ".wav", "pcm_s24le"), ("LEF32", ".wav", "pcm_s24le"),
                                     ("aac", ".m4a", "aac"), ("alac", ".m4a", "alac"), ("opus", ".m4a", "aac")):
            with self.subTest(apple):
                link, data = "https://example.com/a.caf", self.made(".caf", apple=apple)
                self.assertEqual(self.names(self.grab(link, {link: data}, config=self.ORIGINAL)), [".caf"])
                answer = self.grab(link, {link: data}, config=self.COMMON)
                self.assertEqual((self.names(answer), save.sound_in(answer["files"][0])[0], save.kind_of(answer["files"][0])), ([ending], codec, "sounds"))

    @unittest.skipUnless(save.tool("ffmpeg"), "needs ffmpeg")
    def test_wma_is_no_film(self):
        """Both start the same, and `file` calls them the same."""
        sound = lambda film: b"\x30\x26\xb2\x75\x8e\x66\xcf\x11\xa6\xd9\0\xaa\0\x62\xce\x6c" + bytes(40) + (save.ASF_FILM if film else b"") + save.ASF_SOUND + bytes(99)
        for film, ending, kind in ((False, ".wma", "sounds"), (True, ".wmv", "videos")):
            link = "https://example.com/a" + ending
            answer = self.grab(link, {link: sound(film)}, config=self.ORIGINAL)
            self.assertEqual((self.names(answer), save.kind_of(answer["files"][0])), ([ending], kind))
        self.assertEqual(save.other_sound(Path("a.wma")), ".m4a")

    @unittest.skipUnless(save.tool("ffmpeg"), "needs ffmpeg")
    def test_mp3_in_an_mp4(self):
        """QuickTime opens it and is silent."""
        link, data = "https://example.com/a.mp4", self.made(".mp4", *self.TONE, "-c:a", "libmp3lame")
        answer = self.grab(link, {link: data}, config=self.COMMON)
        self.assertEqual((self.names(answer), save.sound_in(answer["files"][0])[0]), ([".mp3"], "mp3"))
        film = self.made(".mp4", "-f", "lavfi", "-i", "testsrc=s=64x64:d=1", *self.TONE, "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "libmp3lame")
        self.assertEqual(self.names(self.grab(link, {link: film}, config=self.COMMON)), [".mp4"])

    @unittest.skipUnless(save.tool("ffmpeg"), "needs ffmpeg")
    def test_a_webm_without_a_picture_is_among_the_sounds(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name, how, kind in (("a.webm", [], "sounds"), ("b.webm", ["-f", "lavfi", "-i", "testsrc=s=64x64:d=1"], "videos")):
                subprocess.run(["ffmpeg", "-nostdin", "-v", "error", *self.TONE, *how, "-shortest", tmp + "/" + name], check=True)
                self.assertEqual(save.kind_of(Path(tmp, name)), kind)


def grain(seed=1):
    """A PNG with something else in every dot, so that half of the file is half of the picture."""
    return png(240, 160, b"".join(b"\0" + hashlib.shake_128(bytes([seed, y])).digest(240) for y in range(160)))


class StopsEarly(Fetched, unittest.TestCase):
    """A server that doesn't say how long a file is, and stops in the middle of it. Nobody hears about that from curl."""
    LINK = "https://example.com/a"

    @classmethod
    def setUpClass(cls):
        cls.files, folder = {".png": grain(), ".svg": b'<svg xmlns="http://www.w3.org/2000/svg"><path d="M0 0h9v9z"/><g><path d="M1 1h2v2z"/></g></svg>\n',
                             ".pdf": ToWorkIn.PDF}, tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        Path(folder.name, "a.png").write_bytes(cls.files[".png"])
        for ending, how in ((".jpg", []), (".gif", []), (".webp", None), (".mp4", ["-c:v", "libx264", "-pix_fmt", "yuv420p"]), (".mov", ["-c:v", "libx264", "-pix_fmt", "yuv420p"]),
                            (".fast.mp4", ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart"]), (".webm", []), (".mkv", ["-c:v", "libx264"]), (".wav", None), (".avi", ["-c:v", "libx264"])):
            path = Path(folder.name, "a" + ending)
            if how is not None and save.tool("ffmpeg"):
                source = ["-i", folder.name + "/a.png"] if ending in (".jpg", ".gif") else ["-f", "lavfi", "-i", "testsrc=s=320x240:d=2"]
                subprocess.run(["ffmpeg", "-nostdin", "-v", "error", *source, *how, str(path)], check=True)
                cls.files[ending] = path.read_bytes()
        cls.files[".wav"] = b"RIFF" + (36 + 4000).to_bytes(4, "little") + b"WAVEfmt \x10\0\0\0\1\0\1\0\x40\x1f\0\0\x80\x3e\0\0\2\0\x10\0data" + (4000).to_bytes(4, "little") + bytes(range(250)) * 16

    def early(self, data):
        path = self.enterContext(tempfile.TemporaryDirectory()) + "/a"
        Path(path).write_bytes(data)
        return save.stops_early(Path(path))

    def test_whole_and_cut(self):
        for ending, data in self.files.items():
            with self.subTest(ending):
                self.assertFalse(self.early(data))
                for part in (.3, .5, .97):
                    self.assertTrue(self.early(data[:int(len(data) * part)]), part)

    def test_what_is_whole_all_the_same(self):
        """Programs and cameras leave things out, or add some. A file that opens must not be called half."""
        png, svg, wav = self.files[".png"], self.files[".svg"], self.files[".wav"]
        whole = {"more after a PNG": png + bytes(50), "words after a drawing": svg + b"<!-- Made in Inkscape -->\n", "a drawing with a mistake": b'<svg xmlns="http://www.w3.org/2000/svg"><g></p></svg>',
                 "a drawing in one tag": b'<svg xmlns="http://www.w3.org/2000/svg"/>', "a sound from a program that didn't know how long": wav[:4] + b"\xff" * 4 + wav[8:],
                 "a sound whose length counts the start too": wav[:4] + len(wav).to_bytes(4, "little") + wav[8:]}
        if save.tool("ffmpeg"):
            whole |= {"a JPEG without its end": self.files[".jpg"].removesuffix(b"\xff\xd9"), "more after a JPEG": self.files[".jpg"] + bytes(500), "a GIF without its end": self.files[".gif"].removesuffix(b";"),
                      "a film with something after it": self.files[".mp4"] + bytes(300)}
        for what, data in whole.items():
            self.assertFalse(self.early(data), what)

    def test_asked_once_more(self):
        """The next answer is often all of it."""
        link, data = self.LINK + ".png", self.files[".png"]
        answer = self.grab(link, {link: [data[:900], data]}, length=False)
        self.assertEqual((answer["message"].partition(" to ")[0], answer["reason"], Path(answer["files"][0]).read_bytes()), ("Saved 1 from example.com", None, data))
        self.assertEqual((self.names(answer), self.asked), ([".png"], [link, link]))
        # Not when the server said how long it is: then it's the file itself that is like that.
        self.grab(link, {link: data[:900]})
        self.assertEqual(self.asked, [link])
        self.grab(link, {link: data}, length=False)
        self.assertEqual(self.asked, [link])

    def test_the_part_that_came_is_not_called_all_of_it(self):
        link, data = self.LINK + ".png", self.files[".png"]
        answer = self.grab(link, {link: data[:len(data) // 2]}, length=False)
        self.assertEqual((answer["ok"], answer["reason"], "stops in the middle" in answer["message"], self.names(answer)), (True, "partial", True, [".png"]))
        for ending, much in ((".png", 60), (".svg", 80)):  # Nothing to see in it.
            answer = self.grab(self.LINK + ending, {self.LINK + ending: self.files[ending][:much]}, length=False)
            self.assertEqual((answer["ok"], answer["reason"], self.names(answer)), (False, "network", []))

    def test_the_rest_of_it_later_is_still_one_file(self):
        link, data, folder = self.LINK + ".png", self.files[".png"], self.enterContext(tempfile.TemporaryDirectory())
        said = []
        for answer in (data[:len(data) // 2], data):
            def run(cmd, tmp, deadline):
                Path(cmd[cmd.index("-o") + 1]).write_bytes(answer)
                return 0, deadline, ""

            with mock.patch.multiple(save, ROOT=Path(folder), load_config=AS_IT_CAME, run_download=run):
                said.append(save.download(save.generic(link)))
        self.assertEqual([x["message"].partition(" to ")[0] for x in said], ["Saved 1 from example.com"] * 2)
        self.assertEqual([Path(f).read_bytes() for f in said[1]["files"]], [data])

    def test_a_picture_made_to_keep_grabbit_busy(self):
        started = time.monotonic()
        self.early(b"\xff\xd8" + b"\xff" * (40 << 20))
        self.assertLess(time.monotonic() - started, 2)

    @unittest.skipUnless(save.tool("ffmpeg"), "needs ffmpeg")
    def test_a_film_without_its_index_is_no_film(self):
        """It comes last in many, and half of such a film can't be opened."""
        data = self.files[".mp4"]
        for ending, half in (("mp4", data[:len(data) // 2]), ("mov", self.files[".mov"][:-1500])):
            link = f"{self.LINK}.{ending}"
            answer = self.grab(link, {link: half}, length=False)
            self.assertEqual((answer["ok"], answer["reason"], self.names(answer)), (False, "network", []))
        link = self.LINK + ".mp4"
        answer = self.grab(link, {link: self.files[".fast.mp4"][:-2000]}, length=False)
        self.assertEqual((answer["reason"], self.names(answer)), ("partial", [".mp4"]))

    def test_a_post_where_one_picture_stops(self):
        """Not kept, so that the next grab gets all of it."""
        whole, folder = grain(), self.enterContext(tempfile.TemporaryDirectory())
        post = save.parse("https://bsky.app/profile/a.com/post/3n5e5ipzppv2v")

        def grab(second):
            def run(cmd, tmp, deadline):
                (Path(tmp) / "g").mkdir()
                for name, data in ("1.png", whole), ("2.png", second), ("3.png", grain(3)):
                    (Path(tmp) / "g" / name).write_bytes(data)
                return 0, deadline, ""

            with mock.patch.multiple(save, ROOT=Path(folder), load_config=AS_IT_CAME, run_download=run, build_commands=lambda *a: ([(["gallery-dl"], "g")], [])):
                return save.download(post)

        answer = grab(grain(2)[:20_000])
        self.assertEqual((answer["ok"], answer["reason"], len(answer["files"])), (True, "partial", 2), answer)
        self.assertEqual(sorted(Path(f).read_bytes() for f in grab(grain(2))["files"]), sorted((whole, grain(2), grain(3))))


class WholePage(Drives, unittest.TestCase):
    """Save All Pictures, with a stand-in for curl's part."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.top = Path(folder.name)
        self.root = self.top / "Grabs"
        self.root.mkdir()
        self.files, self.asked = {}, []
        for name, value in (("ROOT", self.root), ("SUPPORT", Path(folder.name) / "support"), ("fetch_pictures", self.fetch),
                            ("is_local", lambda host: host == "router.local")):
            patch = mock.patch.object(save, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def picture(self, tail, width=800):
        chunk = lambda kind, data: (len(data).to_bytes(4, "big") + kind + data + zlib.crc32(kind + data).to_bytes(4, "big"))
        return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", width.to_bytes(4, "big") * 2 + b"\x08\0\0\0\0")
                + chunk(b"tEXt", b"n\0" + tail) + chunk(b"IDAT", zlib.compress(bytes(width * (width + 1)))) + chunk(b"IEND", b""))

    def fetch(self, links, referer, tmp, before, total):
        self.asked.append(list(links.values()))
        came = [name for name, link in links.items() if link in self.files]
        for name in came:
            (Path(tmp) / name).write_bytes(self.files[links[name]])
        return came, "" if len(came) == len(links) else "curl: (56) The requested URL returned error: 404"

    def grab(self, *links, page="https://www.example.com/birds", title="Birds"):
        return save.main("page", json.dumps({"page": page, "title": title, "links": links}).encode())

    def test_two_pages_with_the_same_name_on_their_way_at_once(self):
        """Each says how many it saved, so each needs a folder of its own, from before the pictures are worked on."""
        first, second = [f"https://a.example.com/{n}.png" for n in range(4)], [f"https://b.example.com/{n}.png" for n in range(4)]
        self.files = {link: self.picture(link.encode()) for link in first + second}
        meanwhile, real = [], save.everyday_pictures

        def work(paths):
            if not meanwhile:
                meanwhile.append(None)
                meanwhile[0] = self.grab(*second, page="https://www.example.com/other")
            return real(paths)

        with mock.patch.object(save, "everyday_pictures", work):
            one, two = self.grab(*first), meanwhile[0]
        self.assertEqual([(x["ok"], len({f for f in x["files"] if Path(f).is_file()})) for x in (one, two)], [(True, 4), (True, 4)])
        self.assertFalse(set(one["files"]) & set(two["files"]))
        # The same page again finds its own.
        self.assertEqual(self.grab(*second, page="https://www.example.com/other")["message"][:10], "Already in")

    def test_sorted_with_the_other_pictures(self):
        """The pictures of a page stay together, in a folder among the pictures."""
        links = [f"https://a.example.com/{n}.png" for n in range(3)]
        self.files = {link: self.picture(link.encode()) for link in links}
        early = self.grab(*links[:1], page="https://www.example.com/early", title="Early")
        name = lambda title: f"{save.day()}_example.com_{title}"
        with mock.patch.object(save, "load_config", lambda: {"sort": True}):
            out = self.grab(*links)
            self.assertEqual(out["message"], f"Saved 3 pictures from example.com to Grabs/Pictures/{name('Birds')}")
            self.assertEqual({Path(f).parent for f in out["files"]}, {self.root / "Pictures" / name("Birds")})
            self.assertEqual(self.grab(*links)["message"], f"Already in Grabs/Pictures/{name('Birds')}.")
            # From before it was sorted.
            again = self.grab(*links[:1], page="https://www.example.com/early", title="Early")
            self.assertEqual((again["message"], again["files"]), (f"Already in Grabs/{name('Early')}.", early["files"]))
        with mock.patch.object(save, "load_config", lambda: {"sort": False, "sortedBefore": []}):
            self.assertEqual(self.grab(*links)["message"], f"Already in Grabs/Pictures/{name('Birds')}.")

    def test_again_after_the_pictures_got_a_folder_on_another_drive(self):
        links = [f"https://a.example.com/{n}.png" for n in range(3)]
        self.files = {link: self.picture(link.encode()) for link in links}
        disk, name = self.disk(kind="HFS+"), f"{save.day()}_example.com_Birds"
        with mock.patch.object(save, "load_config", lambda: {"sort": True, "sortFolders": {"pictures": str(disk)}}):
            first = self.grab(*links[:2])
        with mock.patch.object(save, "load_config", lambda: {"sort": True, "sortedBefore": [str(disk)]}):
            again = self.grab(*links[:2])
            self.assertEqual((again["message"], again["files"]), (f"Already in disk/{name}.", first["files"]))
            self.assertFalse((self.root / "Pictures" / name).exists())
            # What is new goes where pictures go now.
            more = self.grab(*links)
            self.assertEqual((more["message"], len(more["files"])), (f"Saved 1 more picture from example.com to Grabs/Pictures/{name}", 3))
            self.assertEqual(self.grab(*links)["message"], f"Already in disk/{name} and Grabs/Pictures/{name}.")

    def test_there_is_no_room_where_pictures_go(self):
        """It stopped there, and said to choose another folder under Save To. That is not where they go."""
        links = [f"https://a.example.com/{n}.png" for n in range(3)]
        self.files = {link: self.picture(link.encode()) for link in links}
        disk, fetch = self.disk(kind="HFS+"), save.fetch_pictures
        def full(links, referer, tmp, *more):
            came, said = fetch(links, referer, tmp, *more)
            if disk not in Path(tmp).parents:
                return came, said
            if full.at == "once":
                raise OSError(errno.ENOSPC, "No space left on device")
            return came[:1], save.NOT_WRITTEN
        for full.at in "once", "on the way":
            title = full.at.title()
            with self.subTest(title), mock.patch.object(save, "fetch_pictures", full), \
                    mock.patch.object(save, "load_config", lambda: {"sort": True, "sortFolders": {"pictures": str(disk)}}):
                out = self.grab(*links, page=f"https://www.example.com/{title}", title=title)
                self.assertEqual(out["message"], f"Saved 3 pictures from example.com to Grabs/Pictures/{save.day()}_example.com_{title.replace(' ', '_')}")
                self.assertEqual([p.name for p in disk.iterdir() if re.match(r"\.grabbit|2", p.name)], [])

    def test_the_advice_is_for_a_page_and_not_for_a_post(self):
        links = [f"https://a.example.com/{n}.png" for n in range(3)]
        for came, code, reason, said in ((0, 418, "failed", "Could not download the pictures. Try one at a time."),
                                         (0, 401, "login", "Could not download the pictures. Try one at a time."),  # The login isn't used here.
                                         (0, 404, "missing", "Could not download the pictures. Try one at a time."),
                                         (0, 429, "ratelimit", "The site is limiting requests. Try again in a few minutes."),
                                         (2, 429, "partial", " 1 didn't come through. The site is limiting requests. Try again in a few minutes."),
                                         (3, 429, "partial", " 1 didn't come through. The site is limiting requests. Try again in a few minutes.")):
            self.files.update({link: self.picture(link.encode()) for link in links[:min(came, 2)]})
            with self.subTest(came=came, code=code), mock.patch.object(save, "fetch_pictures", lambda *args, code=code: (
                    self.fetch(*args)[0], f"curl: (56) The requested URL returned error: {code}")):
                answer = self.grab(*links)
                self.assertEqual(answer["reason"], reason)
                self.assertTrue(answer["message"].endswith(said), answer["message"])

    def test_pictures_there_was_no_room_to_convert(self):
        """Nobody was told, and the next time they were here already."""
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (folder / "a.png").write_bytes(drawing(320, 240))
        subprocess.run(["/usr/bin/sips", "-s", "format", "avif", str(folder / "a.png"), "--out", str(folder / "a.avif")], capture_output=True)
        if not (folder / "a.avif").exists():
            self.skipTest("this Mac can't make AVIF")
        a, b, c = (f"https://example.com/{x}.avif" for x in "abc")
        self.files = {a: (folder / "a.avif").read_bytes(), b: self.picture(b"b")}
        names = lambda out: [Path(f).name for f in out["files"]]
        room = save.shutil.disk_usage("/")
        tight = mock.patch.object(save.shutil, "disk_usage", return_value=room._replace(free=5 << 20))
        with tight, mock.patch.object(save, "everyday_pictures", return_value={}):
            out = self.grab(a, b)
            self.assertEqual((names(out), out["reason"]), (["001_a.avif", "002_b.png"], "original"))
            self.assertIn("There wasn't room on the disk to convert everything. Free up some space, and save the page again.", out["message"])
            out = self.grab(a, b)
            self.assertEqual((names(out), out["reason"]), (["001_a.avif", "002_b.png"], "original"))
            self.assertRegex(out["message"], "^Already in .* There wasn't room on the disk to convert everything.")
        old = (Path(out["files"][0]), save.fingerprint(folder / "a.avif"))
        out = self.grab(a, b)
        self.assertEqual((names(out), out["reason"], [Path(f).name for f in out["picked"]]), (["001_a.jpg", "002_b.png"], None, ["001_a.jpg", "002_b.png"]))
        self.assertIn("Converted 1 picture in ", out["message"])
        self.assertEqual((old[0].exists(), save.mime_type(Path(out["files"][0]))), (False, "image/jpeg"))
        self.assertEqual(save.note(Path(out["files"][0]), "-p", name=save.ORIGINAL), old[1])
        # It is known by what it was, also when there is more on the page.
        self.assertEqual(self.grab(a, b)["reason"], "already")
        self.files[c] = self.picture(b"c")
        out = self.grab(a, c)
        self.assertEqual((names(out), [Path(f).name for f in out["picked"]]), (["001_a.jpg", "002_b.png", "003_c.png"], ["001_a.jpg", "003_c.png"]))

    def test_a_camera_among_them_does_not_hold_up_the_rest(self):
        """It sends one picture after the other for as long as someone looks. After three hours, nothing was saved."""
        real, name = save.downloader, lambda tmp, n: shlex.quote(f"{tmp}/{n}")

        def curl(cmd, tmp, out, errors):
            return real(["/bin/sh", "-c", f"echo x > {name(tmp, 0)}; echo 0 {name(tmp, 0)} >&2; printf '\\r\\n--x\\r\\nContent-Type: image/jpeg' > {name(tmp, 1)}; sleep 30"], tmp, out, errors)

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(save, "downloader", curl):
            began = time.monotonic()
            came, _ = FETCH({"0": "https://a.example.com/1.jpg", "1": "https://b.example.com/live.mjpg"}, None, tmp, 0, 2)
        self.assertEqual(came, ["0"])
        self.assertLess(time.monotonic() - began, 5)

    def test_the_folder_does_not_look_like_a_program(self):
        """Finder takes one that ends in .app for a program that is broken, as the address of many sites does."""
        link = "https://a.example.com/1.png"
        self.files = {link: self.picture(b"1")}
        for page, title, name in (("https://birds.vercel.app/", "", "birds.vercel_app"), ("https://birds.vercel.app/a", "\u9ce5", "birds.vercel_app_2"),
                                  ("https://www.example.com/", "Birds.photoslibrary", "example.com_Birds_photoslibrary")):
            self.assertEqual(Path(self.grab(link, page=page, title=title)["files"][0]).parent.name, f"{save.day()}_{name}")

    def test_no_empty_folder_is_left(self):
        self.files = {"https://a.example.com/dot.png": self.picture(b"1", width=8)}
        for links in (["https://a.example.com/gone.png"], ["https://a.example.com/dot.png"]):
            self.assertFalse(self.grab(*links)["ok"])
            self.assertEqual(list(self.root.iterdir()), [])

    def test_a_full_disk_is_said(self):
        self.files = {"https://a.example.com/1.png": self.picture(b"1")}
        with mock.patch.object(save, "fetch_pictures", lambda *a: (self.fetch(*a)[0], "curl: (23) Failure writing output to destination, passed 1370 returned 0")):
            self.assertIn("1 didn't come through. There isn't room", self.grab("https://a.example.com/1.png", "https://a.example.com/2.png")["message"])

    def test_all_in_one_folder_in_order(self):
        a, b = "https://example.com/a.png", "https://example.com/b.png"
        self.files = {a: self.picture(b"a"), b: self.picture(b"b")}
        out = self.grab(a, b)
        self.assertTrue(out["ok"], out)
        folder = f"{save.day()}_example.com_Birds"
        self.assertEqual([Path(f).relative_to(self.root).as_posix() for f in out["files"]],
                         [f"{folder}/001_a.png", f"{folder}/002_b.png"])
        self.assertEqual(out["message"], f"Saved 2 pictures from example.com to Grabs/{folder}")
        self.assertEqual([p.name for p in self.root.iterdir()], [folder])
        # Again, with one more further down the page: only that one is new.
        self.assertEqual(self.grab(a, b)["reason"], "already")
        c = "https://example.com/c.png"
        self.files[c] = self.picture(b"c")
        out = self.grab(a, b, c)
        self.assertIn("Saved 1 more picture from", out["message"])
        self.assertEqual([Path(f).name for f in out["files"]], ["001_a.png", "002_b.png", "003_c.png"])
        self.assertEqual(out["picked"], out["files"])
        # The one that copies takes those that were picked, wherever they were already, and not all from that page.
        for some, reason in (((c, a), "already"), ((b,), "already")):
            again = self.grab(*some)
            self.assertEqual((again["reason"], len(again["files"])), (reason, 3))
            self.assertEqual([Path(f).name[4:] for f in again["picked"]], [Path(x).name for x in some])
        d = "https://example.com/d.svg"
        self.files[d] = b'<svg xmlns="http://www.w3.org/2000/svg" width="90" height="90"><path d="M0 0h90v90z"/></svg>'
        self.assertEqual(Path(self.grab(a, b, c, d)["files"][-1]).name, "004_d.svg")
        # Another page of the same name gets its own folder.
        out = self.grab(a, page="https://www.example.com/other")
        self.assertEqual(Path(out["files"][0]).parent.name, folder + "_2")

    def test_falls_back_and_says_what_is_missing(self):
        full, thumb = "https://example.com/full", "https://example.com/thumb.png"
        self.files = {full: b"<html>a page about it</html>", thumb: self.picture(b"t")}
        out = self.grab(full + "#" + thumb, "https://example.com/gone.png")
        self.assertEqual(self.asked, [[full, "https://example.com/gone.png"], [thumb]])
        self.assertEqual((out["ok"], out["reason"], len(out["files"])), (True, "partial", 1))
        self.assertIn("1 didn't come through", out["message"])

    def test_leaves_out_doubles_dots_and_the_local_network(self):
        links = [f"https://example.com/{n}.png" for n in "abc"]
        self.files = {links[0]: self.picture(b"same"), links[1]: self.picture(b"same"), links[2]: self.picture(b"", 1)}
        out = self.grab(*links, "https://router.local/x.png", "file:///etc/passwd", "http://example.com/d.png")
        self.assertEqual(len(out["files"]), 1)
        self.assertIsNone(out["reason"])
        self.assertEqual(self.asked, [links])

    def test_one_odd_address_does_not_stop_the_rest(self):
        links = ["https://example.com/a.png", "https://example.com/show?src=https://[domain]/b.png"]
        self.files = {link: self.picture(link.encode()) for link in links}
        out = self.grab(links[0], "https://[domain]/c.png", links[1], "https://[domain]/d#https://[domain]/d.png")
        self.assertEqual((out["ok"], out["reason"], len(out["files"])), (True, None, 2), out)

    def test_what_the_page_says_goes_in_and_the_same_page_again_is_known(self):
        a, b = "https://example.com/a.png", "https://example.com/b.png"
        self.files = {a: self.picture(b"a"), b: self.picture(b"b")}
        entries = [a + "##&grabbit-credit=Foto%3A%20Kari%20Nordmann%20%2F%20NTB", b]
        out = self.grab(*entries)
        first, second = (Path(f).read_bytes() for f in out["files"])
        self.assertIn(b"Kari Nordmann", first)
        self.assertNotIn(b"Kari Nordmann", second)
        self.assertIn(b"https://www.example.com/birds</dc:source>", second)
        again = self.grab(*entries)
        self.assertEqual((again["reason"], len(again["files"])), ("already", 2))

    def test_wikimedia_gives_its_copies(self):
        base = "https://upload.wikimedia.org/wikipedia/commons"
        self.assertEqual(save.page_links(["https://en.wikipedia.org/wiki/File:A.jpg#" + base + "/thumb/a/ab/A.jpg/1920px-A.jpg?utm=1",
                                          base + "/thumb/a/ac/B.svg/500px-B.svg.png", "https://example.com/a[1].jpg"]),
                         [[base + "/thumb/a/ab/A.jpg/1920px-A.jpg?utm=1"],
                          [base + "/a/ac/B.svg", base + "/thumb/a/ac/B.svg/500px-B.svg.png"], ["https://example.com/a[1].jpg"]])

    def test_a_guess_is_tried_on_three_before_all(self):
        page = [f"https://a.example.com/{n}.png?w=240" for n in range(6)] + [f"https://b.example.com/{n}.png?w=240" for n in range(6)]
        for n, link in enumerate(page):
            self.files[link] = drawing(240, 160, seed=n + 1)
            if n < 6:  # The other server only has what the page shows.
                self.files[link.split("?")[0]] = drawing(480, 320, seed=n + 1)
        out = self.grab(*page)
        self.assertTrue(out["ok"], out)
        self.assertEqual(sorted(save.picture_sizes([Path(f) for f in out["files"]]).values()), [[240, 160]] * 6 + [[480, 320]] * 6)
        self.assertEqual([Path(f).name for f in out["files"]][:7:3], ["001_0.png", "004_3.png", "007_0.png"])
        both = lambda *links: [x for link in links for x in (link.split("?")[0], link)]
        self.assertEqual(self.asked, [both(page[0], page[3], page[5], page[6], page[9], page[11]), both(page[1], page[2], page[4]),
                                      [page[7], page[8], page[10]]])
        self.assertEqual([p.name for p in self.root.iterdir()], [Path(out["files"][0]).parent.name])

    def test_nothing_to_save_leaves_nothing_behind(self):
        for links in ([], ["https://example.com/gone.png"]):
            self.assertFalse(self.grab(*links)["ok"])
        for data in (b"", b"[]", b"https://example.com/a.png", b'{"page": "x"}'):
            self.assertEqual(save.main("page", data)["reason"], "invalid")
        self.assertEqual(list(self.root.iterdir()), [])

    def test_a_file_to_work_in_is_no_picture_of_the_page(self):
        """The small picture that leads to it is. A page can have a PDF behind every drawing."""
        small, other = "https://example.com/small.png", "https://example.com/other.png"
        self.files = {small: self.picture(b"a"), "https://example.com/work.psd": ToWorkIn.FILES["psd"], other: ToWorkIn.FILES["pdf"],
                      "https://example.com/psd.png": ToWorkIn.FILES["psd"], "https://example.com/work.pdf": ToWorkIn.FILES["pdf"]}
        with mock.patch.object(save, "load_config", AS_IT_CAME):
            out = self.grab("https://example.com/work.psd#" + small, "https://example.com/work.pdf#" + small, other, "https://example.com/psd.png")
        self.assertEqual(([Path(f).read_bytes() for f in out["files"]], out["reason"]), ([self.files[small]], "partial"), out)

    def test_a_picture_that_stops_in_the_middle(self):
        links = [f"https://example.com/{n}.png" for n in range(3)]
        self.files = {link: grain(n) for n, link in enumerate(links)}
        self.files[links[1]] = self.files[links[1]][:20_000]
        out = self.grab(*links)
        self.assertEqual((len(out["files"]), out["reason"], out["message"][-24:]), (3, "partial", ". 1 stops in the middle."))

    def test_a_link_never_becomes_a_whole_page(self):
        asked = json.dumps({"page": "https://example.com", "title": "", "links": ["https://example.com/a.png"] * 2})
        with mock.patch.object(save, "save_page", side_effect=AssertionError), \
                mock.patch.object(save, "save_post", return_value={"ok": True}) as one:
            save.main("url", b"https://example.com/a.png")
            save.main("url", asked.encode())
        self.assertEqual([c.args for c in one.call_args_list], [("https://example.com/a.png",)])


if __name__ == "__main__":
    unittest.main()
