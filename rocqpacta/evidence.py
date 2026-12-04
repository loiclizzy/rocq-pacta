"""Evidence about the spec: what suggests that a statement means what its
reviewer thinks it means.

A proof says the implementation satisfies the statement. Nothing in the
kernel says the statement is the one that was wanted; a person decides that
by reading. This module gathers what makes that reading easier to get right:

  examples   `Example` declarations of the project. Each is a small claim the
             kernel checked, shown next to the definitions it mentions: what
             the definition accepts, and what it rejects.
  uses       examples whose proof applies an audited theorem. One without
             premises left shows that the theorem's premises can hold.
  probes     two automatic checks per theorem: can trivial automation derive
             False from its premises (then it never applies), and can trivial
             automation prove it outright (then it may say very little).

None of this is proof and none of it is part of the trust base: adding an
example does not void a sign-off. An agent may write examples; what counts is
the statement, which a person reads and the kernel checked.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import time
import uuid
from pathlib import Path
from typing import Dict, List, Optional

from .closure import TrustBase
from .objects import Store
from .policy import Policy
from .sentences import _ATTRS, load, scopes
from .toolchain import (CommandLog, Project, ToolError, _cache_path, _module_of, ensure_gitignore,
                        ensure_plugin, parse_coqproject, plugin_source_hash, private_tree,
                        read_sources, rocq_info, sha256_json, tree_hash)

_EXAMPLE = re.compile(r"^%sExample\s+([^\W\d][\w']*)" % _ATTRS)
_PROBE_SECONDS = 3

# Items a reviewer has to read: an example about one of these is evidence.
_READ = ("spec", "outside_spec", "subject", "axiom")


def find_examples(project: Project) -> List[dict]:
    """Every `Example` of the project, under the name the kernel knows it by.
    Examples inside a module type or a functor have no such name and are left
    out."""
    found: List[dict] = []
    for file in project.files:
        _, sentences = load(project.root / file)
        where = None
        for index, sentence in enumerate(sentences):
            m = _EXAMPLE.match(sentence.text)
            if not m:
                continue
            if where is None:
                where = scopes(sentences)
            scope = where[index]
            if any(kind in ("Module Type", "Functor") for kind, _ in scope):
                continue
            inner = [name for kind, name in scope if kind == "Module"]
            found.append({"name": ".".join([project.modules[file]] + inner + [m.group(1)]),
                          "short": m.group(1), "file": file, "line": sentence.line_start})
    return found


# ------------------------------------------------------------------ driver


def _has_lia(project: Project, workdir: Path, scratch: Path, log: CommandLog) -> bool:
    """Is Stdlib's lia there? The probes are stronger with it, and a Require
    that fails would take the whole run down."""
    test = scratch / "TrustLia.v"
    test.write_text("From Stdlib Require Lia.\n", encoding="utf-8")
    proc = log.run(["rocq", "compile", "-q"] + project.load_args + project.extra_args + [test],
                   cwd=workdir, check=False)
    return proc.returncode == 0


def _driver(project: Project, theorems: List[str], examples: List[dict], out: Path,
            nonce: str, lia: bool) -> str:
    def quoted(p: Path) -> str:
        return '"%s"' % str(p).replace('"', '""')

    modules = {_module_of(t, project) for t in theorems}
    modules |= {project.modules[e["file"]] for e in examples}
    lines = ['Declare ML Module "rocq-pacta.plugin".']
    lines += ["Require %s." % m for m in sorted(modules)]
    lines.append("Trust Evidence %s \"%s\" %s ." % (
        quoted(out), ",".join(theorems), " ".join(e["name"] for e in examples)))

    # The probes. Each one is wrapped so that it can only answer yes or no:
    # whatever goes wrong inside counts as "no".
    last = " | Lia.lia" if lia else ""
    if lia:
        lines.append("From Stdlib Require Lia.")
    lines += [
        "Ltac rocq_pacta_refute := solve [ contradiction | discriminate | congruence | tauto%s ]." % last,
        "Ltac rocq_pacta_cheap := solve [ exact I | reflexivity | assumption | contradiction "
        "| discriminate | congruence | tauto%s ]." % last,
        "Goal True.",
    ]
    for index, name in enumerate(theorems):
        lines.append(
            'tryif (let t := type of (@%s) in assert t by (timeout %d (intros; exfalso; rocq_pacta_refute))) '
            'then idtac "%s vacuous %d" else idtac "%s open %d".'
            % (name, _PROBE_SECONDS, nonce, index, nonce, index))
        lines.append(
            'tryif (let t := type of (@%s) in assert t by (timeout %d (intros; hnf; intros; rocq_pacta_cheap))) '
            'then idtac "%s trivial %d" else idtac "%s substantial %d".'
            % (name, _PROBE_SECONDS, nonce, index, nonce, index))
    lines.append("Abort.")
    return "\n".join(lines) + "\n"


def collect(root: Path, policy: Policy, fresh: bool = False,
            build_dir: Optional[Path] = None) -> dict:
    """Examples and probe results for the project as it is on disk. Cached by
    the content of the sources, like the analysis."""
    log = CommandLog()
    info = rocq_info(log)
    project = parse_coqproject(root, policy)
    sources = read_sources(project)
    _, tree = tree_hash(sources)
    examples = find_examples(project)
    key = "evidence-" + sha256_json([tree, policy.theorems, info["banner"], plugin_source_hash(),
                                     [e["name"] for e in examples], "evidence/1"])
    cache = _cache_path(root, key)
    if not fresh and cache.is_file():
        try:
            return json.loads(cache.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass

    ocamlpath = ensure_plugin(log, info)
    private = build_dir or (root / ".trust" / "build")
    nonce = "rocq-pacta-" + uuid.uuid4().hex[:12]
    started = time.time()
    with private_tree(project, sources, private, log,
                      store=Store.for_project(root) if build_dir is None else None) as src:
        with tempfile.TemporaryDirectory(prefix="rocq-pacta-") as tmp:
            scratch = Path(tmp)
            out = scratch / "evidence.json"
            lia = _has_lia(project, src, scratch, log)
            driver = scratch / "TrustEvidence.v"
            driver.write_text(_driver(project, policy.theorems, examples, out, nonce, lia),
                              encoding="utf-8")
            env = dict(os.environ)
            env["OCAMLPATH"] = ocamlpath + (os.pathsep + env["OCAMLPATH"] if env.get("OCAMLPATH") else "")
            proc = log.run(["rocq", "compile", "-q"] + project.load_args + project.extra_args + [driver],
                           cwd=src, env=env)
            raw = json.loads(out.read_text(encoding="utf-8"))

    answers: Dict[int, Dict[str, bool]] = {}
    for line in (proc.stdout + proc.stderr).splitlines():
        parts = line.strip().split()
        if len(parts) == 3 and parts[0] == nonce and parts[2].isdigit():
            slot = answers.setdefault(int(parts[2]), {})
            if parts[1] in ("vacuous", "open"):
                slot["vacuous"] = parts[1] == "vacuous"
            elif parts[1] in ("trivial", "substantial"):
                slot["trivial"] = parts[1] == "trivial"

    shapes = {t["request"]: t for t in raw["theorems"]}
    theorems = {}
    for index, name in enumerate(policy.theorems):
        entry = dict(shapes.get(name, {}))
        entry.update({"vacuous": answers.get(index, {}).get("vacuous"),
                      "trivial": answers.get(index, {}).get("trivial")})
        theorems[name] = entry
    place = {e["name"]: e for e in examples}
    listed = []
    for e in raw["examples"]:
        e = dict(e)
        e.update({k: place[e["request"]][k] for k in ("file", "line", "short")})
        listed.append(e)
    result = {"format": "rocq-pacta-evidence-set/1", "tree_hash": tree, "examples": listed,
              "theorems": theorems, "lia": lia, "seconds": round(time.time() - started, 2)}
    try:
        cache.parent.mkdir(parents=True, exist_ok=True)
        ensure_gitignore(root)
        tmp_path = cache.with_suffix(".tmp")
        tmp_path.write_text(json.dumps(result), encoding="utf-8")
        os.replace(str(tmp_path), str(cache))
    except OSError:
        pass
    return result


# -------------------------------------------------------------------- view


def _problem(example: dict, policy: Policy) -> Optional[str]:
    """Why an example does not count, or None if it does."""
    if not example.get("found"):
        return "the kernel knows no constant of this name"
    if not example["proposition"]:
        return "it is data, not a statement"
    if example["body_kind"] not in ("opaque", "transparent"):
        return "it is not proved (Admitted or Axiom)"
    bad = [a for a in example["axioms"] if a not in policy.allowed_axioms]
    if bad:
        return "its proof rests on %s" % ", ".join(bad[:3])
    if example["flags"]:
        return "a kernel check was off: %s" % ", ".join(example["flags"][:2])
    return None


def view(raw: Optional[dict], tb: TrustBase, policy: Policy,
         mutants: Optional[dict] = None) -> dict:
    """The evidence that bears on one theorem."""
    read = {key: item for key, item in tb.items.items() if item.role in _READ}
    by_item: Dict[str, List[dict]] = {}
    uses: List[dict] = []
    ignored: List[dict] = []
    examples = raw["examples"] if raw else []
    for e in examples:
        problem = _problem(e, policy)
        if not e.get("found"):
            continue
        about = [k for k in e["statement_deps"] if k in read]
        applies = tb.key in e["uses"]
        if not about and not applies:
            continue
        entry = {"name": e["name"], "short": e["short"], "file": e["file"], "line": e["line"],
                 "statement": e["statement"], "negative": e["negative"],
                 "premises": e["premises"], "binders": e["binders"],
                 "digest": sha256_json(e["statement_canon"])}
        if problem:
            entry["problem"] = problem
            ignored.append(entry)
            continue
        for key in about:
            by_item.setdefault(key, []).append(entry)
        if applies:
            uses.append(entry)
    for entries in by_item.values():
        entries.sort(key=lambda x: (x["negative"], x["file"], x["line"]))
    uses.sort(key=lambda x: (x["premises"], x["file"], x["line"]))

    # Coverage is counted over what must be read in full: an example about a
    # subject says how it behaves, not what the statement means.
    must_read = sorted((i for i in read.values() if i.role in ("spec", "outside_spec")
                        and i.kind in ("definition", "inductive", "opaque_data")),
                       key=lambda i: i.name)
    without = [i.name for i in must_read if i.key not in by_item]

    shape = (raw or {}).get("theorems", {}).get(tb.theorem, {})
    premises = shape.get("premises", 0)
    conditional = premises > 0 and not shape.get("refutation")
    witnessed = any(u["premises"] == 0 for u in uses)
    # Notes say what the summary rows cannot: what a finding means.
    notes: List[dict] = []
    if raw is None:
        pass
    elif shape.get("vacuous"):
        notes.append({"level": "bad", "text": "Trivial automation derives False from the premises: "
                      "as stated, this theorem can never be applied."})
    elif conditional and not witnessed:
        notes.append({"level": "ask", "text": "No example applies this theorem with every premise "
                      "discharged, so nothing shows that its %s can hold%s."
                      % ("premise" if premises == 1 else "%d premises" % premises,
                         "" if premises == 1 else " together")})
    if shape.get("trivial"):
        notes.append({"level": "ask", "text": "Trivial automation proves this statement outright: "
                      "check that it is not weaker than intended."})

    result = {
        "available": raw is not None,
        "by_item": by_item,
        "uses": uses,
        "ignored": ignored,
        "premises": premises,
        "conditional": conditional,
        "witnessed": witnessed,
        "probe": {"vacuous": shape.get("vacuous"), "trivial": shape.get("trivial"),
                  "lia": (raw or {}).get("lia")},
        "coverage": {"with": len(must_read) - len(without), "of": len(must_read), "without": without},
        "notes": notes,
        "mutants": None,
    }
    if mutants is not None:
        from .mutate import for_theorem
        result["mutants"] = for_theorem(mutants, tb, (raw or {}).get("tree_hash"))
    return result


def digest(view_: dict) -> dict:
    """What a sign-off remembers of the evidence its reviewer saw: enough to
    say later that an example has gone or says something else."""
    seen: Dict[str, str] = {}
    for entries in view_["by_item"].values():
        for e in entries:
            seen[e["name"]] = e["digest"]
    for e in view_["uses"]:
        seen[e["name"]] = e["digest"]
    return {"examples": seen}


def lost(record: Optional[dict], view_: dict) -> List[str]:
    """Examples the reviewer saw that are gone or state something else now."""
    if not record or not view_["available"]:
        return []
    now = digest(view_)["examples"]
    out = []
    for name, value in sorted((record.get("evidence") or {}).get("examples", {}).items()):
        if name not in now:
            out.append("%s is gone" % name)
        elif now[name] != value:
            out.append("%s states something else now" % name)
    return out
