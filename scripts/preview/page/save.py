"""The real save.py, as the app runs it when someone has picked, for the made-up sites of browser.mjs. Those are on this Mac, and
save.py stays away from that, so here it may go there and nowhere else. Reads what the app would send, and prints the answer.

    python3 -I -B save.py <port> < {page, title, links}

HOME is an empty folder.
"""
import importlib.util
import json
import sys
from pathlib import Path

spec = importlib.util.spec_from_file_location("save", Path(__file__).resolve().parents[3] / "save.py")
save = importlib.util.module_from_spec(spec)
spec.loader.exec_module(save)
if "grabbit-hylla" not in str(save.ROOT):
    sys.exit("needs a home folder of its own")
real, port = save.as_browser, sys.argv[1]
save.as_browser = lambda *links: real(*links) + ["--insecure", "--connect-to", f"::127.0.0.1:{port}"]
save.is_local = lambda host: not host.endswith(".example")
save.tell = lambda *said: None
print(json.dumps(save.main("page", sys.stdin.buffer.read())))
