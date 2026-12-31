"""Grabbit's download engine.

Run as `python3 -I save.py <mode>`, with input on stdin and one line of JSON on stdout.

Modes:
  url     stdin is text with one link: a post, a picture or video file, or a page. Downloads it.
  sound   The same, but saves only the sound of a video.
  png     stdin is a PNG. Saves it.
  doctor  Checks the tools Grabbit needs.
  update  Updates the download tools.

Sites are described by the JSON files in sites/. See docs/adding-a-site.md.
"""
import atexit
import base64
import concurrent.futures
import contextlib
import datetime
import email.utils
import errno
import fcntl
import functools
import hashlib
import html
import importlib.util
import itertools
import json
import math
import os
import plistlib
import re
import select
import shlex
import shutil
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import textwrap
import time
import traceback
import unicodedata
import zlib
from contextlib import contextmanager, nullcontext
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, unquote_to_bytes, urljoin, urlsplit

HERE = Path(__file__).resolve().parent
escape = functools.partial(html.escape, quote=False)  # The one in xml.sax brings all of urllib.request with it.
# Keeps the downloaders away from the local network. In a file of its own, since it also runs inside them.
spec = importlib.util.spec_from_file_location("grabbit_guard", HERE / "guard.py")
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)
# GRABBIT_SUPPORT and GRABBIT_FOLDER replace the settings folder and the save folder, for tests
# that must not touch the real ones (scripts/live-check.py).
SUPPORT = Path(os.environ.get("GRABBIT_SUPPORT") or Path.home() / "Library/Application Support/Grabbit")
BUNDLED = (HERE / "python").is_dir()
REINSTALL = "Part of Grabbit is missing or damaged. Download Grabbit again and replace the app."
# The DMG must work the same on a developer's Mac. Only source builds use external tools.
paths = [str(HERE / "bin")]
if not BUNDLED:
    paths = [str(SUPPORT / "bin"), *paths, str(Path.home() / ".local/bin"), "/opt/homebrew/bin", "/usr/local/bin"]
os.environ["PATH"] = ":".join([*paths, "/usr/bin", "/bin"])
# The kinds of film from before mp4, by what `file --mime-type` calls them. QuickTime and Premiere can't open them,
# so they are saved as an mp4.
OLD_FILMS = {"video/ogg": ".ogv", "video/x-msvideo": ".avi", "video/x-ms-asf": ".wmv", "video/mpeg": ".mpg",
             "video/x-flv": ".flv", "video/3gpp": ".3gp", "application/vnd.rn-realmedia": ".rm"}
MEDIA = {".jpg", ".jpeg", ".webp", ".png", ".gif", ".avif", ".heic", ".heif", ".tif", ".tiff", ".svg", ".bmp", ".ico", ".jxl",
         ".mp4", ".webm", ".mov", ".mkv", ".m4v", *OLD_FILMS.values()}
# Only where sound is what was asked for. TikTok gives the music of a picture post, and that is no picture.
SOUND = {".mp3", ".m4a", ".aac", ".wav", ".aif", ".aiff", ".flac", ".ogg", ".opus", ".wma", ".caf", ".mid", ".midi"}
# What someone works in: pictures from Photoshop, cameras and 3D, and drawings from Illustrator. Kept exactly as they come, and
# only when the file itself is what was asked for.
WORK_PICTURES = {".psd", ".psb", ".jp2", ".tga", ".exr", ".dng"}
DOCUMENTS = {".pdf", ".ai", ".eps"}
WORK_FILES = WORK_PICTURES | DOCUMENTS
IDLE_SECONDS = 15
# A downloader that has a page to read first. A connection now and then goes silent, and then there is time for one more.
ANSWER_SECONDS = 12
START_SECONDS = 28
# The app stops an update after 600 s (main.swift), so update() gives up before that.
UPDATE_SECONDS = 540
# YouTube has to fetch the player and run its scripts before writing the first byte.
YOUTUBE_START_SECONDS = 45
# Lines save.py writes on stderr while it works, for the app's menu bar. stdout stays one line of JSON.
PROGRESS = "GRABBIT-PROGRESS"
STAGE = "GRABBIT-STAGE"
HOST_PREFIX = re.compile(r"^(?:www|mobile|old|new|m)\.")


# ---------------------------------------------------------------- configuration

def load_config():
    config = {"folder": "~/Documents/Grabbit", "quality": "compatible", "wholePosts": True}
    try:
        saved = json.loads((SUPPORT / "config.json").read_text())
        config.update(saved if isinstance(saved, dict) else {})
    except (OSError, ValueError):
        pass
    if os.environ.get("GRABBIT_NO_LOGIN") and config.get("cookiesFrom"):  # From a private window. See login_advice().
        config.update(cookiesFrom="", private=True)
    return config


def root_folder():
    folder = os.environ.get("GRABBIT_FOLDER") or load_config().get("folder") or "~/Documents/Grabbit"
    return Path(os.path.expanduser(str(folder)))


ROOT = root_folder()
# Save Sound: the sound of a video, and not the picture. Set by main().
ONLY_SOUND = False


def folder_name(files=()):
    """What messages call the save folder. With the folders above it that tell it apart, when Save To
    holds another one of the same name. files: what it's about, when that can be in folders for each kind."""
    at = list(dict.fromkeys(Path(p).parent for p in files))
    if len(at) > 1 and all(ROOT in (p, *p.parents) for p in at):
        at = []
    if at and at != [ROOT]:
        names = list(dict.fromkeys(folder_name() if p == ROOT else f"{folder_name()}/{p.name}" if p.parent == ROOT else p.name for p in at))
        return " and ".join(filter(None, (", ".join(names[:-1]), names[-1])))
    recent = load_config().get("recentFolders")
    others = {Path(str(f)).parts for f in recent} - {ROOT.parts} if isinstance(recent, list) else ()
    length = 1
    while length < len(ROOT.parts) - 1 and any(o[-length:] == ROOT.parts[-length:] for o in others):
        length += 1
    return "/".join(ROOT.parts[-length:])


# Settings can sort what is saved into these, in the save folder, or into a folder someone chose for one of them.
KINDS = {"pictures": "Pictures", "videos": "Videos", "sounds": "Sounds", "graphics": "Graphics"}


def kind_of(path):
    kind = Path(path).suffix.lower()
    if kind in (".webm", ".mkv") and only_heard(path):
        return "sounds"
    return "graphics" if kind == ".svg" or kind in DOCUMENTS else "sounds" if kind in SOUND else "pictures" if kind in GENERIC_IMAGE else "videos"


def as_folder(path):
    return Path(os.path.expanduser(path)) if isinstance(path, str) and path.startswith(("/", "~")) else None


DRIVE_SECONDS = 20  # A hard disk that sleeps needs up to ten to start.


@functools.cache
def answers(drive):
    """Whether a drive says anything at all, also that it isn't there. One on the network that went away can keep whoever
    asks about it waiting for as long as it likes, and can't be told to stop. So another program asks, and is left behind."""
    quiet = subprocess.DEVNULL
    asking = subprocess.Popen(["/bin/test", "-d", drive], stdin=quiet, stdout=quiet, stderr=quiet, start_new_session=True)
    try:
        asking.wait(DRIVE_SECONDS)
    except subprocess.TimeoutExpired:
        asking.kill()
        return False
    return True


def reachable(folder):
    return folder.parts[:2] != ("/", "Volumes") or answers(str(Path(*folder.parts[:3])))


def chosen_folders():
    """The folders someone chose for a kind: {kind: folder}. Not one on a drive that doesn't answer."""
    own = load_config().get("sortFolders")
    return {kind: folder for kind, path in own.items() if kind in KINDS and (folder := as_folder(path)) and reachable(folder)} if isinstance(own, dict) else {}


def own_folders():
    """All the folders someone chose for a kind, now and before. They can be shared with other save folders."""
    before = load_config().get("sortedBefore")
    return [*chosen_folders().values(), *(folder for path in (before if isinstance(before, list) else []) if (folder := as_folder(path)) and reachable(folder))]


def places():
    """Every folder a file can be in from before, also when it's sorted another way now, or not any more. Each of them
    once: a link, or small letters for large ones, can lead to one that is there already."""
    config, found = load_config(), {}
    if config.get("sort") is not True and not isinstance(config.get("sortedBefore"), list):  # The app writes it the first time someone sorts.
        return [ROOT]
    for folder in [ROOT, *(ROOT / name for name in KINDS.values()), *own_folders()]:
        with contextlib.suppress(OSError):  # Not there now, or in one that is locked.
            if folder.is_dir():
                at = folder.stat()
                found.setdefault((at.st_dev, at.st_ino), folder)
    return list(found.values())


def place_for(kind):
    """Where a new file of this kind goes. A folder someone chose can be on a drive that isn't there, or be one macOS
    keeps Grabbit out of. Then it's the one in the save folder: what has been fetched must end up somewhere."""
    if load_config().get("sort") is not True:
        return ROOT
    if own := chosen_folders().get(kind):
        with contextlib.suppress(OSError), tempfile.TemporaryDirectory(dir=own, prefix=".grabbit-"):
            return next((folder for folder in places() if folder.samefile(own)), own)
    return in_save_folder(kind)


def in_save_folder(kind):
    folder = ROOT / KINDS[kind]
    with contextlib.suppress(OSError):
        folder.mkdir()
    # There can be a file with that name, or a folder that is locked.
    return folder if folder.is_dir() and os.access(folder, os.W_OK | os.X_OK) else ROOT


def day():
    return datetime.date.today().isoformat()


# ---------------------------------------------------------------- site plugins

def load_sites():
    """Bundled sites first, then the user's own in ~/Library/Application Support/Grabbit/sites.
    A user file with the same name replaces the bundled one."""
    files = {}
    for folder in (HERE / "sites", SUPPORT / "sites"):
        if folder.is_dir():
            for path in sorted(folder.glob("*.json")):
                files[path.name] = path
    sites = []
    for name, path in sorted(files.items()):
        try:
            site = json.loads(path.read_text())
            check_site(site)
            sites.append(site)
        except (OSError, ValueError, KeyError, TypeError, AttributeError, re.error):
            print(f"Skipped broken site file {name}", file=sys.stderr)
    return sites


def check_site(site):
    """Raises an error if something every link is compared with is missing or can't be read. One such file would
    otherwise stop them all, also those to other sites."""
    if not isinstance(site["name"] + site["key"], str) or not isinstance(site.get("download", {}), dict):
        raise TypeError
    for rule in site["rules"]:
        re.compile(rule["host"]), re.compile(rule["url"])
        if not isinstance(rule["canonical"] + rule["id"], str):
            raise TypeError
    re.compile(site.get("place", ""))
    for link in [*site.get("short", []), *site.get("many", [])]:
        re.compile(link["host"]), re.compile(link["url"])


SITES = load_sites()


def expand(template, match, host=""):
    """$1..$9 are the regex groups of the match. $0 is the whole matched path, $h the host."""
    template = template.replace("$h", host)
    return re.sub(r"\$(\d)", lambda x: (match.group(int(x[1])) if int(x[1]) else match.string) or "", template)


def safe_name(key):
    """The key becomes part of file names and a glob pattern. A loose rule in someone's own site
    file could put "/", ".." or "*" from the link into it, so only letters, digits, - and _ stay."""
    return re.sub(r"[^\w-]", "_", key)


def parse(url):
    """Returns a dict describing the post, or None if no site recognises the link."""
    u = urlsplit(url)
    if u.scheme != "https" or not u.hostname:
        return None
    host = HOST_PREFIX.sub("", u.hostname.lower())
    for site in SITES:
        for rule in site["rules"]:
            if not re.fullmatch(rule["host"], host):
                continue
            target = u.path + ("?" + u.query if rule.get("query") and u.query else "")
            m = re.fullmatch(rule["url"], target)
            if not m:
                continue
            canonical = expand(rule["canonical"], m, host)
            return {
                "site": site,
                "key": safe_name(rule.get("key", site["key"]) + "_" + expand(rule["id"], m)),
                "source": canonical,
                "video_url": expand(rule["videoUrl"], m) if "videoUrl" in rule else canonical,
                "methods": [rule["method"]] if "method" in rule
                           else site.get("download", {}).get("methods", ["gallery", "video"]),
            }
    return None


def listed(url, field):
    """The site whose file has this link under a field, or None."""
    u = urlsplit(url)
    host = HOST_PREFIX.sub("", (u.hostname or "").lower())
    return next((site for site in SITES for link in site.get(field, [])
                 if re.fullmatch(link["host"], host) and re.fullmatch(link["url"], u.path)), None)


def is_short(url):
    """True for a link that only leads to the post, like the ones the phone apps copy. A site file
    lists them under "short"."""
    return listed(url, "short") is not None


def long_link(url):
    """The post a short link leads to, or the link as it was when that can't be told. Stops at the first
    address a site file knows: the next one can be a page that asks for a login. curl says what it is,
    since Instagram and Facebook send a browser to a page with a script instead."""
    step = url
    for _ in range(4):
        if not is_short(step) and (step == url or parse(step)):
            return step
        try:
            step = subprocess.run(["/usr/bin/curl", "-q", "-s", "--max-time", "10", "--proto", "=https",
                                   "-o", "/dev/null", "-w", "%{redirect_url}", step.partition("#")[0]],
                                  capture_output=True, text=True, timeout=15).stdout.strip()
            host = urlsplit(step).hostname
        except (OSError, subprocess.SubprocessError, ValueError):
            break
        if not step.startswith("https://") or is_local(host):
            break
    return url


def on_tumblr(url):
    """The same post on Tumblr, for a link to a blog there that has an address of its own. The blog's page says what
    Tumblr calls it. The link as it was for all others, and only those that look like one are asked."""
    if (m := re.fullmatch(r"https://[^/?#]+/post/(\d{9,20})(?:/[^?#]*)?(?:\?[^#]*)?", url)) and (
            blog := re.search(r"android-app://com\.tumblr/[^\"'>]*[?&](?:amp;)?blogName=([\w-]+)", read_page(url))):
        return f"https://{blog[1]}.tumblr.com/post/{m[1]}"
    return url


# ---------------------------------------------------------------- any other site

GENERIC_IMAGE = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif", ".heic", ".heif", ".tif", ".tiff", ".svg", ".bmp", ".ico", ".jxl", *WORK_PICTURES}
GENERIC_VIDEO = {".mp4", ".mov", ".webm", ".m4v", ".mpeg", *OLD_FILMS.values()} - {".rm"}
FROM_PAGE = "#grabbit-from="
SHOWN_PICTURE = "&grabbit-image="
IN_FRAME = "&grabbit-frame"  # What the pointer was on is in a frame, and this is that one's page.
EXTRA = "&grabbit-"  # Everything capture.js adds after the page starts like this.
HANDED = "grabbit-link="  # The app adds this to a file the browser fetched: the link Grabbit was turned away from.
AS_SHOWN = "&grabbit-shown"  # Not a file from the site: what the screen showed.
CUT = re.compile(r"&grabbit-cut=(-?\d[\d.]*),(-?\d[\d.]*),(\d[\d.]*),(\d[\d.]*)(?=&|$)")  # Which part of it, from Aside.
# Save Video Frame: how far into the video it is. For a broadcast, the time of the day.
MOMENT = re.compile(r"&grabbit-at=(\d{1,7}(?:\.\d+)?)((?:&grabbit-(?:live|locked|auto|late=\d+\.\d))*)")
# Some servers refuse downloads that don't look like they come from a browser.
USER_AGENT = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
              "(KHTML, like Gecko) Version/18.2 Safari/605.1.15")
# curl follows redirects to http, FTP and more by default. Links from pages may only go to https, also when they are sent
# on: that is what keeps curl away from routers and other things on the local network (see guard.py).
# Some sites (VisitNorway, Pixabay, ArtStation) turn curl away over HTTP/2, and answer it over HTTP/1.1. Of 173
# hosts, none did the opposite. Of 500 others three did, so what is turned away gets another try over HTTP/2.
# And it reads [1-9] and {a,b} in one as many.
WEB_ONLY = ["--globoff", "--proto", "=https", "--http1.1"]
HTTP2_ONLY = re.compile(r"(?:.+\.)?asos(?:-media)?\.com")  # Doesn't say no, but never answers.
# Wikipedia and its kin do the opposite: they turn away a program that calls itself a browser, and one that asks for
# more than about ten pictures in ten seconds. https://wikitech.wikimedia.org/wiki/Robot_policy
WIKIMEDIA = re.compile(r"(?:.+\.)?(?:wikimedia|wikipedia|wiktionary|wikivoyage|wikibooks|wikisource|wikinews|wikiquote|wikidata"
                       r"|mediawiki)\.org")
# Flickr's server for pictures does that too, for those above 1024.
KNOWS_BROWSERS = "live.staticflickr.com"
WIKI_PAGE = re.compile(r"/wiki/[^/:]+:([^/]+)$")  # The page about a picture, only named like a file.
# What `file --mime-type` says, and the extension to save it with.
EXTENSIONS = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/gif": ".gif",
              "image/avif": ".avif", "video/mp4": ".mp4", "video/quicktime": ".mov",
              "video/webm": ".webm", "video/x-m4v": ".m4v", "video/x-matroska": ".mkv",
              "image/heic": ".heic", "image/heif": ".heic", "image/tiff": ".tif", "image/svg+xml": ".svg",
              "image/bmp": ".bmp", "image/x-ms-bmp": ".bmp", "image/vnd.microsoft.icon": ".ico", "image/x-icon": ".ico", "image/jxl": ".jxl",
              "image/vnd.adobe.photoshop": ".psd", "image/jp2": ".jp2", "image/x-tga": ".tga", "image/x-exr": ".exr",
              "image/x-adobe-dng": ".dng", "application/pdf": ".pdf", "application/x-eps": ".eps", "image/x-psb": ".psb",
              "audio/mpeg": ".mp3", "audio/x-m4a": ".m4a", "audio/mp4": ".m4a", "audio/x-hx-aac-adts": ".aac",
              "audio/x-wav": ".wav", "audio/x-aiff": ".aif", "audio/flac": ".flac", "audio/x-flac": ".flac",
              "audio/ogg": ".ogg", "audio/x-ms-wma": ".wma", "audio/x-caf": ".caf", "audio/midi": ".mid", **OLD_FILMS}


def split_page(url):
    """capture.js adds the page a picture was on as #grabbit-from=<page>. Fragments never reach
    servers, so it is only for Grabbit. Returns (the link without it, the page or None)."""
    link, found, page = url.partition(FROM_PAGE)
    page = unquote(page.partition(EXTRA)[0]) if found else ""
    # fullmatch, not match with $: $ also matches before a final newline (%0A), which would end
    # up in the Referer header.
    return link, (page if re.fullmatch(r"https?://\S+", page) else None)


def referrer(page, *links):
    """What a browser tells a server about the page its files are on: the whole address on the page's own site,
    and to others only which site it is. So nobody learns which mail or document a picture was in."""
    site = re.match(r"https?://[^/?#]+", page or "")
    if not site:
        return None
    return page if all(link.startswith(site[0] + "/") for link in links) else site[0] + "/"


def is_local(host):
    """True if the host is this Mac or on the local network, by name, by address, or by what the
    name resolves to. A name that doesn't resolve isn't local: the download fails on its own."""
    host = (host or "").lower().rstrip(".")
    if not host:
        return False
    if host == "localhost" or host.endswith((".localhost", ".local")):
        return True
    found = set()
    try:
        # curl reads 0177.0.0.1 as octal, like inet_aton does. getaddrinfo reads it as decimal.
        found.add(socket.inet_ntoa(socket.inet_aton(host)))
    except (OSError, ValueError):
        pass
    try:
        found |= {info[4][0] for info in socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)}
    except (OSError, UnicodeError, ValueError):
        pass
    return any(map(guard.local_network, found))


def shown_picture(url):
    """The picture that was under the pointer, when it sat in a link to something else. capture.js
    adds it after the page, as &grabbit-image=<link>. None if there is none, or it isn't on the web."""
    picture = unquote(url.partition(FROM_PAGE)[2].partition(SHOWN_PICTURE)[2].partition(EXTRA)[0])
    if not re.fullmatch(r"https://\S+", picture):
        return None
    host = urlsplit(picture).hostname
    return picture if host and not is_local(host) else None


def other_files(url):
    """The other files the video under the pointer can be played from, in other sizes and formats. capture.js adds
    them as &grabbit-file=<link>."""
    links = [unquote(part[5:]) for part in url.partition(FROM_PAGE)[2].split(EXTRA)[1:] if part.startswith("file=")][:6]
    links = [x for x in links if re.fullmatch(r"https://\S+", x)]
    local = {host for host in {urlsplit(x).hostname for x in links} if is_local(host)}
    return [x for x in links if urlsplit(x).hostname not in local]


def sound_name(url, link):
    """What to call a sound, for its file name. capture.js adds what the page calls it as &grabbit-name=<text>. If it
    doesn't say, the file's own name will do, when there are words in it."""
    shown = next((unquote(part[5:]) for part in url.partition(FROM_PAGE)[2].split(EXTRA)[1:] if part.startswith("name=")), "")
    shown, own = (re.sub(r"\W+", " ", re.sub(r"\.(?:mp3|m4a|aac|wav|aiff?|flac|ogg|opus|wma|caf|midi?)$", "", x, flags=re.I)).strip()
                  for x in (shown, unquote(urlsplit(link).path).rsplit("/", 1)[-1].replace("_", " ")))
    if not shown and not re.search(r"[a-z]{3,} [a-z]{3,}", own, re.I):
        return None
    return account_tag(textwrap.shorten(shown or own, 60, placeholder=""), 60)


def shown_streams(url):
    """The playlists a page had loaded when its video was grabbed, and how long that video is.
    capture.js adds them as &grabbit-length=<seconds>&grabbit-stream=<link>&grabbit-stream=<link>…
    Returns (links, seconds), or ([], 0)."""
    extras = [part.partition("=") for part in url.partition(FROM_PAGE)[2].split(EXTRA)[1:]]
    try:
        length = float(next((value for name, _, value in extras if name == "length"), "nan"))
    except ValueError:
        length = -1
    links = [unquote(value) for name, _, value in extras if name == "stream"][:16]
    links = [x for x in links if re.fullmatch(r"https://\S+", x)]
    return (links, length) if links and 0 <= length < 86400 else ([], 0)


def file_behind(link):
    """Code hosts have a page for every file, named like the file: github.com/…/blob/main/a.gif.
    Returns the link to the file itself, or the same link for anything else."""
    u = urlsplit(link)
    host = (u.hostname or "").lower()
    if not media_kind(u.path) and not document(u.path):
        return link
    path = u.path
    if host in ("github.com", "www.github.com"):
        path = re.sub(r"^(/[^/]+/[^/]+)/blob/", r"\1/raw/", path)
    elif host == "codeberg.org":
        path = re.sub(r"^(/[^/]+/[^/]+)/src/(branch|commit|tag)/", r"\1/raw/\2/", path)
    else:
        path = path.replace("/-/blob/", "/-/raw/", 1)  # GitLab, also on a company's own address.
    return link if path == u.path else f"https://{u.netloc}{path}"


def work_file(link):
    """Whether a link is to something to work in. The small picture it can have on the page is no other version of it."""
    return os.path.splitext(urlsplit(link).path.lower())[1] in WORK_FILES


def document(path):
    """Whether a link is named like a PDF or a drawing. A page can be too: /companies/character.ai"""
    return os.path.splitext(path.lower())[1] in DOCUMENTS


def media_kind(path, content_type=None):
    """"image", "video", "audio" or None, from the file name, or else from what the server said it is."""
    extension = os.path.splitext(path.lower())[1]
    if extension in GENERIC_IMAGE:
        return "image"
    if extension in GENERIC_VIDEO:
        return "video"
    if extension in SOUND:
        return "audio"
    if content_type == "application/pdf" or content_type is not None and document(path) and content_type != "text/html":
        return "image"
    kind = (content_type or "").split("/")[0]
    return kind if kind in ("image", "video", "audio") else None


def generic(url, content_type=None):
    """Any https link no site file knows. Returns a post like parse() does, or None.
    A picture or video file is downloaded as it is. Anything else is a page, for yt-dlp to try.
    content_type is what the server says the link is, for links whose name doesn't tell."""
    link, page = split_page(url)
    link, shown = file_behind(link), shown_picture(url)
    bare = link.split("#")[0]
    if shown and on_wikimedia(shown) and WIKI_PAGE.search(link):
        link = shown  # What the page about it says is no news, and it names a smaller copy.
    u = urlsplit(link)
    if u.scheme != "https" or not u.hostname:
        return None
    host = (page and urlsplit(page).hostname) or u.hostname
    # A server that makes smaller copies has the picture's own name in its link, and can call its answer anything.
    named = made_from(link)
    shows = "picture" in url.partition(FROM_PAGE)[2].split(EXTRA)[1:]  # capture.js took it from a picture on the page.
    kind = media_kind(u.path, content_type) or (media_kind(urlsplit(named).path, None) if named else None) or (shows and "image") or None
    about = kind in ("video", "audio") and WIKI_PAGE.search(u.path)
    page_about = link
    if about:  # The page about a film only shows a still of it. Every wiki has this link to the file itself.
        link = f"https://{u.netloc}/wiki/Special:FilePath/{about[1]}"
        if on_wikimedia(link):
            page_about = f"https://commons.wikimedia.org/wiki/File:{about[1]}"
    toot = not kind and MASTODON_POST.fullmatch(u.path)
    streams, length = ([], 0) if kind or toot else shown_streams(url)
    if streams:  # A page can have several videos. The length tells them apart.
        bare += f"#{length:.1f}" if length else ""
    return {
        "site": {"name": HOST_PREFIX.sub("", host.lower()), "key": "Web", "download": {
            "sound": True, "page": "mastodon",
            "videoArgs": (["--referer", referrer(page, link)] if page else []) + ["--playlist-items", "1"] + PLACE_ARGS
                         + ["-f", FILMS if on_wikimedia(link) else NEWER_FILMS],
            # Wikimedia has no mp4, and the original can be larger than the copies it has of an old film.
            "compatibleArgs": ["-S", "res:1080,vext" if on_wikimedia(link) else "vcodec:h264,res:1080,acodec:m4a"]}},
        "key": "_".join(filter(None, ("Web", kind == "audio" and sound_name(url, link), hashlib.sha256(bare.encode()).hexdigest()[:16]))),
        # Saved as where the file came from.
        "source": f"https://{u.netloc}{u.path}" if toot else page or link,
        "media": link,
        "kind": kind,
        "larger": larger(link),
        "perhaps": (perhaps_larger(link) if kind == "image" and not u.path.lower().endswith((".svg", *WORK_FILES))
                    else other_files(url) + perhaps_larger_video(link) if kind == "video" else []),
        "shown": shown,
        "shows": shows and link != page,  # capture.js gives the page itself for a picture in pieces. The page names all of it.
        "referer": page,
        "about": said_in(url.partition(FROM_PAGE)[2]),
        "streams": streams,
        "length": length,
        "video_url": page_about,
        # Of a film on Wikimedia, yt-dlp can also get a copy of the size that is wanted.
        "methods": ["video", "file"] if about and kind == "video" and on_wikimedia(link) else {
            "image": ["file"], "video": ["file", "video"], "audio": ["file", "video"]}.get(
            kind, ["page", "video"] if toot else ["stream", "video"] if streams else ["video"]),
    }


def on_wikimedia(link):
    return bool(WIKIMEDIA.fullmatch(urlsplit(link).hostname or ""))


def agent(*links):
    """Who curl says it is to these servers. Its own name when nothing else is given."""
    return [] if links and all(on_wikimedia(x) or urlsplit(x).hostname == KNOWS_BROWSERS for x in links) else ["-A", USER_AGENT]


def as_browser(referer, *links):
    """How curl asks for pictures and films: like a browser with a page that shows them. A few servers (Wellcome
    Collection) turn away a request without the rest of what a browser says. referer is the page, or None."""
    who, web = agent(*links), WEB_ONLY
    if who:
        who = who + ["--compressed", "-H", "Accept-Language: en-US,en;q=0.9"]
    if links and all(map(wants_http2, links)):
        web = over_http2(web)
    if not referer:
        return who + web
    if who:
        hosts, sites = {urlsplit(x).netloc for x in (referer, *links)}, {site_domain(x) for x in (referer, *links)}
        kind = media_kind(urlsplit(links[0]).path) if links else None
        who += ["-H", "Sec-Fetch-Dest: " + (kind or "image"), "-H", "Sec-Fetch-Mode: no-cors", "-H", "Sec-Fetch-Site: "
                + ("same-origin" if len(hosts) == 1 else "same-site" if len(sites) == 1 else "cross-site")]
    return who + ["-e", referrer(referer, *links)] + web


def wants_http2(link):
    return bool(HTTP2_ONLY.fullmatch(urlsplit(link).hostname or ""))


def over_http2(cmd):
    return ["--http2" if part == "--http1.1" else part for part in cmd]


# What curl says when a server refuses, or takes the question and never answers, or hangs up in the middle of it.
NO_ANSWER = re.compile(r"curl: \((?:(?:22|56)\) The requested URL returned error: 403|28\) Operation too slow|52\)|18\)|56\) Recv failure)")


def turned_away(cmd, err):
    """Whether curl got that for everything it asked for."""
    return len(NO_ANSWER.findall(err)) == cmd.count("-o") > 0


def content_type(url, referer=None):
    """What the server says a link is, like "image/jpeg", or "". Asks for the headers, then
    for the first byte, since some servers don't answer the first question."""
    base = (["/usr/bin/curl", "-q", "-sL", "--max-time", "10"] + as_browser(referer, url)
            + ["-o", "/dev/null", "-w", "%{http_code} %{content_type}"])
    kind = ""
    for ask in (["-I"], ["-r", "0-0"]):
        try:
            out = subprocess.run(base + ask + [url], capture_output=True, text=True, timeout=15).stdout
        except (OSError, subprocess.SubprocessError):
            return kind
        code, _, answer = out.partition(" ")
        if code.isdigit() and int(code) < 400 and answer.strip():
            kind = answer.split(";")[0].strip().lower()
            if kind != "text/html":  # Some picture servers send the first question to their front page.
                break
    return kind


# ArtStation keeps each picture in these sizes, smallest first. 8k and 4k exist only for big ones.
ARTSTATION_SIZES = ["micro_square", "smaller_square", "small_square", "small", "medium", "large", "4k", "8k"]


# Picture hosts that make sizes from the original with the query (?w=400&q=60), and send the original
# without it. Only hosts that were tried: others need the query, or send a smaller picture without it.
SIZED_BY_QUERY = {"images.unsplash.com", "images.pexels.com", "cdn.cosmos.so",
                  "i0.wp.com", "i1.wp.com", "i2.wp.com", "i3.wp.com", "cdn.sanity.io",
                  "images.ctfassets.net", "framerusercontent.com", "i-p.rmcdn.net",  # The last is Readymag.
                  "dynamic-media-cdn.tripadvisor.com"}
# … and those that send a small one then.
LARGEST_BY_QUERY = {"images.squarespace-cdn.com": "format=original", "ems.dimu.org": "dimension=1200x1200",  # DigitaltMuseum.
                    "next-media.elkjop.com": "w=3840&q=75", "m.itsnicethat.com": "class=w1920"}
# Hosts that write the size into the path instead: host, what to look for, and what gives the original
# or the largest size, best first. One that starts with "//" is on another host, and one that ends with "?" keeps the query.
SIZED_BY_PATH = [
    (r"(?:m\.media-amazon\.com|images-\w+\.ssl-images-amazon\.com|i\.gr-assets\.com)", r"\._[^/]*_(\.\w+)$", r"\1"),  # Also IMDb and Goodreads.
    (r"images\.(?:finncdn\.no|blocketcdn\.se|dbastatic\.dk)|img\.tori\.net", r"^/dynamic/\w+/", "/dynamic/original/", "/dynamic/1600w/"),
    (r"live\.staticflickr\.com", r"^(/\d+/\d+_[0-9a-f]+)(?:_[a-z])?(\.jpg)$", r"\1_b\2"),
    (r"miro\.medium\.com", r"^/v2/(?:[^/]+/)+", "/v2/"),
    (r"i\.imgur\.com", r"^(/\w+)_d\.\w+$", r"\1.jpg"),
    (r"images-assets\.nasa\.gov", r"^(/image/.+)~(?:thumb|small|medium|large)(\.\w+)$", r"\1~orig\2"),
    (r"assets\.awwwards\.com", r"^/awards/media/cache/[^/]+/", "/awards/"),
    (r"media\d*\.giphy\.com", r"^(/media/.+)/[^/]+\.webp$", r"\1/giphy.gif"),  # Few programs open moving WebP.
    (r"media\d*\.tenor\.com", r"^((?:/m)?/[\w-]{11})AA[AP]\w{2}/([^/.]+)\.\w+$", r"\1AAAAC/\2.gif"),
    (r"res\.cloudinary\.com", r"^(/[^/]+/(?:image/upload|images)/)(?:[^/]+/)+?(v\d+/.+)$", r"\1\2"),
    (r"media\.(?:wired|vogue|newyorker|gq|vanityfair|architecturaldigest|pitchfork)\.com",
     r"^(/photos/[0-9a-f]+)/[^/]+/[^/]+/", r"\1/master/pass/"),  # Condé Nast.
    (r"f4\.bcbits\.com", r"^(/img/\w+)_\d+(?:\.\w+)?$", r"\1_0"),  # Bandcamp.
    (r"i\.etsystatic\.com", r"/il_\w+x\w+\.", "/il_fullxfull."),
    (r"i\.ebayimg\.com", r"^(?:/thumbs)?(/.+/s-l)\d+(\.\w+)$", r"\g<1>2400\2", r"\g<1>1600\2"),
    (r"static\.wixstatic\.com", r"^(/media/[^/]+)/v1/.+$", r"\1"),
    (r"i\.scdn\.co", r"^/image/ab67616d0000[0-9a-f]{4}(?=[0-9a-f]{24}$)", "/image/ab67616d000082c1", "/image/ab67616d0000b273"),  # Spotify.
    (r"[\w-]+\.mzstatic\.com", r"^(/image/thumb/.+)/[^/]+$", r"\1/9999x9999bb-100.jpg"),  # Apple Music, App Store and Podcasts.
    (r"i\d\.sndcdn\.com", r"-t?\d+x\d+\.\w+$", "-original.jpg", "-original.png", "-t1080x1080.jpg"),  # SoundCloud.
    (r"cdn-images\.dzcdn\.net", r"/\d+x\d+(-\d+)-\d+(-\d+-\d+\.jpg)$", r"/1900x1900\1-100\2"),  # Deezer.
    (r"lastfm[\w-]*\.freetls\.fastly\.net", r"^/i/u/[^/]+/(?=[0-9a-f]{32}\.)", "/i/u/"),
    (r"geo-media\.beatport\.com", r"^/image_size/\d+x\d+/", "/image_size/1400x1400/"),
    (r"thumbnailer\.mixcloud\.com", r"^/unsafe/\d+x\d+/", "/unsafe/"),
    (r"(?:image\.tmdb|media\.themoviedb)\.org", r"^/t/p/[^/]+/", "/t/p/original/"),
    (r"a\.ltrbxd\.com", r"-0-\d+-0-\d+-crop(\.\w+)$", r"-0-2000-0-3000-crop\1", r"-0-1000-0-1500-crop\1"),  # Letterboxd.
    (r"shared\.\w+\.steamstatic\.com", r"(/ss_[0-9a-f]+)\.\d+x\d+(\.\w+)$", r"\1.1920x1080\2"),
    (r"i\.guim\.co\.uk", r"^/img/media/([0-9a-f]+/[\d_]+)/(?:master/)?(\d+\.\w+)$", r"//media.guim.co.uk/\1/\2"),  # The Guardian.
    (r"ichef\.bbci\.co\.uk", r"^/(?:news|ace/\w+)/\d+/(.+?\.(?:jpe?g|png))(?:\.webp)?$", r"/news/raw/\1", r"/news/2048/\1"),
    (r"assets\.mubicdn\.net", r"^(/images/film/\d+/image)-w\d+\w*(\.\w+)$", r"\1-original\2"),
    (r"assets\.fontsinuse\.com", r"^(/static/use-media-items/\d+/\d+)/(?!full)[\w-]+/(\w+)/(?:@\dx/)?", r"\1/full-1000x1000/\2/"),
    (r"assets\.fontsinuse\.com", r"^(/use-media/\d+)/(?!full)[\w-]+/(\w+)/[^/]+/(?=\w+/)", r"\1/full-1000x1000/\2/@2x/"),  # Older ones.
    (r"photos\.smugmug\.com", r"/([0-9A-Z]\w?)/([^/]+)-\1(\.\w+)$", r"/O/\2-O\3"),  # Sends on to the largest the photographer allows.
    (r"freight\.cargo\.site", r"^/(?:[whq]/\d+/)+(?=i/)", "/t/original/"),
    (r"media\.creativeboom\.com", r"^(/[0-9a-f-]{36})/conversions/(\w+)-\w+\.\w+$", r"\1/\2.jpg", r"\1/\2.png", r"\1/conversions/\2-large.webp"),
    (r"media\.springernature\.com", r"^/(?!original/)\w+/(?=(?:springer-static|nature-cms|magazine-assets)/)", "/original/", "/full/"),  # Also Nature and BMC.
    (r"static\.nike\.com", r"^/a/images/.+/([0-9a-f-]{36}/[^/]+)$", r"/a/images/\1"),
    (r"assets\.adidas\.com", r"^/images/[^/]*_[^/]*/([0-9a-f]+_\d+/[^/]+)$", r"/images/\1"),
    (r"[\w-]+\.(?:aliexpress-media|alicdn)\.com", r"^(/.+?\.(?:jpe?g|png|webp))_.+$", r"\1"),
    (r"cdn\.midjourney\.com", r"^(/[0-9a-f-]{36}/\d+_\d+)(?:_\d+_\w+)?\.webp$", r"\1.png", r"\1.jpeg"),
    (r"image\.civitai\.com", r"^(/[^/]+/[0-9a-f-]{36})/[^/]*=[^/]*/", r"\1/original=true/"),
    (r"images\.adsttc\.com", r"^(/media/images/(?:[0-9a-f]{4}/){6})\w+/", r"\1original/", r"\1large_jpg/"),  # ArchDaily.
    (r"d13mryl9xv19vu\.cloudfront\.net", r"_sm(?=(?:_motion)?\.\w+$)", "_md"),  # Frameset.
    (r"dm\.savee-cdn\.com", r"^/asset-image/w\d+/([0-9a-f]+)\.\w+$", r"/asset-image/original/\1.jpg", r"/asset-image/original/\1.avif"),
    (r"dm\.savee-cdn\.com", r"^/asset-video/w\d+/", "/asset-video/original/"),
    (r"images\.lensculture\.com", r"^/(?:image|dynamic)/([0-9a-f-]{36})/.+$", r"/dynamic/\1/fit=scale-down,width=9999"),
    (r"media\.ntslive\.co\.uk", r"^/(?:crop|resize)/\d+x\d+/", "/resize/3000x3000/"),
    (r"cdn\d\.suno\.ai", r"^/image_(?=[0-9a-f-]{36}\.)", "/image_large_"),
    (r"cf\.bstatic\.com", r"^(/xdata/images/\w+)/(?:max|square)?\d+(?:x\d+)?/(.+)$", r"\1/max1280x900/\2?"),  # Booking.
    (r"(?:www\.)?moviestillsdb\.com", r"^/i/\w+/(\w+)/(.+)-sm(\.\w+)$", r"/i/500x/\1/\2-lg\3"),
    (r"\d\.bp\.blogspot\.com|blogger\.googleusercontent\.com", r"/[swh]\d+[^/]*/(?=[^/]+$)", "/s0/"),
    (r"webimg\.blob\.core\.windows\.net", r"^(/\w+/prodimages)/cardthumb/", r"\1/big/"),  # Kremmerhuset.
    (r"images\.matas\.dk", r"^/trs/\w+/+", "/"),  # Also Kicks.
    (r"productimages\.biltema\.com", r"^(/v1/\w+/article)/\w+/", r"\1/xlarge/"),
    (r"r\d\.gear4music\.com", r"^(/media/\d+/\d+)/\d+/", r"\1/1200/", r"\1/600/"),
    (r"(?:thumbs\.static-thomann|bdbo\d\.thomann)\.de", r"^/thumb/+\w+/pics/bdbo?/(?:_\w+/)?(?:\d+/)?(\d+)(?:_\d+)?\.\w+$",
     r"//bdbo1.thomann.de/thumb/orig/pics/bdbo/\1.jpg", r"//bdbo1.thomann.de/thumb/bdb3000/pics/bdbo/\1.jpg"),
    (r"www\.apotek1\.no", r"^(/wcsstore/\w+/media/[0-9a-f-]{36})/\d+/\d+$", r"\1"),
    (r"www\.japanphoto\.no", r"/imageserver/\d+/\d+/scale/", "/imageserver/1200/1200/scale/"),  # Blown up when larger.
    (r"images\.cdn\.[\w-]+\.\w+\.commercetools\.com", r"-(?:thumb|small|medium|large|zoom)(\.\w+)$", r"\1"),
    (r"media\.crystallize\.com", r"^(/.+)/@\d+(/.+)\.\w+$", r"\1\2.jpg", r"\1\2.png"),
    (r"(?:cf\.)?preview\.redd\.it", r"^/(?:.+-v0-)?(\w+\.\w+)$", r"//i.redd.it/\1"),
    (r"files\.slack\.com", r"^/files-tmb/(T\w+-F\w+)-\w+/(.+)_\d+(\.\w+)$", r"/files-pri/\1/\2\3"),
    (r"th\.wallhaven\.cc", r"^/\w+/(\w\w)/(\w+)\.\w+$", r"//w.wallhaven.cc/full/\1/wallhaven-\2.jpg", r"//w.wallhaven.cc/full/\1/wallhaven-\2.png"),
    (r"cdn\.pixabay\.com", r"^(/photo/.+)_\d+(\.\w+)$", r"\1_1280\2"),
    (r"cdn\.pixabay\.com", r"^(/video/.+)_(?:tiny|small|medium)\.mp4$", r"\1_large.mp4", r"\1_medium.mp4", r"\1_small.mp4"),
    (r"assets\.mixkit\.co", r"^(/videos/(\d+)/\2)-\d+\.mp4$", r"\1-2160.mp4", r"\1-1080.mp4", r"\1-720.mp4"),
    (r"assets\.mixkit\.co", r"^(/active_storage/sfx/(\d+)/\2)-preview\.mp3$", r"\1.wav"),
    (r"sound-effects-media\.bbcrewind\.co\.uk", r"^/mp3/(\w+)\.mp3$", r"/wav/\1.wav"),
    (r"cdn\.freesound\.org", r"^(/previews/.+)-lq\.(?:mp3|ogg)$", r"\1-hq.mp3"),  # The original needs an account.
    (r"cdn\.coverr\.co", r"^(/videos/[^/]+)/\d+p\.mp4$", r"\1/2160p.mp4", r"\1/1080p.mp4", r"\1/720p.mp4"),
    (r"videos\.pexels\.com", r"^/video-files/(\d+)/.+$", r"//www.pexels.com/download/video/\1/",
     r"//www.pexels.com/download/video/\1/?h=1080&w=1920", r"//www.pexels.com/download/video/\1/?h=1920&w=1080"),
    (r"i\.imgur\.com", r"^(/\w+)_lq\.mp4$", r"\1.mp4"),
    (r"video\.wixstatic\.com", r"^(/video/[^/]+)/\d+p/", r"\1/1080p/", r"\1/720p/"),
    (r"(?:play-)?\w+\.googleusercontent\.com|\w+\.ggpht\.com", r"(?:=[\w-]+(?:=[\w,-]+)?)?$", "=s0"),
    (r"i\.ytimg\.com|img\.youtube\.com", r"^/vi(?:_webp)?/([\w-]{11})/\w+\.\w+$", r"/vi/\1/maxresdefault.jpg"),
    (r"images\.metmuseum\.org", r"^(/CRDImages/\w+)/[\w-]+/", r"\1/original/"),
    (r"collectionapi\.metmuseum\.org", r"^(/api/collection/v1/iiif/\d+/\d+)/[\w-]+$", r"\1/source"),
    (r"uploads\d*\.wikiart\.org", r"^(/.+\.\w+)!\w+\.\w+$", r"\1"),
    (r"media\.tate\.org\.uk", r"^(/art/images/work/.+)_\d+(\.jpg)$", r"\1_10\2"),
    (r"openaccess-cdn\.clevelandart\.org", r"_web(\.jpg)$", r"_print\1"),
    (r"cdn\.mos\.cms\.futurecdn\.net", r"^(?:/v2/[^/]+)?(/\w{18,26}?)(?:-\d+-\d+)?(\.\w+)(?:\.webp)?$", r"\1\2"),  # TechRadar, PC Gamer …
    (r"images\.auctionet\.com", r"^/thumbs/[a-z]+_(?:\dx_)?", "/uploads/"),
    (r"images\.matprat\.no", r"__w=\d+/([^/]+)\.\w+$", r"__w=1920/\1.jpg"),  # Makes them when asked. A larger one takes 10 s.
    (r"images\.criterion\.com", r"_\w+(\.\w+)$", r"_original\1"),
    (r"cdn\.getyourguide\.com", r"^/image/[^/]+/", "/"),
    (r"a0\.muscache\.com", r"^/im/(?=pictures/)", "/"),  # Airbnb.
    (r"sm\.(?:ign|mashable|pcmag)\.com", r"^/t(/.+)\.\d+(\.\w+)$", r"\1\2"),  # Outside the US.
    (r"www\.svtstatic\.se", r"^/image/\w+/\w+/(\d+/\d+)$", r"/image/original/default/\1"),  # Swedish television.
    (r"static01\.nyt\.com", r"^(/images/.+)-\w+(\.\w+)$", r"\1-superJumbo\2"),
]

# What a server is asked to do with a picture before it sends it (?w=400&q=60&fit=crop). Most send the picture
# as it was uploaded without these.
RESIZING = frozenset("""w h width height wid hei sw sh sm sfrm imwidth imheight impolicy im maxwidth maxheight max-w max-h
    maxsidesize resizemode resize size fit crop cropw croph rect fp-x fp-y fp-z ar aspect aspect_ratio q quality qlt auto
    format fm fmt output dpr mode rmode ranchor rxy cc x y heightx heighty heightw heighth bg bgcolor background trim pad
    sharp sharpen strip optimize compression anchor upscale enlarge scale downsize gravity cbr progressive scl preset
    tight usefocuspointforresize borderwidth mw mh iar tr twic resizeid profile s x-oss-process x-image-process
    x-tos-process x-bce-process t[]""".split())
# A signed link only works as it is.
SIGNATURES = frozenset("s sig sign signature token hash hmac hm ik-s policy expires x-amz-signature x-goog-signature".split())
PICTURE_NAME = re.compile(r"\.(?:jpe?g|png|webp|gif|avif|heic|heif|tiff?|svg)(?:$|[?#])", re.I)
# Those who sell pictures show a sample. What the page shows is what Grabbit takes.
SOLD = re.compile(r"plus\.unsplash\.com|static\.vecteezy\.com|img\.freepik\.com|\w+\.ftcdn\.net|\w+\.alamy\.com"
                  r"|(?:[\w-]+\.)*(?:istockphoto|gettyimages|shutterstock|dreamstime|depositphotos|123rf|envatousercontent|artlist|artgrid)"
                  r"\.(?:com|io)|art(?:grid|list-content-images)\.imgix\.net")
# How the programs many sites are made with name a smaller copy, and what gives the original.
SMALLER_COPIES = [
    (r"(/image/upload/)(?:[a-z]{1,3}_[^/]+/)+", r"\1"),  # Cloudinary, on a site's own address, which can also leave this out:
    (r"^(?!.*/upload/)(.*?)/(?:(?:(?:w|h|c|q|f|g|ar|dpr|d|e|x|y|bo|t|fl|l|co|b|r|a|o)_[^/,]+(?:,|(?=/)))+/)+", r"\1/"),
    (r"/styles/[^/]+/(?:public|s3)/(.+?\.\w{3,4})(?:\.webp)?$", r"/\1"),  # Drupal.
    (r"(/catalog/\w+)/cache/(?:\d+/)?[0-9a-f]{32}/", r"\1/"),  # Magento.
    (r"/_[^/]*_(?:crop|fit|stretch|letterbox)_[^/]*/", "/"),  # Craft.
    (r"(/content/images)/size/w\d+(?:h\d+)?(?:/format/\w+)?/", r"\1/"),  # Ghost.
    (r"-p-\d{3,4}(\.\w+)$", r"\1"),  # Webflow.
    (r"__\d{3,4}(\.\w+)$", r"\1"),  # Bored Panda.
    (r"^(/.+?\.(?:jpe?g|png|gif|webp|avif|tiff?))/.+$", r"\1"),  # Storyblok, Adobe, Optimizely.
    (r"-scaled(\.\w+)$", r"\1"),  # WordPress, of a picture wider than 2560.
    (r"/image/cache/(.+)-\d+x\d+(\.\w+)$", r"/image/\1\2"),  # OpenCart.
    (r"(?<!\.fill)(?<!\.max)(?<!\.min)[-_]\d{2,4}x(?:\d{2,4})?(?:-crop)?(\.\w+)$", r"\1"),  # Kirby, Payload, and WordPress with several sites.
    (r"/(?:thumbnail|x?small|medium|x?large)_([^/]+_[0-9a-f]{10}\.\w+)$", r"/\1"),  # Strapi.
    (r"^(/[0-9a-f-]{36}/)-/.+$", r"\1"),  # Uploadcare.
    (r"/tr:[^/]+/", "/"),  # ImageKit.
    (r"/(?:(?:resize|output|quality|crop|cache|compress|auto_image)[=:][^/]+/)+", "/"),  # Filestack, Hygraph.
    (r"/(\d+)-[a-z]+_default(?:_\w+)?/([^/]+)$", r"/\1/\2"),  # PrestaShop.
    (r"(/images/thumbs/\d+_.*?)_\d+(\.\w+)$", r"\1\2"),  # nopCommerce.
    (r"/resized/w?\d+(?:x\d+)?/", "/"),
    (r"(/_/image/[^/]+)/[a-z]+-[\d-]+/", r"\1/full/"),  # Enonic, which many in Norway use.
    (r"/images/([^/]+?)(?:\.[0-9a-f]{8})?\.(?:width|height|max|min|fill|scale)-(?![^/]*\.format-)[^/]*(\.\w+)$", r"/original_images/\1\2"),  # Wagtail.
    (r"/images/([^/]+?)(?:\.[0-9a-f]{8})?\.(?:width|height|max|min|fill|scale)-[^/]*\.format-\w+\.\w+$", r"/original_images/\1.png"),
    (r"/images/([^/]+?)(?:\.[0-9a-f]{8})?\.(?:width|height|max|min|fill|scale)-[^/]*\.format-\w+\.\w+$", r"/original_images/\1.jpg"),
]
# Museums and libraries: /<which part>/<how large>/<turned>/default.jpg
IIIF = re.compile(r"/(?:full|square|(?:pct:)?[\d.]+(?:(?:,|%2C)[\d.]+){3})/(?:full|max|(?:\^|!|%5E|%21)*[\d.]*(?:,|%2C)[\d.]*|pct:[\d.]+)"
                  r"/!?[\d.]+/(default|color|gray|native)\.\w+$", re.I)


def full_link(text, base):
    """A link as written on a page or in another link, in full. "" if it can't be read: https://[…"""
    try:
        return urlsplit(urljoin(base, text)).geturl() if text else ""
    except ValueError:
        return ""


def larger(link):
    """Bigger versions of a picture link that image hosts are known to keep, best first.
    Pinterest serves thumbnails like /474x/…; the same path under /originals/ is the full picture.
    Wikimedia's thumbnails (…/thumb/a/ab/Name.jpg/960px-Name.jpg) are made from /a/ab/Name.jpg.
    WordPress keeps the upload as /wp-content/uploads/…/name.jpg, and makes name-300x200.jpg or
    name.jpg?resize=300,200 from it.
    ArtStation has the same picture under /large/, /4k/ and /8k/. Dribbble makes its thumbnails
    with ?resize=…; without the query it sends the uploaded file."""
    u = urlsplit(link)
    host = (u.hostname or "").lower()
    if host == "i.pinimg.com":
        m = re.match(r"/(?:\d+x\d*|\d+x)/(.+)$", u.path)
        if m:
            return [f"https://i.pinimg.com/originals/{m[1]}"]
    if re.fullmatch(r"cdn[a-z]?\.artstation\.com", host):
        m = re.match(r"(/p/assets/images/images/[\d/]+/)(" + "|".join(ARTSTATION_SIZES) + r")(/.+)$", u.path)
        if m:
            bigger = ARTSTATION_SIZES[ARTSTATION_SIZES.index(m[2]) + 1:]
            query = "?" + u.query if u.query else ""
            return [f"https://{host}{m[1]}{size}{m[3]}{query}" for size in reversed(bigger)
                    if size in ("large", "4k", "8k")]
    if host in ("upload.wikimedia.org", "thumb.wikimedia.org"):
        # A drawing is shown as Name.svg/960px-Name.svg.png.
        m = re.fullmatch(r"(/[^/]+/[^/]+)/thumb(/[0-9a-f]/[0-9a-f]{2}/([^/]+))/\d+px-\3(?:(?<=\.svg)\.png)?", u.path)
        if m:
            return [f"https://upload.wikimedia.org{m[1]}{m[2]}"]
    if re.fullmatch(r"/images/[a-z0-9]{8}/[\w-]+/[0-9a-f]{40}-\d+x\d+\.\w+", u.path) and (u.query or host != "cdn.sanity.io"):
        return [f"https://cdn.sanity.io{u.path}"]  # Many have it on an address of their own.
    if host in SIZED_BY_QUERY and u.query:
        return [f"https://{host}{u.path}"]
    if host == "images.are.na":  # Which picture and what to do with it, as JSON.
        try:
            key = json.loads(base64.b64decode(u.path[1:] + "==="))["key"]
        except (ValueError, KeyError, TypeError):
            key = None
        if isinstance(key, str) and re.fullmatch(r"\w[\w./-]*", key):
            return [f"https://d2w9rnfcy7mm78.cloudfront.net/{key}"]
    if host == "cdn.shopify.com" or "/cdn/shop/" in u.path:
        path = re.sub(r"_(?:\d+x\d*|x\d+)(?:_crop_\w+)?(?:@\dx)?(\.\w+)$", r"\1", u.path)
        if path != u.path or u.query:
            return [f"https://{u.netloc}{path}"]
    if host in LARGEST_BY_QUERY:
        return [f"https://{host}{u.path}?{LARGEST_BY_QUERY[host]}"]
    if host == "pbs.twimg.com" and (m := re.fullmatch(r"(/media/[\w-]+)(?:\.(\w+)(?::\w+)?)?", u.path)):
        kind = m[2] or parse_qs(u.query).get("format", ["jpg"])[0]
        return [f"https://{host}{m[1]}?format={quote(kind)}&name=orig"]
    if host == "assets.ellosgroup.com" and (name := parse_qs(u.query).get("n")):  # Put on top of an empty picture.
        return [f"https://{host}{u.path.rpartition('/')[0]}/{quote(name[0])}"]
    if host == "media.discordapp.net":  # The stamps say how long the link works, whatever the size.
        return [f"https://cdn.discordapp.com{u.path}?" + "&".join(p for p in u.query.split("&") if p[:3] in ("ex=", "is=", "hm="))]
    if u.path.endswith("/_next/image"):
        # Next.js sites resize every picture through this address, with the original in ?url=.
        source = full_link(parse_qs(u.query).get("url", [""])[0], link)
        original = urlsplit(source)
        if original.scheme == "https" and original.hostname and (
                original.hostname == u.hostname or not is_local(original.hostname)):
            return larger(source) + [source]
    for pattern, size, *best in SIZED_BY_PATH:
        if re.fullmatch(pattern, host) and re.search(size, u.path):
            found = []
            for x in best:
                path = re.sub(size, x.rstrip("?"), u.path, count=1)
                if path == u.path:  # It is this one, and the rest are smaller.
                    break
                found.append(("https:" if path.startswith("//") else f"https://{host}") + path + (
                    "?" + u.query if x.endswith("?") and u.query else ""))
            return found
    if "/uploads/" in u.path and host != "cdn.dribbble.com":
        path = re.sub(r"-\d+x\d+(\.\w+)$", r"\1", u.path)
        found = [path] if path != u.path else []
        if u.query and "/wp-content/" in u.path:  # Some pictures are only named like a smaller copy.
            found.append(u.path)
        if found:
            return [f"https://{u.netloc}{x}" for x in found]
    if host == "cdn.dribbble.com" and u.path.startswith(("/userupload/", "/users/")):
        path = re.sub(r"_(?:teaser|1x|still_2x)(\.\w+)$", r"\1", u.path)
        if u.query or path != u.path:
            return [f"https://cdn.dribbble.com{path}"]
    return []


def made_from(link):
    """The picture a link asks a server to make a smaller copy of, when the link names it: /_next/image?url=…,
    /cdn-cgi/image/width=640/…, /fetch/w_600/https%3A%2F%2F…  None if it names no other picture."""
    u = urlsplit(link)
    found = None
    for part in u.query.split("&"):
        name, _, value = part.partition("=")
        value = unquote(value)
        if name.lower() in ("url", "href", "src", "u", "image", "img", "source") and (
                re.match(r"https?://", value) or PICTURE_NAME.search(value)):
            found = value
            break
    else:
        if m := re.search(r"/(https?(?::|%3A)(?:/|%2F){1,2}.+)$", u.path, re.I):
            found = re.sub(r"^(https?:)/+", r"\1//", m[1] if re.match(r"https?:/", m[1], re.I) else unquote(m[1]), flags=re.I)
        elif m := re.search(r"/(?:cdn-cgi/image|_ipx)/[^/]+(/.+)$", u.path):
            found = m[1]
        elif m := re.match(r"images-ext-\d\.discordapp\.net/external/[^/]+/(%3F[^/]*/)?https?/(.+)$", u.netloc + u.path, re.I):
            found = "https://" + unquote(m[2] + (m[1] or "").rstrip("/"))
        elif m := re.search(r"/(aHR0c[\w/+=-]+)(?:\.\w{3,4})?$", u.path):  # imgproxy, as Brave's picture search uses.
            try:
                found = base64.b64decode(m[1].replace("/", "") + "===", altchars=b"-_").decode()
            except ValueError:
                pass
    original = full_link(re.sub(r"^http:", "https:", found or ""), link)
    v = urlsplit(original)
    # A link can name anything. Never one on this Mac or its network.
    safe = v.scheme == "https" and v.hostname and (v.hostname == u.hostname or not is_local(v.hostname))
    return original if safe and original != link else None


def perhaps_larger(link, depth=0):
    """Links that may hold a larger version of the same picture on any site, best first. Not sure like larger():
    a server can send a smaller one without a size in the link. So these are compared with the link itself."""
    u = urlsplit(link)
    if SOLD.fullmatch((u.hostname or "").lower()) or (larger(link) and not made_from(link)):
        return []
    if original := made_from(link) if depth < 3 else None:
        found = larger(original) + perhaps_larger(original, depth + 1) + [original]
        if m := re.match(r"(.*/cdn-cgi/image/)[^/]+(/.+)$", u.path):  # The original itself is often closed.
            found.append(f"https://{u.netloc}{m[1]}quality=95{m[2]}")
        return list(dict.fromkeys(found))
    found, parts, kept, signed = [], [p for p in u.query.split("&") if p], [], False
    for part in parts:
        name, _, value = unquote(part).lower().partition("=")
        # One letter can also stand for something else than a size or a signature. How long it is tells.
        signed = signed or (name in SIGNATURES and (len(name) > 1 or len(value) > 6))
        if not (name in RESIZING and (len(name) > 1 or len(value) <= 6)) and not re.fullmatch(r"\$[^$]+\$|image(?:mogr|view)2/.*", name):
            kept.append(part)
    changed, kept = len(kept) < len(parts), "&".join(kept)
    for path in dict.fromkeys([re.sub(size, best, u.path) for size, best in SMALLER_COPIES] + [u.path]):
        if path != u.path or (changed and not signed):
            found.append(f"https://{u.netloc}{path}" + (f"?{kept}" if kept and not signed else ""))
    # Labrador, which many Norwegian papers use, sends a stamp when it isn't told how wide.
    if m := re.search(r"(?:^|&)(imageId=\d+)(?:&|$)", u.query):
        return [f"https://{u.netloc}{u.path}?{m[1]}&width=4000&format=jpg"]
    if IIIF.search(link):  # What the servers call it has changed, and some have a limit.
        return [IIIF.sub(rf"/full/{size}/0/\1.jpg", link) for size in ("max", "full", "!3000,3000")]
    if "/is/image/" in u.path:  # Adobe Scene7. Without a size it sends a small one.
        clear = re.search(r"(?:^|&)(fmt=\w+-alpha)(?:&|$)", u.query)  # See-through.
        kind = clear[1] if clear else "fmt=jpeg&qlt=95"
        return [f"https://{u.netloc}{u.path}?scl=1&{kind}", f"https://{u.netloc}{u.path}?{kind}"]  # Some turn the first away.
    if re.fullmatch(r"cdn\.media\.amplience\.net|i\d\.adis\.ws", u.netloc):
        return [f"https://{u.netloc}{u.path}?w=8000&upscale=false"]
    if u.netloc.endswith(".imgix.net") and not signed:  # Some send a small one without a size. This never blows it up.
        found.append(f"https://{u.netloc}{u.path}?w=8000&fit=max&q=95")
    return found


def perhaps_larger_video(link):
    """Links that may hold a larger version of the same video, for best_video() to look at."""
    u = urlsplit(link)
    if SOLD.fullmatch((u.hostname or "").lower()) or larger(link):
        return []
    paths = [re.sub(r"(/video/upload/)(?:(?:[a-z]{1,3}_[^/]+)/)+", r"\1", u.path),  # Cloudinary.
             re.sub(r"(?<!\d)(?:240|270|360|480|540|576|720)(p?)(?=[^/\d]*\.\w+$)", r"1080\1", u.path)]  # …_720p.mp4
    return [f"https://{u.netloc}{path}" + (f"?{u.query}" if u.query else "") for path in dict.fromkeys(paths) if path != u.path]


ARCHIVED = re.compile(r"https://(?:www\.)?archive\.org/(?:serve|download)/([^/?#]+)/([^?#]+)")


def archived(link, compatible):
    """The best file the Internet Archive has of the film or sound its player plays, or None. The player gets a film as
    320 x 240, and a sound as an mp3. Its list tells which file each one was made from."""
    found = ARCHIVED.match(link)
    kind = found and media_kind(found[2])
    if kind not in ("video", "audio"):
        return None
    try:
        files = {f["name"]: f for f in json.loads(read_page(f"https://archive.org/metadata/{found[1]}/files"))["result"]}
        own = files[unquote(found[2])]
        first = own.get("original", own["name"])
        family = [f for f in files.values() if first in (f["name"], f.get("original")) and media_kind(f["name"]) == kind
                  and 0 < int(f.get("size") or 0) < 2e9]
    except (ValueError, KeyError, TypeError, AttributeError):
        return None

    def worth(f):
        extension = os.path.splitext(f["name"])[1].lower()
        if kind == "audio":
            return ({".wav": 3, ".aif": 3, ".aiff": 3, ".flac": 2}.get(extension, 0), f is own)
        # A film from before mp4 has to be converted, so only when it is much larger.
        wide, high = int(f.get("width") or 0), int(f.get("height") or 0)
        area = wide * high * (.6 if extension == ".mpeg" or extension in OLD_FILMS.values() else 1)
        return (not (compatible and min(wide, high) > 1088), round(area / 20_000), f.get("source") == "original", f is own)

    best = max(family, key=worth, default=own)
    return None if best is own else f"https://archive.org/download/{found[1]}/{quote(best['name'])}"


# A page's own picture, for links that lead to a page about a picture rather than to the file,
# like Wikimedia's File: pages. Most sites name it for link previews. No tag goes on into the next one, or for long:
# a page with a hundred thousand of them that never end took hours.
PAGE_PICTURE = re.compile(
    r"""<meta[^<>]{1,2000}(?:property|name)=["'](?:og:image(?::secure_url)?|twitter:image)["'][^<>]{0,2000}?content=["']([^"']+)"""
    r"""|<meta[^<>]{1,2000}content=["']([^"']+)["'][^<>]{0,2000}?(?:property|name)=["'](?:og:image|twitter:image)["']""", re.I)


def page_picture(path, base):
    """The https picture a downloaded web page names for previews, or None."""
    try:
        text = Path(path).read_bytes()[:500_000].decode(errors="replace")
    except OSError:
        return None
    m = PAGE_PICTURE.search(text)
    if not m:
        return None
    found = full_link(html.unescape(m[1] or m[2]), base)
    u = urlsplit(found)
    return found if u.scheme == "https" and u.hostname and not is_local(u.hostname) else None


def same_picture(preview, link):
    """True if the picture a page names for previews is the one the link is named after. It may as
    well be a logo, or a card about the whole site."""
    name = unquote(urlsplit(link).path).rsplit("/", 1)[-1].rsplit(":", 1)[-1]
    return os.path.splitext(name)[0].lower() in unquote(urlsplit(preview).path).lower()


def generic_post(url):
    """generic(), asking the server what the link is when its name doesn't say."""
    post = generic(url)
    if post and post["methods"] == ["video"]:
        post = generic(url, content_type(post["media"], post["referer"]))
    return post


# What may come before the drawing itself: a byte order mark, blank lines, comments and declarations.
SVG_LEAD = re.compile(rb"\s+|<\?.*?\?>|<!--.*?-->|<!DOCTYPE\s+svg[^>\[]*(?:\[.*?\]\s*)?>", re.S | re.I)


def is_svg(data):
    data = data[:20_000].removeprefix(b"\xef\xbb\xbf")
    at = 0
    while m := SVG_LEAD.match(data, at):
        at = m.end()
    if re.match(rb"<(?:svg:)?svg[\s/>]", data[at:at + 10], re.I):
        return True
    # The name can have anything in front, when the drawing says that it stands for SVG.
    root = re.match(rb"<([A-Za-z_][\w.-]{0,60}):svg\s[^<>]*", data[at:])
    return bool(root and re.search(rb"xmlns:" + re.escape(root[1]) + rb"\s*=\s*[\"']http://www\.w3\.org/2000/svg[\"']", root[0]))


# What nearly every picture starts with. For the rest there is `file`, which takes longer to start than to answer.
STARTS = ((b"\xff\xd8\xff", "image/jpeg"), (b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR", "image/png"), (b"GIF8", "image/gif"),
          (b"caff\0\1\0\0", "audio/x-caf"))


# `file` goes by a name at the start of an mp4, and there are many it doesn't know, or takes for something else: films from
# Sony and Canon cameras, films made for streaming, and sound in an mp4 that doesn't say so.
GUESSED = {"application/octet-stream", "video/mp4", "audio/mp4", "video/3gpp2", "image/heic", "image/heif",
           "image/heic-sequence", "image/heif-sequence"}


def in_boxes(path):
    """What an mp4, a MOV or a picture made the same way holds, or None when it isn't one or doesn't say."""
    with open(path, "rb") as f:
        at, brands = 0, set()
        for _ in range(100):  # A film has a handful. A broken one can have millions.
            if len(head := f.read(16)) < 8:
                return None
            size, name = int.from_bytes(head[:4], "big"), head[4:8]
            if size == 1:
                size = int.from_bytes(head[8:], "big")
            if size < 8:
                return None
            f.seek(at + 8)
            if name == b"ftyp" and not at:
                names = f.read(min(size, 1000) - 8)
                if names[:4] == b"crx ":  # A raw picture from a Canon camera. Its previews are films too.
                    return None
                brands = {names[i:i + 4] for i in range(0, len(names), 4) if i != 4}
                if brands & {b"avif", b"avis"}:
                    return "image/avif"
                if brands & {b"mif1", b"msf1"}:
                    return "image/heic"
                if names[:4] in (b"M4A ", b"M4B "):  # The pictures of its chapters are a film too.
                    return "audio/mp4"
            elif name == b"moov":
                tracks = re.findall(rb"hdlr.{8}(vide|soun)", f.read(min(size, 1 << 28) - 8), re.S)
                return tracks and (("video/mp4" if brands else "video/quicktime") if b"vide" in tracks else "audio/mp4") or None
            elif not at and name not in (b"wide", b"free", b"skip", b"mdat", b"uuid"):
                return None
            at += size
            f.seek(at)


def is_dng(path):
    """Whether a TIFF is a raw picture (DNG): then it says which version of that in its list of facts."""
    with open(path, "rb") as f:
        head = f.read(8)
        order = "<" if head[:2] == b"II" else ">"
        if len(head) < 8 or head[2:4] not in (b"*\0", b"\0*"):
            return False
        f.seek(struct.unpack(order + "I", head[4:])[0])
        facts = f.read(2 + 12 * 200)
    count = struct.unpack(order + "H", facts[:2])[0] if len(facts) > 1 else 0
    return any(struct.unpack_from(order + "H", facts, at)[0] == 50706 for at in range(2, min(2 + 12 * count, len(facts) - 1), 12))


def is_tga(path):
    """Whether this can be a TGA. Nothing at the start of one says so, and `file` takes many other things for one."""
    with open(path, "rb") as f:
        head, size = f.read(18), f.seek(0, 2)
        f.seek(max(0, size - 18))
        if f.read() == b"TRUEVISION-XFILE.\0":
            return True
    if len(head) < 18:
        return False
    colours, wide, high, bits = head[1], *struct.unpack_from("<HHB", head, 12)
    least = 1 if head[2] > 8 else wide * high * bits // 8  # Packed, or as it is.
    return (head[2], colours) in {(1, 1), (2, 0), (3, 0), (9, 1), (10, 0), (11, 0)} and bits in (8, 15, 16, 24, 32) and 0 < wide * high and size - 18 >= least


# Names in the start of a WMA or WMV of what is in it, and in that of an Ogg.
ASF_FILM, ASF_SOUND = bytes.fromhex("c0ef19bc4d5bcf11a8fd00805f5c442b"), bytes.fromhex("409e69f84d5bcf11a8fd00805f5c442b")
OGG_FILM, OGG_SOUND = re.compile(rb"\x80theora|OVP80|\x01video\0"), re.compile(rb"\x01vorbis|OpusHead|\x7fFLAC|Speex   ")


LOOK_CLOSER = {"image/tiff", "image/vnd.adobe.photoshop", "image/x-tga", "video/x-ms-asf", "application/octet-stream", "application/postscript", "image/x-eps"}


def look_closer(path, kind):
    """What a file is, when `file` says one of a few things that several kinds are called."""
    with open(path, "rb") as f:
        start = f.read(1 << 16)
    if kind == "image/tiff" and is_dng(path):
        return "image/x-adobe-dng"
    if kind == "image/x-tga" and not is_tga(path):
        return "application/octet-stream"
    if kind == "video/x-ms-asf" and ASF_SOUND in start and ASF_FILM not in start:
        return "audio/x-ms-wma"
    if start.startswith(b"OggS"):
        return "video/ogg" if OGG_FILM.search(start) else "audio/ogg" if OGG_SOUND.search(start) else kind
    if start[:6] == b"8BPS\0\2":  # For what is too large for a PSD.
        return "image/x-psb"
    if start.startswith(b"\xc5\xd0\xd3\xc6") or re.match(rb"%!PS-Adobe-[\d.]+ EPSF", start):  # The first can have a preview in it.
        return "application/x-eps"
    return kind


def mime_type(path):
    with open(path, "rb") as f:
        start = f.read(16)
    if start[:4] + start[8:12] == b"RIFFWEBP":
        return "image/webp"
    for begins, kind in STARTS:
        if start.startswith(begins):
            return kind
    kind = subprocess.check_output(["file", "-b", "--mime-type", str(path)]).decode().strip()
    if kind in GUESSED and ((found := in_boxes(path)) or kind != "application/octet-stream"):
        return found or kind
    # `file` misses drawings that start with a comment, a blank line or a byte order mark.
    if kind.startswith("text/") or kind in ("application/xml", "application/octet-stream"):
        with open(path, "rb") as f:
            if is_svg(f.read(20_000)):
                return "image/svg+xml"
    return look_closer(path, kind) if kind in LOOK_CLOSER else kind


# ---------------------------------------------------------------- files that stop in the middle

# Not every server says how long a file is, and then nobody hears about it when one stops halfway. Most kinds of files tell:
# in what comes last, or in how long they say that they are. Whatever isn't sure counts as whole.

PARTS_TO_COUNT = 100_000  # More than in the longest film. A file can be made of nothing else, to keep Grabbit busy.


def lacks_some(path):
    """Whether some of a JPEG or GIF without an end is missing. A few cameras and programs leave out the end, and nothing else."""
    return bool(tool("ffmpeg")) and bool(subprocess.run([tool("ffmpeg"), "-nostdin", "-v", "error", "-i", str(path), "-f", "null", "-"], capture_output=True).stderr)


def jpeg_stops(data, path):
    at = 2
    for _ in range(PARTS_TO_COUNT):
        if at + 4 > len(data):
            return True
        if data[at] != 0xFF:
            break
        mark = data[at + 1]
        if mark == 0xDA:  # The picture itself, after which the end can't be taken for that of a small copy inside.
            if data.find(b"\xff\xd9", at) > 0:
                return False
            return lacks_some(path)
        at += 1 if mark == 0xFF else 2 if mark == 1 or 0xD0 <= mark <= 0xD8 else 2 + int.from_bytes(data[at + 2:at + 4], "big")
    return False


def png_stops(f, size):
    at = 8
    for _ in range(PARTS_TO_COUNT):
        if at + 8 > size:
            return True
        f.seek(at)
        head = f.read(8)
        at += 12 + int.from_bytes(head[:4], "big")
        if head[4:] == b"IEND":
            return False
        if not head[4:].isalpha():
            break  # Something else is wrong with it.
    return False


def gif_stops(data, path):
    flags = data[10] if len(data) > 12 else 0
    at = 13 + (3 << (flags & 7) + 1 if flags & 128 else 0)
    while at < len(data):
        if data[at] == 0x2C and at + 10 <= len(data):
            at += 11 + (3 << (data[at + 9] & 7) + 1 if data[at + 9] & 128 else 0)
        elif data[at] == 0x21:
            at += 2
        else:
            return False  # The end, or something else after the last picture.
        while at < len(data) and data[at]:
            at += 1 + data[at]
        at += 1
    return len(data) < 13 or at > len(data) and lacks_some(path)


def boxes_stop(f, size):
    """An mp4, a MOV or an AVIF. One that is written while it's filmed has its index last, and shows nothing without it."""
    at, names = 0, set()
    for _ in range(PARTS_TO_COUNT):
        if at + 8 > size:
            return b"mdat" in names and not names & {b"moov", b"meta"}
        f.seek(at)
        head = f.read(16)
        length = int.from_bytes(head[8:] if head[:4] == b"\0\0\0\1" else head[:4], "big")
        if length == 0:  # Goes on to the end, wherever that is.
            return False
        if length < 8 or not at and head[4:8] not in (b"ftyp", b"moov", b"mdat", b"wide", b"free", b"skip"):
            return False
        if at + length > size:
            return head[4:8] in (b"mdat", b"moov", b"moof", b"meta")
        names.add(head[4:8])
        at += length
    return False


def webm_stops(f, size):
    f.seek(0)
    data, at = f.read(4096), 4

    def number(at):
        first = data[at]
        length = 9 - first.bit_length()
        value = int.from_bytes(data[at:at + length], "big") & (1 << 7 * length) - 1
        return (None if value == (1 << 7 * length) - 1 else value), at + length

    with contextlib.suppress(IndexError):
        head, at = number(at)
        if head is not None and data[at + head:at + head + 4] == b"\x18\x53\x80\x67":
            long, at = number(at + head + 4)
            return long is not None and at + long > size  # Nobody knows how long a broadcast gets.
    return False


def svg_stops(data):
    if re.search(rb"</(?:[\w.-]+:)?svg\s*>\s*$", data[-200:]):
        return False
    from xml.parsers import expat
    reader = expat.ParserCreate()
    try:
        reader.Parse(data, True)
    except expat.ExpatError as e:
        return e.code in (3, 4, 5, 6, 20) and e.lineno >= data.count(b"\n")  # Of all that can be wrong, only that there was no more.
    return False


def stops_early(path):
    """Whether a file is only the first part of one."""
    size = path.stat().st_size
    with open(path, "rb") as f:
        start = f.read(16)
        f.seek(max(0, size - (1 << 16)))
        end = f.read()
        if start.startswith(b"\x89PNG"):
            return png_stops(f, size)
        if start[:4] in (b"RIFF", b"FORM"):  # WebP, AVI, WAV and AIFF. A program that couldn't know how long it got says a very large number.
            long = int.from_bytes(start[4:8], "little" if start[:1] == b"R" else "big")
            return long < 0x7fff0000 and long + 8 > size + 16
        if start.startswith(b"\x1a\x45\xdf\xa3"):
            return webm_stops(f, size)
        if start.startswith(b"%PDF"):
            return b"%%EOF" not in end and b"startxref" not in end
        if start[4:8] in (b"ftyp", b"moov", b"mdat", b"wide", b"free", b"skip"):
            return boxes_stop(f, size)
    if size > 128 << 20:  # Those that are left are read whole.
        return False
    if start.startswith(b"\xff\xd8\xff"):
        return jpeg_stops(path.read_bytes(), path)
    if start.startswith(b"GIF8"):
        return gif_stops(path.read_bytes(), path)
    if b"\0" not in start and mime_type(path) == "image/svg+xml":
        return svg_stops(path.read_bytes())
    return False


def can_be_seen(path):
    """Whether there is anything to see or hear in the first part of a file."""
    kind = mime_type(path)
    if kind.startswith("image/") and kind != "image/svg+xml":
        return len(set(shades(path, 8) or [])) > 1
    with contextlib.suppress(FileNotFoundError):
        return kind.startswith(("video/", "audio/")) and bool(video_codec(path) or sound_in(path))
    return False


# What a downloader left in a folder. On exFAT and FAT drives macOS keeps what it knows about a file in one of its own
# next to it, "._name", which comes and goes with that one.
SHOWN = "[!.]*"


def name_by_type(folder, link=None):
    """Gives downloaded files the extension of what they really are. Removes anything that is
    not a picture or video, like the web page a server sends instead of the file. link: what was asked for, when
    that is the file itself. Other links are guesses, or what a picture was made from: a page of a PDF, or a PSD."""
    named = os.path.splitext(urlsplit(link or "").path.lower())[1]
    for path in list(folder.glob(SHOWN)):
        kind = mime_type(path)
        extension = EXTENSIONS.get(kind)
        if link and named == ".ai" and kind in ("application/pdf", "application/postscript", "application/x-eps"):
            extension = ".ai"  # Illustrator writes both, and only the name says that it's meant for Illustrator.
        elif link and named == ".eps" and kind == "application/postscript":
            extension = ".eps"
        if extension and (link or extension not in WORK_FILES):
            path.rename(path.with_suffix(extension))
        else:
            path.unlink()


# ---------------------------------------------------------------- tools

def tool(name):
    for folder in [HERE / "bin"] if BUNDLED else [SUPPORT / "bin", HERE / "bin"]:
        path = folder / name
        if path.is_file() and os.access(path, os.X_OK):
            return str(path)
    return None if BUNDLED else shutil.which(name)


def has_solver(folder):
    """YouTube needs the scripts in yt_dlp_ejs next to yt-dlp."""
    return all((folder / "yt_dlp_ejs/yt/solver" / name).is_file() for name in ("core.min.js", "lib.min.js"))


def package_version(folder, package):
    """(2026, 12, 12) for yt-dlp 2026.12.12, or () when it can't be read."""
    try:
        m = re.search(r"""__version__ = ["'](\d+(?:\.\d+)*)""", (folder / package / "version.py").read_text())
    except (OSError, ValueError):
        return ()
    return tuple(map(int, m[1].split("."))) if m else ()


def vendor_with(package):
    """The folder to import a Python package from: the updated copies in Application Support, or the
    ones inside the app when those are as new (Grabbit itself was updated) or the updated copy isn't
    whole. None if neither has it."""
    updated, own = SUPPORT / "vendor", HERE / "vendor"
    if not (own / package).is_dir():
        return updated if (updated / package).is_dir() else None
    whole = (updated / package).is_dir() and (package != "yt_dlp" or has_solver(updated))
    return updated if whole and package_version(updated, package) > package_version(own, package) else own


def guarded(code):
    """How yt-dlp and gallery-dl are started: the guard first, and then with what is in the folder that comes after. What
    isn't there comes from the app: an updated gallery-dl leaves videos to yt-dlp, which is only there when it's newer."""
    return f"""
import sys
space = {{"__name__": "grabbit_guard"}}
exec(open({str(HERE / "guard.py")!r}, encoding="utf-8").read(), space)
space["install"]()
sys.path[:0] = [sys.argv.pop(1), {str(HERE / "vendor")!r}]
{code}"""


# Films whose pieces are locked with an ordinary key: AES-128, where the playlist says where the key is. That isn't DRM.
# yt-dlp needs a package Grabbit doesn't have to unlock them, and leaves them to ffmpeg, which fetches one piece at a time.
# macOS unlocks them just as well.
UNLOCK = """
import ctypes, types
try:
    from yt_dlp.downloader import fragment, hls
    cipher = ctypes.CDLL("/usr/lib/libSystem.B.dylib").CCCrypt
    missing = fragment.aes_cbc_decrypt_bytes and not hls.Cryptodome.AES
except (ImportError, AttributeError, OSError):
    missing = False  # A later yt-dlp, which does it in another way.
if missing:
    def unlock(data, key, iv):
        data = data[:len(data) // 16 * 16]  # A few bytes too many say nothing, and ffmpeg leaves them out as well.
        size, out = ctypes.c_size_t(len(data)), ctypes.create_string_buffer(len(data))
        if cipher(1, 0, 0, bytes(key), ctypes.c_size_t(len(key)), bytes(iv), bytes(data), size, out, size, ctypes.byref(size)):
            raise ValueError("The key doesn't fit.")
        # It ends in how much was filled in: 1 to 16, that many times. With the wrong key it ends in anything, and starts in
        # anything. Some don't fill in, and then yt-dlp gets something to take away.
        filled = out.raw[-1:]
        if b"\\0" < filled <= b"\\x10" and out.raw.endswith(filled * filled[0]):
            return out.raw
        if out.raw[:1] not in (b"G", b"\\0", b"I", b"\\xff"):  # What films and sounds start with.
            raise ValueError("The key doesn't fit.")
        return out.raw + b"\\x10" * 16
    fragment.aes_cbc_decrypt_bytes, hls.Cryptodome = unlock, types.SimpleNamespace(AES=True)
"""


# Some servers begin the list of a film's pieces with a mark that only tells how it's written (a BOM), like the one that
# Format's portfolios have their films on. yt-dlp then says that it's no list.
UNMARK = """
try:
    from yt_dlp import YoutubeDL
    ask = YoutubeDL.urlopen
except (ImportError, AttributeError):
    ask = None  # A later yt-dlp, which does it in another way.
if ask:
    def answer(self, *args, **more):
        found = ask(self, *args, **more)
        if ".m3u8" in found.url or "mpegurl" in str(found.headers.get("Content-Type")).lower():
            read = found.read
            def unmarked(*size):
                data = read(*size)
                return data[3:] if data.startswith(b"\\xef\\xbb\\xbf#EXTM3U") else data
            found.read = unmarked
        return found
    YoutubeDL.urlopen = answer
"""


# Pages that are made small leave out the quotes: <meta charset=utf-8><title>Blåbær</title>. When the server doesn't say how
# they are written either, yt-dlp takes everything up to the next quote for the name of it, and stops at the first å.
CHARSET = """
import re
try:
    from yt_dlp.extractor.common import InfoExtractor
    guess = InfoExtractor._guess_encoding_from_content
except (ImportError, AttributeError):
    guess = None  # A later yt-dlp, which does it in another way.
if guess:
    def written_in(kind, page):
        try:
            return guess(kind, page)
        except UnicodeDecodeError:
            named = re.search(rb"charset=([\\w-]+)", page[:1024])
            return named[1].decode() if named else "utf-8"
    InfoExtractor._guess_encoding_from_content = staticmethod(written_in)
"""


# When a piece of a film doesn't come, yt-dlp stops, and is asked to go on from there without it. With several pieces at
# once it gets that wrong, since all of them share one note about how far the film has come. The note then says how many
# have come, not how many are put together, and those in between are left out without a word. A piece that didn't come can
# get the name of another one, or close the film while the others are being put in. Here each piece has a note of its own.
# When going on, yt-dlp also counts from nought again, and on some films that number is part of the lock.
GO_ON = """
import types
try:
    from yt_dlp.downloader.fragment import FragmentFD as Pieces
    from yt_dlp.downloader.hls import HlsFD as List
    start, fetch = List._start_frag_download, Pieces.download_and_append_fragments
except (ImportError, AttributeError):
    pass  # A later yt-dlp, which does it in another way.
else:
    class Note(dict):
        def copy(self):
            return {**self, "fragment_filename_sanitized": None, "dest_stream": types.SimpleNamespace(close=lambda: None)}

    # yt-dlp is updated every week. One that counts in another way still gets every piece.
    def count(self, note, *args, **more):
        started = start(self, note, *args, **more)
        if "fragment_index" in note:
            note["had"], note["fragment_index"] = note["fragment_index"], 0
        return started

    def fetch_the_rest(self, note, pieces, *args, **more):
        had = note.get("had", 0)
        return fetch(self, Note(note), (x for x in pieces if x.get("frag_index", had + 1) > had), *args, **more)

    # Many servers answer with a page and call it fine when they don't have a piece. ffmpeg jumps over that, and the film
    # was a few seconds short without a word.
    def read_piece(self, note):
        piece = read(self, note)
        if piece and piece[:200].lstrip().lower().startswith((b"<!doctype html", b"<html")):
            self.try_remove(note["fragment_filename_sanitized"])  # So it's asked for again.
            return None
        return piece

    List._start_frag_download, Pieces.download_and_append_fragments = count, fetch_the_rest
    read = getattr(Pieces, "_read_fragment", None)
    if read:
        Pieces._read_fragment = read_piece
"""


# YouTube sets a puzzle for each film. Four of the five seconds that takes go to reading YouTube's player, which is the
# same for days. yt-dlp can keep what it has read, but has that turned off, since nothing takes the old ones away.
PLAYERS_KEPT = 4  # 5 MB each. YouTube can use a few at the same time.
READ_ONCE = f"""
def read_once():
    import contextlib, pathlib, shutil
    try:
        from yt_dlp.cache import Cache
        from yt_dlp.extractor.youtube.jsc._builtin.ejs import EJSBaseJCP as Puzzle
        from yt_dlp.version import __version__ as version
        solve, place, off = Puzzle._real_bulk_solve, Cache._get_cache_fn, Puzzle._ENABLE_PREPROCESSED_PLAYER_CACHE is False
    except (ImportError, AttributeError):
        off = False  # A later yt-dlp, which does it in another way.
    if not off:
        return

    def solved(self, requests):
        # Another version can read the player in another way, so each has a folder of its own.
        section = "grabbit-" + version
        try:
            kept = {{pathlib.Path(place(self.ie.cache, section, "player:" + x.input.player_url, "json")) for x in requests}}
            old = [x for x in kept if x.is_file()]
        except Exception:
            return solve(self, requests)  # A later yt-dlp here too. It reads the player each time.
        self._CACHE_SECTION, self._ENABLE_PREPROCESSED_PLAYER_CACHE = section, True
        try:
            answers = list(solve(self, requests))
            if old and any(x.error for x in answers):
                raise ValueError
        except Exception:
            if not old:
                raise
            for x in old:  # What was kept can be the reason. Read it again.
                x.unlink(missing_ok=True)
            answers = list(solve(self, requests))
        with contextlib.suppress(OSError, StopIteration):  # Nothing to solve.
            folder = next(iter(kept)).parent
            for x in sorted(folder.iterdir(), key=lambda x: x.stat().st_mtime)[:-{PLAYERS_KEPT}]:
                x.unlink(missing_ok=True)
            for x in folder.parent.glob("grabbit-*"):
                if x != folder:
                    shutil.rmtree(x, ignore_errors=True)
        return answers

    Puzzle._real_bulk_solve = solved

if sys.argv[-1].startswith("https://www.youtube.com/"):
    read_once()
"""


# A long post on X doesn't say what those it mentions are called. gallery-dl looks for that, and then gives up on the
# post, pictures and all.
MENTIONED = """
if "//x.com/" in sys.argv[-1]:
    try:
        from gallery_dl.extractor.twitter import TwitterExtractor
        read_post = TwitterExtractor._transform_tweet
    except (ImportError, AttributeError):
        pass  # A later gallery-dl, which does it in another way.
    else:
        def with_names(self, post):
            try:
                for one in post["note_tweet"]["note_tweet_results"]["result"]["entity_set"]["user_mentions"]:
                    one.setdefault("name", one.get("screen_name"))
            except (LookupError, TypeError, AttributeError):
                pass  # Most posts aren't long.
            return read_post(self, post)
        TwitterExtractor._transform_tweet = with_names
"""


def package_in(folder, package):
    more = UNLOCK + UNMARK + CHARSET + GO_ON + READ_ONCE if package == "yt_dlp" else MENTIONED
    return [sys.executable, "-IB", "-c", guarded(f"{more}from {package} import main\nsys.exit(main())"), str(folder)]


def package_command(package, program):
    """Runs a Python package from vendor_with(), or whatever is installed on the Mac (Homebrew and
    friends)."""
    folder = vendor_with(package)
    if folder:
        return package_in(folder, package)
    if BUNDLED:
        return None
    found = tool(program)
    return [found] if found else None


# gallery-dl fetches the files of a post one after the other. This fetches them together, each with a job of its own, so
# that everything gallery-dl knows about a site still counts. It also looks for the site by its name first: gallery-dl
# otherwise reads through its hundreds of sites in alphabetical order.
AT_ONCE = 8
TOGETHER = MENTIONED + f"""
import copy, os, time
from concurrent.futures import ThreadPoolExecutor
from gallery_dl import config, extractor, job, main
began = time.monotonic()

class Out:
    # Where a file says how far it has come. All of them count the same, and nothing is said the first second.
    def __init__(self, out, every, name):
        self.out, self.every, self.name = out, every, name

    def __getattr__(self, name):
        return getattr(self.out, name)

    def success(self, path):
        self.out.success(path)
        self.progress(1, 1, 0)

    def progress(self, total, came, speed):
        self.every[self.name] = min(1, came / total) if total else 0
        if Together.told is not None and time.monotonic() - began > 1:
            percent = 100 * sum(self.every.values()) / len(self.every)
            if percent >= Together.told + 1:
                Together.told = percent
                print("{PROGRESS} %.1f" % percent, flush=True)

class Together(job.DownloadJob):
    pool = told = None

    def handle_url(self, url, kwdict):
        if url == early:
            self.extractor.session.mount(url, Early())
        if not self.pool:
            config.set(("downloader",), "progress", 0.5)
            self.pool, self.sent, self.names, self.again, self.every = ThreadPoolExecutor({AT_ONCE}), [], set(), [], {{}}
        name, kwdict = self.pathfmt.build_filename(kwdict), dict(kwdict)
        if name in self.names:  # The same song in every part of a story. gallery-dl sees by the name that it has come.
            return self.again.append((url, kwdict))
        self.names.add(name)
        os.makedirs(self.pathfmt.realdirectory, exist_ok=True)  # gallery-dl loses a file when two of them make the folder.
        one, self.every[name] = copy.copy(self), 0
        one.pathfmt, one.downloaders, one.out = copy.copy(self.pathfmt), {{}}, Out(getattr(self, "out", None), self.every, name)
        self.sent.append((one, self.pool.submit(super(Together, one).handle_url, url, kwdict)))

    def handle_finalize(self):
        Together.told = 0  # Now it's known how many there are.
        for one, sent in self.sent if self.pool else ():
            try:
                sent.result()
            except Exception as e:
                one.status |= 128
                self.extractor.log.error("%s: %s", type(e).__name__, e)
            self.status |= one.status
        for url, kwdict in self.again if self.pool else ():
            super().handle_url(url, kwdict)
        super().handle_finalize()

job.DownloadJob = Together

# The picture under the pointer comes while the site says what the post is. Mostly it is that one, and then it's here.
early = next((x[6:] for x in sys.argv if x.startswith("early=")), "")
if early:
    import io, requests, threading, urllib3
    from requests.adapters import HTTPAdapter
    came = []

    def fetch():
        try:  # Through a file, so that run_download() sees that something is coming. A large one can take minutes.
            answer = requests.get(early, headers={{"User-Agent": "Mozilla/5.0"}}, timeout={ANSWER_SECONDS}, stream=True)
            with open("early", "w+b") as file:
                for part in answer.iter_content(1 << 16):
                    file.write(part)
                    file.flush()
                file.seek(0)
                came.append((answer, file.read()))
        except OSError:  # Also what requests raises.
            pass

    class Early(HTTPAdapter):
        def send(self, request, **more):
            fetching.join()
            answer, body = came.pop() if came else (None, b"")
            if answer is None or answer.status_code != 200 or "Content-Encoding" in answer.headers or "Range" in request.headers:
                return super().send(request, **more)
            # As it would have come: gallery-dl reads the first bytes by themselves, and goes on from there.
            return self.build_response(request, urllib3.HTTPResponse(io.BytesIO(body), answer.headers, 200, preload_content=False))

    fetching = threading.Thread(target=fetch, daemon=True)  # Never waited for when it was another one.
    fetching.start()

site = (sys.argv[-1].split("/") + [""] * 3)[2].split(".")[-2:][0]
site = {{"x": "twitter", "bsky": "bluesky"}}.get(site, site)
if site in extractor.modules:
    extractor.modules.remove(site)
    extractor.modules.insert(0, site)

if "facebook.com/" in sys.argv[-1]:
    # Each picture has a page of its own, which names the next one. They come together as well: those facebook_post() saw
    # in the post, at the end of the link, and those on the page with all of them.
    import re
    from gallery_dl.extractor.facebook import FacebookExtractor as facebook, FacebookSetExtractor as several, FacebookPhotoExtractor as single, Message
    read_set, read_photo, photos, coming = facebook.parse_set_page, facebook.photo_page_request_wrapper, ThreadPoolExecutor(4), {{}}
    all_of_them, only_one, refused = several.items, single.items, []
    # When only number three is wanted, gallery-dl stops at number four.
    most = int(sys.argv[sys.argv.index("--range") + 1]) + 1 if "--range" in sys.argv else 40

    def read_early(self, url):
        if refused:  # Then it doesn't help to ask for more.
            raise refused[0]
        try:
            return read_photo(self, url)
        except Exception as e:
            refused.append(e)
            raise

    def ahead(self, ids, post):
        for url in [f"{{self.root}}/photo/?fbid={{photo}}&set={{post}}" for photo in dict.fromkeys(ids)][:most]:
            coming[url] = coming.get(url) or photos.submit(read_early, self, url)

    def items(self):
        told = re.search(r"&photos=([\\d,]+)$", sys.argv[-1])
        if told and self.groups[0]:
            ahead(self, told[1].split(","), self.groups[0])
        return all_of_them(self)

    def parse_set_page(self, text):
        found = read_set(self, text)
        if not getattr(self, "alone", False):
            ahead(self, re.findall(r"photo\\\\/\\?fbid=(\\d+)", text), found["set_id"])
        return found

    def photo_page(self, url, **more):
        page = coming.pop(url, None)
        if page and not page.exception():
            return page.result()
        while page and coming:  # Facebook has had enough. This one is asked for again, and the others when it's their turn.
            coming.popitem()[1].cancel()
        return read_photo(self, url, **more)

    def picture(self):
        # The page with all of them is only asked for when this one doesn't say who posted it.
        self.alone = True
        photo = self.parse_photo_page(read_photo(self, f"{{self.root}}/photo/?fbid={{self.groups[0]}}&set=").text)
        if not (photo["url"] and photo["username"] and photo["set_id"]):
            return only_one(self)
        photo["num"] = 1
        return iter([(Message.Directory, "", photo), (Message.Url, photo["url"], photo)])

    facebook.parse_set_page, facebook.photo_page_request_wrapper, several.items, single.items = parse_set_page, photo_page, items, picture

sys.exit(main())
"""


def gallery_command():
    cmd = package_command("gallery_dl", "gallery-dl")
    # In Grabbit's own folder, so that it goes when Grabbit does.
    return cmd and [*cmd, "-o", f"cache.file={SUPPORT / 'gallery-dl.sqlite3'}"]


def together(cmd):
    """The same gallery-dl command, with the files of the post fetched at the same time."""
    folder = vendor_with("gallery_dl")
    plain = package_in(folder, "gallery_dl") if folder else None
    return [*cmd[:3], guarded(TOGETHER), *cmd[4:]] if plain and cmd[:5] == plain else cmd


def ytdlp_command():
    cmd = package_command("yt_dlp", "yt-dlp")
    if cmd and BUNDLED:
        # yt-dlp enables only Deno by default. Select our signed runtime explicitly,
        # including when using an updated copy of yt-dlp in Application Support.
        cmd += ["--no-js-runtimes", "--js-runtimes", "quickjs:" + str(HERE / "bin/qjs")]
    if cmd:  # In Grabbit's own folder, so that it goes when Grabbit does.
        cmd += ["--cache-dir", str(SUPPORT / "cache")]
    return cmd


def youtube_ready():
    return tool("qjs") and has_solver(vendor_with("yt_dlp") or HERE / "vendor")


# ---------------------------------------------------------------- results

def result(ok, message, files=(), reason=None, page=None, site=None, account=None, credit=None):
    """The one line of JSON the app reads. page is the post or page the files came from, site its
    name ("Instagram", or the host on other sites), account who posted it when the downloader
    said so, credit whose picture it is when the page did. The app keeps them in its history."""
    return {"ok": ok, "message": message, "files": [str(f) for f in files], "reason": reason,
            "page": page, "site": site, "account": account, "credit": credit}


# ---------------------------------------------------------------- progress and accounts

# Which of a page's videos yt-dlp took, and how many there are: "1 6", "1 NA" when it didn't count them, or
# "NA NA" when the page has only that one.
PLACE_FILE = "place.txt"
PLACE_ARGS = ["--print-to-file", "video:%(playlist_index)s %(playlist_count)s", PLACE_FILE]
# yt-dlp takes the list of a film's parts for the film itself on Wikimedia Commons.
FILMS = "bv*[ext!~='^(?:mpd|m3u8)$']+ba/b[ext!~='^(?:mpd|m3u8)$']"
# The Internet Archive and a few others offer a film from before mp4 next to a newer one.
NEWER = "[ext!~='^(?:mpd|m3u8|avi|ogv|flv|f4v|wmv|asf|mpe?g|m2v|vob|3gp|rm|rmvb|divx)$']"
NEWER_FILMS = f"bv*{NEWER}+ba/b{NEWER}/{FILMS}"
# For Save Sound. AAC in stereo needs no conversion. YouTube also has surround sound, with a higher bitrate, so that
# would win otherwise. Sites that only have both in one file give the video, and the sound is taken out of it. The last
# one is for a video without sound: a small file, to see that it has none.
SOUND_FORMATS = ("ba[acodec^=mp4a][audio_channels<=?2]/ba[audio_channels<=?2]/ba/"
                 "b[height<=?720][ext!~='^(?:mpd|m3u8)$']/b[ext!~='^(?:mpd|m3u8)$']/b/w*")


def place_on_page(tmp, what="video"):
    """What to say when a page had more videos than the one that was saved. A streaming video under the pointer
    only gives the page it is on, and there yt-dlp takes the first one. what: "sound" for the songs of an album, and "" when either of them can be what the page has."""
    try:
        index, count = (Path(tmp) / PLACE_FILE).read_text().split()[:2]
    except (OSError, ValueError):
        return ""
    if index == "NA" or count == "1":
        return ""
    if count.isdigit():
        return f" This is the first of {count}{what and f' {what}s'} on the page."
    return f" This is the first {what or 'one'} on the page."


# Asks yt-dlp for its progress on its own lines, as a plain number ("42.1", or "NA" when unknown).
# And to say when it starts and finishes working on what has arrived: "started", "finished".
WORKING = "GRABBIT-WORKING"
PROGRESS_ARGS = ["--newline", "--progress-template", "download:" + PROGRESS + " %(progress._percent)s",
                 "--progress-template", "postprocess:" + WORKING + " %(progress.status)s"]
# Who posted it, as yt-dlp knows it. Written into the temporary folder before the download starts.
ACCOUNT_FILE = "account.json"
ACCOUNT_ARGS = ["--print-to-file", "video:%(.{uploader_id,channel,uploader,creator,title,description,upload_date,license,webpage_url})j", ACCOUNT_FILE]


def tell(kind, value=""):
    """One progress line for the app. Never fails the download."""
    try:
        print(f"{kind} {value}".strip(), file=sys.stderr, flush=True)
    except (OSError, ValueError):
        pass


def progress_values(text):
    """The percentages in downloader output, in order: "GRABBIT-PROGRESS 42.1" gives 42.1."""
    return [min(100.0, float(m)) for m in re.findall(PROGRESS + r"[ \t]+(\d+(?:\.\d+)?)", text)]


def with_extras(cmd, sub):
    """The downloader command with progress and account reporting added. yt-dlp (sub "v") prints
    its progress and the uploader. gallery-dl (sub "g") writes each file's metadata next to it."""
    if sub == "v" and cmd:
        return cmd[:-1] + PROGRESS_ARGS + ACCOUNT_ARGS + cmd[-1:]
    if sub == "g" and cmd:
        return cmd[:-1] + ["--write-metadata"] + cmd[-1:]
    return cmd


# Where downloaders keep the account, best first. A handle beats a display name.
ACCOUNT_KEYS = ("uploader_id", "channel", "uploader", "creator", "username", "author", "user",
                "pinner", "owner", "owners", "artist")


def site_in(meta):
    """The site yt-dlp found the video on, when it has a file here. A post can show one from another site."""
    with contextlib.suppress(ValueError):  # An address that can't be read.
        if post := parse(str(meta.get("webpage_url") or "")):
            return post["site"]
    return None


def account_in(meta):
    """The account in one downloader's metadata, or None. Skips numeric ids and YouTube channel ids,
    which mean nothing to people."""
    if not isinstance(meta, dict):
        return None
    # On TikTok, yt-dlp calls the display name the channel. On Instagram it's the other way around.
    turned = (site_in(meta) or {}).get("key") == "TikTok"
    for key in ("uploader", *ACCOUNT_KEYS) if turned else ACCOUNT_KEYS:
        value = meta.get(key)
        if isinstance(value, list):
            value = value[0] if value else None
        if isinstance(value, dict):
            value = value.get("username") or value.get("handle") or value.get("name") or value.get("nick")
        if not isinstance(value, str):
            continue
        # A site can cut a long name in the middle of an emoji. The app can't read an answer with half a letter in it.
        value = " ".join(UNWRITABLE.sub("", value).split())
        if (not value or value.isdigit() or value in ("NA", "[deleted]") or "://" in value
                or re.fullmatch(r"UC[\w-]{22}|[^@\s]+@[^@\s]+\.\w+", value)):  # The Internet Archive has people's email addresses.
            continue
        return value[:80]
    return None


def account_from(tmp, sub=None):
    """Read only the successful downloader's metadata, never a failed attempt's."""
    paths = [Path(tmp) / ACCOUNT_FILE] if sub in (None, "v") else []
    if sub == "p":
        paths.append(Path(tmp) / WORDS_FILE)
    if sub in (None, "g"):
        paths.extend(sorted((Path(tmp) / "g").glob(SHOWN + ".json")))
    for path in paths:
        try:
            text = path.read_text(errors="replace") if path.stat().st_size < 5_000_000 else ""
        except OSError:
            continue
        # yt-dlp adds one line per video. gallery-dl writes one document per file.
        for doc in (text.splitlines() if path.name == ACCOUNT_FILE else [text]):
            try:
                found = account_in(json.loads(doc))
            except ValueError:
                continue
            if found:
                return found
    return None


def account_in_link(url):
    """The account in a link like threads.com/@natgeo/post/abc. A page reader gets no metadata."""
    m = re.search(r"/@([\w.-]+)(?:@[\w.-]+)?/|^/profile/([\w-]+\.[\w.-]+)/post/", urlsplit(url).path)  # The last one is Bluesky.
    return m and (m[1] or m[2])


# ---------------------------------------------------------------- file names

# How saved files are named. config.json "naming". The post's key is always followed by its number,
# so already_saved() finds a post whichever way it was named.
NAMINGS = {
    "date": "{date}_{key}_{n}",                   # 2026-12-21_Instagram_C0ffee_01.jpg
    "date-account": "{date}_@{account}_{key}_{n}",  # 2026-12-21_@natgeo_Instagram_C0ffee_01.jpg
    "account-date": "@{account}_{date}_{key}_{n}",  # @natgeo_2026-12-21_Instagram_C0ffee_01.jpg
}


def account_tag(account, most=40):
    """An account as a short, plain part of a file name: natgeo, Rick_Astley. None if nothing is left."""
    if not account:
        return None
    text = str(account).strip()
    text = re.sub(r"^(?:@|u/)", "", text)
    for a, b in (("æ", "ae"), ("Æ", "AE"), ("ø", "o"), ("Ø", "O"), ("å", "a"), ("Å", "A"), ("ß", "ss")):
        text = text.replace(a, b)
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = re.sub(r"[^A-Za-z0-9.-]+", "_", text).strip("._-")
    return text[:most].strip("._-") or None


def file_stem(key, number, account=None, naming="date", date=None):
    """The name of a saved file without its extension."""
    tag = account_tag(account)
    template = NAMINGS.get(naming, NAMINGS["date"]) if tag and isinstance(naming, str) else NAMINGS["date"]
    return template.format(date=date or day(), account=tag, key=key, n=f"{number:02}")


# What a player calls a list of pieces says nothing about the video.
NO_TITLE = re.compile(r"\S*\d\S*|master|index|main|playlist|manifest|chunklist|stream|video|media|source|output|file|default|untitled", re.I)


def title_tag(said, post, account=None):
    """What the sound of a video is about, for its file name: the title, or else the start of the caption, the words in
    the page's address, or who posted it. None when nothing says it in letters a file name here can have."""
    web, title = post["site"].get("key") == "Web", said.get("title") or ""
    title = re.sub(r" \(1\)$", "", title) if web else title  # yt-dlp counts what it finds on a page.
    own = re.sub(r"\.\w+$|[-_+]", " ", unquote(urlsplit(post["source"]).path).rstrip("/").rsplit("/", 1)[-1]) if web else ""
    for text in ("" if web and NO_TITLE.fullmatch(title) else title, said.get("caption"),
                 own if len(re.findall(r"[a-z]{3,}", own, re.I)) > 1 else "", account):
        text = re.sub(r"\W+", " ", re.sub(r"https?://\S+|['’`´]", "", text or "")).strip()
        text = textwrap.shorten(text, 60, placeholder="") or text[:60]
        tag = account_tag(text, 60)
        # Of a title in Japanese, only a number could be left.
        if tag and 2 * len(tag) >= len(text):
            return tag
    return None


def already_saved(folder, key, titled=False):
    """Files of this post already in the folder, under any naming. titled: with or without its title in front of the key."""
    pattern = re.compile(r"(?:\d{4}-\d{2}-\d{2}_(?:@.+_)?|@.+_\d{4}-\d{2}-\d{2}_)" + ("(?:.+_)?" if titled else "")
                         + re.escape(key) + r"_\d{2,}\.[A-Za-z0-9]+")

    def matches(path):
        if not pattern.fullmatch(path.name):
            return False
        # A date-account name can have two possible post keys: @name_IG_abc_IG_xyz.
        # Only in that case, consult the source link we wrote for Finder.
        prefix = path.name.rsplit("_" + key + "_", 1)[0]
        if "_@" not in prefix:
            return True
        markers = {"_" + rule.get("key", site["key"]) + "_" for site in SITES for rule in site["rules"]}
        earlier = any(marker in prefix + "_" for marker in markers)
        if not earlier and not any(marker in key for marker in markers):
            return True
        try:
            raw = subprocess.check_output(["/usr/bin/xattr", "-px", "com.apple.metadata:kMDItemWhereFroms",
                                           str(path)], stderr=subprocess.DEVNULL)
            source = plistlib.loads(bytes.fromhex(raw.decode()))[0]
            original = parse(source) if isinstance(source, str) else None
            if original:
                return original["key"] == (key.removesuffix("_Sound") if titled else key)
        except (OSError, subprocess.SubprocessError, ValueError, plistlib.InvalidFileException,
                IndexError, KeyError, TypeError):
            pass
        # Without metadata, prefer the longest plausible post key. A title can have the name of a site in it.
        return titled or not earlier

    # Before 0.9.1, a page that came instead of a film was saved as one. The film itself isn't here then.
    page = lambda p: p.suffix.lower() in GENERIC_VIDEO and NO_FILM.fullmatch(mime_type(p))
    return sorted(p for p in folder.glob("*_" + key + "_*.*")
                  if p.suffix.lower() in MEDIA | SOUND | WORK_FILES and p.is_file() and p.stat().st_size and matches(p) and not page(p))


def here_already(key, titled=False):
    """The same, wherever Grabbit can have put them, in the order they have in the post."""
    return sorted((p for place in places() for p in already_saved(place, key, titled)), key=lambda p: (p.name, p))


# ---------------------------------------------------------------- posts that only partly came through

# The files of such a post carry this note: the fingerprint of the download each was made from.
# A later grab then fetches the post again, and keeps what isn't here yet. When the rest has come, they have this instead:
# one of them can be locked, or on a drive that is out, and still say that something is missing.
PARTIAL = "no.wiltrus.grabbit.partial"
COMPLETE = "-"


def fingerprint(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


# A picture on a page that isn't quite as it came: the fingerprint it had then, to know it by the next time.
ORIGINAL = "no.wiltrus.grabbit.original"


def write_note(path, name, data):
    """What xattr -w does, without starting it: a page can have hundreds of pictures."""
    import ctypes
    ctypes.CDLL(None).setxattr(os.fsencode(path), name.encode(), data, ctypes.c_size_t(len(data)), ctypes.c_uint32(0), 0)


def note(path, *args, name=PARTIAL):
    """One of a file's notes, as with xattr: -w with a value, -p or -d. What -p printed, or None."""
    if args[0] == "-w":
        return write_note(path, name, args[1].encode())
    run = subprocess.run(["/usr/bin/xattr", args[0], name, *args[1:], str(path)],
                         capture_output=True, text=True, errors="replace")
    return run.stdout.strip() if run.returncode == 0 else None


# And what there wasn't room to convert: what write_in() was to add to the converted one.
CROWDED = "no.wiltrus.grabbit.crowded"


@contextmanager
def on_their_drives(files):
    """Gives {file: (where it is now, the folder it goes to)}. publish() only gives a file its name, so one that goes
    to another drive is copied there first. Goes back to the save folder when there isn't room for it there."""
    folders = {kind: place_for(kind) for kind in dict.fromkeys(map(kind_of, files))}
    with contextlib.ExitStack() as after:
        there, rooms = {}, {}
        for i, p in enumerate(files):
            folder = folders[kind_of(p)]
            there[p] = p, folder
            try:
                if folder.stat().st_dev == p.stat().st_dev:
                    continue
                if folder not in rooms:
                    rooms[folder] = tempfile.mkdtemp(dir=folder, prefix=".grabbit-")
                    after.callback(shutil.rmtree, rooms[folder], ignore_errors=True)  # The drive can be gone by then.
                copy = Path(shutil.copyfile(p, Path(rooms[folder], f"{i}{p.suffix}")))
                copy_notes(p, copy)
                there[p] = copy, folder
            except OSError:
                there[p] = p, close_by(p)
        yield there


def close_by(path):
    """The folder in the save folder for a file that's being worked on. That one can be a link to another drive."""
    folder = in_save_folder(kind_of(path))
    return folder if folder.stat().st_dev == path.stat().st_dev else ROOT


def copy_notes(path, target):
    """Gives a file all of another one's notes: Grabbit's, where it's from, and the tags someone gave it in Finder."""
    import ctypes
    ctypes.CDLL(None).copyfile(os.fsencode(path), os.fsencode(target), None, ctypes.c_uint32(4))  # COPYFILE_XATTR


# The files of a post that went in more than one folder have this one: which save folder that was, not by name, and the
# fingerprint it had when it came. Another project has a save folder of its own, but one for films can be the same.
REST = "no.wiltrus.grabbit.rest"


def this_folder():
    return hashlib.sha256(str(ROOT).encode()).hexdigest()[:12]


# And a film in pieces this one: which list of pieces it came from.
STREAM = "no.wiltrus.grabbit.stream"


def stream_mark(link):
    """A few characters that tell a list of pieces from another. Only its path counts, without the keys to it that
    some servers put there: those are new each time."""
    path = "/".join(x for x in urlsplit(link).path.split("/") if "=" not in x and len(x) < 60)
    return hashlib.sha256(path.encode()).hexdigest()[:12]


def another_stream(post, existing):
    """The mark of the video that is grabbed, when it isn't one of these, which came from the same page and are as
    long. None when it is one of them, or when that can't be told."""
    known = {note(p, "-p", name=STREAM) for p in existing}
    if None in known or not post["length"]:
        return None
    with tempfile.TemporaryDirectory() as folder:
        links, whole, _ = matching_streams(post["streams"], post["length"], post["media"], folder)
    mark = whole and not links[0].startswith("/") and stream_mark(links[0])
    return mark if mark and mark not in known else None


def number_of(path):
    """The number at the end of a saved file's name."""
    return int(path.stem.rsplit("_", 1)[1])


def expected_files(tmp, sub):
    """How many files the post has, when the downloader that ran said so. 0 when it didn't."""
    if sub == "p":
        paths = [Path(tmp) / "expected"]
    elif sub == "g":
        paths = (Path(tmp) / "g").glob(SHOWN + ".json")
    else:
        return 0
    found = 0
    for path in paths:
        try:
            data = json.loads(path.read_text(errors="replace"))
        except (OSError, ValueError):
            continue
        count = data.get("count") if isinstance(data, dict) else data
        if isinstance(count, int):
            found = max(found, count)
    return found


UNREACHABLE = "Could not reach the site. Check your connection, and that no firewall is blocking Grabbit."
SILENT = "Nothing is coming through. Check your connection. If you use a firewall such as LuLu, allow Grabbit in it."
LOCKED = "This video is DRM protected, so it can't be downloaded."
NO_ROOM = "There isn't room for this on the disk. Free up some space, or choose another folder under Save To in the menu bar."
NO_FOLDER = "Grabbit couldn't save here. Choose another folder under Save To in the menu bar."
TURNED_AWAY = "The site turned Grabbit away. Try again in a few minutes."
FAILED = "Could not download this post."
# When it isn't known why, or is something a site does to all but the newest tools. The last one is for what goes wrong in Grabbit.
NEWER_TOOLS = " If that doesn't help, click Update next to Download tools in Grabbit's settings, under General."
BROKEN = FAILED + " Try again. If it happens again, choose Report a Bug under Help in the rabbit's menu."
NO_SOUND = "There is no sound here to save. Point at a video with sound."
# Why a download failed, from what the downloader printed. The first match wins.
FAILURES = [
    ("drm", r"\bDRM\b", LOCKED),
    ("full", r"No space left on device|Failure writing output to destination|Disk quota exceeded", NO_ROOM),
    # Before the rest: offline, every downloader fails in its own words, and some then say "unsupported".
    ("network", r"could not resolve host|failed to resolve|nodename nor servname|network is unreachable|no route to host|"
                r"failed to connect to", UNREACHABLE),
    # What Vimeo's says about that has the word "cookies" in it.
    ("refused", r"blocked due to its TLS fingerprint", TURNED_AWAY + NEWER_TOOLS),
    ("ffmpeg", r"ffmpeg (?:is )?not found|ffprobe and ffmpeg|ffmpeg.*not installed",
     REINSTALL),
    ("nosound", r"Found no sound", NO_SOUND),
    ("check", r"asked for a browser check|requiring a captcha",
     "The site wants a browser check. Open it in your browser, choose that one under Browser → Use login in Grabbit's settings, and try again."),
    ("live", r"does not pass filter \(!is_live", "This is a live stream. Grab it when the broadcast is over."),
    ("wrongpost", r"Facebook sent another post",
     "Facebook hides this post from visitors who aren't logged in. Pick the browser you're logged in with, under Browser → Use login in Grabbit's settings."),
    # Before "blocked": Reddit's own address for the post answered, and then gallery-dl was turned away.
    ("nomedia", r"Found no pictures or videos", "This post has no pictures or videos to save."),
    # YouTube calls the video unavailable at the same time.
    ("ratelimit", r"rate-limited by YouTube", "YouTube wants Grabbit to take a break. Try again in an hour."),
    ("blocked", r"blocked by network security",
     "Reddit is turning Grabbit away. Pick the browser you're logged in to Reddit with, under Browser → Use login in Grabbit's settings."),
    # Threads and LinkedIn, whose pages are read without a login: picking a browser in Settings doesn't help.
    ("hidden", r"The site only answered with its login page", "The post is gone, or only for those who are logged in."),
    ("cookies", r"cookies database|failed to decrypt|keyring|could not copy .*cookie",
     "Grabbit couldn't read your login from the browser. Pick another one under Browser → Use login in Grabbit's settings, or turn it off."),
    ("login", r"\b401\b|unauthorized|\blog ?in\b|logged.in|sign in|authentication|cookies|age.restricted|confirm your age|log into an account",
     "This post needs a login. Pick the browser you're logged in with, under Browser → Use login in Grabbit's settings."),
    # 451 is what many American papers answer in Europe.
    ("geo", r"geo.?restrict|(?:in|from) your (?:country|region|location)|VPN or a proxy|(?:error:? |')451\b",
     "The site doesn't show this in the country you are in."),
    ("private", r"private|members.only|protected by a password|only available to|not available in your",
     "This post is private or not available to you. If you can see it in your browser, pick that one under Browser → Use login in Grabbit's settings."),
    # Said about the post itself. What comes after it is from a tool that knew less.
    ("missing", r"Requested \w+ not available|Video not available, status code|^\[\w+\]\[error\] HttpError: '404 Not Found' for",
     "The post is gone or unavailable. Check that it still opens in your browser."),
    # gallery-dl found the post but nothing in it to save. Before "missing": the video tool then follows
    # a link in the post, like a tweet's card, and reports that page's 404.
    ("nomedia", r"No results for", "This post has no pictures or videos to save."),
    ("refused", r"\b403\b|HTTP/2 stream .*INTERNAL_ERROR",
     "The site turned Grabbit away. Copy the picture in your browser and choose Save from Clipboard."),
    ("ratelimit", r"\b503\b|service (?:temporarily )?unavailable",
     "The site has too much to do right now. Try again in a few minutes."),
    ("missing", r"\b404\b|error:? 410\b|\b410 Gone|not found|no longer available|could not be found|has been removed|does not exist|deleted|unavailable|"
                r"recording is not available",
     "The post is gone or unavailable. Check that it still opens in your browser."),
    ("ratelimit", r"\b429\b|rate.?limit|too many requests",
     "The site is limiting requests. Try again in a few minutes."),
    # 520 to 530 are Cloudflare's, for a site it can't get hold of.
    ("ratelimit", r"error:? 5\d\d\b|\bInternal Server Error|\bBad Gateway|\bGateway Time-?out",
     "The site has trouble right now. Try again in a few minutes."),
    ("local", r"from this Mac or your local network",
     "Grabbit only saves from the web, not from this Mac or your local network."),
    ("network", r"The file stopped in the middle", "The site stopped before the whole file had come. Try again."),
    ("network", r"timed out|operation too slow|temporary failure|network is unreachable|connection (?:refused|reset|error|broken)|"
                r"transfer closed|more expected|getaddrinfo|name or service|\bssl\b", UNREACHABLE),
    ("toolarge", r"Maximum file size exceeded", "The file is larger than 2 GB."),
    ("sound", r"Found only sound", "There is only sound here, no picture or video."),
    ("filetype", r"Found another kind of file", "This file isn't a picture, video or sound Grabbit can save."),
    ("unsupported", r"Unsupported URL|Unable to extract playlist data|No video could be found|is not a video or", "Found nothing to save here. Point at a picture or a video."),
]


LOGIN_PAGE = re.compile(r"//(?:(?:log|sign)[-_]?in|sso|accounts)\.|/(?:wp-)?(?:log|sign)[-_]?in(?:\.\w+)?(?:[/?#]|$)", re.I)

# What a site itself answered, as yt-dlp passes it on: "ERROR: [NRK] ABCD12345678: NRK said: Kommer om 10 dager".
SAID = re.compile(r"^ERROR: .*?([\w.&-]+) said: ([^\n]{3,})", re.M)

# Failures that a second try won't fix.
PERMANENT = ("drm", "login", "private", "missing", "geo")

# Failures where the browser may still get the file: the login is there, and some servers (ASOS) never answer
# anything but a browser.
ASK_BROWSER = ("login", "cookies", "private", "refused", "missing", "ratelimit", "check", "filetype", "unsupported",
               "failed", "timeout", "network")


def explain(errors, missing_tools):
    if missing_tools or any("No module named" in err for err in errors):
        return "tool", REINSTALL
    # Downloaders name the files they write. A folder called "Private" says nothing about the post. Nor do the words in
    # an address, unless it's the login page they were sent to.
    text = "\n".join(errors).replace(str(ROOT), "")
    text = re.sub(r"https?://[^\s'\"<>]+", lambda m: "log in" if LOGIN_PAGE.search(m[0]) else "", text)
    text = re.sub(LOST_PIECE + "|ffprobe not found", "", text)
    for reason, pattern, message in FAILURES:
        if re.search(pattern, text, re.I | re.M):
            return reason, message
    if said := SAID.search(text):
        words = textwrap.shorten(re.sub(r"<[^>]*>", " ", said[2]).strip(". "), 140, placeholder="…")
        return "failed", f"{said[1]} says: {words}" + ("" if words.endswith(("…", "!", "?")) else ".")
    return "failed", FAILED


def login_advice(reason, message, config, site):
    """The advice for posts that need a login says to pick a browser in Settings. When one is picked
    already, that is no help, so say what else can be wrong."""
    browser = str(config.get("cookiesFrom") or "").lower()
    if reason not in ("login", "wrongpost", "blocked", "check", "private"):
        return message
    if config.get("private"):
        return f"{site} didn't show Grabbit this post. Your login isn't used in a private window, so try again in an ordinary one."
    if not browser:
        return message
    name = browser.capitalize()
    if not has_cookies(browser):
        if browser == "safari":
            return ("Your Mac doesn't let Grabbit read Safari's login. Turn on Grabbit in System Settings → Privacy & "
                    "Security → Full Disk Access, or pick another browser under Browser → Use login in Grabbit's settings.")
        return f"Grabbit found no login in {name}. Pick another browser under Browser → Use login in Grabbit's settings."
    if reason == "check":
        return f"The site wants a browser check. Open it in {name}, then try again."
    return f"{site} didn't show Grabbit this post, even with your login from {name}. Check that you can see it in {name}, then try again."


# ---------------------------------------------------------------- downloading

def publish(path, dest, url=None):
    """Gives a finished file its place. False if there is another one with that name, which is never replaced."""
    if url:
        write_note(path, "com.apple.metadata:kMDItemWhereFroms", plistlib.dumps([url], fmt=plistlib.FMT_BINARY))
    # Finder sorts by modification date. Downloaders may have kept the server's date.
    os.utime(path, None)
    try:
        os.link(path, dest)  # Never replaces a file that is already there.
    except FileExistsError:
        return False
    except OSError:
        # exFAT and FAT drives and most network shares have no hard links. Move the file instead.
        # The temporary folder is inside the save folder, so this is a rename on the same drive.
        if os.path.lexists(dest):
            return False
        os.rename(path, dest)
    return True


@contextmanager
def defer_stop(committing=False):
    """Finish a short critical section before acting on Cancel. After committing, Cancel is too late:
    the files are saved, and the app must hear about them."""
    if signal.getsignal(signal.SIGTERM) != stop:
        yield
        return
    pending = False

    def later(signum, frame):
        nonlocal pending
        pending = True

    signal.signal(signal.SIGTERM, later)
    try:
        yield
    finally:
        signal.signal(signal.SIGTERM, signal.SIG_IGN if committing else stop)
    if pending and not committing:
        stop()


@contextmanager
def downloader(cmd, tmp, out, errors):
    # SIGTERM during Popen must not strand the downloader before we know its process group.
    proc = None
    try:
        with defer_stop():
            proc = subprocess.Popen(cmd, cwd=tmp, stdout=out, stderr=errors, start_new_session=True)
        yield proc
    finally:
        if proc is not None and proc.poll() is None:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):  # What macOS says about one that has just ended by itself.
                pass
            proc.wait()


@contextmanager
def only_one(file, name=""):
    """Several grabs run at once. Two of the same post take turns, so the second finds what the first
    saved, and so do two conversions, which each use most of the processor. One file with a lock on one
    byte per name, so nothing is left behind."""
    place = int.from_bytes(hashlib.sha256(name.encode()).digest()[:6], "big")
    SUPPORT.mkdir(parents=True, exist_ok=True)
    with (SUPPORT / file).open("a") as lock:
        fcntl.lockf(lock, fcntl.LOCK_EX, 1, place)
        yield


def download_sizes(tmp):
    for folder, _, files in os.walk(tmp):
        for name in files:
            try:
                stat = os.stat(os.path.join(folder, name))
            except FileNotFoundError:
                continue  # The downloader may have moved a finished part file.
            yield stat.st_ino, stat.st_size


def no_room(path):
    """Whether the drive has less room left than what is here already takes, a file or all in a folder. Putting a film
    together and converting it take as much again, and all that yt-dlp says about it is that it failed."""
    size = sum(size for _, size in download_sizes(path)) if path.is_dir() else path.stat().st_size
    if path.suffix.lower() in WEB_PICTURES:  # As a PNG, it can take nearly as much as it does unpacked.
        size = max(size, 4 * math.prod(picture_sizes([path]).get(path, [0])))
    room = shutil.disk_usage(path)
    # Some drives keep the last of it to themselves. On a full exFAT drive, macOS says that there are 16 TB left.
    return not size + (5 << 20) <= room.free <= room.total


# curl is told this too, but only counts what is sent. That can be packed, and take a thousand times as much room here.
MOST_FILE, TOO_LARGE = 2 << 30, "Maximum file size exceeded"
LEFT_FREE, FULL = 500 << 20, os.strerror(errno.ENOSPC)


def fills_up(tmp, came):
    """Whether what has come is about to fill the drive that macOS is on. It needs some room for itself, also to delete."""
    return came > LEFT_FREE > shutil.disk_usage(tmp).free and os.stat(tmp).st_dev == os.stat(Path.home()).st_dev


def last_answer(answer):
    """What the server that has the file said. The ones before it sent curl on."""
    return re.split(r"\r?\n\r?\n", answer.read_text(errors="replace").strip())[-1]


# How a radio station answers, and a camera that sends one picture after the other.
NO_END = re.compile(r"^icy-(?:br|name|genre):|^content-type: *multipart/x-mixed-replace", re.I | re.M)
LIVE = "does not pass filter (!is_live)"  # In the words of yt-dlp, which only sees it for some.


# curl's exit code when it can't write what comes. On a full exFAT drive, and now and then on others, it finds that out as it
# closes the file, and then says nothing.
CANT_WRITE, NOT_WRITTEN = 23, "curl: (23) Failure writing output to destination"


def wrote_all(said, folder):
    """Whether curl ended with that, but not for want of room. A few servers send some more after the end of a packed file, and
    curl then says the same as when it can't write what the server answered. A browser doesn't mind."""
    return "Failed writing received data" in said and shutil.disk_usage(folder).free > 5 << 20


def never_ends(answer):
    """Whether what curl fetches goes on until someone stops it."""
    with contextlib.suppress(OSError):
        last = last_answer(answer)
        return bool(NO_END.search(last)) and not re.search(r"^content-length:", last, re.I | re.M)
    return False


def arrived(answer, file):
    """How much of a file curl has fetched, in percent. Only the server's answer says how large it is, and not all do."""
    try:
        last = last_answer(answer)
        size = re.search(r"^content-length: *(\d+)", last, re.I | re.M)
        if not size or not re.match(r"HTTP/\S+ 2", last) or re.search(r"^content-encoding:", last, re.I | re.M):
            return None
        return min(100.0, 100 * file.stat().st_size / int(size[1]))
    except (OSError, ZeroDivisionError):
        return None


def wait_a_little(proc, seconds):
    """Waits this long, or until the program ends. Popen.wait() with a timeout only looks now and then, twenty times a
    second at most, so it wakes the processor all the time and sees the end too late. macOS can tell."""
    with contextlib.closing(select.kqueue()) as events:
        ended = events.control([select.kevent(proc.pid, select.KQ_FILTER_PROC, select.KQ_EV_ADD, select.KQ_NOTE_EXIT)], 1, seconds)
    if ended:  # Also when it was gone already. It can take a moment more before it can be asked how it went.
        with contextlib.suppress(subprocess.TimeoutExpired):
            proc.wait(timeout=1)


def run_download(cmd, tmp, deadline):
    """Runs one downloader. Returns (exit code, new deadline, error output).
    The deadline moves forward whenever a file grows, so slow but steady downloads finish, and while yt-dlp works
    on files that have arrived. A long video on a slow drive takes minutes to put together, and doesn't grow
    while ffmpeg moves its index to the front.
    Progress the downloader prints on stdout is passed on to the app (see tell()). curl prints none that a program
    can use, so what has arrived is compared with what the server said."""
    if time.monotonic() >= deadline:
        raise subprocess.TimeoutExpired(cmd, IDLE_SECONDS)
    # curl needs a little longer than that to see that a picture has stopped, and page_main() then goes on with the others.
    idle = IDLE_SECONDS * (2 if PAGE_RUNNER in cmd else 1)
    file, began = None, time.monotonic()
    if cmd[:2] == ["/usr/bin/curl", "-q"] and cmd.count("-o") == 1:
        answer, file = Path(tmp) / "answer", Path(cmd[cmd.index("-o") + 1])
        answer.unlink(missing_ok=True)
        cmd = cmd[:2] + ["-D", str(answer)] + cmd[2:]
    sizes = dict(download_sizes(tmp))  # A previous attempt's files aren't progress.
    with tempfile.TemporaryFile() as errors, tempfile.TemporaryFile() as out, downloader(cmd, tmp, out, errors) as proc:
        read, partial, shown, working, gap = 0, b"", -1, False, ""

        def output():
            errors.seek(0)
            text = errors.read()[-4000:].decode(errors="replace")
            # yt-dlp says on stdout that it skipped a live stream, and calls that a success.
            skipped = re.search(rb"does not pass filter.*", os.pread(out.fileno(), 1 << 20, 0))
            return text + (skipped[0].decode(errors="replace") if skipped else "") + gap

        def progress():
            # Only whole lines, and only when the whole percent goes up, so the app isn't flooded. It goes back when the
            # sound comes after the picture, and when yt-dlp guesses how large a video in pieces is.
            # pread, not seek and read: the downloader writes through the same file offset.
            nonlocal read, partial, shown, working, gap
            chunk = os.pread(out.fileno(), 1 << 20, read)
            read += len(chunk)
            lines = (partial + chunk).split(b"\n")
            partial = lines.pop()[-1000:]
            text = b"\n".join(lines).decode(errors="replace")
            gap = "\n" + GAP if GAP in text else gap
            for state in re.findall(WORKING + r" (\w+)", text):
                working = state != "finished"
            # Most files are there within a second.
            known = [arrived(answer, file)] if file and time.monotonic() - began > 1 else progress_values(text)
            for value in known:
                if value is not None and int(value) > shown:
                    shown = int(value)
                    tell(PROGRESS, f"{value:.1f}")

        while True:
            ended = proc.poll() is not None
            for inode, size in download_sizes(tmp):
                if size > sizes.get(inode, 0):
                    sizes[inode] = size
                    deadline = time.monotonic() + idle
                    if size > MOST_FILE and cmd[0] == "/usr/bin/curl":
                        return 1, deadline, TOO_LARGE
            if not ended and fills_up(tmp, sum(sizes.values())):
                return 1, deadline, FULL
            progress()
            if working:
                deadline = time.monotonic() + idle
            if ended:
                progress()
                said = output()
                if proc.returncode == CANT_WRITE and cmd[0] == "/usr/bin/curl" and not wrote_all(said, tmp):
                    said += "\n" + NOT_WRITTEN
                return proc.returncode, deadline, said
            if file and never_ends(answer):
                return 1, deadline, LIVE
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise subprocess.TimeoutExpired(cmd, IDLE_SECONDS, stderr=output().encode())
            wait_a_little(proc, min(0.25, remaining))


# What QuickTime and Premiere can't open.
CONVERTED = {"vp8", "vp9", "av1"}


def codec_from_ffmpeg(text):
    """The codec of the first video stream, from what `ffmpeg -i` prints."""
    m = re.search(r"Stream #\S+.*?: Video: (\w+)", text)
    return m[1] if m else ""


def probe(path):
    """What `ffmpeg -i` says about a file. The app doesn't carry ffprobe: it's as big as ffmpeg. Asked once for each
    file as it is now: several want to know, one after the other, and each time takes as long as starting ffmpeg."""
    try:
        stat = os.stat(path)
    except OSError:
        return probe_once.__wrapped__(path, None)  # ffmpeg says what is wrong with it.
    return probe_once(path, (stat.st_ino, stat.st_size, stat.st_mtime_ns))


@functools.lru_cache(100)
def probe_once(path, _):
    return subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-i", str(path)],
                          capture_output=True, text=True, errors="replace").stderr


def video_codec(path):
    return codec_from_ffmpeg(probe(path))


def needs_conversion(path):
    if path.suffix.lower() in OLD_FILMS.values():
        return True
    if path.suffix.lower() not in {".mp4", ".mov", ".m4v", ".webm", ".mkv"}:
        return False
    try:
        codec = video_codec(path)
        if codec in CONVERTED or bool(codec) and path.suffix.lower() == ".mkv":  # QuickTime can't open any of those.
            return True
        # Nor HEVC by the name hev1, Premiere has no sound for these three, and QuickTime none for MP3 by the name mp4a.
        return codec in ("h264", "hevc") and bool(re.search(
            r": Video: hevc\b[^\n]*\(hev1 /|: Audio: (?:(?:opus|vorbis|flac)\b|mp[23]\b[^\n]*\(mp4a /)", probe(path)))
    except FileNotFoundError:
        return False  # No ffmpeg. Keep the file as it came, rather than lose it.


# Sounds that QuickTime or Premiere can't open, and what is made of them. Nothing is lost from FLAC to WAV.
OTHER_SOUNDS = {".ogg": ".m4a", ".opus": ".m4a", ".wma": ".m4a", ".flac": ".wav"}


def only_heard(path):
    """The first sound in what can be a film, as from sound_in(), when there is no picture with it. None otherwise."""
    with contextlib.suppress(FileNotFoundError):  # No ffmpeg.
        return None if video_codec(path) else sound_in(path)


def other_sound(path):
    """What a sound that QuickTime or Premiere can't open becomes, or None. A film without a picture is a sound too."""
    kind = path.suffix.lower()
    if kind == ".caf":  # Premiere can't open any.
        with contextlib.suppress(FileNotFoundError):
            sound = sound_in(path)
            return sound and (".wav" if sound[0].startswith("pcm_") or sound[0] == "flac" else ".mp3" if sound[0] == "mp3" else ".m4a")
        return None
    if kind in (".webm", ".mkv", *OLD_FILMS.values()):
        return ".m4a" if only_heard(path) else None
    if kind in (".m4a", ".mp4", ".m4v", ".mov"):  # Can hold nearly any sound, and QuickTime is silent about these.
        with contextlib.suppress(FileNotFoundError):
            sound = sound_in(path) if kind == ".m4a" else only_heard(path)  # The cover of a song is a picture too.
            return sound and {"mp3": ".mp3", "opus": ".m4a", "vorbis": ".m4a", "flac": ".wav"}.get(sound[0])
        return None
    return OTHER_SOUNDS.get(kind)


def compatible_sound(path, target, more=(), anew=False):
    """anew: also when the sound is of a kind that could be kept."""
    kind = Path(target).suffix
    if kind == ".wav":
        codec = ["-c:a", "pcm_s24le" if re.search(r"Audio: .*\b(?:s32|fltp?|dblp?|24 bit)\b", probe(path)) else "pcm_s16le"]
    elif not anew and sound_in(path)[0] in {".mp3": ("mp3",), ".m4a": ("aac", "alac")}[kind]:
        codec = ["-c:a", "copy"] + ["-movflags", "+faststart"] * (kind == ".m4a")
    else:
        codec = ["-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart"]
    subprocess.run(["ffmpeg", "-nostdin", "-n", "-v", "error", "-i", str(path), "-map", "0:a:0", *codec, *more, str(target)], check=True)


def sound_in(path):
    """The first sound in a file: its codec, and how many channels it has (6 for all kinds of surround). None without sound."""
    m = re.search(r"Stream #\S+.*?: Audio: (\w+)([^\n]*)", probe(path))
    return m and (m[1], 1 if re.search(r"\bmono\b", m[2]) else 2 if re.search(r"\bstereo\b|\b2 channels", m[2]) else 6)


def sounds_of(total, songs):
    """What to say was saved of a post with several sounds. songs: how many weren't in a video, but came by themselves."""
    films = total - songs
    if not films:
        return f"{songs} sounds"
    return ("the sound of " + ("the video" if films == 1 else f"{films} videos")
            + (" and " + ("the song" if songs == 1 else f"{songs} songs") if songs else ""))


def just_sound(path, folder, number):
    """The sound of a video, in a file of its own. As it came when QuickTime and Premiere can open that, and in stereo."""
    codec, channels = sound_in(path)
    lossless = codec.startswith("pcm_") or codec == "flac"
    kept = channels <= 2 and codec in ("aac", "alac", "mp3")
    target = Path(folder) / f"sound-{number}{'.wav' if lossless else '.mp3' if kept and codec == 'mp3' else '.m4a'}"
    if kept:
        run = subprocess.run(["ffmpeg", "-nostdin", "-y", "-v", "error", "-xerror", "-i", str(path), "-map", "0:a:0", "-c", "copy",
                              *([] if codec == "mp3" else ["-movflags", "+faststart"]), str(target)], capture_output=True)
        if run.returncode == 0:
            return target
        target.unlink(missing_ok=True)
        target = target.with_suffix(".m4a")
    tell(STAGE, "convert")
    with only_one("convert.lock"):
        try:
            compatible_sound(path, target, ["-ac", "2"] if channels > 2 else [], anew=True)
        except subprocess.CalledProcessError:
            if no_room(Path(path)):
                raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))
            raise
    return target


# A Mac has a chip that makes H.264, five times as quick as libx264 and as good at these settings (VMAF within half a
# point, and files of about the same size). An Intel Mac can't be told how good, and the chip can say no to a film:
# too large, too small, or no chip at all in a virtual machine. Then libx264 does it. CRF 0 would give very large files
# that few programs open. 14 keeps the fine detail.
ENCODERS = (["h264_videotoolbox", "-q:v", "78", "-g", "250"], ["libx264", "-crf", "14", "-preset", "fast", "-threads", "6"])
# With a small picture the chip isn't quicker, and needs up to twice the space. This many points is a little over 480p.
SMALL_FILM = 500_000


# A WebM can say that its VP8 has the colours of HD. ffmpeg listens to what is inside the VP8, and that only knows television.
VP8_IN_HD = re.compile(r"Video: vp8\b.*[ (]bt709,")


def compatible_copy(path, target):
    """A film as QuickTime and Premiere want it: H.264 in 8-bit 4:2:0, with AAC."""
    told = probe(path)
    audio = re.findall(r"Stream #.*?: Audio: (\w+)", told)
    audio_args = ["-c:a", "copy"] if all(c == "aac" for c in audio) else ["-c:a", "aac", "-b:a", "320k"]
    # An mp4 with H.264 or HEVC is here for its name or one of its sounds. The picture stays, also in 10-bit or 4:2:2, and
    # so does sound that is fine.
    packed = "Input #0, mov," in told and codec_from_ffmpeg(told) in ("h264", "hevc")
    if packed:
        audio_args = ["-c:a", "copy", "-strict", "unofficial"]  # Or it no longer says that it is Dolby Vision.
        for i, codec in enumerate(audio):
            audio_args += [] if codec in ("aac", "alac", "ac3", "eac3") else [f"-c:a:{i}", "aac", f"-b:a:{i}", "320k"]
    unheard = VP8_IN_HD.search(told)
    # An old film often has a picture or two that can't be read. The rest is fine.
    strict = [] if Path(path).suffix.lower() in OLD_FILMS.values() else ["-xerror"]
    # Only what it comes in has to be another. Not for AVI, WMV and MPG: they don't always say when each picture is shown,
    # and copied over, the film jumps back and forth.
    if packed or re.search(r"Video: (?:h264\b[^\n]*\byuvj?420p|hevc\b[^\n]*\byuvj?420p(?:10le)?)\b", told) and not re.search(r"Input #0, (?:avi|asf|mpeg),", told):
        subprocess.run(["ffmpeg", "-nostdin", "-n", "-v", "error", "-i", str(path), "-map", "0:v:0", "-map", "0:a?", "-c:v", "copy",
                        *(["-tag:v", "hvc1"] if codec_from_ffmpeg(told) == "hevc" else []), *audio_args,
                        "-movflags", "+faststart", str(target)], check=True)
        return
    size = re.search(r"Video: [^\n]*?\b(\d{2,5})x(\d{2,5})\b", told)
    # The chip can read VP9 too, with a third of the work, and gives the very same picture. Not so for 10-bit, and of a
    # damaged AV1 film it makes a damaged picture without a word. It gives up when a film changes size along the way, as one
    # from a video call can. Then ffmpeg reads it, and the chip still writes.
    ways = [([], encoder) for encoder in ENCODERS]
    if size and int(size[1]) * int(size[2]) < SMALL_FILM:
        ways = ways[-1:]
    elif re.search(r"Video: vp9\b[^\n]*\byuv420p\b", told):
        ways = [(["-hwaccel", "videotoolbox"], ENCODERS[0])] + ways
    for reader, encoder in ways:
        last = encoder is ENCODERS[-1]
        run = subprocess.run([
            "ffmpeg", "-nostdin", "-n", "-v", "error", *strict, "-noautorotate", *reader, "-i", str(path),
            "-map", "0:v:0", "-map", "0:a?", "-c:v", *encoder, "-pix_fmt", "yuv420p",
            "-vf", "crop=trunc(iw/2)*2:trunc(ih/2)*2:0:0" + ",setparams=colorspace=bt709" * bool(unheard),  # H.264 has no odd sizes.
            "-fps_mode", "passthrough", "-enc_time_base:v", "demux", *audio_args, "-movflags", "+faststart", str(target)
        ], check=last, stderr=None if last else subprocess.DEVNULL)
        if run.returncode == 0:
            return
        Path(target).unlink(missing_ok=True)


# ---------------------------------------------------------------- what a file says about itself

# Web sites take the photographer's name and the caption out of nearly every picture. The page still has them, so
# they go back in: as XMP in pictures and films, which Photoshop, Bridge, Premiere and Finder read, and for films
# also as the tags QuickTime and Finder know. What the file says itself always comes first, and nothing is guessed:
# without a clear name for the photographer that field stays empty.
TOLD = ("caption", "credit", "author", "rights")  # What capture.js adds, as &grabbit-<name>=<text>.
MOST_SAID = 2000
SPACES = re.compile(r"\s+")
# XML has no room for these, and half a surrogate pair can't be written at all.
UNWRITABLE = re.compile("[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")


def one_line(text, most=MOST_SAID):
    text = SPACES.sub(" ", UNWRITABLE.sub("", text)).strip() if isinstance(text, str) else ""
    return text if len(text) <= most else text[:most].rsplit(" ", 1)[0] + "…"


def said_in(extras):
    """What the page says about the file, from the end of its link. {} when it says nothing."""
    parts = (part.partition("=") for part in extras.split(EXTRA)[1:])
    return {name: text for name, _, value in parts if name in TOLD and (text := one_line(unquote(value)))}


def said_as_sent(url):
    """The same, as it came, for another link to the same thing."""
    return "".join(EXTRA + part for part in url.partition(FROM_PAGE)[2].split(EXTRA)[1:] if part.partition("=")[0] in TOLD)


# "Foto:", "Photograph by", "Image source,", "Credit…". Not "Foto av" or "Bilde av": that is who's in it. Words that
# often say something else, like "Video: Se målet", count only when a known name follows.
CREDIT = re.compile(
    r"(?:^|(?<=[\s(\[.,;•|–—-]))(?:(?:(?P<sure>(?:(?:ill\.)?\w*foto(?:gra(?:f|v|fi|fie|fía|fia|fer|fen))?|photo(?:graph(?:er|s|y)?|s)?|(?:image|photo|picture|bild) ?credits?|credits?|courtesy(?: of)?))"
    r"|bild(?:e|er|rechte|quelle)?|images?|pictures?|illustra(?:sjon|tion|tör|tør|tor)|grafi[kc]k?s?|video|film|kilde|quelle|källa|(?:image |photo )?source|copyright)"
    r"(?:\s*(?:[:/©]|\.{3}|…)|\s+by\s*:?(?=\s)|(?:(?<=source)|(?<=credit)),|(?<=courtesy of)(?=\s))|(?P<sign>©|\(c\)(?=\s)))[\s:©]*", re.I)
# Who sells or passes on a picture, and words for not knowing. None of them took it.
AGENCY = re.compile(
    r"(?:the |via )?(?:ntb|getty(?: images)?|scanpix|ritzau(?: scanpix)?|afp(?: photo)?|ap(?: photo| images)?|(?:the )?associated press|reuters|epa(?:-efe)?|efe|tt|dpa|ansa|pa|lehtikuva"
    r"|bettmann|mary evans|nurphoto|sipa(?: usa)?|imago\w*|zuma\w*|anadolu(?: agency| ajansı)?|xinhua|tass|upi|picture[ -]alliance|bulls|gado|rex(?: features)?"
    r"|unsplash|pexels|pixabay|shutterstock|i?stock|alamy|flickr|wikimedia(?: commons)?|wikipedia|instagram|facebook|x|twitter|tiktok|youtube|google(?: maps| street view)?"
    r"|cnn|bbc|nrk|vg|dagbladet|aftenposten|nettavisen|bergens tidende|dr|svt|der spiegel|al jazeera|nasa|esa|datawrapper"
    r"|handout|pool|arkiv|archive|file|privat[et]?|privé|ukjent|unknown|uvisst|okänd|ukendt|anonym\w*|skjermdump|skjermbilde|screenshot|faksimile|press[e]?|redaksjonen)", re.I)
FIRM = re.compile(
    r"\b(?:images|media|news|press\w*|agenc\w+|pictures|photos?|photography|foto|stock|muse\w+|universi\w+|h[øo]gskole\w*|kommune|fylke\w*|archives?|\w*arkiv\w*|a/?s|asa|ab|ltd|inc|llc"
    r"|gmbh|group|politi\w*|police|department|ministry|institut\w*|foundation|newspapers?|studios?|films?|tech\w*|tv|hockey|club|klubb|fk|university|library|bibliotek\w*|lisens\w*|licen[sc]e\w*|\w+\.\w{2,3}"
    r"|international|national|american|european|nordic|global|world|united|norges|norsk[e]?|statens|station|hub|house|offices?|sheriff|developments?|discovery|bros|brothers|services?|county|state|government|entertainment"
    r"|courtesy|collection|corp|corporation|company|co|association|society|council|authority|cent(?:er|re)|court|embassy|church|school|college|academy|gallery|theatre|festival\w*|productions?|airlines?|airport"
    r"|hotels?|resorts?|zoo|editorial|sportswire|team|rf|kors|\w*(?:bank(?:en)?|forening(?:en)?|forbund(?:et)?|forlag(?:et)?|muse(?:um|et)|vesen(?:et)?|hjelp(?:en)?|direktorat(?:et)?|departement(?:et)?"
    r"|skolen?|sykehus(?:et)?|senter(?:et)?|teater|teatret|stiftelsen?|selskap(?:et)?))\b"
    r"|\d|[@#]", re.I)
PARTICLE = re.compile(r"(?:d[aeiou]s?|del|della|den|der|van|von|zu|af|av|la|le|bin|ibn|al|el|y|ten|ter|st\.?)", re.I)
LICENCE = re.compile(r"\b(?:CC[ -]BY(?:[ -](?:SA|NC|ND))*(?:[ -]\d\.\d)?|CC0(?: 1\.0)?|public domain)\b", re.I)
# "Photo: 26 December 2026" says when, not who.
WHEN = re.compile(r"[\W\d]*|\d{1,2}\W+[^\W\d]+\W+\d{4}\W*|[^\W\d]+ \d{1,2}\W+\d{4}\W*")
MADE_OF = re.compile(r"\s*(?:/|,|;|\||•|\s[-–—]\s|\bvia\b)\s*", re.I)


def photographers(credit):
    """Whoever in a credit is a person: "Kirsty O'Connor / AFP / NTB" gives ["Kirsty O'Connor"]. [] when that isn't clear."""
    for part in MADE_OF.split(re.sub(r"[(\[][^)\]]*[)\]]", " ", credit)):
        people = [one_line(p).strip(" .:") for p in re.split(r"\s+(?:og|and|och|und|&)\s+", part)]
        people = [p for p in people if p]
        if people and all(is_person(p) for p in people):
            return people
    return []


def is_person(name):
    words = name.split()
    named = [w for w in words if w[0].isupper() and re.fullmatch(r"[^\W\d_][\w'’.\-]*", w)]
    return (2 <= len(words) <= 5 and len(named) >= 2 and not AGENCY.fullmatch(name) and not FIRM.search(name)
            and all(w in named or PARTICLE.fullmatch(w) for w in words))


def without_label(text):
    """A credit without the "Foto:" in front, or the brackets around it."""
    text = re.sub(r"^\d+:\d\d\W+", "", text)  # How long the film is.
    text = re.sub(r"^\W*(?i:foto(?:graf)?|photo(?:graph(?:er)?)?) (?=[^\W\d_a-zæøå])", "", text)  # "Fotograf Ola Nordmann".
    while True:
        bare = text.strip(" .,;|•-–—/")
        if bare[:1] + bare[-1:] in ("()", "[]") and not re.search(r"[)\]].", bare):
            bare = bare[1:-1]
        found = CREDIT.match(bare)
        bare = bare[found.end():] if found else bare
        if bare == text:
            return re.sub(r"^file: ", "", bare, flags=re.I)
        text = bare


def known_name(text):
    """Whether text is nothing but who made something: a person, an agency, or both."""
    parts = [p for p in MADE_OF.split(text.strip(" .)]")) if p]
    return bool(parts) and len(text) < 100 and all(AGENCY.fullmatch(p) or is_person(p) for p in parts)


def split_caption(caption):
    """(the caption, the credit at the end or start of it, as it is written there). The credit is "" when it has none."""
    bracket = re.search(r"\s*[(\[]([^()\[\]]*(?:\([^()]*\))?[^()\[\]]*)[)\]]\W*$", caption)
    if bracket:
        inside = bracket[1]
        if CREDIT.match(inside) or any(AGENCY.fullmatch(p.strip()) for p in MADE_OF.split(re.sub("^file: ", "", inside, flags=re.I))):
            if len(inside) <= 160 and not re.fullmatch(r"(?:file|archive|arkiv) (?:photo|picture|image|foto)|arkiv|file|archive", inside.strip(), re.I):
                return caption[:bracket.start()].strip(), inside
    # What follows can have labels of its own: "Illustrasjon: A / Foto: B / NTB".
    labels = [m for m in CREDIT.finditer(caption) if not WHEN.fullmatch(caption, m.end())
              and (m["sign"] or known_name(CREDIT.sub("", caption[m.end():]))
                   or m["sure"] and (re.match(r"[^\W_a-zæøåäöü]|[@\[]", caption[m.end():]) or AGENCY.match(caption, m.end())))]
    if labels:
        # "Foto: Foto: Privat" is one, and so is "Foto: A / AP. Foto: B / AFP".
        first = labels[-1]
        for earlier in reversed(labels[:-1]):
            if len(caption[earlier.end():first.start()]) > 60:
                break
            first = earlier
        rest = caption[first.start():]
        if len(rest) <= 160 and not re.search(r"[.!?]\s+\w+(?:\s+[a-zæøå]\w*){3}", rest):
            return caption[:first.start()].strip(" ([-–—|•"), rest
    if slash := re.search(r"\s(?:REUTERS|AFP|AP|EPA)/[A-Z][\w .'’-]{3,60}$", caption):
        return caption[:slash.start()].strip(), slash[0].strip()
    return caption, ""


def described_by(said):
    """What to write in a file, from what the page says about it: {creator: [names], credit, caption, rights}."""
    caption, credit, author, rights = (said.get(name, "") for name in TOLD)
    caption, written = split_caption(caption)
    if LICENCE.search(credit) or re.match(r"lisens|licen[sc]e", credit, re.I):
        rights, credit = rights or credit, ""
    author = without_label(author)
    if author and author.lower() not in credit.lower():
        credit = author  # Any other words there are about the picture.
    if written and not author:
        credit = written  # The one people read, right under it.
    # "Getty Images/File" and "AP Photo / NTB" are names, not labels.
    names = re.sub(r"\b([A-Z]\w+) (?:Images?|Photos?|Pictures?)(?=\s*/)", r"\1", credit)
    several = len(CREDIT.findall(names)) > 1 and not re.match(r"\W*(\w+)\W+\1\b", names, re.I)
    late = CREDIT.search(names)
    # Whoever a picture is a courtesy of has it, and seldom took it.
    lent = re.search(r"^\W*(?:\w+:\s*)?courtesy\b", credit, re.I)
    people = [] if several or lent else photographers(without_label(names[late.start():] if late else names))
    if not people and author and not AGENCY.fullmatch(author) and not FIRM.search(author) and len(author) < 60 and "/" not in author and not re.fullmatch("[A-ZÆØÅ]{2,6}", author):
        people = [author]
    credit = without_label(credit)
    if WHEN.fullmatch(credit):
        credit = ""
    if len(credit) > 6:  # Pages often say it twice, in the caption as well.
        caption = re.sub(rf"^{re.escape(credit)}\W*\s(?=[^\W\d_a-zæøå])|(?<=[.!?»”\"])\s*{re.escape(credit)}\W*$", "", caption) or caption
    if licence := not rights and LICENCE.search(" ".join(said.values())):
        rights = licence[0]
    if without_label(caption).lower() == credit.lower() or len(caption) < 3:
        caption = ""
    found = {"creator": people, "credit": one_line(credit, 200), "caption": caption, "rights": rights}
    return {name: value for name, value in found.items() if value}


# The photographer's name and the rest of it, as XMP. https://developer.adobe.com/xmp/docs/XMPNamespaces/
XAP = b"http://ns.adobe.com/xap/1.0/\0"
XMP_BOX = bytes.fromhex("be7acfcb97a942e89c71999491e3afac")  # Where an mp4 has it.
XMP_START = ('<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?>\n<x:xmpmeta xmlns:x="adobe:ns:meta/">\n'
             '<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">\n')
XMP_END = '</rdf:RDF>\n</x:xmpmeta>\n<?xpacket end="w"?>'
XMP_NAMES = ('xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:photoshop="http://ns.adobe.com/photoshop/1.0/" '
             'xmlns:xmpRights="http://ns.adobe.com/xap/1.0/rights/"')


def xmp(said, old=b""):
    """said as an XMP packet. old is the one the file has: all of that stays, and what it has already isn't
    written again. None when there is nothing to add, or old can't be read."""
    old = old.decode()
    texts = lambda values, kind: f"<rdf:{kind}>" + "".join(
        f'<rdf:li{" xml:lang=" + chr(34) + "x-default" + chr(34) if kind == "Alt" else ""}>{escape(v)}</rdf:li>' for v in values) + f"</rdf:{kind}>"
    page, rights = said.get("page"), said.get("rights")
    licence = re.search(r"https?://\S+", rights or "")
    fields = {
        "dc:creator": said.get("creator") and texts(said["creator"], "Seq"),
        "photoshop:Credit": escape(said.get("credit", "")),
        "dc:title": said.get("title") and texts([said["title"]], "Alt"),
        "dc:description": said.get("caption") and texts([said["caption"]], "Alt"),
        "dc:rights": rights and texts([rights], "Alt"),
        "xmpRights:WebStatement": licence and escape(licence[0]),
        "dc:date": said.get("date") and texts([said["date"]], "Seq"),
        "dc:source": page and escape(page),
        "photoshop:Source": page and escape(page),  # The one Photoshop and Preview show.
    }
    new = "\n".join(f"<{name}>{value}</{name}>" for name, value in fields.items()
                    if value and not re.search(rf"[<\s]{name}[\s=>/]", old))
    if not new:
        return None
    about = re.search(r"""rdf:about\s*=\s*(?:"([^"]*)"|'([^']*)')""", old)
    new = f'<rdf:Description rdf:about="{(about[1] or about[2] or "") if about else ""}" {XMP_NAMES}>\n{new}\n</rdf:Description>\n'
    if not old:
        return (XMP_START + new + XMP_END).encode()
    before, end, after = old.rpartition("</rdf:RDF>")
    return (before + new + end + after).encode() if end else None


def jpeg_with(data, said):
    at, put, old = 2, 2, None
    while data[at] == 0xFF and not (data[at + 1] in (0, 1, 0xD9, 0xDA) or 0xD0 <= data[at + 1] <= 0xD8):
        end = at + 2 + int.from_bytes(data[at + 2:at + 4], "big")
        if data[at + 1] == 0xE1 and data.startswith(XAP, at + 4):
            old = (at, end)
            break
        if data[at + 1] == 0xE0 or data.startswith(b"Exif\0", at + 4):
            put = end
        at = end
    start, end = old or (put, put)
    packet = xmp(said, data[start + 4 + len(XAP):end] if old else b"")
    if not packet or len(packet) + len(XAP) + 2 > 0xFFFF:
        return None
    return data[:start] + b"\xff\xe1" + (len(packet) + len(XAP) + 2).to_bytes(2, "big") + XAP + packet + data[end:]


def png_with(data, said):
    keyword, at, old = b"XML:com.adobe.xmp\0", 8, None
    while at < len(data) and data[at + 4:at + 8] != b"IEND":
        end = at + 12 + int.from_bytes(data[at:at + 4], "big")
        if data[at + 4:at + 8] == b"iTXt" and data.startswith(keyword, at + 8):
            old = (at, end)
        at = end
    if at >= len(data):
        return None  # Not whole.
    start, end = old or (33, 33)  # Right after the header, which is always as long.
    before = b""
    if old:
        rest = data[start + 8 + len(keyword):end - 4]
        if rest[0]:
            return None  # Compressed.
        before = rest[2:].split(b"\0", 2)[2]
    packet = xmp(said, before)
    if not packet:
        return None
    chunk = b"iTXt" + keyword + b"\0\0\0\0" + packet
    return data[:start] + (len(chunk) - 4).to_bytes(4, "big") + chunk + zlib.crc32(chunk).to_bytes(4, "big") + data[end:]


def webp_with(data, said):
    chunks, at = [], 12
    while at + 8 <= len(data):
        size = int.from_bytes(data[at + 4:at + 8], "little")
        chunks.append((data[at:at + 4], data[at + 8:at + 8 + size]))
        at += 8 + size + size % 2
    names = [name for name, _ in chunks]
    packet = xmp(said, dict(chunks).get(b"XMP ", b""))
    if not packet:
        return None
    if names[0] != b"VP8X":  # The simple kind has no room for it. This header has: what is in the file, and its size.
        name, body = chunks[0]
        if name == b"VP8L":
            bits = int.from_bytes(body[1:5], "little")
            wide, high, clear = bits & 0x3FFF, bits >> 14 & 0x3FFF, bits >> 28 & 1
        else:
            wide, high, clear = (int.from_bytes(body[6:8], "little") & 0x3FFF) - 1, (int.from_bytes(body[8:10], "little") & 0x3FFF) - 1, 0
        chunks.insert(0, (b"VP8X", bytes([clear << 4, 0, 0, 0]) + wide.to_bytes(3, "little") + high.to_bytes(3, "little")))
    chunks[0] = (b"VP8X", bytes([chunks[0][1][0] | 4]) + chunks[0][1][1:])
    chunks = [c for c in chunks if c[0] != b"XMP "] + [(b"XMP ", packet)]
    body = b"WEBP" + b"".join(name + len(b).to_bytes(4, "little") + b + b"\0" * (len(b) % 2) for name, b in chunks)
    return b"RIFF" + len(body).to_bytes(4, "little") + body


WRITERS = {"image/jpeg": jpeg_with, "image/png": png_with, "image/webp": webp_with}


def film_with(path, said):
    """Adds what is known to an mp4: as the tags QuickTime and Finder show, and as XMP for Premiere at the end of
    it. The picture and the sound stay as they are."""
    with contextlib.suppress(ImportError):
        folder = str(vendor_with("yt_dlp") or "")
        if folder and folder not in sys.path:
            sys.path.append(folder)
        from mutagen.mp4 import MP4
        film = MP4(path)
        tags = {"\xa9nam": said.get("title"), "\xa9ART": said.get("artist") or ", ".join(said.get("creator", [])) or said.get("credit"),
                "desc": said.get("caption"), "\xa9day": said.get("date"), "\xa9cmt": said.get("page"), "cprt": said.get("rights")}
        if film.tags is None:
            film.add_tags()
        for name, text in tags.items():
            if text and name not in film.tags:
                film.tags[name] = [text]
        film.save()
    parts = film_parts(path)
    if parts and (b"uuid", XMP_BOX) not in parts and (packet := xmp(said)):
        with open(path, "ab") as f:
            f.write((len(packet) + 24).to_bytes(4, "big") + b"uuid" + XMP_BOX + packet)


def film_parts(path):
    """The parts an mp4 is made of: their names, each with the 16 bytes that come next. [] when they don't fill the
    file exactly. Then something put at the end of it would end up in the last one."""
    found, at = [], 0
    with open(path, "rb") as f:
        size = f.seek(0, 2)
        while at < size:
            f.seek(at)
            head = f.read(32)
            length = int.from_bytes(head[:4], "big")
            if length == 1:
                length = int.from_bytes(head[8:16], "big")
            if length < 8 or at + length > size:
                return []
            found.append((head[4:8], head[8:24]))
            at += length
    return found


def told_by(path):
    """What a JPEG says about itself in the older way news agencies use (IPTC), which sips leaves out."""
    data = path.read_bytes()
    start = data.find(b"8BIM\x04\x04", 0, 1 << 20)
    if data[:2] != b"\xff\xd8" or start < 0:
        return {}
    at = start + 6 + (data[start + 6] + 2 & ~1)  # A name, of an even length with the byte that counts it.
    block, found, at = data[at + 4:at + 4 + int.from_bytes(data[at:at + 4], "big")], {}, 0
    while block[at:at + 1] == b"\x1c" and at + 5 <= len(block):
        size = int.from_bytes(block[at + 3:at + 5], "big")
        if block[at + 1] == 2:
            found.setdefault(block[at + 2], []).append(block[at + 5:at + 5 + size])
        at += 5 + size
    first = lambda number: one_line((found.get(number) or [b""])[0].decode("utf-8" if is_utf8(found) else "mac-roman"))
    return {"creator": [x for x in [first(80)] if x], "credit": first(110), "caption": first(120), "rights": first(116), "title": first(5)}


def is_utf8(found):
    try:
        b" ".join(x for values in found.values() for x in values).decode()
    except UnicodeDecodeError:
        return False
    return True


# What cameras and programs put in the field for the caption.
NO_CAPTION = re.compile(r"olympus digital camera|sony dsc|<nil>|digital camera|dcim|default|screenshot|untitled|\S*|.*\.(?:jpe?g|png|webp|tiff?|psd)", re.I)


def own_words(paths):
    """What these pictures say about themselves: {path: {creator, credit, caption, rights, title}}."""
    asked, found = {p.name: p for p in paths}, {}
    for start in range(0, len(paths), 50):
        text = subprocess.run(["/usr/bin/sips", "-g", "artist", "-g", "copyright", "-g", "description", *map(str, paths[start:start + 50])],
                              capture_output=True, text=True, errors="replace").stdout
        for part in re.split(r"^(?=/)", text, flags=re.M):
            path = asked.get(os.path.basename(part.split("\n", 1)[0]))
            if path:
                said = {name: one_line(value) for name, value in re.findall(r"^  (artist|copyright|description): (.*(?:\n(?!  \w+: |/).*)*)", part, re.M)}
                said = {name: value for name, value in said.items() if value != "<nil>"}
                found[path] = {"creator": [said["artist"]] if said.get("artist") else [], "rights": said.get("copyright", ""), "caption": said.get("description", "")}
    for path in paths:
        old = told_by(path) if path.suffix.lower() in (".jpg", ".jpeg") else {}
        both = {**found.get(path, {}), **{name: value for name, value in old.items() if value}}
        if NO_CAPTION.fullmatch(both.get("caption", "")):
            both["caption"] = ""
        found[path] = {name: value for name, value in both.items() if value}
    return found


def write_in(files):
    """Adds to each file what is known about it: {path: what described_by() gives, and where it is from}. Neither
    the picture nor the sound changes, and whatever goes wrong here, the file is kept as it came."""
    pictures = [p for p in files if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")]
    try:
        own = own_words(pictures)
    except Exception:
        own = {}
    for path, said in files.items():
        said = {**said, **own.get(path, {})}
        named = own.get(path, {}).get("creator", [])
        if named and "credit" not in own[path] and (account_tag(named[0]) or "?").lower() not in (account_tag(said.get("credit"), 200) or "").lower():
            said.pop("credit", None)  # The page and the file don't say the same. Then the file knows best.
        fresh = path.with_name(path.name + ".new")
        try:
            if path.suffix.lower() in (".mp4", ".m4v") or ONLY_SOUND and path.suffix.lower() == ".m4a":
                film_with(path, said)
            elif path in pictures and (writer := WRITERS.get(mime_type(path))) and (data := writer(path.read_bytes(), said)):
                fresh.write_bytes(data)
                os.replace(fresh, path)
        except Exception:
            fresh.unlink(missing_ok=True)


# WebP and AVIF are what sites send browsers, to save time. Many programs can't open them, Premiere among them.
WEB_PICTURES = (".webp", ".avif", ".jxl")


def see_through(path):
    """Whether any of a picture can be seen through. Many that could be are as solid as any photo."""
    with tempfile.TemporaryDirectory(dir=path.parent, prefix=".clear-") as folder:
        target = Path(folder, "picture.bmp")
        subprocess.run(["/usr/bin/sips", "-s", "format", "bmp", str(path), "--out", str(target)], capture_output=True)
        data = target.read_bytes() if target.is_file() else b""
    if data[:2] != b"BM" or struct.unpack_from("<H", data, 28)[0] != 32:
        return True  # Nobody knows, and PNG keeps everything.
    return min(data[struct.unpack_from("<I", data, 10)[0] + 3::4], default=0) < 240


def lossless(path):
    """Whether a picture is a WebP that came without loss. A colour profile comes before what says so, and can be long."""
    with open(path, "rb") as f:
        name, at = f.read(16)[12:], 12
        while name and name not in (b"VP8L", b"VP8 ", b"ALPH", b"ANMF"):
            size = int.from_bytes(f.read(4), "little")
            at += 8 + size + size % 2
            f.seek(at)
            name = f.read(4)
    return name == b"VP8L"


def everyday_pictures(paths):
    """JPEG or PNG copies of those that are WebP, AVIF or JPEG XL: {path: the copy}. PNG for what can be seen through, and for
    what came without loss. An animation stays as it is."""
    paths, copies = [p for p in paths if p.suffix.lower() in WEB_PICTURES and not moves(p)], {}
    # So does one that is huge. A small file can be made to take many gigabytes to open, and there are eight at a time.
    sizes = picture_sizes(paths)
    paths = [p for p in paths if math.prod(sizes.get(p, [])) < 150e6]
    clear = set()
    for start in range(0, len(paths), 50):
        text = subprocess.run(["/usr/bin/sips", "-g", "hasAlpha", *map(str, paths[start:start + 50])], capture_output=True, text=True, errors="replace").stdout
        clear |= {os.path.basename(name) for name in re.findall(r"^(/.*)\n\s+hasAlpha: yes", text, re.M)}

    def suffix(path):
        return ".png" if lossless(path) or path.name in clear and see_through(path) else ".jpg"

    def make(group):
        folder, some = group
        folder.mkdir()
        how = ["png"] if folder.suffix == ".png" else ["jpeg", "-s", "formatOptions", "95"]
        for part in (some, *([path] for path in some)):  # One that can't be read doesn't stop the others.
            if left := [str(path) for path in part if not (folder / (path.stem + folder.suffix)).exists()]:
                subprocess.run(["/usr/bin/sips", "-s", "format", *how, *left, "--out", str(folder)], capture_output=True)

    if not paths:
        return copies
    with tempfile.TemporaryDirectory(dir=paths[0].parent, prefix=".copies-") as tmp, concurrent.futures.ThreadPoolExecutor(AT_ONCE) as pool:
        # sips takes many at a time, and gives each copy the name of what it was made of.
        groups = {}
        for number, (path, kind) in enumerate(zip(paths, pool.map(suffix, paths))):
            groups.setdefault(Path(tmp, f"{number % AT_ONCE}{path.suffix}{kind}"), []).append(path)
        list(pool.map(make, groups.items()))
        for folder, some in groups.items():
            for path in some:
                made, target = folder / (path.stem + folder.suffix), path.with_name(path.stem + folder.suffix)
                if made.is_file() and made.stat().st_size:
                    copies[path] = made.rename(target if not os.path.lexists(target) else path.with_name(path.name + folder.suffix))
    return copies


def as_wanted(files, folder, config):
    """Converts what many programs can't open, into a folder. Returns {file: the new one}, and those that couldn't be:
    {file: whether that was for want of room}."""
    pictures = config.get("commonPictures") is not False
    ready, left = everyday_pictures(files) if pictures else {}, {}
    for i, p in enumerate(files, 1):
        if p.suffix.lower() in WEB_PICTURES:
            if pictures and p not in ready and not moves(p) and no_room(p):  # Others that can't be read are kept without a word.
                left[p] = True
        elif config.get("quality", "compatible") == "compatible" and ((sound := other_sound(p)) or needs_conversion(p)):
            converted = Path(folder) / f"converted-{i}{sound or '.mp4'}"
            tell(STAGE, "convert")
            try:
                with only_one("convert.lock"):
                    (compatible_sound if sound else compatible_copy)(p, converted)
                ready[p] = converted
            except (subprocess.CalledProcessError, OSError):
                left[p] = no_room(p)
                converted.unlink(missing_ok=True)  # The next one may need the room.
    return ready, left


def wait_for_room(path, said, config):
    """Notes that a file wasn't converted for want of room. The next grab of it tries again."""
    note(path, "-w", json.dumps(said if config.get("details") is not False else {}), name=CROWDED)


def convert_waiting(files, config):
    """Converts those of these saved files that there wasn't room to convert at the time. The new one takes the place of
    the old one. Returns the files, the new ones among them, and those there still isn't room to convert."""
    # On the drive they are on: someone can have chosen a folder on another one for their kind.
    known = sorted(places(), key=lambda place: -len(place.parts))
    home = {p: next((place for place in known if place in p.parents), ROOT) for p in files}
    every, new, still = {}, [], []
    for place in dict.fromkeys(home.values()):
        some = [p for p in files if home[p] == place]
        after, made, left = convert_there(place, some, config)
        every.update(zip(some, after))
        new, still = new + made, still + left
    return [every[p] for p in files], new, still


def convert_there(place, files, config):
    pictures, films = config.get("commonPictures") is not False, config.get("quality", "compatible") == "compatible"
    asked = [p for p in files if (pictures if p.suffix.lower() in WEB_PICTURES else films and p.suffix.lower() not in GENERIC_IMAGE)]
    waiting = {p: said for p in asked if os.access(p, os.W_OK) and (said := note(p, "-p", name=CROWDED))}  # Not one that is locked.
    if not waiting:
        return files, [], []
    new = {}
    try:
        with tempfile.TemporaryDirectory(dir=place, prefix=".grabbit-") as tmp:
            # The copy of a picture comes next to it, so that is made from one in here.
            here = {p: Path(shutil.copyfile(p, Path(tmp, f"{i}{p.suffix}"))) if p.suffix.lower() in WEB_PICTURES else p
                    for i, p in enumerate(waiting)}
            ready, left = as_wanted(list(here.values()), tmp, config)
            if config.get("details") is not False:
                write_in({ready[at]: json.loads(waiting[p]) for p, at in here.items() if at in ready})
            for p, at in here.items():
                if at not in ready:
                    if not left.get(at):  # Room isn't what it needs.
                        note(p, "-d", name=CROWDED)
                    continue
                copy_notes(p, ready[at])
                note(ready[at], "-d", name=CROWDED)
                if at != p and not note(p, "-p", name=ORIGINAL):  # A picture on a page is known by this.
                    note(ready[at], "-w", fingerprint(p), name=ORIGINAL)
                target = p.with_suffix(ready[at].suffix)
                with defer_stop():
                    if target == p:
                        os.replace(ready[at], p)
                    elif publish(ready[at], target):
                        p.unlink()
                    else:  # Someone else's file has that name.
                        note(p, "-d", name=CROWDED)
                        continue
                    new[p] = target
            still = [p for p, at in here.items() if left.get(at)]
    except OSError as e:  # Not even room to try, or a file that is locked.
        still = [p for p in waiting if p not in new] if e.errno in (errno.ENOSPC, errno.EDQUOT) else []
    return [new.get(p, p) for p in files], list(new.values()), still


# What a link says that nobody else needs: who you are, where you came from, and keys that let you in.
TRACKING = re.compile(r"utm_\w+|\w*clk?id|igsh\w*|si|mc_[ce]id|mkt_tok|_hs\w+|_g[al]|ref|ref_src|at_\w+|xtor|sid|auth\w*|invit\w*|code|pwd|otp|ticket|email|state"
                      r"|\w*(?:token|session|sessid|secret|credential|signature|jwt|nonce|share)\w*|\w*pass(?:w\w*|code|key)?"
                      r"|(?:x_)?(?:api|access|private|resource|rl)?_?key", re.I)


def page_to_name(page):
    """The page something was on, as it goes in the file. That can be passed on, so nothing personal goes with it."""
    if not re.fullmatch(r"https?://\S+", page or ""):
        return ""
    u = urlsplit(page)
    personal = lambda name: name.lower() in SIGNATURES or TRACKING.fullmatch(re.sub(r"\W+", "_", name))
    # Also when it is in a link inside this one.
    keep = "".join(part for part in re.findall("[^&;]*[&;]?", u.query) if not any(
        personal(inner.partition("=")[0]) for inner in re.split("[?&;]", unquote(unquote(part))))).rstrip("&;")
    path = re.sub(r"(?i);\w{0,9}sessionid=[^/;]*", "", u.path)
    return f"{u.scheme}://{u.netloc.rpartition('@')[2]}{path}" + ("?" + keep if keep else "")


def from_downloader(meta):
    """What a downloader knows about a post, in the words used here."""
    text = lambda *names: next((t for n in names if (t := one_line(re.sub(r"<[^<>]+>", " ", meta[n]) if isinstance(meta.get(n), str) else ""))), "")
    # Only Bluesky has "text", which is the post. The description there is what a picture shows, for those who can't see it.
    title, caption = text("title"), text("text", "description", "content", "caption", "closeup_description", "selftext", "body")
    who = text("uploader", "channel")
    title = title.removeprefix(who + " - ") if who else title
    if re.match(r"(?:video|reel|post|photo|story|clip) by |(?:untitled|photos?|videos?)$|[\d.,]+[KM]? (?:views|reactions)\b", title, re.I):
        title = ""  # The site's name for something without one.
    if len(title) > 100 and not caption:
        caption = title
    if caption.startswith(title.rstrip(" .…")):
        title = ""
    when = re.match(r"(\d{4})-?(\d\d)-?(\d\d)", str(meta.get("upload_date") or meta.get("date") or meta.get("post_date") or ""))
    found = {"title": title[:300], "caption": caption, "rights": text("license"), "date": "-".join(when.groups()) if when else ""}
    return {name: value for name, value in found.items() if value}


def site_name(site):
    return re.sub(r"\s*\(.*\)$", "", site["name"])  # "X (Twitter)".


def known_about(post, tmp, sub, files, account):
    """What is known about each file that came: {path: what write_in() takes}."""
    said = described_by(post.get("about") or {})
    site, known, lines = post["site"], {}, []
    if sub == "v":
        with contextlib.suppress(OSError):
            lines = (Path(tmp) / ACCOUNT_FILE).read_text(errors="replace").splitlines()
        with contextlib.suppress(ValueError, IndexError, AttributeError):
            site = site_in(json.loads(lines[0])) or site if site.get("key") != "Web" else site
    if account and site.get("key") != "Web":
        handle = account if account.startswith(("@", "u/")) or " " in account else {"Reddit": "u/", "LinkedIn": ""}.get(site["name"], "@") + account
        said.setdefault("credit", f"{handle} / {site_name(site)}")
    if account and sub == "v":
        said["artist"] = account
    if sub == "p" and site.get("key") == "Bluesky":  # What page_main() read there is the post itself.
        with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
            record = json.loads((Path(tmp) / "p-page.html").read_text(errors="replace"))["thread"]["post"]["record"]
            lines = [json.dumps({"text": record["text"], "date": record.get("createdAt")})]
    elif sub == "p":
        with contextlib.suppress(OSError):
            lines = [(Path(tmp) / WORDS_FILE).read_text()]
    own = None
    for i, path in enumerate(files):
        meta = {}
        with contextlib.suppress(OSError, ValueError, IndexError):
            meta = json.loads(path.with_name(path.name + ".json").read_text(errors="replace") if sub == "g"
                              else lines[i if len(lines) == len(files) else -1])
        if sub == "g" and isinstance(meta, dict):
            # After the song in a pin, gallery-dl calls all the rest by the name of the song.
            if "audio_url" not in meta:
                own = meta.get("title") if own is None else own
            elif path.suffix.lower() not in SOUND:
                meta["title"] = own if own is not None else meta.get("grid_title")
        meta = from_downloader(meta) if isinstance(meta, dict) else {}
        known[path] = {**meta, **said, "page": page_to_name(post["source"])}
    return known


# The browsers whose login Grabbit can use, and where each keeps its cookies, under the home folder.
COOKIE_STORES = {
    "aside": ["Library/Application Support/Aside/*/Cookies",
              "Library/Application Support/Aside/*/Network/Cookies"],
    "chrome": ["Library/Application Support/Google/Chrome/*/Cookies",
               "Library/Application Support/Google/Chrome/*/Network/Cookies"],
    "chromium": ["Library/Application Support/Chromium/*/Cookies",
                 "Library/Application Support/Chromium/*/Network/Cookies"],
    "brave": ["Library/Application Support/BraveSoftware/Brave-Browser/*/Cookies",
              "Library/Application Support/BraveSoftware/Brave-Browser/*/Network/Cookies"],
    "edge": ["Library/Application Support/Microsoft Edge/*/Cookies",
             "Library/Application Support/Microsoft Edge/*/Network/Cookies"],
    "vivaldi": ["Library/Application Support/Vivaldi/*/Cookies",
                "Library/Application Support/Vivaldi/*/Network/Cookies"],
    "opera": ["Library/Application Support/com.operasoftware.Opera/Cookies",
              "Library/Application Support/com.operasoftware.Opera/Network/Cookies",
              "Library/Application Support/com.operasoftware.Opera/*/Cookies",
              "Library/Application Support/com.operasoftware.Opera/*/Network/Cookies"],
    "arc": ["Library/Application Support/Arc/User Data/*/Cookies",
            "Library/Application Support/Arc/User Data/*/Network/Cookies"],
    "dia": ["Library/Application Support/Dia/User Data/*/Cookies",
            "Library/Application Support/Dia/User Data/*/Network/Cookies"],
    "comet": ["Library/Application Support/Comet/*/Cookies",
              "Library/Application Support/Comet/*/Network/Cookies"],
    "firefox": ["Library/Application Support/Firefox/Profiles/*/cookies.sqlite"],
    "safari": ["Library/Containers/com.apple.Safari/Data/Library/Cookies/Cookies.binarycookies",
               "Library/Cookies/Cookies.binarycookies"],
}


# Chromium browsers that yt-dlp and gallery-dl don't know: their folder, and their name in Keychain.
OWN_BROWSERS = {"aside": ("Aside", "Aside"), "arc": ("Arc/User Data", "Arc"),
                "dia": ("Dia/User Data", "Dia"), "comet": ("Comet", "Comet")}


def has_cookies(browser):
    home = Path.home()
    return any(next(home.glob(pattern), None) for pattern in COOKIE_STORES.get(browser, []))


def cookie_file():
    """An empty file for cookies. Not in the save folder, which may sync to the cloud.
    Readable only by you, gone on exit."""
    handle, name = tempfile.mkstemp(prefix="grabbit-cookies-", suffix=".txt")
    os.close(handle)
    atexit.register(lambda: os.path.exists(name) and os.unlink(name))
    return Path(name)


# Why the login couldn't be read this time, for explain().
cookie_problem = None


def cookie_args(config, *urls):
    """Borrow the login for these links' sites from a browser's cookies, only when the user chose one in
    Settings. Reading them can make macOS ask for the Keychain password, so this is never on by default, and
    it is done here and not by the downloaders: they are stopped when nothing arrives for a while, in the
    middle of someone typing. One at a time, so several grabs don't ask at once.
    A browser that isn't on this Mac is skipped: asking for it would fail every download."""
    global cookie_problem
    browser = str(config.get("cookiesFrom") or "").lower()
    if not has_cookies(browser):
        return []
    try:
        with only_one("login.lock", browser):
            return ["--cookies", site_cookies(cookie_file(), urls, browser)]
    except Exception as e:  # Keychain refused, locked database, a change in the browser
        cookie_problem = f"Could not read browser cookies: failed to decrypt ({type(e).__name__})"
        return []


def site_domain(url):
    """instagram.com for https://www.instagram.com/p/…, so only that site's cookies are copied."""
    parts = (urlsplit(url).hostname or "").lower().split(".")
    keep = 3 if len(parts) > 2 and parts[-2] in {"co", "com", "org", "net", "ac", "gov"} else 2
    return ".".join(parts[-keep:])


# What each browser built on Chromium calls itself in Keychain, where the key to its cookies is.
KEY_NAMES = {"aside": "Aside", "arc": "Arc", "dia": "Dia", "comet": "Comet", "chrome": "Chrome", "chromium": "Chromium",
             "brave": "Brave", "edge": "Microsoft Edge", "vivaldi": "Vivaldi", "opera": "Opera"}


def chromium_cookies(browser, wanted):
    """The cookies for the sites that wanted() picks, as the lines of a cookies.txt. The same as yt-dlp finds, which spends
    half a second on loading and on looking through all of the browser's files."""
    import ctypes
    import sqlite3
    newest = max((p for pattern in COOKIE_STORES[browser] for p in Path.home().glob(pattern)), key=lambda p: p.stat().st_mtime)
    with tempfile.TemporaryDirectory(prefix="grabbit-cookies-") as tmp:
        with contextlib.closing(sqlite3.connect(shutil.copy(newest, tmp))) as store:
            version = int(store.execute("SELECT value FROM meta WHERE key = 'version'").fetchone()[0])
            rows = [row for row in store.execute("SELECT host_key, path, is_secure, expires_utc, name, value, encrypted_value FROM cookies")
                    if wanted(row[0].lstrip("."))]
    key, lines = None, {}
    for host, folder, secure, expires, name, value, hidden in rows:
        if hidden and not value:
            if key is None:
                name_there = KEY_NAMES[browser]
                asked = subprocess.run(["/usr/bin/security", "find-generic-password", "-w", "-a", name_there, "-s", name_there + " Safe Storage"],
                                       capture_output=True)
                key = b"" if asked.returncode else hashlib.pbkdf2_hmac("sha1", asked.stdout.rstrip(b"\n"), b"saltysalt", 1003, 16)
            if not key and hidden[:3] == b"v10":
                continue
            if hidden[:3] == b"v10":
                out, size = ctypes.create_string_buffer(len(hidden)), ctypes.c_size_t()
                failed = ctypes.CDLL("/usr/lib/libSystem.B.dylib").CCCrypt(  # AES-128 in CBC mode, with PKCS7 padding.
                    1, 0, 1, key, ctypes.c_size_t(16), b" " * 16, hidden[3:], ctypes.c_size_t(len(hidden) - 3), out,
                    ctypes.c_size_t(len(hidden)), ctypes.byref(size))
                hidden = b"" if failed else out.raw[32 if version >= 24 else 0:size.value]  # First what site it is for, hashed.
                if failed:
                    continue
            try:
                value = hidden.decode()
            except UnicodeDecodeError:
                continue
        lines[host, folder, name] = "\t".join((host, "TRUE" if host.startswith(".") else "FALSE", folder, "TRUE" if secure else "FALSE",
                                               str(expires or 0), name, value))
    return list(lines.values())


def site_cookies(path, urls, browser):
    """Copies the cookies for these links' sites, and no others, into a cookies.txt that yt-dlp, gallery-dl and
    curl can read. Aside, Arc, Dia and Comet keep their login like Chrome does, but under their own names,
    which yt-dlp doesn't know."""
    domains = {site_domain(url) for url in urls}

    def wanted(host):
        return any(host == domain or host.endswith("." + domain) for domain in domains)

    if browser in KEY_NAMES:
        with contextlib.suppress(Exception):  # A browser that keeps them in another way. yt-dlp may know it.
            Path(path).write_text("\n".join(["# Netscape HTTP Cookie File", "", *chromium_cookies(browser, wanted), ""]))
            return str(path)
    folder = vendor_with("yt_dlp")
    if folder:
        sys.path.insert(0, str(folder))
    from yt_dlp import cookies as browser_cookies
    known = browser_cookies._get_chromium_based_browser_settings

    def settings(name):
        if name in OWN_BROWSERS:
            folder, keyring = OWN_BROWSERS[name]
            return {"browser_dir": str(Path.home() / "Library/Application Support" / folder),
                    "keyring_name": keyring, "supports_profiles": True}
        return known(name)

    browser_cookies._get_chromium_based_browser_settings = settings
    browser_cookies.CHROMIUM_BASED_BROWSERS = set(browser_cookies.CHROMIUM_BASED_BROWSERS) | set(OWN_BROWSERS)
    process = getattr(browser_cookies, "_process_chrome_cookie", None)
    if process:
        # Decrypting takes a millisecond for each, and a browser can hold ten thousand.
        browser_cookies._process_chrome_cookie = lambda decryptor, host, *rest: (
            process(decryptor, host, *rest) if wanted(host.decode(errors="replace").lstrip(".")) else (True, None))
    try:
        jar = browser_cookies.extract_cookies_from_browser(browser, logger=browser_cookies.YDLLogger())
    finally:
        browser_cookies._get_chromium_based_browser_settings = known
        if process:
            browser_cookies._process_chrome_cookie = process
    out = browser_cookies.YoutubeDLCookieJar(str(path))
    for cookie in jar:
        if wanted(cookie.domain.lstrip(".")):
            out.set_cookie(cookie)
    out.save(ignore_discard=True, ignore_expires=True)
    return str(path)


def file_command(link, referer, target):
    # The browser can fetch what is on a page in it, so then there is no use in waiting long for an answer.
    limits = ["--connect-timeout", "8", "--speed-limit", "1", "--speed-time", "10"] if referer else []
    if on_wikimedia(link):  # After a few originals in a row it asks for a break, of one or ten seconds. The next link is a smaller copy.
        limits += ["--retry", "2", "--retry-max-time", "12"]
    return ["/usr/bin/curl", "-q", "-fsSL", "--max-filesize", "2G"] + limits + as_browser(referer, link) + ["-o", str(target), link]


# ---------------------------------------------------------------- the largest version

def versions_command(links, referer, folder):
    """Fetches versions of one picture at once, as 0, 1, 2 … in a folder. A server that doesn't answer is given up
    long before run_download() gives up on all of them."""
    cmd = (["/usr/bin/curl", "-q", "-fsSL", "--globoff", "--parallel", "--remove-on-error", "--connect-timeout", "6",
            "--speed-limit", "1", "--speed-time", "8", "--max-filesize", "500M"] + as_browser(referer, *links))
    for i, link in enumerate(links):
        cmd += ["-o", str(Path(folder) / str(i)), link]
    return cmd


def picture_sizes(paths):
    """{path: [width, height]} for those of these pictures, all in one folder, that macOS can read."""
    # sips answers with the real path, and the folder can be behind a link.
    asked, found = {p.name: p for p in paths}, {}
    for start in range(0, len(paths), 50):
        text = subprocess.run(["/usr/bin/sips", "-g", "pixelWidth", "-g", "pixelHeight", *map(str, paths[start:start + 50])],
                              capture_output=True, text=True, errors="replace").stdout
        for part in re.split(r"^(?=/)", text, flags=re.M):
            sides = [int(n) for n in re.findall(r"^\s+pixel(?:Width|Height): (\d+)", part, re.M)]
            name = os.path.basename(part.split("\n", 1)[0])
            if len(sides) == 2 and all(sides) and name in asked:
                found[asked[name]] = sides
    return found


def moves(path):
    """Whether a picture is an animation."""
    with open(path, "rb") as f:
        start = f.read(1024)
        if start.startswith(b"GIF8"):
            return (start + f.read(20_000_000)).count(b"\x21\xf9\x04") > 1  # One for each picture in it.
        if start.startswith(b"\x89PNG"):  # A colour profile comes first, and can be long.
            return b"acTL" in (start + f.read(1 << 20)).partition(b"IDAT")[0]
    # A WebP also says so in its header.
    return (start[:4] == b"RIFF" and (b"ANIM" in start or start[12:16] == b"VP8X" and len(start) > 20 and start[20] & 2 > 0)) or start[4:12] == b"ftypavis"


def shades(path, side):
    """A picture as side × side shades of grey, stretched to fit, on white where it is see-through. None if macOS
    can't read it."""
    with tempfile.TemporaryDirectory(dir=Path(path).parent, prefix=".shades-") as folder:
        subprocess.run(["/usr/bin/sips", "-z", str(side), str(side), "-s", "format", "bmp", str(path), "--out", folder],
                       capture_output=True)
        made = list(Path(folder).glob(SHOWN))
        data = made[0].read_bytes() if made else b""
    if data[:2] != b"BM":
        return None
    start, = struct.unpack_from("<I", data, 10)
    width, height = struct.unpack_from("<ii", data, 18)
    size = struct.unpack_from("<H", data, 28)[0] // 8
    row = (width * size + 3) // 4 * 4
    if abs(width) != side or abs(height) != side or size not in (3, 4) or len(data) < start + row * side:
        return None
    found = []
    for y in range(side):
        line = start + row * (y if height < 0 else side - 1 - y)
        for at in range(line, line + side * size, size):
            blue, green, red = data[at:at + 3]
            solid = data[at + 3] / 255 if size == 4 else 1
            found.append((.114 * blue + .587 * green + .299 * red) * solid + 255 * (1 - solid))
    return found


FINE, COARSE = 48, 12


def alike(large, small, wide, high):
    """Whether small shows the same as large, or as a part of it: sites cut pictures to fit. large is FINE × FINE
    shades and small COARSE × COARSE. The part has the shape of small when it is wide × high of large, or that
    times something. The same picture is also about as light and has about the same contrast, unlike the grey sign
    some shops send for one they don't have. Of 4000 pairs of different pictures from 200 sites, 7 were taken for
    the same, and all of 311 that were the same. Of 700 parts cut out anywhere in 70 pictures, 694 were found."""
    sums = [0.0] * (FINE + 1) ** 2  # Of everything above and to the left, for quick averages.
    for y in range(FINE):
        line = 0.0
        for x in range(FINE):
            line += large[y * FINE + x]
            sums[(y + 1) * (FINE + 1) + x + 1] = sums[y * (FINE + 1) + x + 1] + line
    mean = sum(small) / len(small)
    spread = sum((v - mean) ** 2 for v in small)

    def compare(scale, lower, further, closer=False):
        """Whether the part of this size, and this far down and across, is the same. And how much alike they are."""
        width, height = FINE * wide * scale, FINE * high * scale
        top, left = (FINE - height) * lower, (FINE - width) * further
        rows = [min(FINE - 1, round(top + height * i / COARSE)) for i in range(COARSE)] + [min(FINE, round(top + height))]
        columns = [min(FINE - 1, round(left + width * i / COARSE)) for i in range(COARSE)] + [min(FINE, round(left + width))]
        part = []
        for i in range(COARSE):
            up, down = rows[i], max(rows[i + 1], rows[i] + 1)
            for j in range(COARSE):
                a, b = columns[j], max(columns[j + 1], columns[j] + 1)
                total = (sums[down * (FINE + 1) + b] - sums[down * (FINE + 1) + a]
                         - sums[up * (FINE + 1) + b] + sums[up * (FINE + 1) + a])
                part.append(total / (down - up) / (b - a))
        own = sum(part) / len(part)
        varies = sum((v - own) ** 2 for v in part)
        apart = sum(abs(a - b) for a, b in zip(part, small)) / len(small)
        if min(spread, varies) < len(small) * 4:  # One flat colour.
            return max(spread, varies) < len(small) * 16 and apart < 6, 0
        same = sum((a - own) * (b - mean) for a, b in zip(part, small)) / (spread * varies) ** .5
        if closer:  # By how much it varies itself, or two dark pictures are always near.
            near = same >= .88 and apart <= min(18, (spread / len(small)) ** .5 / 2)
        else:
            near = (same >= .88 or (same >= .5 and apart <= 10)) and apart <= 35
        return near and .35 <= varies / spread <= 2.9, same

    best, places = (0, 1, .5, .5), [i / 8 for i in range(9)]
    for scale in (1, .92, .84, .76, .68, .6, .52, .44, .36, .3):
        if FINE * min(wide, high) * scale < COARSE * .8:
            break
        for lower, further in itertools.product(*(places if FINE * (1 - side * scale) > 1 else [.5] for side in (high, wide))):
            found, same = compare(scale, lower, further)
            if found:
                return True
            best = max(best, (same, scale, lower, further))
    # The part can lie between those, so it looks closer around the best one. Then the same picture is nearly as light too.
    for step in (.5, .25) if best[0] > .6 else ():
        _, *middle = best
        for way in itertools.product((0, -1, 1), repeat=3):
            place = [min(1, max(0, at + side * step * size)) for at, side, size in zip(middle, way, (.08, 1 / 8, 1 / 8))]
            found, same = compare(*place, closer=True)
            if found:
                return True
            best = max(best, (same, *place))
    return False


def shows_the_same(guess, shown, sizes):
    (width, height), (w, h) = sizes[guess], sizes[shown]
    large, small = shades(guess, FINE), shades(shown, FINE)
    if not large or not small:
        return False
    # Averages. sips skips thin lines when it makes a picture this small itself.
    step = FINE // COARSE
    small = [sum(sum(small[row + x:row + x + step]) for row in range(y * FINE, (y + step) * FINE, FINE)) / step ** 2
             for y in range(0, FINE, step) for x in range(0, FINE, step)]
    # Phones and cameras note which way is up instead of turning the picture. Copies are often turned.
    turned = [large[(FINE - 1 - x) * FINE + y] for y in range(FINE) for x in range(FINE)]
    for picture, shape in ((large, width / height), (turned, height / width), (turned[::-1], height / width), (large[::-1], width / height)):
        if alike(picture, small, min(1, w / h / shape), min(1, shape / (w / h))):
            return True
    return False


def largest(files):
    """The best of these versions of one picture, or None. The best guess comes first, and last the one on the page.
    A guess is only used when it shows the same, moves if that one does, and is about as large or larger. The
    file itself can be a little smaller than what a server blows it up to."""
    shown = files[-1]
    early = {p for p in files if p.is_file() and p.stat().st_size and stops_early(p)}
    files = [p for p in files if p not in early] if len(early) < sum(p.is_file() for p in files) and shown not in early else files
    kinds = {p: mime_type(p) for p in files if p.is_file() and p.stat().st_size}
    came = [p for p in files if kinds.get(p, "").startswith("image/") and kinds[p] in EXTENSIONS
            and (p == shown or EXTENSIONS[kinds[p]] not in WORK_FILES)]
    if shown not in came or kinds[shown] == "image/svg+xml":
        return came[0] if came else None
    if drawing := next((p for p in came if kinds[p] == "image/svg+xml"), None):
        return drawing  # As sharp at any size.
    sizes = picture_sizes(came)
    if shown not in sizes:
        return shown
    area = {p: width * height for p, (width, height) in sizes.items()}
    best, least = shown, area[shown] * .75
    for guess in came[:-1]:
        if area.get(guess, 0) >= least and (best == shown or area[guess] > area[best]) and (
                moves(guess) or not moves(shown)) and shows_the_same(guess, shown, sizes):
            best = guess
    return best


# Enough of a video file to hold its index, when that comes first, as it does in nearly all files on the web.
BEGINNING = 1_000_000


def beginnings_command(links, referer, folder):
    """Fetches the start of several video files at once, as 0, 1, 2 … in a folder. Some servers send the whole file
    when asked for a part, so head stops them."""
    curl = shlex.join(["/usr/bin/curl", "-q", "-fsSL", "--globoff", "--connect-timeout", "6", "--max-time", "10",
                       "-r", f"0-{BEGINNING - 1}"] + as_browser(referer, *links))
    parts = [f"{curl} {shlex.quote(link)} | /usr/bin/head -c {BEGINNING} > {shlex.quote(str(Path(folder) / str(i)))} &"
             for i, link in enumerate(links)]
    return ["/bin/sh", "-c", "\n".join(parts + ["wait"])]


def about_video(path):
    """(codec, width, height, seconds) of a video file, or of the start of one. None if that doesn't say."""
    text = probe(path)
    size = re.search(r"Stream #\S+.*?: Video: (\w+).*?[, ](\d{2,5})x(\d{2,5})", text)
    length = re.search(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)", text)
    seconds = sum(float(n) * by for n, by in zip(length.groups(), (3600, 60, 1))) if length else 0
    return (size[1], int(size[2]), int(size[3]), seconds) if size else None


def best_video(links, sure, folder, compatible):
    """Which of these versions of one video to fetch, from how each of them starts: the largest, or with "Compatible"
    the largest up to 1080p, and of those about as large, one that doesn't have to be converted. The first ones are
    sure to be the same video, and can be all of it when the page plays a sample. The last is the one the page plays.
    The rest have to be as long as that. All have its shape."""
    found = {}
    for i, link in enumerate(links):
        file = Path(folder) / str(i)
        if file.is_file() and file.stat().st_size and (about := about_video(file)):
            found[link] = about
    shown = found.get(links[-1])
    if not shown:  # Its index comes last. What is sure to be the same is at least as good.
        return next((x for x in links[:sure] if x in found), links[-1])
    shape, seconds = shown[1] / shown[2], shown[3]
    same = [x for i, x in enumerate(links) if x in found and abs(found[x][1] / found[x][2] / shape - 1) < .03
            and (i < sure or x == links[-1] or abs(found[x][3] - seconds) <= max(.5, seconds * .02))]
    area = {x: found[x][1] * found[x][2] for x in same}
    if compatible:
        fits = [x for x in same if min(found[x][1:3]) <= 1088]
        same = fits or [min(same, key=area.get)]
    most = max(map(area.get, same))
    same = [x for x in same if area[x] >= most * .9]
    longest = max(found[x][3] for x in same)
    same = [x for x in links[:sure] + [links[-1]] + links[sure:] if x in same and found[x][3] >= longest - 1]
    return min(same, key=lambda x: compatible and found[x][0] in CONVERTED)


# ---------------------------------------------------------------- streams
def playlist_length(text):
    """How long the video in a playlist is, in seconds. 0 for a list of other playlists, and for a
    live broadcast."""
    if "#EXTM3U" in text[:200]:
        return sum(map(float, re.findall(r"#EXTINF:\s*(\d+(?:\.\d+)?)", text))) if "#EXT-X-ENDLIST" in text else 0
    if "<MPD" not in text or is_live(text):
        return 0
    lasts = (re.search(r"""<MPD[^<>]*\smediaPresentationDuration=["']([^"']+)""", text)
             or re.search(r"""<Period[^<>]*\sduration=["']([^"']+)""", text))
    parts = lasts and re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?", lasts[1])
    return sum(float(n or 0) * size for n, size in zip(parts.groups(), (86400, 3600, 60, 1))) if parts else 0


def is_live(text):
    """Whether a playlist is a broadcast that is still going on."""
    return ("#EXTINF" in text and "#EXT-X-ENDLIST" not in text) or bool(re.search(r"""<MPD[^<>]*\stype=["']dynamic""", text))


def first_link(text, after):
    """The first link in a playlist after a line that starts like this. Remarks and blank lines can come between."""
    return re.search(r"^[^\S\n]*([^#\s]\S*)", text.partition(after)[2].partition("\n")[2], re.M)


MOST_TEXT = 64 << 20  # The most Grabbit reads of a page or a list. curl's limit is for what is sent, and that can be packed.


def fetch_all(links, referer):
    """What each link holds, b"" for those that can't be read. All are fetched at once."""
    links = [x for x in links if urlsplit(x).scheme == "https" and not is_local(urlsplit(x).hostname)]
    found = {}
    with tempfile.TemporaryDirectory() as folder:
        cmd = ["/usr/bin/curl", "-q", "-sL", "-Z", "--compressed", "--max-time", "12", "--max-filesize", "20M"
               ] + agent(*links) + WEB_ONLY + (["-e", referrer(referer, *links)] if referer else [])
        for i, link in enumerate(links):
            cmd += ["-g", "-o", f"{folder}/{i}", link]
        if links:
            try:
                subprocess.run(cmd, capture_output=True, timeout=15)
            except (OSError, subprocess.SubprocessError):
                pass
        for i, link in enumerate(links):
            file = Path(folder, str(i))
            found[link] = b""
            if file.exists():
                with file.open("rb") as f:
                    found[link] = f.read(MOST_TEXT)
    return found


def read_playlists(links, referer):
    return {link: data.decode(errors="replace") for link, data in fetch_all(links, referer).items()}


def join_parts(texts, referer, folder):
    """The page only loaded the lists for one quality, and that can be one for the picture and one for
    the sound. Looks at the first piece of each, and writes down both for yt-dlp. Returns what to give it:
    that file, or the link that has both already, or "" when it can't tell."""
    first = {}
    for link, text in texts.items():
        start = re.search(r"""#EXT-X-MAP:[^\n]*URI="([^"]+)""", text)
        piece = first_link(text, "#EXTINF")
        if piece and "#EXT-X-KEY" not in text:
            first[link] = [full_link(m[1], link) for m in (start, piece) if m]
    pieces = fetch_all(list(dict.fromkeys(x for links in first.values() for x in links)), referer)
    pictures, sounds = [], []
    for link, links in first.items():
        file = Path(folder, "piece")
        file.write_bytes(b"".join(pieces.get(x, b"") for x in links))
        try:
            told = probe(file)
        except OSError:
            return ""
        size = re.search(r"Video: .*?\b(\d{2,5})x(\d{2,5})\b", told)
        if size and "Audio:" in told:
            return link
        if size:
            pictures.append((int(size[1]) * int(size[2]), link, codec_from_ffmpeg(told)))
        elif "Audio:" in told:
            sounds.append(link)
    if not pictures or not sounds:
        return max(pictures)[1] if pictures else ""
    _, picture, codec = max(pictures)
    part = {"protocol": "m3u8_native", "ext": "mp4", "http_headers": {"User-Agent": USER_AGENT, **({"Referer": referrer(referer, picture)} if referer else {})}}
    both = Path(folder, "both.json")
    both.write_text(json.dumps({"id": "both", "title": "both", "ext": "mp4", "extractor": "generic", "extractor_key": "Generic", "formats": [
        {**part, "format_id": "sound", "url": sounds[0], "vcodec": "none", "acodec": "mp4a.40.2"},
        {**part, "format_id": "picture", "url": picture, "vcodec": codec, "acodec": "none"}]}))
    return str(both)


def matching_streams(links, length, referer, folder):
    """Which of these playlists are the video that was playing: the ones as long as it, best first.
    Advertisements and the page's other videos have other lengths. With length 0, for a video that
    didn't say, the page must have only one. The list with all the qualities counts more than the
    list for one of them, which may lack sound. Returns (links, whether they are sure to be right,
    whether the page plays a live broadcast)."""
    texts = read_playlists(links, referer)
    # SVT answers with where the playlist is: {"location": "https://…"}
    told = [m[0] for text in texts.values() if text.lstrip().startswith("{") and len(text) < 5000
            for m in [re.search(r"""https://[^\s"'\\]+\.(?:m3u8|mpd)[^\s"'\\]*""", text)] if m]
    texts.update(read_playlists([x for x in dict.fromkeys(told) if x not in texts], referer))
    first = {}  # A list of playlists says nothing about length, so the first one in it is read.
    for link, text in texts.items():
        if "#EXT-X-STREAM-INF" in text:
            inside = first_link(text, "#EXT-X-STREAM-INF")
            if inside:
                first[link] = full_link(inside[1], link)
    more = read_playlists(sorted(set(first.values()) - set(texts)), referer)
    found, lengths = [], []
    for i, (link, text) in enumerate(texts.items()):
        lasts = playlist_length({**more, **texts}.get(first[link], "") if link in first else text)
        off = abs(lasts - length) if length else 0
        if lasts and off <= max(1.0, length * 0.005):
            found.append((link not in first and "<MPD" not in text, round(off, 1), i, link))
            lengths.append(lasts)
    live = not lengths and any(map(is_live, [*texts.values(), *more.values()]))
    if not length and lengths and max(lengths) - min(lengths) > max(1.0, max(lengths) * 0.005):
        return [], False, live
    whole = [x for x in sorted(found) if not x[0]]
    if whole or not found:
        return [x[3] for x in whole][:2], bool(whole and length), live
    parts = [x[3] for x in sorted(found)][:6]
    both = join_parts({link: texts[link] for link in parts}, referer, folder)
    return [both] if both else parts[:2], bool(length and both.startswith("/")), live


def named_in_page(text, url):
    """The one video a page names in its HTML, as a link Grabbit knows what to do with, or "". For
    pages yt-dlp finds nothing in. With several, nobody knows which one was meant."""
    plain = html.unescape(re.sub(r"\\u002f", "/", text, flags=re.I).replace("\\/", "/").replace("\\u0026", "&"))
    # What the page itself tells other sites is its video.
    videos = [item for item in walk(page_json(text)) if str(item.get("@type")) == "VideoObject"]
    told = [item["contentUrl"] for item in videos if isinstance(item.get("contentUrl"), str)]
    told += [m[2] for tag in re.findall(r"<meta\b[^<>]*>", text) if re.search(r"""["']og:video(?::secure_url|:url)?["']""", tag)
             for m in [re.search(r"""content=(["'])(.*?)\1""", tag)] if m]
    told = list(filter(None, dict.fromkeys(full_link(html.unescape(x), url) for x in told)))
    lists = re.findall(r"https://[^\s\"'<>\\]{1,2000}?\.(?:m3u8|mpd)(?![\w/])[^\s\"'<>\\]*", plain)
    lists = list(dict.fromkeys([x for x in told if re.search(r"\.(?:m3u8|mpd)(?:$|\?)", x)] + lists))
    if 0 < len(lists) <= 16:
        return (url.split("#")[0] + FROM_PAGE + quote(url, safe="") + EXTRA + "length=0"
                + "".join(EXTRA + "stream=" + quote(x, safe="") for x in lists))
    players = set(re.findall(r"https://(?:www\.)?youtube(?:-nocookie)?\.com/embed/[\w-]{11}(?![\w-])"
                             r"|https://player\.vimeo\.com/video/\d+(?:\?h=\w+)?", plain))
    files = {x for x in told if media_kind(urlsplit(x).path) == "video"}
    # Or the player it lets other sites show (Brightcove, on Al Jazeera).
    embeds = {x for item in videos if isinstance(item.get("embedUrl"), str) and (x := full_link(item["embedUrl"], url)).startswith("https://")
              and x.split("#")[0] != url.split("#")[0]}
    found = players or files or embeds
    return found.pop() + FROM_PAGE + quote(url, safe="") if len(found) == 1 else ""


LATEST = "&grabbit-latest"  # A page about a podcast gives its newest episode, and the message says so.


def said_in_list(part, name):
    """What stands between <name> and </name> in a list of episodes. Looks at each letter once: a list can be 64 MB of
    <title> without an end."""
    found, at = [], 0
    for m in re.finditer(rf"<{name}(?:\s[^<>]*)?>", part):
        if m.start() >= at:
            if (at := part.find(f"</{name}>", m.end())) < 0:
                break
            found.append(html.unescape(part[m.end():at].replace("<![CDATA[", "").replace("]]>", "")).strip())
    return found


NOT_THE_PAGE = re.compile(r"(?:utm_\w+|fbclid|gclid|mc_\w+|igshid|si)=")  # What newsletters and others add to a link.


def episode_named_by(text, url):
    """The sound of a podcast's episode, for its page, or for the page about the whole podcast: then the newest one. The
    page names the list that podcast apps read. "" when the list is about something else, like the news of the site."""
    def where(link):  # Some sites only tell their pages apart by what comes after the question mark.
        u = urlsplit(link)
        return HOST_PREFIX.sub("", (u.hostname or "").lower()), u.path.rstrip("/"), {x for x in u.query.split("&") if x and not NOT_THE_PAGE.match(x)}

    here = where(url)
    lists = [full_link(html.unescape(m[2]), url) for tag in re.findall(r"<link\b[^<>]*>", text) if "application/rss+xml" in tag
             for m in [re.search(r"""\bhref=(["'])(.*?)\1""", tag)] if m]
    lists = [x for x in dict.fromkeys(re.sub("^http:", "https:", x) for x in lists) if x.startswith("https://") and not is_local(urlsplit(x).hostname)][:4]
    with contextlib.suppress(ValueError), concurrent.futures.ThreadPoolExecutor(4) as pool:
        for feed in pool.map(read_page, lists):
            about, *episodes = re.split(r"<item\b", feed)
            # The news of a site can have a picture there.
            episodes = [(x, file[0]) for x in episodes for file in [re.search(r"<enclosure\b[^<>]*", x)] if file and re.search(r"""\btype=["'](?:audio|video)/""", file[0])]
            if not episodes or "itunes" not in about:
                continue
            links = [[where(link) for link in said_in_list(x, "link")] for x, _ in episodes]
            this = [x for x, there in zip(episodes, links) if here in there]
            if not this and here[1]:  # The page can have been asked for in a way of its own: ?autoplay=1
                this = [x for x, there in zip(episodes, links) if any(here[:2] == link[:2] and link[2] < here[2] for link in there)]
                this = this if len(this) == 1 else []  # Or else nobody knows which one it asks for.
            if not this and here not in map(where, said_in_list(about, "link")) and (here[1] or here[2] or len(lists) > 1):
                continue

            def when(episode):
                with contextlib.suppress(ValueError, TypeError, IndexError, OverflowError):
                    return email.utils.parsedate_to_datetime(said_in_list(episode[0], "pubDate")[0]).timestamp()
                return 0

            episode, file = this[0] if len(this) == 1 else max(this or episodes, key=when)  # All can lead to the page about the podcast.
            file = re.search(r"""\burl=(["'])(.*?)\1""", file)
            file = re.sub("^http:", "https:", html.unescape(file[2])) if file else ""
            if file.startswith("https://") and not is_local(urlsplit(file).hostname):
                return (file.split("#")[0] + FROM_PAGE + quote(url.split("#")[0], safe="") + EXTRA + "name="
                        + quote(next(iter(said_in_list(episode, "title")), ""), safe="") + ("" if len(this) == 1 else LATEST))
    return ""


def newest_episode(url):
    """The newest episode of a podcast on Apple Podcasts, for a link to the podcast itself. "" for any other link."""
    u = urlsplit(url)
    show = u.hostname == "podcasts.apple.com" and re.fullmatch(r"/(?:([a-z]{2})/)?podcast/(?:[^/]+/)?id(\d+)/?", u.path)
    if not show or "i" in parse_qs(u.query):
        return ""
    with contextlib.suppress(ValueError, LookupError, TypeError, AttributeError):
        found = json.loads(read_page(f"https://itunes.apple.com/lookup?id={show[2]}&country={show[1] or 'us'}&entity=podcastEpisode&limit=5"))["results"]
        return max((x for x in found if x.get("kind") == "podcast-episode"), key=lambda x: x["releaseDate"])["trackViewUrl"]
    return ""


def read_page(url, extra=()):
    """The text of a page, or "". A few sites (NPR) turn away what says it's a browser and isn't one, and answer a program
    that says what it is."""
    text, refused = ask_for_page(url, extra)
    return ask_for_page(url, extra, True)[0] if refused and agent(url) and "-A" not in extra else text


def ask_for_page(url, extra, plainly=False):
    try:
        run = subprocess.Popen(["/usr/bin/curl", "-q", "-fsSL", "--compressed", "--max-time", "12", "--max-filesize", "20M", "-w", "%{onerror}%{http_code}",
                                *(["--http2", *(x for x in WEB_ONLY if x != "--http1.1")] if plainly else agent(url) + WEB_ONLY + PAGE_HEADERS),
                                *extra, url], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    except OSError:
        return "", False
    with run:
        try:
            text = run.stdout.read(MOST_TEXT).decode(errors="replace")
            if len(text) == 3 and run.wait(timeout=5):  # No page, but what the server said instead.
                return "", text == "403"
            return text, False
        except subprocess.TimeoutExpired:
            return "", False
        finally:  # It has said it all, or it would go on, or the save was cancelled.
            run.kill()


def asks_player(url):
    """TV 2 and VGTV name their videos in an answer of their own, which their players ask for.
    Returns ("tv2" or "vgtv", the video's number), or None for any other page."""
    u = urlsplit(url)
    host = HOST_PREFIX.sub("", (u.hostname or "").lower())
    # TV 2 puts a code of ten characters in front of the number in most links.
    number = re.search(r"/video/(?:[^?]*/)?(?:[0-9A-Za-z]{10}-)?(\d{4,10})(?:/|$)", u.path)
    number = number[1] if number else (parse_qs(u.query).get("id") or [""])[0]
    site = {"tv2.no": "tv2", "vgtv.no": "vgtv", "tv.vg.no": "vgtv"}.get(host)
    return (site, number) if site and re.fullmatch(r"\d{4,10}", number) else None


def video_named_by(url):
    """named_in_page(), for a page on the web, or for what the site's player is told. LOCKED when that is all it says."""
    site, number = asks_player(url) or ("", "")
    if site == "tv2":
        return named_in_page(read_page("https://tv2news.play.cf.eu-north-1-prod.vmnd.tv/api/v2/asset/"
                                       f"{number}/play?contentType=application%2Fx-mpegurl", ["-X", "POST"]), url)
    if site == "vgtv":
        answer = read_page(f"https://svp.vg.no/svp/api/v1/vgtv/assets/{number}?appName=vgtv-frontend-production")
        try:
            streams = json.loads(answer or "{}")
            # Those for subscribers, and some from abroad.
            if "encrypted" in str(streams.get("streamConfiguration")):
                return LOCKED
            if streams["streamUrls"].get("hls"):
                return named_in_page(json.dumps(streams["streamUrls"]["hls"]), url)
        except (ValueError, KeyError, TypeError, AttributeError):
            pass
        return ""
    text = read_page(url)
    return named_in_page(text, url) or episode_named_by(text, url)


# ---------------------------------------------------------------- post pages
# Sites no downloader knows (LinkedIn pictures, Threads, Dribbble). Grabbit reads the post's own
# page and saves the pictures and videos it names, at the largest size the page offers. A site file
# names its reader with "download": {"page": "<reader>"} and the method "page".
# Each reader gets the page's HTML and the link, and returns one list per picture or video: the
# links to try for it, best first.

PAGE_AGENT = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36")
# Threads only puts the post into the page when the request looks like a browser opening it.
PAGE_HEADERS = ["-H", "Accept: text/html,application/xhtml+xml", "-H", "Accept-Language: en-US,en;q=0.9",
                "-H", "Sec-Fetch-Mode: navigate", "-H", "Sec-Fetch-Dest: document"]
SCRIPT_JSON = re.compile(r"""<script[^<>]{0,2000}type=["']application/(?:ld\+)?json["'][^<>]{0,2000}>(.*?)</script>""", re.S | re.I)


def page_as_it_comes(cmd, found):
    """Fetches a page with curl, and asks found() about it each time another of its scripts is whole. Facebook and Threads
    send the post at once, and go on for seconds with everything around it. Returns (what found() said, or None, the
    page as far as it came, curl's exit code, its errors)."""
    with subprocess.Popen(cmd[:2] + ["-N"] + cmd[2:], stdout=subprocess.PIPE, stderr=subprocess.PIPE) as run:
        page, end = b"", b"</script>"
        try:
            while chunk := run.stdout.read1(1 << 20):
                page += chunk
                if end in page[-len(chunk) - len(end):] and (answer := found(page.decode(errors="replace"))):
                    run.kill()
                    return answer, page.decode(errors="replace"), 0, ""
            errors = run.stderr.read().decode(errors="replace")
        except BaseException:  # Cancel, while the server is silent.
            run.kill()
            raise
    return None, page.decode(errors="replace"), run.returncode, errors


def page_json(text, must_contain=""):
    """The JSON blocks of a page (<script type="application/json"> and ld+json), parsed."""
    found = []
    for m in SCRIPT_JSON.finditer(text[:text.lower().rfind("</script>") + 9]):
        if must_contain and must_contain not in m[1]:
            continue
        try:
            found.append(json.loads(m[1]))
        except ValueError:
            pass
    return found


def walk(data):
    """Every dict inside parsed JSON, depth first."""
    stack = [data]
    while stack:
        item = stack.pop()
        if isinstance(item, dict):
            yield item
            stack.extend(reversed(list(item.values())))
        elif isinstance(item, list):
            stack.extend(reversed(item))


def by_size(items, link="url"):
    """Links of the candidates, largest first (width × height, else a bitrate)."""
    def size(c):
        return ((c.get("width") or 0) * (c.get("height") or 0), c.get("data-bitrate") or c.get("bitrate") or 0)
    return [c[link] for c in sorted(items, key=size, reverse=True) if isinstance(c.get(link), str)]


def linkedin_media(text, url):
    """A LinkedIn post's public page describes the post in JSON-LD: its pictures, or its video.
    The player lists the video's sizes in data-sources. LinkedIn signs its links, so the sizes
    can't be changed, only chosen."""
    for data in page_json(text):
        for post in (data if isinstance(data, list) else [data]):
            if not isinstance(post, dict):
                continue
            video = post if post.get("@type") == "VideoObject" else post.get("video")
            if isinstance(video, dict) and video.get("contentUrl"):
                return [linkedin_video(text, video["contentUrl"])]
            if post.get("@type") in ("SocialMediaPosting", "DiscussionForumPosting"):
                images = post.get("image") or []
                images = images if isinstance(images, list) else [images]
                return [[i["url"]] for i in images if isinstance(i, dict) and isinstance(i.get("url"), str)]
    return []


def linkedin_words(text, url):
    """Who posted it and what they wrote, from the same place. The page also has the posts of others further down."""
    for data in page_json(text):
        for post in (data if isinstance(data, list) else [data]):
            if isinstance(post, dict) and post.get("@type") in ("SocialMediaPosting", "DiscussionForumPosting", "VideoObject"):
                who = post.get("author") or post.get("creator")
                return {"uploader": who.get("name") if isinstance(who, dict) else None, "description": post.get("articleBody") or post.get("description"),
                        "upload_date": post.get("datePublished") or post.get("uploadDate")}
    return {}


def linkedin_video(text, content_url):
    """The sizes of the post's video, largest first. data-sources holds them as JSON."""
    asset = re.search(r"/vid/v2/([\w-]+)/", content_url)
    for m in re.finditer(r'data-sources="([^"]+)"', text):
        try:
            sources = json.loads(html.unescape(m[1]))
        except ValueError:
            continue
        links = [s for s in sources if isinstance(s, dict) and isinstance(s.get("src"), str)]
        if asset and not any(asset[1] in s["src"] for s in links):
            continue  # Another post's video, further down the page.
        def height(s):
            p = re.search(r"mp4-(\d+)p", s["src"])
            return (int(p[1]) if p else 0, s.get("data-bitrate") or 0)
        found = [s["src"] for s in sorted(links, key=height, reverse=True)]
        return found + [content_url] if content_url not in found else found
    return [content_url]


def threads_media(text, url):
    """Threads puts the post into its page as JSON, with each picture in several sizes and each
    video in several qualities. A carousel holds the pictures and videos of a post."""
    return [videos or images for videos, images in threads_items(text, url)]


def threads_items(text, url):
    """(The links of the video, those of the picture) for each of them. A video has its still as the picture."""
    m = re.search(r"/post/([\w-]+)", urlsplit(url).path)
    code = m[1] if m else ""
    for data in page_json(text, '"' + code + '"'):
        for post in walk(data):
            if post.get("code") != code or not any(post.get(k) for k in ("image_versions2", "video_versions", "carousel_media")):
                continue
            found = []
            for item in post.get("carousel_media") or [post]:
                videos = by_size(item.get("video_versions") or [])
                images = by_size((item.get("image_versions2") or {}).get("candidates") or [])
                if videos or images:
                    found.append((videos, images))
            return found
    return []


def threads_words(text, url):
    code = urlsplit(url).path.split("/post/")[1].split("/")[0]
    post = next(x for data in page_json(text, '"' + code + '"') for x in walk(data) if x.get("code") == code and "caption" in x)
    return {"description": (post["caption"] or {}).get("text"), "upload_date": day_of(post.get("taken_at"))}


def instagram_post(text):
    """What Instagram tells the page that shows a post inside an article, which anyone can see. {} when it says nothing."""
    for m in re.finditer(r'"contextJSON":("(?:[^"\\]|\\.)*")', text):
        with contextlib.suppress(ValueError, LookupError, TypeError):
            return json.loads(json.loads(m[1]))["gql_data"]["shortcode_media"] or {}
    return {}


def instagram_parts(text):
    """(The link of the video, those of the picture) for each of them. A video has its still as the picture, and None
    when there is no link to it. For a post with one picture, the page only has the picture."""
    post = instagram_post(text)
    parts = [x["node"] for x in (post.get("edge_sidecar_to_children") or {}).get("edges") or []] or [post]
    found = [(part.get("video_url") if part.get("is_video") else "", [part["display_url"]]) for part in parts if part.get("display_url")]
    if not found and (shown := re.search(r'<img[^<>]*\bclass="EmbeddedMediaImage"[^<>]*?\ssrc="([^"]+)"', text)):
        found = [("", [html.unescape(shown[1])])]
    return found


def instagram_media(text, url):
    found = [([video] if video else []) if video != "" else images for video, images in instagram_parts(text)]
    if not any(found):
        raise CantRead("Instagram wants you to log in to see this")
    return found


def instagram_words(text, url):
    post = instagram_post(text)
    if post:
        said = post["edge_media_to_caption"]["edges"]
        return {"uploader": post["owner"]["username"], "description": said[0]["node"]["text"] if said else "",
                "upload_date": day_of(post.get("taken_at_timestamp"))}
    name, said = re.search(r'<a class="CaptionUsername"[^<>]*>([^<>]+)</a>(.*?)<div', text, re.S).groups()
    return {"uploader": name, "description": html.unescape(re.sub(r"<[^<>]+>", "", re.sub(r"<br[^<>]*>", "\n", said)))}


def dribbble_media(text, url):
    """A Dribbble shot lists its uploads in window.__INITIAL_STATE__: the original file of each
    picture and video, which the shot itself shows smaller. Older shots only name one picture."""
    found = []
    for m in re.finditer(r"window\.__INITIAL_STATE__\s*=\s*", text):
        try:
            data, _ = json.JSONDecoder().raw_decode(text, m.end())
        except ValueError:
            continue
        for block in walk(data):
            for upload in block.get("userUploadsAttributes") or []:
                if not isinstance(upload, dict):
                    continue
                original = upload.get("originalUrl") or ""
                if not original and (upload.get("fileDetails") or {}).get("id"):
                    original = "https://cdn.dribbble.com/" + upload["fileDetails"]["id"]
                links = [u for u in (original, upload.get("largeVideoUrl")) if isinstance(u, str) and u.startswith("https://")]
                if links and links not in found:
                    found.append(links)
    if found:
        return found
    for data in page_json(text):
        for item in (data if isinstance(data, list) else [data]):
            if isinstance(item, dict) and item.get("@type") in ("VideoObject", "ImageObject") and item.get("contentUrl"):
                found.append([item["contentUrl"]])
    if not found:
        m = PAGE_PICTURE.search(text)
        if m:
            picture = full_link(html.unescape(m[1] or m[2]), url)
            found.append(larger(picture) + [picture])
    return found


def reddit_shown(text):
    """What the page Reddit makes for showing a post on other sites says it is: {"type": "image", "url": …}."""
    m = re.search(r'<shreddit-screenview-data data="([^"]+)"', text)
    with contextlib.suppress(ValueError, LookupError, TypeError):
        return json.loads(html.unescape(m[1]))["post"] if m else {}
    return {}


def reddit_embedded(text):
    """The pictures or the video of a post, from that page. Anyone can see it, also where Reddit asks for a login. The video
    is there in several sizes, with its sound. {} for a post it doesn't show: those are for grown-ups, private or gone."""
    post = reddit_shown(text)
    kind, link = post.get("type"), str(post.get("url") or "")
    if not kind or post.get("nsfw"):
        raise CantRead("You've been blocked by network security")  # Those who are logged in may see it.
    if m := re.search(r'packaged-media-json="([^"]+)"', text):
        with contextlib.suppress(ValueError, LookupError, TypeError, AttributeError):
            sizes = [{**x["source"], **x["source"]["dimensions"]} for x in json.loads(html.unescape(m[1]))["playbackMp4s"]["permutations"]]
            if links := by_size(sizes):
                return [links]
    if m := re.search(r'<shreddit-player[^<>]*\ssrc="(https://v\.redd\.it/[^"]+)"', text):
        raise Elsewhere(html.unescape(m[1]))
    if urlsplit(link).hostname == "i.redd.it":
        return [[link]]
    # A gallery shows each picture twice, the second time blurred behind it.
    shown = {}
    for m in re.finditer(r'https://(?:cf\.)?preview\.redd\.it/[^"\s<>]+', text):
        copy = html.unescape(m[0])
        for original in larger(copy)[:1]:
            shown.setdefault(original, [original, copy])
    if shown:
        return list(shown.values())
    if parse(link) and parse(link)["site"]["key"] != "Reddit":
        raise Elsewhere(link)
    if kind == "gallery":
        raise CantRead("You've been blocked by network security")
    return []


def reddit_words(text, url):
    """Who posted it, and what it is called."""
    if not (post := reddit_shown(text)):
        return {}
    who, title = re.search(r'/user/([\w-]+)', text), re.search(r"<h1\b[^<>]*>(.*?)</h1>", text, re.S)
    return {"uploader": who and who[1], "title": title and " ".join(html.unescape(re.sub(r"<[^<>]+>", "", title[1])).split()),
            "upload_date": day_of((post.get("created_timestamp") or 0) / 1000 or None)}


def reddit_media(text, url):
    """What Reddit's own .json address says about a post: its picture, or the pictures of a gallery in
    order. Videos have their sound in a separate file, so they are left to yt-dlp. Only for those who are logged in: the
    others get reddit_embedded()."""
    if "<shreddit-" in text:
        return reddit_embedded(text)
    try:
        post = json.loads(text)[0]["data"]["children"][0]["data"]
    except (ValueError, LookupError, TypeError):
        return []
    post = (post.get("crosspost_parent_list") or [post])[0]
    details = post.get("media_metadata") or {}
    found = []
    for item in (post.get("gallery_data") or {}).get("items") or []:
        media = details.get(item.get("media_id")) or {}
        source = media.get("s") or {}
        extension = {"image/jpg": "jpg", "image/jpeg": "jpg", "image/png": "png", "image/gif": "gif",
                     "image/webp": "webp"}.get(media.get("m"))
        links = [f"https://i.redd.it/{media['id']}.{extension}"] if extension and media.get("id") else []
        links += [html.unescape(source[k]) for k in ("u", "gif", "mp4") if isinstance(source.get(k), str)]
        if links:
            found.append(links)
    if found or post.get("is_video"):
        return found
    link = post.get("url_overridden_by_dest") or ""
    if (urlsplit(link).hostname or "") == "i.redd.it":
        return [[link]]
    return []


FACEBOOK_POST = re.compile(r"/posts/(pfbid\w+|\d+)$")
MORE_FILMS = "&more"  # At the end of a link to the first of a post's videos, for download(). Facebook doesn't mind.


def facebook_story(text, source):
    """What Facebook's page for a post says about it: (the number its pictures are under, their ids, the ids of its videos).
    The page also holds other posts, of the same page or from the feed of whoever is logged in, often
    before the one that was asked for. A pfbid link has a new name for the post each time, so the
    number comes from the page's own storyID: S:_I<who>:<post>:<post>, in base64.
    The number is None when the page doesn't say, and the ids when it doesn't show the post."""
    number = FACEBOOK_POST.search(source)[1]
    if not number.isdigit():
        number = None
        for m in re.finditer(r'"storyID":\s*"([\w+/-]+=*)"', text):
            try:
                story = base64.b64decode(m[1] + "==").decode(errors="replace")
            except ValueError:
                continue
            if found := re.search(r":(\d+)$", story):
                number = found[1]
                break
        if not number:
            return None, None, None
    best = None
    for data in page_json(text, number):
        for story in walk(data):
            if str(story.get("post_id")) != number or "attachments" not in story:
                continue
            # A post that shares another one has no pictures itself. They are under the other's number.
            shared = story.get("attached_story")
            shared = shared if isinstance(shared, dict) else {}
            for part, owner in ((story["attachments"], number), (shared, str(shared.get("post_id") or ""))):
                media = [m for item in walk(part) if isinstance(m := item.get("media"), dict) and m.get("id")]
                pictures, videos = (list(dict.fromkeys(str(m["id"]) for m in media if m.get("__typename") == kind))
                                    for kind in ("Photo", "Video"))
                if pictures or videos:
                    break
            if best is None or len(pictures) + len(videos) > len(best[1]) + len(best[2]):
                best = (owner if pictures else number), pictures, videos
    return best or (number, None, None)


def facebook_post(source, jar):
    """Reads the page of a post. Returns (its number, the link to give gallery-dl, the link to give yt-dlp).
    The number is None when the page doesn't say. The link for gallery-dl is None when the page doesn't show
    the post, as happens now and then: gallery-dl gets the post itself, and another_post() looks at what it
    found. A link is "" when there's nothing to fetch. yt-dlp never gets the post itself. It takes the first
    video on the page, and when the post has none, that is one from the feed of whoever is logged in."""
    number = None

    def story(text):
        # It can come twice, and first without its pictures.
        told = facebook_story(text, source)
        return told if told[1] or told[2] else None

    for _ in range(3):
        told, text, code, _ = page_as_it_comes(
            ["/usr/bin/curl", "-q", "-sSL", "--compressed", "--max-time", "15", "-A", USER_AGENT] + WEB_ONLY + PAGE_HEADERS
            + (["-b", *jar] if jar else []) + ["-w", "\n%{url_effective}", source], story)
        if code:
            break
        text, _, landed = text.rpartition("\n") if not told else (text, "", source)
        # A post that is one video or one picture sends the browser on to that.
        on = re.search(r'http-equiv="refresh" content="0;\s*url=(https:[^"]+)"', text, re.I)
        post = parse(html.unescape(on[1]) if on else landed)
        if post and post["site"].get("key") == "FB" and not FACEBOOK_POST.search(post["source"]):
            return (number, post["source"], "") if "fbid=" in post["source"] else (number, "", post["video_url"])
        number, pictures, videos = told or facebook_story(text, source)
        if pictures is None:
            continue
        video = "https://www.facebook.com/watch/?v=" + videos[0] + (MORE_FILMS if len(videos) > 1 else "") if videos else ""
        if len(pictures) == 1:
            return number, "https://www.facebook.com/photo/?fbid=" + pictures[0], video
        if pictures and number:
            return number, f"https://www.facebook.com/media/set/?set=pcb.{number}&photos=" + ",".join(pictures), video
        return number, "" if not pictures else None, video
    return number, None, ""


# A post on any Mastodon server: example.social/@name/117836567239385294, also for names on other servers.
MASTODON_POST = re.compile(r"/@[\w.-]+(?:@[\w.-]+)?/(\d{15,20})/?")


def mastodon_media(text, url):
    """What a Mastodon server's own address for a post says it holds, in full size."""
    try:
        post = json.loads(text)
    except ValueError:
        return []
    found = []
    for item in (post.get("media_attachments") or [] if isinstance(post, dict) else []):
        links = [item.get(k) for k in ("url", "remote_url") if isinstance(item.get(k), str)]
        if links:
            found.append(links)
    # Otherwise the picture of the article it links to, which is what the post shows.
    card = post.get("card") if isinstance(post, dict) else None
    if not found and isinstance(card, dict) and isinstance(card.get("image"), str):
        found.append([card["image"]])
    return found


def mastodon_words(text, url):
    post = json.loads(text)
    said = re.sub(r"<[^<>]+>", "", re.sub(r"<br[^<>]*>|</p>", "\n", post["content"]))
    return {"description": html.unescape(said), "upload_date": post.get("created_at")}


BLUESKY_POST = re.compile(r"/profile/([^/]+)/post/(\w+)/?")


def bluesky_media(text, url):
    """The picture of what a Bluesky post links to, or the GIF. gallery-dl takes the post's own pictures
    and video, and yt-dlp a video on another site."""
    try:
        embed = json.loads(text)["thread"]["post"].get("embed") or {}
        card = (embed.get("media") or embed).get("external") or {}
        uri, thumb = str(card.get("uri") or ""), card.get("thumb")
    except (ValueError, KeyError, TypeError, AttributeError):
        return []
    if parse(uri):
        return []
    links = [uri] if media_kind(urlsplit(uri).path) else []
    if isinstance(thumb, str):
        links.append(thumb)
    return [links] if links else []

# How Flickr ends the name of each size of a picture, smallest first. The one of 500 has no ending.
FLICKR_SIZES = ["s", "q", "t", "m", "n", "w", "", "z", "c", "b", "h", "k", "3k", "4k", "5k", "6k", "o"]


def flickr_size(link):
    m = re.search(r"/\d+_[0-9a-f]+(?:_(\w+))?\.\w+$", urlsplit(link).path)
    return FLICKR_SIZES.index(m[1] or "") if m and (m[1] or "") in FLICKR_SIZES else -1


def flickr_models(text, url):
    """What Flickr's page for a picture or a video says about it, by the name Flickr has for each part, and the names
    of the licences by number. The page also says things about others."""
    number = re.search(r"/photos/[^/]+/(\d+)", urlsplit(url).path)[1]
    m = re.search(r"\bmodelExport:\s*(?=\{)", text)
    try:
        page = json.JSONDecoder().raw_decode(text, m.end())[0] if m else {}
    except ValueError:
        page = {}
    about, licences = {}, {}
    for part in walk(page):
        kind = part.get("_flickrModelRegistry")
        if kind == "license-models":
            licences[str(part.get("id"))] = part.get("name")
        elif isinstance(kind, str) and str(part.get("id")) == number:
            about.setdefault(kind, part)
    return about, licences


def flickr_media(text, url):
    """Flickr's page for a picture names none above 1024 to a visitor. The page Flickr makes for showing it on other
    sites has a larger one. Grabbit only asks for that when whoever owns the picture lets others download it.
    Otherwise it is what the page shows, and that can be a larger one in the browser.
    The address of a video is made from its number and its secret. It gives the best there is up to the size in it."""
    about = flickr_models(text, url)[0]
    photo = about.get("photo-models")
    if not photo:
        raise CantRead("Flickr wants you to log in to see this")
    number, secret = photo["id"], photo.get("secret")
    if photo.get("mediaType") == "video":
        return [[f"{url.partition('#')[0].rstrip('/')}/play/{size}/{secret}/" for size in ("1080p", "720p", "360p")]]
    own = re.compile(rf"https://live\.staticflickr\.com/\d+/{number}_\w+\.\w+")
    links = [full_link(x["url"], url) for x in walk(photo.get("sizes")) if isinstance(x.get("url"), str)]
    if about.get("photo-engagement-models", {}).get("canDownload") is True:
        links += own.findall(read_page(f"https://embedr.flickr.com/photos/{number}"))
    if (shown := shown_picture(url)) and own.match(shown):
        links.append(shown)
    return [sorted(dict.fromkeys(links), key=flickr_size, reverse=True)] if links else []


def flickr_words(text, url):
    about, licences = flickr_models(text, url)
    photo, dates = about.get("photo-models", {}), about.get("photo-stats-models", {})
    owner = photo.get("owner")
    owner = next((x for x in walk(owner) if x.get("username")), {}) if isinstance(owner, dict) else {}
    return {"uploader": owner.get("username") or urlsplit(url).path.split("/")[2], "title": photo.get("title"),
            "description": html.unescape(re.sub(r"<[^>]+>", " ", photo.get("description") or "")), "license": licences.get(str(photo.get("license"))),
            "upload_date": day_of(dates.get("datePosted"))}


def tumblr_post(text, url):
    """The post, as Tumblr's own page has it. A blog's page also holds others."""
    number = re.search(r"/(\d{5,20})(?:/|$)", urlsplit(url).path)[1]
    for data in page_json(text, number):
        for post in walk(data):
            if post.get("objectType") == "post" and str(post.get("id")) == number:
                return post
    return {}


def tumblr_parts(post):
    """Who wrote what, first to last. A reblog has what others wrote before it as its trail."""
    parts = [(x.get("blog") or x.get("brokenBlog") or {}, x.get("content"), x.get("layout"), (x.get("post") or {}).get("timestamp"))
             for x in post.get("trail") or []]
    parts.append((post.get("blog") or {}, post.get("content"), post.get("layout"), post.get("timestamp")))
    return [(blog.get("name"), in_rows(content or [], layout or []), when) for blog, content, layout, when in parts]


def in_rows(content, layout):
    """The blocks of a Tumblr post in the order it shows them, which its layout can have changed."""
    order = [n for x in layout if x.get("type") == "rows" for row in x.get("display") or [] for n in row.get("blocks") or []]
    order = [n for n in dict.fromkeys(order) if isinstance(n, int) and 0 <= n < len(content)]
    return [content[n] for n in order] + [x for n, x in enumerate(content) if n not in order]


def tumblr_block(block):
    """The links to a picture, video or sound in a Tumblr post, best first. [] for words, and for what another site shows."""
    media = block.get("media")
    if block.get("type") == "image":
        return by_size([x for x in media or [] if not x.get("cropped")])
    if block.get("type") in ("video", "audio") and block.get("provider") == "tumblr":
        # The one the player has is often larger than the other, which is only named like the original.
        return list(dict.fromkeys(x for x in ((media or {}).get("url"), block.get("url")) if isinstance(x, str)))
    return []


def tumblr_media(text, url):
    """All pictures and videos of a Tumblr post, also of what it reblogs. If it has none: the video from another site,
    then the sound, and last the picture of the page it links to."""
    blocks = [block for _, content, _ in tumblr_parts(tumblr_post(text, url)) for block in content]
    if found := [links for x in blocks if x.get("type") != "audio" and (links := tumblr_block(x))]:
        return found
    for block in blocks:
        link = block.get("url")
        if block.get("type") in ("video", "link") and isinstance(link, str) and link.startswith("https://"):
            post = parse(link)
            if post["methods"] == ["video"] if post else block["type"] == "video":
                raise Elsewhere(link)
    if found := [links for x in blocks if (links := tumblr_block(x))]:
        return found
    if found := [links for x in blocks if x.get("type") == "link" and (links := by_size(x.get("poster") or []))][:1]:
        return found
    if blocks:
        raise CantRead("Found no pictures or videos in this post")
    return []


def tumblr_words(text, url):
    """Who made it is whoever wrote the first part with something to save in it, not the one who reblogged it."""
    parts = [x for x in tumblr_parts(tumblr_post(text, url)) if x[0]]
    if not parts:
        return {}
    name, content, when = next((x for x in parts if any(map(tumblr_block, x[1]))), parts[-1])
    said = [(x.get("subtype") == "heading1", x["text"]) for x in content if x.get("type") == "text" and isinstance(x.get("text"), str)]
    title = said.pop(0)[1] if said and said[0][0] else None
    return {"uploader": name, "title": title, "description": "\n".join(x for _, x in said), "upload_date": day_of(when)}


def day_of(seconds):
    try:
        return datetime.datetime.fromtimestamp(int(seconds), datetime.timezone.utc).date().isoformat()
    except (TypeError, ValueError, OverflowError, OSError):
        return None


class CantRead(Exception):
    """A reader found out why there is nothing to save. In words that explain() knows."""


class Elsewhere(Exception):
    """What the post shows is a video on another site, at this link."""


def page_address(reader, url, login=False):
    """Where a reader finds the post: its page, or the site's own address for the same as JSON."""
    if reader == "reddit" and login:
        return url + ".json?raw_json=1"
    if reader == "reddit":
        # It leaves things out unless it's asked with the right place, and says what that is when asked with the wrong one.
        number = urlsplit(url).path.strip("/").split("/")[-1]
        first = f"https://embed.reddit.com/r/all/comments/{number}/"
        text = read_page(first, ["-A", "Grabbit"])
        where = re.search(r'"canonical-url-updater" value="https://www\.reddit\.com(/(?:r|user)/[\w-]+/comments/\w+/)', text)
        return f"https://embed.reddit.com{where[1]}" if where else first
    if reader == "bluesky":
        name, post = BLUESKY_POST.fullmatch(urlsplit(url).path).groups()
        return ("https://public.api.bsky.app/xrpc/app.bsky.feed.getPostThread?depth=0&parentHeight=0&uri="
                + quote(f"at://{name}/app.bsky.feed.post/{post}", safe=""))
    if reader == "instagram":
        return url + "embed/captioned/"
    if reader == "mastodon":
        u = urlsplit(url)
        return f"https://{u.netloc}/api/v1/statuses/{MASTODON_POST.fullmatch(u.path)[1]}"
    if reader == "tumblr" and (m := re.fullmatch(r"https://([\w-]+)\.tumblr\.com/post/(\d+)", url)) and m[1] != "www":
        return f"https://www.tumblr.com/{m[1]}/{m[2]}"  # A blog looks how its owner wants. This page is the same for all.
    return url


# The readers, and whether they need the login from the browser. Dribbble needs it for the check
# its firewall makes browsers pass. The others give everything without, and read a page made for
# visitors who aren't logged in. "later" is for those that show most posts to anyone, and some only with a login.
PAGES = {"linkedin": (linkedin_media, False), "threads": (threads_media, False), "dribbble": (dribbble_media, True),
         "reddit": (reddit_media, "later"), "mastodon": (mastodon_media, False),
         "bluesky": (bluesky_media, False), "instagram": (instagram_media, False), "flickr": (flickr_media, "later"), "tumblr": (tumblr_media, "later")}
# What some pages say about the post, in the words of yt-dlp.
PAGE_WORDS = {"reddit": reddit_words, "linkedin": linkedin_words, "flickr": flickr_words, "tumblr": tumblr_words, "mastodon": mastodon_words, "threads": threads_words,
              "instagram": instagram_words}
WORDS_FILE = "words.json"
ELSEWHERE_FILE = "elsewhere"
# Where Tumblr sends a visitor who asks for a post in a blog that isn't for everyone.
LOGIN_FIRST = re.compile(r"login_required|blog_auth")
# And Threads and LinkedIn, also for one that is gone.
SENT_AWAY = re.compile(r"https://www\.(?:threads\.(?:com|net)/login|linkedin\.com/(?:signup|login|authwall|uas/login))\b")
# For a post with several: what a page may show of each one instead of the file, like the still of a video. In the same order.
STILLS = {"threads": lambda text, url: [images for videos, images in threads_items(text, url)],
          "instagram": lambda text, url: [images for video, images in instagram_parts(text)],
          "mastodon": lambda text, url: [[item["preview_url"]] if isinstance(item.get("preview_url"), str) else []
                                         for item in json.loads(text).get("media_attachments") or []
                                         if any(isinstance(item.get(k), str) for k in ("url", "remote_url"))]}
PAGE_RUNNER = ("import importlib.util, sys; "
               "spec = importlib.util.spec_from_file_location('grabbit_save', sys.argv[1]); "
               "save = importlib.util.module_from_spec(spec); spec.loader.exec_module(save); "
               "sys.exit(save.page_main(sys.argv[2:]))")


def page_command(reader, url, folder, jar, one=None):
    """Runs page_main in its own process, so it can be stopped and watched like the downloaders.
    -B: a compiled save.py inside the app would break its signature. one: see asked_one()."""
    return ([sys.executable, "-IB", "-c", PAGE_RUNNER, str(Path(__file__).resolve()), reader, url, folder] + jar
            + ([json.dumps(one)] if one else []))


def page_main(args):
    """Reads a post's page and saves what it names into a folder. Arguments: the reader, the link,
    the folder, then a cookies.txt if there is one. The caller makes that file, since this process
    can be killed and would leave the login behind. Errors go to stderr, for explain(). Last, which one
    of them it is about, as JSON, when it isn't all."""
    reader, folder, jar = args[0], Path(args[2]), [x for x in args[3:] if not x.startswith("{")]
    one = next((json.loads(x) for x in args[3:] if x.startswith("{")), None)
    url = args[1].partition("#")[0]
    read, login = PAGES[reader]
    if login == "later" and jar:
        done = page_main([x for x in args if x not in jar])
        if not done or (folder.parent / ELSEWHERE_FILE).exists():
            return done
    folder.mkdir(parents=True, exist_ok=True)
    page = folder.parent / (folder.name + "-page.html")
    address = page_address(reader, url, bool(jar))
    # Mastodon's address is made for programs, and some servers (infosec.exchange) turn away one that says it's Chrome.
    # LinkedIn answers now and then with another version of the page, without the post's pictures.
    for attempt in range(3):
        if attempt:
            time.sleep(1)
        items, text, failed, errors = page_as_it_comes(
            ["/usr/bin/curl", "-q", "-sSL", "--compressed", "--connect-timeout", "8", "--speed-limit", "1", "--speed-time",
             str(ANSWER_SECONDS), "--max-time", "30", "-A", "Grabbit" if reader == "mastodon" or reader == "reddit" and not jar else PAGE_AGENT] + WEB_ONLY + PAGE_HEADERS + (["-b", *jar] if jar else [])
            + ["-w", "\n%{http_code} %{url_effective}", address], (lambda text: read(text, url)) if reader == "threads" else lambda _: None)
        if items:
            break
        if failed:
            print(errors.strip() or "curl failed", file=sys.stderr)
            return 1
        text, _, answer = text.rpartition("\n")
        code, _, landed = answer.partition(" ")
        if code == "202":
            # Amazon's firewall in front of Dribbble answers 202 with an empty page and a challenge.
            print("The site asked for a browser check (HTTP 202 challenge)", file=sys.stderr)
            return 1
        if not code.startswith("2"):
            print(f"HTTP Error {code}", file=sys.stderr)
            return 1
        if LOGIN_FIRST.search(landed):
            print("The site wants you to log in to see this", file=sys.stderr)
            return 1
        if not login and SENT_AWAY.match(landed):
            print("The site only answered with its login page", file=sys.stderr)
            return 1
        page.write_text(text)
        try:
            items = read(text, args[1])
        except CantRead as e:
            print(e, file=sys.stderr)
            return 1
        except Elsewhere as e:
            (folder.parent / ELSEWHERE_FILE).write_text(str(e))
            return 1
        if items:
            break
    else:
        print("Found no pictures or videos in this post", file=sys.stderr)
        return 1
    # For download(), to see whether all of them came.
    (folder.parent / "expected").write_text(str(len(items)))
    if reader in PAGE_WORDS:
        with contextlib.suppress(LookupError, TypeError, AttributeError, ValueError, StopIteration):  # The files are what counts.
            (folder.parent / WORDS_FILE).write_text(json.dumps(PAGE_WORDS[reader](text, url)))
    wanted = range(1, len(items) + 1)
    if one:
        stills = STILLS[reader](text, url) if reader in STILLS else []
        parts = [part_of(links + (stills[i] if len(stills) == len(items) else [])) for i, links in enumerate(items)]
        picked = pick(parts, one, folder.parent)
        if picked != ALL:
            wanted = [picked["at"]] if picked and not picked["here"] else []
            if not wanted:
                return 0

    files = {number: (folder.parent / f"answer-{number}", folder / f"{number:03}") for number in wanted}

    def fetch(number):
        answer, target = files[number]
        for link in items[number - 1]:
            if link.startswith("https://"):
                cmd = file_command(link, url, target)
                run = subprocess.run(cmd[:2] + ["-D", str(answer)] + cmd[2:], stderr=subprocess.PIPE, text=True, errors="replace")
                if run.returncode == 0:
                    return True
                said = run.stderr or ""
                print(said + ("\n" + NOT_WRITTEN if run.returncode == CANT_WRITE and not wrote_all(said, folder) else ""), file=sys.stderr)
            target.unlink(missing_ok=True)
        return False

    with concurrent.futures.ThreadPoolExecutor(AT_ONCE) as pool:
        sent = [pool.submit(fetch, number) for number in wanted]
        while concurrent.futures.wait(sent, timeout=1).not_done:
            print(f"{PROGRESS} {sum(arrived(*both) or 0 for both in files.values()) / len(files):.1f}", flush=True)
        saved = sum(one.result() for one in sent)
    name_by_type(folder)
    return 0 if saved else 1


# ---------------------------------------------------------------- one from a post

# With "Save every picture in a post" off (config.json "wholePosts"), only what was pointed at is saved. capture.js says
# what that is after the post's own address: #grabbit-from=<the post>&grabbit-one=<its place, when the page tells>
# &grabbit-image=<the picture, as the page shows it>, and &grabbit-video for a video.
POINTED = re.compile(r"&grabbit-one(?:=(\d{1,3}))?(?=&|$)")
# A file saved that way has this note, with the names its picture goes by, and PARTIAL as well: the rest of the post isn't here.
ALONE = "no.wiltrus.grabbit.one"
PICKED = "one.json"  # What pick() found out, for download().
ALL = "all"
# Grabbit 0.9.0 numbered the files of these by name, and that isn't always the order they have in the post.
ONCE_BY_NAME = {"ArtStation", "FB", "IG", "Pinterest"}
CANT_TELL = "Grabbit couldn't tell which one of the post that is. Open the post itself, and point at it there."


def asked_one(url, site):
    """Which one of a post it is about: {"place", "shown", "video"}. None for all of it, as when the setting is on, or
    nothing was pointed at. A link can say it too: a site file has the pattern for its number under "place"."""
    if load_config().get("wholePosts") is not False or not site.get("several"):
        return None
    link, _, extras = url.partition(FROM_PAGE)
    said = POINTED.search(extras)
    if not said and "place" in site:
        said = re.search(site["place"], link.split("#")[0])
        extras = ""
    if not said:
        return None
    return {"place": int(said[1] or 0), "shown": shown_picture(url) if extras else None,
            "video": "&grabbit-video" in extras or not extras and "/video" in said[0], "pointed": bool(extras)}


# Words in an address that say which size it is, or what the folder is for: s2048x3072, image-shrink_1280, t51.82787-15.
# A stranger can have the same, and then it would be taken for a picture of the post. Thirteen letters can be a name on
# Reddit: those have thirteen letters or numbers, and one in seventy has no number.
NO_NAME = re.compile(r"[a-z]{0,2}\d{2,4}x\d{2,4}(?:_\w{1,4})*|\d{4,6}-\d{1,2}|(?![a-z]{13}$)[a-z]+(?:[-_][a-z]+)*(?:_\d{2,4}(?:_[a-z]+)?)*")


def names_in(links):
    """What tells a picture from others in the addresses of it. A site has it in many sizes, and the name of the file,
    or a long number on the way to it, is the same in all of them."""
    found = set()
    for link in links:
        u = urlsplit(link)
        # ArtStation and Mastodon write the number 105035100 as 105/035/100.
        path = re.sub(r"(?<=\d)/(?=\d{3}/)", "", unquote(u.path)) + "/" + "".join(parse_qs(u.query).get("cid", []))  # Bluesky.
        for name in re.findall(r"[\w-]{8,}", path):
            if NO_NAME.fullmatch(name):
                continue
            found.add(name)
            # Reddit puts the title in front of it in some.
            found.update(x for x in re.findall(r"[^\W_]{10,}", name) if re.search(r"\d", x) and re.search(r"[a-z]", x, re.I))
    return found


def part_of(links, kind=None):
    """One of a post's pictures or videos, for pick(): its names, and what it is."""
    return {"names": names_in(links), "kind": kind or next(filter(None, (media_kind(urlsplit(x).path) for x in links)), "image")}


def which(parts, one):
    """The one of these that was pointed at, counted from 0, or None when that can't be told. The picture itself is the
    surest, and only by a name that none of the others has. Then its place in the post."""
    own = names_in([one["shown"]]) if one["shown"] else set()
    if len(parts) == 1:  # Unless it was number three, and the site only told about one.
        return 0 if one["place"] < 2 or not one["pointed"] or own & parts[0]["names"] else None
    found = [i for i, part in enumerate(parts) if own & part["names"].difference(*(x["names"] for x in parts if x is not part))]
    if len(found) == 1:
        return found[0]
    videos = [i for i, part in enumerate(parts) if part["kind"] == "video"]
    at = one["place"] - 1
    if 0 <= at < len(parts) and (not one["video"] or not videos or at in videos):
        return at
    return videos[0] if one["video"] and len(videos) == 1 else None


def pick(parts, one, tmp):
    """Finds the one that was pointed at, and writes it to PICKED: which it is ("at", from 1), the number its file gets,
    the names of its picture, and whether it's here already. ALL when it is about the whole post after all, and None
    when nobody knows. Music isn't a part of the post, but it can be all the sound there is."""
    (Path(tmp) / PICKED).unlink(missing_ok=True)
    shown = [i for i, part in enumerate(parts) if part["kind"] != "audio"]
    at = which([parts[i] for i in shown], one) if shown else None
    if at is None:
        # A link can have a number that the post doesn't go to.
        return ALL if not one["pointed"] or not shown else None
    videos = [i for i in shown if parts[i]["kind"] == "video"]
    if one.get("sound"):
        if not videos and len(shown) < len(parts):
            return ALL
        number = videos.index(shown[at]) + 1 if shown[at] in videos else 0  # A picture has none, and isn't here either.
    else:
        number = at + 1
    others = set().union(*(parts[i]["names"] for i in shown if i != shown[at]))
    picked = {"at": shown[at] + 1, "number": number, "names": sorted(parts[shown[at]]["names"] - others), "of": len(shown),
              "here": number in one.get("here", [])}
    (Path(tmp) / PICKED).write_text(json.dumps(picked))
    return picked


def picked_in(tmp):
    try:
        return json.loads((Path(tmp) / PICKED).read_text())
    except (OSError, ValueError):
        return None


def listed_by_gallery(text):
    """The parts of a post in what gallery-dl -j wrote: [3, <link>, <what is known about it>] for each file. And what
    went wrong, which it only writes there, as [-1, {"error", "message"}], and not to stderr."""
    try:
        said = json.loads(text)
        files = [x for x in said if x[0] == 3]
        errors = [f"[error] {x[1].get('error')}: {x[1].get('message')}" for x in said if x[0] == -1]
    except (ValueError, LookupError, TypeError, AttributeError):
        return [], ""
    parts = []
    for _, link, meta in files:
        extension = "." + str(meta.get("extension") or "").lower()
        kind = "video" if link.startswith("ytdl:") else "audio" if extension in SOUND else media_kind("x" + extension)
        # Instagram has the still of a video there.
        parts.append(part_of([link.removeprefix("ytdl:")] + [x for x in meta.values() if isinstance(x, str) and x.startswith("https://")], kind))
    return parts, "\n".join(errors)


def named_in_order(text):
    """Whether the files in such a list have the same order by the name gallery-dl gives them. See ONCE_BY_NAME."""
    try:
        files = [x[2] for x in json.loads(text) if x[0] == 3]
        names = [str(((x.get("asset") or x).get("id"), x.get("media_id") or x.get("page_id"))) for x in files]
    except (ValueError, LookupError, TypeError, AttributeError):
        return True  # A later gallery-dl, which tells it in another way.
    return names == sorted(names)


def one_by_gallery(cmd, one, tmp, deadline):
    """Has gallery-dl list the files of a post, and returns (the command for the one that was pointed at, or for all of
    them, and what pick() said, an error and the new deadline)."""
    file = Path(tmp) / "list.json"
    now = together(cmd)
    for _ in range(2):
        code, deadline, err = run_download(["/bin/sh", "-c", 'file=$1; shift; exec "$@" > "$file"', "sh", str(file), *now[:-1], "-j", cmd[-1]],
                                           tmp, deadline)
        parts, wrong = listed_by_gallery(file.read_text(errors="replace"))
        err = "\n".join(filter(None, (err, wrong)))
        if parts or not flaky("g", err):
            break
        if re.search(OTHER_CODE, err):  # Then as gallery-dl does it by itself.
            now = cmd
    if not parts:
        return None, ALL, err or "Found no pictures or videos", deadline
    picked = pick(parts, one, tmp)
    return cmd if picked == ALL or not picked else cmd[:-1] + ["--range", str(picked["at"]), cmd[-1]], picked, err, deadline


# What yt-dlp knows about the videos it took, to tell which is which.
VIDEOS_FILE = "videos.json"
VIDEOS_ARGS = ["--print-to-file", "video:%(.{thumbnail,playlist_index})j", VIDEOS_FILE]


def one_by_ytdlp(files, one, tmp, sure):
    """The one of these videos that was pointed at, or None. yt-dlp only knows of the videos in a post, and doesn't say
    where in it they are. sure: it is for this kind of post, and not only for what gallery-dl can't get."""
    if len(files) == 1 and (sure or one["video"]):
        return files[0]
    try:
        about = [json.loads(line) for line in (Path(tmp) / VIDEOS_FILE).read_text().splitlines()]
    except (OSError, ValueError):
        about = []
    if len(files) == 1 or len(about) != len(files):
        return None
    # Its place isn't known here, only the still.
    at = which([part_of([str(x.get("thumbnail"))], "video") for x in about], {**one, "place": 0})
    return None if at is None else files[at]


def shown_alone(post, out):
    """The picture under the pointer, as from any other page, when it can't be told which one of the post it is."""
    one = post["one"]
    if ONLY_SOUND or not one["shown"] or one["video"] and media_kind(urlsplit(one["shown"]).path) != "video":
        return out
    link = one["shown"] + FROM_PAGE + quote(post["source"], safe="") + ("" if one["video"] else EXTRA + "picture")
    alone = generic(link)
    out = download_alone(alone)
    if not out["ok"] and out["reason"] in ASK_BROWSER and (links := for_browser(alone, link)):
        out["ask"] = links
    return out


def build_commands(post, tmp, config):
    """The downloaders to try, in order. Returns (commands, tools that are missing)."""
    download = post["site"].get("download", {})
    commands, missing = [], []
    # The cookie arguments: read once, and only for a tool that can use them.
    login = functools.cache(lambda: cookie_args(config, post["source"], post["video_url"]))

    # A playlist that may lack sound, or be another video, waits until the page itself has been tried.
    methods = post["methods"]
    streams = []
    if "stream" in methods:
        streams, whole, post["live"] = matching_streams(post["streams"], post["length"], post["media"], tmp)
        post["stream"] = streams[0] if whole and not streams[0].startswith("/") else None
        if not whole:
            methods = [m for m in methods if m != "stream"] + ["stream"]
    for method in methods:
        if method == "direct":
            target = Path(tmp) / "img" / Path(post["source"]).name
            target.parent.mkdir()
            commands.append((["/usr/bin/curl", "-q", "-fsS", "-o", str(target), post["source"]], "img"))
        elif method == "file":
            # Any other site: one picture or video file. Named by what it is once it has arrived.
            target = Path(tmp) / "f" / "download"
            target.parent.mkdir(exist_ok=True)
            links = post.get("larger", []) + [post["media"]]
            maybe = [x for x in post.get("perhaps", []) if x not in links]
            if best := archived(post["media"], config.get("quality", "compatible") == "compatible"):
                links.insert(0, best)
            elif post.get("kind") == "video":
                # The start of each version tells which is best. download() puts that one in front of the one the page plays.
                if (maybe or len(links) > 1) and tool("ffmpeg"):
                    (Path(tmp) / "m").mkdir(exist_ok=True)
                    post["versions"] = links[:-1] + maybe[:7] + links[-1:]
                    commands.append((beginnings_command(post["versions"], post.get("referer"), Path(tmp) / "m"), "m"))
                    links = links[-1:]
            elif maybe := maybe[:3]:
                (Path(tmp) / "s").mkdir(exist_ok=True)
                commands.append((versions_command(maybe + links[-2:], post.get("referer"), Path(tmp) / "s"), "s"))
            if post.get("shown") and post.get("kind") != "video" and not work_file(post["media"]):  # If the link led to a page and not to a file.
                links += [x for x in larger(post["shown"]) + [post["shown"]] if x not in links]
            for link in links:
                commands.append((file_command(link, post.get("referer"), target), "f"))
        elif method == "handed":
            target = Path(tmp) / "f" / "download"
            target.parent.mkdir()
            commands.append((["/bin/cp", post["handed"], str(target)], "f"))
        elif method == "gallery":
            base = gallery_command()
            if base is None:
                missing.append("gallery-dl")
                continue
            # The song that goes with some posts can be larger than all of the pictures.
            quiet = [] if post.get("only_sound") else ["--filter", f"'.' + extension not in {sorted(SOUND)}"]
            shown = post.get("on_page") or ""
            original = next((x for x in larger(shown) + [shown] if x.startswith("https://i.pinimg.com/originals/")), None)
            if original and not post.get("only_sound"):
                quiet = quiet + ["-o", "early=" + original]  # For TOGETHER.
            commands.append((base + ["--config-ignore", "-R", "1", "--http-timeout", str(ANSWER_SECONDS)] + quiet + login()
                             + ["-D", tmp + "/g", post["source"]], "g"))
        elif method == "page":
            reader = download.get("page")
            if reader not in PAGES:
                continue
            jar = cookie_args(config, post["source"])[1:] if PAGES[reader][1] else []
            shown = SHOWN_PICTURE + quote(post["on_page"], safe="") if post.get("on_page") else ""
            commands.append((page_command(reader, post["source"] + (FROM_PAGE + shown if shown else ""), tmp + "/p", jar, post.get("one")), "p"))
        elif method in ("video", "stream"):
            ytdlp = ytdlp_command()
            if ytdlp is None:
                missing.append("yt-dlp")
                continue
            args = list(download.get("videoArgs", []))
            if post["site"].get("key") != "Web":  # It otherwise tries the rules of two thousand sites, from A on.
                args += ["--ies", re.findall(r"\w+", post["site"]["name"])[-1].lower() + ".*,default"]
            if post.get("only_sound"):  # The other arguments below are about the picture.
                args += ["-f", SOUND_FORMATS] + download.get("soundArgs", [])
            elif config.get("quality", "compatible") == "compatible":
                args += download.get("compatibleArgs", [])
            if post.get("embedded"):
                # Some Vimeo videos only play on the pages they were made for.
                args += ["--referer", referrer(post["embedded"], post["video_url"])]
            links = [post["video_url"]]
            if method == "stream":
                links = streams
                site = urlsplit(post["media"])
                args += ["--referer", referrer(post["media"], *links), "--add-headers", f"Origin:https://{site.netloc}"]
            for link in links:
                if link.startswith("/"):  # What join_parts() wrote.
                    args, link = args + ["-f", "sound" if post.get("only_sound") else "picture+sound"], "--load-info-json=" + link

                def film(*more, args=args, link=link):
                    return (ytdlp + ["--ignore-config", "--no-playlist", WHOLE, "--socket-timeout", str(ANSWER_SECONDS),
                                     "-R", "1", "--concurrent-fragments", str(AT_ONCE), "--merge-output-format", "mp4",
                                     "--match-filters", "!is_live", "-o", tmp + "/v/%(autonumber)s.%(ext)s"]
                            + args + [*more, link])

                # The best has all the sound there is, and the quick way doesn't have surround sound. With a login, the best
                # can be something only that gives.
                if post["site"].get("key") == "YT" and (config.get("quality", "compatible") == "compatible"
                                                        or post.get("only_sound") and not config.get("cookiesFrom")):
                    commands.append((film(*UNASKED), "v"))
                    commands.append((lambda film=film: film(*login()), "v"))
                else:
                    commands.append((film(*login()), "v"))
    return commands, missing


# yt-dlp asks YouTube as two apps, a television's and Apple Vision's. The first makes it solve a puzzle that takes four
# seconds. The other has the same films, except those that need a login or are made for children. When it says no,
# yt-dlp goes on to a player with a puzzle of its own (web_embedded), and there the usual way is better. It also asks
# an iPhone app, which has the children's films without a puzzle, but none above 1080p.
UNASKED = ["--extractor-args", "youtube:player_client=visionos,-web_embedded"]


def unasked(cmd):
    """True for the quick way to a video from YouTube. What that says about a video doesn't count: there is another way."""
    return any(x.startswith(UNASKED[1]) for x in cmd)


# yt-dlp otherwise leaves out the pieces of a video that don't come, and calls that a success.
WHOLE = "--abort-on-unavailable-fragments"
# With several at once, yt-dlp can instead look for the file of one it's done with, and say that.
LOST_PIECE = r"fragment \d+ not found|No such file or directory: '[^'\n]*-Frag\d+'"
GAP = "Skipping fragment"


def without_it(cmd, err):
    """How to go on from where it was, without the piece that didn't come. A server that couldn't keep up gets to send one
    piece at a time, as it does to a browser."""
    cmd = [x for x in cmd if x != WHOLE]
    return cmd if re.search(r"HTTP Error 4(?:0\d|10)\b", err) else cmd[:-1] + ["--concurrent-fragments", "1"] + cmd[-1:]


def put_together(folder, err):
    """True when yt-dlp made a film of the pieces that did come. It can still say that it failed, since some didn't."""
    names = [p.name for p in folder.glob(SHOWN) if "-Frag" not in p.name]
    return GAP in err and "Postprocessing" not in err and all(re.fullmatch(r"\d+\.\w+", x) for x in names) and names != []


# In a film from a list of pieces, the sound can begin a little before the picture. QuickTime then opens it in black, and so
# does Finder. When it's this long before, in seconds, it's more than how the pieces were cut.
HEARD_FIRST = .2


def put_right(path):
    """What yt-dlp made, as an mp4 should be: called sound when there is no picture in it, and with a picture from the start.
    Nothing is made anew, and what is left of the sound comes at the same time as before."""
    if path.suffix.lower() != ".mp4":
        return path
    if only_heard(path):
        return path.rename(path.with_suffix(".m4a"))
    late = re.search(r": Video: [^\n]*, start (\d+\.\d+)", probe(path))
    if not late or not 0 < float(late[1]) <= HEARD_FIRST or no_room(path):
        return path
    fresh = path.with_name("." + path.name)
    # A hair earlier: the number is rounded, and the first picture must not be left out.
    run = subprocess.run(["ffmpeg", "-nostdin", "-y", "-v", "error", "-xerror", "-ss", f"{float(late[1]) - .000001:.6f}", "-i", str(path), "-map", "0",
                          "-c", "copy", "-strict", "unofficial", "-movflags", "+faststart", str(fresh)], capture_output=True)
    if run.returncode:
        fresh.unlink(missing_ok=True)
        return path
    return fresh.replace(path)


# What a server sends when it has no film: a page, or a few words for a program. Not everything `file` doesn't know:
# it calls films from some cameras application/octet-stream.
NO_FILM = re.compile(r"text/.+|application/(?:json|xml|pdf|zip|gzip)|inode/x-empty")
NO_PICTURE = re.compile(r"text/(?:html|xml)|application/(?:json|xml)")


def place_in_post(folder):
    """What to sort the files of a post by. gallery-dl names those from some sites by number, which isn't the order
    they have in the post. That is in what it wrote about each, when it knows."""
    places = {}
    for path in folder.glob(SHOWN + ".json"):
        with contextlib.suppress(OSError, ValueError, AttributeError):
            places[path.stem] = json.loads(path.read_text(errors="replace")).get("num")
    numbers = list(places.values())
    if not all(type(n) is int for n in numbers) or len(set(numbers)) < len(numbers):
        places = {}  # Several posts in one, each with its own count.
    return lambda path: (places.get(path.name, math.inf), path.name)


def another_post(tmp, number):
    """True when gallery-dl came back with another post than the one asked for. It takes the first set of
    pictures it sees on the page, which can be another post of the same page, or one from your own feed.
    A post's own set is named after it: pcb.<the post's number>. Only that one is trusted."""
    for path in (Path(tmp) / "g").glob(SHOWN + ".json"):
        try:
            found = str(json.loads(path.read_text(errors="replace")).get("set_id") or "")
        except (OSError, ValueError, AttributeError):
            continue
        if found != f"pcb.{number}":
            return True
    return False


# To open a page in the browser whose login is used.
BROWSER_IDS = {"aside": "at.studio.AsideBrowser", "chrome": "com.google.Chrome", "chromium": "org.chromium.Chromium",
               "brave": "com.brave.Browser", "edge": "com.microsoft.edgemac", "vivaldi": "com.vivaldi.Vivaldi",
               "opera": "com.operasoftware.Opera", "arc": "company.thebrowser.Browser", "dia": "company.thebrowser.dia",
               "comet": "ai.perplexity.comet", "firefox": "org.mozilla.firefox", "safari": "com.apple.Safari"}
CHECK_SECONDS = 75
CHECKED = "asked for a browser check"
TOO_MUCH = "HTTP Error 429"


def cookies_changed(browser):
    """When the browser last wrote its cookies."""
    times = [0.0]
    for pattern in COOKIE_STORES.get(browser, []):
        for path in Path.home().glob(pattern):
            for file in (path, Path(str(path) + "-wal")):
                try:
                    times.append(file.stat().st_mtime)
                except OSError:
                    pass
    return max(times)


def pass_check(config, source, again):
    """Some sites let nobody in before a browser has shown the page. Opens it, behind the other windows,
    in the browser picked under Use login, and tries again each time that browser has written its cookies,
    which takes up to half a minute. While the browser loads the page, the site can also find that too much
    is asked for at once, and that passes. Several grabs take turns, since the first opens the way for the
    others. again() returns (exit code, error output). Returns the last answer,
    or None when there's no browser to use."""
    browser = str(config.get("cookiesFrom") or "").lower()
    if browser not in BROWSER_IDS or not has_cookies(browser):
        return None
    tell(STAGE, "browser")
    waited = time.monotonic()
    with only_one("check.lock", browser):
        answer, busy = None, False
        if time.monotonic() - waited > 1:
            answer = again()
            busy = TOO_MUCH in answer[1]  # The page the first one opened is still loading.
            if not busy and CHECKED not in answer[1]:
                return answer
        seen = cookies_changed(browser)
        if not busy and subprocess.run(["/usr/bin/open", "-g", "-b", BROWSER_IDS[browser], source], capture_output=True).returncode:
            return None
        end = time.monotonic() + CHECK_SECONDS
        while time.monotonic() < end:
            time.sleep(5 if busy else 1)
            now = cookies_changed(browser)
            if now == seen and not busy:
                continue
            seen = now
            answer = again()
            busy = TOO_MUCH in answer[1]
            if not busy and CHECKED not in answer[1]:
                break
    return answer


# What Python says when a later gallery-dl, from the weekly update, isn't made the way TOGETHER expects. And when a page
# isn't what gallery-dl expects: with -j it only says which of these it was, and not that it's an unexpected error.
OTHER_CODE = r"Traceback|\b(?:Attribute|Type|Name|Import|Index|Key|Value|JSONDecode)Error\b"


CUT_OFF = r"timed out|Operation too slow|Connection (?:reset|aborted)|Remote end closed"


def flaky(sub, err):
    """Failures that often go away on the next try. Facebook answers now and then with a page
    gallery-dl can't read, and crashes on. Vimeo's player page answers 401 for about a third of
    the requests, also for public videos. ArtStation turns one away now and then. And a connection that
    went silent says nothing about the next one."""
    often = {"g": CUT_OFF + "|" + OTHER_CODE + r"|An unexpected error occurred|403 Forbidden\W+for 'https://www\.artstation\.com/",
             "v": CUT_OFF + r"|Unable to download webpage: HTTP Error 401", "p": CUT_OFF}
    return sub in often and re.search(often[sub], err) is not None


def sweep():
    """Removes what a crash or a power cut left in the save folder: downloads stop after three hours,
    so a day-old temporary folder has no owner. Only names tempfile makes, never anything else."""
    for path in (path for place in places() for path in place.glob(".*")):
        try:
            if (re.fullmatch(r"\.(?:grabbit|image)-[a-z0-9_]{8}", path.name) and not path.is_symlink()
                    and time.time() - path.stat().st_mtime > 24 * 3600):
                # On exFAT and FAT, the notes about a file are in one of their own (._name), which goes with it. Then that one
                # can't be found, and the rest must go all the same.
                shutil.rmtree(path, ignore_errors=True) if path.is_dir() else path.unlink()
        except OSError:
            pass  # A drive that doesn't let us. The grab goes on.


def download(post):
    key, source, name = post["key"], post["source"], post["site"]["name"]
    about = {"page": source, "site": name}
    existing = here_already(key, titled=bool(post.get("only_sound")))
    # The page and the time in it can be the same for two videos.
    if post.get("moment"):
        existing = [p for p in existing if post["moment"] in (note(p, "-p", name=ORIGINAL), fingerprint(p))]
    elif existing and post.get("streams") and (another := another_stream(post, existing)):
        key += "_" + another
        existing = here_already(key, titled=bool(post.get("only_sound")))
    config = load_config()
    existing, converted, still = convert_waiting(existing, config)
    notes = {p: note(p, "-p") for p in existing}
    alone = {p: note(p, "-p", name=ALONE) for p in existing}  # Those that were saved one by one.
    placed = {number_of(p): p for p in existing if alone[p]}  # Only these are known to have the number they have in the post.
    own = set(map(os.path.realpath, own_folders()))  # Another project can have its files there too, also when that is in this save folder.
    inside = [p for p in existing if os.path.realpath(p.parent) not in own]
    if not inside or any(notes[p] for p in inside):  # The rest is in the save folder of another project, or didn't all come.
        for p in (p for p in existing if p not in inside):
            where, _, came = (note(p, "-p", name=REST) or "").partition(" ")
            if came and (inside or where != this_folder()):
                notes[p], alone[p] = came, alone[p] or "-"
    elif COMPLETE not in notes.values():  # All of it is here. The other project didn't get everything, and those are its own.
        existing = [p for p in existing if not notes[p]]
        notes = dict.fromkeys(existing, "")

    def already(files):
        if set(files) & set(converted):
            return result(True, f"Converted it in {folder_name(files)}, now that there's room.", files, **about)
        if set(files) & set(still):
            return result(True, f"Already in {folder_name(files)}. There still isn't room on the disk to convert it.", files, reason="original", **about)
        return result(True, f"Already in {folder_name(files)}", files, **about)

    one, whole = post.get("one"), bool(existing) and (COMPLETE in notes.values() or not any(notes.values()))
    if one:
        called = lambda names: [p for p, own in alone.items() if set(names) & set((own or "").split())]
        if there := called(names_in([one["shown"]]) if one["shown"] else ()):
            return already(there)
        numbered = {number_of(p): p for p in existing} if whole else placed
        one = post["one"] = {**one, "sound": bool(post.get("only_sound")), "here": sorted(numbered)}
    elif whole:
        return already(existing)
    errors = []
    sweep()
    with tempfile.TemporaryDirectory(dir=ROOT, prefix=".grabbit-") as tmp:
        commands, missing = build_commands(post, tmp, config)
        youtube = post["site"].get("key") == "YT"
        if BUNDLED and youtube and (not youtube_ready() or not tool("ffmpeg")):
            return result(False, REINSTALL, reason="tool", **about)
        facebook = post["site"].get("key") == "FB" and FACEBOOK_POST.search(source)
        if facebook:
            number, *links = facebook_post(source, cookie_args(config, source)[1:])
            links = dict(zip("gv", links))
            commands = [(cmd[:-1] + [links[sub]] if links.get(sub) else cmd, sub) for cmd, sub in commands if links.get(sub) != ""]
            if not commands and not missing:
                errors.append("Found no pictures or videos")
        deadline = time.monotonic() + (YOUTUBE_START_SECONDS if youtube else IDLE_SECONDS)
        only_sound = post.get("only_sound")
        wanted = MEDIA | SOUND if only_sound or post["site"].get("download", {}).get("sound") else MEDIA
        cant_tell = lambda: result(False, CANT_TELL, reason="which", **about)
        if one and one["video"] and facebook and (len({sub for _, sub in commands}) > 1 or links.get("v", "").endswith(MORE_FILMS)):
            return cant_tell()  # Its pictures and its videos are fetched apart, and nothing says which video it is.
        # A post that yt-dlp is asked about first is one video, and that is here.
        if one and whole and len(existing) == 1 and commands and commands[0][1] == "v" and existing[0].suffix.lower() not in GENERIC_IMAGE:
            return already(existing)
        http2 = None  # Whether the server sends that way what it turned away the usual way. Tried once.
        by_name = half = False
        for at, (cmd, sub) in enumerate(commands):
            if callable(cmd):  # Reading a login takes time, and wasn't needed until now.
                cmd = cmd()
            # Whatever answered before this, this one gets its own time to start.
            deadline = max(deadline, time.monotonic() + (START_SECONDS if sub in ("g", "v", "p") else IDLE_SECONDS))
            try:
                if one and sub == "g":
                    cmd, picked, err, deadline = one_by_gallery(cmd, one, tmp, deadline)
                    if picked is None:
                        return cant_tell()
                    if picked != ALL and (there := called(picked["names"])):  # Also when it has another number here.
                        return already(there)
                    by_name = (whole and picked != ALL and post["site"].get("key") in ONCE_BY_NAME
                               and not named_in_order((Path(tmp) / "list.json").read_text(errors="replace")))
                    if picked != ALL and picked["here"] and (not by_name or alone[numbered[picked["number"]]]):
                        return already([numbered[picked["number"]]])
                    # With all of them here, this one is too, whatever its number is.
                    if cmd and whole and (picked == ALL or by_name and sum(not x for x in alone.values()) >= picked["of"]):
                        return already(existing)
                    if cmd is None:
                        errors.append(err)
                        continue
                    # Now it asks for the post once more, and that takes as long as the first time.
                    deadline = max(deadline, time.monotonic() + START_SECONDS)
                if one and sub == "v":
                    cmd = cmd[:-1] + VIDEOS_ARGS + cmd[-1:]
                if http2 and sub in ("s", "f"):
                    cmd = over_http2(cmd)
                for attempt in range(3):
                    now = together(cmd) if sub == "g" and attempt == 0 else cmd
                    code, deadline, err = run_download(with_extras(now, sub), tmp, deadline)
                    if sub in ("s", "f") and http2 is None and turned_away(cmd, err):
                        again = run_download(over_http2(cmd), tmp, time.monotonic() + IDLE_SECONDS)
                        http2 = any(p.stat().st_size for p in (Path(tmp) / sub).glob(SHOWN))
                        if http2:
                            code, deadline, err = again
                    # A link to one picture can only give that picture.
                    if sub == "g" and facebook and "fbid=" not in cmd[-1] and another_post(tmp, number):
                        # Also happens now and then with a login. The next answer is usually right.
                        shutil.rmtree(Path(tmp) / "g", ignore_errors=True)
                        if attempt == 0 and has_cookies(str(config.get("cookiesFrom") or "").lower()):
                            continue
                        err += "\nFacebook sent another post"
                        break
                    if sub == "p" and code and CHECKED in err and attempt == 0:
                        def again():
                            jar = cookie_args(config, source)[1:]
                            reader = post["site"]["download"]["page"]
                            code, _, err = run_download(page_command(reader, source, tmp + "/p", jar, one), tmp,
                                                        time.monotonic() + 2 * IDLE_SECONDS)
                            return code, err

                        code, err = pass_check(config, source, again) or (code, err)
                        deadline = time.monotonic() + IDLE_SECONDS
                    if not (code and flaky(sub, err) and not any((Path(tmp) / sub).glob(SHOWN))):
                        break
                if sub == "f" and err == LIVE:  # yt-dlp would fetch it for as long as it's allowed to.
                    return result(False, explain([err], [])[1], reason="live", **about)
                if sub == "f" and code == 28 and post.get("referer"):  # It took too long.
                    raise subprocess.TimeoutExpired(cmd, IDLE_SECONDS, stderr=err.encode())
                if sub == "s":
                    # Several versions of one picture. Those that are only guesses say nothing about what went wrong.
                    best = largest([Path(tmp) / "s" / str(i) for i in range(cmd.count("-o"))])
                    if not best:
                        if err.count("curl: (28)") == cmd.count("-o"):  # Nor will the server answer the next question.
                            return result(False, SILENT, reason="timeout", **about)
                        continue
                    best.rename(Path(tmp) / "f" / "download")
                    code, err, sub = 0, "", "f"
                if sub == "m":
                    best = best_video(post["versions"], len(post.get("larger", [])), Path(tmp) / "m",
                                      config.get("quality", "compatible") == "compatible")
                    shutil.rmtree(Path(tmp) / "m", ignore_errors=True)
                    if best != post["media"]:
                        commands.insert(at + 1, (file_command(best, post.get("referer"), Path(tmp) / "f" / "download"), "f"))
                    continue
                if err == FULL or code and sub == "v" and "Postprocessing" in err and no_room(Path(tmp) / "v"):  # Nor for another try.
                    return result(False, NO_ROOM, reason="full", **about)
                if code and unasked(cmd):  # The next one says what is wrong.
                    shutil.rmtree(Path(tmp) / "v", ignore_errors=True)
                    continue
                errors.append(err)
                if sub == "p" and code and (Path(tmp) / ELSEWHERE_FILE).exists():
                    return {**result(False, "", reason="elsewhere", **about), "elsewhere": (Path(tmp) / ELSEWHERE_FILE).read_text()}
                # gallery-dl exits non-zero when one file of many fails. Keep what arrived.
                # Other tools can leave partial intermediate files, so they must succeed.
                if code and sub != "g" and not (sub == "v" and put_together(Path(tmp) / "v", err)):
                    if (sub == "v" and WHOLE in cmd and re.search(LOST_PIECE, err)
                            and any(p.stat().st_size for p in (Path(tmp) / "v").glob("*.part*"))):
                        # Better with a gap than not at all, when that is said. It goes on from where it was, if anything came.
                        commands.insert(at + 1, (without_it(cmd, err), sub))
                    elif sub == "v":  # The next one must not go on from half a video.
                        shutil.rmtree(Path(tmp) / "v", ignore_errors=True)
                        # yt-dlp knows some video servers by name, and looks for a page there (Screen9, on DN). This is the list itself.
                        if post.get("streams") and cmd[-1] != post["video_url"] and re.search(r"^ERROR: \[(?!generic\])", err, re.M):
                            commands.insert(at + 1, (cmd[:-1] + ["--ies", "generic", cmd[-1]], sub))
                    continue
            except subprocess.TimeoutExpired as e:
                # When not even the quick way to YouTube got an answer, the other one won't either.
                if sub in "ms" or unasked(cmd) and any((Path(tmp) / "v").glob("*")):
                    shutil.rmtree(Path(tmp) / "v", ignore_errors=True)
                    continue
                code, err = 1, (e.stderr or b"").decode(errors="replace")
                errors.append(err)
                # What had come of a post is kept, as when the rest of it fails.
                if sub != "g" or not any(p.suffix.lower() in wanted and p.stat().st_size for p in (Path(tmp) / "g").glob(SHOWN)):
                    if not ROOT.is_dir():  # Taken out. A downloader can then wait for it instead of giving up.
                        return result(False, NO_FOLDER, reason="folder", **about)
                    reason, message = explain(errors, missing)
                    if reason != "ratelimit":  # The site asked for a pause, and gallery-dl would wait for as long as that.
                        reason, message = "timeout", SILENT
                    return result(False, message, reason=reason, **about)
            except OSError:
                continue
            if sub == "f" and (found := Path(tmp) / sub / "download").exists() and found.stat().st_size and stops_early(found):
                if cmd[0] == "/usr/bin/curl" and "--parallel" not in cmd and arrived(Path(tmp) / "answer", found) is None:
                    first = found.rename(Path(tmp) / "first")  # Nobody said how long it is. The next answer can be all of it.
                    with contextlib.suppress(subprocess.TimeoutExpired, OSError):
                        code, deadline, _ = run_download(cmd, tmp, max(deadline, time.monotonic() + IDLE_SECONDS))
                        if code:
                            found.unlink(missing_ok=True)
                    if not found.exists() or found.stat().st_size < first.stat().st_size:
                        first.replace(found)
                    code = 0
                if stops_early(found):
                    if any(sub == "f" for _, sub in commands[at + 1:]) or not can_be_seen(found):
                        found.unlink()
                        errors.append("The file stopped in the middle")
                        continue
                    half = True
            if sub == "f":
                found = Path(tmp) / sub / "download"
                # Only the requested page can identify the picture. A guessed URL may lead to a site's error page.
                picture = (cmd[-1] == post.get("media") and not post.get("shows") and found.exists()
                           and mime_type(found) not in EXTENSIONS and page_picture(found, cmd[-1]))
                kind = mime_type(found) if found.exists() else ""
                itself = post.get("media") if cmd[-1] in (post.get("media"), str(found)) else None  # Or handed over by the browser.
                name_by_type(Path(tmp) / sub, itself)
                if kind and not kind.startswith("text/") and not any((Path(tmp) / sub).glob(SHOWN)):
                    errors.append("Found another kind of file")
                # A page that came instead of the file, like one that asks for a login, has a picture of its own.
                named = post.get("shown") or media_kind(urlsplit(cmd[-1]).path)
                if picture and (post.get("kind") in ("video", "audio") or named and not same_picture(picture, cmd[-1])):
                    picture = None  # The picture under the pointer is next, if there is one, or else the browser.
                if picture:
                    # The link led to a page about the picture. Fetch the picture that page names.
                    for link in larger(picture) + [picture]:
                        try:
                            code, deadline, err = run_download(file_command(link, cmd[-1], found), tmp, deadline)
                            errors.append(err)
                            if code:
                                found.unlink(missing_ok=True)
                                continue
                            name_by_type(found.parent)
                        except (subprocess.TimeoutExpired, OSError):
                            break
                        if any(found.parent.glob(SHOWN)):
                            break
            files = sorted((p for p in (Path(tmp) / sub).glob(SHOWN) if p.is_file() and p.stat().st_size > 0
                            and (p.suffix.lower() in wanted or only_sound and sub == "v" or sub == "f" and p.suffix in WORK_FILES)), key=place_in_post(Path(tmp) / sub))
            if sub == "v" and (pages := [p for p in files if NO_FILM.fullmatch(mime_type(p))]):
                # yt-dlp takes what a server answers for the film, also when that is a page that says it's gone.
                files = [p for p in files if p not in pages]
                for p in pages:
                    p.unlink()
                if not files:
                    errors.append("Unsupported URL")
                    continue
            if sub == "g" and (pages := [p for p in (Path(tmp) / "g").glob(SHOWN) if p.suffix != ".json" and NO_PICTURE.fullmatch(mime_type(p))]):
                # gallery-dl does the same with pictures, and doesn't say that one is missing.
                files, code = [p for p in files if p not in pages], code or 1
                errors.append("Found another kind of file")
            if sub in ("g", "p") and (parts := [p for p in files if stops_early(p)]):
                for p in parts:  # Not kept, so that the next grab fetches it.
                    p.unlink()
                files, code = [p for p in files if p not in parts], code or 1
                errors.append("The file stopped in the middle")
            if sub == "v" and files and post.get("streams") and not only_sound and tool("ffmpeg") and not video_codec(files[0]):
                errors.append("Found only sound")
                shutil.rmtree(Path(tmp) / "v", ignore_errors=True)
                continue
            if sub == "v" and files and any(map(stops_early, files)):
                files = [p for p in files if not stops_early(p) or can_be_seen(p)]
                half = bool(files)
                if not files:
                    errors.append("The file stopped in the middle")
                    shutil.rmtree(Path(tmp) / "v", ignore_errors=True)
                    continue
            if sub == "v" and not only_sound and tool("ffmpeg"):
                files = [put_right(p) for p in files]
            if sub == "v" and not code and not files:
                # yt-dlp is happy with sound, and with a page that has no video in it.
                others = [p for p in (Path(tmp) / "v").glob(SHOWN) if p.is_file() and p.stat().st_size]
                # A link that doesn't say what it holds, from a server that wouldn't tell, can be anything.
                files = [p.rename(p.with_suffix(EXTENSIONS[mime_type(p)])) for p in others if mime_type(p) in OLD_FILMS
                         or p.suffix == ".unknown_video" and EXTENSIONS.get(mime_type(p)) in wanted]
            if sub == "v" and not code and not files:
                sound = post.get("kind") != "audio" and all(mime_type(p).startswith("audio/") or p.suffix.lower() in {".m4a", ".opus"} for p in others)
                errors.append("Unsupported URL" if not others else "Found only sound" if sound
                              else "Found another kind of file")
            if sub == "img" and files and not mime_type(files[0]).startswith("image/"):
                continue
            picked = picked_in(tmp) if one and sub in ("g", "p") else None
            if one and sub == "p" and not code and not files:
                return already([numbered[picked["number"]]]) if picked else cant_tell()
            if one and sub == "v" and files:
                video = one_by_ytdlp(files, one, tmp, commands[0][1] == "v")
                if not video:
                    if one["shown"]:
                        return cant_tell()
                    shutil.rmtree(Path(tmp) / "v", ignore_errors=True)
                    continue
                files, picked = [video], {"number": one["place"] or 1, "names": [], "of": 1 if len(files) == 1 else 0}
            silent = [p for p in files if p.suffix.lower() in GENERIC_IMAGE or not sound_in(p)] if only_sound else []
            if silent:  # Pictures in the same post, and videos without sound.
                files = [p for p in files if p not in silent]
                if not files:
                    errors.append("Found no sound")
                    if picked and all(p.suffix.lower() in GENERIC_IMAGE for p in silent):
                        break  # A picture was pointed at. The next one would find the sound of something else.
                    for p in silent:  # The next one must not go on from this one.
                        p.unlink()
                    continue
            if files:
                account = account_from(tmp, sub) or (account_in_link(source) if sub == "p" else None)
                # Files that are here from last time, when only part of the post came through.
                prints = {p: fingerprint(p) for p in files}
                # The number each has in the post, when some were saved one by one. A page reader names its files by it.
                sure = sub == "p" and not only_sound or sub == "g" and code == 0 and not only_sound
                numbers = {}
                if picked or any(alone.values()):
                    place = place_in_post(Path(tmp) / sub)
                    for i, p in enumerate(files, 1):
                        numbers[p] = (picked["number"] if picked else int(p.stem) if sub == "p" and not only_sound
                                      else place(p)[0] if code and place(p)[0] < math.inf else i)
                taken = placed if sure and not picked else ()
                if picked and (there := [p for p in existing if notes[p] == prints[files[0]]]):
                    return already(there)
                files = [p for p in files if prints[p] not in notes.values() and numbers.get(p) not in taken]
                total = len(existing) + len(files)
                expected = max(0, expected_files(tmp, sub) - len(silent))
                # gallery-dl's count includes parts it skips on purpose, such as embeds. Only an error
                # means something is missing. A page reader exits 0 as long as one file came.
                failed = code != 0 or sub == "p"
                gaps = sub == "v" and GAP in err
                partial = gaps or half or not picked and failed and (total < expected if expected else code != 0)
                # Convert the entire post first. Cancelling a later video must not leave an
                # incomplete post that looks like a duplicate on the next attempt.
                known, naming = known_about(post, tmp, sub, files, account), config.get("naming", "date")
                made, left = ({p: just_sound(p, tmp, i) for i, p in enumerate(files, 1)}, {}) if only_sound else as_wanted(files, tmp, config)
                ready = [made.get(p, p) for p in files]
                titles = [title_tag(known[p], post, account if naming == "date" else None) if only_sound else None for p in files]
                if config.get("details") is not False:
                    write_in({made.get(p, p): known[p] for p in files})
                # The rest of the post can come later. Not when this is all there is, or was here and has been thrown away.
                apart = picked and picked["of"] != 1 and not whole
                for p, downloaded in zip(ready, map(prints.get, files)):
                    if left.get(p):
                        wait_for_room(p, known[p], config)
                    if partial or apart:
                        note(p, "-w", downloaded)
                    if apart or picked and by_name:
                        note(p, "-w", " ".join(picked["names"]) or "-", name=ALONE)
                    if post.get("moment"):
                        note(p, "-w", post["moment"], name=ORIGINAL)
                    if post.get("stream") == cmd[-1]:
                        note(p, "-w", stream_mark(cmd[-1]), name=STREAM)
                saved = []
                number = last = max(map(number_of, existing), default=0)
                with on_their_drives(ready) as there, defer_stop(committing=True):
                    for p, title, came in zip(ready, titles, files):
                        at, folder = there[p]
                        if came in numbers:  # Unless another one has it already.
                            number = numbers[came] - 1 if numbers[came] not in map(number_of, existing) else max(last, *numbers.values(), picked["of"] if picked else 0)
                        # On a case-insensitive volume, IG_Abc and IG_abc can collide.
                        while True:
                            number += 1
                            stem = file_stem(f"{title}_{key}" if title else key, number, account, naming)
                            dest = folder / (stem + p.suffix.lower())
                            try:
                                if not os.path.lexists(dest) and publish(at, dest, source) is not False:
                                    break
                            except OSError:
                                if at == p:
                                    raise
                                at, folder, number = p, close_by(p), number - 1  # The drive has been taken out.
                        saved.append(dest)
                    every = {**notes, **dict(zip(saved, map(prints.get, files)))}
                    if len({p.parent for p in every}) > 1:
                        for p, came in every.items():
                            if came and came != COMPLETE:
                                note(p, "-w", f"{this_folder()} {came}", name=REST)
                    # The app makes one of the account and the site, and doesn't know it when the video is from another one.
                    credit = next((x["credit"] for x in known.values() if x.get("credit") and (
                        post["site"].get("key") == "Web" or not x["credit"].endswith(" / " + site_name(post["site"])))), None)
                    if not partial and not picked and any(notes.values()):
                        for p in [*existing, *saved]:
                            note(p, "-w", COMPLETE)
                            if alone.get(p):
                                note(p, "-d", name=ALONE)
                if picked or sub == "f" and saved:  # What is here from before is the first part of the same file.
                    existing, total = [], 1
                elif any(alone.values()):
                    existing, new, saved = sorted(existing + saved, key=number_of), saved, []
                    if not new and not partial:
                        return already(existing)
                if partial:
                    count = f"{total} of {expected}" if expected else str(total)
                    missed = "" if expected else " Some of the video didn't come through." if gaps else " It stops in the middle, so some of it is missing." if half else " Some files didn't come through."
                    # A video that is private or gone stays missing, so say so instead of asking for a retry.
                    why, advice = explain(errors, missing)
                    retry = ("The rest is private, gone or needs a login, so grabbing it again won't help." if why in PERMANENT
                             else advice if why in ("full", "ratelimit") else "Grab it again to try the rest.")
                    return result(True, f"Saved {count} from {name} to {folder_name(existing + saved)}.{missed} {retry}",
                                  existing + saved, reason="partial", account=account, credit=credit, **about)
                kept = (". There wasn't room on the disk to convert it, so you got the original. Free up some space, and grab it again."
                        if any(left.values()) else ". A file couldn't be converted, so you got the original." if left else "")
                first = place_on_page(tmp, "" if only_sound else "sound" if kind_of(saved[0]) == "sounds" else "video") if sub == "v" else ""
                if sub == "v" and facebook and links["v"].endswith(MORE_FILMS):
                    first = " This is the first of several videos in the post."
                count = total if not only_sound else "the sound" if total == 1 else sounds_of(total, sum(p.suffix.lower() in SOUND for p in files) if sub == "g" else 0)
                return result(True, f"Saved {count} from {name} to {folder_name(existing + saved)}{kept or first and '.'}{first}",
                              existing + saved, reason="first" if first else "original" if left else None,
                              account=account, credit=credit, **about)
    if cookie_problem:
        errors.insert(0, cookie_problem)
    if post.get("live"):
        errors.append(LIVE)
    if not ROOT.is_dir():  # The drive was taken out, and each downloader has its own words for that.
        return result(False, NO_FOLDER, reason="folder", **about)
    reason, message = explain(errors, missing)
    # A tool that doesn't know the site finds nothing there, and that isn't why. Other sites can cut off all but browsers.
    if reason in ("failed", "unsupported") and post["site"].get("key") != "Web" and re.search(CUT_OFF, "\n".join(errors), re.I):
        reason, message = "network", UNREACHABLE
    if reason == "unsupported" and post["site"].get("key") != "Web":
        # The post is known, so there is nothing to point better at. When a tool stumbled, nobody knows what is in it.
        reason, message = ("failed", FAILED) if re.search(OTHER_CODE + "|An unexpected error", "\n".join(errors)) else (
            "nomedia", "This post has no pictures or videos to save.")
    if post.get("only_sound") and reason in ("unsupported", "nomedia"):
        message = NO_SOUND
    # On a site Grabbit doesn't know, 401 can also be the answer to anything that isn't a browser.
    if reason == "login" and post["site"].get("key") == "Web" and "login" != explain(
            [re.sub(r"\b401\b|unauthorized", "", error, flags=re.I) for error in errors], missing)[0]:
        reason, message = "refused", ("The site turned Grabbit away, or wants a login. Copy the picture in your browser and "
                                      "choose Save from Clipboard.")
    # A browser can copy a picture, and not a video. What helps there is a newer yt-dlp, when it isn't over by itself.
    if reason == "refused" and (post.get("only_sound") or post.get("kind") in ("video", "audio") or post.get("length")
                                or post["site"].get("key") in ("YT", "VM", "TikTok", "NRK") and post.get("methods") != ["gallery"]):
        message = TURNED_AWAY + NEWER_TOOLS
    if message == FAILED:
        message += " Copy the picture in your browser and choose Save from Clipboard." if post.get("kind") == "image" else " Try again." + NEWER_TOOLS
    return result(False, login_advice(reason, message, config, name), reason=reason, **about)


# The app adds this to the address of the open page, when it couldn't see what the pointer was on.
# With "=extension", the browser could show it with Grabbit's extension. With "=busy", it has the extension, but
# the page didn't answer in time.
ONLY_PAGE = re.compile(r"#grabbit-page(?:=(extension|busy))?$")
# And capture.js this, with how many MB it is, for a file only the page has that the browser can't hand over.
HEAVY = re.compile(r"&grabbit-heavy=(\d+)")
# And this, when the browser holds the key to the video (DRM).
HAS_KEY = "&grabbit-locked"


def save_link(url):
    locked = HAS_KEY in url.partition(FROM_PAGE)[2]
    if moment := MOMENT.search(url.partition(FROM_PAGE)[2]):
        if locked:
            return result(False, "This video is DRM protected, so its picture can't be saved.", reason="drm", page=split_page(url)[1])
        return moment_from_file(url, float(moment[1]), moment[2])
    if locked:
        # Some players ask for a key they never use, so the page gets its chance.
        out = save_post(url)
        # Without a network nobody has looked, so nobody knows.
        told = out["ok"] or out["reason"] in ("full", "toolarge", "tool", "ffmpeg", "network")
        return out if told else result(False, LOCKED, reason="drm", page=split_page(url)[1])
    if heavy := HEAVY.search(url.partition(FROM_PAGE)[2]):
        out = save_post(url)
        return out if out["ok"] else result(False, f"The file is {heavy[1]} MB, and only the page has it. Use the page's own "
                                            "download button.", reason="toolarge", page=split_page(url)[1])
    page = ONLY_PAGE.search(url)
    if not page:
        return save_post(url)
    url = url[:page.start()]
    if page[1] == "busy" and not parse(url):
        return result(False, "The page is busy. Give it a moment, and press again.", reason="timeout", page=url)
    out = save_post(url)
    if not out["ok"] and out["reason"] in ("unsupported", "failed", "nomedia") and not parse(url):
        out["reason"] = "page"
        out["message"] = ("Grabbit can only see which page is open here. Open the post, picture or video itself, then try again."
                          + (" Or add the extension: Grabbit Settings → Browser → Set Up." if page[1] else
                             " For one picture, right-click it, choose Copy Image Address, and then Save from Clipboard in the rabbit's menu."))
    return out


# capture.js gives how long it is when it plays something it can't find the file of. Without a list of its pieces either,
# saying that there is no video would be wrong: someone is looking at it.
PUT_TOGETHER = "The page puts this together itself while it plays, so there is no file to save."


def named_post(page):
    """The post for the one video a page names, or False. LOCKED when the site says that it is."""
    link = video_named_by(page)
    if link == LOCKED:
        return LOCKED
    post = link and (parse(link) or generic(link))
    if not post:
        return False
    if post["site"].get("key") == "VM":
        post["embedded"] = split_page(link)[1]
    post["latest"] = LATEST in link
    if post.get("streams"):
        post["methods"] = ["stream"]  # yt-dlp has had the page already, or can't read it.
    return post


def newest(out, post):
    """The answer, with a word about which episode it is when the link was to a whole podcast."""
    if out["ok"] and post.get("latest") and out["reason"] is None:
        out["message"], out["reason"] = f"{out['message'].rstrip('.')}. This is the newest episode.", "first"
    return out


def for_browser(post, url):
    """The links of a picture or file under the pointer, best first, for the browser to try when a site turned
    Grabbit away: it may be behind a login. Nothing for a page, or a player in one."""
    if post["site"].get("key") != "Web" or not post.get("referer") or post["streams"]:
        return []
    # A picture can be opened on its own, and is its own page then.
    if post["media"] == post["referer"] and post["kind"] != "image":
        return []
    if re.search(r"&grabbit-(?:frame|length|locked)", url):
        return []
    links = post.get("larger", [])[:2] + [post["media"]] + ([post["shown"]] if post.get("shown") and not ONLY_SOUND and not work_file(post["media"]) else [])
    return list(dict.fromkeys(links))


# Where the picture is the cover of what the page plays.
COVERS = re.compile(r"https://(?:www\.)?archive\.org/details/[^/?#]+")


def download_alone(post):
    if ONLY_SOUND and post.get("kind") == "image" and COVERS.match(post.get("referer") or "") and post["media"] != post["referer"]:
        return download_alone(generic(post["referer"]))
    if ONLY_SOUND and post.get("kind") == "image":
        return result(False, NO_SOUND, reason="nosound", page=post["source"], site=post["site"]["name"])
    if ONLY_SOUND and post.get("kind") != "audio":  # That is a sound already, and saved as one.
        # With a name of its own. The video can be here too, or come later.
        post = {**post, "only_sound": True, "key": post["key"] + "_Sound"}
    with only_one("grabs.lock", post["key"]):  # Also in another save folder. They can have one for films in common.
        return download(post)


LASTS = r"&grabbit-length=(?!0\.00)"  # What was pointed at is a film or a sound, in a player.


def save_post(url):
    try:
        url = long_link(url)
        post = parse(url)
        if post and post["site"].get("key") == "VM":
            post["embedded"] = split_page(url)[1]
        if post and ("page" in post["methods"] or post["site"].get("key") == "Pinterest"):
            post["on_page"] = shown_picture(url)
        if post and (one := asked_one(url, post["site"])):
            post["one"] = one
        if not post and is_local(urlsplit(split_page(url)[0]).hostname):
            return result(False, "Grabbit only saves from the web, not from this Mac or your local network.",
                          reason="local")
        post = post or parse(on_tumblr(url))
        if not post and (episode := parse(newest_episode(url))):
            post = {**episode, "latest": True}
        if not post and (site := listed(url, "many")):
            what = "videos" if site.get("download", {}).get("methods") == ["video"] else "posts"
            return result(False, f"This page has many {what}. Open the one you want first.", reason="unsupported",
                          page=url, site=site["name"])
        post = post or generic_post(url)
    except ValueError:
        return result(False, "That is not a valid link.", reason="invalid")
    if not post:
        return result(False, "Grabbit doesn't support this link yet. Copy it from the post itself.",
                      reason="unsupported")
    try:
        page = post["media"].split("#")[0] if post["site"].get("key") == "Web" and post["methods"] == ["video"] else ""
        # yt-dlp doesn't know TV 2, and waits for a server VGTV no longer has.
        first = page and asks_player(page)
        named = named_post(page) if first else None
        if named == LOCKED:
            return result(False, LOCKED, reason="drm", page=page, site=post["site"]["name"])
        if named:
            named["about"] = post["about"]
        out = newest(download_alone(named or post), named or post)
        if link := out.pop("elsewhere", None):
            return save_post(link)
        if out["reason"] == "which":
            return shown_alone(post, out)
        if named:
            other = None
        elif page and not out["ok"] and out["reason"] in ("unsupported", "failed", "nomedia"):
            other = None if first else named_post(page)
            if other and other.get("latest") and (post.get("shown") or re.search(LASTS, url)):
                other = None  # A film was pointed at, on a page that has a podcast too. That isn't it.
        elif (not out["ok"] and post["methods"] == ["file", "video"] and post.get("referer")
                and media_kind(urlsplit(post["media"]).path) == "video" and out["reason"] in ("failed", "missing", "network", "ratelimit")):
            # An address the site left behind and no longer serves. Its player has another one.
            other = generic(post["referer"])
        else:
            other = None
        if other:
            other["about"] = post["about"]
            second = newest(download_alone(other), other)
            if second["ok"] or second["reason"] in ("live", "drm", "login"):
                out, named = second, other
        if not named and not out["ok"] and out["reason"] in ASK_BROWSER and (links := for_browser(post, url)):
            out["ask"] = links
        if (out["reason"] in ("unsupported", "nomedia") and not out["ok"] and not post.get("streams")
                and re.search(LASTS, url.partition(FROM_PAGE)[2])):
            out["message"] = PUT_TOGETHER
        # The still of a video that waited for someone to press play. Better than nothing.
        if not out["ok"] and not out.get("ask") and post.get("shown") and "video" in post["methods"] and not ONLY_SOUND:
            link = post["shown"] + FROM_PAGE + quote(split_page(url)[0], safe="") + "&grabbit-picture" + said_as_sent(url)
            still = download_alone(generic(link))
            nothing = out["reason"] in ("unsupported", "nomedia") and out["message"] != PUT_TOGETHER
            only = IN_FRAME in url and nothing  # It may have been no more than a picture all along.
            if still["ok"] and still["files"] and not still["message"].startswith("Already in"):
                still.update(reason="still", message=f"{still['message'].rstrip('.')}. Found no video there, so you got the picture." if nothing
                             else f"{out['message']} Saved its picture instead.")
            elif only and still["reason"] in ASK_BROWSER and (links := for_browser(generic(link), link)):
                still["ask"] = links
            if still["ok"] or only:
                return still
        return out
    except FileNotFoundError as e:
        if e.filename and Path(e.filename).name in ("ffmpeg", "ffprobe"):
            return result(False, REINSTALL, reason="ffmpeg")
        if not ROOT.is_dir():
            raise
        return result(False, BROKEN, reason="failed")
    except OSError as e:
        if e.errno in (errno.EACCES, errno.EPERM, errno.EROFS, errno.ENOSPC, errno.EDQUOT):
            raise  # The save folder: a locked or full drive, or one macOS doesn't let Grabbit into.
        return result(False, BROKEN, reason="failed")
    except subprocess.SubprocessError:
        return result(False, BROKEN, reason="failed")


# ---------------------------------------------------------------- all pictures on a page

PAGE_PICTURES = 500
PICTURE_LEAST = 64


def page_versions(link):
    """larger() for many pictures at once. Wikimedia turns everyone away for ten minutes after a handful of
    originals in a row, which would stop the shortcut too. Its copies have no such limit, and capture.js asks for
    the widest one that isn't blown up."""
    u = urlsplit(link)
    if u.hostname in ("upload.wikimedia.org", "thumb.wikimedia.org") and "/thumb/" in u.path and ".svg/" not in u.path:
        return []
    return larger(link) + [file_behind(link)]


def page_links(entries):
    """The links to try for each picture on a page, best first. An entry from capture.js is a link, or
    <the file it links to>#<the picture as shown>. The same picture in two sizes counts once."""
    safe, found, seen = {}, [], set()
    for entry in entries[:PAGE_PICTURES]:
        links = []
        tries = [link for link in str(entry).split("#")[:2] if re.fullmatch(r"https://\S+", link) and full_link(link, link)]
        if len(tries) == 2 and (WIKI_PAGE.search(tries[0]) or work_file(tries[0])):
            tries = tries[1:]
        for link in tries:
            for candidate in [*page_versions(link), link]:
                host = urlsplit(candidate).hostname
                if host not in safe:
                    safe[host] = bool(host) and not is_local(host)
                if safe[host] and candidate not in links:
                    links.append(candidate)
        if links and links[0] not in seen:
            seen.add(links[0])
            found.append(links)
    return found


def setting(value):
    """The value of a setting in a file curl reads. Each has a line of its own, so whatever is in it stays on that line."""
    text = str(value)
    for character, written in ("\\", "\\\\"), ('"', '\\"'), ("\n", "\\n"), ("\r", "\\r"):
        text = text.replace(character, written)
    return f'"{text}"'


def from_camera(path):
    """Whether this comes from a camera that sends one picture after the other, with a line of dashes in front of each. It
    never ends, and the other pictures of the page would wait for it."""
    with contextlib.suppress(OSError), open(path, "rb") as file:
        return file.read(400).lstrip().startswith(b"--")
    return False


furthest = -1  # How many percent of a page's pictures the app has been told about.


def fetch_pictures(links, referer, tmp, before, total, again=False):
    """Downloads {name: link} into tmp, some at a time. Returns the names that came, and what went wrong.
    curl gives up on one that stalls by itself, so the others go on. before is how many are done already. again:
    these are from servers that gave nothing the usual way."""
    global furthest
    for apart in (on_wikimedia, wants_http2):  # Those are asked in their own way.
        some = {name: link for name, link in links.items() if apart(link)}
        if some and len(some) < len(links):
            came, errors = fetch_pictures({n: x for n, x in links.items() if n not in some}, referer, tmp, before, total)
            more, others = fetch_pictures(some, referer, tmp, before + len(links) - len(some), total)
            return came + more, errors + others
    setup = Path(tmp) / "links"
    setup.write_text("".join(f"url = {setting(link)}\noutput = {setting(Path(tmp) / name)}\n" for name, link in links.items()))
    # Six from one server is what browsers do. A picture search has them on hundreds. One that has enough to do says
    # so, and when to come back.
    most = max(6, min(16, len({urlsplit(link).hostname for link in links.values()})))
    pace = (["--rate", "1/s", "--retry", "3", "--retry-max-time", "45"] if all(map(on_wikimedia, links.values()))
            else ["--parallel", "--parallel-max", str(most), "--retry", "1", "--retry-max-time", "14"])
    cmd = (["/usr/bin/curl", "-q", "-fsSL", "--globoff"] + pace + ["--connect-timeout", "15",
            "--speed-limit", "1", "--speed-time", "15", "--max-filesize", "2G"]
           + (over_http2 if again else list)(as_browser(referer, *links.values())) + ["-w", "%{stderr}%{exitcode} %{filename_effective}\\n", "-K", str(setup)])
    # On stderr, among what went wrong. What curl says on stdout is kept until there is a lot of it, and the bar stands still.
    with tempfile.TemporaryFile() as told, downloader(cmd, tmp, told, told) as proc:
        while True:
            ended = proc.poll() is not None
            said = os.pread(told.fileno(), 1 << 22, 0).decode(errors="replace")
            lines = re.findall(r"^\d+ /.*(?=\n)", said, re.M)
            percent = min(100, 100 * (before + len(lines)) // max(total, 1))
            if percent > furthest:  # The next round can find that there are more of them. The bar doesn't go back.
                furthest = percent
                tell(PROGRESS, str(percent))
            left = links.keys() - set(map(os.path.basename, lines))
            large = {name for name in links if (file := Path(tmp) / name).exists() and file.stat().st_size > MOST_FILE}
            full = not ended and fills_up(tmp, sum(size for _, size in download_sizes(tmp)))
            if ended or large or full or left and all(from_camera(Path(tmp) / name) for name in left):
                break
            with contextlib.suppress(subprocess.TimeoutExpired):
                proc.wait(timeout=0.2)
        came = [name for line in lines if line.startswith("0 ") and (name := os.path.basename(line[2:])) not in large]
        said = re.sub(r"(?m)^\d+ /.*\n", "", said)[-4000:] + ("\n" + FULL if full else "\n" + TOO_LARGE if large else "")
        if any(line.startswith(f"{CANT_WRITE} ") for line in lines) and not wrote_all(said, tmp):
            said += "\n" + NOT_WRITTEN
    gave = {urlsplit(links[name]).hostname for name in came}
    missed = {name: link for name, link in links.items() if urlsplit(link).hostname not in gave}
    if missed and not again and NO_ANSWER.search(said):
        more, said = fetch_pictures(missed, referer, tmp, before + len(links) - len(missed), total, True)
        came += more
    return came, said


def larger_pictures(pictures, referer, tmp):
    """The pictures of a page that Grabbit has guesses for, in the best version, as for one picture. A page can
    have hundreds from one server, so it is asked about three of them first, and about the rest only when a guess
    gave a larger one. Returns {number: file}, and how many links were asked for."""
    tmp, servers, guesses, found = Path(tmp), {}, {}, {}
    for i, links in enumerate(pictures):
        if guess := [x for x in perhaps_larger(links[-1]) if x not in links][:3]:
            guesses[i] = guess
            servers.setdefault(urlsplit(links[-1]).hostname, []).append(i)
    first = {i: guesses[i] for some in servers.values() for i in (some[0], some[len(some) // 2], some[-1])}
    files = lambda i, tried: [tmp / f"{i:04}-{n}" for n in range(len(tried[i]) + len(pictures[i][-2:]))]

    def fetch(tried, before, after):
        links = {path.name: link for i in tried for path, link in zip(files(i, tried), tried[i] + pictures[i][-2:])}
        came, _ = fetch_pictures(links, referer, tmp, before, before + len(links) + after + len(pictures) - len(guesses))
        for name in links.keys() - set(came):
            (tmp / name).unlink(missing_ok=True)
        with concurrent.futures.ThreadPoolExecutor(6) as pool:
            return len(links), dict(zip(tried, pool.map(lambda i: largest(files(i, tried)), tried)))

    def keep(tried, best):
        for i, path in best.items():
            if path:
                found[i] = path.rename(tmp / f"{i:04}")
            for other in files(i, tried):
                other.unlink(missing_ok=True)

    if not first:
        return found, 0
    asked, best = fetch(first, 0, 2 * (len(guesses) - len(first)))
    right = {}  # Which guess was right, by server.
    for host, some in servers.items():
        for i in (i for i in some if best.get(i)):
            tried = files(i, first)
            sizes = picture_sizes([best[i], tried[-1]]) if tried.index(best[i]) < len(first[i]) and tried[-1].exists() else {}
            if len(sizes) == 2 and math.prod(sizes[best[i]]) > math.prod(sizes[tried[-1]]) * 1.05:
                right[host] = tried.index(best[i])
    keep(first, best)
    more = {i: [guesses[i][right[host]]] for host in right for i in servers[host]
            if i not in first and right[host] < len(guesses[i])}
    if more:
        number, best = fetch(more, asked, 0)
        asked += number
        keep(more, best)
    return found, asked


def too_small(paths):
    """Of these pictures, the names of those that turned out to be icons or the invisible dots pages count visits with."""
    return {p.name for p, sides in picture_sizes(paths).items() if max(sides) < PICTURE_LEAST}


def page_folder(page, title, host, home):
    """The folder for a page's pictures, whether it's new, and those that have some of them from before. The same page
    again the same day gets the same one, and another page with the same name gets its own. It is made at once, since
    that page can be on its way too."""
    # Finder takes a folder that ends in .app for a broken program, and the site or the title can.
    name = re.sub(r"\.([^\W_]+)$", r"_\1", "_".join(filter(None, (day(), account_tag(host), account_tag(title)))))

    def its_own(folder):
        raw = subprocess.run(["/usr/bin/xattr", "-px", "com.apple.metadata:kMDItemWhereFroms", str(folder)],
                             capture_output=True, text=True).stdout
        try:
            return plistlib.loads(bytes.fromhex(raw)) == [page]
        except (ValueError, plistlib.InvalidFileException):
            return False

    # It can be from before the pictures got another folder. That can be on another drive, and then new ones don't go there.
    before = [folder for place in places() for folder in place.glob(f"{name}*") if folder.is_dir() and its_own(folder)]
    for folder in before:
        if folder.stat().st_dev == home.stat().st_dev:
            return folder, False, before
    for number in range(1, 1000):
        folder = home / (name if number == 1 else f"{name}_{number}")
        with contextlib.suppress(FileExistsError):
            folder.mkdir()
            subprocess.run(["/usr/bin/xattr", "-wx", "com.apple.metadata:kMDItemWhereFroms",
                            plistlib.dumps([page], fmt=plistlib.FMT_BINARY).hex(), str(folder)], capture_output=True)
            return folder, True, before
    raise OSError("too many folders")


def save_page(data, drive=None):
    """Every picture on a page, in a folder of its own. Only for the menu's Save All Pictures:
    main() gets here by the mode "page" alone, never by a link. drive: where they go, when that is another drive than
    the save folder is on. It's an error when there isn't room for them all there."""
    global furthest
    furthest = -1
    try:
        about = json.loads(data)
        page, title, entries = str(about["page"]), str(about.get("title") or ""), list(about["links"])
        host = HOST_PREFIX.sub("", (urlsplit(page).hostname or "").lower())
    except (ValueError, KeyError, TypeError):
        return result(False, "Grabbit couldn't read this page.", reason="invalid")
    about = {"page": page, "site": host or None}
    pictures = page_links(entries)
    # What the page says about each comes last in its entry.
    told = {(shown or link): extras for link, shown, extras in ((str(e).split("#", 2) + ["", ""])[:3] for e in entries) if extras}
    if not pictures:
        return result(False, "Found no pictures on this page.", reason="unsupported", **about)
    referer = page.split("#")[0] if re.fullmatch(r"https?://\S+", page) else None
    sweep()
    SUPPORT.mkdir(parents=True, exist_ok=True)
    home = drive or place_for("pictures")
    if not drive and home.stat().st_dev != ROOT.stat().st_dev:
        with contextlib.suppress(OSError):  # Full, or taken out on the way. Then they go in the save folder.
            return save_page(data, home)
        home = in_save_folder("pictures")
    with only_one("grabs.lock", f"page/{page}"), tempfile.TemporaryDirectory(dir=home, prefix=".grabbit-") as tmp, \
            contextlib.ExitStack() as after:
        arrived, halves, errors = {}, {}, []

        def keep(i, path, kind):
            half = stops_early(path)  # Used when nothing better comes.
            (halves if half else arrived)[i] = path.rename(path.with_name(f"{i:04}{'-half' * half}{EXTENSIONS[kind]}"))

        came, asked = larger_pictures(pictures, referer, tmp)
        for i, path in came.items():
            keep(i, path, mime_type(path))
        for turn in range(max(map(len, pictures))):
            # The next link to try, for those that haven't come yet.
            links = {f"{i:04}": found[turn] for i, found in enumerate(pictures) if i not in arrived and turn < len(found)}
            if not links:
                continue
            came, err = fetch_pictures(links, referer, tmp, asked, asked + len(links))
            asked += len(links)
            errors.append(err)
            for name in came:
                path = Path(tmp) / name
                kind = mime_type(path) if path.exists() and path.stat().st_size else ""
                if kind.startswith("image/") and kind in EXTENSIONS and EXTENSIONS[kind] not in WORK_FILES:
                    keep(int(name), path, kind)
                elif kind and not kind.startswith("text/"):
                    errors.append("Found another kind of file")
        halves = {i: path for i, path in halves.items() if i not in arrived and can_be_seen(path)}
        arrived.update(halves)
        missed = len(pictures) - len(arrived)
        if drive and missed and explain(errors, [])[0] == "full":
            raise OSError("no room there")
        small = too_small([p for p in arrived.values() if p.suffix != ".svg"])
        with defer_stop():
            dest, made, before = page_folder(page, title, host, home)
            if made:  # Goes away again if nothing gets into it.
                after.callback(lambda: os.path.lexists(dest) and not any(dest.iterdir()) and dest.rmdir())
        existing = sorted((p for folder in before for p in folder.glob(SHOWN) if p.is_file() and p.suffix.lower() in GENERIC_IMAGE), key=lambda p: p.name)
        config = load_config()
        existing, converted, still = convert_waiting(existing, config)
        have, new, picked = {fingerprint(p): p for p in existing}, [], []
        if existing:
            have.update((print_, Path(p)) for p, print_ in re.findall(r"^(.+): ([0-9a-f]{64})$", subprocess.run(
                ["/usr/bin/xattr", "-vp", ORIGINAL, *map(str, existing)], capture_output=True, encoding="utf-8", errors="surrogateescape").stdout, re.M))
        for i, path in sorted(arrived.items()):
            if path.name in small:
                continue
            picked.append(print_ := fingerprint(path))
            if print_ not in have:
                have[print_] = path
                new.append((pictures[i], path, print_))
        if not new and not existing:
            if arrived:
                return result(False, "Found only icons on this page.", reason="unsupported", **about)
            reason, message = explain(errors, [])
            if reason in ("failed", "login", "private", "missing"):  # The login isn't used here. One at a time, the browser gets to try.
                message = "Could not download the pictures. Try one at a time."
            return result(False, message, reason=reason, **about)
        numbers = [int(m[0]) for p in existing if (m := re.match(r"\d+", p.name))]
        made, left = as_wanted([p for _, p, _ in new], tmp, config)
        new = [(links, made.get(p, p), print_) for links, p, print_ in new]
        known = {p: {**described_by(said_in(next((told[x] for x in links if x in told), ""))), "page": page_to_name(page)} for links, p, _ in new}
        if config.get("details") is not False:
            write_in(known)
        saved = []
        with defer_stop(committing=True):
            for number, (links, path, print_) in enumerate(new, max(numbers, default=0) + 1):
                # In the order of the page, and with the name the site gave it.
                own = unquote(urlsplit(links[-1]).path).rsplit("/", 1)[-1]
                own = account_tag(re.sub(r"^\d+px-|(?:\.(?:jpe?g|png|webp|gif|avif|svg))+$", "", own, flags=re.I))
                target = dest / ("_".join(filter(None, (f"{number:03}", own))) + path.suffix)
                if fingerprint(path) != print_:
                    note(path, "-w", print_, name=ORIGINAL)
                if left.get(path):
                    wait_for_room(path, known[path], config)
                publish(path, target, page)
                saved.append(target)
                have[print_] = target
    # For the one that copies the last grabs: those that were picked now, and not all that was saved from the page before.
    picked = {"picked": list(dict.fromkeys(str(have[x]) for x in picked))}
    where = lambda files: " and ".join(f"{folder_name([folder])}/{folder.name}" for folder in dict.fromkeys(p.parent for p in files))
    lost = f" {missed} didn't come through." if missed else ""
    if halves:
        lost += f" {len(halves)} stop{'s' if len(halves) == 1 else ''} in the middle."
    crowded = still or any(left.values())
    if missed and (why := explain(errors, []))[0] in ("full", "ratelimit"):
        lost += " " + why[1]
    elif crowded:
        lost += " There wasn't room on the disk to convert everything. Free up some space, and save the page again."
    reason = "partial" if missed or halves else "original" if crowded else None
    if not saved and not converted:
        return {**result(True, f"Already in {where(existing)}.{lost}", existing, reason=reason or "already", **about), **picked}
    several = lambda files, more="": f"{len(files)}{more} picture{'' if len(files) == 1 else 's'}"
    text = (f"Saved {several(saved, ' more' if existing else '')} from {host} to {where(saved)}" if saved
            else f"Converted {several(converted)} in {where(converted)}, now that there's room")
    return {**result(True, text + ("." + lost if lost else ""), existing + saved, reason=reason, **about), **picked}


def cut_out(file, part):
    """Leaves only this part of a picture of a page. part: left, top, width and height, in widths of the picture. False
    when that can't be done: what else the page shows is never saved."""
    wide, high = picture_sizes([file]).get(file, (0, 0))
    with contextlib.suppress(ValueError, OSError, subprocess.SubprocessError):
        left, top, width, height = (round(float(n) * wide) for n in part)
        right, bottom, left, top = min(left + width, wide), min(top + height, high), max(left, 0), max(top, 0)
        if right - left < 24 or bottom - top < 24 or not tool("ffmpeg"):
            return False
        out = file.with_name("cut.png")
        subprocess.run([tool("ffmpeg"), "-v", "error", "-nostdin", "-i", str(file), "-vf", f"crop={right - left}:{bottom - top}:{left}:{top}:exact=1",
                        "-frames:v", "1", "-update", "1", str(out)], capture_output=True, timeout=30, check=True)
        if picture_sizes([out]).get(out) == [right - left, bottom - top]:
            out.replace(file)
            return True
    return False


def save_handed(link):
    """What the browser hands over itself, as a data: link: a drawing that is part of the page, a picture only that
    page has, or a file the site gives to the browser and not to Grabbit. For that, #grabbit-link= says which."""
    head, _, body = link.partition(",")
    body, _, after = body.partition("#")
    try:
        data = base64.b64decode(unquote(body), validate=False) if ";base64" in head.lower() else unquote_to_bytes(body)
        asked = unquote(after.partition(HANDED)[2])
        post = generic(asked) if asked else None
    except ValueError:
        data, post = b"", None
    page = split_page(link[len(head):])[1]
    if moment := MOMENT.search(after):
        return save_moment(data, page, float(moment[1]), moment[2])
    post = post or {
        "site": {"name": HOST_PREFIX.sub("", (urlsplit(page).hostname or "").lower()) if page else "the page", "key": "Web",
                 "download": {"sound": True}},
        "key": "Web_" + hashlib.sha256(data).hexdigest()[:16], "source": page, "media": page, "video_url": page}
    with tempfile.TemporaryDirectory(prefix="grabbit-") as folder:
        file = Path(folder, "file")
        file.write_bytes(data)
        if mime_type(file) not in EXTENSIONS:
            reason, message = explain(["Found another kind of file" if data else "Unsupported URL"], [])
            return result(False, message, reason=reason)
        if (part := CUT.search(after)) and not cut_out(file, part.groups()):
            return result(False, "Could not cut out what the page shows there.", reason="failed")
        if part:  # The rest of the page can have changed since the last time.
            post["key"] = "Web_" + hashlib.sha256(file.read_bytes()).hexdigest()[:16]
        out = download_alone({**post, "methods": ["handed"], "handed": str(file)})
    # A map, a 3D view or a canvas that nobody can read: cut out of a picture of the page. See asShown() in capture.js.
    if AS_SHOWN in after and out["ok"] and not out["message"].startswith("Already in"):
        out["message"] = out["message"].rstrip(".") + ". It's the picture as the page shows it."
    return out


def clock(seconds, units=False):
    """How far into a video something is: 1:23, or 1m23s45 for a file name."""
    small = int(seconds * 100 + 0.5)
    whole = small // 100 if units else int(seconds)
    hours, minutes, rest = whole // 3600, whole // 60 % 60, whole % 60
    if units:
        return (f"{hours}h{minutes:02}m" if hours else f"{minutes}m") + f"{rest:02}s{small % 100:02}"
    return f"{hours}:{minutes:02}:{rest:02}" if hours else f"{minutes}:{rest:02}"


def save_moment(data, page, at, about=""):
    """The picture a video showed, named after the video and how far into it that was. about: what capture.js knows
    about it. With &grabbit-auto the player picks the quality, so a small picture can be had larger. With
    &grabbit-late= the page was too busy to answer at once, and the video went on meanwhile."""
    post = page and parse(page)
    site = post["site"] if post else {}
    source = post["source"] + (site.get("at", "").replace("$1", str(int(at))) if "&grabbit-live" not in about else "") if post else page
    name = site.get("name") or HOST_PREFIX.sub("", (urlsplit(page or "").hostname or "the page").lower())
    key = post["key"] if post else "Web_" + hashlib.sha256((page or "").encode()).hexdigest()[:16]
    with tempfile.TemporaryDirectory(prefix="grabbit-") as folder:
        file = Path(folder, "file")
        file.write_bytes(data)
        width, height = picture_sizes([file]).get(file, (0, 0))
        if not width or mime_type(file) not in EXTENSIONS:
            return result(False, "Could not read the picture from this video.", reason="failed")
        out = download_alone({"site": {"name": name, "key": "Web"}, "key": f"{key}_{clock(at, True)}", "source": source, "media": source,
                              "video_url": source, "methods": ["handed"], "handed": str(file), "moment": fingerprint(file)})
    if out["ok"] and not out["message"].startswith("Already in"):
        out["message"] = f"Saved the picture at {clock(at)} from {name} to {folder_name(out['files'])}. {width} × {height}."
        if "&grabbit-auto" in about and min(width, height) < 720:
            out["message"] += " Pick a higher quality in the player for a sharper one."
        if late := re.search(r"&grabbit-late=([\d.]+)", about):
            seconds = round(float(late[1]))
            out["message"] += (f" The page was busy, so it's from {seconds} second{'s' if seconds > 1 else ''} after you pressed."
                               " Pause the video first for the exact picture.")
    return out


def shown_since(video, at):
    """When the picture a browser shows at this time began: the last one before it, however long ago that is. Not
    every video has as many pictures each second, and the sound can go on after the last one."""
    said = subprocess.run([tool("ffmpeg"), "-v", "error", "-nostdin", "-i", str(video), "-map", "0:V:0", "-c", "copy", "-f", "framecrc", "-"],
                          capture_output=True, text=True, timeout=60).stdout
    unit = re.search(r"^#tb 0: (\d+)/(\d+)", said, re.M)
    begins = [int(n) * int(unit[1]) / int(unit[2]) for n in re.findall(r"^0, *-?\d+, *(\d+),", said, re.M)] if unit else []
    return max((x for x in begins if x < at + 0.000001), default=0)


def as_a_browser(told):
    """The filters that make ffmpeg show a video like Chrome does. told: what probe() says about it. A video that
    doesn't say how its colours are written has them as in HD, but not a small one, which has them as in old television
    (and so has ffmpeg, without being told). What is small depends on what Chrome plays it with. The shades go in the
    picture as they are, as those of any picture on the web: marked as those of a film, they get darker in Photoshop
    and Preview. HDR keeps its mark. And points that aren't square are made so."""
    line = re.search(r": Video: [^\n]*", told or "")
    line = line[0] if line else ""
    marked = re.search(r"\((?:tv, |pc, )?(?:bt|smpte|fcc|gbr|ycgco|ictcp)", line)
    size = re.search(r"\b(\d{2,5})x(\d{2,5})\b", line)
    width, height = map(int, size.groups()) if size else (1280, 720)
    if re.search(r"Video: h264\b.*\byuvj?420p\b", line):  # The Mac's own chip, down to this size.
        small = width <= 640 and height <= 480 and "unknown/bt709/" not in line
    else:
        small = height < 720 and not re.search(r"Video: (?:vp9|av1)\b", line)
    unheard = VP8_IN_HD.search(line)
    return ",".join(["setparams=colorspace=bt709"] * (not marked and not small or bool(unheard))
                    + ["setparams=color_trc=iec61966-2-1"] * (not re.search(r"smpte2084|arib-std-b67", line))
                    + ["scale=iw*max(1\\,sar):ih/min(1\\,sar)", "setsar=1"])


def moment_from_file(url, at, about=""):
    """A picture from a video on another site, which the browser shows, but lets no page read. Fetches the video, and
    takes the picture from that."""
    page = split_page(url)[1]
    try:
        post = generic(url)
    except ValueError:
        post = None
    if not post or is_local(urlsplit(post["media"]).hostname):
        return result(False, "Could not read the picture from this video.", reason="failed")
    errors = []
    with tempfile.TemporaryDirectory(prefix="grabbit-") as folder:
        video, picture = Path(folder, "video"), Path(folder, "picture.png")
        for link in post["larger"][:2] + [post["media"]]:
            try:
                code, _, err = run_download(file_command(link, post["referer"], video), folder, time.monotonic() + IDLE_SECONDS)
            except subprocess.TimeoutExpired:
                return result(False, SILENT, reason="timeout", page=page)
            errors.append(err)
            if code or not mime_type(video).startswith("video/"):
                continue
            told = probe(video)
            looks = as_a_browser(told)
            # The browser counts from what the file calls 0, and ffmpeg from where it begins.
            late = re.search(r", start: (\d+\.\d+)", told or "")
            into = max(0, at - float(late[1])) if late else at
            begins = shown_since(video, into)
            # From just before the picture the browser shows. When that one is damaged, as the last one in a file can be, a
            # little earlier. And in a file that doesn't say when each is shown, the first one.
            for start in dict.fromkeys((max(0, begins - 0.0005), max(0, begins - 0.5), 0)):
                subprocess.run([tool("ffmpeg"), "-v", "error", "-nostdin", "-ss", f"{start:.6f}", "-i", str(video), "-map", "0:V:0",
                                "-vf", looks, "-sws_flags", "accurate_rnd+full_chroma_int+bicubic", "-frames:v", "1", "-f", "image2", "-c:v", "png", "-y", str(picture)], capture_output=True, timeout=60)
                if picture.exists() and picture.stat().st_size:
                    return save_moment(picture.read_bytes(), page, at, about)
    reason, message = explain(errors, [])
    # Nor can a browser copy the picture a video shows.
    message = {"refused": TURNED_AWAY, "failed": "Could not download this video. Try again, or take a screenshot of it."}.get(reason, message)
    return result(False, message, reason=reason, page=page)


def save_image(data):
    key = hashlib.sha256(data).hexdigest()[:20]
    existing = [p for place in places() for p in place.glob(SHOWN + "_Image_" + key + ".png")]
    if existing:
        return result(True, f"Already in {folder_name(existing)}", existing)
    with tempfile.TemporaryDirectory(dir=ROOT, prefix=".grabbit-") as tmp:
        copied = Path(tmp, "copied.png")
        copied.write_bytes(data)
        with on_their_drives([copied]) as there:
            path, folder = there[copied]
            dest = folder / f"{day()}_Image_{key}.png"
            try:
                publish(path, dest)
            except OSError:
                if path == copied:
                    raise
                dest = close_by(copied) / dest.name  # A full drive can take the picture, and not its name.
                publish(copied, dest)
    return result(True, f"Saved image to {folder_name([dest])}", [dest])


# ---------------------------------------------------------------- doctor and update

def version_of(cmd, flag="--version"):
    try:
        if not cmd:
            return None
        out = subprocess.run(cmd + [flag], capture_output=True, text=True, timeout=20)
        return out.stdout.strip().splitlines()[0] if out.returncode == 0 and out.stdout.strip() else None
    except (OSError, subprocess.SubprocessError):
        return None


def downloader_versions():
    return [version_of(ytdlp_command()), version_of(gallery_command())]


def doctor():
    checks = []

    def add(name, version):
        checks.append({"name": name, "ok": bool(version), "detail": version or "Unavailable",
                       "fix": "" if version else REINSTALL})

    add("Python", sys.version.split()[0])
    add("yt-dlp", version_of(ytdlp_command()))
    add("gallery-dl", version_of(gallery_command()))
    ffmpeg = tool("ffmpeg")
    add("ffmpeg", (version_of([ffmpeg], "-version") or "").split(" Copyright")[0] if ffmpeg else None)
    if BUNDLED:
        add("QuickJS-ng", version_of([tool("qjs")]) if youtube_ready() else None)
    return {"checks": checks}


@contextmanager
def tool_lock(mode, deadline=None):
    """Downloads can share the tools, but an update must not replace them mid-import.
    Raises BlockingIOError if the lock isn't free by the deadline."""
    SUPPORT.mkdir(parents=True, exist_ok=True)
    with (SUPPORT / "vendor.lock").open("a") as lock:
        while deadline is not None:
            try:
                fcntl.flock(lock, mode | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(1)
        else:
            fcntl.flock(lock, mode)
        yield


def solver_requirement(folder):
    """The yt-dlp-ejs that the yt-dlp in this folder was made for, as pip writes it."""
    for metadata in folder.glob("yt_dlp-*.dist-info/METADATA"):
        m = re.search(r"^Requires-Dist: yt-dlp-ejs *(==[\w.]+)", metadata.read_text(errors="replace"), re.M)
        if m:
            return "yt-dlp-ejs" + m[1]
    return "yt-dlp-ejs"


def update():
    """Updates the yt-dlp and gallery-dl that Grabbit carries, into Application Support.
    Installs into a new folder first, so a failed update leaves the working copy alone."""
    if not BUNDLED and not (SUPPORT / "vendor").is_dir():
        return result(False, "This build uses separate downloads. Get the full Grabbit app to update them.")
    if not (ytdlp_command() and gallery_command()) or (BUNDLED and not (tool("ffmpeg") and youtube_ready())):
        return result(False, REINSTALL, reason="tool")
    deadline = time.monotonic() + UPDATE_SECONDS
    before = downloader_versions()
    SUPPORT.mkdir(parents=True, exist_ok=True)
    fresh = SUPPORT / "vendor.new"
    shutil.rmtree(fresh, ignore_errors=True)

    def pip(*packages):
        # pip compiles the copies it installs, so they start as fast as the ones inside the app.
        # -B: pip itself must not write bytecode into the app.
        # Its cache is in ~/Library/Caches, grows with every new version, and would stay when Grabbit goes.
        run = None
        # Those who use pip themselves can have told it to install in other ways, which stops this. But where it gets the
        # packages from can be in the same settings, so those come first.
        for env in (None, {**{k: v for k, v in os.environ.items() if not k.startswith("PIP_")}, "PIP_CONFIG_FILE": os.devnull}):
            if run is None or run.returncode:
                run = subprocess.run([sys.executable, "-IB", "-m", "pip", "install", "--upgrade", "--quiet",
                                      "--disable-pip-version-check", "--no-cache-dir", "--target", str(fresh), *packages], env=env,
                                     capture_output=True, text=True, timeout=max(1, deadline - time.monotonic()))
        return run

    try:
        run = pip("yt-dlp", "mutagen", "certifi", "gallery-dl")
        if run.returncode == 0:
            run = pip(solver_requirement(fresh))
        errors = run.stderr if run.returncode else ""
        failed = run.returncode != 0
    except subprocess.TimeoutExpired:
        errors, failed = "timed out", True
    # A new version that doesn't start would stop every download until the next one, also in a reinstalled Grabbit.
    if failed or not all(version_of(package_in(fresh, package)) for package in ("yt_dlp", "gallery_dl")):
        shutil.rmtree(fresh, ignore_errors=True)
        reason, message = explain([errors], [])
        return result(False, "Update failed. " + (message if reason == "network" else "Try again later."),
                      reason="update")
    # What the app has as new is never taken from here (see vendor_with), and all of it is 40 MB.
    own = HERE / "vendor"
    unused = [x for x in ("yt_dlp", "gallery_dl") if (own / x).is_dir() and package_version(own, x) >= package_version(fresh, x)]
    for x in list(fresh.iterdir()) if len(unused) == 2 else [fresh / x for x in unused]:
        shutil.rmtree(x) if x.is_dir() else x.unlink()
    old = SUPPORT / "vendor.old"
    shutil.rmtree(old, ignore_errors=True)
    try:
        with tool_lock(fcntl.LOCK_EX, deadline), defer_stop():
            if (SUPPORT / "vendor").exists():
                (SUPPORT / "vendor").rename(old)
            fresh.rename(SUPPORT / "vendor")
    except BlockingIOError:
        # A long download is using the tools. Without the stamp, the app tries again within a day.
        shutil.rmtree(fresh, ignore_errors=True)
        (SUPPORT / "last-update").unlink(missing_ok=True)
        return result(True, "Still downloading. The tools will update later.")
    shutil.rmtree(old, ignore_errors=True)
    (SUPPORT / "last-update").write_text(str(int(time.time())))
    after = downloader_versions()
    return result(True, "Downloads updated." if after != before else "Downloads are up to date.")


# ---------------------------------------------------------------- entry point

def main(mode, data=b""):
    global ONLY_SOUND
    ONLY_SOUND = mode == "sound"
    if mode == "doctor":
        return doctor()
    if mode == "update":
        return update()
    if not reachable(ROOT):
        return result(False, NO_FOLDER, reason="folder")
    ROOT.mkdir(parents=True, exist_ok=True)
    if mode == "png":
        return save_image(data)
    if mode == "page":
        return save_page(data)
    if data.startswith(b"data:"):
        return save_handed(data.decode(errors="replace").strip())
    urls = re.findall(r'https?://[^\s<>"]+', data.decode(errors="replace"))
    if len(urls) != 1:
        return result(False, "Copy one link at a time.", reason="invalid")
    # Grabbit only downloads over https. Nearly every site with an old http address has that too.
    return save_link(re.sub(r"^http:", "https:", trim(urls[0])))


def trim(url):
    """Drops the full stop, comma, closing bracket or quotation mark of the sentence a link was copied from, but
    keeps one that belongs to the link, like in https://en.wikipedia.org/wiki/Mercury_(planet). A link
    from capture.js ends with the page, whose last character may be a full stop: …/wiki/Apple_Inc."""
    if FROM_PAGE in url:
        return url
    while url and url[-1] in ".,)»”“’…":
        opens = {")": "(", "»": "«", "”": "“"}.get(url[-1])
        if opens and url.count(opens) >= url.count(url[-1]):
            break
        url = url[:-1]
    return url


class Stopped(BaseException):
    """The app stopped this run (SIGTERM): Cancel, or it took too long. Not an Exception, so nothing
    that carries on after an error (reading cookies, yt-dlp's own code) carries on after this."""


def stop(signum=None, frame=None):
    # Python would otherwise die on the spot, leaving yt-dlp and ffmpeg running in their own
    # process groups and the temporary folder in the save folder. Raising runs the clean-up.
    # Cancel can come again meanwhile, also when Grabbit quits. That must not stop the clean-up.
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    raise Stopped()


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, stop)
    mode = sys.argv[1]
    try:
        # The app snapshots Save To when a grab joins the queue. Older callers use config.json.
        if mode in ("url", "sound", "png", "page") and len(sys.argv) == 3:
            ROOT = Path(sys.argv[2])
        with tool_lock(fcntl.LOCK_SH) if mode in ("url", "sound", "doctor") else nullcontext():
            out = main(mode, sys.stdin.buffer.read() if mode in ("url", "sound", "png", "page") else b"")
    except Stopped:
        out = result(False, "This took too long, so Grabbit stopped it.", reason="stopped")
    except OSError as e:
        out = result(False, NO_ROOM, reason="full") if e.errno in (errno.ENOSPC, errno.EDQUOT) else \
            result(False, NO_FOLDER, reason="folder")
    except Exception:
        # Without an answer, the app says that Grabbit is damaged and must be downloaded again.
        traceback.print_exc()
        out = result(False, "Update failed. Try again later.", reason="update") if mode == "update" else \
            result(False, BROKEN, reason="failed")
    print(json.dumps(out))
