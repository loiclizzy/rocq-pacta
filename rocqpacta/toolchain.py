"""Everything that touches the Rocq toolchain: building from a clean copy of
the declared sources, running the checker, and running the dump plugin."""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .lint import lint_sources, strip_comments
from .objects import STATE_FILE, Store
from .places import INSTALLED, TOOL_ROOT, cache_dir
from .policy import MODULE, Policy

PLUGIN_DIR = TOOL_ROOT / "plugin"


class ToolError(Exception):
    """A failure the user has to act on: bad project, build error, ..."""


class LintError(ToolError):
    def __init__(self, lint: dict):
        self.lint = lint
        lines = ["refusing to compile: the sources contain commands that run foreign code "
                 "or reach outside the declared sources"]
        for e in lint["errors"]:
            lines.append("  %s:%d: %s (%s)" % (e["file"], e["line"], e["what"], e["why"]))
        super().__init__("\n".join(lines))


@dataclass
class CommandLog:
    entries: List[dict] = field(default_factory=list)

    def run(self, cmd, cwd=None, env=None, check=True,
            timeout: Optional[float] = None) -> subprocess.CompletedProcess:
        argv = [str(c) for c in cmd]
        start = time.time()
        try:
            proc = subprocess.run(argv, cwd=str(cwd) if cwd else None, env=env,
                                  capture_output=True, text=True, timeout=timeout)
        except FileNotFoundError:
            raise ToolError(
                "'%s' not found on PATH. Run inside your Rocq environment, e.g.\n"
                "  opam exec --switch=<switch> -- rocq-pacta ..." % argv[0])
        except subprocess.TimeoutExpired:
            # The child has been killed. 124 is what timeout(1) answers.
            proc = subprocess.CompletedProcess(argv, 124, "", "timed out after %d s" % timeout)
        self.entries.append({"cmd": argv, "rc": proc.returncode,
                             "seconds": round(time.time() - start, 2)})
        if check and proc.returncode != 0:
            raise ToolError("command failed (exit %d): %s\n%s%s" % (
                proc.returncode, " ".join(shlex.quote(a) for a in argv),
                proc.stdout, proc.stderr))
        return proc


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_json(obj) -> str:
    text = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return sha256_bytes(text.encode("utf-8"))


# ---------------------------------------------------------------- toolchain


def rocq_info(log: CommandLog) -> dict:
    banner = log.run(["rocq", "--version"]).stdout.strip()
    version = re.search(r"version (\S+)", banner)
    ocaml = re.search(r"OCaml (\S+)", banner)
    return {
        "rocq": version.group(1) if version else banner,
        "ocaml": ocaml.group(1) if ocaml else "unknown",
        "rocq_bin": shutil.which("rocq"),
        "banner": banner,
    }


def plugin_source_hash() -> str:
    h = hashlib.sha256()
    for f in sorted(PLUGIN_DIR.rglob("*")):
        rel = f.relative_to(PLUGIN_DIR)
        if f.is_file() and not any(part.startswith("_") for part in rel.parts):
            h.update(rel.as_posix().encode())
            h.update(f.read_bytes())
    return h.hexdigest()


def plugin_slug(info: dict) -> str:
    return re.sub(r"[^A-Za-z0-9.]+", "-", "rocq%s-ocaml%s" % (info["rocq"], info["ocaml"]))


def _plugin_builds(slug: str) -> List[Path]:
    """Where a build of the plugin for this toolchain may be, the one written
    to last. A checkout builds into its own _build/. An installed copy ships
    the build made for its switch, and builds for any other toolchain in the
    person's cache, never in the switch."""
    shipped = TOOL_ROOT / "_build" / ("plugin-" + slug)
    if not INSTALLED:
        return [shipped]
    return [shipped, cache_dir() / "plugin" / ("plugin-" + slug)]


def _plugin_lib(build_dir: Path) -> Path:
    return build_dir / "install" / "default" / "lib"


def _plugin_current(build_dir: Path, wanted: str) -> bool:
    try:
        stamp = (build_dir / "rocq-pacta.stamp").read_text().strip()
    except OSError:
        return False
    return stamp == wanted and (_plugin_lib(build_dir) / "rocq-pacta" / "META").is_file()


def plugin_ready(info: dict) -> bool:
    """Whether the plugin is built for this toolchain, so the first analysis
    will not have to."""
    wanted = plugin_source_hash()
    return any(_plugin_current(d, wanted) for d in _plugin_builds(plugin_slug(info)))


def ensure_plugin(log: CommandLog, info: dict) -> str:
    """Build the dump plugin for the current toolchain; return its OCAMLPATH entry."""
    wanted = plugin_source_hash()
    places = _plugin_builds(plugin_slug(info))
    for build_dir in places:
        if _plugin_current(build_dir, wanted):
            return str(_plugin_lib(build_dir))
    build_dir = places[-1]
    build_dir.parent.mkdir(parents=True, exist_ok=True)
    lib = _plugin_lib(build_dir)
    log.run(["dune", "build", "--root", PLUGIN_DIR, "--build-dir", build_dir, "@install"])
    if not (lib / "rocq-pacta" / "META").is_file():
        raise ToolError("plugin build produced no package in %s" % lib)
    (build_dir / "rocq-pacta.stamp").write_text(wanted + "\n")
    return str(lib)


# ------------------------------------------------------------------ project


@dataclass
class Project:
    root: Path
    coqproject: str
    mappings: List[Tuple[str, str, str]]  # (flag, directory, logical name)
    extra_args: List[str]
    files: List[str]                      # project-relative, posix style
    modules: Dict[str, str]               # file -> logical module name
    globbed: bool = False                 # a directory entry was expanded

    @property
    def load_args(self) -> List[str]:
        args: List[str] = []
        for flag, directory, name in self.mappings:
            args += [flag, directory, name]
        return args


def _inside(root: Path, base: str, rel: str, what: str) -> str:
    """`rel`, written relative to the directory `base` of the project file, as
    a path relative to the project root. Real projects keep several project
    files in subdirectories that refer to each other with '..'; that is fine
    as long as nothing leaves the root, symbolic links included."""
    if os.path.isabs(rel):
        raise ToolError("%s must be relative to the project: %s" % (what, rel))
    joined = Path(os.path.normpath(os.path.join(base, rel))).as_posix()
    if joined == ".." or joined.startswith("../"):
        raise ToolError("%s points outside the project, which is not supported: %s" % (what, rel))
    try:
        (root / joined).resolve().relative_to(root.resolve())
    except ValueError:
        raise ToolError("%s points outside the project, which is not supported: %s" % (what, rel))
    return joined


def parse_coqproject(root: Path, policy: Policy) -> Project:
    project_file = _inside(root, ".", policy.coqproject, "the project file")
    path = root / project_file
    if not path.is_file():
        raise ToolError("no %s in %s" % (policy.coqproject, root))
    base = Path(project_file).parent.as_posix()   # entries are relative to the file's directory
    tokens = shlex.split(path.read_text(encoding="utf-8"), comments=True)
    mappings: List[Tuple[str, str, str]] = []
    extra: List[str] = []
    files: List[str] = []
    globbed = False
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok in ("-Q", "-R"):
            if i + 2 >= len(tokens):
                raise ToolError("%s: %s needs a directory and a logical name" % (policy.coqproject, tok))
            directory, name = tokens[i + 1], tokens[i + 2]
            if name and not MODULE.match(name):
                raise ToolError("%s: '%s' is not a logical name" % (policy.coqproject, name))
            mappings.append((tok, _inside(root, base, directory, "load path"), name))
            i += 3
        elif tok == "-arg":
            if i + 1 >= len(tokens):
                raise ToolError("%s: -arg needs a value" % policy.coqproject)
            for arg in shlex.split(tokens[i + 1]):
                # Flags such as -type-in-type or -impredicative-set change the logic.
                if arg not in policy.allowed_rocq_args:
                    raise ToolError(
                        "%s passes '%s' to rocq, which the policy does not allow "
                        "(see allowed_rocq_args)" % (policy.coqproject, arg))
                extra.append(arg)
            i += 2
        elif tok.startswith("-"):
            raise ToolError("unsupported option in %s: %s" % (policy.coqproject, tok))
        else:
            entry = _inside(root, base, tok, "source entry")
            target = root / entry
            if target.is_dir():
                found = sorted(p.relative_to(root).as_posix() for p in target.rglob("*.v"))
                files.extend(found)
                globbed = True
            elif tok.endswith(".v"):
                if not target.is_file():
                    raise ToolError("%s lists a missing file: %s" % (policy.coqproject, tok))
                files.append(entry)
            else:
                raise ToolError("unsupported entry in %s: %s" % (policy.coqproject, tok))
            i += 1

    files = list(dict.fromkeys(files))
    if not files:
        raise ToolError("%s lists no .v files" % policy.coqproject)

    modules: Dict[str, str] = {}
    for f in files:
        best: Optional[Tuple[str, str]] = None
        for _, directory, name in mappings:
            prefix = "" if directory in (".", "") else directory.rstrip("/") + "/"
            if f.startswith(prefix) and (best is None or len(prefix) > len(best[0])):
                best = (prefix, name)
        if best is None:
            raise ToolError("%s is not under any -Q/-R directory" % f)
        parts = f[len(best[0]):-2].split("/")
        module = ".".join(([best[1]] if best[1] else []) + parts)
        if not MODULE.match(module):
            raise ToolError("cannot derive a module name for %s" % f)
        modules[f] = module
    return Project(root=root, coqproject=project_file, mappings=mappings,
                   extra_args=extra, files=files, modules=modules, globbed=globbed)


def read_sources(project: Project) -> Dict[str, bytes]:
    names = [project.coqproject] + project.files
    return {name: (project.root / name).read_bytes() for name in names}


def tree_hash(sources: Dict[str, bytes]) -> Tuple[Dict[str, str], str]:
    manifest = {name: sha256_bytes(data) for name, data in sorted(sources.items())}
    return manifest, sha256_json(manifest)


# -------------------------------------------------------------------- build


def _parse_deps(text: str, files: List[str]) -> Dict[str, List[str]]:
    known = set(files)
    deps: Dict[str, List[str]] = {f: [] for f in files}
    for line in text.splitlines():
        if ":" not in line:
            continue
        lhs, rhs = line.split(":", 1)
        targets = [t[:-1] for t in lhs.split() if t.endswith(".vo")]
        if not targets or targets[0] not in known:
            continue
        deps[targets[0]] = [d[:-1] for d in rhs.split() if d.endswith(".vo") and d[:-1] in known]
    return deps


def _topological(deps: Dict[str, List[str]]) -> List[str]:
    order: List[str] = []
    state: Dict[str, int] = {}

    def visit(node: str, trail: List[str]) -> None:
        if state.get(node) == 2:
            return
        if state.get(node) == 1:
            raise ToolError("circular dependency: %s" % " -> ".join(trail + [node]))
        state[node] = 1
        for dep in deps[node]:
            visit(dep, trail + [node])
        state[node] = 2
        order.append(node)

    for node in sorted(deps):
        visit(node, [])
    return order


def scan_dependencies(project: Project, workdir: Path, log: CommandLog) -> Dict[str, List[str]]:
    """Which project files each project file requires. Reads the sources only."""
    out = log.run(["rocq", "dep"] + project.load_args + project.files, cwd=workdir).stdout
    return _parse_deps(out, project.files)


def build(project: Project, workdir: Path, log: CommandLog) -> None:
    """The clean build of record: everything, in an empty directory, with no
    shared products."""
    built = build_incremental(project, workdir, log)
    if not built.ok:
        error = built.error
        raise ToolError("%s does not compile (line %s):\n%s" % (
            error["file"] or "the project", error["line"], error["message"]))


# ------------------------------------------------------ how many at once


_JOBS: Optional[int] = None
_SLOTS: Optional[threading.BoundedSemaphore] = None
_JOBS_LOCK = threading.Lock()
_GIB = 1 << 30
MEMORY_PER_JOB = 1.5 * _GIB     # measured on Prosa: every file peaks at 1.1-1.2 GB


def _physical_cores() -> int:
    if sys.platform == "darwin":
        try:
            out = subprocess.run(["sysctl", "-n", "hw.physicalcpu"], capture_output=True,
                                 text=True).stdout.strip()
            if out.isdigit():
                return int(out)
        except OSError:
            pass
    try:
        pairs = set()
        physical = core = None
        with open("/proc/cpuinfo") as handle:
            for line in handle:
                key, _, value = line.partition(":")
                key = key.strip()
                if key == "physical id":
                    physical = value.strip()
                elif key == "core id":
                    core = value.strip()
                    pairs.add((physical, core))
        if pairs:
            return len(pairs)
    except OSError:
        pass
    return max(1, (os.cpu_count() or 2) // 2)


def _available_memory() -> Optional[int]:
    if sys.platform == "darwin":
        try:
            out = subprocess.run(["vm_stat"], capture_output=True, text=True).stdout
        except OSError:
            return None
        size = re.search(r"page size of (\d+) bytes", out)
        pages = 0
        for name in ("Pages free", "Pages inactive", "Pages speculative"):
            m = re.search(r"%s:\s+(\d+)" % name, out)
            pages += int(m.group(1)) if m else 0
        return pages * int(size.group(1)) if size and pages else None
    try:
        with open("/proc/meminfo") as handle:
            for line in handle:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        pass
    return None


def default_jobs() -> int:
    """Half the physical cores, and no more than memory allows: a laptop
    stays usable while it builds."""
    n = max(1, _physical_cores() // 2)
    memory = _available_memory()
    if memory:
        n = min(n, max(1, int(memory // MEMORY_PER_JOB)))
    return n


def set_jobs(n: Optional[int]) -> None:
    """How many files may compile at once in this process, all builds and
    mutants together."""
    global _JOBS, _SLOTS
    with _JOBS_LOCK:
        if n is None:
            env = os.environ.get("ROCQ_PACTA_JOBS", "")
            n = int(env) if env.isdigit() and int(env) > 0 else default_jobs()
        _JOBS = max(1, n)
        _SLOTS = threading.BoundedSemaphore(_JOBS)


def jobs() -> int:
    if _JOBS is None:
        set_jobs(None)
    return _JOBS  # type: ignore[return-value]


def _slot() -> threading.BoundedSemaphore:
    jobs()
    return _SLOTS  # type: ignore[return-value]


# ------------------------------------------------- installed libraries


_FROM = re.compile(r"(?:^|\.\s)\s*From\s+([^\W\d][\w']*)", re.M)
_REQUIRE = re.compile(r"(?:^|\.\s)\s*Require\s+(?:Import\s+|Export\s+)?(.*?)\.(?:\s|$)", re.M | re.S)
_QUALIFIED = re.compile(r"([^\W\d][\w']*)\.[^\W\d][\w'.]*")
_OLD_NAMES = {"Coq": "Stdlib"}
_WHERE: Dict[str, Path] = {}


def imported_roots(text: str) -> List[str]:
    """The first part of every library name a source loads: From X Require ...,
    Require X.Y. Unqualified names are left out; they are the project's own
    or the standard library's."""
    code = strip_comments(text)
    roots = {m.group(1) for m in _FROM.finditer(code)}
    for m in _REQUIRE.finditer(code):
        roots.update(q.group(1) for q in _QUALIFIED.finditer(m.group(1)))
    return sorted({_OLD_NAMES.get(r, r) for r in roots})


def _rocq_where(log: CommandLog) -> Optional[Path]:
    which = shutil.which("rocq") or ""
    if which not in _WHERE:
        proc = log.run(["rocq", "-where"], check=False)
        _WHERE[which] = Path(proc.stdout.strip()) if proc.returncode == 0 else Path()
    found = _WHERE[which]
    return found if str(found) not in ("", ".") else None


def library_fingerprint(roots, log: CommandLog) -> str:
    """Size and time of every compiled file of the installed libraries the
    project loads. Upgrading one of them (mathcomp 2.6.0 to 2.6.1 under the
    same Rocq) changes this, so nothing compiled against the old one is
    reused. The standard library is always counted: its version is not tied
    to Rocq's."""
    where = _rocq_where(log)
    if where is None:
        return ""
    bases = [where / "user-contrib"]
    for var in ("ROCQPATH", "COQPATH"):
        bases += [Path(p) for p in os.environ.get(var, "").split(os.pathsep) if p]
    seen = []
    for root in sorted(set(roots) | {"Stdlib"}):
        for base in bases:
            folder = base / root
            if not folder.is_dir():
                continue
            for dirpath, _dirs, files in os.walk(str(folder)):
                for name in files:
                    if name.endswith(".vo"):
                        path = os.path.join(dirpath, name)
                        try:
                            st = os.stat(path)
                        except OSError:
                            continue
                        seen.append((os.path.relpath(path, str(base)), st.st_size, st.st_mtime_ns))
    return sha256_json(sorted(seen))


_ERROR = re.compile(
    r'File "(?P<file>[^"]+)", line (?P<line>\d+), characters \d+-\d+:\s*\n'
    r'(?P<message>(?:Error|Anomaly).*?)(?=\nFile "|\Z)', re.S)


def parse_error(output: str) -> dict:
    """First error in rocq's output, with its location when there is one."""
    m = _ERROR.search(output)
    if m is None:
        return {"file": None, "line": None, "message": output.strip()[-4000:]}
    name = m.group("file")
    return {"file": name[2:] if name.startswith("./") else name,
            "line": int(m.group("line")), "message": m.group("message").strip()}


@dataclass
class BuildResult:
    ok: bool
    compiled: List[str]
    error: Optional[dict] = None
    errors: List[dict] = field(default_factory=list)   # all of them, when asked to keep going
    reused: int = 0                                    # taken from the shared store


_BUILD_STATE = STATE_FILE
_TOOLCHAIN: Dict[str, str] = {}


def _toolchain_id(log: CommandLog) -> str:
    which = shutil.which("rocq") or ""
    if which not in _TOOLCHAIN:
        _TOOLCHAIN[which] = rocq_info(log)["banner"]
    return _TOOLCHAIN[which]


def file_stamp(path: Path) -> tuple:
    st = os.stat(str(path))
    return (st.st_mtime_ns, st.st_size, st.st_ino)


def build_incremental(project: Project, workdir: Path, log: CommandLog,
                      targets: Optional[List[str]] = None,
                      skip: Optional[set] = None,
                      stamps: Optional[dict] = None,
                      limit: Optional[float] = None,
                      keep_going: bool = False,
                      progress=None,
                      store: Optional[Store] = None) -> BuildResult:
    """Compile in place, skipping files whose source and dependencies are
    unchanged. For an agent's edit-check loop only: anything that decides
    trust goes through analyze(), which starts from an empty directory.

    Every file is identified by a hash of its text, the toolchain, the
    installed libraries the project loads, its module name, the load path
    and the hashes of the files it requires. With a `store`, a file whose
    hash is there is copied in instead of compiled, and (if the store is
    writable) what is compiled is put there for the next directory.

    Files are compiled in parallel, as many at once as the process-wide
    pool allows (set_jobs). When one fails, nothing new is started; what is
    already compiling finishes and is kept.

    `stamps` is a caller-owned cache {file: (stamp, hash)}: with it, a file
    whose size, time and inode are unchanged is not read again. Only the proof
    desk passes one; it asks many times a minute and decides nothing.

    `limit` is the time in seconds one file may take; a file that takes longer
    is reported as an error with "timeout" set. With `keep_going`, a file that
    fails only stops what depends on it, and every failure is reported.

    `progress(phase, done, of, file, running=[...], eta=seconds or None)` is
    called as files start and finish: someone watching a first build wants
    to know it is moving, and for how long it will."""
    started = time.time()
    state_path = workdir / _BUILD_STATE
    try:
        state = json.loads(state_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}

    # The dependency scan is the slow part of a no-op build; its answer only
    # changes when a source does.
    def digest(f: str) -> str:
        if stamps is None:
            return sha256_bytes((workdir / f).read_bytes())
        stamp = file_stamp(workdir / f)
        hit = stamps.get(f)
        if hit is None or hit[0] != stamp:
            hit = stamps[f] = (stamp, sha256_bytes((workdir / f).read_bytes()))
        return hit[1]

    sources = {f: digest(f) for f in project.files}
    toolchain = _toolchain_id(log)  # a new Rocq cannot read the old one's .vo files
    scan_key = sha256_json([sources, project.load_args])
    scan = state.get("//deps")
    if isinstance(scan, dict) and scan.get("key") == scan_key:
        deps = scan["deps"]
    else:
        deps = scan_dependencies(project, workdir, log)
        state["//deps"] = {"key": scan_key, "deps": deps}

    # Which installed libraries the sources load, read again only for files
    # whose text changed.
    known_roots = state.get("//roots") if isinstance(state.get("//roots"), dict) else {}
    roots_now: Dict[str, list] = {}
    for f in project.files:
        hit = known_roots.get(f)
        if not (isinstance(hit, list) and len(hit) == 2 and hit[0] == sources[f]):
            text = (workdir / f).read_text(encoding="utf-8", errors="replace")
            hit = [sources[f], imported_roots(text)]
        roots_now[f] = hit
    state["//roots"] = roots_now
    libraries = library_fingerprint({r for _, rs in roots_now.values() for r in rs}, log)

    order = _topological(deps)
    if targets is not None:
        wanted = set()
        stack = list(targets)
        while stack:
            f = stack.pop()
            if f not in wanted:
                wanted.add(f)
                stack.extend(deps[f])
        order = [f for f in order if f in wanted]

    def save() -> None:
        state_path.write_text(json.dumps(state, sort_keys=True), encoding="utf-8")

    # A file is up to date when its own text and everything below it are.
    inputs: Dict[str, str] = {}
    for f in order:
        inputs[f] = sha256_json([sources[f], toolchain,
                                 sorted(inputs[d] for d in deps[f]),
                                 project.load_args, project.extra_args,
                                 project.modules[f], libraries])

    # What is up to date stays; what the store has is copied in; the rest
    # is compiled.
    todo: List[str] = []
    reused = 0
    for f in order:
        if skip and f in skip:
            continue
        if state.get(f) == inputs[f] and (workdir / (f[:-2] + ".vo")).is_file():
            continue
        if store is not None and store.has(inputs[f]) and store.fetch(inputs[f], workdir, f):
            state[f] = inputs[f]
            reused += 1
            continue
        state.pop(f, None)
        todo.append(f)

    compiled: List[str] = []
    failed: set = set()
    errors: List[dict] = []
    measured: Dict[str, float] = {}
    width = max(1, jobs())
    times = store.times() if store is not None else {}

    def compile_one(f: str):
        with _slot():
            began = time.time()
            proc = log.run(["rocq", "compile", "-q"] + project.load_args + project.extra_args + [f],
                           cwd=workdir, check=False, timeout=limit)
            seconds = time.time() - began
        if proc.returncode != 0:
            if limit is not None and proc.returncode == 124 and not proc.stdout:
                error = {"file": f, "line": None, "timeout": True, "message": proc.stderr}
            else:
                error = parse_error(proc.stdout + proc.stderr)
                if error["file"] is None:
                    error["file"] = f
            return False, error, seconds
        if store is not None:
            store.publish(inputs[f], workdir, f, project.modules[f], seconds)
        return True, None, seconds

    def time_left(unfinished: set) -> Optional[int]:
        """Once a tenth is done, from the pace so far: it already counts the
        waits that dependencies impose on parallel work. Before that, from
        what each file took last time; None when too little is known."""
        if not todo:
            return None
        finished = len(todo) - len(unfinished)
        if finished and finished >= max(5, len(todo) // 10):
            return int(round((time.time() - compile_started) / finished * len(unfinished)))
        known = [times[project.modules[f]] for f in todo if project.modules[f] in times]
        if len(known) < 0.8 * len(todo):
            return None
        typical = sum(known) / len(known)
        left = sum(times.get(project.modules[f], typical) for f in unfinished)
        return int(round(left / max(1, min(width, len(unfinished))))) if unfinished else 0

    unfinished = set(todo)
    compile_started = time.time()
    queued = list(todo)                 # in dependency order
    running: Dict[object, str] = {}
    stop = False

    def report() -> None:
        if progress is not None and todo:
            names = sorted(running.values())
            progress("compile", len(todo) - len(unfinished), len(todo),
                     names[0] if names else None, running=names, eta=time_left(unfinished))

    if todo:
        with ThreadPoolExecutor(max_workers=width) as pool:
            while queued or running:
                if stop:
                    queued = []
                still: List[str] = []
                for f in queued:
                    if any(d in failed for d in deps[f]):
                        failed.add(f)
                        unfinished.discard(f)
                        continue
                    if len(running) >= width or any(d in unfinished for d in deps[f]):
                        still.append(f)
                        continue
                    running[pool.submit(compile_one, f)] = f
                queued = still
                report()
                if not running:
                    break       # nothing can start: what is left waits on a failure
                done, _ = wait(list(running), return_when=FIRST_COMPLETED)
                for future in done:
                    f = running.pop(future)
                    ok, error, seconds = future.result()
                    unfinished.discard(f)
                    if ok:
                        state[f] = inputs[f]
                        compiled.append(f)
                        measured[project.modules[f]] = seconds
                    else:
                        failed.add(f)
                        errors.append(error)
                        if not keep_going:
                            stop = True
                report()
    save()
    if store is not None and store.writable:
        store.record_times(measured)
        if compiled or reused:
            try:
                where = workdir.resolve().relative_to(store.path.parent.resolve()).as_posix()
            except ValueError:
                where = workdir.name
            store.record_build({"where": where, "compiled": len(compiled), "reused": reused,
                                "files": len(order), "seconds": round(time.time() - started, 1),
                                "jobs": width, "at": int(time.time())})
        if compiled:
            store.sweep()
    if errors:
        return BuildResult(False, compiled, errors[0], errors, reused)
    return BuildResult(True, compiled, reused=reused)


def run_rocqchk(project: Project, workdir: Path, log: CommandLog) -> dict:
    args: List[str] = []
    for _, directory, name in project.mappings:
        args += ["-Q", directory, name]
    modules = sorted(project.modules.values())
    proc = log.run(["rocqchk", "-silent", "-o"] + args + modules, cwd=workdir, check=False)
    return {"ok": proc.returncode == 0, "output": (proc.stdout + proc.stderr).strip()}


def _module_of(theorem: str, project: Project) -> str:
    candidates = [m for m in project.modules.values() if theorem.startswith(m + ".")]
    if not candidates:
        raise ToolError("theorem %s is not in a module of this project" % theorem)
    return max(candidates, key=len)


_IMPORTS = re.compile(
    r"^(?:#\[[^\]]*\]\s*)*(?:(?:Local|Global)\s+)?"
    r"(?:(?:From\s+\S+\s+)?Require\s+(?:Import|Export)\b|(?:Import|Export)\s"
    r"|Open\s+Scope\s|(?:Set|Unset)\s+Printing\s)", re.S)
_IMPORTED = re.compile(r"^(?:#\[[^\]]*\]\s*)*(?:(?:Local|Global)\s+)?(?:Import|Export)\s+(.*)\.$", re.S)


def reading_context(paths: List[Path]) -> List[str]:
    """The sentences that set up how these files read their own statements:
    their top-level imports, opened scopes and printing options, in order.
    Imports of modules a file defines itself are left out: outside the file
    they would name nothing."""
    from .sentences import scopes, split_sentences
    out: List[str] = []
    for path in paths:
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue
        found = split_sentences(text)
        inner = set(re.findall(r"(?m)^\s*Module\s+(?:Type\s+)?(?:(?:Import|Export)\s+)?([^\W\d][\w']*)", text))
        for sentence, open_ in zip(found, scopes(found)):
            if open_:
                continue
            line = " ".join(sentence.text.split())
            if not _IMPORTS.match(line):
                continue
            named = _IMPORTED.match(line)
            if named and any(n.split(".")[0] in inner for n in named.group(1).split()):
                continue
            if line not in out:
                out.append(line)
    return out


def run_dump(project: Project, workdir: Path, scratch: Path, theorems: List[str],
             ocamlpath: str, log: CommandLog) -> dict:
    """Ask the kernel about the theorems. The second pass prints with
    'Printing All' so reviewers can see through notations and implicits."""
    out = scratch / "dump.json"
    out_explicit = scratch / "dump-explicit.json"
    driver = scratch / "TrustDriver.v"

    def quoted(p: Path) -> str:
        return '"%s"' % str(p).replace('"', '""')

    names = " ".join(theorems)
    out_graph = scratch / "graph.json"
    # The project's own namespaces: what "what is this lemma for" is asked about.
    own = sorted({m.split(".")[0] for m in project.modules.values()})
    homes = sorted({_module_of(t, project) for t in theorems})
    tail = ["Trust Dump %s %s ." % (quoted(out), names),
            'Trust Graph %s "%s" %s .' % (quoted(out_graph), ",".join(own), names),
            "Set Printing All.",
            "Trust Dump %s %s ." % (quoted(out_explicit), names)]
    env = dict(os.environ)
    env["OCAMLPATH"] = ocamlpath + (os.pathsep + env["OCAMLPATH"] if env.get("OCAMLPATH") else "")
    argv = ["rocq", "compile", "-q"] + project.load_args + project.extra_args + [driver]
    # Statements are printed the way their own file reads them: with the
    # notations, scopes and coercions it imports ("a + 1 <= b", not
    # "is_true (leq (addn a 1) b)"). What is hashed does not depend on
    # printing, so this changes what a person reads and nothing else. If
    # replaying the imports fails, the statements are printed plainly.
    files = {m: f for f, m in project.modules.items()}
    header = reading_context([workdir / files[m] for m in homes if m in files])
    plain = ['Declare ML Module "rocq-pacta.plugin".'] + ["Require %s." % m for m in homes]
    tries = [plain]
    readable = plain + header + ["Import %s." % m for m in homes]
    if readable != plain:
        tries.insert(0, readable)
    for i, lines in enumerate(tries):
        driver.write_text("\n".join(lines + tail) + "\n", encoding="utf-8")
        if i + 1 < len(tries):
            if log.run(argv, cwd=workdir, env=env, check=False).returncode == 0:
                break
        else:
            log.run(argv, cwd=workdir, env=env)

    dump = json.loads(out.read_text(encoding="utf-8"))
    explicit = json.loads(out_explicit.read_text(encoding="utf-8"))
    for key, node in dump["nodes"].items():
        other = explicit["nodes"].get(key, {})
        node["pretty_full_explicit"] = other.get("pretty_full")
        node["pretty_type_explicit"] = other.get("pretty_type")
    # The statement taken apart, as printed with nothing hidden: what the
    # page shows when someone asks to see every notation expanded.
    expanded = {r.get("request"): r.get("parts") for r in explicit.get("roots", [])}
    for root in dump.get("roots", []):
        if expanded.get(root.get("request")):
            root["parts_explicit"] = expanded[root["request"]]
    dump["graph"] = json.loads(out_graph.read_text(encoding="utf-8"))
    return dump


# ----------------------------------------------------------------- analysis


@dataclass
class Analysis:
    info: dict
    project: Project
    manifest: Dict[str, str]
    tree_hash: str
    lint: dict
    dump: dict
    rocqchk: Optional[dict]
    log: CommandLog
    cached: bool


def ensure_gitignore(root: Path) -> None:
    """Sign-offs, proposals, the event log and the answers given to cases are
    tracked; caches, builds, agent workspaces and a reviewer's own reading
    marks are not."""
    from .places import configured
    if not configured(root):
        return      # a project that is not set up gets nothing written into it
    ignore = root / ".trust" / ".gitignore"
    ignore.parent.mkdir(parents=True, exist_ok=True)
    have = ignore.read_text().splitlines() if ignore.exists() else []
    missing = [line for line in ("cache/", "workspaces/", "prove/", "build/", "gate/", "mutate/",
                                 "cases-run/", "objects/", "reading.json")
               if line not in have]
    if missing:
        ignore.write_text("\n".join(have + missing) + "\n")


def _cache_path(root: Path, key: str) -> Path:
    from .places import trust_dir
    return trust_dir(root) / "cache" / (key + ".json")


def _product_of(rel: str) -> Optional[str]:
    """The source a build product belongs to: a/B.vo -> a/B.v, a/.B.aux -> a/B.v."""
    folder, _, name = rel.rpartition("/")
    prefix = folder + "/" if folder else ""
    for suffix in (".vo", ".vok", ".vos", ".glob"):
        if name.endswith(suffix):
            return prefix + name[:-len(suffix)] + ".v"
    if name.startswith(".") and name.endswith(".aux"):
        return prefix + name[1:-4] + ".v"
    return None


def mirror(sources: Dict[str, bytes], project: Project, dest: Path) -> None:
    """Make `dest` hold exactly the declared sources plus the build products
    that belong to them. A product whose source is gone must go too: it could
    satisfy a Require that a clean build would reject."""
    dest.mkdir(parents=True, exist_ok=True)
    for path in sorted(dest.rglob("*"), reverse=True):
        if path.is_dir():
            continue
        rel = path.relative_to(dest).as_posix()
        if rel == _BUILD_STATE or rel in sources or _product_of(rel) in sources:
            continue
        path.unlink()
    for name, data in sources.items():
        target = dest / name
        if not target.is_file() or target.read_bytes() != data:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
    for _, directory, _name in project.mappings:
        (dest / directory).mkdir(parents=True, exist_ok=True)


@contextlib.contextmanager
def private_tree(project: Project, sources: Dict[str, bytes], private: Path, log: CommandLog,
                 progress=None, store: Optional[Store] = None):
    """The project built in a private directory that persists between runs,
    recompiling only what changed, and held under its lock for as long as the
    caller asks questions of it. This is what makes the tool usable on a large
    project: a clean build per question does not scale. With a `store`, what
    another directory of the project has compiled is copied, not compiled."""
    import fcntl
    private.mkdir(parents=True, exist_ok=True)
    with open(str(private / "lock"), "w") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)  # one build per directory at a time
        try:
            src = private / "src"
            mirror(sources, project, src)
            built = build_incremental(project, src, log, progress=progress, store=store)
            if not built.ok:
                error = built.error
                raise ToolError("%s does not compile (line %s):\n%s" % (
                    error["file"] or "the project", error["line"], error["message"]))
            yield src
        finally:
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)


def _incremental_dump(project: Project, sources: Dict[str, bytes], private: Path,
                      theorems: List[str], ocamlpath: str, log: CommandLog, progress=None,
                      store: Optional[Store] = None) -> dict:
    with private_tree(project, sources, private, log, progress, store) as src:
        if progress is not None:
            progress("facts", 0, 0, None)
        with tempfile.TemporaryDirectory(prefix="rocq-pacta-") as tmp:
            return run_dump(project, src, Path(tmp), theorems, ocamlpath, log)


def analyze(root: Path, policy: Policy, fresh: bool, with_rocqchk: bool,
            clean: Optional[bool] = None, build_dir: Optional[Path] = None,
            progress=None, store: Optional[Store] = None) -> Analysis:
    """Build the declared sources and dump the kernel facts.

    Three ways, from fastest to most independent:
      * fresh=False: reuse the dump of an earlier run on identical inputs;
      * otherwise, incrementally in a private directory (`build_dir`, by
        default .trust/build): only what changed is recompiled, and every
        file is identified by the hash of its text and of what it depends on;
      * clean=True (always with rocqchk): everything from scratch in an empty
        directory. This is the check of record, used by `verify`.

    The incremental build shares compiled files with the project's other
    build directories through `store` (by default the project's own, which
    this build may write to). The clean build never does.

    Build products lying around in the project itself are never used.
    A hash computed incrementally is confirmed or refuted by the clean check:
    if the two ever disagree, `verify` reports the sign-off as stale."""
    log = CommandLog()
    info = rocq_info(log)
    project = parse_coqproject(root, policy)
    sources = read_sources(project)
    manifest, tree = tree_hash(sources)

    texts = {n: d.decode("utf-8", errors="replace") for n, d in sources.items() if n.endswith(".v")}
    lint = lint_sources(texts, policy.allowed_plugins)
    if lint["errors"]:
        raise LintError(lint)

    key = sha256_json([tree, policy.theorems, info["banner"], plugin_source_hash(), "cache/5"])
    cache = _cache_path(root, key)
    if clean is None:
        clean = with_rocqchk
    if not fresh and not clean and cache.is_file():
        try:
            dump = json.loads(cache.read_text(encoding="utf-8"))
            if "graph" in dump:
                return Analysis(info, project, manifest, tree, lint, dump, None, log, True)
        except ValueError:
            pass

    if progress is not None:
        progress("plugin", 0, 0, None)
    ocamlpath = ensure_plugin(log, info)
    if not clean:
        private = build_dir or (root / ".trust" / "build")
        ensure_gitignore(root)
        dump = _incremental_dump(project, sources, private, policy.theorems, ocamlpath, log,
                                 progress, store if store is not None else Store.for_project(root))
        _store_dump(cache, root, dump)
        return Analysis(info, project, manifest, tree, lint, dump, None, log, False)

    with tempfile.TemporaryDirectory(prefix="rocq-pacta-") as tmp:
        workdir = Path(tmp) / "src"
        scratch = Path(tmp) / "scratch"
        scratch.mkdir()
        for name, data in sources.items():
            dest = workdir / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
        for _, directory, _name in project.mappings:
            (workdir / directory).mkdir(parents=True, exist_ok=True)
        build(project, workdir, log)
        chk = run_rocqchk(project, workdir, log) if with_rocqchk else None
        dump = run_dump(project, workdir, scratch, policy.theorems, ocamlpath, log)

    _store_dump(cache, root, dump)
    return Analysis(info, project, manifest, tree, lint, dump, chk, log, False)


def _store_dump(cache: Path, root: Path, dump: dict) -> None:
    try:
        cache.parent.mkdir(parents=True, exist_ok=True)
        ensure_gitignore(root)
        tmp_path = cache.with_suffix(".tmp")
        tmp_path.write_text(json.dumps(dump), encoding="utf-8")
        os.replace(str(tmp_path), str(cache))
    except OSError:
        pass


def git_state(root: Path) -> dict:
    def git(*args: str) -> Optional[str]:
        try:
            proc = subprocess.run(["git", "-C", str(root)] + list(args),
                                  capture_output=True, text=True)
        except OSError:
            return None
        return proc.stdout.strip() if proc.returncode == 0 else None

    commit = git("rev-parse", "HEAD")
    if commit is None:
        return {"commit": None, "dirty": None}
    status = git("status", "--porcelain", "--", ".")
    return {"commit": commit, "dirty": bool(status)}


def git_identity(root: Path) -> Optional[str]:
    def cfg(key: str) -> Optional[str]:
        try:
            proc = subprocess.run(["git", "-C", str(root), "config", key],
                                  capture_output=True, text=True)
        except OSError:
            return None
        return proc.stdout.strip() or None

    name, email = cfg("user.name"), cfg("user.email")
    if name and email:
        return "%s <%s>" % (name, email)
    return name or email
