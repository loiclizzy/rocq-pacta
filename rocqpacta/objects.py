"""Compiled files shared by every build directory of a project.

Each directory the tool builds in (the analysis, the proof desk, the gate,
mutation testing, agent workspaces) needs the whole project compiled, and
none should compile what another already has. A file's build products are fully determined by what
build_incremental already hashes for it: its own text, the toolchain, the
installed libraries it can load, its module name, the load path and the
hashes of everything it requires. So products are kept here once, under that
hash, and copied into whichever directory needs them.

What may write here, and what may only read, is the caller's choice
(`writable`): directories an agent can write to only read, because an agent
could swap a file between the compiler finishing and the copy into the store.
Products are always copied, never linked, so that changing a copy cannot
change the store. `verify` does not use the store at all: its clean build
stays the check of record, and a bad object can at worst make an earlier,
incremental answer wrong, which `verify` then reports.
"""

from __future__ import annotations

import json
import os
import shutil
import time
import uuid
from pathlib import Path
from typing import Dict, Iterable, List, Optional

PRODUCTS = (".vo", ".vos", ".vok", ".glob")
_META = "meta.json"
_TIMES = "times.json"       # module -> seconds its last compilation took
_LAST = "last-build.json"   # what the last build of the analysis directory did
_SWEPT = "swept"            # when unused objects were last looked for
STATE_FILE = ".rocq-pacta-build.json"

KEEP_DAYS = 7               # an unused object is kept at least this long
ROOM = 3                    # sweep only when the store holds this many times what is in use
SWEEP_EVERY = 24 * 3600


def _stem(file: str) -> str:
    return file[:-2] if file.endswith(".v") else file


class Store:
    def __init__(self, path: Path, writable: bool = True):
        self.path = path
        self.writable = writable
        self._times: Optional[Dict[str, float]] = None

    @classmethod
    def for_project(cls, root: Path, writable: bool = True) -> "Store":
        from .places import trust_dir
        return cls(trust_dir(root) / "objects", writable)

    def _dir(self, key: str) -> Path:
        return self.path / key[:2] / key

    def has(self, key: str) -> bool:
        return (self._dir(key) / "vo").is_file()

    # ------------------------------------------------------------ objects

    def fetch(self, key: str, workdir: Path, file: str) -> bool:
        """Put the products stored under `key` next to `file` in `workdir`.
        False when there is no such object (it may have been swept meanwhile)."""
        folder = self._dir(key)
        stem = workdir / _stem(file)
        try:
            for ext in PRODUCTS:
                source = folder / ext[1:]
                target = stem.parent / (stem.name + ext)
                if source.is_file():
                    tmp = target.parent / (".%s.%s.tmp" % (target.name, uuid.uuid4().hex[:8]))
                    shutil.copyfile(str(source), str(tmp))
                    os.replace(str(tmp), str(target))
                elif target.exists():
                    target.unlink()
            os.utime(str(folder))        # in use: not to be swept
        except FileNotFoundError:
            return False
        return True

    def publish(self, key: str, workdir: Path, file: str, module: str, seconds: float) -> None:
        """Keep the products that were just compiled. Several processes may
        publish the same object at once: the first rename wins."""
        if not self.writable:
            return
        folder = self._dir(key)
        if folder.is_dir():
            return
        stem = workdir / _stem(file)
        tmp = self.path / "tmp" / uuid.uuid4().hex
        try:
            tmp.mkdir(parents=True)
            for ext in PRODUCTS:
                source = stem.parent / (stem.name + ext)
                if source.is_file():
                    shutil.copyfile(str(source), str(tmp / ext[1:]))
            if not (tmp / "vo").is_file():
                return
            (tmp / _META).write_text(json.dumps({"module": module, "seconds": round(seconds, 2),
                                                 "at": int(time.time())}), encoding="utf-8")
            folder.parent.mkdir(parents=True, exist_ok=True)
            os.rename(str(tmp), str(folder))
        except OSError:
            pass
        finally:
            shutil.rmtree(str(tmp), ignore_errors=True)

    # ------------------------------------------------------ compile times

    def times(self) -> Dict[str, float]:
        if self._times is None:
            try:
                self._times = json.loads((self.path / _TIMES).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                self._times = {}
        return self._times

    def record_times(self, measured: Dict[str, float]) -> None:
        """Remember how long each module took, to say how long a build will take."""
        if not measured or not self.writable:
            return
        try:
            current = json.loads((self.path / _TIMES).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            current = {}
        current.update({m: round(s, 2) for m, s in measured.items()})
        self._times = current
        self._write(_TIMES, current)

    def _write(self, name: str, data) -> None:
        try:
            self.path.mkdir(parents=True, exist_ok=True)
            tmp = self.path / (".%s.%s.tmp" % (name, uuid.uuid4().hex[:8]))
            tmp.write_text(json.dumps(data, sort_keys=True), encoding="utf-8")
            os.replace(str(tmp), str(self.path / name))
        except OSError:
            pass

    # ------------------------------------------------------------- report

    def record_build(self, summary: dict) -> None:
        self._write(_LAST, summary)

    def report(self) -> dict:
        """What the environment panel shows: size, and what the last build did."""
        count, size = 0, 0
        for folder in self._objects():
            count += 1
            size += _size(folder)
        try:
            last = json.loads((self.path / _LAST).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            last = None
        return {"objects": count, "bytes": size, "last": last}

    # -------------------------------------------------------------- sweep

    def _objects(self) -> Iterable[Path]:
        if not self.path.is_dir():
            return
        for shard in self.path.iterdir():
            if len(shard.name) == 2 and shard.is_dir():
                for folder in shard.iterdir():
                    if folder.is_dir():
                        yield folder

    def sweep(self, now: Optional[float] = None, force: bool = False) -> List[str]:
        """Drop objects that no build directory of the project refers to and
        that nothing has used for KEEP_DAYS, once the store has grown to ROOM
        times what is in use. Looked at once a day at most. Returns the keys
        dropped."""
        if not self.writable or not self.path.is_dir():
            return []
        now = time.time() if now is None else now
        stamp = self.path / _SWEPT
        if not force:
            try:
                if now - stamp.stat().st_mtime < SWEEP_EVERY:
                    return []
            except OSError:
                pass
        try:
            stamp.touch()
        except OSError:
            return []
        used = referenced(self.path.parent)
        total, in_use, idle = 0, 0, []
        for folder in self._objects():
            size = _size(folder)
            total += size
            if folder.name in used:
                in_use += size
            else:
                try:
                    age = now - folder.stat().st_mtime
                except OSError:
                    continue
                if age > KEEP_DAYS * 24 * 3600:
                    idle.append(folder)
        if total <= ROOM * max(in_use, 1):
            return []
        for folder in idle:
            shutil.rmtree(str(folder), ignore_errors=True)
        shutil.rmtree(str(self.path / "tmp"), ignore_errors=True)
        return [f.name for f in idle]


def _size(folder: Path) -> int:
    total = 0
    try:
        for f in folder.iterdir():
            total += f.stat().st_size
    except OSError:
        pass
    return total


def referenced(trust: Path) -> set:
    """Every object key that a build directory under .trust/ currently uses."""
    keys: set = set()
    if not trust.is_dir():
        return keys
    for folder, dirs, files in os.walk(str(trust)):
        if Path(folder) == trust:
            dirs[:] = [d for d in dirs if d not in ("objects", "cache")]
        if STATE_FILE in files:
            try:
                state = json.loads((Path(folder) / STATE_FILE).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            keys.update(v for k, v in state.items() if not k.startswith("//") and isinstance(v, str))
            dirs[:] = []    # a build tree holds no other build tree
    return keys
