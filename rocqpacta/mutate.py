"""Mutation testing of the spec: which other definitions would nobody notice?

A mutant is one small change to the text of a definition that an audited
statement rests on: a `<=` made strict, a conjunction made a disjunction, a
constructor dropped. The project is rebuilt with it.

  noticed    something stopped compiling, and the report says what
  unnoticed  everything still compiles: no proof and no example in the
             project tells the mutant from the original
  invalid    the changed definition itself does not typecheck; not counted

Only "unnoticed" is a hard fact. A proof that breaks may break for reasons
that have nothing to do with meaning, so "noticed" does not show that the
definition is right. An unnoticed mutant shows that, at that spot, nothing
written so far depends on the definition saying what it says: either the spot
does not matter, or it has not been examined.

Mutants are run in copies of a build that this module keeps for itself, so
that a run can take its time without holding up anything else.
"""

from __future__ import annotations

import datetime
import json
import os
import re
import shutil
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from .closure import TrustBase
from .lint import _STRING, strip_comments
from .locate import split_name
from .policy import Policy
from .sentences import _ATTRS, scopes, split_sentences
from .objects import Store
from .toolchain import (BuildResult, CommandLog, Project, ToolError,
                        build_incremental, ensure_gitignore, parse_coqproject, private_tree,
                        read_sources, rocq_info, scan_dependencies, set_jobs, sha256_bytes,
                        sha256_json, tree_hash)
from .toolchain import jobs as toolchain_jobs

RESULTS = ".trust/mutate/results.json"
_FORMAT = "rocq-pacta-mutants/1"
_PRODUCTS = (".vo", ".vos", ".vok", ".glob")

_DEFINES = re.compile(
    r"^%s(Definition|Fixpoint|CoFixpoint|Function|Inductive|CoInductive|Variant|Record|"
    r"Structure|Class|Instance|Let|Example)\s+([^\W\d][\w']*)" % _ATTRS)
_STATES = re.compile(
    r"^%s(Theorem|Lemma|Fact|Remark|Corollary|Proposition|Property|Example|Definition|Fixpoint|"
    r"CoFixpoint|Function|Inductive|CoInductive|Variant|Record|Structure|Class|Instance|Let|"
    r"Goal|Canonical|Notation|Ltac|Hint|Module|Section)\b\s*([^\W\d][\w']*)?" % _ATTRS)
_PROVES = ("Theorem", "Lemma", "Fact", "Remark", "Corollary", "Proposition", "Property", "Goal")

# (label, pattern, replacement). Deliberately few and textual: each mutant has
# to be something a reader can take in at a glance.
_OPERATORS: List[Tuple[str, str, object]] = [
    ("and to or", r"/\\", "\\/"),
    ("or to and", r"\\/", "/\\"),
    ("<= to <", r"(?<![<=>:])<=(?![=>?])", "<"),
    ("< to <=", r"(?<![<=>:\-])<(?![=<>:?|\-])", "<="),
    (">= to >", r"(?<![<=>:\-])>=(?![=>?])", ">"),
    ("> to >=", r"(?<![<=>:|\-])>(?![=<>:?])", ">="),
    ("= to <>", r"(?<![:<>=!?~^|&+*/\-])=(?![=>?<])", "<>"),
    ("<> to =", r"<>", "="),
    ("== to !=", r"(?<![=!<>])==(?!=)", "!="),
    ("!= to ==", r"!=(?!=)", "=="),
    ("&& to ||", r"&&", "||"),
    ("|| to &&", r"\|\|", "&&"),
    ("<=? to <?", r"<=\?", "<?"),
    ("<? to <=?", r"(?<![<=])<\?", "<=?"),
    ("true to false", r"\btrue\b", "false"),
    ("false to true", r"\bfalse\b", "true"),
    ("True to False", r"\bTrue\b", "False"),
    ("False to True", r"\bFalse\b", "True"),
    ("forall to exists", r"\bforall\b", "exists"),
    ("exists to forall", r"\bexists\b", "forall"),
    ("le to lt", r"\ble\b", "lt"),
    ("lt to le", r"\blt\b", "le"),
    ("andb to orb", r"\bandb\b", "orb"),
    ("orb to andb", r"\borb\b", "andb"),
    ("min to max", r"\b(min|minn)\b", lambda m: m.group(1).replace("min", "max")),
    ("max to min", r"\b(max|maxn)\b", lambda m: m.group(1).replace("max", "min")),
    ("+ to -", r"(?<=\s)\+(?=\s)", "-"),
    ("- to +", r"(?<=\s)-(?=\s)", "+"),
    ("number + 1", r"(?<![\w.'])\d+(?![\w']|\.[\w+-])", lambda m: str(int(m.group(0)) + 1)),
]
_COMPILED = [(label, re.compile(pattern), repl) for label, pattern, repl in _OPERATORS]


@dataclass
class Mutant:
    id: str
    key: str            # the trust-base item it changes
    name: str           # that item's full name
    file: str
    line: int           # where the change is
    span: Tuple[int, int]   # lines of the changed definition, after the change
    operator: str
    before: str         # the line as it is
    after: str          # the line as changed
    text: str           # the whole file with the change


# ------------------------------------------------------------- generation


def _line_of(text: str, offset: int) -> str:
    start = text.rfind("\n", 0, offset) + 1
    end = text.find("\n", offset)
    return text[start:end if end >= 0 else len(text)].strip()


def _constructor_spans(code: str) -> List[Tuple[int, int]]:
    """Offsets of the constructor clauses of an inductive declaration, each
    with the bar that introduces it. Empty when there is nothing to drop
    safely (a single constructor, mutual types, a record)."""
    if not re.match(r"^%s(Inductive|CoInductive|Variant)\b" % _ATTRS, code):
        return []
    start = code.find(":=")
    if start < 0:
        return []
    start += 2
    depth = 0
    bars: List[int] = []
    i = start
    n = len(code)
    while i < n:
        c = code[i]
        if c == '"':
            i += len(_STRING.match(code, i).group())
            continue
        if c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
        elif depth == 0:
            if c == "|":
                bars.append(i)
            elif code.startswith("with", i) and not (code[i - 1].isalnum() or code[i - 1] == "_") \
                    and not (code[i + 4:i + 5].isalnum() or code[i + 4:i + 5] == "_"):
                return []
        i += 1
    end = len(code.rstrip())
    if code.rstrip().endswith("."):
        end -= 1
    spans: List[Tuple[int, int]] = []
    if not bars:
        return []
    if code[start:bars[0]].strip():
        spans.append((start, bars[0] + 1))        # first clause written without a bar
    for a, b in zip(bars, bars[1:] + [end]):
        spans.append((a, b))
    return spans if len(spans) >= 2 else []


def mutants_of(key: str, name: str, file: str, text: str, start: int, end: int) -> List[Mutant]:
    """Every mutant of the declaration at text[start:end]."""
    sentence = text[start:end]
    code = strip_comments(sentence)
    strings = [(m.start(), m.end()) for m in _STRING.finditer(code)]
    first_line = text.count("\n", 0, start) + 1
    found: List[Mutant] = []

    def add(operator: str, a: int, b: int, replacement: str, occurrence: int) -> None:
        if any(s <= a < e for s, e in strings):
            return
        if sentence[a:b] == replacement:
            return
        changed = sentence[:a] + replacement + sentence[b:]
        whole = text[:start] + changed + text[end:]
        at = start + a
        found.append(Mutant(
            id=sha256_json([file, name, operator, occurrence])[:12], key=key, name=name, file=file,
            line=text.count("\n", 0, at) + 1,
            span=(first_line, first_line + changed.count("\n")),
            operator=operator, before=_line_of(text, at),
            after=_line_of(whole, at) if replacement else "(removed)", text=whole))

    # Skip the name being declared: "le to lt" must not rename a definition.
    head = _DEFINES.match(code)
    skip_to = head.end() if head else 0
    for operator, pattern, repl in _COMPILED:
        for occurrence, m in enumerate(pattern.finditer(code, skip_to)):
            add(operator, m.start(), m.end(), repl(m) if callable(repl) else repl, occurrence)
    for occurrence, (a, b) in enumerate(_constructor_spans(code)):
        clause = " ".join(sentence[a:b].split())
        found.append(Mutant(
            id=sha256_json([file, name, "drop a constructor", occurrence])[:12], key=key, name=name,
            file=file, line=text.count("\n", 0, start + a) + 1,
            span=(first_line, first_line + (sentence[:a] + sentence[b:]).count("\n")),
            operator="drop a constructor", before=clause[:200], after="(removed)",
            text=text[:start + a] + text[start + b:]))
    found.sort(key=lambda m: (m.line, m.operator))
    return found


def plan(project: Project, bases: Dict[str, TrustBase], roots: List[dict],
         only: Optional[str] = None) -> List[Mutant]:
    """All mutants of the definitions the audited statements rest on, ordered
    so that a small budget is spread over many definitions: one mutant of
    each, starting with what the statements name directly, then a second of
    each, and so on."""
    direct = set()
    for root in roots:
        direct.update(root["statement_deps"])
    wanted: Dict[str, str] = {}
    for tb in bases.values():
        for item in tb.items.values():
            if item.role in ("spec", "outside_spec") and item.kind in ("definition", "inductive",
                                                                       "opaque_data"):
                wanted[item.key] = item.name
    if only:
        wanted = {k: n for k, n in wanted.items() if only in n}

    by_file: Dict[str, List[Tuple[str, str, List[str], str]]] = {}
    for key, name in wanted.items():
        where = split_name(project, name)
        if where is not None:
            by_file.setdefault(where[0], []).append((key, name, where[1], where[2]))

    groups: List[Tuple[tuple, List[Mutant]]] = []
    for file, entries in sorted(by_file.items()):
        text = (project.root / file).read_text(encoding="utf-8")
        sentences = split_sentences(text)
        where = scopes(sentences)
        declared: Dict[Tuple[tuple, str], int] = {}
        for index, sentence in enumerate(sentences):
            m = _DEFINES.match(sentence.text)
            if m:
                inner = tuple(n for kind, n in where[index] if kind == "Module")
                declared.setdefault((inner, m.group(2)), index)
        for key, name, inner, short in entries:
            index = declared.get((tuple(inner), short))
            if index is None:
                continue   # generated by another declaration (a projection, a scheme)
            sentence = sentences[index]
            found = mutants_of(key, name, file, text, sentence.start, sentence.end)
            if found:
                groups.append(((0 if key in direct else 1, name), found))
    groups.sort(key=lambda g: g[0])
    ordered: List[Mutant] = []
    depth = 0
    while True:
        layer = [g[depth] for _, g in groups if depth < len(g)]
        if not layer:
            break
        ordered.extend(layer)
        depth += 1
    return ordered


# ---------------------------------------------------------------- running


def _dependents(deps: Dict[str, List[str]], file: str) -> set:
    users: Dict[str, List[str]] = {}
    for f, needs in deps.items():
        for d in needs:
            users.setdefault(d, []).append(f)
    seen, stack = {file}, [file]
    while stack:
        for user in users.get(stack.pop(), []):
            if user not in seen:
                seen.add(user)
                stack.append(user)
    return seen


def _closure(deps: Dict[str, List[str]], files: set) -> set:
    seen, stack = set(files), list(files)
    while stack:
        for d in deps.get(stack.pop(), []):
            if d not in seen:
                seen.add(d)
                stack.append(d)
    return seen


def _overlay(base: Path, dest: Path, cone: set, mutant: Mutant) -> None:
    """A copy of the base build in which only the changed file and what
    depends on it will be rebuilt. Files are hard links where that is safe:
    nothing that the build writes is linked."""
    stale = set()
    for f in cone:
        stem = f[:-2]
        stale.update(stem + ext for ext in _PRODUCTS)
        folder, _, leaf = stem.rpartition("/")
        stale.add((folder + "/" if folder else "") + "." + leaf + ".aux")
    stale.add(mutant.file)
    for folder, _, names in os.walk(str(base)):
        rel_folder = os.path.relpath(folder, str(base))
        target = dest if rel_folder == "." else dest / rel_folder
        target.mkdir(parents=True, exist_ok=True)
        for leaf in names:
            rel = leaf if rel_folder == "." else Path(rel_folder, leaf).as_posix()
            if rel in stale:
                continue
            source = os.path.join(folder, leaf)
            # Hidden files at any level are caches and state that tools rewrite
            # in place: each copy gets its own.
            if leaf.startswith("."):
                shutil.copy2(source, str(target / leaf))
                continue
            try:
                os.link(source, str(target / leaf))
            except OSError:
                shutil.copy2(source, str(target / leaf))
    (dest / mutant.file).write_text(mutant.text, encoding="utf-8")


def _blame(overlay: Path, file: str, line: Optional[int]) -> dict:
    """The declaration that stopped compiling."""
    out = {"file": file, "line": line, "name": None, "kind": "file"}
    if line is None:
        return out
    try:
        sentences = split_sentences((overlay / file).read_text(encoding="utf-8"))
    except OSError:
        return out
    for sentence in sentences:
        if sentence.line_start > line:
            break
        m = _STATES.match(sentence.text)
        if m and m.group(1) not in ("Module", "Section", "Hint", "Notation", "Ltac"):
            word = m.group(1)
            out["name"] = m.group(2)
            out["kind"] = ("example" if word == "Example" else
                           "proof" if word in _PROVES else "definition")
    return out


def _run_one(mutant: Mutant, project: Project, base: Path, runs: Path, cone: set,
             limit: float, stop=None) -> Optional[dict]:
    if stop is not None and stop.is_set():
        return None     # asked to stop: what has not started does not start
    overlay = runs / mutant.id
    shutil.rmtree(str(overlay), ignore_errors=True)
    started = time.time()
    try:
        _overlay(base, overlay, cone, mutant)
        # Keep going past the first failure: a proof that breaks says little,
        # an example that breaks says more, and both may be there.
        built: BuildResult = build_incremental(project, overlay, CommandLog(), limit=limit,
                                               keep_going=True)
        outcome, by = "unnoticed", None
        if not built.ok:
            inside = any(e["file"] == mutant.file and e["line"] is not None
                         and mutant.span[0] <= e["line"] <= mutant.span[1] for e in built.errors)
            blames = [_blame(overlay, e["file"], e["line"]) for e in built.errors
                      if not e.get("timeout")]
            examples = [b for b in blames if b["kind"] == "example"]
            if inside:
                outcome = "invalid"
            elif blames:
                outcome, by = "noticed", (examples or blames)[0]
            else:
                outcome = "timeout"
                by = {"file": built.errors[0]["file"], "line": None, "name": None, "kind": "file"}
    finally:
        shutil.rmtree(str(overlay), ignore_errors=True)
    return {"id": mutant.id, "key": mutant.key, "name": mutant.name, "file": mutant.file,
            "line": mutant.line, "operator": mutant.operator, "before": mutant.before,
            "after": mutant.after, "outcome": outcome, "by": by,
            "seconds": round(time.time() - started, 1)}


def load(root: Path) -> dict:
    path = root / RESULTS
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("format") == _FORMAT:
            return data
    except (OSError, ValueError):
        pass
    return {"format": _FORMAT, "results": {}}


def _save(root: Path, data: dict) -> None:
    path = root / RESULTS
    path.parent.mkdir(parents=True, exist_ok=True)
    ensure_gitignore(root)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1, sort_keys=True), encoding="utf-8")
    os.replace(str(tmp), str(path))


def run(root: Path, policy: Policy, bases: Dict[str, TrustBase], roots: List[dict],
        only: Optional[str] = None, budget: Optional[int] = 40, jobs: Optional[int] = None,
        limit: float = 300, report: Optional[Callable[[int, int, dict], None]] = None,
        dry: bool = False, stop=None) -> dict:
    """Run up to `budget` mutants that have no current result yet (all of
    them when it is None). Returns what was planned, what was run now, and
    every current result. `stop` (a threading.Event) ends the run early:
    mutants already being built finish and are kept, the rest do not start."""
    log = CommandLog()
    info = rocq_info(log)
    project = parse_coqproject(root, policy)
    sources = read_sources(project)
    manifest, tree = tree_hash(sources)
    mutants = plan(project, bases, roots, only)
    stored = load(root)

    private = root / ".trust" / "mutate"
    ensure_gitignore(root)
    if jobs is not None:
        set_jobs(jobs)
    # Planning needs only which file requires which: listing what would run
    # compiles nothing.
    deps: Dict[str, List[str]] = scan_dependencies(project, root, log)

    cones: Dict[str, set] = {}
    keys: Dict[str, str] = {}
    for m in mutants:
        if m.file not in cones:
            cones[m.file] = _dependents(deps, m.file)
        relevant = sorted(_closure(deps, cones[m.file]) - {m.file})
        keys[m.id] = sha256_json([info["banner"], project.load_args, project.extra_args,
                                  [(f, manifest[f]) for f in relevant],
                                  sha256_bytes(m.text.encode("utf-8"))])
    current = {m.id: stored["results"][m.id] for m in mutants
               if stored["results"].get(m.id, {}).get("cache_key") == keys[m.id]}
    todo = [m for m in mutants if m.id not in current]
    if budget is not None:
        todo = todo[:budget]
    ran: List[dict] = []
    if not dry and todo:
        # The base is the project as it is, mostly copied from the store; it
        # has its own directory so that a long run does not hold the
        # analysis's lock. Each mutant then rebuilds only what depends on
        # the changed file, drawing on the same pool of compile slots.
        with private_tree(project, sources, private, log, store=Store.for_project(root)) as base:
            runs = private / "run"
            shutil.rmtree(str(runs), ignore_errors=True)
            runs.mkdir(parents=True, exist_ok=True)
            now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
            stamp = now.isoformat().replace("+00:00", "Z")
            with ThreadPoolExecutor(max_workers=max(1, toolchain_jobs())) as pool:
                futures = {pool.submit(_run_one, m, project, base, runs, cones[m.file], limit, stop): m
                           for m in todo}
                done = 0
                for future in as_completed(futures):
                    result = future.result()
                    if result is None:
                        continue
                    done += 1
                    result.update({"cache_key": keys[result["id"]], "tree_hash": tree,
                                   "ran_at": stamp})
                    ran.append(result)
                    current[result["id"]] = result
                    stored["results"][result["id"]] = result
                    _save(root, stored)     # a run that is interrupted keeps what it has
                    if report:
                        report(done, len(todo), result)
            shutil.rmtree(str(runs), ignore_errors=True)

    return {"planned": len(mutants), "definitions": len({m.key for m in mutants}),
            "todo": [{"id": m.id, "name": m.name, "file": m.file, "line": m.line,
                      "operator": m.operator, "before": m.before, "after": m.after}
                     for m in todo] if dry else [],
            "pending": len([m for m in mutants if m.id not in current]),
            "ran": ran, "current": [current[m.id] for m in mutants if m.id in current],
            "tree_hash": tree}


# ------------------------------------------------------------------- views


def summary(results: List[dict]) -> dict:
    counted = [r for r in results if r["outcome"] != "invalid"]
    noticed = [r for r in counted if r["outcome"] == "noticed"]
    return {
        "tried": len(counted),
        "noticed": len(noticed),
        "by_example": len([r for r in noticed if r["by"] and r["by"]["kind"] == "example"]),
        "timeout": len([r for r in counted if r["outcome"] == "timeout"]),
        "invalid": len(results) - len(counted),
        "survived": sorted((r for r in counted if r["outcome"] == "unnoticed"),
                           key=lambda r: (r["name"], r["line"], r["operator"])),
    }


def for_theorem(stored: dict, tb: TrustBase, tree: Optional[str] = None) -> dict:
    """The results that bear on one theorem. They are kept and shown after
    the sources change, and marked as such."""
    mine = [r for r in stored.get("results", {}).values() if r["key"] in tb.items]
    out = summary(mine)
    out["stale"] = bool(tree) and any(r.get("tree_hash") != tree for r in mine)
    return out


__all__ = ["Mutant", "plan", "run", "load", "summary", "for_theorem", "mutants_of", "ToolError"]
