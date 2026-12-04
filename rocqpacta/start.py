"""Getting a project open: finding it, and writing its first trust.json.

Someone who has never used the tool has two questions before any other:
"where do I run this" and "what do I have to write first". Both are answered
here from what is on disk, so that no command has to say "no trust.json" and
stop there.

Nothing in this module compiles anything. What it reports about a project
(its theorems, the libraries it imports) is read from the source text and is
a help for choosing; what a theorem rests on is still decided by the kernel,
when the project is opened.
"""

from __future__ import annotations

import difflib
import hashlib
import json
import os
import re
import shlex
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .lint import strip_comments
from .policy import MODULE, POLICY_FILE, QUALID, Policy
from .sentences import STATEMENT_KINDS, outline, scopes, split_sentences
from .toolchain import Project, ToolError, parse_coqproject

# Installed libraries nobody is asked to read, whatever the project imports.
_ALWAYS_TRUSTED = ["Corelib", "Stdlib"]
# The name the standard library had before Rocq 9; its definitions are Stdlib's.
_OLD_NAMES = {"Coq": "Stdlib"}
# Flags that change what a proof proves. A project file that passes one is
# not waved through: the person has to allow it by hand.
LOGIC_FLAGS = ("-type-in-type", "-impredicative-set", "-allow-rewrite-rules")

_FROM = re.compile(r"(?:^|\.\s+)From\s+([^\W\d][\w']*)(?:\.[\w'.]*)?\s+Require\b", re.M)
_PLUGIN = re.compile(r'\bDeclare\s+ML\s+Module\s+((?:"[^"]*"\s*)+)')


def find_root(start: Path) -> Optional[Path]:
    """The project `start` is in: the nearest folder, going up, with a trust.json."""
    here = start.resolve()
    for folder in [here] + list(here.parents):
        if (folder / POLICY_FILE).is_file():
            return folder
    return None


def project_files(root: Path) -> List[str]:
    """Rocq project files at the top of `root`, the usual name first."""
    found = sorted(p.name for pattern in ("_CoqProject*", "_RocqProject*")
                   for p in root.glob(pattern) if p.is_file())
    return sorted(found, key=lambda n: (n not in ("_CoqProject", "_RocqProject"), n))


def nested_project_files(root: Path) -> List[str]:
    """Project files one folder down: a project split into parts keeps one per part."""
    return sorted(p.relative_to(root).as_posix() for pattern in ("*/_CoqProject", "*/_RocqProject")
                  for p in root.glob(pattern) if p.is_file())


def passed_args(root: Path, coqproject: str) -> List[str]:
    """What the project file hands to rocq with -arg, in order, once each."""
    tokens = shlex.split((root / coqproject).read_text(encoding="utf-8"), comments=True)
    out: List[str] = []
    for i, tok in enumerate(tokens[:-1]):
        if tok == "-arg":
            out.extend(a for a in shlex.split(tokens[i + 1]) if a not in out)
    return out


def _draft(root: Path, coqproject: str, args: List[str]) -> Policy:
    return Policy(path=root / POLICY_FILE, coqproject=coqproject, theorems=[], spec_modules=[],
                  subjects=[], trusted_libraries=list(_ALWAYS_TRUSTED), allowed_axioms=[],
                  allowed_rocq_args=args, allowed_plugins=[], agent_paths=[], digest="")


def working_policy(root: Path, coqproject: Optional[str] = None) -> Policy:
    """The policy of a project that has no trust.json: what its project file
    asks for, minus what changes the logic. It is never written anywhere and
    audits nothing; it lets the project be built and its proofs worked on."""
    files = project_files(root)
    name = coqproject or (files[0] if files else "_CoqProject")
    if not (root / name).is_file():
        raise ToolError("no %s in %s" % (name, root))
    args = [a for a in passed_args(root, name) if a not in LOGIC_FLAGS]
    policy = _draft(root, name, args)
    policy.draft = True
    policy.digest = hashlib.sha256(("draft\0%s\0%s" % (name, "\0".join(args))).encode()).hexdigest()
    return policy


def policy_for(root: Path, coqproject: Optional[str] = None) -> Policy:
    """The project's trust.json, or the working policy when it has none."""
    if (root / POLICY_FILE).is_file():
        return Policy.load(root)
    return working_policy(root, coqproject)


def _covers(root: Path, coqproject: str, file: Optional[Path]) -> bool:
    """Does this project file, read from this root, parse and list the file."""
    try:
        project = parse_coqproject(root, working_policy(root, coqproject))
    except (ToolError, OSError, ValueError):
        return False
    return file is None or file.relative_to(root).as_posix() in project.files


def locate(target: Path) -> dict:
    """What a path someone asked to open belongs to: the project, the project
    file that describes it, and the source file if the path is one.

    A folder is a project when it, or a folder above it, has a trust.json, or
    when it has a project file itself. A .v file belongs to the nearest
    project file that lists it; that file may sit in a subfolder of the
    project and reach its siblings with "..", so the project is the nearest
    folder from which everything the file mentions is inside."""
    target = target.expanduser()
    if not target.exists():
        raise ToolError("%s does not exist" % target)
    target = target.resolve()
    file = target if target.is_file() else None
    if file is not None and file.suffix != ".v":
        raise ToolError("%s is not a Rocq source file (.v)" % file.name)
    folder = file.parent if file is not None else target

    root = find_root(folder)
    if root is not None:
        policy = Policy.load(root)
        if file is not None:
            project = parse_coqproject(root, policy)
            if file.relative_to(root).as_posix() not in project.files:
                raise ToolError("%s is not listed in %s, the project file of %s"
                                % (file.relative_to(root), policy.coqproject, root))
        return {"root": root, "coqproject": policy.coqproject, "configured": True,
                "file": file.relative_to(root).as_posix() if file is not None else None}

    if file is None:
        files = project_files(folder)
        if not files:
            raise ToolError("%s is not a Rocq project: it has no trust.json and no _CoqProject, "
                            "and neither has a folder above it" % folder)
        return {"root": folder, "coqproject": files[0], "configured": False, "file": None}

    # A source file outside any set-up project: the nearest project file that lists it.
    here = folder
    for _ in range(12):
        for name in project_files(here):
            listing = here / name
            base = here
            for _ in range(4):      # the project may be a few folders above its project file
                rel = listing.relative_to(base).as_posix()
                if _covers(base, rel, file):
                    return {"root": base, "coqproject": rel, "configured": False,
                            "file": file.relative_to(base).as_posix()}
                if base.parent == base:
                    break
                base = base.parent
        if here.parent == here:
            break
        here = here.parent
    raise ToolError("%s is not part of a Rocq project: no _CoqProject in its folder or above "
                    "lists it" % file)


def statements(root: Path, project: Project) -> List[dict]:
    """Every theorem and lemma written in the sources, under the name the
    kernel will know it by. What sits inside a functor or a module type has
    no name of its own and is left out."""
    out: List[dict] = []
    for file in project.files:
        sentences = split_sentences((root / file).read_text(encoding="utf-8", errors="replace"))
        where = scopes(sentences)
        for proof in outline(sentences):
            if proof.kind not in STATEMENT_KINDS:
                continue
            scope = where[proof.statement]
            if any(kind in ("Module Type", "Functor") for kind, _ in scope):
                continue
            inner = [name for kind, name in scope if kind == "Module"]
            out.append({"name": ".".join([project.modules[file]] + inner + [proof.name]),
                        "kind": proof.kind, "file": file, "status": proof.status,
                        "line": sentences[proof.statement].line_start})
    return out


_WORD = re.compile(r"[^\W\d][\w']*")


def unused(root: Path, project: Project, found: List[dict]) -> set:
    """The statements no other statement uses: the likeliest final results.
    Read from the sources, without building: a name counts as used when it
    appears more often than it is stated, comments left out. A name stated
    in several files (the same result for several models) is used only if it
    appears beyond those statements."""
    from collections import Counter
    seen: Counter = Counter()
    for file in project.files:
        code = strip_comments((root / file).read_text(encoding="utf-8", errors="replace"))
        for word in _WORD.findall(code):
            seen[word] += 1
            if "." in word:
                seen[word.rsplit(".", 1)[-1]] += 1
    stated = Counter(s["name"].split(".")[-1] for s in found)
    return {s["name"] for s in found if seen[s["name"].split(".")[-1]] <= stated[s["name"].split(".")[-1]]}


def likely_results(seen: dict) -> List[dict]:
    """What to offer for auditing when nothing was asked for: theorems that
    nothing uses, else every theorem, else every statement. In the order of
    the project file."""
    found = seen["statements"]
    theorems = [s for s in found if s["kind"] == "Theorem"]
    final = [s for s in theorems if s["name"] in seen["unused"]]
    return final or theorems or found


def survey(root: Path, coqproject: str) -> dict:
    """What can be said about a project before it is compiled."""
    args = passed_args(root, coqproject)
    project = parse_coqproject(root, _draft(root, coqproject, args))
    # A library is the project's own only when the project maps that very
    # name. Mapping a part of one (-Q vendor/zify mathcomp.zify) does not make
    # the rest of mathcomp the project's.
    own = {name for _, _, name in project.mappings if name}
    imported: List[str] = []
    plugins: List[str] = []
    for file in project.files:
        code = strip_comments((root / file).read_text(encoding="utf-8", errors="replace"))
        for m in _FROM.finditer(code):
            name = _OLD_NAMES.get(m.group(1), m.group(1))
            if name not in own and name not in imported:
                imported.append(name)
        for m in _PLUGIN.finditer(code):
            plugins.extend(p for p in re.findall(r'"([^"]*)"', m.group(1)) if p not in plugins)
    libraries = _ALWAYS_TRUSTED + sorted(n for n in imported if n not in _ALWAYS_TRUSTED)
    found = statements(root, project)
    return {"project": project, "args": args, "libraries": libraries, "plugins": plugins,
            "statements": found, "unused": unused(root, project, found)}


def resolve(wanted: List[str], found: List[dict], project: Project) -> Tuple[List[str], List[str]]:
    """The full names of what was typed, and what could not be matched. A
    short name is enough when only one statement ends that way."""
    names = [s["name"] for s in found]
    chosen: List[str] = []
    problems: List[str] = []
    for typed in wanted:
        hits = [n for n in names if n == typed or n.endswith("." + typed)]
        exact = [n for n in hits if n == typed]
        if exact:
            hits = exact
        if len(hits) == 1:
            if hits[0] not in chosen:
                chosen.append(hits[0])
        elif len(hits) > 1:
            problems.append("'%s' names %d statements; write more of the name:\n%s"
                            % (typed, len(hits), "\n".join("    " + h for h in hits[:8])))
        elif QUALID.match(typed) and any(typed.startswith(m + ".") for m in project.modules.values()):
            # Not every theorem is written with the word Theorem: a custom
            # command or a definition with a proof can make one too.
            if typed not in chosen:
                chosen.append(typed)
        else:
            last = typed.split(".")[-1]
            shorts: Dict[str, str] = {}
            for n in names:
                shorts.setdefault(n.split(".")[-1], n)
            near = difflib.get_close_matches(last, list(shorts), n=3, cutoff=0.6)
            hint = (" Did you mean: %s?" % ", ".join(shorts[s] for s in near)) if near else ""
            problems.append("no statement named '%s' in the sources.%s" % (typed, hint))
    return chosen, problems


def _homes(theorems: List[str], seen: dict) -> List[str]:
    """The modules these theorems are stated in."""
    modules = seen["project"].modules.values()
    stated: List[str] = []
    for name in theorems:
        # The file a theorem is stated in: the longest module that begins its name.
        home = max((m for m in modules if name.startswith(m + ".")), key=len, default=None)
        if home and home not in stated:
            stated.append(home)
    return stated


def draft(coqproject: str, theorems: List[str], seen: dict) -> dict:
    """The first trust.json of a project: as little as makes it open, with
    every key written out so that the file shows what can be set."""
    stated = _homes(theorems, seen)
    data = {
        "coqproject": coqproject,
        "theorems": theorems,
        "spec_modules": stated,
        "subjects": [],
        "trusted_libraries": seen["libraries"],
        "allowed_axioms": [],
        "allowed_rocq_args": [a for a in seen["args"] if a not in LOGIC_FLAGS],
        "agent_paths": [],
    }
    for name in data["spec_modules"] + data["trusted_libraries"]:
        if not MODULE.match(name):
            raise ToolError("'%s' is not a module name" % name)
    return data


def current(root: Path) -> Tuple[dict, str]:
    """The project's trust.json as written, and a hash of its text: a change
    is written only over the very text it was made from."""
    raw = (root / POLICY_FILE).read_bytes()
    try:
        data = json.loads(raw.decode("utf-8"))
    except ValueError as exc:
        raise ToolError("%s is not valid JSON: %s" % (root / POLICY_FILE, exc))
    if not isinstance(data, dict):
        raise ToolError("%s must contain a JSON object" % (root / POLICY_FILE))
    return data, hashlib.sha256(raw).hexdigest()


def change(data: dict, theorems: List[str], seen: dict) -> Tuple[dict, dict]:
    """A set-up project's trust.json with a new list of audited theorems,
    and what that changes.

    Only the list moves, and the spec grows by the modules the new theorems
    are stated in. Nothing is taken out of the spec when a theorem is: a
    module there is one only a person may edit, and dropping it would let an
    agent change a definition another theorem may still rest on. Every other
    key is kept as the person wrote it."""
    if not theorems:
        raise ToolError("at least one theorem has to stay audited")
    old = [t for t in data.get("theorems") or [] if isinstance(t, str)]
    spec = [m for m in data.get("spec_modules") or [] if isinstance(m, str)]
    added = [t for t in theorems if t not in old]
    removed = [t for t in old if t not in theorems]
    under = lambda m: any(m == s or m.startswith(s + ".") for s in spec)
    new_spec = [m for m in _homes(added, seen) if not under(m)]
    for name in new_spec:
        if not MODULE.match(name):
            raise ToolError("'%s' is not a module name" % name)
    out = dict(data)        # same keys, same order
    out["theorems"] = list(theorems)
    out["spec_modules"] = spec + new_spec
    return out, {"added": added, "removed": removed, "spec_added": new_spec}


def rewrite(root: Path, data: dict, base: str) -> Path:
    """Write a changed trust.json, refusing when the file changed since
    the change was made from it (someone edited it by hand meanwhile)."""
    path = root / POLICY_FILE
    _, now = current(root)
    if now != base:
        raise ToolError("%s changed since this was prepared; look at it again" % path)
    before = path.read_bytes()
    tmp = path.parent / (".%s.tmp" % path.name)
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    os.replace(str(tmp), str(path))
    try:
        Policy.load(root)   # what was written is a policy the tool accepts
    except Exception:
        path.write_bytes(before)
        raise
    return path


def write(root: Path, data: dict) -> Path:
    path = root / POLICY_FILE
    if path.exists():
        raise ToolError("%s already exists; edit it instead" % path)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    Policy.load(root)   # what was written is a policy the tool accepts
    # From now on the project keeps its own: what was compiled while it was
    # only being looked at comes along, so nothing is compiled twice.
    from .places import adopt
    from .toolchain import ensure_gitignore
    adopt(root)
    ensure_gitignore(root)
    return path
