"""Stands in for save.py in scripts/check-engine.sh: prints progress like it, and stops on SIGTERM."""
import json
import os
import signal
import sys
import time


def stop(signum, frame):
    print(json.dumps({"ok": False, "message": "Stopped", "files": [], "reason": "stopped"}))
    sys.exit(0)


signal.signal(signal.SIGTERM, stop)
sys.stdin.read()
if sys.argv[1] == "progress":
    for line in ("GRABBIT-PROGRESS 0.0", "noise", "GRABBIT-PROGRESS 42.5", "GRABBIT-PROGRESS 100.0",
                 "GRABBIT-STAGE convert"):
        print(line, file=sys.stderr, flush=True)
        time.sleep(0.05)
    print("other output")
    print(json.dumps({"ok": True, "message": "Saved", "files": [], "reason": None, "account": "@someone"}))
elif sys.argv[1] == "login":
    print(json.dumps({"login": "not used" if os.environ.get("GRABBIT_NO_LOGIN") else "used"}))
else:
    while True:
        print("GRABBIT-PROGRESS 1.0", file=sys.stderr, flush=True)
        time.sleep(0.1)
