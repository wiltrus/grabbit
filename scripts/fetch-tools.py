"""Puts the download tools into an app's Resources folder, as listed in scripts/tools.json.

Usage: python3 -I scripts/fetch-tools.py <Grabbit.app/Contents/Resources> <arch> [<arch> …]
       arch is arm64 or x86_64. Two arches make a universal app.

Downloads are cached in build/cache and checked against the SHA-256 in tools.json. Layout:
  python/<arch>/      Python for save.py, one per processor type
  bin/yt-dlp          a small launcher that runs vendor/yt_dlp with the Python above
  bin/qjs             QuickJS-ng for YouTube, built for the same macOS versions as Grabbit
  bin/ffmpeg          built from source with what Grabbit needs, universal when two arches are given
  vendor/             yt-dlp, gallery-dl and their dependencies, pure Python, works on both arches
"""
import hashlib
import http.client
import inspect
import json
import os
import platform
import re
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
        part = Path(f"{path}.{os.getpid()}.part")  # Another build can be fetching the same one.
        request = urllib.request.Request(url, headers={"User-Agent": "grabbit-build"})
        try:
            with urllib.request.urlopen(request, timeout=120) as response, open(part, "wb") as out:
                shutil.copyfileobj(response, out)
            digest = hashlib.sha256(part.read_bytes()).hexdigest()
            if digest != sha256:
                sys.exit(f"Checksum mismatch for {url}\n  expected {sha256}\n  got      {digest}\n"
                         "Run this again. If it says the same, what is there has changed.")
            part.rename(path)
        except (OSError, http.client.HTTPException) as error:
            sys.exit(f"Couldn't download {url}\n  {error}\nIs this Mac online? If the file has moved, find the same one "
                     f"elsewhere, and change url in scripts/tools.json. Its checksum has to stay.")
        finally:
            if part.exists():
                part.unlink()
    return path


def pip(python_exe, target, wanted, *more):
    """Installs these packages, given as {name==version: SHA-256}, and nothing else."""
    run = subprocess.run([str(python_exe), "-I", "-m", "pip", "install", "--quiet", "--disable-pip-version-check",
                          "--only-binary=:all:", "--require-hashes", "--target", str(target), *more, "-r", "/dev/stdin"],
                         input="".join(f"{package} --hash=sha256:{digest}\n" for package, digest in wanted.items()), text=True)
    if run.returncode:
        sys.exit("Couldn't install " + ", ".join(wanted) + "\npip says why above. Is this Mac online?")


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


# What Grabbit and yt-dlp use. ffmpeg's own readers of films and sounds all stay, since a site can send anything. Left out
# are the ones it borrows from others for the same formats, and nearly all that writes and changes films: a ready-made
# ffmpeg is three times as big. macOS has libxml2, for DASH.
FFMPEG = """--enable-gpl --enable-version3 --disable-autodetect --disable-doc --disable-debug --disable-ffplay --disable-ffprobe
--enable-videotoolbox --enable-zlib --enable-bzlib --enable-iconv --enable-libxml2 --enable-openssl --enable-libx264 --enable-libdav1d
--disable-encoders --enable-encoder=aac,alac,flac,pcm_s16le,pcm_s24le,png,mjpeg,rawvideo,wrapped_avframe,libx264,h264_videotoolbox,movtext,srt,subrip,webvtt,ass
--disable-filters --enable-filter=crop,scale,setsar,setdar,setparams,format,aformat,aresample,null,anull,trim,atrim,setpts,asetpts,transpose,hflip,vflip,rotate,fps,premultiply_dynamic
--disable-indevs --disable-outdevs"""
OPENSSL = """no-shared no-module no-tests no-docs no-apps no-legacy no-engine no-comp no-dtls no-srp no-psk no-idea no-camellia no-seed
no-aria no-sm2 no-sm3 no-sm4 no-gost no-cms no-ts no-ct no-ocsp no-quic"""


def build_ffmpeg(arch, python_exe):
    """Builds ffmpeg from the pinned sources, and keeps it in build/cache until one of them or how it is built changes.
    Takes a couple of minutes."""
    entry = TOOLS["ffmpeg"]
    made = CACHE / f"ffmpeg-{arch}-{hashlib.sha256((json.dumps(entry) + FFMPEG + OPENSSL + inspect.getsource(build_ffmpeg)).encode()).hexdigest()[:12]}"
    if made.exists():
        return made
    print(f"Building ffmpeg for {arch}", flush=True)
    intel, cpu = arch == "x86_64", {"arm64": "aarch64"}.get(arch, arch)
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp).resolve()
        out, src = tmp / "out", tmp / "src"
        (tmp / "bin").mkdir()
        src.mkdir()
        for part in [entry, *(x for name, x in entry["parts"].items() if name != "nasm" or intel)]:
            unpack(fetch(part["url"], part["sha256"]), src)
        folder = {path.name.split("-")[0]: path for path in src.iterdir()}
        pip(python_exe, tmp / "py", entry["build"], "--no-deps")
        # ffmpeg asks this where the libraries are. They are all in one place.
        (tmp / "bin/pkg-config").write_text(f"""#!/bin/sh
case "$*" in *--libs*) for x in "$@"; do case $x in *x264*) echo -lx264;; *dav1d*) echo -ldav1d;; *openssl*) echo -lssl -lcrypto;;
libxml*) echo -lxml2;; esac; done;; *--cflags*libxml*) echo "-I$(xcrun --show-sdk-path)/usr/include/libxml2";; esac
""")
        (tmp / "bin/pkg-config").chmod(0o755)
        flag = f"-arch {arch} -mmacosx-version-min=13.0"
        env = {"PATH": f"{tmp}/bin:{tmp}/py/bin:/usr/bin:/bin:/usr/sbin:/sbin", "HOME": str(tmp), "PYTHONPATH": str(tmp / "py")}

        def run(name, *commands):
            for command in commands:
                done = subprocess.run(command, cwd=folder[name], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
                if done.returncode:
                    # What went wrong with the compiler is only in a log, which goes with the folder.
                    logs = [log.read_bytes()[-3000:] for log in folder[name].rglob("config.log") if command[0] == "./configure"]
                    sys.exit(f"Building {name} failed:\n" + b"\n".join([*logs, done.stdout[-3000:]]).decode(errors="replace"))

        jobs = f"-j{max(2, (os.cpu_count() or 4) // 2)}"
        make, install = ["make", jobs], ["make", "install"]
        if intel:
            run("nasm", ["./configure", f"--prefix={tmp}"], make, install)
        (tmp / "cross").write_text(f"""[binaries]
c = ['clang', '-arch', '{arch}']
strip = 'strip'
[host_machine]
system = 'darwin'
cpu_family = '{cpu}'
cpu = '{cpu}'
endian = 'little'
""")
        run("x264", ["./configure", f"--prefix={out}", f"--host={cpu}-apple-darwin", "--enable-static", "--enable-pic", "--disable-cli", "--bit-depth=8",
                     "--chroma-format=420", "--disable-opencl", "--extra-cflags=" + flag, "--extra-asflags=" + ("" if intel else flag),
                     "--extra-ldflags=" + flag], make, install)
        meson = [str(python_exe), "-B", "-m", "mesonbuild.mesonmain"]
        run("dav1d", [*meson, "setup", "made", f"--prefix={out}", "--libdir=lib", "--default-library=static", "--buildtype=release", f"--cross-file={tmp}/cross",
                      "-Denable_tools=false", "-Denable_tests=false", "-Dc_args=" + flag, "-Dc_link_args=" + flag],
            [f"{tmp}/py/bin/ninja", jobs, "-C", "made", "install"])
        run("openssl", ["./Configure", f"darwin64-{arch}-cc", f"--prefix={out}", "--libdir=lib", "--openssldir=/etc/ssl", *OPENSSL.split(), "-mmacosx-version-min=13.0"],
            [*make, "build_libs"], ["make", "install_dev"])
        run("ffmpeg", ["./configure", f"--arch={cpu}", *(["--enable-cross-compile", "--target-os=darwin"] if platform.machine() != arch else []), "--cc=clang",
                       f"--extra-cflags={flag} -I{out}/include", f"--extra-ldflags={flag} -L{out}/lib -Wl,-dead_strip", "--extra-libs=-liconv", *FFMPEG.split()])
        # A name it doesn't know is only left out, without an error. And some filters it puts in on its own, when a film
        # needs them. Without one of those, only that film fails.
        has = (folder["ffmpeg"] / "config_components.h").read_text()
        own = re.findall(r'(?:conversion_filter\s*=|insert_filter\([^;"]*)\s*"(\w+)"', "".join(
            (folder["ffmpeg"] / file).read_text() for file in ("libavfilter/formats.c", "fftools/ffmpeg_filter.c")))
        for kind, more in ("encoder", []), ("filter", own):
            for name in re.search(rf"--enable-{kind}=(\S+)", FFMPEG)[1].split(",") + more:
                if f"#define CONFIG_{name.upper()}_{kind.upper()} 1\n" not in has:
                    sys.exit(f"ffmpeg would be without the {kind} {name}")
        run("ffmpeg", [*make, "ffmpeg"])
        CACHE.mkdir(parents=True, exist_ok=True)
        part = Path(f"{made}.{os.getpid()}.part")
        shutil.copy(folder["ffmpeg"] / "ffmpeg", part)
        part.rename(made)
    return made


def ffmpeg(resources, arches, python_exe):
    # ffprobe is left out on purpose: save.py and yt-dlp manage without.
    target = resources / "bin" / "ffmpeg"
    target.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["lipo", "-create", "-output", str(target)] + [str(build_ffmpeg(arch, python_exe)) for arch in arches], check=True)
    target.chmod(0o755)
    with open(resources / "FFmpeg-LICENSES.txt", "wb") as out:
        for name, file in ("dav1d", "COPYING"), ("openssl", "LICENSE.txt"):
            part = TOOLS["ffmpeg"]["parts"][name]
            with tarfile.open(fetch(part["url"], part["sha256"])) as tar:
                member = next(m for m in tar.getmembers() if m.name.split("/", 1)[1:] == [file])
                out.write(f"{name}\n\n".encode() + tar.extractfile(member).read() + b"\n\n")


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
    pip(python_exe, vendor, wanted, "--no-compile", "--platform", "any", "--implementation", "py", "--python-version", "3.12")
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
    # Python never keeps the bytecode of the file it is told to run, so the app runs this one. See engine in main.swift.
    subprocess.run([str(python_exe), "-IBc", "import py_compile, sys; py_compile.compile(sys.argv[1], sys.argv[1] + 'c', 'save.py', True, "
                    "invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH)", str(resources / "save.py")], check=True)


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
        ffmpeg(resources, arches, exe)
    ytdlp(resources)
    quickjs(resources, arches)
    print("Tools ready in", resources)


if __name__ == "__main__":
    main()
