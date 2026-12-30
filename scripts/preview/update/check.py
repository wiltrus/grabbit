"""The cases for scripts/check-update.sh. Each has an app, a home folder and a GitHub of its own, and a few run at the same time."""
import fcntl, hashlib, http.server, json, os, plistlib, shutil, subprocess, sys, tempfile, threading, time, unicodedata
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

W = Path(sys.argv[1])
MADE = W / "made/Grabbit"
LSREGISTER = "/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister"
AT_ONCE = 8
# macOS looks into every copy that runs, and its permission service stops at 256 open files. Then it starts again, and every
# program that needs a permission can end up waiting for an answer. So there are only a few at a time, and only one of
# check-start.sh and check-update.sh, also from another checkout.
TURN = open(Path(tempfile.gettempdir()) / "grabbit-check.lock", "w")
fcntl.flock(TURN, fcntl.LOCK_EX)


def run(*command, **more):
    return subprocess.run([str(c) for c in command], capture_output=True, text=True, **more)


def mark(folder):
    return run("/usr/bin/openssl", "x509", "-in", folder / "certificate.pem", "-noout", "-fingerprint", "-sha1").stdout.split("=")[1].strip().replace(":", "")


SIGNERS = {name: (W / name, mark(W / name)) for name in ("ours", "theirs")}
for folder, _ in SIGNERS.values():
    run("/usr/bin/security", "unlock-keychain", "-p", (folder / "password").read_text().strip(), folder / "grabbit.keychain", env={**os.environ, "HOME": str(folder)})


class Case:
    def __init__(self, name, *, signer="ours", age=48, config=None, plan=None, new=None, spoil=False, files=(), folder=None, locked=False, size=0):
        self.size = size
        self.name, self.age, self.gone, self.offline = name, age, False, False
        self.place = W / (folder or name.replace(" ", "-"))
        # The way ps writes it.
        self.at = self.place.name.replace("\u200d", "\\040^M")
        self.id = "no.wiltrus.grabbit.check." + name.replace(" ", "-")
        self.forget()  # From a check that was stopped.
        support = self.place / (plan or {}).get("home", "home") / "Library/Application Support/Grabbit"
        support.mkdir(parents=True)
        (support / "config.json").write_text(json.dumps({"setupDone": True, "folder": str(self.place / "home/grabs"), "notifications": False, **(config or {})}))
        for file in files:
            (self.place / file).touch()
        # What would come up on the screen when an update they asked for didn't work.
        teller = self.place / "teller.sh"
        teller.write_text('#!/bin/sh\necho "$2" >> "${0%/*}/told.txt"\n')
        teller.chmod(0o755)
        self.asked = []
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), self.handler())
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        always = {"github": f"http://127.0.0.1:{self.server.server_port}/", "teller": str(teller)}
        self.dmg = self.place / "new.dmg"
        self.make(self.place / "image/Grabbit.app", "1.1", {**always, **(new or {})}, signer)
        made = run("/usr/bin/hdiutil", "create", "-quiet", "-srcfolder", self.place / "image", "-format", "UDZO", "-volname", "Grabbit", self.dmg)
        assert made.returncode == 0, made.stderr
        self.sum = "0" * 64 if spoil else hashlib.sha256(self.dmg.read_bytes()).hexdigest()
        self.app = self.place / "Grabbit.app"
        self.make(self.app, "1.0", {**always, **(plan or {})}, "ours")
        if locked:
            self.app.chmod(0o555)
        self.open()

    def open(self):
        # Without the words of this shell about language, as when someone logs in.
        run("/usr/bin/open", "-g", self.app, env={})

    def quit(self):
        run("/usr/bin/pkill", "-f", f"^{self.app}/")

    def make(self, app, version, plan, signer):
        (app / "Contents/MacOS").mkdir(parents=True)
        (app / "Contents/Resources").mkdir()
        shutil.copy(MADE, app / "Contents/MacOS/Grabbit")
        if version == "1.1" and self.size:
            (app / "Contents/Resources/size").write_bytes(os.urandom(self.size << 20))
        (app / "Contents/Resources/plan.json").write_text(json.dumps(plan))
        (app / "Contents/Info.plist").write_bytes(plistlib.dumps(dict(
            CFBundleIdentifier=self.id, CFBundleName="Grabbit", CFBundleExecutable="Grabbit", CFBundlePackageType="APPL",
            CFBundleShortVersionString=version, LSMinimumSystemVersion="13.0", LSUIElement=True, NSAppTransportSecurity={"NSAllowsLocalNetworking": True})))
        folder, who = SIGNERS.get(signer, (None, "-"))
        env = {**os.environ, "HOME": str(folder)} if folder else None
        signed = run("/usr/bin/codesign", "--force", "--timestamp=none", "--sign", who, app, env=env)
        assert signed.returncode == 0, signed.stderr

    def handler(case):
        class GitHub(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                name = self.path.rsplit("/", 1)[-1]
                case.asked.append(name)
                if case.offline:
                    return self.send_error(503)
                if name == "latest":
                    out = datetime.now(timezone.utc) - timedelta(hours=case.age)
                    body = json.dumps({"tag_name": "v1.0" if case.gone else "v1.1", "draft": False, "prerelease": False,
                                       "published_at": out.strftime("%Y-%m-%dT%H:%M:%SZ")}).encode()
                elif name.endswith(".sha256"):
                    body = "".join(f"{case.sum}  Grabbit-1.1-{chip}.dmg\n" for chip in ("apple-silicon", "intel")).encode()
                else:
                    body = case.dmg.read_bytes()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_):
                pass
        return GitHub

    @property
    def log(self):
        try:
            return (self.place / "log.txt").read_text()
        except FileNotFoundError:
            return ""

    @property
    def version(self):
        return plistlib.loads((self.app / "Contents/Info.plist").read_bytes())["CFBundleShortVersionString"]

    @property
    def told(self):
        return (self.place / "told.txt").exists()

    @property
    def menu(self):
        return (self.place / "menu.txt").read_text()

    @property
    def running(self):
        listed = run("/bin/ps", "-axo", "comm=", env={**os.environ, "LC_ALL": "en_US.UTF-8"}).stdout
        return any(line.endswith(f"/{self.at}/Grabbit.app/Contents/MacOS/Grabbit") for line in unicodedata.normalize("NFC", listed).splitlines())

    @property
    def rests(self):
        return [p.name for p in self.place.glob(".grabbit-*")]

    def kept(self, key):
        return plistlib.loads(run("/usr/bin/defaults", "export", self.id, "-").stdout.encode() or b"<plist><dict/></plist>").get(key)

    def wait(self, what, seconds=40, pause=0.2):
        end = time.time() + seconds
        while time.time() < end:
            if what(self):
                return True
            time.sleep(pause)
        return False

    @property
    def disks(self):
        """The disk images of this case that are open, and whether Grabbit opened them. hdiutil sometimes leaves the one it made."""
        found = []
        for image in plistlib.loads(subprocess.run(["/usr/bin/hdiutil", "info", "-plist"], capture_output=True).stdout)["images"]:
            volumes = [e["mount-point"] for e in image["system-entities"] if "mount-point" in e]
            ours = any(self.id == plistlib.loads(p.read_bytes())["CFBundleIdentifier"] for v in volumes for p in Path(v).glob("Grabbit.app/Contents/Info.plist"))
            path = Path(image["image-path"])
            # Stopped halfway, one can be open with nothing to see in it, and its file gone.
            lost = path.name.startswith("Grabbit-1.1-") and not path.exists()
            if ours or lost or path.is_relative_to(self.place):
                found.append((image["system-entities"][0]["dev-entry"], not path.is_relative_to(self.place)))
        return found

    def end(self):
        self.quit()
        self.app.chmod(0o755)
        run(LSREGISTER, "-u", self.app)
        # hdiutil sometimes leaves the one it made attached, and one that is quit halfway leaves its own.
        for disk, _ in self.disks:
            run("/usr/bin/hdiutil", "detach", "-force", disk)
        self.forget()
        self.server.shutdown()

    def forget(self):
        run("/usr/bin/defaults", "delete", self.id)
        (Path.home() / f"Library/Preferences/{self.id}.plist").unlink(missing_ok=True)


def updated(c):
    return c.version == "1.1" and "1.1 started" in c.log and c.running and not c.rests


def by_itself(c):
    yield "the new one is in place, running, and nothing is left behind", c.wait(updated)
    yield "nothing was said on the way", "says" not in c.log


def waits(c):
    yield "it is fetched while someone uses the Mac", c.wait(lambda c: any(a.endswith(".dmg") for a in c.asked))
    time.sleep(4)
    yield "but not put in place", c.version == "1.0" and c.log.count("started") == 1 and not c.rests
    (c.place / "saving").touch()
    (c.place / "at-the-mac").unlink()
    time.sleep(3)
    yield "nor while something is being saved", c.version == "1.0"
    (c.place / "saving").unlink()
    yield "but when they have left", c.wait(updated)


def never_leaves(c):
    yield "it is fetched", c.wait(lambda c: any(a.endswith(".dmg") for a in c.asked))
    yield "someone who never leaves is told in the end", c.wait(lambda c: c.kept("notifiedVersion") == "1.1", 10)
    yield "and it isn't put in place meanwhile", c.version == "1.0" and c.log.count("started") == 1
    (c.place / "at-the-mac").unlink()
    yield "but when they do", c.wait(updated)


def told_late(c):
    c.wait(lambda c: any(a.endswith(".dmg") for a in c.asked))
    yield "they are told", c.wait(lambda c: c.kept("notifiedVersion") == "1.1", 10)
    # macOS empties the folder for temporary files of what nobody has used for three days.
    for folder in Path(tempfile.gettempdir()).glob("*-*-*-*-*"):
        for dmg in folder.glob("Grabbit-1.1-*.dmg"):
            if hashlib.sha256(dmg.read_bytes()).hexdigest() == c.sum: shutil.rmtree(folder)
    (c.place / "wanted").touch()
    yield "and it's put in place when they click, also after macOS has thrown away the file", c.wait(updated)


def soon_leaves(c):
    yield "it is fetched", c.wait(lambda c: any(a.endswith(".dmg") for a in c.asked))
    time.sleep(5)
    yield "one that just came out is waited for in silence", c.version == "1.0" and c.running and not c.kept("notifiedVersion")


def pulled_back(c):
    c.wait(lambda c: any(a.endswith(".dmg") for a in c.asked))
    c.gone = True
    time.sleep(1)
    (c.place / "at-the-mac").unlink()
    time.sleep(6)
    yield "one that is pulled back meanwhile is never put in place", c.version == "1.0" and c.running and c.asked.count("latest") > 1
    yield "nor offered in the menu", c.menu == "Check for Updates"


def come_back(c):
    """Someone touches the Mac while the new copy is being checked, so it waits beside the old one."""
    c.wait(lambda c: c.rests, pause=0.02)
    (c.place / "at-the-mac").touch()
    time.sleep(4)
    return c.version == "1.0" and len(c.rests) == 1


def pulled_back_there(c):
    c.wait(lambda c: any(a.endswith(".dmg") for a in c.asked))
    c.gone = True
    yield "one that is pulled back isn't offered in the menu for good while they stay", c.wait(lambda c: c.menu == "Check for Updates", 15)
    yield "and they aren't told about it", not c.kept("notifiedVersion") and c.version == "1.0" and c.running


def pulled_back_late(c):
    yield "the new copy waits when someone comes back", come_back(c)
    c.gone = True
    (c.place / "at-the-mac").unlink()
    time.sleep(5)
    yield "one that is pulled back by then is never put in place", c.wait(lambda c: not c.rests, 10) and c.version == "1.0" and c.running


def quits(c):
    yield "the new copy waits when someone comes back", come_back(c)
    c.quit()
    time.sleep(1)
    c.open()
    yield "it is fetched again after a restart", c.wait(lambda c: sum(a.endswith(".dmg") for a in c.asked) == 2)
    (c.place / "at-the-mac").unlink()
    yield "and the copy from before is gone too", c.wait(updated)


def no_answer(c):
    c.wait(lambda c: any(a.endswith(".dmg") for a in c.asked))
    c.offline = True
    time.sleep(1)
    (c.place / "at-the-mac").unlink()
    time.sleep(4)
    yield "nothing is put in place while GitHub can't be asked", c.version == "1.0" and c.running
    c.offline = False
    yield "but when it answers again", c.wait(updated)


def moved(c):
    c.wait(lambda c: any(a.endswith(".dmg") for a in c.asked))
    c.app.rename(c.place / "Moved.app")
    (c.place / "at-the-mac").unlink()
    c.wait(lambda c: c.kept("updateAttempts"))
    time.sleep(1)
    yield "it is tried again another day", (c.kept("updateAttempts") or {}).get("count") == 1
    yield "and leaves nothing behind", not c.rests
    (c.place / "Moved.app").rename(c.app)


def slow(c):
    yield "one that takes its time to start is let be", c.wait(updated, 60)
    yield "and the old one isn't opened again", c.log.count("1.0 started") == 1


def refused(c):
    yield "it is fetched", c.wait(lambda c: any(a.endswith(".dmg") for a in c.asked))
    yield "and refused", c.wait(lambda c: (c.kept("updateAttempts") or {}).get("count") == 1)
    time.sleep(1)
    yield "the old one goes on as if nothing had happened", c.version == "1.0" and c.running and c.log.count("started") == 1 and not c.rests


def broken(c):
    yield "the old one comes back", c.wait(lambda c: c.log.count("1.0 started") == 2 and c.version == "1.0" and c.running, 60)
    time.sleep(4)
    yield "and doesn't try again", c.log.count("1.0 started") == 2 and c.log.count("1.1 started") < 2 and sum(a.endswith(".dmg") for a in c.asked) == 1 and not c.rests
    yield "or say a word about it", not c.told


def asked_for(c):
    yield "one they asked for that doesn't start says so", c.wait(lambda c: c.told, 60)
    yield "and the old one is back", c.wait(lambda c: c.log.count("1.0 started") > 1)


def leaves(c):
    """The old one is kept until the new one has shown that it stays."""
    yield "the new one is put in place", c.wait(lambda c: c.version == "1.1" and "1.1 started" in c.log)
    yield from broken(c)


def stays(c):
    yield from by_itself(c)
    yield "the news waits for someone to come back", c.kept("lastRunVersion") == "1.0"
    (c.place / "at-the-mac").touch()
    yield "and comes then", c.wait(lambda c: c.kept("lastRunVersion") == "1.1", 15)
    yield "and there is nothing left to try", not c.kept("updateAttempts")


def quits_early(c):
    yield "the new one is put in place", c.wait(lambda c: "1.1 started" in c.log)
    yield "someone who quits it at once keeps it", c.wait(lambda c: not c.running and not c.rests) and c.version == "1.1"
    time.sleep(3)
    yield "and it doesn't come back by itself", not c.running and not c.kept("updateAttempts")


def left_alone(c):
    yield "GitHub is asked", c.wait(lambda c: "latest" in c.asked)
    time.sleep(4)
    yield "nothing is fetched", c.asked == ["latest"] and c.version == "1.0" and c.running and c.log.count("started") == 1


def told(c):
    yield from left_alone(c)
    yield "and there is a notification", c.kept("notifiedVersion") == "1.1"


def young(c):
    yield from left_alone(c)
    yield "nobody is told", not c.kept("notifiedVersion")


def hurried(c):
    yield "Update in the menu doesn't wait for them to leave", c.wait(updated)
    yield "and says what happens", "Installing update…" in c.log


def hurried_slow(c):
    """One they asked for that doesn't start would end with a message on the screen, so this one does start in the end."""
    c.wait(lambda c: c.version == "1.1", pause=0.05)
    time.sleep(1)
    yield "one they asked for isn't tried again behind their back if it doesn't start", (c.kept("updateAttempts") or {}).get("count") == 3
    yield "and is forgotten when it does", c.wait(updated) and not c.kept("updateAttempts")


def by_hand(c):
    yield "one that can't be replaced is told so, and gets the disk to do it with", c.wait(lambda c: "asks Grabbit can't write to its folder." in c.log and "opens Grabbit-1.1-" in c.log)
    yield "and goes on", c.version == "1.0" and c.running and not c.rests


def not_by_hand(c):
    """macOS doesn't warn about what Grabbit has fetched."""
    yield "nor is the disk of someone else opened for them", c.wait(lambda c: "asks Couldn't update Grabbit." in c.log) and "opens" not in c.log


def unreadable(c):
    yield from by_itself(c)
    time.sleep(3)
    yield "and it stays", c.version == "1.1" and c.running and c.log.count("started") == 2


def asks(c):
    yield "one that is up but not done starting is kept", c.wait(lambda c: c.version == "1.1" and c.running and not c.rests, 60)
    yield "and the old one isn't opened again", c.wait(lambda c: "1.1 started" in c.log) and c.log.count("1.0 started") == 1


def leaves_early(c):
    yield "it can be quit while the disk image is opened", c.wait(lambda c: any(a.endswith(".dmg") for a in c.asked) and not c.running)
    time.sleep(5)
    yield "and no disk is left behind", c.wait(lambda c: not any(theirs for _, theirs in c.disks), 30)
    yield "nor anything put in place", c.version == "1.0"


CASES = [
    (dict(name="by itself"), by_itself),
    (dict(name="someone is there", files=["at-the-mac"]), waits),
    (dict(name="never leaves", age=200, files=["at-the-mac"], plan={"patience": 2}), never_leaves),
    (dict(name="told late", age=200, files=["at-the-mac"], plan={"patience": 2}), told_late),
    (dict(name="soon leaves", files=["at-the-mac"], plan={"patience": 2}), soon_leaves),
    (dict(name="pulled back", files=["at-the-mac"]), pulled_back),
    (dict(name="pulled back while they stay", age=200, files=["at-the-mac"], plan={"patience": 4}), pulled_back_there),
    (dict(name="pulled back late"), pulled_back_late),
    (dict(name="quits while it waits"), quits),
    (dict(name="no answer", files=["at-the-mac"]), no_answer),
    (dict(name="moved", files=["at-the-mac"]), moved),
    (dict(name="slow", folder="på plass", new={"slow": 13}), slow),
    (dict(name="not theirs", locked=True), told),
    (dict(name="by hand", locked=True, plan={"hurry": True}), by_hand),
    (dict(name="by hand but not ours", signer="theirs", locked=True, plan={"hurry": True}), not_by_hand),
    (dict(name="hurry", files=["at-the-mac"], plan={"hurry": True}), hurried),
    (dict(name="hurry and slow", files=["at-the-mac"], plan={"hurry": True}, new={"slow": 5}), hurried_slow),
    # ps writes some characters as something else, whatever the language.
    (dict(name="unreadable", folder="👨\u200d👩\u200d👧", new={"slow": 1.5}), unreadable),
    (dict(name="asks something", new={"slow": 36}), asks),
    (dict(name="quits while it opens", plan={"leaves": True}, size=60), leaves_early),
    (dict(name="another certificate", signer="theirs"), refused),
    (dict(name="no certificate", signer="none"), refused),
    (dict(name="another file", spoil=True), refused),
    (dict(name="does not start", new={"broken": True}), broken),
    (dict(name="hurry and does not start", files=["at-the-mac"], plan={"hurry": True}, new={"broken": True}), asked_for),
    (dict(name="crashes soon", new={"crash": 3}), leaves),
    (dict(name="quits soon", new={"quits": 2}), quits_early),
    (dict(name="comes back"), stays),
    (dict(name="turned off", config={"autoUpdate": False}), told),
    # Where macOS would ask if Grabbit may use the folder.
    (dict(name="in downloads", folder="in-downloads/Downloads", plan={"home": ".."}), told),
    (dict(name="out today", age=2), young),
]
failed, results, more = 0, {}, {}


def go(pair):
    how, what = pair
    name, case = how["name"], None
    results[name] = []
    try:
        case = Case(**how)
        results[name] = list(what(case))
    except Exception as error:
        results[name].append((repr(error), False))
    # One that couldn't be set up has failed, but has nothing to show or clear away.
    if case:
        more[name] = (case.log, case.asked, case.version, case.rests)
        case.end()


with ThreadPoolExecutor(AT_ONCE) as pool:
    list(pool.map(go, [pair for pair in CASES if not sys.argv[2:] or pair[0]["name"] in sys.argv[2:]]))
for name, result in results.items():
    for text, ok in result:
        print("ok   " if ok else "FAILED", f"{name}: {text}")
        failed += not ok
    if name in more and not all(ok for _, ok in result):
        print(*more[name])
sys.exit(1 if failed else 0)
