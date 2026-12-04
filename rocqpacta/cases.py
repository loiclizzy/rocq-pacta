"""Cases: questions about the spec that a person can answer without reading
Rocq.

Someone who knows the subject and not the language cannot read four hundred
definitions, but can say what should happen in a concrete situation. A case
is such a situation: an expression the kernel can evaluate, taken from an
`Example` of the project, and the value the definitions give it. The person
is shown the situation and a few possible answers, picks the one that should
come out, and only then sees which one the spec gives.

Nothing here is written by a model and nothing is translated:

  the situation    the left-hand side of an example, as the project wrote it;
  the spec's       what the kernel computes for it;
    answer
  the other        what the kernel computes for it after one small change to
    answers        a definition it depends on (`<` for `<=`, a branch flipped):
                   the answers a spec that is wrong in a likely way would
                   give. Where the answer's type has few values (yes or no,
                   one of a handful of cases), those values are offered too;
  the picture      when the situation ends in a number, the same question
                   asked for the numbers around it;
  situations       the same search, used to make questions: where a number
    nearby         next to an example's makes a changed definition answer
                   differently and no example of the project does, that
                   situation is asked too. It is the example with one
                   number changed, and is said to be;
  regularities     where the numbers around an example show one (the
                   result changes once, or repeats), the question is about
                   that: from which number on, after how many steps. One
                   such answer speaks for a whole range of inputs;
  claims           an example that states something without a value to
                   compute (`P x`, `~ P x`) and is proved: whether it holds
                   is asked as yes or no, and the proof is the answer.

So a choice between answers is a choice between two specs, and an answer that
agrees with the spec rules the other spec out. That is what the count on the
page means: how many small changes to the definitions the person's answers
tell apart from the definitions as they are.

Answers are kept in .trust/answers.json and in the event log. One is tied to
its question and to the spec's answer: change either and it no longer counts.
"""

from __future__ import annotations

import concurrent.futures
import datetime
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from pathlib import Path
from typing import Callable, Dict, List, Optional

from . import evidence, locate, mutate
from .closure import TrustBase
from .objects import Store
from .policy import Policy
from .sentences import _bare, outline, split_sentences
from .toolchain import (_BUILD_STATE, CommandLog, Project, ToolError, _cache_path, _topological,
                        ensure_gitignore, private_tree, read_sources, rocq_info, sha256_json,
                        tree_hash)

ANSWERS = ".trust/answers.json"
_FORMAT = "rocq-pacta-answers/1"
_POINTS = 16            # how many numbers a picture covers
_SECONDS = 40           # one file, one question sheet
_OPTIONS = 5
_lock = threading.Lock()


# ------------------------------------------------------------------ asking

def _skim(text: str) -> str:
    """The file with every proof that ends in Qed left out. What is asked for
    is what the definitions compute; a proof that a changed definition breaks
    must not stand in the way of asking."""
    sentences = split_sentences(text)
    skip = {}
    for proof in outline(sentences):
        if proof.terminator is not None and _bare(sentences[proof.terminator].text).startswith("Qed"):
            skip[proof.statement] = proof.terminator
    out: List[str] = []
    i = 0
    while i < len(sentences):
        out.append(sentences[i].text)
        if i in skip:
            out.append("Admitted.")
            i = skip[i] + 1
        else:
            i += 1
    return "\n".join(out) + "\n"


_QUESTION = r'''
Ltac rt_sw_%(i)d k g s n :=
  lazymatch n with
  | Corelib.Init.Datatypes.O => idtac
  | Corelib.Init.Datatypes.S ?m =>
    try (let v := eval vm_compute in (g s) in
         let a := eval cbv beta in (g s) in
         idtac "%(n)s BEGIN %(i)d sweep"; idtac k; idtac "%(n)s MID"; idtac s; idtac "%(n)s MID"; %(shown)s; idtac "%(n)s MID"; idtac v; idtac "%(n)s END");
    rt_sw_%(i)d k g constr:(Corelib.Init.Datatypes.S s) m
  end.
Ltac rt_at_%(i)d k g x :=
  let A := type of x in
  let A := eval hnf in A in
  lazymatch A with Corelib.Init.Datatypes.nat => idtac end;
  let x := eval vm_compute in x in
  let s := eval vm_compute in (Corelib.Init.Nat.sub x 4%%nat) in
  idtac "%(n)s BEGIN %(i)d point"; idtac k; idtac "%(n)s MID"; idtac x; idtac "%(n)s END";
  %(fn)s
  rt_sw_%(i)d k g s %(points)d%%nat.
Ltac rt_fx_%(i)d t :=
  lazymatch t with
  | ?f ?x => rt_fx_%(i)d f; rt_fx_%(i)d x
  | _ =>
    try (is_const t;
         let A := type of t in
         let A := eval hnf in A in
         lazymatch A with forall _, _ => fail | _ => idtac end;
         let v := eval vm_compute in t in
         idtac "%(n)s BEGIN %(i)d fixture"; idtac t; idtac "%(n)s MID"; idtac v; idtac "%(n)s END")
  end.
Ltac rt_q_%(i)d l :=
  %(full)s
  (let v := eval vm_compute in l in idtac "%(n)s BEGIN %(i)d answer"; idtac v; idtac "%(n)s END");
  try (lazymatch l with ?g ?x => rt_at_%(i)d 0%%nat g x end);
  try (lazymatch l with ?g ?x ?y => rt_at_%(i)d 1%%nat (fun v : Corelib.Init.Datatypes.nat => g v y) x end);
  try (lazymatch l with ?g ?x ?y ?z => rt_at_%(i)d 2%%nat (fun v : Corelib.Init.Datatypes.nat => g v y z) x end).
Goal True.
try (timeout %(seconds)d (
  let T := type of (@%(ex)s) in
  let T := eval cbv beta zeta in T in
  lazymatch T with
  | @Corelib.Init.Logic.eq _ ?l ?r =>
    rt_q_%(i)d l;
    (let w := eval vm_compute in r in idtac "%(n)s BEGIN %(i)d claimed"; idtac w; idtac "%(n)s END")
  | ?c ?b =>
    let B := type of b in
    lazymatch B with Corelib.Init.Datatypes.bool => rt_q_%(i)d b end
  end)).
Abort.
'''
_FULL = r'''idtac "%(n)s BEGIN %(i)d asked"; idtac l; idtac "%(n)s END";
  (let A := type of l in idtac "%(n)s BEGIN %(i)d type"; idtac A; idtac "%(n)s END");
  try (rt_fx_%(i)d l);'''
_ARGS_SWEPT = 3         # the numbers around each of the last three arguments
_IN_DATA = 9            # how rows are marked that come from a change inside an example's data
_EDITS = 12             # at most this many such changes for one example
_VARIANT = r'''
Goal True.
try (timeout 10 (let v := eval vm_compute in (%(text)s) in
  idtac "%(n)s BEGIN %(i)d sweep"; idtac "%(mark)d"; idtac "%(n)s MID"; idtac "%(j)d"; idtac "%(n)s MID"; idtac "-"; idtac "%(n)s MID"; idtac v; idtac "%(n)s END")).
Abort.
'''


def _sheet(asked: Dict[int, str], nonce: str, full: bool, extra: Optional[Dict[int, Dict[int, str]]] = None) -> str:
    """The questions, as Ltac appended to a copy of the file the examples are
    in. `asked`: {number: the example's name inside that file}. `extra`:
    {number: {j: a situation written out}}; they come last, so that one that
    cannot be read does not take the examples' own questions with it."""
    parts = []
    for i, name in sorted(asked.items()):
        parts.append(_QUESTION % {
            "i": i, "n": nonce, "ex": name, "points": _POINTS, "seconds": 20,
            "shown": "idtac a" if full else 'idtac "-"',
            "fn": ('idtac "%s BEGIN %d fn"; idtac k; idtac "%s MID"; idtac g; idtac "%s END";' % (nonce, i, nonce, nonce)) if full else "idtac;",
            "full": (_FULL % {"i": i, "n": nonce}) if full else ""})
    for i, texts in sorted((extra or {}).items()):
        if i in asked:
            for j, text in sorted(texts.items()):
                parts.append(_VARIANT % {"i": i, "n": nonce, "j": j, "text": text, "mark": _IN_DATA})
    return "\n".join(parts)


def _flat(text: str) -> str:
    return " ".join(text.split())


def _number(text: str) -> Optional[int]:
    digits = re.sub(r"\D", "", text.split("%")[0])
    return int(digits) if digits else None


def _read(output: str, nonce: str) -> Dict[int, dict]:
    """{example: {"asked", "type", "answer", "claimed", "fixtures",
    "points": {argument: number}, "near": {argument: [[number, asked, value]]},
    "point", "sweep"}}. Arguments are counted from the last one, which is 0;
    "point" and "sweep" are those of the last."""
    got: Dict[int, dict] = {}
    block = re.compile(re.escape(nonce) + r" BEGIN (\d+) (\w+)\n(.*?)\n" + re.escape(nonce) + " END", re.S)
    middle = "\n" + nonce + " MID\n"
    for m in block.finditer(output):
        entry = got.setdefault(int(m.group(1)), {"fixtures": {}, "sweep": [], "points": {}, "near": {}, "fns": {}})
        kind, parts = m.group(2), m.group(3).split(middle)
        if kind == "sweep" and len(parts) == 4:
            which, number = _number(parts[0]), _number(parts[1])
            if which is not None and number is not None:
                entry["near"].setdefault(which, []).append([number, _flat(parts[2]), _flat(parts[3])])
        elif kind == "point" and len(parts) == 2:
            which = _number(parts[0])
            if which is not None:
                entry["points"][which] = _number(parts[1])
        elif kind == "fn" and len(parts) == 2:
            which = _number(parts[0])
            if which is not None:
                entry["fns"][which] = _flat(parts[1])
        elif kind == "fixture" and len(parts) == 2:
            entry["fixtures"][_flat(parts[0]).strip("()")] = _flat(parts[1])
        elif len(parts) == 1:
            entry[kind] = _flat(parts[0])
    for entry in got.values():
        entry["point"] = entry["points"].get(0)
        entry["sweep"] = [[n, value] for n, _, value in entry["near"].get(0, [])]
    return got


def _ask(project: Project, cwd: Path, text: str, asked: Dict[int, str], full: bool,
         extra: Optional[Dict[int, Dict[int, str]]] = None) -> Optional[Dict[int, dict]]:
    """Put the questions to one version of a file. None: that version does
    not load, so it has no answers."""
    nonce = "@@rt" + uuid.uuid4().hex[:10]
    with tempfile.TemporaryDirectory(prefix="rocq-pacta-cases-") as tmp:
        sheet = Path(tmp) / "RocqPactaCases.v"
        sheet.write_text(_skim(text) + _sheet(asked, nonce, full, extra), encoding="utf-8")
        try:
            proc = subprocess.run(["rocq", "compile", "-q"] + project.load_args + project.extra_args + [str(sheet)],
                                  cwd=str(cwd), capture_output=True, text=True, timeout=_SECONDS * 3)
        except (OSError, subprocess.TimeoutExpired):
            return None
    got = _read(proc.stdout + proc.stderr, nonce)
    if proc.returncode != 0 and not got:
        return None
    return got


def _elsewhere(project: Project, src: Path, runs: Path, mutant, chain: List[str],
               text: str, asked: Dict[int, str], extra: Optional[dict] = None) -> Optional[Dict[int, dict]]:
    """The same questions when the change is in another file: that file and
    what lies between it and the examples are built again, proofs left out,
    in a copy of the build."""
    overlay = runs / (mutant.id + "-" + uuid.uuid4().hex[:6])
    try:
        mutate._overlay(src, overlay, set(chain), mutant)
        for file in chain:
            target = overlay / file
            source = mutant.text if file == mutant.file else (project.root / file).read_text(encoding="utf-8")
            if target.exists():
                target.unlink()         # it may be a link to the unchanged build: never write through it
            target.write_text(_skim(source), encoding="utf-8")
            try:
                proc = subprocess.run(["rocq", "compile", "-q"] + project.load_args + project.extra_args + [file],
                                      cwd=str(overlay), capture_output=True, text=True, timeout=_SECONDS * 3)
            except (OSError, subprocess.TimeoutExpired):
                return None
            if proc.returncode != 0:
                return None
        return _ask(project, overlay, text, asked, False, extra)
    finally:
        shutil.rmtree(str(overlay), ignore_errors=True)


# --------------------------------------------------------------- collecting

_HEAD = re.compile(r"^\(*\s*(@?[^\W\d][\w'.]*)")
_ARGS = re.compile(r"^Arguments\s+(\S+)\s+(.*)$", re.M)


def _params(pretty: str) -> Optional[List[str]]:
    """The names of a function's explicit arguments, from the line Rocq
    prints under its definition."""
    found = _ARGS.findall(pretty or "")
    if not found:
        return None
    names = []
    for token in re.sub(r"[()]", " ", found[-1][1]).split():
        token = token.split("%")[0]
        if not token or token in ("/", "&", ":", "simpl", "never", "nomatch") or token[0] in "{[":
            continue
        if re.match(r"^[^\W\d][\w']*$", token) or token == "_":
            names.append(token)
    return names or None


def _constants(pretty: str) -> List[str]:
    """The cases of an enumeration that stand alone, from its printed form."""
    out = []
    for line in (pretty or "").splitlines():
        m = re.match(r"^\s*(?:\||:=\s*\|?)\s*([^\W\d][\w']*)\s*(?::\s*(.*))?$", line)
        if m and "->" not in (m.group(2) or "") and "forall" not in (m.group(2) or ""):
            out.append(m.group(1))
    return out


def _decoys(answer: str, nodes: Dict[str, dict]) -> List[str]:
    """Other values of the answer's type, when it has only a few: yes or no,
    nothing, another case of the same enumeration."""
    bare = answer.strip()
    while bare.startswith("(") and bare.endswith(")"):
        bare = bare[1:-1].strip()
    if bare in ("true", "false"):
        return ["false" if bare == "true" else "true"]
    if bare.startswith("Some "):
        return ["None"]
    if re.match(r"^[^\W\d][\w'.]*$", bare):
        short = bare.split(".")[-1]
        prefix = bare[:len(bare) - len(short)]
        for node in nodes.values():
            if node.get("kind") != "inductive":
                continue
            printed = [p.split(".")[-1] for p in node.get("printed") or []]
            if short in printed[1:]:
                alone = _constants(node.get("pretty_full") or "")
                if short in alone and 1 < len(alone) <= 8:
                    return [prefix + c for c in alone if c != short]
    return []


def _derive(asked: Dict[str, dict], others: Dict[str, List[dict]], near: Dict[str, dict],
            limit: int) -> Dict[str, List[tuple]]:
    """Which situations next to the examples are worth asking about: those
    where a changed definition answers differently and that no question so
    far tells apart from the definitions as they are. Chosen one at a time,
    the one that tells the most apart first; at most two for an example."""
    told = {o["mutant"]["id"] for found in others.values() for o in found}
    picked: Dict[str, List[tuple]] = {}
    for _ in range(limit):
        best = None
        for name in sorted(near):
            if len(picked.get(name, [])) >= 2:
                continue
            for (which, n), by_answer in sorted(near[name].items()):
                if (which, n) in picked.get(name, []):
                    continue
                gain = {m["id"] for ms in by_answer.values() for m in ms} - told
                if not gain:
                    continue
                was = asked[name]["points"].get(which) or 0
                rank = (len(gain), -abs(n - was), -which, -n)
                if best is None or rank > best[0]:
                    best = (rank, name, which, n, gain)
        if best is None:
            break
        _, name, which, n, gain = best
        picked.setdefault(name, []).append((which, n))
        told |= gain
    return picked


_LITERAL = re.compile(r"(?<![\w.'%])\d+(?![\w.'%])")
_FAILED = re.compile(r"\bNone\b|err|invalid|fail|reject", re.I)


def _edits(asked: str, fixtures: Dict[str, str]) -> List[dict]:
    """The example's situation with one number inside its data changed by
    one: [{"text", "data", "field", "was", "value"}]. Data is a named value
    of the project that the example uses, small enough to be read."""
    out: List[dict] = []
    for name, value in sorted(fixtures.items()):
        place = re.search(r"(?<![\w.'])%s(?![\w'])" % re.escape(name), asked)
        if place is None or len(value) > 2000:
            continue
        for m in list(_LITERAL.finditer(value))[:_EDITS // 2]:
            was = int(m.group(0))
            label = re.search(r"([^\W\d][\w']*)\s*:=\s*$", value[:m.start()])
            for new in ([was + 1] if was == 0 else [was + 1, was - 1]):
                changed = value[:m.start()] + str(new) + value[m.end():]
                out.append({"text": asked[:place.start()] + "(" + changed + ")" + asked[place.end():],
                            "data": name, "field": label.group(1) if label else None, "was": was, "value": new})
                if len(out) >= _EDITS:
                    return out
    return out


def _regular(values: List[str]) -> Optional[tuple]:
    """A regularity in what consecutive numbers give: ("threshold", k) when
    the result changes exactly once, at the k-th of them, and ("period", p)
    when it repeats every p. None when there is neither, or too little to
    tell from."""
    if len(values) < 12 or len(set(values)) == 1:
        return None
    changes = [k for k in range(1, len(values)) if values[k] != values[k - 1]]
    if len(changes) == 1:
        return ("threshold", changes[0]) if 2 <= changes[0] <= len(values) - 3 else None
    for period in range(2, len(values) // 2 + 1):
        if all(values[k] == values[k - period] for k in range(period, len(values))):
            return ("period", period)
    return None


def _claim(raw: Optional[dict]) -> Optional[tuple]:
    """(what is claimed, whether it holds) for an example that is proved and
    states one thing about given values: no quantifier, no premise."""
    if not raw or not raw.get("proposition") or raw.get("binders") or raw.get("premises"):
        return None
    if raw.get("axioms") or raw.get("flags") or raw.get("body_kind") not in ("opaque", "transparent"):
        return None
    text = _flat(raw.get("statement") or "")
    holds = not raw.get("negative")
    if not holds:
        if not text.startswith("~"):
            return None
        text = text[1:].strip()
        depth = 0
        for k, ch in enumerate(text):       # one pair of brackets around the whole of it
            depth += ch == "("
            depth -= ch == ")"
            if depth == 0:
                if k == len(text) - 1 and text.startswith("("):
                    text = text[1:-1].strip()
                break
    if not text or len(text) > 4000:
        return None
    return text, holds


def _reach(examples_raw: Optional[List[dict]], nodes: Dict[str, dict],
           graph: Dict[str, dict]) -> Dict[str, set]:
    """{example: every definition its statement rests on}, followed through
    the kernel's dependencies. Only a change to one of these can change what
    the example's question is answered with."""
    out: Dict[str, set] = {}
    for e in examples_raw or []:
        if not e.get("found"):
            continue
        seen: set = set()
        stack = list(e.get("statement_deps") or [])
        while stack:
            key = stack.pop()
            if key in seen:
                continue
            seen.add(key)
            node = nodes.get(key)
            if node is not None:
                stack.extend(node.get("type_deps") or [])
                stack.extend(node.get("body_deps") or [])
            stack.extend((graph.get(key) or {}).get("uses") or [])
        out[e["name"]] = seen
    return out


def collect(root: Path, policy: Policy, project: Project, bases: Dict[str, TrustBase], dump: dict,
            examples_raw: Optional[List[dict]] = None, budget: float = 180.0,
            jobs: Optional[int] = None,
            report: Optional[Callable[[int, int], None]] = None) -> dict:
    """Every question the project's examples can be turned into, with the
    spec's answer and the answers of nearby specs. Cached by what it rests
    on: the sources, the toolchain, the audited theorems."""
    log = CommandLog()
    info = rocq_info(log)
    sources = read_sources(project)
    _, tree = tree_hash(sources)
    key = "cases-" + sha256_json([tree, policy.theorems, info["banner"], "cases/6"])
    cache = _cache_path(root, key)
    if cache.is_file():
        try:
            return json.loads(cache.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass

    examples = evidence.find_examples(project)
    by_file: Dict[str, List[dict]] = {}
    for e in examples:
        by_file.setdefault(e["file"], []).append(e)
    nodes = dump.get("nodes") or {}
    uses = _reach(examples_raw, nodes, (dump.get("graph") or {}).get("nodes") or {})
    # Taking a case out of an enumeration breaks every function that names
    # it: such a change has no answers to give.
    mutants = [m for m in mutate.plan(project, bases, dump["roots"])
               if m.operator != "drop a constructor"] if bases else []
    started = time.time()
    jobs = jobs or max(1, min(6, (os.cpu_count() or 2) - 1))
    ensure_gitignore(root)

    asked_all: Dict[str, dict] = {}     # example name -> what the spec says
    others: Dict[str, List[dict]] = {}  # example name -> [{"answer", "mutant"}]
    near: Dict[str, dict] = {}          # example name -> {(argument, number): {answer: [mutant]}}
    rows_by: Dict[str, dict] = {}       # example name -> {argument: [(mutant, {number: answer})]}
    edits_of: Dict[str, dict] = {}      # example name -> {j: the change inside its data}
    tried: Dict[str, int] = {}
    stats = {"alternatives_planned": 0, "alternatives_tried": 0, "did_not_load": 0, "out_of_time": 0}
    with private_tree(project, sources, root / ".trust" / "build", log,
                      store=Store.for_project(root)) as src:
        deps: Dict[str, List[str]] = json.loads((src / _BUILD_STATE).read_text(encoding="utf-8"))["//deps"]["deps"]
        order = _topological(deps)
        runs = root / ".trust" / "cases-run"
        shutil.rmtree(str(runs), ignore_errors=True)
        runs.mkdir(parents=True, exist_ok=True)

        tasks = []
        for file, found in sorted(by_file.items()):
            module = project.modules[file]
            text = (project.root / file).read_text(encoding="utf-8")
            numbered = {i: e["name"][len(module) + 1:] for i, e in enumerate(found)}
            base = _ask(project, src, text, numbered, True) or {}
            live = {}
            for i, e in enumerate(found):
                got = base.get(i)
                if got and got.get("answer") is not None and got.get("asked"):
                    asked_all[e["name"]] = got
                    live[i] = e
            if not live:
                continue
            # The examples' data with one number changed: asked of the definitions as they
            # are first, and only what they can answer is put to the changed ones.
            wanted = {i: {j: edit["text"] for j, edit in enumerate(_edits(base[i]["asked"], base[i]["fixtures"]))}
                      for i in live}
            wanted = {i: texts for i, texts in wanted.items() if texts}
            extra: Dict[int, Dict[int, str]] = {}
            if wanted:
                again = _ask(project, src, text, {i: numbered[i] for i in wanted}, False, wanted) or {}
                for i, texts in wanted.items():
                    rows = {n: v for n, _, v in (again.get(i) or {}).get("near", {}).get(_IN_DATA, [])}
                    plain = _FAILED.search(base[i]["answer"]) is not None
                    kept = {j: texts[j] for j, v in rows.items()
                            if j in texts and (plain or _FAILED.search(v) is None)}     # not one the change made invalid
                    if kept:
                        extra[i] = kept
                        base[i]["near"][_IN_DATA] = [[j, kept[j], rows[j]] for j in sorted(kept)]
                        edits_of[found[i]["name"]] = dict(enumerate(_edits(base[i]["asked"], base[i]["fixtures"])))
            needs = mutate._closure(deps, {file})
            for m in mutants:
                if m.file not in needs:
                    continue
                # Only the examples that rest on the changed definition can answer differently.
                mine = {i: numbered[i] for i, e in live.items()
                        if not uses or m.key in uses.get(e["name"], ())}
                if not mine:
                    continue
                chain = [] if m.file == file else [f for f in order
                                                   if f in mutate._dependents(deps, m.file) and f in needs and f != file]
                tasks.append((len(chain), file, text, found, mine, m, chain, {i: extra[i] for i in mine if i in extra}))
        tasks.sort(key=lambda t: (t[0], t[1], t[5].id))
        stats["alternatives_planned"] = len(tasks)
        deadline = started + budget
        done = [0]

        def one(task):
            _, file, text, found, mine, m, chain, more = task
            if time.time() > deadline:
                return task, "late"
            got = (_ask(project, src, m.text, mine, False, more) if not chain
                   else _elsewhere(project, src, runs, m, chain, text, mine, more))
            return task, got

        with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as pool:
            for task, got in pool.map(one, tasks):
                done[0] += 1
                if report:
                    report(done[0], len(tasks))
                _, file, text, found, mine, m, chain, _more = task
                if got == "late":
                    stats["out_of_time"] += 1
                    continue
                stats["alternatives_tried"] += 1
                if got is None:
                    stats["did_not_load"] += 1
                    continue
                for i in mine:
                    name = found[i]["name"]
                    tried[name] = tried.get(name, 0) + 1
                    value = (got.get(i) or {}).get("answer")
                    change = {"id": m.id, "key": m.key, "name": m.name, "file": m.file, "line": m.line,
                              "operator": m.operator, "before": m.before, "after": m.after}
                    if value is not None and value != asked_all[name]["answer"]:
                        others.setdefault(name, []).append({"answer": value, "mutant": change})
                    # The same change, asked about the numbers around the example's.
                    base = asked_all[name]
                    for which, rows in ((got.get(i) or {}).get("near") or {}).items():
                        spec = {n: v for n, _, v in base["near"].get(which, [])}
                        rows_by.setdefault(name, {}).setdefault(which, []).append((change, {n: v for n, _, v in rows}))
                        for n, _, v in rows:
                            if n in spec and v != spec[n] and n != base["points"].get(which):
                                near.setdefault(name, {}).setdefault((which, n), {}).setdefault(v, []).append(change)
        shutil.rmtree(str(runs), ignore_errors=True)

    # ---- what each question is about
    by_module = {module: path for path, module in project.modules.items()}
    known = {}
    for tb in bases.values():
        for item in tb.items.values():
            known.setdefault(item.name, (item.key, tb.theorem))
    where = locate.positions(root, project, list(known) + [e["name"] for e in examples])
    said = locate.comments(root, project, where)

    def about_of(e: dict, text: str) -> Optional[dict]:
        head = _HEAD.match(text)
        printed = head.group(1).lstrip("@") if head else None
        if not printed:
            return None
        exact = project.modules[e["file"]] + "." + printed
        names = [exact] if exact in known else [n for n in known if n.endswith("." + printed)]
        if len(names) != 1:
            return None
        key_, theorem = known[names[0]]
        return {"name": names[0], "key": key_, "theorem": theorem, "said": said.get(names[0]),
                "params": _params((nodes.get(key_) or {}).get("pretty_full") or ""),
                "where": where.get(names[0])}

    def grouped(found: List[dict]) -> List[dict]:
        by: Dict[str, List[dict]] = {}
        for other in found:
            by.setdefault(other["answer"], []).append(other["mutant"])
        return [{"answer": answer, "mutants": ms} for answer, ms in sorted(by.items())]

    def named(got: dict, asked: str) -> dict:
        return {name: value for name, value in got["fixtures"].items()
                if re.search(r"(?<![\w.'])%s(?![\w'])" % re.escape(name), asked) and len(value) < 60000}

    picked = _derive(asked_all, others, near, max(6, len(asked_all)))
    cases = []
    for e in examples:
        got = asked_all.get(e["name"])
        if got is None:
            continue
        about = about_of(e, got["asked"])
        common = {"example": e["name"], "short": e["short"], "file": e["file"], "line": e["line"],
                  "type": got.get("type"), "about": about, "tried": tried.get(e["name"], 0)}
        cases.append(dict(common, **{
            "id": sha256_json([e["name"], got["asked"], got["answer"]])[:16], "kind": "value", "derived": None,
            "said": said.get(e["name"]), "asked": got["asked"],
            "answer": got["answer"], "claimed": got.get("claimed"), "fixtures": named(got, got["asked"]),
            "point": got.get("point"), "sweep": got["sweep"],
            "alternatives": grouped(others.get(e["name"], [])),
            "decoys": _decoys(got["answer"], nodes),
        }))
        # The example with one number changed: a situation nobody wrote, where
        # a changed definition answers differently and no example does.
        for which, n in picked.get(e["name"], []):
            row = next((r for r in got["near"].get(which, []) if r[0] == n), None)
            if row is None or row[1] in ("", "-"):
                continue
            edit = edits_of.get(e["name"], {}).get(n) if which == _IN_DATA else None
            params = (about or {}).get("params") or []
            found = [{"answer": answer, "mutant": m}
                     for answer, ms in near[e["name"]][(which, n)].items() for m in ms]
            cases.append(dict(common, **{
                "id": sha256_json([e["name"], row[1], row[2]])[:16], "kind": "value",
                "derived": ({"argument": which, "value": edit["value"], "was": edit["was"], "param": edit["field"],
                             "data": edit["data"]} if edit else
                            {"argument": which, "value": n, "was": got["points"].get(which),
                             "param": params[-1 - which] if len(params) > which else None, "data": None}),
                "said": None, "asked": row[1], "answer": row[2], "claimed": None,
                "fixtures": named(got, row[1]), "point": None if edit else n,
                "sweep": [] if edit else [[k, v] for k, _, v in got["near"][which]],
                "alternatives": grouped(found), "decoys": _decoys(row[2], nodes),
            }))
    # Where the numbers around an example show a regularity, ask about that.
    seen_rules = set()
    for e in examples:
        got = asked_all.get(e["name"])
        if got is None or len(seen_rules) >= max(3, len(asked_all) // 3):
            continue
        about = about_of(e, got["asked"])
        params = (about or {}).get("params") or []
        for which, rows in sorted(got["near"].items()):
            if which >= _ARGS_SWEPT:
                continue
            fn = got["fns"].get(which)
            found = _regular([v for _, _, v in rows])
            if found is None or not fn or (fn, found) in seen_rules:
                continue
            seen_rules.add((fn, found))
            kind_, value = found
            first, answer = rows[0][0], str(value + rows[0][0] if kind_ == "threshold" else value)
            others_here: List[dict] = []
            for change, theirs in rows_by.get(e["name"], {}).get(which, []):
                seq = [theirs.get(n, v) for n, _, v in rows]
                if len(theirs) < len(rows):
                    continue                        # it did not answer everywhere: nothing to compare
                alt = _regular(seq)
                said_ = "never" if alt is None or alt[0] != kind_ else str(alt[1] + first if kind_ == "threshold" else alt[1])
                if said_ != answer:
                    others_here.append({"answer": said_, "mutant": change})
            near_values = ([value + first - 1, value + first + 1] if kind_ == "threshold"
                           else [v for v in (value - 1, value + 1, value * 2) if v > 1])
            f = fn if fn.startswith("(") and fn.endswith(")") else "(" + fn + ")"
            lemma = ("forall n : nat, %s (n + %d) = %s n" % (f, value, f) if kind_ == "period"
                     else "forall n : nat, n < %d -> %s n = %s" % (value + first, f, rows[0][2]))
            cases.append({
                "id": sha256_json([e["name"], "regular", which, kind_, answer, [v for _, _, v in rows]])[:16],
                "kind": "pattern", "derived": None,
                "pattern": {"type": kind_, "argument": which, "from": first, "to": rows[-1][0],
                            "param": params[-1 - which] if len(params) > which else None,
                            "start": rows[0][2], "lemma": lemma},
                "example": e["name"], "short": e["short"], "file": e["file"], "line": e["line"],
                "said": None, "asked": got["asked"], "type": "nat", "answer": answer, "claimed": None,
                "fixtures": named(got, got["asked"]), "point": None, "sweep": [[n, v] for n, _, v in rows],
                "about": about, "alternatives": grouped(others_here),
                "decoys": [str(v) for v in near_values] + ["never"], "tried": tried.get(e["name"], 0),
            })
    # Examples that state something and compute nothing: is it so, yes or no.
    raw_by = {r["name"]: r for r in examples_raw or [] if r.get("found")}
    for e in examples:
        claim = None if e["name"] in asked_all else _claim(raw_by.get(e["name"]))
        if claim is None:
            continue
        text, holds = claim
        answer = "holds" if holds else "does not hold"
        cases.append({
            "id": sha256_json([e["name"], text, answer])[:16], "kind": "claim", "derived": None,
            "example": e["name"], "short": e["short"], "file": e["file"], "line": e["line"],
            "said": said.get(e["name"]), "asked": text, "type": "Prop", "answer": answer, "claimed": None,
            "fixtures": {}, "point": None, "sweep": [], "about": about_of(e, text),
            "alternatives": [], "decoys": ["does not hold" if holds else "holds"], "tried": 0,
        })
    stats["derived"] = sum(1 for c in cases if c["derived"])
    stats["claims"] = sum(1 for c in cases if c["kind"] == "claim")
    stats["patterns"] = sum(1 for c in cases if c["kind"] == "pattern")

    # ---- what the questions reach: of the definitions a person is asked to
    # read, which does some example run through, and for which can an answer
    # tell a changed version from the one that is there.
    to_read = {}
    for tb in bases.values():
        for item in tb.items.values():
            if item.role in ("spec", "outside_spec", "subject") and item.kind != "inductive":
                to_read[item.key] = item.name
    asked_names = {c["example"] for c in cases}
    reached = set()
    for name in asked_names:
        reached |= uses.get(name, set())
    tested = {m.get("key") for c in cases for a in c["alternatives"] for m in a["mutants"]}
    coverage = {"of": len(to_read),
                "tested": sorted(to_read[k] for k in to_read if k in tested),
                "reached": sorted(to_read[k] for k in to_read if k in reached and k not in tested),
                "untouched": sorted(to_read[k] for k in to_read if k not in reached and k not in tested)}
    result = {"format": "rocq-pacta-cases/3", "tree_hash": tree, "cases": cases, "coverage": coverage,
              "examples": len(examples), "stats": stats, "seconds": round(time.time() - started, 1)}
    try:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(result), encoding="utf-8")
    except OSError:
        pass
    return result


# ------------------------------------------------------------------ answers

def load_answers(root: Path) -> dict:
    try:
        data = json.loads((root / ANSWERS).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"format": _FORMAT, "answers": {}}
    if data.get("format") != _FORMAT or not isinstance(data.get("answers"), dict):
        return {"format": _FORMAT, "answers": {}}
    return data


def stamp(root: Path) -> str:
    try:
        st = (root / ANSWERS).stat()
        return "%d-%d" % (st.st_mtime_ns, st.st_size)
    except OSError:
        return "none"


def _options(case: dict) -> List[dict]:
    """What is offered for a question, in an order that tells nothing: the
    spec's answer, the answers of nearby specs, and other values of the type."""
    seen = {case["answer"]: {"value": case["answer"], "from": "spec"}}
    for other in case["alternatives"]:
        seen.setdefault(other["answer"], {"value": other["answer"], "from": "change"})
    for value in case["decoys"]:
        seen.setdefault(value, {"value": value, "from": "type"})
    rest = [o for o in seen.values() if o["from"] != "spec"]
    rest.sort(key=lambda o: (o["from"] != "change", sha256_json([case["id"], o["value"]])))
    chosen = [seen[case["answer"]]] + rest[:_OPTIONS - 1]
    chosen.sort(key=lambda o: sha256_json([case["id"], "order", o["value"]]))
    return chosen


def answer(root: Path, raw: dict, case_id: str, choice: str, who: str) -> dict:
    """Record what a person says should come out. `choice` is one of the
    values offered, "?" for cannot tell, or "!" for none of these."""
    case = next((c for c in raw["cases"] if c["id"] == case_id), None)
    if case is None:
        raise ToolError("this question is no longer asked: the sources changed. Reload the page.")
    offered = [o["value"] for o in _options(case)]
    if choice not in offered and choice not in ("?", "!"):
        raise ToolError("that is not one of the answers offered")
    verdict = "unclear" if choice == "?" else "agree" if choice == case["answer"] else "differ"
    now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
    entry = {"choice": choice, "verdict": verdict, "who": who, "example": case["example"],
             "at": now.isoformat().replace("+00:00", "Z")}
    with _lock:
        data = load_answers(root)
        data["answers"][case_id] = entry
        path = root / ANSWERS
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        os.replace(str(tmp), str(path))
    return entry


def forget(root: Path, case_id: str) -> None:
    with _lock:
        data = load_answers(root)
        if data["answers"].pop(case_id, None) is not None:
            path = root / ANSWERS
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n", encoding="utf-8")
            os.replace(str(tmp), str(path))


def view(raw: dict, answers: dict, rows: Optional[Dict[str, int]] = None) -> dict:
    """The questions as the page shows them. Until a question is answered,
    what would give the answer away stays here: which option is the spec's,
    the picture, and what the example's author wrote above it."""
    given = answers["answers"]
    out = []
    ruled, could = set(), set()
    counts = {"agree": 0, "differ": 0, "unclear": 0, "open": 0}
    for case in raw["cases"]:
        mine = given.get(case["id"])
        options = _options(case)
        about = case["about"]
        module = about["name"].rsplit(".", 1)[0] if about else None
        entry = {
            "id": case["id"], "short": case["short"], "file": case["file"], "line": case["line"],
            "asked": case["asked"], "type": case["type"], "fixtures": case["fixtures"],
            "about": about, "options": [o["value"] for o in options],
            "kind": case.get("kind", "value"), "derived": case.get("derived"),
            "pattern": ({k: v for k, v in case["pattern"].items() if k != "lemma" or mine is not None}
                        if case.get("pattern") else None),
            "blind": len(options) > 1, "answered": mine,
            "row": (rows or {}).get(_library(about["name"], rows)) if about and rows else None,
        }
        for other in case["alternatives"]:
            could.update(m["id"] for m in other["mutants"])
        if mine is None:
            counts["open"] += 1
            if not entry["blind"]:
                entry["answer"] = case["answer"]        # nothing to choose between: it is shown and confirmed
        else:
            counts[mine["verdict"]] += 1
            entry.update({"answer": case["answer"], "said": case["said"], "point": case["point"],
                          "sweep": case["sweep"], "claimed": case["claimed"],
                          "origins": {o["value"]: o["from"] for o in options},
                          "changes": {a["answer"]: a["mutants"][:3] for a in case["alternatives"]}})
            if mine["verdict"] == "agree":
                for other in case["alternatives"]:
                    ruled.update(m["id"] for m in other["mutants"])
        out.append(entry)
    # The small situations first: a question that takes a whole network to
    # state is no place to start.
    out.sort(key=lambda c: (c["answered"] is not None,
                            len(c["asked"]) + sum(len(v) for v in c["fixtures"].values()),
                            c["file"], c["line"]))
    cover = raw.get("coverage") or {"of": 0, "tested": [], "reached": [], "untouched": []}
    return {"cases": out, "counts": counts, "total": len(out),
            "coverage": {"of": cover["of"], "tested": len(cover["tested"]), "reached": len(cover["reached"]),
                         "untouched": len(cover["untouched"]), "untouched_names": cover["untouched"][:40],
                         "reached_names": cover["reached"][:40]},
            "ruled_out": len(ruled), "could_rule_out": len(could),
            "stats": raw["stats"], "examples": raw["examples"], "seconds": raw["seconds"]}


def _library(name: str, rows: Dict[str, int]) -> Optional[str]:
    """The module of the architecture a name belongs to: its longest prefix
    that is one."""
    parts = name.split(".")
    for cut in range(len(parts) - 1, 0, -1):
        if ".".join(parts[:cut]) in rows:
            return ".".join(parts[:cut])
    return None
