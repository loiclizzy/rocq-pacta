"""What to do about a problem.

Every failure the page reports comes with at least one step a person can
take from there: a button that does it, a place to go, or a command to copy.
A message that only says what went wrong leaves someone new with nothing to
do, and the page with nothing to show.

The steps are worked out here, from what the failure says and from what is
on the machine: which opam switches have a Rocq, which of them has every
library the project loads, and which one the project was last compiled with.
"""

from __future__ import annotations

import os
import re
import shlex
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional

from . import deps
from .toolchain import TOOL_ROOT, CommandLog, Project

# Rocq versions the plugin is written for (plugin/src/compat_*.ml.in).
SUPPORTED = sorted(p.name[len("compat_"):-len(".ml.in")].replace("_", ".")
                   for p in (TOOL_ROOT / "plugin" / "src").glob("compat_*.ml.in"))


def _supported(version: Optional[str]) -> bool:
    return bool(version) and any(version == v or version.startswith(v + ".") for v in SUPPORTED)


# --------------------------------------------------------------- switches


def _installed(prefix: Path) -> Dict[str, str]:
    """name -> version of what opam installed in a switch, read from the
    file opam keeps; nothing is run."""
    try:
        text = (prefix / ".opam-switch" / "switch-state").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return {}
    m = re.search(r"^installed:\s*\[(.*?)\]", text, re.M | re.S)
    out: Dict[str, str] = {}
    for item in re.findall(r'"([^"]+)"', m.group(1) if m else ""):
        name, _, version = item.partition(".")
        out[name] = version
    return out


def _vo_magic(path: Path) -> Optional[bytes]:
    """The first bytes of a compiled file: they say which Rocq wrote it."""
    try:
        with open(str(path), "rb") as f:
            head = f.read(8)
        return head if head.startswith(b"Coq!") and len(head) == 8 else None
    except OSError:
        return None


def _prelude(prefix: Path) -> Optional[Path]:
    for rel in ("lib/coq/theories/Init/Prelude.vo", "lib/rocq/theories/Init/Prelude.vo"):
        if (prefix / rel).is_file():
            return prefix / rel
    return None


_SEEN: Dict[str, tuple] = {}   # prefix -> (stamp, modules), so a switch is walked once per change


def _modules(prefix: Path) -> set:
    stamp = deps.switch_stamp(str(prefix))
    hit = _SEEN.get(str(prefix))
    if hit and hit[0] == stamp:
        return hit[1]
    where = prefix / "lib" / "coq"
    names = deps.installed_modules(CommandLog(), where=where if where.is_dir() else None)
    _SEEN[str(prefix)] = (stamp, names)
    return names


def built_with(root: Path, project: Optional[Project]) -> Dict[str, List[str]]:
    """switch prefix -> why the project looks compiled with it: the
    configuration rocq makefile leaves behind names the Rocq it ran, and
    compiled files beside the sources carry their Rocq's mark."""
    hints: Dict[str, List[str]] = {}
    for conf in sorted(root.glob("*.conf")):
        try:
            text = conf.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        m = re.search(r"^COQMF_COQLIB\s*=\s*(\S+)", text, re.M)
        if m:
            lib = Path(m.group(1).rstrip("/"))
            prefix = lib.parent.parent if lib.name in ("coq", "rocq") else lib
            hints.setdefault(str(prefix), []).append("%s says the project was built with it" % conf.name)
    marks = []
    for rel in (project.files if project else [])[:40]:
        magic = _vo_magic(root / (rel[:-2] + ".vo"))
        if magic:
            marks.append(magic)
    if marks:
        for prefix in _prefixes():
            prelude = _prelude(prefix)
            mark = _vo_magic(prelude) if prelude else None
            if mark and marks.count(mark) * 2 > len(marks):
                hints.setdefault(str(prefix), []).append(
                    "the compiled files next to the sources were made by its Rocq")
    return hints


def _prefixes() -> List[Path]:
    root = deps.opam_root()
    try:
        return sorted(d for d in root.iterdir() if (d / "bin" / "rocq").is_file())
    except OSError:
        return []


def environments(root: Path, project: Optional[Project]) -> List[dict]:
    """Every opam switch with a Rocq, and how well it fits the project: the
    Rocq version, whether rocq-pacta runs there, which libraries the project
    loads that it lacks, and the signs that the project was built with it.
    The best fit comes first."""
    current = os.environ.get("OPAM_SWITCH_PREFIX")
    wanted = deps.requirements(root, project) if project else []
    hints = built_with(root, project)
    out = []
    for prefix in _prefixes():
        pkgs = _installed(prefix)
        rocq = pkgs.get("rocq-core") or pkgs.get("coq-core") or pkgs.get("coq")
        known = _modules(prefix) | (set(project.modules.values()) if project else set())
        # By module, as the sources ask for it: a switch with part of a library
        # (mathcomp without its zify) lacks that part, not the library.
        lacking = sorted({(r["prefix"] + "." if r["prefix"] else "") + r["name"] for r in wanted
                          if not deps._satisfied(r["prefix"], r["name"], known)}, key=str.lower)
        runs = _supported(rocq) and "dune" in pkgs
        out.append({"switch": prefix.name if prefix.parent == deps.opam_root() else str(prefix),
                    "rocq": rocq, "current": current is not None and Path(current) == prefix,
                    "runs": runs,
                    "why_not": None if runs else ("rocq-pacta supports Rocq %s; this switch has %s"
                                                  % (" and ".join(SUPPORTED), rocq or "none")
                                                  if not _supported(rocq) else "it has no dune, which rocq-pacta needs"),
                    "missing": lacking, "evidence": hints.get(str(prefix), [])})
    out.sort(key=lambda e: (not e["runs"], -len(e["evidence"]), len(e["missing"]), e["switch"]))
    return out


# ------------------------------------------------------- reopening the page


def reopen_command(switch: str, port: int, root: Optional[Path], editor: Optional[str]) -> List[str]:
    """The command that runs this page again, from another switch."""
    argv = ["opam", "exec", "--switch=" + switch, "--", str(TOOL_ROOT / "bin" / "rocq-pacta"),
            "open", "--no-browser", "--port", str(port)]
    if editor:
        argv += ["--editor-url", editor]
    if root is not None:
        argv.append(str(root))
    return argv


def show(argv: List[str]) -> str:
    return " ".join(shlex.quote(a) for a in argv)


def reexec(argv: List[str], token: str) -> None:
    """Become `argv`, keeping the access key so that open pages carry on."""
    env = dict(os.environ)
    env["ROCQ_PACTA_TOKEN"] = token
    for var in ("OPAM_SWITCH_PREFIX", "CAML_LD_LIBRARY_PATH", "OCAML_TOPLEVEL_PATH", "ROCQPATH", "COQPATH"):
        env.pop(var, None)
    sys.stdout.flush()
    sys.stderr.flush()
    os.execvpe(argv[0], argv, env)


# ---------------------------------------------------------------- problems

_COMPILE = re.compile(r"^(?P<file>\S+) does not compile \(line (?P<line>[^)]*)\):\n(?P<message>.*)\Z", re.S)


def build_problem(error: str, root: Path, project: Optional[Project], missing: List[dict]) -> dict:
    """A failed build, what kind of failure it is, and the steps to take."""
    problem: dict = {"message": error, "kind": "other", "steps": []}
    steps = problem["steps"]
    envs = environments(root, project)
    here = next((e for e in envs if e["current"]), None)
    m = _COMPILE.match(error.strip())
    if missing:
        problem["kind"] = "missing"
        steps.append({"do": "install", "text": "Install the missing libraries with the card above, or reopen the "
                                               "project in a switch that has them, when the card names one."})
    elif m:
        problem.update(kind="compile", file=m.group("file"), line=m.group("line"), message=m.group("message").strip())
    elif "not found on PATH" in error or "plugin" in error.lower():
        problem["kind"] = "toolchain"
    elif "trust.json" in error:
        problem["kind"] = "policy"
    elif project is None or "_CoqProject" in error or "project file" in error:
        problem["kind"] = "project"
    elif error.startswith("internal error"):
        problem["kind"] = "internal"

    # Another switch, when there is one that fits better than this one.
    better = [e for e in envs if not e["current"] and e["runs"] and not e["missing"]]
    # A switch is put forward for a compile error only when the project shows
    # more signs of having been built with it than with this one: otherwise
    # the error is most likely in the sources, and a switch is no fix.
    most = max([len(e["evidence"]) for e in better] or [0])
    hinted = [e for e in better if most and len(e["evidence"]) == most
              and most > len(here["evidence"] if here else [])]
    # (Missing libraries: the libraries card names the switches that have them.)
    choice = [] if problem["kind"] == "missing" else \
        hinted if hinted else better if problem["kind"] == "toolchain" else []
    for e in choice[:2]:
        why = "; ".join(e["evidence"]) if e["evidence"] else "every library the sources load is installed there"
        steps.append({"do": "reopen", "switch": e["switch"], "rocq": e["rocq"], "why": why,
                      "here": here["rocq"] if here else None,
                      "text": "Reopen the project in the opam switch %s (Rocq %s): %s."
                              % (e["switch"], e["rocq"], why)})
    if problem["kind"] == "compile":
        steps.append({"do": "source", "file": problem["file"], "line": problem["line"],
                      "text": "Fix %s at line %s. The page builds again by itself when the file is saved."
                              % (problem["file"], problem["line"])})
    elif problem["kind"] == "policy":
        steps.append({"do": "audit", "text": "Choose the theorems to audit again; that rewrites the part of trust.json that is wrong."})
        steps.append({"do": "file", "file": "trust.json", "text": "Or correct trust.json by hand."})
    elif problem["kind"] == "project":
        steps.append({"do": "file", "file": "_CoqProject", "text": "Correct the project file: the message says which line."})
        steps.append({"do": "open", "text": "Or open another project."})
    elif problem["kind"] == "internal":
        steps.append({"do": "report", "text": "This is a fault in rocq-pacta, not in the project. Copy the message for a report."})
    if not any(s["do"] == "reopen" for s in steps) and problem["kind"] in ("toolchain", "compile", "other"):
        others = [e["switch"] for e in envs if not e["current"] and e["runs"]]
        if others:
            steps.append({"do": "switches", "text": "If the project is built with another Rocq, reopen it in that switch."})
    steps.append({"do": "rebuild", "text": "Build again, after changing something outside the sources (a library, a file the project loads)."})
    problem["environments"] = envs
    return problem


__all__ = ["environments", "build_problem", "built_with", "reopen_command", "reexec", "show", "SUPPORTED"]
