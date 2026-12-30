"""Downloads real public posts with save.py and prints what worked. Run with python3 -I.

    live-check.py                  every link in tests/live-urls.json
    live-check.py --site TikTok    only these sites (repeatable)
    live-check.py --no-login       without the browser login from Grabbit's settings
    live-check.py --python PATH    the Python that runs save.py (yt-dlp needs 3.11 or newer)
    live-check.py --keep           keep the downloads and print where they are

Everything is saved into a new temporary folder through GRABBIT_FOLDER, never into the save folder
from the settings, and the folder is removed at the end. The settings are the ones in ~/Library/Application Support/Grabbit, and the download tools those of the
Grabbit in ~/Applications or /Applications, or the newer ones it has downloaded, as in the app. With
--no-login, the settings are replaced by empty ones (GRABBIT_SUPPORT) that still use those tools.

Links marked "login": true need the browser login. They count as skipped with --no-login.
"files": N expects at least N files. "minWidth": N expects every picture to be at least N pixels wide,
so a thumbnail doesn't pass for the original.
Exits 1 if any link failed.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SUPPORT = Path.home() / "Library/Application Support/Grabbit"
INSIDE = "Grabbit.app/Contents/Resources"
IMAGES = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif", ".heic", ".tif", ".svg"}
VIDEOS = {".mp4", ".mov", ".m4v", ".webm", ".mkv"}
SOUNDS = {".mp3", ".m4a", ".wav", ".flac", ".aac", ".aif"}
TIMEOUT = 600


def find_python(wanted):
    """The Python to run save.py with. The bundled yt-dlp needs 3.11 or newer."""
    for path in ([wanted] if wanted else [sys.executable, "/opt/homebrew/bin/python3", "/usr/local/bin/python3"]):
        try:
            out = subprocess.run([path, "-I", "-c", "import sys; print(sys.version_info >= (3, 11))"],
                                 capture_output=True, text=True, timeout=20).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            continue
        if out == "True" or wanted:
            return path
    sys.exit("No Python 3.11 or newer found. Pass one with --python.")


def empty_settings(folder):
    """Settings without a login, using the tools Grabbit has downloaded."""
    folder.mkdir()
    (folder / "config.json").write_text(json.dumps({"quality": "compatible"}))
    for name in ("vendor", "bin"):
        if (SUPPORT / name).is_dir():
            (folder / name).symlink_to(SUPPORT / name)


def engine(folder):
    """A copy of save.py that has the tools of the installed app next to it, as in the app. An update leaves nothing of what
    the app has as new, and save.py would otherwise take whatever else is on this Mac."""
    folder.mkdir()
    for name in ("save.py", "guard.py"):
        shutil.copy(ROOT / name, folder)
    (folder / "sites").symlink_to(ROOT / "sites")
    app = next((a for a in (Path.home() / "Applications", Path("/Applications")) if (a / INSIDE / "vendor").is_dir()), None)
    for name in ("vendor", "bin", "python") if app else ():
        (folder / name).symlink_to(app / INSIDE / name)
    return folder / "save.py"


def kind_of(files):
    kinds = {"image" if f.suffix.lower() in IMAGES else "video" if f.suffix.lower() in VIDEOS else
             "sound" if f.suffix.lower() in SOUNDS else "other"
             for f in files}
    return kinds.pop() if len(kinds) == 1 else "mixed" if kinds else "none"


def width(path):
    """A picture's width in pixels, or 0 when macOS can't read it."""
    out = subprocess.run(["/usr/bin/sips", "-g", "pixelWidth", str(path)], capture_output=True, text=True).stdout.split()
    return int(out[-1]) if out and out[-1].isdigit() else 0


def check(entry, python, script, folder, support):
    env = dict(os.environ, GRABBIT_FOLDER=str(folder))
    if support:
        env["GRABBIT_SUPPORT"] = str(support)
    folder.mkdir(parents=True)
    start = time.monotonic()
    try:
        run = subprocess.run([python, "-I", str(script), "url"], input=entry["url"].encode(),
                             capture_output=True, env=env, timeout=TIMEOUT)
        answer = json.loads(run.stdout.decode().strip().splitlines()[-1])
    except subprocess.TimeoutExpired:
        answer = {"ok": False, "message": f"No answer in {TIMEOUT} seconds", "files": []}
    except (ValueError, IndexError):
        answer = {"ok": False, "message": "save.py gave no answer: " + run.stderr.decode(errors="replace")[-300:],
                  "files": []}
    seconds = time.monotonic() - start
    files = [Path(f) for f in answer.get("files", []) if Path(f).is_file()]
    stray = [p for p in folder.iterdir() if p.name.startswith(".grabbit-")]
    kind = kind_of(files)
    problems = []
    if not answer.get("ok"):
        problems.append(answer.get("message") or "failed")
    elif not files:
        problems.append("no files")
    else:
        if entry.get("files") and len(files) < entry["files"]:
            problems.append(f"expected {entry['files']} files")
        if entry["kind"] != kind and not (entry["kind"] == "mixed" and kind in ("image", "video")):
            problems.append(f"expected {entry['kind']}, got {kind}")
        if entry["kind"] == "mixed" and kind != "mixed":
            problems.append("expected pictures and video")
        narrow = [f.name for f in files if entry.get("minWidth") and f.suffix.lower() in IMAGES
                  and width(f) < entry["minWidth"]]
        if narrow:
            problems.append(f"{len(narrow)} picture(s) narrower than {entry['minWidth']} px")
        if any(f.parent != folder for f in files):
            problems.append("saved outside the test folder")
    if stray:
        problems.append("left a temporary folder")
    return {"site": entry["site"], "kind": entry["kind"], "ok": not problems, "files": len(files),
            "bytes": sum(f.stat().st_size for f in files), "seconds": seconds, "got": kind,
            "note": "; ".join(problems), "names": [f.name for f in files]}


def size(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--site", action="append", help="only this site (repeatable)")
    parser.add_argument("--no-login", action="store_true", help="don't use the browser login from the settings")
    parser.add_argument("--python", help="Python 3.11+ to run save.py with")
    parser.add_argument("--keep", action="store_true", help="keep the downloaded files")
    parser.add_argument("--list", default=str(ROOT / "tests/live-urls.json"), help="the list of links")
    args = parser.parse_args()

    entries = json.loads(Path(args.list).read_text())
    if args.site:
        wanted = {s.lower() for s in args.site}
        entries = [e for e in entries if e["site"].lower() in wanted]
    python = find_python(args.python)
    temp = Path(tempfile.mkdtemp(prefix="grabbit-live-"))
    script, support = engine(temp / "engine"), None
    if args.no_login:
        support = temp / "settings"
        empty_settings(support)
    print(f"save.py with {python}, saving into {temp}" + (" (no login)" if args.no_login else ""), flush=True)

    rows = []
    try:
        def run(job):
            i, entry = job
            if args.no_login and entry.get("login"):
                return {"site": entry["site"], "kind": entry["kind"], "ok": None, "files": 0, "bytes": 0,
                        "seconds": 0, "note": "skipped: needs login", "names": []}
            row = check(entry, python, script, temp / f"{i:02}", support)
            print(f"[{i}/{len(entries)}] {entry['site']} {entry['kind']}: {entry['url']}\n"
                  f"    {'pass' if row['ok'] else 'FAIL'}  {row['files']} files, {size(row['bytes'])}, "
                  f"{row['seconds']:.1f} s  {row['note']}", flush=True)
            return row

        # As many at once as the app runs (EngineQueue in Engine.swift).
        with ThreadPoolExecutor(3) as pool:
            rows = list(pool.map(run, enumerate(entries, 1)))
    finally:
        if args.keep:
            print(f"Kept the downloads in {temp}")
        else:
            shutil.rmtree(temp, ignore_errors=True)

    print()
    header = f"{'Site':<11} {'Kind':<6} {'Result':<7} {'Files':>5} {'Size':>9} {'Seconds':>8}  Note"
    print(header)
    print("-" * len(header))
    for r in rows:
        result = "skip" if r["ok"] is None else "pass" if r["ok"] else "FAIL"
        print(f"{r['site']:<11} {r['kind']:<6} {result:<7} {r['files']:>5} {size(r['bytes']):>9} "
              f"{r['seconds']:>8.1f}  {r['note']}")
    failed = [r for r in rows if r["ok"] is False]
    print(f"\n{len(rows) - len(failed) - sum(r['ok'] is None for r in rows)} passed, {len(failed)} failed, "
          f"{sum(r['ok'] is None for r in rows)} skipped")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
