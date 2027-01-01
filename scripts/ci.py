#!/usr/bin/env python3
"""Runs the tests and the app build on GitHub's Macs, and keeps an eye on them. For .github/workflows/ci.yml.

Now and then one of the Macs freezes. Its run then counts as cancelled, whatever comes after, and GitHub sends a mail about it. So
each part is a run of its own, started from here (.github/workflows/mac.yml). One that fails or takes too long gets one more try,
on a new Mac. Only when that doesn't work either has this failed."""
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

REPO, COMMIT, BRANCH = (os.environ[f"GITHUB_{name}"] for name in ("REPOSITORY", "SHA", "REF_NAME"))
TICKET = f"{COMMIT[:7]}-{os.environ['GITHUB_RUN_ID']}-{os.environ['GITHUB_RUN_ATTEMPT']}"
MINUTES = float(os.environ.get("MINUTES") or 9)
TRIES = 2


def gh(*arguments):
    """What gh answers. GitHub itself is away for a moment now and then."""
    for pause in (3, 10, 30, None):
        done = subprocess.run(["gh", *arguments], capture_output=True, text=True)
        if done.returncode == 0:
            return done.stdout
        if pause is None:
            raise RuntimeError(f"gh {' '.join(arguments[:3])}: {done.stderr.strip()}")
        time.sleep(pause)


def find(title):
    """The newest run with this title, or None when it isn't there yet."""
    runs = json.loads(gh("run", "list", "--repo", REPO, "--workflow", "mac.yml", "--limit", "50", "--json", "databaseId,displayTitle,status,conclusion,url"))
    return next((run for run in runs if run["displayTitle"] == title), None)


def once(part, number):
    """How it went on one Mac, and the run."""
    ticket = f"{TICKET}-{number}"
    gh("workflow", "run", "mac.yml", "--repo", REPO, "--ref", BRANCH, "-f", f"part={part}", "-f", f"commit={COMMIT}", "-f", f"ticket={ticket}")
    began, run = time.monotonic(), None
    while time.monotonic() - began < MINUTES * 60:
        time.sleep(10)
        run = find(f"{part} ({ticket})") or run
        if run and run["status"] == "completed":
            print(f"{part}: {run['conclusion']} after {time.monotonic() - began:.0f} s, {run['url']}", flush=True)
            return run["conclusion"], run
    print(f"{part}: not done after {MINUTES:g} minutes, {run and run['url']}", flush=True)
    if run:
        # No answer is no harm. It stops by itself in the end.
        subprocess.run(["gh", "run", "cancel", str(run["databaseId"]), "--repo", REPO], capture_output=True)
    return "too slow", run


def check(part):
    for number in range(1, TRIES + 1):
        how, run = once(part, number)
        if how == "success":
            if number > 1:
                print(f"::warning::{part}: only the second Mac got through it", flush=True)
            return True
        if how == "failure":
            log = subprocess.run(["gh", "run", "view", str(run["databaseId"]), "--repo", REPO, "--log-failed"], capture_output=True, text=True).stdout
            print(f"::group::{part}: what went wrong\n" + "\n".join(log.splitlines()[-150:]) + "\n::endgroup::", flush=True)
    print(f"::error::{part}: {how} on both Macs. {run['url'] if run else ''}", flush=True)
    return False


if __name__ == "__main__":
    with ThreadPoolExecutor() as pool:
        sys.exit(0 if all(list(pool.map(check, ["tests", "app"]))) else 1)
