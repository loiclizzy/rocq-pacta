"""Split a .v file into sentences, well enough to step through it.

A sentence ends at a period followed by whitespace or the end of the file,
outside comments and strings. Bullets and braces are left attached to the
sentence that follows them: the toplevel accepts several sentences in one
chunk, so a coarser split only makes positions and error locations coarser.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import List, Optional

_PROOF_START = re.compile(r"^Proof(\s+(using|with)\b[^.]*)?\s*\.$", re.S)
_ATTRS = r"(?:#\[[^\]]*\]\s*)*(?:(?:Local|Global|Program|Polymorphic|Monomorphic|Private)\s+)*"
_DECL = (r"(?:Theorem|Lemma|Fact|Remark|Corollary|Proposition|Property|Example|"
         r"Definition|Instance|Fixpoint|Let)")


@dataclass
class Sentence:
    start: int        # offset of the first character
    end: int          # offset just past the terminating period
    line_start: int   # 1-based
    line_end: int
    text: str


# A string, or a run of periods that is followed by white space or the end.
_STOP = re.compile(r'"[^"]*(?:""[^"]*)*"?|\.+(?=\s|\Z)')
_INK = re.compile(r"\S")


def split_sentences(text: str) -> List[Sentence]:
    # Comments are blanked first (offsets are kept), so that only strings and
    # periods are left to look at, and the scan can jump between them.
    from .lint import strip_comments
    code = strip_comments(text)
    out: List[Sentence] = []
    n = len(text)
    after = 0          # end of the previous sentence
    line, counted = 1, 0
    for m in _STOP.finditer(code):
        if code[m.start()] == '"':
            continue
        end = m.end()
        # "x .. y" (two periods) is notation syntax; "tac..." ends a sentence.
        # A period glued to a comment ("Qed.(* x *)") is not a terminator.
        if end - m.start() == 2 or (end < n and not text[end].isspace()):
            continue
        start = _INK.search(code, after).start()
        line += text.count("\n", counted, start)
        first = line
        line += text.count("\n", start, end - 1)
        counted = end - 1
        out.append(Sentence(start=start, end=end, line_start=first, line_end=line,
                            text=text[start:end]))
        after = end
    return out


_LOADED: dict = {}


def load(path) -> tuple:
    """(text, sentences) of a file. The proof desk asks for the same file
    several times per action; it is split again only when it changed on disk."""
    key = str(path)
    st = os.stat(key)
    stamp = (st.st_mtime_ns, st.st_size, st.st_ino)
    hit = _LOADED.get(key)
    if hit is None or hit[0] != stamp:
        with open(key, encoding="utf-8") as handle:
            text = handle.read()
        hit = (stamp, text, split_sentences(text))
        _LOADED.pop(key, None)
        _LOADED[key] = hit
        while len(_LOADED) > 16:
            _LOADED.pop(next(iter(_LOADED)))
    return hit[1], hit[2]


def dangling(text: str) -> Optional[str]:
    """Why `text` is not a whole number of sentences, or None if it is. Sending
    an unfinished sentence to the toplevel would swallow whatever follows."""
    depth = 0
    in_string = False
    i, n = 0, len(text)
    while i < n:
        two = text[i:i + 2]
        if in_string:
            if text[i] == '"':
                if two == '""':
                    i += 2
                    continue
                in_string = False
        elif two == "(*":
            depth += 1
            i += 1
        elif two == "*)" and depth > 0:
            depth -= 1
            i += 1
        elif text[i] == '"':
            in_string = True
        i += 1
    if in_string:
        return "a string is not closed"
    if depth > 0:
        return "a comment is not closed"
    sentences = split_sentences(text)
    tail = text[sentences[-1].end:] if sentences else text
    from .lint import strip_comments
    # Bullets and braces are sentences of their own and take no period.
    if strip_comments(tail).strip(" \t\n-+*{}"):
        return "the last sentence does not end with a period"
    return None


def prefix_until_line(sentences: List[Sentence], line: int) -> int:
    """Number of sentences that end on or before `line`."""
    count = 0
    for s in sentences:
        if s.line_end <= line:
            count += 1
        else:
            break
    return count


def prefix_into_proof(sentences: List[Sentence], name: str) -> Optional[int]:
    """Number of sentences up to and including the statement called `name`
    (and the `Proof.` that follows it, if any). None if there is no such
    statement."""
    pattern = re.compile(r"^%s%s\s+%s(?![\w'])" % (_ATTRS, _DECL, re.escape(name)))
    for index, s in enumerate(sentences):
        if pattern.match(s.text):
            count = index + 1
            if count < len(sentences) and _PROOF_START.match(sentences[count].text.strip()):
                count += 1
            return count
    return None


# ------------------------------------------------------- proofs in a file

_DECL_HEAD = re.compile(r"^%s(%s)\s+([^\W\d][\w']*)" % (_ATTRS, _DECL))
_PROOF_END = re.compile(r"^(Qed|Defined|Admitted|Abort(\s+All)?|Save\s+[\w']+)\s*\.$")
_STATEMENTS = ("Theorem", "Lemma", "Fact", "Remark", "Corollary", "Proposition", "Property")
STATEMENT_KINDS = _STATEMENTS   # the words that state something to be proved
_BULLET = re.compile(r"^([-+*]+)(?![-+*])")


_GLUE = " \t\n{}-+*"   # bullets and braces stay glued to the sentence after them
_CLOSE_WORD = re.compile(r"(?:Qed|Defined|Admitted|Abort|Save)\b")


def _bare(text: str) -> str:
    """The sentence without the bullets, braces and comments in front of it."""
    if "(*" in text:
        from .lint import strip_comments
        text = strip_comments(text)
    return text.strip().lstrip(_GLUE)


def open_braces(steps) -> int:
    """How many `{` the steps have opened and not closed. Rocq says "No more
    goals" inside the last brace too, but will not take Qed there."""
    depth = 0
    for step in steps:
        code = step
        if "(*" in step:
            from .lint import strip_comments
            code = strip_comments(step)
        code = code.lstrip()
        glue = code[:len(code) - len(code.lstrip(_GLUE))]
        depth += glue.count("{") - glue.count("}")
    return depth


def closing_parts(text: str) -> tuple:
    """For the sentence that closes a proof: what stands in front of the
    closing word (the last closing braces, usually nothing), where that ends
    and where the word starts.

    `{ tac. }` followed by `Qed.` is split as `{ tac.` and `} Qed.`, so the
    last brace of a script lives in the sentence of its Qed."""
    code = text
    if "(*" in text:
        from .lint import strip_comments
        code = strip_comments(text)
    m = _CLOSE_WORD.search(code)
    word = m.start() if m else 0
    before = code[:word].rstrip()
    return before.strip(), len(before), word


@dataclass
class Proof:
    name: str
    kind: str
    statement: int            # index of the statement sentence
    body: int                 # index of the first sentence of the script
    end: int                  # index just past the last sentence of the script
    terminator: Optional[int]  # index of Qed/Defined/Admitted, if there is one
    status: str               # proved | admitted | open


def outline(sentences: List[Sentence]) -> List[Proof]:
    """Every statement in the file that is followed by a proof script."""
    out: List[Proof] = []
    n = len(sentences)
    i = 0
    while i < n:
        m = _DECL_HEAD.match(sentences[i].text)
        if not m:
            i += 1
            continue
        kind, name = m.group(1), m.group(2)
        has_proof = kind in _STATEMENTS or ":=" not in sentences[i].text
        body = i + 1
        if body < n and _PROOF_START.match(sentences[body].text.strip()):
            has_proof = True
            body += 1
        if not has_proof:
            i += 1
            continue
        j = body
        terminator = None
        while j < n:
            bare = _bare(sentences[j].text)
            if _PROOF_END.match(bare):
                terminator = j
                break
            if _DECL_HEAD.match(sentences[j].text):
                break
            j += 1
        if terminator is None:
            status = "open"
        else:
            word = _bare(sentences[terminator].text)
            status = "proved" if word.startswith(("Qed", "Defined", "Save")) else "admitted"
        out.append(Proof(name, kind, i, body, j, terminator, status))
        i = j + 1 if terminator is not None else max(j, i + 1)
    return out


def split_steps(text: str) -> List[str]:
    """Cut what someone typed into steps of one sentence each, keeping a
    bullet with the sentence it introduces and never dropping a closing
    brace that follows the last period."""
    sentences = split_sentences(text)
    steps = [s.text for s in sentences]
    tail = text[sentences[-1].end:] if sentences else text
    from .lint import strip_comments
    tail = strip_comments(tail).strip()
    if tail:
        steps.append(tail)
    return steps


def continue_script(text: str, indent: int, kept: List[Sentence], steps: List[str]) -> str:
    """Lay out `steps` so that they continue a script whose first sentences,
    `kept`, are already in `text` and stay as they are.

    The columns come from the file: a new step goes where the step before it
    stands, a bullet that was used before goes back to its column, and a new
    bullet level opens under the current text. With nothing kept this is the
    usual layout: two spaces inside Proof, and each bullet indents what
    belongs to it. `indent` is the column of the statement."""
    stack: List[tuple] = []      # (bullet, column)
    content = indent + 2

    def column(sentence: Sentence) -> Optional[int]:
        line = text.rfind("\n", 0, sentence.start) + 1
        lead = text[line:sentence.start]
        return None if lead.strip() else len(lead.expandtabs())

    def enter(bullet: str, col: Optional[int]) -> int:
        names = [b for b, _ in stack]
        if bullet in names:
            at = names.index(bullet)
            del stack[at + 1:]
            if col is None:
                col = stack[at][1]
            stack[at] = (bullet, col)
        else:
            if col is None:
                col = content
            stack.append((bullet, col))
        return col

    for sentence in kept:
        col = column(sentence)
        m = _BULLET.match(sentence.text)
        if m:
            col = enter(m.group(1), col)
            content = col + len(m.group(1)) + 1
        elif col is not None:
            content = col
            while stack and stack[-1][1] >= col:
                stack.pop()

    lines: List[str] = []
    for step in steps:
        body = step.strip()
        if not body:
            continue
        m = _BULLET.match(body)
        if m:
            bullet = m.group(1)
            col = enter(bullet, None)
            body = bullet + " " + body[len(bullet):].lstrip()
            content = col + len(bullet) + 1
        else:
            col = content
        first, *rest = body.splitlines()
        lines.append(" " * col + first)
        if '"' in body:
            lines.extend(rest)   # a string may run over several lines: leave them alone
        elif rest:
            # Hang the rest of the sentence under its first line, keeping how
            # its lines are indented against each other.
            inked = [line for line in rest if line.strip()]
            least = min(len(line) - len(line.lstrip()) for line in inked) if inked else 0
            lines.extend((" " * (content + 2) + line[least:].rstrip()) if line.strip() else ""
                         for line in rest)
    return "\n".join(lines)


def format_script(steps: List[str]) -> str:
    """A whole script laid out from nothing."""
    return continue_script("", 0, [], steps)


# --------------------------------------------- where a statement sits

_OPEN = re.compile(r"^(Section|Module\s+Type|Module)\s+(?:(?:Import|Export)\s+)?([^\W\d][\w']*)(.*)$", re.S)
_CLOSE = re.compile(r"^End\s+([^\W\d][\w']*)\s*\.$")
_DOC = re.compile(r"\(\*\*(.*?)\*\)", re.S)


def scopes(sentences: List[Sentence]) -> List[tuple]:
    """For each sentence, the sections and modules open just before it, as
    ((kind, name), ...) with kind in Section | Module | Module Type | Functor.
    What is inside a functor or a module type has no name of its own."""
    stack: List[tuple] = []
    out: List[tuple] = []
    for s in sentences:
        out.append(tuple(stack))
        text = s.text.strip()
        m = _OPEN.match(text)
        if m:
            kind = "Module Type" if "Type" in m.group(1) else m.group(1)
            if kind == "Module" and m.group(3).lstrip().startswith("("):
                kind = "Functor"
            # `Module M := N.` names an existing module: nothing is opened.
            if kind == "Section" or ":=" not in m.group(3):
                stack.append((kind, m.group(2)))
            continue
        m = _CLOSE.match(text)
        if m and stack and stack[-1][1] == m.group(1):
            stack.pop()
    return out


def doc_comment(text: str, sentences: List[Sentence], index: int) -> Optional[str]:
    """The (** ... *) comment written right above sentence `index`, if any."""
    start = sentences[index - 1].end if index > 0 else 0
    found = _DOC.findall(text[start:sentences[index].start])
    if not found:
        return None
    lines = [line.strip() for line in found[-1].strip().splitlines()]
    return "\n".join(lines).strip() or None


def skim_prefix(sentences: List[Sentence], count: int) -> tuple:
    """The first `count` sentences, with earlier Qed-proofs replaced by
    Admitted. Returns (texts, line numbers).

    Reaching a proof deep in a large file should cost the statements above
    it, not their proofs. Skipping is limited to where it cannot change what
    follows: a proof closed with Qed is opaque either way, but inside a
    Section an admitted lemma is generalised over every section variable
    instead of the ones it uses, so those are left alone. Defined proofs are
    always run: later text may compute with them."""
    scope = scopes(sentences)
    skip = {}
    for proof in outline(sentences):
        if proof.terminator is None or proof.terminator >= count:
            continue
        closer = _bare(sentences[proof.terminator].text)
        if not closer.startswith("Qed"):
            continue
        if any(kind == "Section" for kind, _ in scope[proof.statement]):
            continue
        skip[proof.statement] = proof.terminator
    texts: List[str] = []
    lines: List[int] = []
    i = 0
    while i < count:
        texts.append(sentences[i].text)
        lines.append(sentences[i].line_start)
        if i in skip:
            texts.append("Admitted.")
            lines.append(sentences[skip[i]].line_start)
            i = skip[i] + 1
        else:
            i += 1
    return texts, lines

