"""Daily read-only refresh; publishes a review queue, never CRM writes."""
import contextlib
import fcntl
import getpass
import os
from pathlib import Path
import sys
import tempfile

import candidate_report
import crm_snapshot
import proposal_queue
import scraper

ROOT = Path(__file__).resolve().parent
OUTPUTS = ("locations.json", "crm_snapshot.json", "candidates.json",
           "candidate_report.txt", "proposals.json")
def sync_dir(root):
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def build(token, root=ROOT):
    root = Path(root).resolve()
    previous = Path.cwd()
    old_mask = os.umask(0o077)
    try:
        with (root / ".daily.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with tempfile.TemporaryDirectory(prefix=".daily-", dir=root) as work:
                os.chdir(work)
                scraper.main()
                crm_snapshot.main(token)
                with open("candidate_report.txt", "w", encoding="utf-8") as report:
                    with contextlib.redirect_stdout(report):
                        candidate_report.main()
                proposal_queue.main(history_root=root)
                for name in OUTPUTS:
                    if not Path(name).is_file():
                        raise RuntimeError("Missing staged output: " + name)
                for name in OUTPUTS:
                    with open(name, "rb") as staged:
                        os.fsync(staged.fileno())
                marker = root / ".publishing"
                with marker.open("w", encoding="utf-8") as flag:
                    flag.write("publication in progress or interrupted\n")
                    flag.flush()
                    os.fsync(flag.fileno())
                sync_dir(root)
                for name in OUTPUTS:
                    os.replace(name, root / name)
                sync_dir(root)
                marker.unlink()
                sync_dir(root)
    finally:
        os.chdir(previous)
        os.umask(old_mask)

def main():
    token = os.environ.pop("BELLHAVEN_CRM_TOKEN", None)
    if token is None:
        if not sys.stdin.isatty():
            raise SystemExit("No token supplied; no data changed.")
        token = getpass.getpass("CRM token (hidden, not saved): ")
    if not token.strip():
        raise SystemExit("No token supplied; no data changed.")
    try:
        build(token)
    finally:
        token = None

if __name__ == "__main__":
    main()
