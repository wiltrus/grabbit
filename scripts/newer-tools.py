#!/usr/bin/env python3
"""Tells which of the tools in Grabbit.app have a newer version, one on each line. A security fix in one of them reaches
people only with a new Grabbit, and ffmpeg is built here, so nobody else says when it's time.

    scripts/newer-tools.py            only looks. Ends with 1 when something is newer, and 2 when a site didn't answer
    scripts/newer-tools.py --update   also writes the new versions and checksums into tools.json. Then read what is new in
                                      each, build, and run the tests
"""
import hashlib
import json
import re
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

FILE = Path(__file__).resolve().parent / "tools.json"
TOOLS = json.loads(FILE.read_text())
PARTS = TOOLS["ffmpeg"]["parts"]


def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "grabbit-build"}), timeout=60) as answer:
        return answer.read()


def number(version):
    return [int(x) for x in re.findall(r"\d+", version)]


def released(old, versions):
    """The newest of these, but nothing older than the one that is here."""
    return max([old, *versions], key=number)


def by_name(entry, page, pattern, series=""):
    """One whose address has its version in it. page lists the versions. series: only those that begin with it."""
    old = re.search(r"-(\d[\d.]*\d)\.tar", entry["url"])[1]
    new = released(old, (x for x in re.findall(pattern, get(page).decode()) if x.startswith(series)))
    return old, new, {entry["url"]: entry["url"].replace(old, new)}


def ffmpeg():
    return by_name(TOOLS["ffmpeg"], "https://ffmpeg.org/releases/", r'"ffmpeg-(\d[\d.]*\d)\.tar\.xz"')


def dav1d():
    return by_name(PARTS["dav1d"], "https://code.videolan.org/api/v4/projects/videolan%2Fdav1d/repository/tags", r'"name":"(\d[\d.]*\d)"')


def openssl():
    # Fixed until April 2030. The ones after it are not, or for less long.
    return by_name(PARTS["openssl"], "https://api.github.com/repos/openssl/openssl/releases?per_page=50", r'"tag_name": ?"openssl-(\d[\d.]*\d)"', "3.5.")


def x264():
    # Has no versions, only a branch with what is ready.
    old = re.search(r"[0-9a-f]{40}", PARTS["x264"]["url"])[0]
    new = json.loads(get("https://code.videolan.org/api/v4/projects/videolan%2Fx264/repository/branches/stable"))["commit"]["id"]
    return old, new, {PARTS["x264"]["url"]: PARTS["x264"]["url"].replace(old, new)}


def quickjs():
    entry = TOOLS["quickjs-ng"]
    new = json.loads(get("https://api.github.com/repos/quickjs-ng/quickjs/releases/latest"))["tag_name"].lstrip("v")
    return entry["version"], released(entry["version"], [new]), {entry["url"]: entry["url"].replace(entry["version"], new)}


def python():
    # Stays at 3.12, which is what everything here is made for.
    entry, arches = TOOLS["python"], {"arm64": "aarch64", "x86_64": "x86_64"}
    files = {}
    for asset in json.loads(get("https://api.github.com/repos/astral-sh/python-build-standalone/releases/latest"))["assets"]:
        if found := re.fullmatch(r"cpython-(3\.12\.\d+)\+\d+-(\w+)-apple-darwin-install_only_stripped\.tar\.gz", asset["name"]):
            files[found[2]] = found[1], asset["browser_download_url"].replace("%2B", "+")
    new = files["aarch64"][0]
    return entry["version"], released(entry["version"], [new]), {entry[x]["url"]: files[y][1] for x, y in arches.items()}


def package(name, old):
    def look():
        about = json.loads(get(f"https://pypi.org/pypi/{name}/json"))
        new = about["info"]["version"]
        if name == "yt-dlp-ejs":  # yt-dlp says which one it goes with.
            wanted = json.loads(get("https://pypi.org/pypi/yt-dlp/json"))["info"]["requires_dist"]
            new = next(found[1] for x in wanted if (found := re.match(r"yt-dlp-ejs==([\d.]+)", x)))
        wheel = next((x for x in about["releases"][new] if x["filename"].endswith("none-any.whl")), None)
        return old, released(old, [new]), wheel["digests"]["sha256"] if wheel else None
    return look


looks = {"ffmpeg": ffmpeg, "x264 (in ffmpeg)": x264, "dav1d (in ffmpeg)": dav1d, "OpenSSL (in ffmpeg)": openssl, "Python": python, "QuickJS-ng": quickjs}
for tool in "yt-dlp", "gallery-dl":
    looks[tool] = package(tool, TOOLS[tool]["version"])
    looks.update({x.split("==")[0]: package(*x.split("==")) for x in TOOLS[tool]["extras"]})


def taken_in(text, name, old, new, change):
    """tools.json with this one in it."""
    if not isinstance(change, dict):  # A package from PyPI, which lists the checksum.
        packages = {f"{tool}=={TOOLS[tool]['version']}": TOOLS[tool]["sha256"] for tool in ("yt-dlp", "gallery-dl")}
        before = {**packages, **TOOLS["yt-dlp"]["extras"], **TOOLS["gallery-dl"]["extras"]}[f"{name}=={old}"]
        if not change:
            raise ValueError("it has no version in pure Python")
        text = text.replace(before, change).replace(f'"{name}=={old}"', f'"{name}=={new}"')
    else:
        for url, other in change.items():
            before = re.search(rf'"{re.escape(url)}",\s*"sha256": "(\w+)"', text)[1]
            text = text.replace(before, hashlib.sha256(get(other)).hexdigest()).replace(url, other)
    return re.sub(rf'("{name.lower()}": {{\s*"version": )"[^"]*"', rf'\g<1>"{new}"', text)


def main():
    text, newer, silent = FILE.read_text(), False, False
    with ThreadPoolExecutor(8) as pool:
        answers = {name: pool.submit(look) for name, look in looks.items()}
    for name, answer in answers.items():
        try:
            old, new, change = answer.result()
            if new == old:
                continue
            newer = True
            print(f"{name} {new[:12]} (Grabbit has {old[:12]})")
            if "--update" in sys.argv:
                text = taken_in(text, name, old, new, change)
        except Exception as error:  # A site that is away, or says it in another way than before.
            print(f"{name}: couldn't {'take it in' if answer.exception() is None else 'look for a newer one'} ({error})", file=sys.stderr)
            silent = True
    if "--update" in sys.argv:
        json.loads(text)
        FILE.write_text(text)
    return 1 if newer else 2 if silent else 0


if __name__ == "__main__":
    sys.exit(main())
