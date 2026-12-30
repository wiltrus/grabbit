"""The cases for scripts/check-start.sh. Each has a copy of the real Grabbit and a home folder of its own, and is watched for ten
seconds. Someone whose new Grabbit doesn't start has no way back, so what an old one left behind, or a disk spoiled, must never
stop it."""
import fcntl, json, os, plistlib, shutil, signal, subprocess, sys, tempfile, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

W, APP, WANTED = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3:]
SECONDS, AT_ONCE = 10, 6
QUIET, SIGNER = W / "quiet.dylib", W / "ours"
SUPPORT, HOST = "Library/Application Support/Grabbit", "NativeMessagingHosts/no.wiltrus.grabbit.json"
CONTENTS = "Contents/Resources/"
# macOS looks into every copy that runs, and its permission service stops at 256 open files. Then it starts again, and every
# program that needs a permission can end up waiting for an answer. So there are only a few at a time, and only one of
# check-start.sh and check-update.sh, also from another checkout.
TURN = open(Path(tempfile.gettempdir()) / "grabbit-check.lock", "w")
fcntl.flock(TURN, fcntl.LOCK_EX)


def run(*command, **more):
    return subprocess.run([str(c) for c in command], capture_output=True, text=True, **more)


OWN = {**os.environ, "HOME": str(SIGNER)}
MARK = run("/usr/bin/openssl", "x509", "-in", SIGNER / "certificate.pem", "-noout", "-fingerprint", "-sha1").stdout.split("=")[1].strip().replace(":", "")
run("/usr/bin/security", "unlock-keychain", "-p", (SIGNER / "password").read_text().strip(), SIGNER / "grabbit.keychain", env=OWN)

CASES = []


def case(name, make=lambda c: None, **more):
    CASES.append(Case(name, make, **more))


class Case:
    def __init__(self, name, make, welcome=False, asks=None, folder=None, home="home", defaults=None, env=None, keys="1234", kept=(), before="", deny="", says=(), warms=False):
        self.name, self.make, self.welcome, self.asks, self.keys, self.kept = name, make, welcome, asks, keys, kept
        self.place = W / "cases" / (folder or name.replace(" ", "-").replace(".", "-"))
        self.home = Path(home) if home.startswith("/") else self.place / home
        self.support = self.home / SUPPORT
        self.app = self.place / "Grabbit.app"
        self.log = self.place / "log.txt"
        self.id = "no.wiltrus.grabbit.start." + "".join(c if c.isalnum() else "-" for c in name)
        self.defaults, self.env, self.before, self.deny = defaults or {}, env or {}, before, deny
        self.says, self.warms = says, warms
        self.wrong = []

    def put(self, file, content=b"", mode=None):
        """In Grabbit's own folder in the home."""
        file = self.support / file
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(content if isinstance(content, bytes) else content.encode() if isinstance(content, str) else json.dumps(content).encode())
        if mode is not None:
            file.chmod(mode)

    def sign(self):
        signed = run("/usr/bin/codesign", "--force", "--timestamp=none", "--sign", MARK, self.app, env=OWN)
        assert signed.returncode == 0, signed.stderr

    def prepare(self):
        self.place.mkdir(parents=True)
        run("/bin/cp", "-cR", APP, self.app)
        info = self.app / "Contents/Info.plist"
        # As from the disk image, also when it was built without the tools.
        info.write_bytes(plistlib.dumps({**plistlib.loads(info.read_bytes()), "CFBundleIdentifier": self.id, "GrabbitBundledTools": True}))
        self.sign()
        self.forget()  # From a check that was stopped.
        if self.defaults:
            run("/usr/bin/defaults", "import", self.id, "-", input=plistlib.dumps(self.defaults).decode())
        self.home.mkdir(parents=True, exist_ok=True)
        self.make(self)

    def command(self, *more):
        # Never the internet, and never the home folder of whoever runs this.
        rules = f'(version 1)(allow default)(deny network-outbound (remote ip))(deny file-write* (subpath "{Path.home()}")){self.deny}'
        env = {"PATH": "/usr/bin:/bin", "TMPDIR": os.environ["TMPDIR"], "CFFIXED_USER_HOME": self.home, "HOME": self.home, **self.env,
               "DYLD_INSERT_LIBRARIES": QUIET, "GRABBIT_START_LOG": self.log, "GRABBIT_START_SECONDS": SECONDS - 1, "GRABBIT_START_LOOK": 1}
        # As many open files as macOS gives an app.
        return ["/bin/sh", "-c", f'ulimit -n 256; {self.before or "cd /"}; exec "$@"', "start", "/usr/bin/sandbox-exec", "-p", rules, "/usr/bin/env", "-i",
                *(f"{k}={v}" for k, v in env.items()), str(self.app / "Contents/MacOS/Grabbit"), *more]

    def check(self):
        # It would show on the screen if it didn't have the quiet part in it. This leaves before there is anything to see.
        try:
            subprocess.run(self.command("--swap", "/none/a", "/none/b"), capture_output=True, timeout=30)
        except subprocess.TimeoutExpired:
            return self.wrong.append("never got to begin")
        if not self.log.exists():
            return self.wrong.append("could not be kept quiet, so it wasn't started")
        kept = [(name, (self.support / name).read_bytes()) for name in self.kept]
        with open(self.place / "out.txt", "wb") as out:
            process = subprocess.Popen(self.command(), stdout=out, stderr=out, stdin=subprocess.DEVNULL)
            end = time.time() + SECONDS + 20
            # A busy Mac can be late. What counts is that it lives for that long, and still answers.
            while time.time() < end and process.poll() is None and "alive" not in self.said:
                time.sleep(0.2)
            time.sleep(0.3)
            code = process.poll()
            if code is None:
                process.send_signal(signal.SIGKILL)
                process.wait()
        said = self.said
        self.wrong += [line for line in said if line.startswith(("CRASH", "HANGS"))]
        if self.asks:
            if code != 0 or f"question: {self.asks}" not in said:
                self.wrong.append(f"should ask «{self.asks}» and quit, but ended with {code}")
            return
        if code is not None:
            self.wrong.append(f"ended with {code}")
        elif "alive" not in said:
            self.wrong.append("hangs")
        for line in ["icon", "looked", *(f"key {n}" for n in self.keys)]:
            if line not in said:
                self.wrong.append(f"no «{line}»")
        for line in self.says:
            if not any(one.startswith(line) for one in said):
                self.wrong.append(f"doesn't say «{line}»")
        if ("window: Welcome to Grabbit" in said) != self.welcome:
            self.wrong.append("no welcome" if self.welcome else "the welcome again")
        # Back to what someone used before. It can be another program by now, when someone uses the Mac.
        if not any(line.startswith("in front: ") for line in said) or "in front: com.apple.loginwindow" in said:
            self.wrong.append("the wrong program, or none, is in front when the last window is closed")
        after = said[said.index("a message is gone"):] if "a message is gone" in said else None
        if after is None or not any(line.startswith("in front: ") for line in after):
            self.wrong.append("no message" if after is None else "no other program is in front after a message")
        # Python has got as far as save.py. The first time, macOS looks through it first.
        if self.warms and (self.app / CONTENTS / "python").exists():
            while time.time() < end and not (self.support / "vendor.lock").exists():
                time.sleep(0.2)
            if not (self.support / "vendor.lock").exists():
                self.wrong.append("the download tools haven't run, so the first grab waits for macOS to look through them")
        # What can't be read is somebody's settings all the same.
        for name, content in kept:
            if not any(f.is_file() and f.read_bytes() == content for f in self.support.glob(name + "*")):
                self.wrong.append(f"{name} is lost")

    @property
    def said(self):
        try:
            return self.log.read_text(errors="replace").splitlines()
        except FileNotFoundError:
            return []

    def forget(self):
        run("/usr/bin/defaults", "delete", self.id)
        (Path.home() / f"Library/Preferences/{self.id}.plist").unlink(missing_ok=True)


# MARK: What earlier versions left

SHORTCUT = {"keyCode": 1, "modifiers": 6144, "label": "S"}
OLD = {"cookiesFrom": "", "folder": "/tmp/grabs", "naming": "date", "notifications": True, "quality": "compatible",
       "recentFolders": ["/tmp/grabs", "/Volumes/Gone/grabs"], "setupDone": True, "shortcut": SHORTCUT}
SINCE = {"0.5.0": {}, "0.6.1": {}, "0.7.0": {}, "0.8.0": {"counted": True}, "0.9.0": {"counted": True, "commonPictures": True, "details": True},
         "0.10.0": {"counted": True, "commonPictures": True, "details": True, "wholePosts": True, "momentShortcut": True, "soundShortcut": True}}
GRAB = {"account": "natgeo", "date": "2026-12-24T18:30:00Z", "files": ["/tmp/grabs/2026-12-24_Instagram_C0ffee_01.jpg"],
        "id": "0B0E7C5E-6B0E-4C0B-9A9E-1C9B1A8B4A11", "page": "https://www.instagram.com/p/C0ffee/", "site": "Instagram"}
SITE = {"name": "Mine", "hosts": ["example.com"]}
NOW = {**OLD, **SINCE["0.10.0"]}


def settled(c):
    """Someone who has used it for a while."""
    c.put("config.json", NOW)
    c.put("history.json", [GRAB])


def left(version):
    def make(c):
        c.put("config.json", {**OLD, **SINCE[version]})
        c.put("history.json", [GRAB, {**GRAB, "id": "2", "account": None, "page": None}])
        c.put("last-update")
        c.put("sites/mine.json", SITE)
        for name in ("Browser Extension/manifest.json", "Browser Extension (Firefox)/manifest.json"):
            c.put(name, {"version": version})
        c.put("Grabbit for Firefox.xpi", b"PK")
        if version >= "0.7":
            c.put("bridge.key", b"k" * 32, 0o600)
            c.put("misses.log", "2026-12-24 18:30:00 | 0.9.0 | shortcut | nothing\n", 0o600)
    return make


for version in SINCE:
    case(f"from {version}", left(version), defaults={"lastRunVersion": version, "notifiedVersion": version, "pulls": 2, "offeredSetup.com.google.Chrome": True})
case("first time", welcome=True, warms=True, env={"GRABBIT_START_NO_SETTINGS": 1})
case("welcome not finished", lambda c: c.put("config.json", {**NOW, "setupDone": False}), welcome=True)
case("from a later version", lambda c: (settled(c), c.put("config.json", {**NOW, "new": {"a": [1, None]}, "naming": "by-colour", "quality": "8k"})),
     defaults={"lastRunVersion": "99.0", "updateAttempts": {"version": "99.0", "count": 3}, "updateFolder": "/none/.grabbit-1"})
case("updated while away", settled, defaults={"lastRunVersion": "0.7.0", "updatedQuietly": True, "updateFolder": "/none/.grabbit-1"})
case("strange defaults", settled, defaults={"lastRunVersion": ["a"], "updateAttempts": "x", "updateFolder": {"a": 1}, "updatedQuietly": "maybe", "pulls": "many",
                                            "countAgain": "yesterday", "helpersSignSince": 7, "toldToReload": [1], "NSMenuEnableActionImages": "x"})

# MARK: Settings

for name, text, welcome in [
    ("empty", "", True), ("half", json.dumps(NOW)[:80], True), ("no text at all", bytes(range(256)) * 20, True), ("a list", "[1, 2]", True), ("null", "null", True),
    ("zeros", b"\0" * 900, True), ("other types", {k: [{"a": 1}] for k in NOW}, True), ("all null", {k: None for k in NOW}, True),
    ("deep", "[" * 100000, True), ("huge", {**NOW, "more": "x" * 20_000_000}, False), ("another alphabet", b"\xff\xfe" + json.dumps(NOW).encode("utf-16-le"), False),
    ("odd folder", {**NOW, "folder": "a\0b\n~", "recentFolders": ["", "\0", "~nobody/x", 7]}, True),
    ("folder nowhere", {**NOW, "folder": "/Volumes/Gone/grabs"}, False), ("folder is a file", {**NOW, "folder": "/etc/hosts"}, False),
    ("many folders", {**NOW, "recentFolders": [f"/tmp/{n}" for n in range(20000)]}, False),
]:
    case(f"settings {name}", lambda c, text=text: (settled(c), c.put("config.json", text)), welcome=welcome if name != "odd folder" else False, kept=["config.json"])
for name, shortcut, keys in [("nothing", {"keyCode": 0, "modifiers": 0, "label": ""}, "1234"), ("too large", {"keyCode": 2**40, "modifiers": -1, "label": "S"}, "1234"),
                             ("every bit", {"keyCode": 2**32 - 1, "modifiers": 2**32 - 1, "label": "😀" * 300}, "14"), ("fractions", {"keyCode": 1.5, "modifiers": 6144.5, "label": "S"}, "1234")]:
    case(f"shortcut {name}", lambda c, shortcut=shortcut: c.put("config.json", {**NOW, "shortcut": shortcut}), keys=keys)
case("settings nobody may read", lambda c: (settled(c), (c.support / "config.json").chmod(0)), welcome=True)
case("settings is a folder", lambda c: (c.support / "config.json").mkdir(parents=True), welcome=True)
case("settings point nowhere", lambda c: (c.support.mkdir(parents=True), (c.support / "config.json").symlink_to("/none/config.json")), welcome=True)

# MARK: History

for name, content in [
    ("empty", ""), ("half", json.dumps([GRAB] * 3)[:200]), ("no text at all", bytes(range(256)) * 20), ("not a list", {"a": 1}),
    ("other types", [1, None, "x", {**GRAB, "files": "x"}, {**GRAB, "date": 5}, {**GRAB, "date": "yesterday"}, GRAB]),
]:
    case(f"history {name}", lambda c, content=content: (settled(c), c.put("history.json", content)), kept=["history.json"])
case("history odd", lambda c: (settled(c), c.put("history.json", [
    {**GRAB, "id": "1", "files": []}, {**GRAB, "id": "1", "files": ["", "\0", "a" * 5000, "/"]}, {**GRAB, "id": "", "page": "http://[", "site": "", "account": "", "by": ""},
    {**GRAB, "id": "3", "date": "0001-01-01T00:00:00Z"}, {**GRAB, "id": "4", "date": "9999-12-31T23:59:59Z"}, {**GRAB, "id": "5", "account": "x" * 100000}])))
case("history long", lambda c: (settled(c), c.put("history.json", [{**GRAB, "id": str(n), "files": [f"/tmp/grabs/{n}_{m}.jpg" for m in range(20)]} for n in range(5000)])))
case("history nobody may read", lambda c: (settled(c), (c.support / "history.json").chmod(0)))
case("history is a folder", lambda c: (c.put("config.json", NOW), (c.support / "history.json").mkdir()))

# MARK: The folders


def blocked(*names):
    """Files where there should be folders, and folders where there should be files."""
    def make(c):
        settled(c)
        for name in names:
            path = c.home / "Library/Application Support" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.mkdir() if name.endswith((".key", ".log", ".xpi", "last-update", ".json")) else path.write_bytes(b"x")
    return make


case("folders and files the other way round", blocked("Grabbit/sites", "Grabbit/Browser Extension", "Grabbit/Browser Extension (Firefox)", "Grabbit/tools", "Grabbit/bridge.key",
     "Grabbit/misses.log", "Grabbit/last-update", "Grabbit/Grabbit for Firefox.xpi", "Google/Chrome/NativeMessagingHosts", "Arc", "Firefox", "Mozilla", "Microsoft Edge/" + HOST))
case("key of the wrong length", lambda c: (settled(c), c.put("bridge.key", b"k")))
case("site rules that are damaged", lambda c: (settled(c), c.put("sites/a.json", "{"), c.put("sites/b.json", [1]), c.put("sites/c.json", b"\xff"), c.put("sites/instagram.json", "null")))
case("own folder is a file", lambda c: ((c.home / "Library/Application Support").mkdir(parents=True), c.support.write_bytes(b"x")), welcome=True)
case("own folder points nowhere", lambda c: ((c.home / "Library/Application Support").mkdir(parents=True), c.support.symlink_to("/none/Grabbit")), welcome=True)
case("own folder locked", lambda c: (settled(c), c.support.chmod(0o500)))
case("own folder nobody may read", lambda c: (settled(c), c.support.chmod(0)), welcome=True)
case("home locked", lambda c: c.home.chmod(0o500), welcome=True)
case("home that isn't there", lambda c: c.home.rmdir(), welcome=True)
case("home is a link", lambda c: (c.home.rmdir(), (c.place / "real").mkdir(), c.home.symlink_to("real"), settled(c)))
case("home with an odd name", settled, home="Æsj 🐇 'n\" $HOME %20 #1\nx")
case("home far down", settled, home="/".join(["mappe" * 20] * 6))
case("no room", lambda c: None, home=str(W / "full/new"), welcome=True)
case("no room after 0.10.0", lambda c: None, home=str(W / "full/used"), kept=["config.json", "history.json"])
case("read-only disk", lambda c: None, home=str(W / "locked/used"), kept=["config.json", "history.json"])

# MARK: The app and the Mac


def without(*names):
    def make(c):
        settled(c)
        for name in names:
            path = c.app / name
            shutil.rmtree(path) if path.is_dir() else path.unlink()
        c.sign()
    return make


case("parts missing", without(*(CONTENTS + n for n in ("MenuBarIcon.png", "MenuBarIcon@2x.png", "Rabbit.png", "AppIcon.icns", "news", "sites", "capture.js", "save.py", "extension",
                                                       "extension-firefox", "extension-firefox.xpi")), "Contents/MacOS/grabbit-host"), defaults={"lastRunVersion": "0.5.0"})
case("films damaged", lambda c: (settled(c), [f.write_bytes(b"x") for f in (c.app / CONTENTS / "news").iterdir() if f.is_file()], c.sign()), defaults={"lastRunVersion": "0.5.0"})


# Never with the real mark on the copy: macOS would ask about it on the screen.
case("just downloaded", settled, env={"GRABBIT_START_DOWNLOADED": 1})
# As when macOS can't start one more program, or something that guards the Mac says no.
case("just downloaded and no other programs", settled, env={"GRABBIT_START_DOWNLOADED": 1}, deny='(deny process-exec (literal "/usr/bin/xattr"))')
case("place with an odd name", settled, folder="Æsj 👨‍👩‍👧 'n\" $HOME %20 #1")
case("opened before it was moved", folder="AppTranslocation/1", asks="Move Grabbit to Applications first")
case("Arabic", settled, env={"LANG": "ar_SA.UTF-8"}, defaults={"AppleLanguages": ["ar"], "AppleLocale": "ar_SA@calendar=islamic-umalqura", "lastRunVersion": "0.5.0"})
case("Turkish", settled, defaults={"AppleLanguages": ["tr"], "AppleLocale": "tr_TR", "lastRunVersion": "0.5.0"})
case("Thai", settled, defaults={"AppleLanguages": ["th"], "AppleLocale": "th_TH@calendar=buddhist;numbers=thai"})
case("no language", settled, defaults={"AppleLanguages": [], "AppleLocale": ""}, env={"TZ": "Nowhere/Else"})
case("no place for small files", settled, env={"TMPDIR": "/none/"})
case("started from a folder that is gone", settled, before='mkdir "$TMPDIR/gone.$$"; cd "$TMPDIR/gone.$$"; rmdir "$TMPDIR/gone.$$"')


# MARK: A drive that doesn't answer


def silent(linked):
    def make(c):
        drive = folder = W / "dead"
        if linked:
            folder = c.home / "NAS"
            folder.symlink_to(drive)
        c.env.update(DEAD_DRIVE=f"{drive}:{folder}", DEAD_LOG=c.log)
        c.put("config.json", {**NOW, "folder": f"{folder}/Project", "recentFolders": [f"{folder}/Project", f"{folder}/Films", "/tmp"], "sort": True,
                              "sortFolders": {"videos": f"{folder}/Films", "sounds": f"{folder}/Sounds"}})
        c.put("history.json", [{**GRAB, "id": str(n), "files": [f"{folder}/{name}"]} for n, name in enumerate(["Films/film.mp4", *["Project/one.png"] * 30])])
    return make


for name, linked in [("a drive that doesn't answer", False), ("a link to a drive that doesn't answer", True)]:
    case(name, silent(linked), says=["Save To: Project | Films | tmp |", "Recent: Instagram"])

# MARK: Go

def disks():
    """Three small ones: one without room for a single byte more, one that can't be written on, and one that dead.m keeps quiet."""
    for name in DISKS:
        image = W / f"{name}.dmg"
        run("/usr/bin/hdiutil", "create", "-quiet", "-size", "20m", "-fs", "HFS+", "-volname", "Grabbit check", image)
        attach = lambda *more: run("/usr/bin/hdiutil", "attach", "-nobrowse", "-noautoopen", "-owners", "on", "-mountpoint", W / name, *more, image)
        assert attach().returncode == 0
        if name == "dead":
            for folder in ("Project", "Films"):
                (W / name / folder).mkdir()
            continue
        for used in ("new", "used"):
            (W / name / used).mkdir()
        old = Case("disk", None, home=str(W / name / "used"))
        left("0.10.0")(old)
        if name == "locked":
            eject(name)
            assert attach("-readonly").returncode == 0
            continue
        with open(W / name / "rest", "wb", buffering=0) as rest:
            for size in (1 << 20, 4096, 1):
                try:
                    while rest.write(b"x" * size):
                        pass
                except OSError:
                    pass


def eject(name):
    run("/usr/bin/hdiutil", "detach", "-force", W / name)


chosen = [c for c in CASES if not WANTED or any(w in c.name for w in WANTED)]
DISKS = [d for d in ("full", "locked", "dead") if any(str(W / d) in str(c.home) or d == "dead" and "answer" in c.name for c in chosen)]
try:
    disks()
    with ThreadPoolExecutor(6) as pool:  # Signing takes a while with all the tools inside.
        list(pool.map(Case.prepare, chosen))
    with ThreadPoolExecutor(AT_ONCE) as pool:
        list(pool.map(Case.check, chosen))
finally:
    for c in chosen:
        c.forget()
    for name in DISKS:
        eject(name)
for c in chosen:
    print(("✓ " if not c.wrong else "! ") + c.name + "".join("\n    " + w for w in c.wrong))
    if os.environ.get("VERBOSE"):
        print("      " + "\n      ".join(c.said))
bad = sum(bool(c.wrong) for c in chosen)
print(f"{len(chosen) - bad} of {len(chosen)} start and stay up")
sys.exit(bool(bad) or not chosen)
