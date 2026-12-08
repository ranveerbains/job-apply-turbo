"""A small cross-platform lock file, so parallel agents never corrupt shared state.

The lock file holds "<pid>:<token>". A lock is taken over only when it is older
than `stale` seconds and its process is gone (or cannot be checked), and a
holder removes the lock only while it still holds its own token, so a slow
command never loses its lock to a waiter and never deletes another's.
"""

from __future__ import annotations

import os
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

from .errors import EnvError

HARD_STALE = 3600       # a lock this old is taken over even if its process still runs


def _alive(pid: int) -> bool | None:
    if os.name == "nt" or pid <= 0:      # os.kill(pid, 0) would kill the process on Windows
        return None
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return None
    return True


def _read(lock: Path) -> str:
    try:
        return lock.read_text(encoding="utf-8")
    except (FileNotFoundError, UnicodeDecodeError):
        return ""


def _stale(lock: Path, stale: float) -> bool:
    age = time.time() - lock.stat().st_mtime
    if age <= stale:
        return False
    pid = _read(lock).split(":", 1)[0]
    alive = _alive(int(pid)) if pid.isdigit() else None
    return alive is not True or age > max(stale, HARD_STALE)


@contextmanager
def locked(target, timeout: float = 60, stale: float = 300):
    lock = Path(str(target) + ".lock")
    lock.parent.mkdir(parents=True, exist_ok=True)
    token = f"{os.getpid()}:{uuid.uuid4().hex}"
    deadline = time.time() + timeout
    while True:
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            break
        except FileExistsError:
            try:
                if _stale(lock, stale):
                    lock.unlink()
                    continue
            except FileNotFoundError:
                continue
            if time.time() > deadline:
                raise EnvError(f"timed out waiting for {lock.name}")
            time.sleep(0.1)
    try:
        os.write(fd, token.encode())
        os.close(fd)
        yield
    finally:
        if _read(lock) == token:            # never remove a lock another process now holds
            try:
                lock.unlink()
            except FileNotFoundError:
                pass
