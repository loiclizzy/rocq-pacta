"""Where the tool keeps what it makes for a project.

A project that is set up (it has a trust.json) keeps it in its own .trust/:
sign-offs, proposals and the log are meant to be committed there, and builds
and caches sit beside them, ignored by git.

A project that is only being looked at (no trust.json) is left exactly as
it was found: opening someone else's repository to read it or to try a
proof must not leave a folder in it. Its builds, the proof desk's copy and
its log go to the person's cache folder instead, one folder per project.
When the project is set up, they are moved into its .trust/, so nothing has
to be compiled again.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
from pathlib import Path
from typing import List

POLICY = "trust.json"

# The folder that holds the tool: the git checkout, or, once installed with
# opam, <switch>/share/rocq-pacta. An installed copy is marked by `.installed`
# and is never written to: what the tool makes goes to the person's cache.
TOOL_ROOT = Path(__file__).resolve().parent.parent
INSTALLED = (TOOL_ROOT / ".installed").is_file()


def cache_dir() -> Path:
    """The person's cache folder for the tool. $ROCQ_PACTA_CACHE moves it."""
    custom = os.environ.get("ROCQ_PACTA_CACHE")
    if custom:
        return Path(custom)
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "rocq-pacta"


def example_dir() -> Path:
    """The example project to open. An installed copy hands out the person's
    own copy of it, made on first use, so that trying it writes nothing into
    the opam switch."""
    shipped = TOOL_ROOT / "example"
    if not INSTALLED or not (shipped / POLICY).is_file():
        return shipped
    copy = cache_dir() / "example"
    if not (copy / POLICY).is_file():
        shutil.copytree(str(shipped), str(copy), dirs_exist_ok=True)
    return copy


def configured(root: Path) -> bool:
    return (Path(root) / POLICY).is_file()


def outside(root: Path) -> Path:
    """The folder kept for a project that is not set up."""
    root = Path(root).resolve()
    name = re.sub(r"[^A-Za-z0-9._-]+", "-", root.name)[:40] or "project"
    return cache_dir() / "projects" / ("%s-%s" % (name, hashlib.sha256(str(root).encode()).hexdigest()[:16]))


def trust_dir(root: Path) -> Path:
    """Where this project's builds, caches and log are, as it stands now."""
    return Path(root) / ".trust" if configured(root) else outside(root)


def adopt(root: Path) -> List[str]:
    """Move what was kept outside a project into its .trust/, once it is set
    up. What is already there is left alone. Returns what was moved."""
    source = outside(root)
    if not source.is_dir():
        return []
    target = Path(root) / ".trust"
    target.mkdir(parents=True, exist_ok=True)
    moved = []
    for child in sorted(source.iterdir()):
        dest = target / child.name
        if dest.exists():
            continue
        shutil.move(str(child), str(dest))
        moved.append(child.name)
    shutil.rmtree(str(source), ignore_errors=True)
    return moved
