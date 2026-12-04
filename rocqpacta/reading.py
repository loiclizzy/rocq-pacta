"""Reading marks: which definitions a reviewer has read.

A statement can rest on hundreds of definitions, and reading them takes days.
A mark says "I have read this", and it is tied to what was read: the kernel
form of the definition. Change the definition and the mark no longer applies;
change it back and it applies again. A definition shared by several theorems
is read once.

The marks are a reviewer's own bookkeeping, kept in this working copy and not
in git. They are not evidence and not part of a sign-off: the sign-off is
still the three confirmations and the hash. That is deliberate. A mark is
made with one click, and nothing can check that the click followed a reading.
"""

from __future__ import annotations

import datetime
import json
import os
import threading
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

from .closure import TrustBase
from .toolchain import ensure_gitignore, sha256_json

FILE = ".trust/reading.json"
_FORMAT = "rocq-pacta-reading/1"
# The roles a reviewer is asked to read as definitions. Assumptions have their
# own line on the sign-off card; trusted libraries are not read one by one.
ROLES = ("subject", "spec", "outside_spec")

_lock = threading.Lock()


def content(node: dict, mode: str) -> str:
    """What a mark is tied to: the kernel form a reviewer was shown. The role
    is left out on purpose, so that moving a module in or out of the spec does
    not ask anyone to read the same text again."""
    return sha256_json({"mode": mode, "type": node["type_canon"],
                        "body": node["body_canon"] if mode == "full" else None,
                        "flags": sorted(node["flags"])})


def contents(nodes: Dict[str, dict], bases: Dict[str, TrustBase]) -> Dict[str, Dict[str, str]]:
    """{definition: {mode: content}} for everything the audited theorems rest on."""
    out: Dict[str, Dict[str, str]] = {}
    for tb in bases.values():
        for item in tb.items.values():
            if item.role in ROLES and item.key in nodes:
                seen = out.setdefault(item.key, {})
                if item.mode not in seen:
                    seen[item.mode] = content(nodes[item.key], item.mode)
    return out


def load(root: Path) -> dict:
    path = root / FILE
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"format": _FORMAT, "read": {}}
    if data.get("format") != _FORMAT or not isinstance(data.get("read"), dict):
        return {"format": _FORMAT, "read": {}}
    return data


def stamp(root: Path) -> str:
    try:
        st = (root / FILE).stat()
        return "%d-%d" % (st.st_mtime_ns, st.st_size)
    except OSError:
        return "none"


def status(marks: dict, key: str, what: Optional[str]) -> Optional[dict]:
    """None: never read. "read": this very text was read. "changed": an
    earlier text of this definition was read, this one was not."""
    seen = marks["read"].get(key)
    if not seen or what is None:
        return None
    if what in seen:
        return {"state": "read", "at": seen[what]}
    return {"state": "changed", "at": max(seen.values())}


def progress(marks: dict, tb: TrustBase, known: Dict[str, Dict[str, str]]) -> dict:
    """How far a reviewer is with one theorem."""
    of = read = changed = left = 0
    for item in tb.items.values():
        if item.role not in ROLES:
            continue
        of += 1
        state = status(marks, item.key, known.get(item.key, {}).get(item.mode))
        if state and state["state"] == "read":
            read += 1
            continue
        if state:
            changed += 1
        left += len((item.text or "").strip().splitlines())
    return {"of": of, "read": read, "changed": changed, "lines_left": left}


def mark(root: Path, entries: Iterable[Tuple[str, str]], read: bool) -> dict:
    """Set or clear marks; returns the marks as they are afterwards. Clearing
    one forgets every text of that definition that was ever read."""
    now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
    at = now.isoformat().replace("+00:00", "Z")
    with _lock:
        data = load(root)
        for key, what in entries:
            if read:
                data["read"].setdefault(key, {})[what] = at
            else:
                data["read"].pop(key, None)
        path = root / FILE
        ensure_gitignore(root)      # before the file exists: it must never be committed by accident
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        os.replace(str(tmp), str(path))
    return data
