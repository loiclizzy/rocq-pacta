"""Libraries a project loads that are not installed, and how to get them.

Found before anything is compiled: every `From X Require m` and `Require X.m`
in the sources is looked up among the compiled files of the installed
libraries and the project's own modules. What is missing is then matched to
opam packages: first the project's own *.opam files, which name exact
packages and versions; then the `logpath:` tags of the opam repositories,
which say which logical path a package installs.

Installing changes the person's opam switch, which other projects share. So
an install is always previewed first (`opam install --dry-run`), and the
page offers to run it only when the plan installs new packages and changes
none that are already there. Anything else is shown with the command, for a
person to decide.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import time
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from .lint import strip_comments
from .toolchain import CommandLog, Project, ToolError, _rocq_where

# ------------------------------------------------- what the sources load

_FROM = re.compile(r"(?:^|\.\s)\s*From\s+([^\W\d][\w'.]*)\s+Require\s+(?:Import\s+|Export\s+)?(.*?)\.(?=\s|$)",
                   re.M | re.S)
_REQUIRE = re.compile(r"(?:^|\.\s)\s*Require\s+(?:Import\s+|Export\s+)?(.*?)\.(?=\s|$)", re.M | re.S)
_NAME = re.compile(r"^[^\W\d][\w']*(?:\.[^\W\d][\w']*)*$")
# Rocq 9 still accepts the old prefix; it stands for the two libraries that replaced it.
_OLD = {"Coq": ["Coq", "Stdlib", "Corelib"]}


def requirements(root: Path, project: Project) -> List[dict]:
    """Every library module the sources ask for: {prefix, name, files}."""
    found: Dict[Tuple[str, str], dict] = {}

    def note(prefix: str, name: str, file: str) -> None:
        entry = found.setdefault((prefix, name), {"prefix": prefix, "name": name, "files": []})
        if file not in entry["files"]:
            entry["files"].append(file)

    for file in project.files:
        code = strip_comments((root / file).read_text(encoding="utf-8", errors="replace"))
        for m in _FROM.finditer(code):
            for name in m.group(2).split():
                if _NAME.match(name):
                    note(m.group(1), name, file)
        for m in _REQUIRE.finditer(code):
            for name in m.group(1).split():
                if _NAME.match(name):
                    note("", name, file)
    return list(found.values())


# ------------------------------------------------------ what is installed


def installed_modules(log: CommandLog, where: Optional[Path] = None) -> set:
    """The logical name of every compiled file Rocq can load from outside the
    project: this Rocq's, or with `where`, the one installed there (another
    switch's lib/coq)."""
    other = where is not None
    where = where or _rocq_where(log)
    names: set = set()
    if where is None:
        return names
    places = [(where / "theories", "Corelib"), (where / "user-contrib", "")]
    for var in ("ROCQPATH", "COQPATH") if not other else ():
        places += [(Path(p), "") for p in os.environ.get(var, "").split(os.pathsep) if p]
    for base, prefix in places:
        if not base.is_dir():
            continue
        for folder, _dirs, files in os.walk(str(base)):
            rel = os.path.relpath(folder, str(base))
            parts = ([prefix] if prefix else []) + ([] if rel == "." else rel.split(os.sep))
            for leaf in files:
                if leaf.endswith(".vo"):
                    names.add(".".join(parts + [leaf[:-3]]))
    return names


def _satisfied(prefix: str, name: str, known: set) -> bool:
    if prefix:
        for p in _OLD.get(prefix, [prefix]):
            full = p + "." + name
            if full in known or any(k.startswith(p + ".") and k.endswith("." + name) for k in known):
                return True
        return False
    return name in known or any(k.endswith("." + name) for k in known)


def missing(root: Path, project: Project, log: CommandLog) -> List[dict]:
    """What the sources load and nothing provides, grouped by library."""
    known = installed_modules(log) | set(project.modules.values())
    groups: Dict[str, dict] = {}
    for r in requirements(root, project):
        if _satisfied(r["prefix"], r["name"], known):
            continue
        library = r["prefix"] or (r["name"].split(".")[0] if "." in r["name"] else r["name"])
        g = groups.setdefault(library, {"library": library, "modules": [], "files": []})
        g["modules"].append(r["name"])
        for f in r["files"]:
            if f not in g["files"]:
                g["files"].append(f)
    return sorted(groups.values(), key=lambda g: g["library"].lower())


# ------------------------------------------------------------------- opam

_PACKAGE = re.compile(r"^[a-z0-9][a-z0-9_+-]*$")
_TOOLCHAIN_PACKAGES = {"ocaml", "dune", "coq", "rocq-core", "coq-core", "rocq-prover", "rocq-runtime",
                       "ocamlfind", "conf-findutils"}


def opam_root() -> Path:
    return Path(os.environ.get("OPAMROOT") or Path.home() / ".opam")


def current_switch() -> Optional[str]:
    """The opam switch this process runs in, as `opam --switch=` takes it."""
    prefix = os.environ.get("OPAM_SWITCH_PREFIX")
    if not prefix:
        return None
    return Path(prefix).name if Path(prefix).parent == opam_root() else prefix


def _opam() -> Optional[str]:
    import shutil
    return shutil.which("opam")


def installed_packages(switch: str) -> Dict[str, str]:
    proc = subprocess.run(["opam", "list", "--installed", "--columns=name,version", "--switch=" + switch],
                          capture_output=True, text=True)
    out: Dict[str, str] = {}
    for line in proc.stdout.splitlines():
        if line.startswith("#") or not line.strip():
            continue
        parts = line.split()
        if len(parts) >= 2:
            out[parts[0]] = parts[1]
    return out


def _cache_dir() -> Path:
    from .places import cache_dir
    return cache_dir()


_TAG = re.compile(r'"logpath:([^"]+)"')


def logpath_index() -> Dict[str, List[str]]:
    """logical path -> the opam packages that install it, from every
    repository opam has. Read once and kept until a repository changes."""
    repos = opam_root() / "repo"
    if not repos.is_dir():
        return {}
    roots = sorted(p for p in repos.iterdir() if (p / "packages").is_dir())
    key = [[p.name, (p / "packages").stat().st_mtime_ns] for p in roots]
    cache = _cache_dir() / "opam-logpaths.json"
    try:
        held = json.loads(cache.read_text(encoding="utf-8"))
        if held.get("key") == key:
            return held["index"]
    except (OSError, ValueError, AttributeError):
        pass
    index: Dict[str, set] = {}
    for repo in roots:
        for package in (repo / "packages").iterdir():
            for version in package.iterdir() if package.is_dir() else []:
                try:
                    text = (version / "opam").read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                if "logpath:" not in text:
                    continue
                for path in _TAG.findall(text):
                    index.setdefault(path, set()).add(package.name)
    plain = {k: sorted(v) for k, v in index.items()}
    try:
        cache.parent.mkdir(parents=True, exist_ok=True)
        tmp = cache.with_suffix(".tmp")
        tmp.write_text(json.dumps({"key": key, "index": plain}), encoding="utf-8")
        os.replace(str(tmp), str(cache))
    except OSError:
        pass
    return plain


def packages_for(library: str, modules: List[str], index: Dict[str, List[str]]) -> List[str]:
    """Packages that install a library. A library made of parts (mathcomp:
    mathcomp.algebra, mathcomp.zify, ...) is matched by the part named in
    what was asked for (From mathcomp Require zify). When no part is named,
    nothing is guessed: some packages tag the whole family (an old
    real-closed says "mathcomp"), and installing one of them would not give
    the module asked for. A library with no parts is matched by its name."""
    parts = sorted(p for p in index if p.startswith(library + "."))
    found: List[str] = []
    if parts:
        # "zify" from From mathcomp Require zify; "algebra" from Require mathcomp.algebra.ssralg.
        wanted = {(m[len(library) + 1:] if m.startswith(library + ".") else m).split(".")[0] for m in modules}
        for path in parts:
            if path.split(".")[len(library.split(".")):][0] in wanted:
                found += index[path]
    else:
        found = list(index.get(library, []))
    # The same library under its old name (coq-…) and its new one (rocq-…): offer the new one.
    names = sorted(set(found))
    rocq = {n[len("rocq-"):] for n in names if n.startswith("rocq-")}
    return [n for n in names if not (n.startswith("coq-") and n[len("coq-"):] in rocq)]


_DEPENDS = re.compile(r"\bdepends\s*:\s*\[(.*?)\]\s*(?:\n[a-z-]+\s*:|\Z)", re.S)
_ENTRY = re.compile(r'"([^"]+)"\s*(\{[^}]*\})?')


def project_opam(root: Path, project: Optional[Project] = None) -> List[dict]:
    """The packages the project's own *.opam files say it depends on: in
    its folder, and in the folders its project file maps (a project that
    gathers others keeps their opam files with them)."""
    folders = [root]
    if project is not None:
        for _flag, directory, _name in project.mappings:
            folder = (root / directory).resolve()
            if folder not in folders and folder.is_dir():
                folders.append(folder)
    out = []
    for path in [p for folder in folders for p in sorted(folder.glob("*.opam"))]:
        text = path.read_text(encoding="utf-8", errors="replace")
        m = _DEPENDS.search(text)
        if not m:
            continue
        depends = [{"name": e.group(1), "constraint": (e.group(2) or "").strip("{} ").strip()}
                   for e in _ENTRY.finditer(m.group(1)) if _PACKAGE.match(e.group(1))]
        out.append({"file": os.path.relpath(str(path), str(root)), "depends": depends})
    return out


# ---- opam version constraints, enough to say whether this Rocq is the one asked for

def _split_version(v: str) -> List:
    parts = []
    for chunk in re.findall(r"\d+|[^\d]+", v):
        parts.append(int(chunk) if chunk.isdigit() else chunk)
    return parts


def compare_versions(a: str, b: str) -> int:
    """opam's order, near enough: numbers as numbers, '~' before anything."""
    def key(v: str):
        out = []
        for chunk in _split_version(v):
            if isinstance(chunk, int):
                out.append((1, chunk, ""))
            else:
                for ch in chunk:
                    out.append((0 if ch == "~" else 2, 0, ch))
        return out
    ka, kb = key(a), key(b)
    for x, y in zip(ka, kb):
        if x != y:
            return -1 if x < y else 1
    if len(ka) == len(kb):
        return 0
    rest = (ka if len(ka) > len(kb) else kb)[min(len(ka), len(kb))]
    sign = -1 if rest[0] == 0 else 1          # a trailing '~' sorts before the end
    return sign if len(ka) > len(kb) else -sign


def satisfies(version: str, constraint: str) -> Optional[bool]:
    """Whether a version meets an opam constraint such as
    `(>= "9.0" & < "9.1~") | = "dev"`. None when it cannot be read."""
    tokens = re.findall(r'\(|\)|&|\||>=|<=|!=|>|<|=|"[^"]*"|\S+', constraint)
    pos = 0

    def atom() -> bool:
        nonlocal pos
        if tokens[pos] == "(":
            pos += 1
            value = disj()
            if tokens[pos] != ")":
                raise ValueError
            pos += 1
            return value
        op, ver = tokens[pos], tokens[pos + 1]
        if op not in (">=", "<=", "!=", ">", "<", "=") or not ver.startswith('"'):
            raise ValueError
        pos += 2
        c = compare_versions(version, ver.strip('"'))
        return {">=": c >= 0, "<=": c <= 0, "!=": c != 0, ">": c > 0, "<": c < 0, "=": c == 0}[op]

    def conj() -> bool:
        nonlocal pos
        value = atom()
        while pos < len(tokens) and tokens[pos] == "&":
            pos += 1
            value = atom() and value
        return value

    def disj() -> bool:
        nonlocal pos
        value = conj()
        while pos < len(tokens) and tokens[pos] == "|":
            pos += 1
            value = conj() or value
        return value

    if not tokens:
        return True
    try:
        value = disj()
        return value if pos == len(tokens) else None
    except (ValueError, IndexError):
        return None


# ----------------------------------------------------------------- report


def check(root: Path, project: Project, log: Optional[CommandLog] = None) -> dict:
    """What is missing, which packages would provide it, and whether this
    switch's Rocq is the one the project asks for."""
    log = log or CommandLog()
    gaps = missing(root, project, log)
    switch = current_switch()
    have_opam = bool(_opam()) and switch is not None
    installed = installed_packages(switch) if have_opam else {}
    opam_files = project_opam(root, project)
    index = logpath_index() if gaps else {}

    declared = {d["name"]: d["constraint"] for f in opam_files for d in f["depends"]}
    toolchain = None
    for name in ("rocq-core", "coq-core", "coq"):
        if name in declared and name in installed and declared[name]:
            toolchain = {"package": name, "wanted": declared[name], "have": installed[name],
                         "ok": satisfies(installed[name], declared[name])}
            break

    suggested: List[str] = []
    for g in gaps:
        from_project = []
        for name in declared:
            if name in installed or name in _TOOLCHAIN_PACKAGES:
                continue
            paths = [p for p, pkgs in index.items() if name in pkgs]
            if any(p == g["library"] or p.startswith(g["library"] + ".") for p in paths):
                from_project.append(name)
        if from_project:
            g["packages"] = [{"name": n, "constraint": declared[n], "source": "project"} for n in from_project]
        else:
            g["packages"] = [{"name": n, "constraint": "", "source": "repository"}
                             for n in packages_for(g["library"], g["modules"], index) if n not in installed]
        for p in g["packages"]:
            if p["name"] not in suggested:
                suggested.append(p["name"])
    # What the project's opam files ask for that is not installed, even when no
    # source line points at it yet (a library loaded only by another library).
    for name, constraint in declared.items():
        if name not in installed and name not in _TOOLCHAIN_PACKAGES and name not in suggested and gaps:
            suggested.append(name)

    return {"missing": gaps, "suggested": suggested, "opam": have_opam, "switch": switch,
            "project_opam": opam_files, "toolchain": toolchain,
            "command": install_command(suggested, switch) if suggested else None}


def install_command(packages: List[str], switch: Optional[str]) -> str:
    argv = ["opam", "install"] + (["--switch=" + switch] if switch else []) + list(packages)
    return " ".join(shlex.quote(a) for a in argv)


def checked(packages: List[str]) -> List[str]:
    """Package names as opam takes them, and nothing else (no options)."""
    names = [str(p) for p in packages]
    if not names:
        raise ToolError("choose at least one package")
    bad = [n for n in names if not _PACKAGE.match(n)]
    if bad:
        raise ToolError("not an opam package name: %s" % ", ".join(bad))
    return names


def switch_stamp(switch: Optional[str]) -> tuple:
    """Changes whenever opam installs or removes anything in the switch:
    opam rewrites its switch-state file each time."""
    if not switch:
        return ()
    prefix = Path(switch) if os.sep in switch else opam_root() / switch
    out = []
    for leaf in ("switch-state", "install"):
        try:
            out.append((prefix / ".opam-switch" / leaf).stat().st_mtime_ns)
        except OSError:
            out.append(0)
    return tuple(out)


_ACTION = re.compile(r"^\s*-\s+(install|upgrade|downgrade|recompile|reinstall|remove)\s+(\S+)\s+(\S+)(?:\s+to\s+(\S+))?")


def plan(packages: List[str], switch: Optional[str]) -> dict:
    """What `opam install` would do, without doing it. `pure` when it only
    adds packages: nothing already installed is changed or removed."""
    names = checked(packages)
    if switch is None or not _opam():
        raise ToolError("opam is not available here: install the packages yourself")
    proc = subprocess.run(["opam", "install", "--dry-run", "-y", "--switch=" + switch] + names,
                          capture_output=True, text=True)
    text = proc.stdout + proc.stderr
    actions = []
    for line in text.splitlines():
        m = _ACTION.match(line)
        if m:
            kind, name, version, to = m.groups()
            actions.append({"kind": kind, "name": name, "version": version, "to": to})
    error = None
    if proc.returncode != 0:
        error = "\n".join(text.strip().splitlines()[-25:]) or "opam failed (exit %d)" % proc.returncode
    return {"packages": names, "actions": actions, "error": error,
            "pure": error is None and bool(actions) and all(a["kind"] == "install" for a in actions),
            "command": install_command(names, switch)}


def install(packages: List[str], switch: str, line: Callable[[str], None]) -> int:
    """Run the install, handing each line of opam's output to `line`."""
    names = checked(packages)
    proc = subprocess.Popen(["opam", "install", "-y", "--switch=" + switch] + names,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
    assert proc.stdout is not None
    for text in proc.stdout:
        line(text.rstrip("\n"))
    return proc.wait()


__all__ = ["requirements", "missing", "check", "plan", "install", "satisfies", "compare_versions",
           "packages_for", "project_opam", "current_switch", "logpath_index", "checked", "switch_stamp"]
