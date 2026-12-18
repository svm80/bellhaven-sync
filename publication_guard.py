"""Guard queue consumers during an ongoing or interrupted refresh."""

import fcntl
from contextlib import contextmanager
from functools import wraps
from pathlib import Path


@contextmanager
def read_guard(root="."):
    root = Path(root)
    with (root / ".daily.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
        if (root / ".publishing").exists():
            raise OSError(
                "Refresh publication is incomplete; run a full successful refresh before review or apply"
            )
        yield


def guarded(function):
    @wraps(function)
    def run(*args, **kwargs):
        with read_guard():
            return function(*args, **kwargs)

    return run
