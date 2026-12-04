"""Append-only event log: who did what, in which session, in what order.

One JSON object per line in .trust/log/events.jsonl. Every entry carries the
SHA-256 of the previous line, so an edit or deletion in the middle of the file
breaks the chain. That makes tampering evident, not impossible: whoever can
rewrite the whole file can rebuild the chain, so anchor the last hash somewhere
the agent cannot write (a commit, CI) if that matters.
"""

from __future__ import annotations

import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
from typing import Iterator, List, Optional

LOG_FILE = ".trust/log/events.jsonl"
_GENESIS = "0" * 64


def clip(value, limit: int = 2000):
    """Bound the size of logged payloads; proof states and files can be large."""
    if isinstance(value, str):
        if len(value) <= limit:
            return value
        return value[:limit] + "... [%d more characters]" % (len(value) - limit)
    if isinstance(value, dict):
        return {k: clip(v, limit) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [clip(v, limit) for v in value]
    return value


def _last_line(handle) -> Optional[bytes]:
    handle.seek(0, os.SEEK_END)
    end = handle.tell()
    if end == 0:
        return None
    block = 4096
    data = b""
    pos = end
    while pos > 0:
        step = min(block, pos)
        pos -= step
        handle.seek(pos)
        data = handle.read(step) + data
        stripped = data.rstrip(b"\n")
        if b"\n" in stripped:
            return stripped.rsplit(b"\n", 1)[1]
    return data.rstrip(b"\n") or None


class EventLog:
    def __init__(self, root: Path):
        self.root = root

    @property
    def path(self) -> Path:
        """In the project once it is set up; until then, outside it (places.py)."""
        from .places import trust_dir
        return trust_dir(self.root) / "log" / "events.jsonl"

    def append(self, actor: str, event: str, data: Optional[dict] = None,
               session: Optional[str] = None) -> dict:
        """actor: 'agent', 'human' or 'system'."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(str(self.path), "a+b") as handle:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            try:
                last = _last_line(handle)
                seq, prev = 1, _GENESIS
                if last is not None:
                    prev = hashlib.sha256(last).hexdigest()
                    try:
                        seq = int(json.loads(last.decode("utf-8")).get("seq", 0)) + 1
                    except ValueError:
                        seq = 0  # a corrupt tail; verify() reports it
                now = datetime.datetime.now(datetime.timezone.utc)
                entry = {
                    "seq": seq,
                    "ts": now.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
                    "actor": actor,
                    "session": session,
                    "event": event,
                    "data": clip(data or {}),
                    "prev": prev,
                }
                line = json.dumps(entry, sort_keys=True, ensure_ascii=False,
                                  separators=(",", ":")).encode("utf-8")
                handle.seek(0, os.SEEK_END)
                handle.write(line + b"\n")
                handle.flush()
            finally:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        return entry

    def _lines(self) -> Iterator[bytes]:
        if not self.path.is_file():
            return
        with open(str(self.path), "rb") as handle:
            for raw in handle:
                raw = raw.rstrip(b"\n")
                if raw:
                    yield raw

    def entries(self) -> List[dict]:
        out = []
        for raw in self._lines():
            try:
                out.append(json.loads(raw.decode("utf-8")))
            except ValueError:
                out.append({"seq": None, "event": "<corrupt line>", "actor": "?", "data": {}})
        return out

    def verify(self) -> Optional[str]:
        """None if the chain is intact, else a description of the first break."""
        prev = _GENESIS
        expected = 1
        for number, raw in enumerate(self._lines(), start=1):
            try:
                entry = json.loads(raw.decode("utf-8"))
            except ValueError:
                return "line %d is not valid JSON" % number
            if entry.get("prev") != prev:
                return "line %d does not follow the line before it (an entry was edited or removed)" % number
            if entry.get("seq") != expected:
                return "line %d has sequence number %r, expected %d" % (number, entry.get("seq"), expected)
            prev = hashlib.sha256(raw).hexdigest()
            expected += 1
        return None

    def head(self) -> str:
        """Hash of the last entry: what to anchor outside the agent's reach."""
        last = None
        for raw in self._lines():
            last = raw
        return hashlib.sha256(last).hexdigest() if last else _GENESIS
