#!/usr/bin/env python3
"""Runs all the Python tests, several at a time, and never waits for one that hangs.

    python3 -I tests/run.py [how many at a time]

Each class gets a process of its own. One that is still at it after LIMIT seconds is stopped, and what it was doing is printed.
What failed or hung is tried once more, alone: a busy machine makes a test fail that has a second to do something. Passing the
second time is a warning, and failing twice is a failure."""
import os
import re
import signal
import subprocess
import sys
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

TESTS = Path(__file__).resolve().parent
LIMIT = 90
# Says where it stands, a little before it is stopped from here.
ONE = ("import faulthandler, sys, unittest; faulthandler.dump_traceback_later(int(sys.argv[2]), exit=True); "
       "sys.path.insert(0, sys.argv[1]); unittest.main(module=None, argv=['tests', '-v', *sys.argv[3:]])")


def classes():
    """The name of each class, and how many tests it has."""
    sys.path.insert(0, str(TESTS))
    found, left = {}, [unittest.defaultTestLoader.discover(str(TESTS))]
    while left:
        item = left.pop()
        if isinstance(item, unittest.TestSuite):
            left.extend(item)
        elif type(item).__module__.startswith("unittest"):
            sys.exit(f"Could not be read: {item}")  # A file that does not even start.
        else:
            name = f"{type(item).__module__}.{type(item).__qualname__}"
            found[name] = found.get(name, 0) + 1
    return found


def run(name, count):
    """Whether all of them passed, how long it took, and what was written."""
    began = time.monotonic()
    process = subprocess.Popen([sys.executable, "-I", "-B", "-c", ONE, str(TESTS), str(LIMIT), name], cwd=TESTS.parent, text=True, errors="replace",
                               stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)
    try:
        text, _ = process.communicate(timeout=LIMIT + 10)
    except subprocess.TimeoutExpired:
        text = ""
    finally:
        # Also what it started itself, which would keep the output open.
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
    if not text:
        try:
            text, _ = process.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            text = "It can't be stopped."
    ran = re.search(r"^Ran (\d+) tests? in", text, re.M)
    return process.returncode == 0 and bool(ran) and int(ran[1]) == count, time.monotonic() - began, text


def main():
    found = classes()
    began, bad = time.monotonic(), []
    # The ones with the most tests first, so none of them is left for the end.
    order = sorted(found, key=found.get, reverse=True)
    with ThreadPoolExecutor(int(sys.argv[1]) if len(sys.argv) > 1 else os.cpu_count() or 2) as pool:
        for name, (good, took, text) in zip(order, pool.map(lambda name: run(name, found[name]), order)):
            print(f"{'ok  ' if good else 'FAIL'} {took:5.1f} s  {name} ({found[name]})", flush=True)
            if not good:
                bad.append(name)
                print(text, flush=True)
    failed = []
    for name in bad:
        print(f"Once more, alone: {name}", flush=True)
        good, took, text = run(name, found[name])
        if good:
            print(f"::warning::{name} failed the first time, and passed alone", flush=True)
        else:
            failed.append(name)
            print(text, flush=True)
            print(f"::error::{name} failed twice", flush=True)
    print(f"{sum(found.values())} tests in {len(found)} classes, {time.monotonic() - began:.0f} s. " + (f"Failed: {', '.join(failed)}" if failed else "All passed."))
    # Not sys.exit: one that can't be stopped would be waited for.
    sys.stdout.flush()
    os._exit(1 if failed else 0)


if __name__ == "__main__":
    main()
