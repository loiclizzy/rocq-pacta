"""Collect every English text the review desk can show, as keys for the
dictionaries in rocqpacta/web/lang-*.js.

    python3 tools/i18n_extract.py > keys.json

From the page (rocqpacta/web/app.js): every string literal that reads as
text, and every chain of literals and values joined with +, as a template
("Showing " + n + " of " + m  ->  "Showing {0} of {1}"). Nouns passed to
plural(n, 'word') are listed apart: languages make plurals their own way.

From the server: the texts it sends for the page to show (what to do about
a problem, the agent catalog, refusals), with %s and {} turned into {0}.

Output: {"strings": [...], "nouns": [...]}. A key that is only a class name
or an identifier does no harm in a dictionary (it never meets a text node),
so the filter leans towards keeping.
"""

import ast
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
JS = ROOT / "rocqpacta" / "web" / "app.js"
PY = ["remedy.py", "agents.py", "web.py", "verify.py", "closure.py", "deps.py", "workspace.py", "cases.py",
      "insight.py", "start.py", "desk.py", "words.py"]

# ------------------------------------------------------------------ the page

_TOKEN = re.compile(r"""
    (?P<ws>\s+) |
    (?P<lc>//[^\n]*) |
    (?P<bc>/\*.*?\*/) |
    (?P<str>'(?:[^'\\\n]|\\.)*'|"(?:[^"\\\n]|\\.)*") |
    (?P<num>\d+(?:\.\d+)?) |
    (?P<id>[A-Za-z_$][\w$]*) |
    (?P<op>===|!==|==|!=|<=|>=|&&|\|\||\+\+|--|=>|[-+*/%<>=!&|?:;,.(){}\[\]~^])
""", re.S | re.X)
_REGEX_BEFORE = set("( , = : [ ! & | ? { } ; return typeof".split()) | {"(", ",", "=", ":", "[", "!", "&&", "||", "?", "{", "}", ";"}


def tokens(text):
    out, i, n = [], 0, len(text)
    while i < n:
        # a regular expression literal, where an operand may start
        if text[i] == "/" and (not out or out[-1][1] in _REGEX_BEFORE or out[-1][0] == "op" and out[-1][1] not in (")", "]")):
            if i + 1 < n and text[i + 1] not in "/*":
                j, cls = i + 1, False
                while j < n:
                    c = text[j]
                    if c == "\\":
                        j += 2
                        continue
                    if c == "[":
                        cls = True
                    elif c == "]":
                        cls = False
                    elif c == "/" and not cls:
                        break
                    elif c == "\n":
                        break
                    j += 1
                j += 1
                while j < n and text[j].isalpha():
                    j += 1
                out.append(("re", text[i:j]))
                i = j
                continue
        m = _TOKEN.match(text, i)
        if not m:
            i += 1
            continue
        kind = m.lastgroup
        if kind not in ("ws", "lc", "bc"):
            out.append((kind, m.group()))
        i = m.end()
    return out


def unquote(lit):
    body = lit[1:-1]
    return re.sub(r"\\(u[0-9a-fA-F]{4}|.)", lambda m: chr(int(m.group(1)[1:], 16)) if m.group(1)[0] == "u"
                  else {"n": "\n", "t": "\t"}.get(m.group(1), m.group(1)), body)


def operand_end(toks, i):
    """Index after the operand that starts at i: a value with its member
    accesses, calls and indexes, or a parenthesised group."""
    n = len(toks)
    if i >= n:
        return i
    kind, val = toks[i]
    if val in ("(", "["):
        i = close(toks, i) + 1
    elif kind in ("str", "num", "id", "re"):
        i += 1
    elif val in ("!", "-", "+", "typeof"):
        return operand_end(toks, i + 1)
    else:
        return i
    while i < n:
        if toks[i][1] == "." and i + 1 < n and toks[i + 1][0] == "id":
            i += 2
        elif toks[i][1] in ("(", "["):
            i = close(toks, i) + 1
        else:
            break
    return i


def operand_start(toks, i):
    """Index of the first token of the operand that ends at i (inclusive)."""
    kind, val = toks[i]
    if val in (")", "]"):
        i = open_(toks, i)
    while i > 0:
        prev = toks[i - 1]
        if prev[1] == "." and i >= 2:
            i -= 2
            if toks[i][1] in (")", "]"):
                i = open_(toks, i)
        elif prev[0] == "id" and toks[i][1] == "(":
            i -= 1
        else:
            break
    return i


def close(toks, i):
    depth = 0
    for j in range(i, len(toks)):
        if toks[j][1] in ("(", "[", "{"):
            depth += 1
        elif toks[j][1] in (")", "]", "}"):
            depth -= 1
            if depth == 0:
                return j
    return len(toks) - 1


def open_(toks, i):
    depth = 0
    for j in range(i, -1, -1):
        if toks[j][1] in (")", "]", "}"):
            depth += 1
        elif toks[j][1] in ("(", "[", "{"):
            depth -= 1
            if depth == 0:
                return j
    return 0


CSS_CLASSES = set(re.findall(r"\.([a-zA-Z][\w-]*)", (ROOT / "rocqpacta" / "web" / "app.css").read_text(encoding="utf-8")))


def wordy(s):
    s = s.strip()
    if not re.search(r"[A-Za-z]{2,}", s):
        return False
    words = s.split()
    if len(words) == 1 and re.fullmatch(r"[a-z][\w]*_[\w]*|[a-z]+[A-Z]\w*", s):
        return False        # an identifier or a key (case_answered, proofOpen)
    if re.fullmatch(r"(https?:|#/|/api/|rocq-pacta-)\S*", s):
        return False
    return True


def as_class(toks, i):
    """Whether the + chain holding the literal at i is given as a class:
    class: '...', className = '...', classList.add('...'), and the like."""
    j = i
    while j >= 2 and toks[j - 1][1] in ("+", "?", ":", "(") and toks[j - 1][1] != ":":
        j -= 2 if toks[j - 1][1] == "+" else 1
    k = i - 1
    # walk back over a + chain and an opening ternary
    while k >= 0 and toks[k][1] in ("+", "(", "?") or (k >= 0 and toks[k][0] in ("id", "str", "num") and k >= 1 and toks[k - 1][1] in ("+", "?", "(")):
        k -= 1
    for back in range(max(0, i - 12), i):
        pass
    before = [t[1] for t in toks[max(0, k - 2):k + 1]]
    if len(before) >= 2 and before[-1] == ":" and before[-2] in ("class",):
        return True
    if len(before) >= 2 and before[-1] == "=" and before[-2] in ("className",):
        return True
    if len(before) >= 2 and before[-1] == "(" and before[-2] in ("add", "remove", "contains", "toggle", "querySelector",
                                                                  "querySelectorAll", "closest", "getElementById"):
        return True
    return False


def page_keys():
    toks = tokens(JS.read_text(encoding="utf-8"))
    keys, nouns, seen = set(), set(), set()
    for i, (kind, val) in enumerate(toks):
        # plural(n, 'word')
        if kind == "id" and val == "plural" and i + 1 < len(toks) and toks[i + 1][1] == "(":
            end = close(toks, i + 1)
            inner = toks[i + 2:end]
            depth = 0
            for k, t in enumerate(inner):
                if t[1] in "([{":
                    depth += 1
                elif t[1] in ")]}":
                    depth -= 1
                elif t[1] == "," and depth == 0 and k + 1 < len(inner) and inner[k + 1][0] == "str":
                    nouns.add(unquote(inner[k + 1][1]))
        if kind != "str" or i in seen:
            continue
        if as_class(toks, i):
            continue
        text = unquote(val)
        # widen to the whole + chain around this literal
        start, end = i, i + 1
        while start >= 2 and toks[start - 1][1] == "+" and toks[start - 2][1] not in ("+",):
            s = operand_start(toks, start - 2)
            if s < 0 or s >= start - 1:
                break
            start = s
        while end + 1 < len(toks) and toks[end][1] == "+":
            e = operand_end(toks, end + 1)
            if e <= end + 1:
                break
            end = e
        parts, n = [], 0
        j = start
        while j < end:
            if toks[j][1] == "+":
                j += 1
                continue
            e = operand_end(toks, j)
            if e == j + 1 and toks[j][0] == "str":
                seen.add(j)
                parts.append(("lit", unquote(toks[j][1])))
            else:
                parts.append(("val", None))
            j = max(e, j + 1)
        # merge, number the values
        template, has_text = "", False
        for kind2, v in parts:
            if kind2 == "lit":
                template += v.replace("{", "(").replace("}", ")") if re.search(r"\{\d+\}", v) else v
                has_text = has_text or wordy(v)
            else:
                template += "{%d}" % n
                n += 1
        if has_text and template.strip():
            keys.add(template.strip())
        if wordy(text):
            keys.add(text.strip())
    return keys, nouns


# ---------------------------------------------------------------- the server

def py_keys():
    keys = set()
    for name in PY:
        path = ROOT / "rocqpacta" / name
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (OSError, SyntaxError):
            continue
        docstrings = set()
        for node in ast.walk(tree):
            if isinstance(node, (ast.Module, ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef)) and node.body:
                first = node.body[0]
                if isinstance(first, ast.Expr) and isinstance(getattr(first, "value", None), ast.Constant):
                    docstrings.add(id(first.value))
        for node in ast.walk(tree):
            if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod) and isinstance(node.left, ast.Constant) \
                    and isinstance(node.left.value, str):
                count = [0]

                def num(m):
                    if m.group() == "%%":
                        return "%"
                    count[0] += 1
                    return "{%d}" % (count[0] - 1)
                t = re.sub(r"%%|%(?:\([^)]*\))?[-#0 +]*\d*(?:\.\d+)?[sdrif]", num, node.left.value)
                if wordy(t):
                    keys.add(t.strip())
            elif isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings:
                v = node.value
                if "\n" in v.strip() or len(v) > 600:
                    continue
                if re.search(r"%[sdr]", v):
                    continue        # taken as a template above
                if wordy(v) and (" " in v.strip()):
                    keys.add(v.strip())
            elif isinstance(node, ast.JoinedStr):
                t, n = "", 0
                for part in node.values:
                    if isinstance(part, ast.Constant):
                        t += str(part.value)
                    else:
                        t += "{%d}" % n
                        n += 1
                if wordy(t):
                    keys.add(t.strip())
    return keys


def main():
    page, nouns = page_keys()
    server = py_keys()
    internal = re.compile(r"^(/api/|#/|@|\$ )|^[\w.-]+\|"        # addresses, keys of folds and stores
                          r"|[A-Za-z]\{\d+\}|\{\d+\}[A-Za-z]")       # a placeholder inside a word: "{0}ies"
    keep = {k for k in page | server if not internal.search(k)}
    out = {"strings": sorted(keep, key=lambda k: (k.lower(), k)), "nouns": sorted(nouns)}
    json.dump(out, sys.stdout, ensure_ascii=False, indent=1)
    print(len(out["strings"]), "strings,", len(out["nouns"]), "nouns", file=sys.stderr)


if __name__ == "__main__":
    main()
