"""Where a definition is written: the file and the line.

Taken from the .glob file the compiler writes next to each .vo, which records
the position of the name of every declaration. Nothing is guessed from
reading the source, so a record projection, a constructor, or a definition
made by one of the project's own commands is found like any other.

A glob file is used only when the digest it carries is that of the source as
it is now: its positions are byte offsets, and they mean nothing in a file
that has changed since it was compiled.
"""

from __future__ import annotations

import bisect
import hashlib
import re
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

from .sentences import load
from .toolchain import Project, file_stamp

# Private builds that keep the compiler's glob files, relative to .trust.
_BUILDS = ("build/src", "prove")
# Entries that are not declarations of a global name.
_NOT_A_NAME = {"binder", "mod", "modtype", "sec", "var", "not", "abbrev", "lib"}

_cache: Dict[str, tuple] = {}
_BLANK = re.compile(r"\n[ \t]*\n")
_NEWLINE = re.compile(b"\n")


def split_name(project: Project, name: str,
               by_module: Optional[Dict[str, str]] = None) -> Optional[Tuple[str, List[str], str]]:
    """(file, modules inside the file, short name) of a kernel name."""
    if by_module is None:
        by_module = {module: path for path, module in project.modules.items()}
    parts = name.split(".")
    for cut in range(len(parts) - 1, 0, -1):
        path = by_module.get(".".join(parts[:cut]))
        if path is not None:
            return path, parts[cut:-1], parts[-1]
    return None


def _parse(glob: Path, source: bytes) -> Optional[Dict[Tuple[str, str], int]]:
    """{(modules inside the file, name): line}, or None when the glob file is
    not about this source."""
    try:
        lines = glob.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None
    if not lines or lines[0].split() != ["DIGEST", hashlib.md5(source).hexdigest()]:
        return None
    breaks = [m.start() for m in _NEWLINE.finditer(source)]
    found: Dict[Tuple[str, str], int] = {}
    for line in lines[1:]:
        fields = line.split(" ")
        if len(fields) != 4 or fields[0] in _NOT_A_NAME or ":" not in fields[1]:
            continue
        kind, span, inside, name = fields
        if kind.startswith("R"):        # a reference to a name, not its declaration
            continue
        try:
            offset = int(span.split(":")[0])
        except ValueError:
            continue
        found.setdefault(("" if inside == "<>" else inside, name),
                         bisect.bisect_right(breaks, offset - 1) + 1)
    return found


def _declared(root: Path, file: str) -> Dict[Tuple[str, str], int]:
    source = root / file
    from .places import trust_dir
    globs = [trust_dir(root) / build / (file[:-2] + ".glob") for build in _BUILDS]
    stamp = (file_stamp(source), tuple(file_stamp(g) if g.is_file() else None for g in globs))
    cached = _cache.get(str(source))
    if cached is not None and cached[0] == stamp:
        return cached[1]
    found: Dict[Tuple[str, str], int] = {}
    try:
        data = source.read_bytes()
    except OSError:
        data = None
    if data is not None:
        for glob in globs:
            parsed = _parse(glob, data) if glob.is_file() else None
            if parsed is not None:
                found = parsed
                break
    _cache[str(source)] = (stamp, found)
    return found


def positions(root: Path, project: Project, names: Iterable[str]) -> Dict[str, dict]:
    """{kernel name: {"file": ..., "line": ...}} for the names of this project
    whose declaration the compiler recorded. A name from an installed library,
    and one generated without being written anywhere, is simply absent."""
    out: Dict[str, dict] = {}
    by_module = {module: path for path, module in project.modules.items()}
    for name in names:
        where = split_name(project, name, by_module)
        if where is None:
            continue
        file, inside, short = where
        line = _declared(root, file).get((".".join(inside), short))
        if line is not None:
            out[name] = {"file": file, "line": line}
    return out


_COMMENT = re.compile(r"\(\*\*?(.*?)\*\)", re.S)
_RULE = re.compile(r"^[\s=*\-_#~]*$")


def _said_above(gap: str) -> Optional[str]:
    """The comment written right above a declaration, as text: the block of
    comments that ends where the declaration starts, with no blank line in
    between. A banner made of signs only is not something said."""
    blank = [m.end() for m in _BLANK.finditer(gap)]
    block = gap[blank[-1] if blank else 0:].strip()
    if not block.startswith("(*") or not block.endswith("*)"):
        return None
    if _COMMENT.sub("", block).strip():
        return None             # something other than comments sits in between
    lines: List[str] = []
    for body in _COMMENT.findall(block):
        for line in body.splitlines():
            line = line.strip()
            if not _RULE.match(line):
                lines.append(line)
    return " ".join(lines) or None


def comments(root: Path, project: Project, where: Dict[str, dict]) -> Dict[str, str]:
    """{name: what the source says right above its declaration}, for the
    names whose position is known and that have such a comment. It is the
    author's description in the author's words: a help for a reader, and no
    more checked by anything than any other comment."""
    by_file: Dict[str, List[Tuple[int, str]]] = {}
    for name, at in where.items():
        by_file.setdefault(at["file"], []).append((at["line"], name))
    out: Dict[str, str] = {}
    for file, wanted in by_file.items():
        if file not in project.files:
            continue
        try:
            text, sentences = load(root / file)[:2]
        except OSError:
            continue
        starts = [s.line_start for s in sentences]
        for line, name in wanted:
            index = bisect.bisect_right(starts, line) - 1
            if index < 0 or not (sentences[index].line_start <= line <= sentences[index].line_end):
                continue
            gap_from = sentences[index - 1].end if index else 0
            said = _said_above(text[gap_from:sentences[index].start])
            if said:
                out[name] = said[:1200]
    return out


def excerpt(root: Path, project: Project, file: str, line: int, limit: int = 400) -> dict:
    """The declaration that covers `line`, as it is written, with the comment
    right above it."""
    if file not in project.files:
        raise ValueError("%s is not a source file of this project" % file)
    text, sentences = load(root / file)[:2]
    chosen = None
    for index, sentence in enumerate(sentences):
        if sentence.line_start <= line <= sentence.line_end:
            chosen = index
            break
        if sentence.line_start > line:
            break
    if chosen is None:
        raise ValueError("%s has no declaration at line %d" % (file, line))
    sentence = sentences[chosen]
    # The comment written right above belongs to it: the last block of the
    # gap before the declaration, when no blank line separates the two.
    start = sentence.start
    gap_from = sentences[chosen - 1].end if chosen else 0
    gap = text[gap_from:start]
    blank = [m.end() for m in _BLANK.finditer(gap)]
    block = gap[blank[-1] if blank else 0:]
    if block.lstrip().startswith("(*") and block.rstrip().endswith("*)"):
        start = gap_from + (len(gap) - len(block.lstrip()))
    start = text.rfind("\n", 0, start) + 1 if text[text.rfind("\n", 0, start) + 1:start].strip() == "" else start
    first = sentence.line_start - text.count("\n", start, sentence.start)
    body = text[start:sentence.end].splitlines()
    return {"file": file, "line": line, "line_start": first, "line_end": sentence.line_end,
            "text": "\n".join(body[:limit]), "cut": max(0, len(body) - limit)}
