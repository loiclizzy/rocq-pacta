"""Words into Rocq: a statement said in plain language becomes a draft of a
definition or a theorem, and a hint said in plain language becomes proof
steps.

The writing is done by Claude Code, the assistant this machine already has
(see agents.py): it is asked once, without tools, and answers in a fixed
form. rocq-pacta still handles no key and calls no service of its own.

What comes back is a draft and is treated as one:

  a statement    is compiled by Rocq where it would go before it is shown,
                 and what Rocq says is given back to the writer until it
                 compiles (a few rounds). It is shown as written by an
                 agent, next to the writer's own reading of it, and reaches
                 the file only when the person adds it. A theorem goes in
                 as `Admitted`: stating it proves nothing.
  a question     where the words can be read in more than one way, the
                 writer asks instead of choosing: a short question with the
                 readings to pick from. The answers go back with the words.
  proof steps    are put on the proof desk as waiting steps. They run one
                 by one like any step a person typed, and the kernel says
                 which go through.

A larger result is not written as one statement but as an outline: what
the project already has that it can stand on, the definitions that are new,
the lemmas still to be proved, and the result itself with its proof from
those lemmas actually written. Rocq compiles the whole of it with the lemmas
admitted, so that the outline is checked by the kernel, not by anyone's
judgment: if the lemmas hold, the result holds. What is left is one lemma at
a time. The person reads the result and the new definitions; a lemma that
is wrong is either never proved or breaks the proof that uses it.

Nothing here adds to what is trusted: a statement added this way is read
and signed like any other, and a proof is whatever passes Qed.
"""

from __future__ import annotations

import json
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Callable, Dict, List, Optional

from . import agents
from .sentences import split_sentences
from .toolchain import ToolError

ROUNDS = 3              # how often the writer is given Rocq's answer and asked again
_SECONDS = 240

# A stand-in for the writer: fn(kind, system, prompt, schema) -> dict. Tests
# set it; nothing else does.
MODEL: Optional[Callable[[str, str, str, dict], dict]] = None


def available() -> dict:
    """Whether there is a writer on this machine."""
    if MODEL is not None:
        return {"ok": True, "via": "stand-in"}
    path = agents.find_claude()
    if not path:
        return {"ok": False, "why": "Claude Code is not installed on this machine. The Agents page says how to install it."}
    return {"ok": True, "via": path}


def _ask(kind: str, system: str, prompt: str, schema: dict) -> dict:
    if MODEL is not None:
        return MODEL(kind, system, prompt, schema)
    path = agents.find_claude()
    if not path:
        raise ToolError("Claude Code is not installed on this machine. The Agents page says how to install it.")
    # One question, no tools, none of the person's own tools, settings or
    # skills: only the text below goes out, and the answer is a form.
    command = [path, "-p", "--output-format", "json", "--tools", "", "--no-session-persistence",
               "--strict-mcp-config", "--disable-slash-commands", "--setting-sources", "",
               "--system-prompt", system, "--json-schema", json.dumps(schema)]
    with tempfile.TemporaryDirectory(prefix="rocq-pacta-words-") as tmp:     # not in the project: it reads no file
        try:
            proc = subprocess.run(command, input=prompt, cwd=tmp, capture_output=True, text=True, timeout=_SECONDS)
        except subprocess.TimeoutExpired:
            raise ToolError("Claude Code did not answer within %d seconds." % _SECONDS)
        except OSError as exc:
            raise ToolError("Claude Code could not be started: %s" % exc)
    try:
        reply = json.loads(proc.stdout)
    except ValueError:
        tail = (proc.stderr or proc.stdout or "").strip().splitlines()[-3:]
        raise ToolError("Claude Code gave no answer that can be read. " + " ".join(tail))
    if reply.get("is_error") or not isinstance(reply.get("structured_output"), dict):
        raise ToolError("Claude Code could not answer: %s" % (reply.get("result") or reply.get("subtype") or "no reason given"))
    return reply["structured_output"]


# ------------------------------------------------------------- a statement

SPEC_SCHEMA = {
    "type": "object",
    "properties": {
        "questions": {"type": "array", "items": {
            "type": "object",
            "properties": {"question": {"type": "string"},
                           "options": {"type": "array", "items": {"type": "string"}}},
            "required": ["question", "options"], "additionalProperties": False}},
        "kind": {"type": "string", "enum": ["theorem", "definition"]},
        "name": {"type": "string"},
        "rocq": {"type": "string"},
        "says": {"type": "string"},
    },
    "required": ["questions", "kind", "name", "rocq", "says"],
    "additionalProperties": False,
}

_SPEC_SYSTEM = """You turn a statement made in plain language into Rocq, for a project whose file you are shown.

Answer through the form only.

- If the words can honestly be read in more than one way that would give different Rocq (inclusive or exclusive bound, for all or for some, which of two existing definitions is meant, what happens in the empty case), do not choose: put up to three short questions in "questions", each with two to four concrete readings as "options", in the language the person wrote in, and leave "rocq" empty. Ask only what changes the Rocq. Do not ask again what has been answered.
- Otherwise leave "questions" empty and write the draft.
  - "kind": "theorem" for a claim to be proved, "definition" for a new notion (Definition, Fixpoint, Inductive, Record).
  - "rocq": for a theorem, exactly one sentence `Theorem name : statement.` with no proof and no Admitted. For a definition, the complete definition. Use the definitions and notations the file already has; add no Require, Axiom, Parameter or Hypothesis.
  - "name": the name you gave it, a valid Rocq identifier not already used in the file.
  - "says": one or two plain sentences saying exactly what the Rocq states, including every bound and premise, in the same language as the text under "What the person wants stated" (English words get an English reading). This is read next to the Rocq to check your reading: do not smooth over anything.
- If you are shown what Rocq answered to an earlier draft, correct the draft so that it compiles, without changing what it says."""

_FORBIDDEN = re.compile(r"^\s*(Axiom|Axioms|Parameter|Parameters|Hypothesis|Hypotheses|Conjecture|Variable|Variables|"
                        r"Declare|Require|From|Load|Cd|Extraction|Redirect|Drop|Admitted|Abort|Unset|Set)\b")
_NAME = re.compile(r"^[^\W\d][\w']*$")


def _spec_prompt(file: str, text: str, words: str, answers: List[dict], earlier: Optional[dict]) -> str:
    parts = ["The file the statement goes into, %s:\n\n```coq\n%s\n```" % (file, text),
             "What the person wants stated:\n\n%s" % words]
    if answers:
        parts.append("What was asked and answered so far:\n\n" + "\n".join(
            "- %s\n  -> %s" % (a["question"], a["answer"]) for a in answers))
    if earlier:
        parts.append("Your earlier draft:\n\n```coq\n%s\n```\n\nWhat Rocq answered:\n\n%s" % (earlier["rocq"], earlier["error"]))
    return "\n\n".join(parts)


def tidy(draft: dict) -> Optional[str]:
    """What is wrong with a draft before Rocq is asked; None when nothing is."""
    rocq = (draft.get("rocq") or "").strip()
    if not rocq:
        return "the draft is empty"
    if not _NAME.match(draft.get("name") or ""):
        return "'%s' is not a name Rocq accepts" % draft.get("name")
    sentences = split_sentences(rocq)
    if not sentences or sentences[-1].end < len(rocq.rstrip()):
        return "the draft does not end with a period"
    for s in sentences:
        hit = _FORBIDDEN.match(s.text)
        if hit:
            return "a draft may not contain %s: it states one thing and assumes nothing" % hit.group(1)
    if draft.get("kind") == "theorem" and (len(sentences) != 1 or not re.match(r"\s*(Theorem|Lemma)\b", sentences[0].text)):
        return "a theorem is exactly one sentence, `Theorem name : statement.`, with no proof"
    return None


def addition(draft: dict) -> str:
    """The text that goes into the file. A theorem is added unproved."""
    rocq = draft["rocq"].strip()
    return rocq + ("\nAdmitted." if draft["kind"] == "theorem" else "")


def place(text: str, added: str) -> str:
    """`text` with `added` at its end: before the `End` that closes the
    file's last module, when it ends with one, so that the addition can use
    what the module defines."""
    sentences = split_sentences(text)
    block = "\n" + added.rstrip() + "\n"
    if sentences and re.match(r"\s*End\s+[\w']+\s*\.$", sentences[-1].text):
        cut = sentences[-1].start
        head = text[:cut].rstrip("\n")
        return head + "\n" + block + "\n" + text[cut:]
    return text.rstrip("\n") + "\n" + block


def draft_spec(file: str, text: str, words: str, answers: List[dict],
               check: Callable[[str], Optional[str]]) -> dict:
    """{"questions": [...]} when the words need settling first; otherwise
    {"draft": {kind, name, rocq, says, added}, "error": what Rocq still says
    or None, "rounds": n}. `check(new file text)` compiles it."""
    earlier = None
    draft: Dict[str, object] = {}
    for round_ in range(1, ROUNDS + 1):
        reply = _ask("spec", _SPEC_SYSTEM, _spec_prompt(file, text, words, answers, earlier), SPEC_SCHEMA)
        questions = [q for q in reply.get("questions") or []
                     if isinstance(q, dict) and q.get("question") and len(q.get("options") or []) >= 2]
        if questions and not (reply.get("rocq") or "").strip():
            return {"questions": [{"question": q["question"], "options": list(q["options"])[:4]} for q in questions[:3]]}
        draft = {"kind": reply.get("kind") or "theorem", "name": (reply.get("name") or "").strip(),
                 "rocq": (reply.get("rocq") or "").strip(), "says": (reply.get("says") or "").strip()}
        error = tidy(draft)
        if error is None:
            draft["added"] = addition(draft)
            error = check(place(text, draft["added"]))
        if error is None:
            return {"draft": draft, "error": None, "rounds": round_}
        earlier = {"rocq": draft["rocq"], "error": error}
    return {"draft": draft, "error": earlier["error"] if earlier else "no draft", "rounds": ROUNDS}


# ------------------------------------------------------- a larger result

_DECLARED = re.compile(r"^\s*(?:#\[[^\]]*\]\s*)*(?:(?:Local|Global|Program|Polymorphic)\s+)*"
                       r"(Theorem|Lemma|Fact|Remark|Corollary|Proposition|Property|Definition|Fixpoint|CoFixpoint|"
                       r"Inductive|CoInductive|Variant|Record|Structure|Class|Instance)\s+([^\W\d][\w']*)")
_STATED = ("Theorem", "Lemma", "Fact", "Remark", "Corollary", "Proposition", "Property")
_ALL_AT_ONCE = 60000    # an index up to this many characters is shown whole
_LOOKED_UP = 60         # otherwise the writer names what it wants to see, at most this many


def index(root: Path, files: List[str]) -> List[dict]:
    """What the project already has, read from its sources: every definition
    and statement of `files`, with how it is written and the comment above
    it. [{name, kind, file, line, text, said}]"""
    from .sentences import doc_comment
    out: List[dict] = []
    for file in files:
        try:
            text = (root / file).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        sentences = split_sentences(text)
        for k, s in enumerate(sentences):
            hit = _DECLARED.match(s.text)
            if not hit:
                continue
            said = doc_comment(text, sentences, k)
            body = " ".join(s.text.split())
            out.append({"name": hit.group(2), "kind": hit.group(1), "file": file, "line": s.line_start,
                        "text": body if len(body) <= 500 else body[:500] + " …",
                        "said": said.splitlines()[0][:200] if said else None})
    return out


def within_reach(project, file: str, text_of: Callable[[str], str]) -> List[str]:
    """`file` and the project files it loads, directly or through others:
    only what is in these can be named in something added to `file`."""
    by_module = {module: path for path, module in project.modules.items()}
    seen, todo = [], [file]
    while todo:
        current = todo.pop()
        if current in seen:
            continue
        seen.append(current)
        for prefix, names in re.findall(r"(?:From\s+([\w.]+)\s+)?Require\s+(?:Import\s+|Export\s+)?([^.]*(?:\.[\w][^.]*)*)\.\s",
                                        text_of(current) + "\n"):
            for name in names.split():
                for full in ((prefix + "." + name) if prefix else name, name):
                    for module, path in by_module.items():
                        if module == full or module.endswith("." + full):
                            todo.append(path)
    return seen


PLAN_SCHEMA = {
    "type": "object",
    "properties": {
        "questions": SPEC_SCHEMA["properties"]["questions"],
        "look_up": {"type": "array", "items": {"type": "string"}},
        "existing": {"type": "array", "items": {"type": "string"}},
        "items": {"type": "array", "items": {
            "type": "object",
            "properties": {"kind": {"type": "string", "enum": ["definition", "lemma"]},
                           "name": {"type": "string"}, "rocq": {"type": "string"}, "says": {"type": "string"}},
            "required": ["kind", "name", "rocq", "says"], "additionalProperties": False}},
        "name": {"type": "string"},
        "rocq": {"type": "string"},
        "proof": {"type": "array", "items": {"type": "string"}},
        "says": {"type": "string"},
    },
    "required": ["questions", "look_up", "existing", "items", "name", "rocq", "proof", "says"],
    "additionalProperties": False,
}

_PLAN_SYSTEM = """You lay out a larger result for a Rocq project: not one statement, but the result together with what it stands on.

Answer through the form only. The result will be added at the end of the file you are shown; only what that file and the files it loads define can be named.

1. If you are shown only names of what the project has and need to see how some are stated before you can plan, list up to """ + str(_LOOKED_UP) + """ of those names in "look_up" and leave everything else empty. You will be asked again with them written out.
2. If the words can honestly be read in more than one way that would give a different result (which notion is meant, for all or for some, a bound, whether a premise is intended), put up to three short questions in "questions", each with two to four concrete readings as "options", in the language the person wrote in, and leave the rest empty.
3. Otherwise write the outline:
   - "existing": the names of definitions and lemmas the project already has that the result or its proof uses. Prefer these to writing anything new.
   - "items": what is new, in the order it must be written. "definition": a complete Definition, Fixpoint, Inductive or Record; keep new definitions few, a person has to read each one. "lemma": exactly one sentence `Lemma name : statement.`, no proof; state lemmas that are true and that someone can prove on their own, each a real step towards the result, not a restatement of it.
   - "name" and "rocq": the result itself, exactly one sentence `Theorem name : statement.`.
   - "proof": the proof of the result from the lemmas and from what the project has, as tactics, one sentence each. It is compiled with the new lemmas admitted, so it must really go through: this is what shows that the lemmas are enough. Keep it plain (intros, apply, rewrite, destruct, induction, eauto with the lemmas named).
   - "says" (of each item and of the result): one or two plain sentences saying exactly what the Rocq states, in the same language as the text under "What the person wants".
   - No Require, Axiom, Parameter, Hypothesis, admit or Admitted anywhere.
4. If you are shown what Rocq answered to an earlier outline, correct it so that it compiles, without changing what the result says."""


def _entry(e: dict) -> str:
    return "%s  (%s, %s:%d)%s" % (e["text"], e["kind"], e["file"], e["line"], ("  -- " + e["said"]) if e["said"] else "")


def _plan_prompt(file: str, text: str, words: str, answers: List[dict], known: List[dict],
                 shown: Optional[List[dict]], earlier: Optional[dict]) -> str:
    parts = ["The file the result goes into, %s:\n\n```coq\n%s\n```" % (file, text)]
    if shown is None:
        parts.append("What the project has that can be named here:\n\n" + "\n".join(_entry(e) for e in known))
    else:
        parts.append("Names of what the project has that can be named here:\n\n" + ", ".join(sorted({e["name"] for e in known})))
        if shown:
            parts.append("The ones you asked to see:\n\n" + "\n".join(_entry(e) for e in shown))
    parts.append("What the person wants:\n\n%s" % words)
    if answers:
        parts.append("What was asked and answered so far:\n\n" + "\n".join(
            "- %s\n  -> %s" % (a["question"], a["answer"]) for a in answers))
    if earlier:
        parts.append("Your earlier outline:\n\n```coq\n%s\n```\n\nWhat Rocq answered:\n\n%s" % (earlier["rocq"], earlier["error"]))
    return "\n\n".join(parts)


def skeleton(plan: dict, linked: bool = True) -> str:
    """The outline as Rocq: the new definitions, the lemmas admitted, and
    the result with its proof from them. `linked` False: the result admitted
    too, when no proof of it from the lemmas went through."""
    out: List[str] = []
    for item in plan["items"]:
        out.append(item["rocq"].strip() + ("\nAdmitted." if item["kind"] == "lemma" else ""))
    steps = [s for s in plan.get("proof") or [] if s.strip()]
    if linked and steps:
        out.append(plan["rocq"].strip() + "\nProof.\n" + "\n".join("  " + s.strip() for s in steps) + "\nQed.")
    else:
        out.append(plan["rocq"].strip() + "\nAdmitted.")
    return "\n\n".join(out)


def tidy_plan(plan: dict) -> Optional[str]:
    """What is wrong with an outline before Rocq is asked."""
    names = []
    for item in list(plan.get("items") or []) + [{"kind": "theorem", "name": plan.get("name"), "rocq": plan.get("rocq")}]:
        kind = "theorem" if item["kind"] in ("lemma", "theorem") else "definition"
        problem = tidy({"kind": kind, "name": item.get("name") or "", "rocq": item.get("rocq") or ""})
        if problem:
            return "%s: %s" % (item.get("name") or "an item", problem)
        names.append(item["name"])
    if len(set(names)) != len(names):
        return "two items of the outline have the same name"
    for step in plan.get("proof") or []:
        if _NO_STEP.match(step or ""):
            return "the proof of the result may not contain %s" % _NO_STEP.match(step).group(1)
    return None


def draft_plan(file: str, text: str, words: str, answers: List[dict], known: List[dict],
               check: Callable[[str], Optional[str]]) -> dict:
    """{"questions": [...]}, or {"plan": {existing, items, name, rocq, proof,
    says, added}, "linked": whether Rocq accepted the result's proof from
    the lemmas, "error": what Rocq still says or None, "rounds": n}.
    `check(text to add)` compiles it at the end of the file."""
    whole = sum(len(e["text"]) + len(e["said"] or "") + 40 for e in known) <= _ALL_AT_ONCE
    shown: Optional[List[dict]] = None if whole else []
    by_name: Dict[str, List[dict]] = {}
    for e in known:
        by_name.setdefault(e["name"], []).append(e)
    earlier = None
    plan: Dict[str, object] = {}
    looked = False
    round_ = 0
    while round_ < ROUNDS:
        reply = _ask("plan", _PLAN_SYSTEM, _plan_prompt(file, text, words, answers, known, shown, earlier), PLAN_SCHEMA)
        wanted = [n for n in reply.get("look_up") or [] if isinstance(n, str)]
        if shown is not None and wanted and not looked and not (reply.get("rocq") or "").strip():
            looked = True                                       # asked once; the next answer has to be a plan
            shown = [e for n in wanted[:_LOOKED_UP] for e in by_name.get(n.split(".")[-1], [])]
            continue
        round_ += 1
        questions = [q for q in reply.get("questions") or []
                     if isinstance(q, dict) and q.get("question") and len(q.get("options") or []) >= 2]
        if questions and not (reply.get("rocq") or "").strip():
            return {"questions": [{"question": q["question"], "options": list(q["options"])[:4]} for q in questions[:3]]}
        plan = {"existing": [n for n in reply.get("existing") or [] if isinstance(n, str)][:60],
                "items": [{"kind": i.get("kind"), "name": (i.get("name") or "").strip(), "rocq": (i.get("rocq") or "").strip(),
                           "says": (i.get("says") or "").strip()} for i in reply.get("items") or [] if isinstance(i, dict)][:40],
                "name": (reply.get("name") or "").strip(), "rocq": (reply.get("rocq") or "").strip(),
                "proof": [s.strip() if s.strip().endswith((".", "{", "}")) or re.match(r"^[-+*]+$", s.strip()) else s.strip() + "."
                          for s in reply.get("proof") or [] if isinstance(s, str) and s.strip()],
                "says": (reply.get("says") or "").strip()}
        error = tidy_plan(plan)
        if error is None:
            error = check(skeleton(plan))
        if error is None:
            plan["added"] = skeleton(plan)
            return {"plan": plan, "linked": True, "error": None, "rounds": round_}
        earlier = {"rocq": skeleton(plan), "error": error}
    # The proof of the result from the lemmas never went through. The statements may still
    # compile: then the outline can be kept, but nothing has shown that the lemmas are enough.
    if plan and tidy_plan(plan) is None and check(skeleton(plan, linked=False)) is None:
        plan["added"] = skeleton(plan, linked=False)
        return {"plan": plan, "linked": False, "error": earlier["error"], "rounds": round_}
    return {"plan": plan, "linked": False, "error": earlier["error"] if earlier else "no outline", "rounds": round_,
            "broken": True}


# ---------------------------------------------------------------- a proof

PROOF_SCHEMA = {
    "type": "object",
    "properties": {
        "steps": {"type": "array", "items": {"type": "string"}},
        "says": {"type": "string"},
    },
    "required": ["steps", "says"],
    "additionalProperties": False,
}

_PROOF_SYSTEM = """You turn what a person says about a proof into Rocq tactics, for the goal you are shown.

Answer through the form only.

- "steps": the tactics, in order, one sentence each, each ending with a period. Bullets and braces go with the tactic that follows them. Follow what the person said: if they gave an outline, write the tactics that carry it out, in their order; if they gave a hint, use it. Write only what continues from the goal shown: no Proof, no Qed, no Admitted, no admit, no new axiom.
- Each step will be run by Rocq one at a time and the person sees which go through, so prefer several plain steps to one long chain, and stop where you are no longer sure rather than guess a long tail.
- You may be shown the file the proof is in: use the lemmas it already has, by their names.
- "says": one or two plain sentences saying what the steps do, in the same language as the text under "What the person says". If nothing useful can be written, leave "steps" empty and say why."""

_NO_STEP = re.compile(r"^\s*[-+*{} ]*\s*(Proof|Qed|Defined|Admitted|Abort|admit|give_up|Axiom|Parameter|Require|From|Load|Cd)\b")


def proof_steps(statement: str, done: List[str], goals: str, words: str, error: str = "",
                context: str = "") -> dict:
    """{"steps": [...], "says": "..."}: what was said, as tactics that
    continue from `goals`. `context`: the file the proof is in."""
    prompt = "\n\n".join(p for p in [
        ("The file the proof is in:\n\n```coq\n%s\n```" % context) if context else "",
        "The statement being proved:\n\n```coq\n%s\n```" % statement,
        ("Steps already run:\n\n```coq\n%s\n```" % "\n".join(done)) if done else "",
        "The goal now:\n\n```\n%s\n```" % goals,
        ("The step that just failed, and what Rocq said:\n\n%s" % error) if error else "",
        "What the person says:\n\n%s" % words] if p)
    reply = _ask("proof", _PROOF_SYSTEM, prompt, PROOF_SCHEMA)
    steps = []
    for step in reply.get("steps") or []:
        step = (step or "").strip() if isinstance(step, str) else ""
        if not step:
            continue
        if _NO_STEP.match(step):
            break                       # what follows was written after something that may not be there
        steps.append(step if step.endswith((".", "{", "}")) or re.match(r"^[-+*]+$", step) else step + ".")
    return {"steps": steps, "says": (reply.get("says") or "").strip()}
