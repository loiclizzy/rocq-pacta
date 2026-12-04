"""What one review-desk server holds: at most one open project, and the way
to open another.

The page starts here when no project is open. A browser cannot hand a server
a folder (it gives pages file contents, never paths), so there are two ways
to say which one: type it, and this module completes what is typed the way a
shell does, listing the folders and Rocq sources under the deepest folder
that exists; or ask for the system's own folder chooser, which the server
can open because it runs on the person's machine.

Listing folder names is the one thing this module lets the page see outside
a project. It is behind the same key as everything else, it names folders and
.v files only, and it never reads a file.
"""

from __future__ import annotations

import datetime
import json
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path
from typing import Callable, List, Optional

from . import __version__, start
from .places import example_dir
from .policy import POLICY_FILE
from .toolchain import ToolError

_KEEP = 12          # recent projects remembered
_LISTED = 400       # entries shown for one folder


def config_dir() -> Path:
    """Where the tool keeps what is the person's and not a project's: the
    list of recent projects. $ROCQ_PACTA_HOME moves it (the tests do)."""
    custom = os.environ.get("ROCQ_PACTA_HOME")
    if custom:
        return Path(custom)
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return Path(base) / "rocq-pacta"


def tilde(path) -> str:
    """A path the way a person writes it."""
    text = str(path)
    home = os.path.expanduser("~")
    if text == home:
        return "~"
    return "~" + text[len(home):] if text.startswith(home + os.sep) else text


def _now() -> str:
    now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
    return now.isoformat().replace("+00:00", "Z")


def _mark(folder: str) -> Optional[str]:
    """What a folder is, from the two files that say so."""
    if os.path.isfile(os.path.join(folder, POLICY_FILE)):
        return "project"
    if os.path.isfile(os.path.join(folder, "_CoqProject")) or os.path.isfile(os.path.join(folder, "_RocqProject")):
        return "rocq"
    return None



def _example():
    """The example project, if the tool came with one."""
    try:
        path = example_dir()
    except OSError:
        return None
    return str(path) if (path / POLICY_FILE).is_file() else None

class Recent:
    """The projects opened lately, newest first."""

    def __init__(self):
        self.path = config_dir() / "recent.json"
        self._lock = threading.Lock()

    def _read(self) -> List[dict]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        rows = data.get("projects") if isinstance(data, dict) else None
        return [r for r in rows or [] if isinstance(r, dict) and isinstance(r.get("root"), str)]

    def add(self, root: Path, coqproject: Optional[str]) -> None:
        with self._lock:
            rows = [r for r in self._read() if r["root"] != str(root)]
            rows.insert(0, {"root": str(root), "coqproject": coqproject, "opened_at": _now()})
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                tmp = self.path.with_suffix(".tmp")
                tmp.write_text(json.dumps({"format": "rocq-pacta-recent/1", "projects": rows[:_KEEP]},
                                          indent=1) + "\n", encoding="utf-8")
                os.replace(str(tmp), str(self.path))
            except OSError:
                pass        # a list of conveniences must never stop a project from opening

    def view(self) -> List[dict]:
        out = []
        for row in self._read():
            root = Path(row["root"])
            if not root.is_dir():
                continue
            theorems = None
            try:
                policy = json.loads((root / POLICY_FILE).read_text(encoding="utf-8"))
                theorems = len(policy.get("theorems") or [])
            except (OSError, ValueError, AttributeError):
                pass
            out.append({"root": str(root), "show": tilde(root), "name": root.name,
                        "configured": theorems is not None, "theorems": theorems,
                        "opened_at": row.get("opened_at")})
        return out


class Desk:
    def __init__(self, make_app: Callable, editor: Optional[str] = None):
        self._make_app = make_app
        self.editor = editor
        self.app = None
        self.recent = Recent()
        self._lock = threading.Lock()
        self.started_in = Path.cwd()

    # ------------------------------------------------------------- opening

    def open(self, target: str, remember: bool = True) -> dict:
        """Open the project a path belongs to. Returns where it is and, when
        the path was a source file, which one."""
        if not (target or "").strip():
            raise ToolError("type the folder of a project, or a .v file")
        found = start.locate(Path(target.strip()))
        root = found["root"]
        with self._lock:
            same = self.app is not None and self.app.root == root
            if not same:
                fresh = self._make_app(root, self.editor,
                                       None if found["configured"] else found["coqproject"])
                old, self.app = self.app, fresh
                if old is not None:
                    old.prover.close()
            app = self.app
        app.refresh()
        if remember:
            self.recent.add(root, found["coqproject"])
        return {"root": str(root), "name": root.name, "configured": found["configured"],
                "file": found["file"]}

    def close(self) -> dict:
        with self._lock:
            old, self.app = self.app, None
        if old is not None:
            old.prover.close()
        return {"open": False}

    # ---------------------------------------------------------- start page

    def home(self) -> dict:
        app = self.app
        return {
            "version": __version__,
            "start": tilde(self.started_in) + "/",
            "example": _example(),
            "recent": self.recent.view(),
            "open": {"root": str(app.root), "name": app.root.name} if app is not None else None,
            "rocq": shutil.which("rocq") is not None,
            "chooser": chooser() is not None,
            "switches": [] if shutil.which("rocq") else start_switches(),
        }

    def browse(self, typed: str) -> dict:
        """Complete a path as it is being typed: the folders and Rocq sources
        of the deepest folder that exists, and what is left of the last word."""
        text = (typed or "").strip() or tilde(self.started_in) + "/"
        expanded = os.path.expanduser(text)
        if not os.path.isabs(expanded):
            expanded = os.path.join(str(self.started_in), expanded)
        if text.endswith(os.sep) or text in ("~", ".", ".."):
            base, rest = expanded, ""
        else:
            base, rest = os.path.split(expanded)
        base = os.path.normpath(base or os.sep)
        out = {"typed": text, "base": tilde(base).rstrip(os.sep) + os.sep, "rest": rest,
               "entries": [], "more": 0, "here": None, "error": None}
        if not os.path.isdir(base):
            out["error"] = "%s is not a folder" % tilde(base)
            return out
        out["here"] = {"path": base, "mark": _mark(base), "above": None}
        if out["here"]["mark"] is None:
            above = start.find_root(Path(base))
            if above is not None:
                out["here"]["above"] = tilde(above)
        try:
            names = sorted(os.listdir(base), key=str.lower)
        except OSError as exc:
            out["error"] = "cannot read %s: %s" % (tilde(base), exc.strerror or exc)
            return out
        folders, sources = [], []
        for name in names:
            if name.startswith(".") or name in ("_build", "_opam", "node_modules"):
                continue
            full = os.path.join(base, name)
            if os.path.isdir(full):
                folders.append({"name": name, "kind": "folder", "mark": _mark(full)})
            elif name.endswith(".v"):
                sources.append({"name": name, "kind": "file", "mark": None})
        entries = folders + sources
        out["more"] = max(0, len(entries) - _LISTED)
        out["entries"] = entries[:_LISTED]
        return out


def chooser() -> Optional[List[str]]:
    """The command that shows the system's folder chooser, or None where
    there is no screen to show it on (a server reached over ssh, a Linux box
    without a display or without zenity/kdialog). $ROCQ_PACTA_CHOOSER names
    another program: it gets the folder to start in and prints the chosen one."""
    custom = os.environ.get("ROCQ_PACTA_CHOOSER")
    if custom:
        return [custom]
    if os.environ.get("SSH_CONNECTION") or os.environ.get("SSH_TTY"):
        return None
    if sys.platform == "darwin" and shutil.which("osascript"):
        return ["osascript"]
    if sys.platform.startswith("linux") and (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        for tool in ("zenity", "kdialog"):
            if shutil.which(tool):
                return [tool]
    return None


_PROMPT = "Choose a Rocq project, or a folder inside one"


def choose_folder(begin: str) -> dict:
    """Show the system's folder chooser, starting in `begin`, and wait for
    the person. {"path": None} when they cancel."""
    command = chooser()
    if command is None:
        raise ToolError("there is no folder chooser here: type the path instead")
    start_in = os.path.expanduser(begin or "~")
    if not os.path.isdir(start_in):
        start_in = os.path.expanduser("~")
    tool = os.path.basename(command[0])
    if tool == "osascript":
        argv = ["osascript",
                "-e", "on run argv",
                "-e", "activate",
                "-e", 'set f to choose folder with prompt "%s" default location (POSIX file (item 1 of argv))' % _PROMPT,
                "-e", "return POSIX path of f",
                "-e", "end run", start_in]
    elif tool == "zenity":
        argv = ["zenity", "--file-selection", "--directory", "--title=" + _PROMPT,
                "--filename=" + start_in.rstrip(os.sep) + os.sep]
    elif tool == "kdialog":
        argv = ["kdialog", "--getexistingdirectory", start_in, "--title", _PROMPT]
    else:
        argv = command + [start_in]
    try:
        proc = subprocess.run(argv, capture_output=True, text=True)
    except OSError as exc:
        raise ToolError("the folder chooser could not be started: %s" % exc)
    chosen = proc.stdout.strip()
    if proc.returncode != 0 or not chosen:
        if tool == "osascript" and proc.returncode != 0 and "-128" not in proc.stderr:
            raise ToolError("the folder chooser failed: %s" % proc.stderr.strip())
        return {"path": None}
    chosen = os.path.normpath(chosen)
    if not os.path.isdir(chosen):
        raise ToolError("%s is not a folder" % chosen)
    above = start.find_root(Path(chosen)) if _mark(chosen) is None else None
    return {"path": chosen, "show": tilde(chosen), "mark": _mark(chosen),
            "above": tilde(above) if above is not None else None}


def start_switches() -> List[str]:
    """opam switches on this machine that have a rocq, for the hint the start
    page gives when rocq is not on the PATH. Read from the folder opam keeps
    them in; nothing is run."""
    home = Path(os.environ.get("OPAMROOT") or "~/.opam").expanduser()
    try:
        return sorted(d.name for d in home.iterdir() if (d / "bin" / "rocq").is_file())
    except OSError:
        return []
