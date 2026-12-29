"""Nothing a page asks for may reach this Mac or the local network, whichever program fetches it.
yt-dlp and gallery-dl are only here when the tests run with the Python inside Grabbit, or with GRABBIT_VENDOR."""
import http.server
import importlib.util
import itertools
import os
import re
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("save_guard", ROOT / "save.py")
save = importlib.util.module_from_spec(spec)
spec.loader.exec_module(save)
guard = save.guard

# The tools inside an installed Grabbit. Its firewall rules are for that copy.
APP = Path.home() / "Applications/Grabbit.app/Contents/Resources"
VENDOR = Path(os.environ.get("GRABBIT_VENDOR") or APP / "vendor")
TOOLS = (VENDOR / "yt_dlp").is_dir() and sys.version_info >= (3, 11)
FFMPEG = APP / "bin/ffmpeg"
PIECE = b"\x47" + b"\0" * 187  # What starts a piece of a stream.


class Site(http.server.BaseHTTPRequestHandler):
    """Answers with the pages of its server. As a proxy it is asked for whole addresses, and answers for them all."""
    protocol_version = "HTTP/1.1"

    def do_GET(self):
        self.server.asked.append(self.path)
        if self.path.endswith("?slow"):
            time.sleep(.5)
        kind, body = self.server.pages.get(re.sub(r"^http://[^/]+", "", self.path), ("", b""))
        self.send_response(302 if kind == "to" else 200 if kind else 404)
        if kind == "to":
            self.send_header("Location", body.decode())
        self.send_header("Content-Type", kind or "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command == "GET":
            self.wfile.write(body)

    do_HEAD = do_GET

    def log_message(self, *args):
        pass


class Guarded(unittest.TestCase):
    def site(self, pages=None, certificate=None):
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
        server.daemon_threads = True
        server.handle_error = lambda *args: None  # Whoever is refused hangs up.
        server.pages, server.asked, server.port = pages or {}, [], server.server_address[1]
        if certificate:
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(certificate)
            server.socket = context.wrap_socket(server.socket, server_side=True)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server

    def certificate(self, name):
        key, cert, both = (self.folder / f"{name}.{kind}" for kind in ("key", "crt", "pem"))
        subprocess.run(["/usr/bin/openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", f"/CN={name}",
                        "-addext", f"subjectAltName=DNS:{name}", "-keyout", str(key), "-out", str(cert)], check=True, capture_output=True)
        both.write_bytes(key.read_bytes() + cert.read_bytes())
        return both

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.router = self.site({"/secret.jpg": ("image/jpeg", b"\xff\xd8secret"), "/piece.ts": ("video/mp2t", PIECE * 50)})
        self.inside = f"http://127.0.0.1:{self.router.port}"


class Addresses(unittest.TestCase):
    def test_local(self):
        for address in ("127.0.0.1", "127.9.9.9", "10.1.2.3", "172.16.0.1", "192.168.1.1", "169.254.1.1", "0.0.0.0", "::1", "::",
                        "fe80::1%en0", "fd00::1", "::ffff:192.168.1.1", "64:ff9b::192.168.1.1", "64:ff9b::7f00:1"):
            self.assertTrue(guard.local_network(address), address)

    def test_what_vpns_and_ipv6_only_networks_use(self):
        for address in ("1.1.1.1", "100.100.1.1", "198.18.0.7", "2606:4700::1111", "64:ff9b::1.1.1.1", "::ffff:1.1.1.1", "172.32.0.1"):
            self.assertIsNone(guard.local_network(address), address)

    def translating(self, *addresses):
        guard.translated.cache_clear()
        self.addCleanup(guard.translated.cache_clear)
        found = [(0, 0, 0, "", (a, 443)) for a in addresses]
        patch = mock.patch.object(guard, "look_up", return_value=found)
        patch.start()
        self.addCleanup(patch.stop)

    def test_a_network_that_gives_public_names_local_addresses(self):
        self.translating("10.9.9.9")
        guard.check("10.1.2.3", by_name=True)
        for address, by_name in (("10.1.2.3", False), ("192.168.1.1", True), ("127.0.0.1", True)):
            with self.assertRaises(ConnectionRefusedError):
                guard.check(address, by_name)

    def test_a_filter_that_blocks_the_name_opens_nothing(self):
        self.translating("0.0.0.0")
        with self.assertRaises(ConnectionRefusedError) as caught:
            guard.check("0.0.0.0", by_name=True)
        self.assertEqual(save.explain([str(caught.exception)], [])[0], "network")  # As before.

    def test_ipv6_that_goes_nowhere(self):
        """Some VPNs take it and never answer. Only the first address waits for that, and not for as long as for an answer."""
        code = ("import socket, sys\n"
                "def connect(self, address):\n"
                "    print(self.family.name, address[0], self.gettimeout())\n"
                "    if self.family == socket.AF_INET6: raise socket.timeout('timed out')\n"
                "socket.socket.connect = connect\n"
                "space = {}; exec(open(sys.argv[1]).read(), space)\n"
                "six = lambda number: (socket.AF_INET6, 1, 6, '', (f'2001:4860::{number}', 443, 0, 0))\n"
                "space['look_up'] = lambda host, *_: [six(3)] if host == 'only.six' else [six(1), six(2), (socket.AF_INET, 1, 6, '', ('8.8.8.8', 443))]\n"
                "space['install']()\n"
                "print('still', socket.create_connection(('one.example', 443), 12).gettimeout())\n"
                "socket.create_connection(('two.example', 443), 12)\n"
                "try: socket.create_connection(('only.six', 443), 12)\n"
                "except socket.timeout: print('gives up')\n")
        run = subprocess.run([sys.executable, "-IB", "-c", code, str(ROOT / "guard.py")], capture_output=True, text=True, timeout=20)
        self.assertEqual(run.stdout.splitlines(), [
            "AF_INET6 2001:4860::1 3.0", "AF_INET6 2001:4860::2 0.3", "AF_INET 8.8.8.8 12.0", "still 12.0",
            "AF_INET 8.8.8.8 12.0",
            "AF_INET6 2001:4860::3 12.0", "gives up"], run.stderr)

    def test_what_is_said(self):
        with self.assertRaises(ConnectionRefusedError) as caught:
            guard.check("192.168.1.1", by_name=False)
        self.assertEqual(save.explain([f"ERROR: Unable to download webpage: {caught.exception}"], [])[0], "local")


class Curl(Guarded):
    def test_a_site_that_sends_curl_on_to_the_local_network(self):
        """Nothing in Grabbit looks at each step for curl. What it is told does the same: only https, and only with
        a certificate for that name."""
        secure = self.site(self.router.pages, self.certificate("router.example"))
        to = {"/http.jpg": self.inside, "/name.jpg": f"http://localhost:{self.router.port}", "/https.jpg": f"https://127.0.0.1:{secure.port}"}
        cert = self.certificate("site.example")
        public = self.site({**{path: ("to", f"{where}/secret.jpg".encode()) for path, where in to.items()},
                            "/web.jpg": ("to", b"https://site.example/real.jpg"), "/real.jpg": ("image/jpeg", b"\xff\xd8public")}, cert)

        def fetch(path):
            # The site is on this Mac too, but curl only knows it by its name.
            cmd = save.file_command("https://site.example" + path, "https://site.example/page", self.folder / "out")
            cmd[2:2] = ["--cacert", str(cert.with_suffix(".crt")), "--connect-to", f"site.example:443:127.0.0.1:{public.port}"]
            return subprocess.run(cmd, capture_output=True, text=True, timeout=20)

        run = fetch("/web.jpg")
        self.assertEqual((run.returncode, run.stderr), (0, ""))
        self.assertEqual((self.folder / "out").read_bytes(), b"\xff\xd8public")
        (self.folder / "out").unlink()
        for path in to:
            with self.subTest(path):
                self.assertNotEqual(fetch(path).returncode, 0)
                self.assertIn(path, public.asked)
                self.assertEqual(self.router.asked + secure.asked, [])
                self.assertFalse((self.folder / "out").exists())

    def test_every_curl_in_save_py_is_told_so(self):
        text = (ROOT / "save.py").read_text()
        for at in [m.start() for m in re.finditer(r'"/usr/bin/curl", "-q"', text)]:
            call = text[at:at + 700]
            follows = re.search(r'"-\w*L\w*"', call[:120])
            with self.subTest(call[:80]):
                self.assertTrue("WEB_ONLY" in call or "as_browser(" in call or '"--proto", "=https"' in call or not follows)


class Filter(Guarded):
    """The proxy ffmpeg goes through. curl speaks the same way to one."""
    def curl(self, *links):
        return subprocess.run(["/usr/bin/curl", "-q", "-fsS", *links], env={"http_proxy": guard.proxy(), "https_proxy": guard.proxy()},
                              capture_output=True, timeout=20)

    def test_the_local_network(self):
        for link in (self.inside + "/secret.jpg", f"http://localhost:{self.router.port}/secret.jpg", self.inside.replace("http", "https") + "/"):
            with self.subTest(link):
                self.assertNotEqual(self.curl(link).returncode, 0)
                self.assertEqual(self.router.asked, [])

    def test_the_web(self):
        other = self.site({"/b": ("text/plain", b"b")})
        with mock.patch.object(guard, "check"):  # The local servers stand in for some on the web.
            # The second must not be asked on the first one's connection.
            out = self.curl(self.inside + "/secret.jpg", f"http://127.0.0.1:{other.port}/b", self.inside + "/secret.jpg").stdout
        self.assertEqual(out, b"\xff\xd8secretb\xff\xd8secret")
        self.assertEqual(other.asked, ["/b"])  # As a server is asked, not as a proxy.


@unittest.skipUnless(TOOLS, "needs yt-dlp and gallery-dl")
class Downloaders(Guarded):
    """The first site is on the web, seen from the downloaders: a proxy answers for it. That proxy is on this Mac, as
    they often are, so these also show that one still works."""
    def setUp(self):
        super().setUp()
        lists = "#EXTM3U\n#EXT-X-TARGETDURATION:4\n%s#EXTINF:4,\n%s/piece.ts\n#EXT-X-ENDLIST\n"
        self.web = self.site({
            "/to.mp4": ("to", (self.inside + "/secret.jpg").encode()),
            "/list.m3u8": ("application/vnd.apple.mpegurl", (lists % ("", self.inside)).encode()),
            "/good.m3u8": ("application/vnd.apple.mpegurl", (lists % ("", "http://8.8.8.8")).encode()),
            "/piece.ts": ("video/mp2t", PIECE * 50),
            "/picture.jpg": ("image/jpeg", b"\xff\xd8public"),
            "/to.jpg": ("to", (self.inside + "/secret.jpg").encode()),
        })

    def run_one(self, package, *args, no_proxy="127.0.0.1", **more):
        env = {"PATH": "/usr/bin:/bin", "HOME": str(self.folder), "http_proxy": f"http://127.0.0.1:{self.web.port}", "no_proxy": no_proxy, **more}
        return subprocess.run(save.package_in(VENDOR, package) + list(args), cwd=self.folder, env=env, capture_output=True, text=True, timeout=60)

    def ytdlp(self, link, *args, **more):
        return self.run_one("yt_dlp", "--ignore-config", "-R", "0", "--fragment-retries", "0", "--abort-on-unavailable-fragments",
                            "-o", "v.%(ext)s", *args, link, **more)

    def gallery(self, link, **more):
        return self.run_one("gallery_dl", "--config-ignore", "-R", "0", "-D", str(self.folder / "g"), link, **more)

    def refused(self, run):
        self.assertEqual(self.router.asked, [])
        self.assertIn(guard.REFUSED, run.stdout + run.stderr)
        self.assertNotEqual(run.returncode, 0)

    def test_ytdlp(self):
        for link in (self.inside + "/secret.jpg", f"http://localhost:{self.router.port}/secret.jpg",
                     "http://8.8.8.8/to.mp4", "http://8.8.8.8/list.m3u8"):
            with self.subTest(link):
                self.refused(self.ytdlp(link, no_proxy="127.0.0.1,localhost"))

    def test_ytdlp_through_a_proxy(self):
        for link in (self.inside + "/secret.jpg", "http://8.8.8.8/to.mp4", "http://8.8.8.8/list.m3u8"):
            with self.subTest(link):
                self.refused(self.ytdlp(link, no_proxy=""))
        self.assertFalse([x for x in self.web.asked if "127.0.0.1" in x])

    def test_gallery_dl(self):
        for link, no_proxy in ((self.inside + "/secret.jpg", "127.0.0.1"), ("http://8.8.8.8/to.jpg", "127.0.0.1"),
                               (self.inside + "/secret.jpg", ""), ("http://8.8.8.8/to.jpg", "")):
            with self.subTest(link, no_proxy=no_proxy):
                self.refused(self.gallery(link, no_proxy=no_proxy))

    def test_a_proxy_that_is_somewhere_else_each_time(self):
        code = ("import socket, sys; space = {}; exec(open(sys.argv[1]).read(), space); turns = iter(('127.0.0.1', *['10.9.9.9'] * 9)); "
                "space['look_up'] = lambda host, port, *_: [(2, 1, 6, '', (next(turns) if host.lower() == 'proxy.office' else '8.8.8.8' if host == 'www.apple.com' else '127.0.0.1', port))]; "
                "space['install'](); socket.create_connection((sys.argv[2], int(sys.argv[3])), 5)")
        inside = self.site()
        for host, port, let_through in (("Proxy.office", self.web.port, True), ("Proxy.office", inside.port, False), ("other.example", inside.port, False)):
            run = subprocess.run([sys.executable, "-IB", "-c", code, str(ROOT / "guard.py"), host, str(port)], capture_output=True, text=True,
                                 env={"https_proxy": f"http://Proxy.office:{self.web.port}"}, timeout=20)
            with self.subTest(host, port=port):
                self.assertEqual(guard.REFUSED not in run.stderr, let_through, run.stderr)

    def test_the_web_still_works(self):
        self.assertEqual(self.ytdlp("http://8.8.8.8/good.m3u8", "--fixup", "never").returncode, 0)
        self.assertEqual((self.folder / "v.mp4").read_bytes(), PIECE * 50)
        self.assertEqual(self.gallery("http://8.8.8.8/picture.jpg").returncode, 0)
        self.assertEqual([p.read_bytes() for p in (self.folder / "g").glob("*")], [b"\xff\xd8public"])

    def test_a_page_without_quotes_and_with_an_odd_letter(self):
        """yt-dlp took the title for a part of what the page is written in, and stopped."""
        for charset, title in (("utf-8", "Blåbær 👋"), ("iso-8859-1", "Blåbær"), ('"utf-8"', "Blåbær 👋")):
            page = f"<!doctype html><meta charset={charset}><title>{title}</title><video src='http://8.8.8.8/film.mp4'></video>"
            self.web.pages.update({"/page": ("text/html", page.encode(charset.strip('"'))), "/film.mp4": ("video/mp4", PIECE * 50)})
            with self.subTest(charset):
                run = self.ytdlp("http://8.8.8.8/page", "--print", "%(title)s")
                self.assertEqual((run.returncode, run.stdout.strip()), (0, title + " (1)"), run.stderr)  # It counts them.

    def test_a_list_that_begins_with_a_mark(self):
        """Format, where many photographers have their page, begins its lists with a BOM. yt-dlp then saw no list there."""
        self.web.pages["/marked.m3u8"] = "application/x-mpegURL", b"\xef\xbb\xbf" + self.web.pages["/good.m3u8"][1]
        run = self.ytdlp("http://8.8.8.8/marked.m3u8", "--fixup", "never")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual((self.folder / "v.mp4").read_bytes(), PIECE * 50)

    def test_locked_pieces(self):
        """Films locked with an ordinary key. macOS unlocks them, so that ffmpeg isn't needed (here there is none)."""
        film, key = PIECE * 500, bytes(range(16))
        def locked(path, iv, where="http://8.8.8.8/key", tag="", film=film, more=()):
            piece = subprocess.run(["/usr/bin/openssl", "enc", "-aes-128-cbc", "-K", key.hex(), "-iv", iv.hex(), *more], input=film, capture_output=True).stdout
            self.web.pages[f"/{path}.ts"] = "video/mp2t", piece
            self.web.pages[f"/{path}.m3u8"] = "application/vnd.apple.mpegurl", (
                f'#EXTM3U\n#EXT-X-TARGETDURATION:4\n#EXT-X-KEY:METHOD=AES-128,URI="{where}"{tag}\n'
                f"#EXTINF:4,\nhttp://8.8.8.8/{path}.ts\n#EXTINF:4,\nhttp://8.8.8.8/piece.ts\n#EXT-X-ENDLIST\n".replace(
                    "#EXTINF:4,\nhttp://8.8.8.8/piece", "#EXT-X-KEY:METHOD=NONE\n#EXTINF:4,\nhttp://8.8.8.8/piece")).encode()
        self.web.pages.update({"/key": ("application/octet-stream", key), "/page": ("text/html", b"<html>Log in</html>")})
        locked("numbered", bytes(16))
        locked("given", b"\7" * 16, tag=",IV=0x" + "07" * 16)
        for path in ("numbered", "given"):
            with self.subTest(path):
                run = self.ytdlp(f"http://8.8.8.8/{path}.m3u8", "--fixup", "never")
                self.assertEqual((run.returncode, (self.folder / "v.mp4").read_bytes()), (0, film + PIECE * 50), run.stderr)
                (self.folder / "v.mp4").unlink()
        locked("longer", bytes(16))
        self.web.pages["/longer.ts"] = "video/mp2t", self.web.pages["/longer.ts"][1] + b"\r\n"
        self.assertEqual(self.ytdlp("http://8.8.8.8/longer.m3u8", "--fixup", "never").returncode, 0)
        self.assertEqual((self.folder / "v.mp4").read_bytes(), film + PIECE * 50)
        (self.folder / "v.mp4").unlink()
        # Not filled in at the end, as a few do. It comes whole.
        for start, end in (b"G", b"a"), (b"ID3", b"\0"), (b"\xff\xf1", b"a"), (b"\0\0", b"\0"), (b"G", b"\x10"):
            with self.subTest(start=start):
                whole = start + bytes(range(256)) * 9 + end * (16 - len(start))
                locked("bare", bytes(16), film=whole, more=["-nopad"])
                run = self.ytdlp("http://8.8.8.8/bare.m3u8", "--fixup", "never")
                self.assertEqual((run.returncode, (self.folder / "v.mp4").read_bytes()), (0, whole + PIECE * 50), run.stderr)
                (self.folder / "v.mp4").unlink()
        self.web.pages["/another"] = "application/octet-stream", b"another key here"
        for where in ("page", "another"):
            locked("wrong", bytes(16), "http://8.8.8.8/" + where)
            self.assertNotEqual(self.ytdlp("http://8.8.8.8/wrong.m3u8", "--fixup", "never").returncode, 0, where)
            self.assertFalse((self.folder / "v.mp4").exists())
        locked("inside", bytes(16), self.inside + "/key")
        self.refused(self.ytdlp("http://8.8.8.8/inside.m3u8", "--fixup", "never"))

    def test_a_piece_that_does_not_come(self):
        """yt-dlp stops, and goes on from there without it. Here it knows that one is missing before the first has come."""
        pieces, key = [PIECE * 9 + b"%d" % i for i in range(40)], bytes(range(16))
        names = [f"/{i}.ts" + "?slow" * (i == 0) for i in range(40)]
        lines = "".join(f"#EXTINF:4,\nhttp://8.8.8.8{x}\n" for x in names) + "#EXT-X-ENDLIST\n"
        # Some servers say so, and others send a page about it, or the front page, and call that fine.
        for lock, gone in itertools.product(("", '#EXT-X-MEDIA-SEQUENCE:3\n#EXT-X-KEY:METHOD=AES-128,URI="http://8.8.8.8/key"\n'),
                                            (("", b""), ("text/html", b"\n<!DOCTYPE html><title>Not here</title>"))):
            sent = pieces if not lock else [subprocess.run(  # Which number a piece has is part of the lock.
                ["/usr/bin/openssl", "enc", "-aes-128-cbc", "-K", key.hex(), "-iv", (i + 3).to_bytes(16, "big").hex()],
                input=x, capture_output=True).stdout for i, x in enumerate(pieces)]
            self.web.pages.update({x: ("video/mp2t", y) for x, y in zip(names, sent)})
            self.web.pages.update({"/key": ("application/octet-stream", key), "/20.ts": gone, "/film.m3u8": (
                "application/vnd.apple.mpegurl", f"#EXTM3U\n#EXT-X-TARGETDURATION:4\n{lock}{lines}".encode())})
            cmd = ["--ignore-config", "-R", "0", "--fragment-retries", "0", "--concurrent-fragments", "8", "--fixup", "never",
                   "-o", "v.%(ext)s", save.WHOLE, "http://8.8.8.8/film.m3u8"]
            with self.subTest(lock=lock, gone=gone):
                run = self.run_one("yt_dlp", *cmd)
                self.assertRegex(run.stderr, save.LOST_PIECE)
                run = self.run_one("yt_dlp", *save.without_it(cmd, run.stderr))
                self.assertIn(save.GAP, run.stdout, run.stderr)
                self.assertEqual((self.folder / "v.mp4").read_bytes(), b"".join(pieces[:20] + pieces[21:]))
                (self.folder / "v.mp4").unlink()

    def test_a_later_ytdlp_that_counts_in_another_way(self):
        class Pieces:
            def _start_frag_download(self, note, info, again):
                return note, again

            def download_and_append_fragments(self, note, pieces, info):
                return [x["number"] for x in pieces]
        class List(Pieces):
            pass
        fakes = {"yt_dlp": {}, "yt_dlp.downloader": {}, "yt_dlp.downloader.fragment": {"FragmentFD": Pieces}, "yt_dlp.downloader.hls": {"HlsFD": List}}
        with mock.patch.dict(sys.modules, {name: mock.Mock(**what) for name, what in fakes.items()}):
            exec(save.GO_ON, {})
        self.assertNotIn("download_and_append_fragments", List.__dict__)
        self.assertNotEqual(Pieces.download_and_append_fragments.__name__, "download_and_append_fragments")  # The patch is on.
        self.assertEqual(List()._start_frag_download({"place": 3}, {}, True), ({"place": 3}, True))
        self.assertEqual(List().download_and_append_fragments({"place": 3}, iter([{"number": 4}, {"number": 5}]), {}), [4, 5])

    @unittest.skipUnless(FFMPEG.is_file(), "needs ffmpeg")
    def test_ffmpeg_checks_certificates(self):
        """It has none of its own to check with, and turned every site away."""
        site = self.site({"/piece.ts": ("video/mp2t", PIECE * 50)}, self.certificate("site.example"))
        code = ("import socket, subprocess, sys, types; space = {}; exec(open(sys.argv[1]).read(), space); space['install'](); "
                "space['check'] = lambda *_: None; "  # Seen from ffmpeg, the site is on the web.
                "space['reach'] = lambda host, port: socket.create_connection(('127.0.0.1', int(sys.argv[2]))); "
                "sys.modules['certifi'] = types.SimpleNamespace(where=lambda: sys.argv[3]); "
                "subprocess.Popen([sys.argv[4], '-v', 'error', '-i', 'https://site.example/piece.ts', '-f', 'null', '-'], stdin=subprocess.DEVNULL).wait()")
        for known, asked in (("/etc/ssl/cert.pem", []), (str(self.folder / "site.example.crt"), ["/piece.ts"])):
            run = subprocess.run([sys.executable, "-IB", "-c", code, str(ROOT / "guard.py"), str(site.port), known, str(FFMPEG)],
                                 env={"PATH": "/usr/bin:/bin"}, capture_output=True, text=True, timeout=30)
            with self.subTest(known):
                self.assertEqual("certificate verify failed" in run.stderr, not asked, run.stderr)
                self.assertEqual(site.asked[:1], asked)

    @unittest.skipUnless(FFMPEG.is_file(), "needs ffmpeg")
    def test_ffmpeg_inside_ytdlp(self):
        """The one that fetches a playlist itself. Here on its own, since the list it starts with must be on the web."""
        code = ("import sys, subprocess; space = {}; exec(open(sys.argv[1]).read(), space); space['install'](); "
                "sys.exit(subprocess.Popen(sys.argv[2:], stdin=subprocess.DEVNULL).wait())")
        def ffmpeg(link):
            return subprocess.run([sys.executable, "-IB", "-c", code, str(ROOT / "guard.py"), str(FFMPEG), "-v", "error", "-i", link,
                                   "-c", "copy", "-f", "null", "-"], env={"PATH": "/usr/bin:/bin"}, capture_output=True, text=True, timeout=30)
        for link in (self.inside + "/piece.ts", self.inside.replace("http", "https") + "/piece.ts", self.inside.replace("http", "tcp")):
            with self.subTest(link):
                self.assertNotEqual(ffmpeg(link).returncode, 0)
                self.assertEqual(self.router.asked, [])

    def test_it_takes_no_time(self):
        code = ("import http.client, subprocess, urllib.request, ipaddress, re, sys, time; a = time.perf_counter(); "
                "space = {}; exec(open(sys.argv[1]).read(), space); space['install'](); print(time.perf_counter() - a)")
        took = min(float(subprocess.run([sys.executable, "-IB", "-c", code, str(ROOT / "guard.py")], capture_output=True, text=True).stdout)
                   for _ in range(5))
        self.assertLess(took, 0.01)


if __name__ == "__main__":
    unittest.main()
