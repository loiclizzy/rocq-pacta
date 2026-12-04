"""Two views of an open project, computed from what the analysis already
knows: what the project is made of, and what it is being checked with.

Nothing here decides anything about trust. The numbers are counts over the
kernel's own dependency graph and over the source files, laid out so that a
page can draw them.

The one idea behind the project view: everything an audited theorem depends
on falls into three parts, and they ask different things of a person.

  read     definitions that give the statements their meaning. A person
           reads these.
  kernel   lemmas and definitions that only the proofs use. The kernel has
           checked them; nobody has to read them.
  trusted  what comes from the installed libraries the policy trusts.

A source file takes the part of the most demanding thing in it.
"""

from __future__ import annotations

import os
import re
import shutil
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

from . import locate, reading, store
from .closure import TrustBase
from .policy import POLICY_FILE, Policy
from .toolchain import Project, plugin_ready

READ_ROLES = ("spec", "outside_spec", "subject", "axiom")
_ROLE_RANK = {"axiom": 0, "spec": 1, "outside_spec": 2, "subject": 3}
_LINES: Dict[str, tuple] = {}       # file -> (stamp, lines)


def _lines(path: Path) -> int:
    try:
        st = path.stat()
    except OSError:
        return 0
    stamp = (st.st_mtime_ns, st.st_size)
    hit = _LINES.get(str(path))
    if hit is None or hit[0] != stamp:
        try:
            hit = (stamp, path.read_bytes().count(b"\n") + 1)
        except OSError:
            hit = (stamp, 0)
        _LINES[str(path)] = hit
    return hit[1]


def _text_lines(text: Optional[str]) -> int:
    return len((text or "").strip().splitlines())


def spec_items(bases: Dict[str, TrustBase]) -> Dict[str, dict]:
    """Every definition a person reads for some audited theorem, once: under
    its most demanding role, and with its body if any theorem needs the body."""
    out: Dict[str, dict] = {}
    for tb in bases.values():
        for item in tb.items.values():
            if item.role not in READ_ROLES:
                continue
            seen = out.get(item.key)
            if seen is None:
                out[item.key] = {"role": item.role, "library": item.library, "name": item.name,
                                 "mode": item.mode, "lines": _text_lines(item.text)}
                continue
            if _ROLE_RANK[item.role] < _ROLE_RANK[seen["role"]]:
                seen["role"] = item.role
            if item.mode == "full" and seen["mode"] != "full":
                seen["mode"], seen["lines"] = "full", _text_lines(item.text)
    return out


def structure(items: Dict[str, dict], nodes: Dict[str, dict]) -> Tuple[Dict[str, int], Dict[str, Set[str]]]:
    """How the modules that hold those definitions are built on one another.

    Returns the row of each module and what each module uses. A module uses
    another when one of its definitions mentions one of the other's. Rows
    are counted from the top: a module sits one row below the lowest module
    that uses it, so a row uses only rows below it. The top row is where a
    reader starts; the bottom row is what everything else is made of."""
    uses: Dict[str, Set[str]] = {}
    modules = {item["library"] for item in items.values()}
    for key, item in items.items():
        node = nodes.get(key) or {}
        deps = list(node.get("type_deps") or [])
        if item["mode"] == "full":
            deps += node.get("body_deps") or []
        for dep in deps:
            other = items.get(dep)
            if other is not None and other["library"] != item["library"]:
                uses.setdefault(item["library"], set()).add(other["library"])
    return layers(modules, uses), uses


def layers(modules, uses: Dict[str, Set[str]]) -> Dict[str, int]:
    """Rows from the top: a module sits one row below the lowest module that
    uses it, so every row uses only rows below it."""
    waiting = {m: 0 for m in modules}
    for targets in uses.values():
        for target in targets:
            waiting[target] += 1
    row = {m: 0 for m in modules}
    ready = sorted(m for m in modules if waiting[m] == 0)
    placed = 0
    while ready:
        module = ready.pop()
        placed += 1
        for target in sorted(uses.get(module, ())):
            row[target] = max(row[target], row[module] + 1)
            waiting[target] -= 1
            if waiting[target] == 0:
                ready.append(target)
    if placed < len(modules):
        # Libraries cannot depend on each other in a circle; if the analysis
        # ever says they do, the modules involved go below everything else.
        last = max(row.values(), default=0) + 1
        for module in modules:
            if waiting[module] > 0:
                row[module] = last
    return row


_REDUCE_UP_TO = 400     # modules; beyond this the picture shows no lines anyway


def _direct(uses: Dict[str, Set[str]], row: Dict[str, int]) -> List[List[str]]:
    """The uses that are not implied by others: A uses C is left out when A
    uses B and B (through anything) uses C. What is left is what a picture
    can show."""
    if len(row) > _REDUCE_UP_TO:
        return []
    reach: Dict[str, Set[str]] = {}
    for module in sorted(row, key=lambda m: -row[m]):         # from the bottom up
        got: Set[str] = set()
        for target in uses.get(module, ()):
            got.add(target)
            got |= reach.get(target, set())
        reach[module] = got
    out = []
    for module, targets in uses.items():
        for target in targets:
            if not any(target in reach.get(other, ()) for other in targets if other != target):
                out.append([module, target])
    return sorted(out)


def architecture(root: Path, policy: Policy, project: Project, bases: Dict[str, TrustBase],
                 dump: dict, read: Dict[str, dict]) -> Optional[dict]:
    """The spec as rows of modules, top to bottom, for the picture a project
    opens with. `read`: spec_items, with whether each has been read."""
    if not read:
        return None
    by_module = {module: path for path, module in project.modules.items()}
    row, uses = structure(read, dump.get("nodes") or {})
    where = locate.positions(root, project, [item["name"] for item in read.values()])

    named: Dict[str, List[str]] = {}
    theorems = []
    for dumped in dump.get("roots") or []:
        direct = sorted({read[k]["library"] for k in dumped.get("statement_deps") or [] if k in read},
                        key=lambda m: (row[m], m))
        theorems.append({"name": dumped["request"], "names": direct})
        for module in direct:
            named.setdefault(module, []).append(dumped["request"])

    modules: Dict[str, dict] = {}
    for key, item in read.items():
        m = modules.setdefault(item["library"], {
            "module": item["library"], "file": by_module.get(item["library"]),
            "row": row[item["library"]], "definitions": 0, "lines": 0, "read": 0, "read_lines": 0,
            "roles": {}, "spec": policy.classify(item["library"]) == "spec",
            "named": named.get(item["library"], []), "open": None, "_first": None})
        m["definitions"] += 1
        m["lines"] += item["lines"]
        m["read"] += 1 if item["read"] else 0
        m["read_lines"] += item["lines"] if item["read"] else 0
        m["roles"][item["role"]] = m["roles"].get(item["role"], 0) + 1
        # Where a click on the module lands: its first definition as written.
        at = (where.get(item["name"], {}).get("line", 1 << 30), item["name"])
        if m["_first"] is None or at < m["_first"][0]:
            m["_first"] = (at, key)
    for m in modules.values():
        key = m.pop("_first")[1]
        holder = next((name for name, tb in bases.items() if key in tb.items), None)
        m["open"] = {"theorem": holder, "at": key} if holder else None
        m["uses"] = len(uses.get(m["module"], ()))
    # The audited theorems that rest on each module: it is signed for when
    # all of them are.
    resting: Dict[str, set] = {}
    for name, tb in bases.items():
        for key in read:
            if key in tb.items:
                resting.setdefault(read[key]["library"], set()).add(name)
    for m in modules.values():
        m["theorems"] = sorted(resting.get(m["module"], ()))
    return {
        "project_modules": len(project.modules),
        "rows": max(row.values(), default=-1) + 1,
        "modules": sorted(modules.values(), key=lambda m: (m["row"], -m["lines"], m["module"])),
        "edges": _direct(uses, row),
        "edges_total": sum(len(v) for v in uses.values()),
        "theorems": theorems,
    }


def whole_architecture(project: Project, files: List[dict], imports: Dict[str, List[str]],
                       theorems: List[dict]) -> Optional[dict]:
    """Every module of the project, in rows by what it imports: the top row
    is imported by nothing, the bottom row imports nothing of the project's.
    `files`: the project page's file entries, which say what part each file
    plays for the audited theorems. `imports`: file -> the project files it
    requires, as `rocq dep` reports them."""
    if not files:
        return None
    by_file = {f["file"]: f for f in files}
    uses: Dict[str, Set[str]] = {}
    for file, required in imports.items():
        if file not in by_file:
            continue
        for other in required:
            if other in by_file and other != file:
                uses.setdefault(by_file[file]["module"], set()).add(by_file[other]["module"])
    modules = [f["module"] for f in files]
    row = layers(modules, uses)
    holds: Dict[str, List[str]] = {}
    for t in theorems:
        where = (t.get("where") or {}).get("file")
        if where in by_file:
            holds.setdefault(by_file[where]["module"], []).append(t["name"])
    return {
        "rows": max(row.values(), default=-1) + 1,
        "modules": sorted(({"module": f["module"], "file": f["file"], "row": row[f["module"]],
                            "lines": f["lines"], "part": f["part"], "spec": f["spec"],
                            "proofs": f["proofs"], "unproved": f["unproved"],
                            "holds": holds.get(f["module"], []),
                            "uses": len(uses.get(f["module"], ()))} for f in files),
                          key=lambda m: (m["row"], -m["lines"], m["module"])),
        "edges": _direct(uses, row),
    }


def project_view(root: Path, policy: Policy, project: Project, bases: Dict[str, TrustBase],
                 dump: Optional[dict], contents: Dict[str, Dict[str, str]],
                 outline: List[dict], read_progress: Dict[str, dict],
                 imports: Optional[Dict[str, List[str]]] = None) -> dict:
    by_module = {module: path for path, module in project.modules.items()}
    signoffs = store.load(root)["signoffs"] if bases else {}
    marks = reading.load(root) if bases else {"read": {}}

    graph = (dump or {}).get("graph")
    # ---- what the audited theorems depend on, once each
    read = spec_items(bases)            # key -> the item, as read under its most demanding role
    for key, item in read.items():
        done = reading.status(marks, key, contents.get(key, {}).get(item["mode"]))
        item["read"] = bool(done and done["state"] == "read")
    trusted: Dict[str, str] = {}        # key -> library
    for tb in bases.values():
        for item in tb.items.values():
            if item.role == "trusted":
                trusted[item.key] = item.library

    per_file: Dict[str, dict] = {f: {"read": 0, "kernel": 0} for f in project.files}
    modules: Dict[str, dict] = {}
    for key, item in read.items():
        file = by_module.get(item["library"])
        if file in per_file:
            per_file[file]["read"] += 1
        row = modules.setdefault(item["library"], {"module": item["library"], "file": file,
                                                   "definitions": 0, "lines": 0, "read": 0,
                                                   "read_lines": 0, "roles": {}})
        row["definitions"] += 1
        row["lines"] += item["lines"]
        row["read"] += 1 if item["read"] else 0
        row["read_lines"] += item["lines"] if item["read"] else 0
        row["roles"][item["role"]] = row["roles"].get(item["role"], 0) + 1
    kernel = 0
    for key, node in ((graph or {}).get("nodes") or {}).items():
        if key in read:
            continue
        where = locate.split_name(project, node.get("name") or key[2:], by_module)
        if where is not None and where[0] in per_file:
            per_file[where[0]]["kernel"] += 1
            kernel += 1

    # ---- the files
    proofs = {"total": 0, "proved": 0, "admitted": 0, "open": 0}
    files = []
    by_file = {entry["file"]: entry for entry in outline}
    for file in project.files:
        entry = by_file.get(file, {"proofs": []})
        unproved = 0
        for proof in entry["proofs"]:
            proofs["total"] += 1
            proofs[proof["status"] if proof["status"] in proofs else "open"] += 1
            unproved += proof["status"] != "proved"
        counts = per_file[file]
        module = project.modules[file]
        files.append({
            "file": file, "module": module, "lines": _lines(root / file),
            "proofs": len(entry["proofs"]), "unproved": unproved,
            "read": counts["read"], "kernel": counts["kernel"],
            "part": "read" if counts["read"] else "kernel" if counts["kernel"] else "unreached",
            "spec": policy.classify(module) == "spec",
        })

    # ---- the theorems
    names = [tb.theorem for tb in bases.values()]
    where = locate.positions(root, project, names) if names else {}
    theorems = []
    for name, tb in bases.items():
        parts: Dict[str, int] = {}
        for item in tb.items.values():
            parts[item.role] = parts.get(item.role, 0) + 1
        record = signoffs.get(name)
        theorems.append({
            "name": name, "statement": tb.statement, "proved": tb.proved,
            "state": store.state(record, tb),
            "reviewer": record.get("reviewer") if record else None,
            "signed_at": record.get("signed_at") if record else None,
            "errors": len(tb.errors), "warnings": len(tb.warnings),
            "review_lines": tb.review_lines, "parts": parts,
            "axioms": sum(1 for a in tb.assumptions if a["kind"] == "axiom"),
            "reading": read_progress.get(name), "where": where.get(name),
        })

    to_read = sorted(modules.values(), key=lambda m: (-m["lines"], m["module"]))
    return {
        "configured": not policy.draft,
        "coqproject": project.coqproject,
        "summary": {
            "files": len(files), "lines": sum(f["lines"] for f in files), "proofs": proofs,
            "theorems": len(theorems),
            "signed": sum(1 for t in theorems if t["state"] == "signed"),
            "proved": sum(1 for t in theorems if t["proved"] and not t["errors"]),
            "depends": {"read": len(read), "kernel": kernel, "trusted": len(trusted)},
            "read_lines": sum(i["lines"] for i in read.values()),
            "read_done": sum(1 for i in read.values() if i["read"]),
            "axioms": len({a["name"] for tb in bases.values() for a in tb.assumptions
                           if a["kind"] == "axiom"}),
        },
        "files": files,
        "to_read": to_read,
        "theorems": theorems,
        "architecture": architecture(root, policy, project, bases, dump, read) if dump else None,
        "project_architecture": whole_architecture(project, files, imports, theorems) if imports is not None else None,
    }


# -------------------------------------------------------------- environment

_PACKAGE = {"Corelib": ("rocq-core", "coq-core"), "Stdlib": ("rocq-stdlib", "coq-stdlib")}


def _packages(prefix: Optional[str]) -> Dict[str, str]:
    """{opam package: version} of the switch rocq runs from, read from the
    names of the folders opam keeps one per installed package."""
    if not prefix:
        return {}
    out: Dict[str, str] = {}
    try:
        for name in os.listdir(os.path.join(prefix, ".opam-switch", "packages")):
            package, dot, version = name.partition(".")
            if dot:
                out[package] = version
    except OSError:
        pass
    return out


def _library_packages(library: str, packages: Dict[str, str]) -> List[dict]:
    exact = _PACKAGE.get(library)
    if exact:
        found = [p for p in exact if p in packages][:1]     # the old name is the same thing again
    else:
        word = re.escape(library.lower())
        pattern = re.compile(r"^(?:rocq|coq)-(?:.*-)?%s(?:-.*)?$" % word)
        found = sorted(p for p in packages if pattern.match(p))
    return [{"name": p, "version": packages[p]} for p in found[:8]]


def environment(root: Path, policy: Policy, project: Project, info: Optional[dict],
                bases: Dict[str, TrustBase]) -> dict:
    """What the project is being checked with: the toolchain, the project
    file, the libraries taken on trust and the policy. All of it is part of
    what a signature rests on, which is why a reviewer can see it."""
    rocq_bin = (info or {}).get("rocq_bin") or shutil.which("rocq")
    prefix = os.environ.get("OPAM_SWITCH_PREFIX")
    if not prefix and rocq_bin:
        guess = Path(rocq_bin).resolve().parent.parent
        prefix = str(guess) if (guess / ".opam-switch").is_dir() else None
    packages = _packages(prefix)

    used: Dict[str, int] = {}
    seen = set()
    for tb in bases.values():
        for item in tb.items.values():
            if item.role == "trusted" and item.key not in seen:
                seen.add(item.key)
                top = item.library.split(".")[0]
                used[top] = used.get(top, 0) + 1
    plugin = bool(info) and plugin_ready(info)

    return {
        "toolchain": {
            "rocq": (info or {}).get("rocq"), "ocaml": (info or {}).get("ocaml"),
            "rocq_bin": rocq_bin,
            "switch": Path(prefix).name if prefix else None, "prefix": prefix,
            "rocqchk": shutil.which("rocqchk") is not None,
            "dune": shutil.which("dune") is not None,
            "plugin": plugin,
        },
        "project": {
            "root": str(root), "coqproject": project.coqproject, "files": len(project.files),
            "paths": [{"flag": flag, "folder": folder, "name": name}
                      for flag, folder, name in project.mappings],
            "args": project.extra_args,
        },
        "libraries": [{"name": name, "used": used.get(name, 0),
                       "packages": _library_packages(name, packages)}
                      for name in policy.trusted_libraries],
        "policy": {
            "configured": not policy.draft, "file": POLICY_FILE,
            "theorems": len(policy.theorems), "spec_modules": policy.spec_modules,
            "subjects": policy.subjects, "allowed_axioms": policy.allowed_axioms,
            "allowed_plugins": policy.allowed_plugins, "agent_paths": policy.agent_paths,
        },
    }
