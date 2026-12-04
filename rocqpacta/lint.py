"""Source-level checks that have to happen *before* anything is compiled.

The kernel-level facts (axioms, unchecked definitions) come from the plugin
and are authoritative. This module only covers what the kernel cannot see:
commands that run arbitrary code or reach outside the declared sources, and
characters that make source text read differently from what it is.
"""

from __future__ import annotations

import re
from typing import Dict, List

# Commands that execute foreign code or pull in files outside the source set.
# Compiling a file that contains one of these is already too late.
_BLOCKING = [
    (r"\bDeclare\s+ML\s+Module\b", "loads an OCaml plugin (arbitrary code)"),
    (r"\bAdd\s+(Rec\s+)?(LoadPath|ML\s+Path)\b", "changes the load path"),
    (r"(^|\.\s+)Load\s", "loads a file outside the declared sources"),
    (r"(^|\.\s+)Cd\s", "changes the working directory"),
    (r"(^|\.\s+)Redirect\s", "writes to an arbitrary file"),
    (r"(^|\.\s+)Drop\s*\.", "drops to the OCaml toplevel"),
]

# Worth a line in the report. Whether they matter is decided at kernel level.
_NOTES = [
    (r"\bAdmitted\s*\.", "Admitted"),
    (r"\badmit\s*\.", "admit"),
    (r"(^|\.\s+)(Axiom|Axioms|Conjecture|Parameter|Parameters)\s", "axiom or parameter"),
    (r"\bUnset\s+(Guard|Positivity|Universe)\s+Checking\b", "kernel check disabled"),
    (r"\bbypass_check\b", "kernel check bypassed"),
    (r"\bSet\s+Definitional\s+UIP\b", "definitional UIP"),
    (r"\bExtract\s+(Constant|Inductive|Inlined\s+Constant)\b", "extraction realizer (trusted when extracted)"),
]

# Bidirectional control characters ("Trojan Source").
_BIDI = set("‪‫‬‭‮⁦⁧⁨⁩‎‏؜")

_BIDI_RE = re.compile("[%s]" % "".join(sorted(_BIDI)))

_PLUGIN_NAME = re.compile(r'Declare\s+ML\s+Module\s+((?:"[^"]*"\s*)+)')


# The three things that change how what follows is read. Scanning jumps from
# one to the next: a character-by-character loop in Python costs seconds on a
# large project, on every analysis.
_MARK = re.compile(r'\(\*|\*\)|"')
_STRING = re.compile(r'"[^"]*(?:""[^"]*)*"?')
_NOT_NEWLINE = re.compile(r"[^\n]")


def strip_comments(text: str) -> str:
    """Blank out comments, keeping strings and line structure. Rocq comments
    nest, and a string inside a comment hides a closing marker."""
    out = []
    depth = 0
    pos = 0
    while True:
        m = _MARK.search(text, pos)
        stop = len(text) if m is None else m.start()
        if stop > pos:
            chunk = text[pos:stop]
            out.append(chunk if depth == 0 else _NOT_NEWLINE.sub(" ", chunk))
        if m is None:
            break
        mark = m.group()
        if mark == '"':
            string = _STRING.match(text, stop).group()
            out.append(string if depth == 0 else _NOT_NEWLINE.sub(" ", string))
            pos = stop + len(string)
        elif mark == "(*":
            depth += 1
            out.append("  ")
            pos = m.end()
        elif depth > 0:
            depth -= 1
            out.append("  ")
            pos = m.end()
        else:
            out.append("*)")
            pos = m.end()
    return "".join(out)


def _line(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


def lint_sources(sources: Dict[str, str], allowed_plugins: List[str]) -> dict:
    """sources: {relative path: text}. Returns {'errors': [...], 'notes': [...]}."""
    errors: List[dict] = []
    notes: List[dict] = []
    for path in sorted(sources):
        text = sources[path]
        for m in _BIDI_RE.finditer(text):
            errors.append({
                "file": path, "line": _line(text, m.start()),
                "what": "bidirectional control character U+%04X" % ord(m.group()),
                "why": "source text may display differently from what is compiled",
            })
        code = strip_comments(text)
        for pattern, why in _BLOCKING:
            for m in re.finditer(pattern, code, flags=re.MULTILINE):
                what = " ".join(m.group(0).split()).lstrip(". ")
                if what.startswith("Declare ML Module"):
                    names = _PLUGIN_NAME.match(code, m.start())
                    declared = re.findall(r'"([^"]*)"', names.group(1)) if names else []
                    if declared and all(d in allowed_plugins for d in declared):
                        continue
                    what = "Declare ML Module %s" % " ".join('"%s"' % d for d in declared)
                errors.append({"file": path, "line": _line(code, m.start()), "what": what, "why": why})
        for pattern, what in _NOTES:
            for m in re.finditer(pattern, code, flags=re.MULTILINE):
                notes.append({"file": path, "line": _line(code, m.end() - 1), "what": what})
    return {"errors": errors, "notes": notes}
