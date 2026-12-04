"""Text rendering shared by the command line and the MCP server."""

from __future__ import annotations

import os
import sys
from typing import List, Optional

from . import store
from .closure import TrustBase

_COLORS = {"green": "32", "yellow": "33", "red": "31", "bold": "1", "dim": "2"}


def color(text: str, name: str) -> str:
    if not sys.stdout.isatty() or os.environ.get("NO_COLOR"):
        return text
    return "\033[%sm%s\033[0m" % (_COLORS[name], text)


def indent(text: str, by: int = 4) -> str:
    pad = " " * by
    return "\n".join(pad + line if line else line for line in text.strip().splitlines())


def plural(n: int, word: str) -> str:
    return "%d %s%s" % (n, word, "" if n == 1 else "s")


STATE_COLOR = {"signed": "green", "stale": "yellow", "unsigned": "yellow"}




def proof_line(tb: TrustBase) -> str:
    if not tb.proved:
        return color("NOT PROVED", "red")
    axioms = [a for a in tb.assumptions if a["kind"] == "axiom"]
    return "proved, %s" % ("no axioms" if not axioms else plural(len(axioms), "axiom"))


def signoff_line(record: Optional[dict], tb: TrustBase) -> str:
    st = store.state(record, tb)
    label = color(st, STATE_COLOR[st])
    if record is None:
        return label
    return "%s (%s, %s)" % (label, record.get("reviewer", "?"), record.get("signed_at", "?")[:10])


_SHOWN = 3  # examples printed under one definition; the rest are counted


def _example_lines(entry: dict) -> List[str]:
    label = "not " if entry["negative"] else "e.g."
    first, *rest = (entry["statement"].strip() or "?").splitlines()
    lines = ["      %s  %s : %s" % (color(label, "dim"), entry["short"], first)]
    lines += ["              " + line for line in rest]
    return lines


def evidence_lines(tb: TrustBase, record: Optional[dict], ev: dict) -> List[str]:
    """The summary a reviewer sees before the definitions."""
    from .evidence import lost
    out = [color("Evidence", "bold") + " - not proof: what suggests the statement means what you think"]
    if not ev["available"]:
        out.append("    not collected")
        return out
    probe = ev["probe"]
    if probe["vacuous"]:
        premises = color("contradict each other", "red")
    elif ev["conditional"]:
        premises = "shown to hold by an example" if ev["witnessed"] else "no contradiction found"
    else:
        premises = "none"
    out.append("    premises    %s" % premises)
    out.append("    statement   %s" % (color("provable by trivial automation", "yellow")
                                       if probe["trivial"] else "not provable by trivial automation"))
    if ev["uses"]:
        out.append("    applied in  %s" % plural(len(ev["uses"]), "example"))
        for entry in ev["uses"][:_SHOWN]:
            out.extend(_example_lines(entry))
    cov = ev["coverage"]
    if cov["of"]:
        out.append("    examples    %d of %s to read %s one" % (
            cov["with"], plural(cov["of"], "definition"), "has" if cov["with"] == 1 else "have"))
    else:
        out.append("    examples    nothing to read besides the statement")
    m = ev["mutants"]
    if m is None or not m["tried"]:
        out.append("    mutants     not run (rocq-pacta mutate)")
    else:
        text = "%s tried, %d would go unnoticed" % (plural(m["tried"], "alternative"), len(m["survived"]))
        if m["stale"]:
            text += color(" (run before the sources last changed)", "yellow")
        out.append("    mutants     " + text)
    if ev["ignored"]:
        out.append("    not counted %s: %s" % (
            plural(len(ev["ignored"]), "example"),
            "; ".join("%s (%s)" % (e["short"], e["problem"]) for e in ev["ignored"][:3])))
    gone = lost(record, ev)
    if gone:
        out.append("    " + color("since the sign-off", "yellow") + "  " + "; ".join(gone[:4]))
    for note in ev["notes"]:
        out.append("  %s %s" % (color("!" if note["level"] == "bad" else "?",
                                      "red" if note["level"] == "bad" else "yellow"), note["text"]))
    return out


def _item_evidence(item, ev: Optional[dict]) -> List[str]:
    """Examples and unnoticed alternatives, printed under a definition."""
    if not ev or not ev["available"]:
        return []
    out: List[str] = []
    entries = ev["by_item"].get(item.key, [])
    for entry in entries[:_SHOWN]:
        out.extend(_example_lines(entry))
    if len(entries) > _SHOWN:
        out.append("      " + color("and %s" % plural(len(entries) - _SHOWN, "more example"), "dim"))
    if ev["mutants"]:
        for mutant in ev["mutants"]["survived"]:
            if mutant["key"] == item.key:
                out.append("      " + color("unnoticed alternative", "yellow")
                           + " (%s, line %d):" % (mutant["operator"], mutant["line"]))
                out.append("        - " + mutant["before"])
                out.append("        + " + mutant["after"])
    return out


def sheet(tb: TrustBase, record: Optional[dict], explicit: bool, list_trusted: bool,
          evidence: Optional[dict] = None) -> str:
    """Everything a reviewer has to read for one theorem."""
    out: List[str] = []
    out.append(color(tb.theorem, "bold"))
    out.append("  proof       %s" % proof_line(tb))
    out.append("  sign-off    %s" % signoff_line(record, tb))
    out.append("  trust hash  %s" % tb.trust_hash)
    out.append("  to review   %s" % plural(tb.review_lines, "line"))

    def text_of(item) -> str:
        return (item.text_explicit if explicit and item.text_explicit else item.text) or ""

    out.append("")
    out.append(color("Statement", "bold") + (" (notations and implicit arguments expanded)" if explicit else ""))
    out.append(indent(tb.statement_explicit if explicit else tb.statement))

    if evidence is not None:
        out.append("")
        out.extend(evidence_lines(tb, record, evidence))

    subjects = tb.by_role("subject")
    if subjects:
        out.append("")
        out.append(color("Subjects", "bold") + " - what the theorem is about, as declared in "
                   "trust.json. Only the type is trusted; the body may change.")
        for item in subjects:
            out.append(indent(text_of(item)))
            out.extend(_item_evidence(item, evidence))

    for role, title in (("spec", "Spec definitions - read these"),
                        ("outside_spec", "Definitions OUTSIDE the spec modules that shape the "
                                         "statement - read these too")):
        group = tb.by_role(role)
        if group:
            out.append("")
            out.append(color(title, "bold"))
            if role == "outside_spec" and tb.candidates:
                out.append(color(indent(
                    "The statement names %s directly. If the theorem verifies %s rather than "
                    "relies on %s,\nlist %s under \"subjects\" in trust.json: then only the "
                    "type is trusted." % (
                        ", ".join(tb.candidates),
                        "it" if len(tb.candidates) == 1 else "them",
                        "it" if len(tb.candidates) == 1 else "them",
                        "it" if len(tb.candidates) == 1 else "them")), "dim"))
            for item in group:
                out.append("  " + color("-- %s (%s)" % (item.name, item.kind.replace("_", " ")), "dim"))
                out.append(indent(text_of(item)))
                out.extend(_item_evidence(item, evidence))

    out.append("")
    out.append(color("Assumptions", "bold") + " - what the proof takes for granted")
    if tb.assumptions:
        for a in tb.assumptions:
            out.append("  " + color("-- %s (%s)" % (a["name"], a["kind"].replace("_", " ")), "dim"))
            item = tb.items.get(a.get("key") or "")
            if item is not None:
                out.append(indent(text_of(item)))
    else:
        out.append("    none")

    trusted = tb.by_role("trusted")
    out.append("")
    out.append(color("Trusted libraries", "bold") + " - hashed, not shown: %s"
               % plural(len(trusted), "definition"))
    if trusted:
        if list_trusted:
            for item in trusted:
                out.append("  " + color("-- %s (%s)" % (item.name, item.kind.replace("_", " ")), "dim"))
                out.append(indent(text_of(item)))
        else:
            out.append(indent(", ".join(i.name for i in trusted)))

    for label, messages, tone in (("error", tb.errors, "red"), ("warning", tb.warnings, "yellow")):
        if messages:
            out.append("")
            for m in messages:
                out.append("  %s: %s" % (color(label, tone), m))
    return "\n".join(out)


def diff_body(d: dict) -> List[str]:
    out: List[str] = []

    def block(lines: List[str], fallback: List[str]) -> None:
        if lines:
            out.append(indent("\n".join(lines), 6))
        elif fallback:
            out.append("      (prints the same; the difference is below notation level)")
            out.append(indent("\n".join(fallback), 6))
        else:
            out.append("      (no visible difference: classification or kernel flags changed)")

    if d["statement"]:
        out.append("  statement changed")
        block(d["statement"]["diff"], d["statement"]["diff_explicit"])
    for entry in d["changed"]:
        moved = ""
        if entry.get("old_role") and entry["old_role"] != entry["role"]:
            moved = " (was %s, now %s)" % (entry["old_role"], entry["role"])
        out.append("  changed   %s%s" % (entry["name"], moved))
        block(entry["diff"], entry["diff_explicit"])
    for entry in d["added"]:
        out.append("  added     %s (%s)" % (entry["name"], entry["role"]))
        if entry["role"] != "trusted" and entry.get("text"):
            out.append(indent(entry["text"], 6))
    for entry in d["removed"]:
        out.append("  removed   %s" % entry["name"])
    for a in d["assumptions_added"]:
        out.append("  new assumption      %s" % a)
    for a in d["assumptions_removed"]:
        out.append("  dropped assumption  %s" % a)
    return out


def render_diff(theorem: str, record: dict, d: dict) -> str:
    head = "%s: %s since the sign-off by %s on %s" % (
        color(theorem, "bold"), color("changed", "yellow"),
        record.get("reviewer", "?"), record.get("signed_at", "?")[:10])
    return "\n".join([head] + diff_body(d))


def render_impact(impact: List[dict]) -> str:
    """What a change set would do to each audited theorem."""
    out: List[str] = []
    for entry in impact:
        before, after = entry["before"], entry["after"]
        name = color(entry["theorem"], "bold")
        if after is None:
            out.append("%s: no longer audited" % name)
            continue
        if before is None:
            out.append("%s: %s" % (name, "proved" if after["proved"] and not after["errors"]
                                   else "not clean: " + "; ".join(after["errors"][:2])))
            continue
        if before["trust_hash"] == after["trust_hash"]:
            out.append("%s: trust base unchanged" % name)
        else:
            what = "SIGNED trust base would change" if entry["signed_before"] else "trust base would change"
            out.append("%s: %s" % (name, color(what, "yellow")))
            if entry["diff"]:
                out.extend(diff_body(entry["diff"]))
        fresh = [e for e in after["errors"] if e not in before["errors"]]
        for e in fresh:
            out.append("  %s %s" % (color("new problem:", "red"), e))
        gone = [e for e in before["errors"] if e not in after["errors"]]
        for e in gone:
            out.append("  resolved: %s" % e)
    return "\n".join(out)


def render_submit(result: dict) -> str:
    out: List[str] = []
    listing = ["  %-8s %s%s" % (c["kind"], c["path"],
                                " (%s)" % c["why"] if c["owner"] == "protected" else "")
               for c in result["changes"]]
    if result["refreshed"]:
        out.append("Updated from the project (you had not changed them): %s"
                   % ", ".join(result["refreshed"]))
    if result["outcome"] == "nothing":
        out.append("Nothing to submit: the workspace matches the project.")
    elif result["outcome"] == "rejected":
        out.append(color("Rejected.", "red") + " Nothing was applied.")
        out.append(result["error"] or "")
    elif result["outcome"] == "applied":
        out.append(color("Applied to the project:", "green"))
        out.extend(listing)
        out.append(render_impact(result["impact"]))
    else:
        out.append(color("Not applied: a person has to approve this.", "yellow")
                   + " Proposal %s was created." % result["proposal"])
        out.append("Why:")
        out.extend("  - " + r for r in result["reasons"])
        out.append("Change set:")
        out.extend(listing)
        out.append("What the reviewer will be shown:")
        out.append(render_impact(result["impact"]))
    return "\n".join(line for line in out if line)


def render_proposal(proposal: dict, current: dict, everything: bool) -> str:
    """current: {path: text or None} as the project is now."""
    import difflib
    out = ["%s  %s" % (color("Proposal " + proposal["id"], "bold"), proposal["status"]),
           "  created   %s, workspace %s%s" % (
               proposal["created_at"], proposal.get("workspace"),
               ", by %s" % proposal["author"] if proposal.get("author") else ""),
           "  the agent says (not verified): %s" % (proposal.get("message") or "(nothing)")]
    if proposal.get("decided_by"):
        out.append("  decided   %s by %s%s" % (
            proposal["decided_at"], proposal["decided_by"],
            ": " + proposal["decision_note"] if proposal.get("decision_note") else ""))
    out += ["", color("Needs approval because", "bold")]
    out += ["  - " + r for r in proposal["reasons"]]
    out += ["", color("Files", "bold")]
    for c in proposal["changes"]:
        protected = c["owner"] == "protected"
        out.append("  %-8s %s%s" % (c["kind"], c["path"], " (%s)" % c["why"] if protected else " (agent-owned)"))
        old = (current.get(c["path"]) or "").splitlines()
        new = (proposal["files"].get(c["path"]) or "").splitlines()
        delta = list(difflib.unified_diff(old, new, "project", "proposed", lineterm="", n=2))[2:]
        if protected or everything:
            out.append(indent("\n".join(delta), 6) if delta else "      (no textual change)")
        else:
            out.append("      %d changed lines, not shown (--all)"
                       % sum(1 for l in delta if l[:1] in "+-"))
    out += ["", color("Effect on the audited theorems", "bold"), render_impact(proposal["impact"])]
    return "\n".join(out)
