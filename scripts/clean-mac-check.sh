#!/bin/zsh -f
# Run after scripts/build-app.sh. For Intel under Rosetta, pass x86_64 as the first argument.
# Starts every bundled tool, without the network. LIVE=1 also saves a real picture and video. Only do
# that from build/Grabbit.app: a firewall such as LuLu asks again for every copy at a new path, and
# the connection hangs until someone answers.
# Uses the app's own interpreter, with no saved logins, updates, configuration or user tools.
set -euo pipefail
cd "${0:A:h}/.."
chip=${1:-$(uname -m)}
[[ $chip == arm64 || $chip == x86_64 ]] || { echo "Usage: $0 [arm64|x86_64] [path/to/Grabbit.app]" >&2; exit 2; }
app=${2:-$PWD/build/Grabbit.app}
res=${app:A}/Contents/Resources
python=$res/python/$chip/bin/python3
for exe in "$python" "$res"/bin/{yt-dlp,ffmpeg,qjs}; do
    [[ -x "$exe" && -f "$exe" ]] || { echo "FAIL  Missing $exe" >&2; exit 1; }
done

tmp=$(mktemp -d "${TMPDIR:-/tmp}/grabbit-check.XXXXXXXX")
trap 'rm -rf "$tmp"' EXIT
mkdir "$tmp/home" "$tmp/tmp"
cat > "$tmp/deny.sb" <<'SB'
(version 1)
(allow default)
(deny file-read* process-exec
    (subpath "/opt/homebrew") (subpath "/usr/local")
    (subpath "/Library/Developer") (subpath "/Applications/Xcode.app")
    (subpath (string-append (param "REAL_HOME") "/.local"))
    (subpath (string-append (param "REAL_HOME") "/.deno"))
    (subpath (string-append (param "REAL_HOME") "/.bun"))
    (subpath (string-append (param "REAL_HOME") "/.nvm")))
(deny process-exec (literal "/usr/bin/python3") (literal "/usr/bin/git"))
(deny file-write* (subpath (param "RESOURCES")))
(deny file-read* file-write* (subpath (string-append (param "REAL_HOME") "/Library/Application Support/Grabbit")))
SB

cd "$tmp"
/usr/bin/env -i HOME="$tmp/home" TMPDIR="$tmp/tmp" PATH=/usr/bin:/bin \
    /usr/bin/sandbox-exec -D "REAL_HOME=$HOME" -D "RESOURCES=$res" -f "$tmp/deny.sb" \
    "$python" -IBu - "$res" "$chip" "${LIVE:-0}" <<'PY'
import json
import platform
import subprocess
import sys
import time
from pathlib import Path

res = Path(sys.argv[1])
chip = sys.argv[2]
if platform.machine() != chip or Path.home().resolve() != Path.cwd() / "home":
    sys.exit("FAIL  Wrong architecture or home directory")
print(f"Clean Mac ({chip})")
sys.path.insert(0, str(res / "vendor"))
import certifi, gallery_dl, mutagen, requests, yt_dlp, yt_dlp_ejs
from yt_dlp_ejs.yt import solver
if not (solver.core() and solver.lib()):
    sys.exit("FAIL  Missing YouTube scripts")


def engine(mode, url=""):
    proc = subprocess.run([sys.executable, "-IB", str(res / "save.pyc"), mode],
                          input=url, text=True, capture_output=True, timeout=180, check=True)
    return json.loads(proc.stdout)


checks = engine("doctor")["checks"]
required = {"Python", "yt-dlp", "gallery-dl", "ffmpeg", "QuickJS-ng"}
for check in checks:
    if check["ok"]:
        required.discard(check["name"])
        print('ok   ', check["name"], check["detail"])
if required:
    sys.exit("FAIL  Missing or broken: " + ", ".join(sorted(required)))

if sys.argv[3] != "1":
    print("skip  Real downloads (run with LIVE=1)")
    sys.exit()
for url, ext in [("https://commons.wikimedia.org/wiki/File:Cat03.jpg", ".jpg"),
                 ("https://www.youtube.com/watch?v=jNQXAC9IVRw", ".mp4")]:
    start = time.monotonic()
    try:
        result = engine("url", url)
    except subprocess.TimeoutExpired:
        result = {"ok": False, "reason": "timeout"}
    if result["reason"] in ("timeout", "network"):
        print(f"BLOCKED  {url}  no connection: offline or stopped by a firewall such as LuLu. Not tested.")
        sys.exit(3)
    if not result["ok"] or len(result["files"]) != 1:
        sys.exit(f'FAIL  {url}  {result["message"]}')
    path = Path(result["files"][0]).resolve()
    if not path.is_relative_to(Path.home().resolve()) or path.suffix != ext or not path.stat().st_size:
        sys.exit(f"FAIL  Unexpected output: {path}")
    # Check real picture/video data. The YouTube clip must include audio and play as H.264.
    probe = subprocess.run([str(res / "bin/ffmpeg"), "-nostdin", "-hide_banner", "-i", str(path)],
                           text=True, capture_output=True).stderr
    if "Video: " not in probe or (ext == ".mp4" and ("Video: h264" not in probe or "Audio: " not in probe)):
        sys.exit(f"FAIL  Unreadable or incompatible media: {url}")
    print(f"ok    {url}  {path.stat().st_size} bytes  {time.monotonic() - start:.1f}s")
PY
