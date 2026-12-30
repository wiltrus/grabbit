"""Puts the download tools into an app's Resources folder, as listed in scripts/tools.json.

Usage: python3 -I scripts/fetch-tools.py <Grabbit.app/Contents/Resources> <arch> [<arch> …]
       arch is arm64 or x86_64. Two arches make a universal app.

Downloads are cached in build/cache and checked against the SHA-256 in tools.json. Layout:
  python/<arch>/      Python for save.py, one per processor type
  bin/yt-dlp          a small launcher that runs vendor/yt_dlp with the Python above
  bin/qjs             QuickJS-ng for YouTube, built for the same macOS versions as Grabbit
  bin/ffmpeg          universal when two arches are given (no ffprobe, see ffmpeg())
  vendor/             yt-dlp, gallery-dl and their dependencies, pure Python, works on both arches
"""
import hashlib
import json
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "build" / "cache"
TOOLS = json.loads((ROOT / "scripts" / "tools.json").read_text())


def fetch(url, sha256):
    """Returns the cached file, downloading it first if needed. Stops on a checksum mismatch."""
    CACHE.mkdir(parents=True, exist_ok=True)
    name = hashlib.sha256(url.encode()).hexdigest()[:12] + "-" + url.rsplit("/", 1)[-1]
    path = CACHE / name
    if not path.exists() or hashlib.sha256(path.read_bytes()).hexdigest() != sha256:
        print("Downloading", url, flush=True)
        part = path.with_suffix(path.suffix + ".part")
        request = urllib.request.Request(url, headers={"User-Agent": "grabbit-build"})
        with urllib.request.urlopen(request, timeout=120) as response, open(part, "wb") as out:
            shutil.copyfileobj(response, out)
        part.rename(path)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest != sha256:
        path.unlink()
        sys.exit(f"Checksum mismatch for {url}\n  expected {sha256}\n  got      {digest}")
    return path


def unpack(archive, tmp):
    with tarfile.open(archive) as tar:
        if hasattr(tarfile, "data_filter"):
            tar.extractall(tmp, filter="data")
        else:
            # Older Python (Apple's is 3.9): check the paths ourselves.
            for member in tar.getmembers():
                where = (Path(tmp) / member.name).resolve()
                if not str(where).startswith(str(Path(tmp).resolve()) + "/") or member.isdev():
                    sys.exit(f"Unsafe path in {archive.name}: {member.name}")
            tar.extractall(tmp)


def python(resources, arch):
    entry = TOOLS["python"][arch]
    archive = fetch(entry["url"], entry["sha256"])
    target = resources / "python" / arch
    shutil.rmtree(target, ignore_errors=True)
    target.parent.mkdir(parents=True, exist_ok=True)
    # Unpack next to the target, so the move below is a rename that keeps Python's symlinks.
    with tempfile.TemporaryDirectory(dir=resources) as tmp:
        unpack(archive, tmp)
        shutil.move(str(Path(tmp) / "python"), target)
    # Not needed at run time, and they make the app bigger. python3 has Python built in and doesn't
    # use libpython.
    for junk in ("share", "include", "lib/pkgconfig", "lib/libpython*", "lib/*tcl*", "lib/tk*",
                 "lib/libtk*", "lib/itcl*", "lib/thread*", "lib/python3.12/lib-dynload/_tkinter*",
                 "lib/python3.12/config-3.12-darwin",
                 *("lib/python3.12/" + name for name in ("test", "idlelib", "tkinter", "turtledemo",
                                                         "ensurepip", "lib2to3", "pydoc_data"))):
        for path in target.glob(junk):
            shutil.rmtree(path) if path.is_dir() else path.unlink()
    zip_pip(target / "lib" / "python3.12" / "site-packages")
    return target / "bin" / "python3"


def zip_pip(site):
    """Only updates use pip. Zipped it is a quarter of the size, and `python -m pip` still works."""
    with zipfile.ZipFile(site / "pip.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for path in sorted((site / "pip").rglob("*")):
            # The .exe files are launchers for Windows.
            if path.is_file() and path.suffix not in (".pyc", ".exe"):
                z.write(path, path.relative_to(site))
    shutil.rmtree(site / "pip")
    (site / "pip.pth").write_text("pip.zip\n")


def unzip_one(archive, name, dest):
    with zipfile.ZipFile(archive) as z:
        member = next(m for m in z.namelist() if m.rsplit("/", 1)[-1] == name)
        dest.write_bytes(z.read(member))
    dest.chmod(0o755)


def ffmpeg(resources, arches):
    bin_dir = resources / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    # ffprobe is left out on purpose: it is as big as ffmpeg, and save.py and yt-dlp manage without.
    parts = []
    for arch in arches:
        entry = TOOLS["ffmpeg"][arch]
        part = bin_dir / f".ffmpeg-{arch}"
        unzip_one(fetch(entry["url"], entry["sha256"]), "ffmpeg", part)
        parts.append(part)
    target = bin_dir / "ffmpeg"
    if len(parts) == 1:
        parts[0].rename(target)
    else:
        subprocess.run(["lipo", "-create", "-output", str(target)] + [str(p) for p in parts], check=True)
        for p in parts:
            p.unlink()
    target.chmod(0o755)


def quickjs(resources, arches):
    # Upstream's prebuilt macOS binaries require macOS 26. Build both slices from the
    # same pinned sources (including the generated CLI files) with Apple's compiler.
    entry = TOOLS["quickjs-ng"]
    target = (resources / "bin" / "qjs").resolve()
    with tempfile.TemporaryDirectory() as tmp:
        unpack(fetch(entry["url"], entry["sha256"]), tmp)
        source = Path(tmp) / ("quickjs-" + entry["version"])
        shutil.copyfile(source / "LICENSE", resources / "QuickJS-LICENSE.txt")
        flags = [arg for arch in arches for arg in ("-arch", arch)]
        subprocess.run(["/usr/bin/clang", *flags, "-mmacosx-version-min=13.0", "-O3", "-DNDEBUG",
                        "-D_GNU_SOURCE", "-I.", "dtoa.c", "libregexp.c", "libunicode.c", "quickjs.c",
                        "quickjs-libc.c", "gen/repl.c", "gen/standalone.c", "qjs.c", "-o", str(target)],
                       cwd=source, check=True)
        subprocess.run(["/usr/bin/strip", "-x", str(target)], check=True)


# yt-dlp as a Python package starts in under a second. The standalone yt-dlp_macos unpacks itself
# on every run, which takes 8–10 seconds and trips the 15-second no-progress limit in save.py.
LAUNCHER = """#!/bin/sh
# Runs the yt-dlp in ../vendor with Grabbit's own Python. Made by scripts/fetch-tools.py.
here=$(cd "$(dirname "$0")/.." && pwd)
python="$here/python/$(uname -m)/bin/python3"
[ -x "$python" ] || exit 1
exec "$python" -IB -c 'import sys; sys.path.insert(0, sys.argv.pop(1)); from yt_dlp import main; sys.exit(main())' "$here/vendor" --no-js-runtimes --js-runtimes "quickjs:$here/bin/qjs" "$@"
"""


def ytdlp(resources):
    target = resources / "bin" / "yt-dlp"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(LAUNCHER)
    target.chmod(0o755)


def packages(resources, python_exe):
    vendor = resources / "vendor"
    shutil.rmtree(vendor, ignore_errors=True)
    wanted = {}
    for name in ("gallery-dl", "yt-dlp"):
        wanted.update({name + "==" + TOOLS[name]["version"]: TOOLS[name]["sha256"], **TOOLS[name]["extras"]})
    # Pure-Python wheels only, so one copy works on both processor types.
    subprocess.run([str(python_exe), "-I", "-m", "pip", "install", "--quiet", "--disable-pip-version-check",
                    "--no-compile", "--target", str(vendor), "--only-binary=:all:", "--platform", "any",
                    "--implementation", "py", "--python-version", "3.12", "--require-hashes", "-r", "/dev/stdin"],
                   input="".join(f"{package} --hash=sha256:{digest}\n" for package, digest in wanted.items()), text=True, check=True)
    for junk in ("bin", "share"):  # Scripts, man pages and shell completions.
        shutil.rmtree(vendor / junk, ignore_errors=True)


def compile_bytecode(resources, python_exe):
    """The app never writes into itself, so without bytecode every run compiles Python again.
    Unchecked, because copying the app changes the dates that ordinary bytecode is checked against.
    yt-dlp's extractors are left out to save space: it loads only the one a link needs."""
    def compile(*args):
        subprocess.run([str(python_exe), "-IB", "-m", "compileall", "-qq", "-f", "-j0",
                        "--invalidation-mode", "unchecked-hash", "-s", str(resources), *map(str, args)], check=True)

    compile("-x", "yt_dlp/extractor/(?!lazy_extractors|common|__init__)", resources / "vendor")
    # Python's own library is there as bytecode alone (-b puts it where the source was), which is 10 MB less. The one
    # that is running may be among them, so the sources go last.
    libraries = list(resources.glob("python/*/lib/python3.12"))
    compile("-b", *libraries)
    for source in [x for library in libraries for x in library.rglob("*.py")]:
        if source.with_suffix(".pyc").is_file():
            source.unlink()
    for library in libraries:  # What running pip left.
        for folder in list(library.rglob("__pycache__")):
            shutil.rmtree(folder)


def main():
    if len(sys.argv) < 3 or not set(sys.argv[2:]) <= {"arm64", "x86_64"}:
        sys.exit(__doc__)
    resources = Path(sys.argv[1])
    arches = sys.argv[2:]
    host = "arm64" if platform.machine() == "arm64" else "x86_64"
    exes = {arch: python(resources, arch) for arch in arches}
    # pip has to run on this Mac with Python 3.12. Apple's 3.9 refuses yt-dlp, so when building for
    # the other processor type, unpack this Mac's Python next to the build just to run pip.
    with tempfile.TemporaryDirectory(dir=resources.parent) as tmp:
        exe = exes.get(host) or python(Path(tmp), host)
        packages(resources, exe)
        compile_bytecode(resources, exe)
    ytdlp(resources)
    ffmpeg(resources, arches)
    quickjs(resources, arches)
    print("Tools ready in", resources)


if __name__ == "__main__":
    main()
