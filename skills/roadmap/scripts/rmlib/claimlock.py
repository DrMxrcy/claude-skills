"""Clone-local claim lock (plan 68).

Every read-modify-write of a plan file (claims, acceptance marks, waits,
rulings, follow-ups, slots, ...) runs under one exclusive lock in the git
common dir, shared by every checkout (worktree) of the clone, so a concurrent
writer can never erase a claim that was just granted. Clone-local only:
another clone or host is never excluded. Re-entrant per lock file within a
process. Lock order: this lock before rmlib/slots.py's own lock.

Layer: stdlib only.
"""
from __future__ import annotations
import contextlib
import functools
import hashlib
import subprocess
import tempfile
import threading
from pathlib import Path

_CLAIMS_LOCK_NAME = "roadmap-claims"
_CLAIMS_GUARD = threading.RLock()
_claims_depth: dict[str, int] = {}     # lock file path -> nesting depth


def _git_common_dir(root: Path) -> Path | None:
    """The clone's git common dir (shared by every worktree), or None."""
    try:
        out = subprocess.run(["git", "-C", str(root), "rev-parse", "--git-common-dir"],
                             capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    common = out.stdout.strip() if out.returncode == 0 else ""
    if not common:
        return None
    d = Path(common)
    return d if d.is_absolute() else (Path(root) / d)


def _claims_lock_path(root: Path) -> Path:
    """The claim lock file: in the git common dir; a temp-dir file keyed by the
    project path outside git. Inside a git checkout whose common dir cannot be
    found, refuse rather than fall back to a lock other worktrees would not share."""
    common = _git_common_dir(root)
    if common is not None:
        return (common / f"{_CLAIMS_LOCK_NAME}.lock").resolve()
    here = Path(root).resolve()
    if any((d / ".git").exists() for d in (here, *here.parents)):
        raise ValueError(f"cannot find the git common dir for {here} (git rev-parse "
                         f"--git-common-dir failed) — refusing to claim without the "
                         f"clone-wide claim lock")
    h = hashlib.md5(str(here).encode("utf-8")).hexdigest()[:12]
    return Path(tempfile.gettempdir()) / f"{_CLAIMS_LOCK_NAME}-{h}.lock"


@contextlib.contextmanager
def _flock(path: Path):
    with open(path, "a+b") as f:
        try:
            import fcntl
        except ImportError:  # Windows
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 1)
            try:
                yield
            finally:
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
            return
        fcntl.flock(f.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f.fileno(), fcntl.LOCK_UN)


@contextlib.contextmanager
def claims_locked(root: Path):
    """Hold the clone-local claim lock, re-entrant per lock file in this process
    (worktrees of one clone share a file, so nesting across them never deadlocks)."""
    key = str(_claims_lock_path(root))
    with _CLAIMS_GUARD:
        if _claims_depth.get(key):
            _claims_depth[key] += 1
            try:
                yield
            finally:
                _claims_depth[key] -= 1
            return
        with _flock(Path(key)):
            _claims_depth[key] = 1
            try:
                yield
            finally:
                _claims_depth.pop(key, None)


def _claims_lock_depth(root: Path | None = None) -> int:
    """Nesting depth of the claim lock for root (any claim lock when None)."""
    if root is None:
        return max(_claims_depth.values(), default=0)
    return _claims_depth.get(str(_claims_lock_path(root)), 0)


def under_claims_lock(fn):
    """Decorator: run fn(root, ...) holding claims_locked(root)."""
    @functools.wraps(fn)
    def wrapped(root, *args, **kwargs):
        with claims_locked(root):
            return fn(root, *args, **kwargs)
    return wrapped
