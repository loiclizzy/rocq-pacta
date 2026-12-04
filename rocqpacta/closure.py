"""From the kernel dump to the trust base of one theorem.

The trust base is what a person has to believe for the theorem to mean what
they think it means: the statement, every definition the statement depends
on, and the axioms the proof uses. Its hash is what gets signed.

Roles of the items in a trust base:

  spec          defined in a human-owned spec module; must be read
  outside_spec  shapes the statement's meaning but is defined outside the spec
                modules; must be read, and is reported as a layering problem
  subject       what the theorem is *about* (e.g. the function being
                verified). Only its type is part of the trust base: the body
                can change freely as long as the theorem is re-proved.
                Declared in the policy ("subjects"), never inferred: whether
                `f` in `P (f x)` is the thing verified or the model the
                property is stated against is a human's call
  axiom         an assumption; its statement must be read
  trusted       defined in a library taken on trust (hashed, not listed)

Kinds come from the kernel: definition, inductive, opaque_proof (a lemma: only
its statement matters), opaque_data (a Qed-ended definition of data), axiom,
sealed (hidden behind a module signature, but implemented), primitive, symbol.
"""

from __future__ import annotations

import difflib
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from .policy import Policy
from .toolchain import sha256_json

# Kinds whose body is part of their meaning.
_FULL_KINDS = ("definition", "inductive", "opaque_data")
REVIEW_ROLES = ("spec", "outside_spec", "subject", "axiom")
_NAMED = 3  # definitions of one module named individually in a warning

_UNSAFE_ASSUMPTIONS = {
    "positivity_assumed": "an inductive type was accepted without the positivity check",
    "guardedness_assumed": "a fixpoint was accepted without the termination check",
    "type_in_type": "universe checking was disabled",
    "definitional_uip": "definitional UIP is in use",
    "section_variable": "the theorem depends on an open section variable",
}


@dataclass
class Item:
    key: str
    name: str
    kind: str
    role: str
    mode: str          # 'full' (type and body) or 'type'
    library: str
    digest: str
    text: Optional[str]
    text_explicit: Optional[str]
    flags: List[str]


@dataclass
class TrustBase:
    theorem: str
    key: str
    body_kind: str
    statement: str
    statement_explicit: str
    statement_canon: str
    statement_digest: str
    items: Dict[str, Item]
    assumptions: List[dict]
    trust_hash: str
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    # Definitions the statement names directly that could be declared as
    # subjects; shown as a hint, never acted on.
    candidates: List[str] = field(default_factory=list)

    @property
    def proved(self) -> bool:
        return self.body_kind in ("opaque", "transparent")

    def by_role(self, role: str) -> List[Item]:
        return sorted((i for i in self.items.values() if i.role == role), key=lambda i: i.name)

    @property
    def review_lines(self) -> int:
        lines = len(self.statement.splitlines())
        for item in self.items.values():
            if item.role in REVIEW_ROLES and item.text:
                lines += len(item.text.strip().splitlines())
        return lines


def _non_ascii(name: str) -> str:
    return ", ".join("U+%04X" % ord(c) for c in name if ord(c) > 127)


def build_trust_base(dump: dict, root: dict, policy: Policy) -> TrustBase:
    nodes = dump["nodes"]

    def node(key: str) -> dict:
        try:
            return nodes[key]
        except KeyError:
            raise RuntimeError("dump is incomplete: no node for %s" % key)

    declared = set(policy.subjects)

    def eligible(key: str) -> bool:
        # A type or a predicate cannot be a subject: its body is its meaning.
        n = node(key)
        return n["kind"] in ("definition", "sealed") and not n["arity"]

    def subject_candidate(key: str) -> bool:
        return node(key)["name"] in declared and eligible(key)

    # Subjects: term-level definitions the policy declares and the statement
    # itself mentions (directly, or in another subject's type).
    subjects = set()
    full_roots = {a["key"] for a in root["assumptions"] if a.get("key")}
    stack = list(root["statement_deps"])
    while stack:
        key = stack.pop()
        if key in subjects or key in full_roots:
            continue
        if subject_candidate(key):
            subjects.add(key)
            stack.extend(node(key)["type_deps"])
        else:
            full_roots.add(key)

    # Everything else is followed through its body. A candidate that is also
    # reached this way is not a mere subject: its body shapes the meaning of
    # a definition, so it is read in full.
    full = set()
    stack = list(full_roots)
    while stack:
        key = stack.pop()
        if key in full:
            continue
        full.add(key)
        n = node(key)
        stack.extend(n["type_deps"])
        if n["kind"] in _FULL_KINDS:
            stack.extend(n["body_deps"])
    notes: List[str] = []
    for key in sorted(subjects & full):
        notes.append("%s is declared as a subject, but a definition in the trust base uses "
                     "it, so its body is part of the meaning and is read in full"
                     % node(key)["name"])
    for key in sorted(full):
        if node(key)["name"] in declared and not eligible(key):
            notes.append("%s is declared as a subject but is a type, a predicate or not a "
                         "definition: its body is its meaning, so it is read in full"
                         % node(key)["name"])
    subjects -= full
    candidates = sorted(node(k)["name"] for k in root["statement_deps"]
                        if k in full and eligible(k) and policy.classify(node(k)["library"]) == "other")

    assumptions = [dict(a) for a in root["assumptions"]]
    assumed = {a["key"] for a in assumptions if a.get("key")}
    items: Dict[str, Item] = {}
    for key in sorted(subjects | full):
        n = node(key)
        cls = policy.classify(n["library"])
        if key in subjects:
            role, mode = "subject", "type"
        elif n["kind"] == "axiom":
            role, mode = "axiom", "type"
            if key not in assumed:
                # A parameter mentioned by the statement is an assumption even
                # if the proof never unfolds it.
                assumptions.append({"kind": "axiom", "name": n["name"], "key": key})
                assumed.add(key)
        else:
            role = {"spec": "spec", "trusted": "trusted", "other": "outside_spec"}[cls]
            mode = "full" if n["kind"] in _FULL_KINDS else "type"
        if mode == "full" and n.get("pretty_full"):
            text, text_explicit = n["pretty_full"], n.get("pretty_full_explicit")
        else:
            text, text_explicit = n["pretty_type"], n.get("pretty_type_explicit")
        digest = sha256_json({
            "key": key, "kind": n["kind"], "role": role, "mode": mode,
            "type": n["type_canon"],
            "body": n["body_canon"] if mode == "full" else None,
            "flags": sorted(n["flags"]),
        })
        items[key] = Item(key=key, name=n["name"], kind=n["kind"], role=role, mode=mode,
                          library=n["library"], digest=digest, text=text,
                          text_explicit=text_explicit, flags=list(n["flags"]))

    assumptions.sort(key=lambda a: (a["kind"], a["name"]))
    statement_digest = sha256_json({"statement": root["statement_canon"]})
    trust_hash = sha256_json({
        "format": "rocq-pacta-base/1",
        "theorem": root["key"],
        "statement": root["statement_canon"],
        "items": sorted([k, i.digest] for k, i in items.items()),
        "assumptions": sorted([a["kind"], a.get("key") or a["name"]] for a in assumptions),
        "flags": sorted(root["flags"]),
    })

    tb = TrustBase(theorem=root["request"], key=root["key"], body_kind=root["body_kind"],
                   statement=root["statement"], statement_explicit=root["statement_explicit"],
                   statement_canon=root["statement_canon"],
                   statement_digest=statement_digest, items=items, assumptions=assumptions,
                   trust_hash=trust_hash, candidates=candidates)
    _evaluate(tb, root, policy)
    tb.warnings.extend(notes)
    return tb


def _evaluate(tb: TrustBase, root: dict, policy: Policy) -> None:
    err, warn = tb.errors.append, tb.warnings.append

    if root["name"] != root["request"]:
        err("the name %s resolves to %s; list the full name in the policy"
            % (root["request"], root["name"]))
    if not tb.proved:
        err("not proved: %s is declared without a proof (Axiom, Parameter or Admitted)"
            % tb.theorem)
    for flag in root["flags"]:
        err("the theorem was accepted with a kernel check disabled: %s" % flag)

    for a in tb.assumptions:
        if a["kind"] == "axiom":
            if a["name"] not in policy.allowed_axioms:
                err("depends on axiom %s, which the policy does not allow" % a["name"])
        else:
            err("%s: %s" % (_UNSAFE_ASSUMPTIONS.get(a["kind"], a["kind"]), a["name"]))

    # One line per module once a module has more than a few: a real statement
    # can rest on hundreds of definitions, and a warning per definition buries
    # the warnings that are about something else.
    outside: Dict[str, List[str]] = {}
    for item in tb.by_role("outside_spec"):
        outside.setdefault(item.library, []).append(item.name)
    for library, names in sorted(outside.items()):
        if len(names) <= _NAMED:
            for name in names:
                warn("%s shapes the meaning of the statement but is defined outside the spec "
                     "modules (%s)" % (name, library))
        else:
            short = [n[len(library) + 1:] if n.startswith(library + ".") else n for n in names]
            warn("%d definitions in %s shape the meaning of the statement, and %s is not a "
                 "spec module (%s, ...)" % (len(names), library, library, ", ".join(short[:_NAMED])))

    for item in tb.items.values():
        for flag in item.flags:
            err("%s was accepted with a kernel check disabled: %s" % (item.name, flag))
        if item.kind == "symbol":
            err("%s is a rewrite-rule symbol; rewrite rules are outside the trusted logic"
                % item.name)
        if item.kind == "opaque_data" and item.role != "trusted":
            warn("%s is opaque data: its value matters but statements cannot unfold it"
                 % item.name)
        if item.kind == "sealed" and item.role in ("spec", "outside_spec"):
            warn("%s is sealed behind a module signature: its body is hidden, so its "
                 "meaning rests on the lemmas that module exports" % item.name)
        odd = _non_ascii(item.name)
        if odd and item.role != "trusted":
            warn("%s contains non-ASCII characters (%s): check for look-alike identifiers"
                 % (item.name, odd))

    if policy.classify(root["library"]) != "spec":
        warn("the statement of %s is written in %s, which is not a spec module"
             % (tb.theorem, root["library"]))


# --------------------------------------------------------------------- diff


def _udiff(old: Optional[str], new: Optional[str]) -> List[str]:
    a = (old or "").strip().splitlines()
    b = (new or "").strip().splitlines()
    return [line for line in difflib.unified_diff(a, b, "signed", "current", lineterm="", n=2)][2:]


def diff_against(record: dict, tb: TrustBase) -> dict:
    """What changed in the trust base since the sign-off in `record`."""
    old_items: Dict[str, dict] = record.get("items", {})
    result = {"statement": None, "added": [], "removed": [], "changed": [],
              "assumptions_added": [], "assumptions_removed": []}

    if record.get("statement_digest") != tb.statement_digest:
        result["statement"] = {
            "diff": _udiff(record.get("statement"), tb.statement),
            "diff_explicit": _udiff(record.get("statement_explicit"), tb.statement_explicit),
        }

    for key, item in sorted(tb.items.items(), key=lambda kv: kv[1].name):
        old = old_items.get(key)
        if old is None:
            result["added"].append({"name": item.name, "role": item.role, "text": item.text})
        elif old["digest"] != item.digest:
            entry = {"name": item.name, "role": item.role, "old_role": old.get("role"),
                     "diff": _udiff(old.get("text"), item.text),
                     "diff_explicit": _udiff(old.get("text_explicit"), item.text_explicit)}
            result["changed"].append(entry)
    for key, old in sorted(old_items.items(), key=lambda kv: kv[1].get("name", kv[0])):
        if key not in tb.items:
            result["removed"].append({"name": old.get("name", key), "role": old.get("role")})

    def ident(a: dict) -> str:
        return "%s %s" % (a["kind"], a["name"])

    before = {ident(a) for a in record.get("assumptions", [])}
    after = {ident(a) for a in tb.assumptions}
    result["assumptions_added"] = sorted(after - before)
    result["assumptions_removed"] = sorted(before - after)
    return result
