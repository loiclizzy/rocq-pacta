"""Command line: status, show, diff, sign, verify."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from . import __version__, start, store
from . import workspace as wsp
from .events import EventLog
from .places import example_dir
from .policy import POLICY_FILE
from .render import render_proposal, render_submit
from .toolchain import parse_coqproject, read_sources
from .closure import TrustBase, build_trust_base, diff_against
from .policy import Policy, PolicyError
from .render import STATE_COLOR as _STATE_COLOR
from .render import color as _color
from .render import plural as _plural
from .render import proof_line as _proof_line
from .render import render_diff as _render_diff
from .render import sheet as _sheet
from .render import signoff_line as _signoff_line
from .toolchain import (Analysis, LintError, ToolError, analyze, git_identity, git_state,
                        set_jobs)

OK, FAILED, USAGE = 0, 1, 2

# ------------------------------------------------------------------ loading


def _load(args, fresh: bool, with_rocqchk: bool = False) -> Tuple[Path, Policy, Analysis, Dict[str, TrustBase]]:
    root = Path(args.project).resolve()
    policy = Policy.load(root)
    analysis = analyze(root, policy, fresh=fresh, with_rocqchk=with_rocqchk)
    bases = {}
    for dumped in analysis.dump["roots"]:
        bases[dumped["request"]] = build_trust_base(analysis.dump, dumped, policy)
    return root, policy, analysis, bases


def _evidence(root: Path, policy: Policy, bases: Dict[str, TrustBase], fresh: bool) -> Dict[str, dict]:
    """Evidence for every audited theorem. It is an aid: when it cannot be
    collected, the sheet is printed without it rather than not at all."""
    from . import evidence, mutate
    try:
        raw = evidence.collect(root, policy, fresh=fresh)
    except ToolError as exc:
        print(_color("evidence not collected:", "yellow") + " %s" % str(exc).strip().splitlines()[0],
              file=sys.stderr)
        raw = None
    mutants = mutate.load(root)
    return {name: evidence.view(raw, tb, policy, mutants) for name, tb in bases.items()}


def _pick(args, policy: Policy) -> List[str]:
    """Theorems named on the command line, or all of them."""
    if not getattr(args, "theorem", None):
        return list(policy.theorems)
    wanted = []
    for name in args.theorem:
        matches = [t for t in policy.theorems if t == name or t.endswith("." + name)]
        if len(matches) != 1:
            raise ToolError("'%s' does not name exactly one audited theorem (have: %s)"
                            % (name, ", ".join(policy.theorems)))
        wanted.append(matches[0])
    return wanted


# ----------------------------------------------------------------- commands


def cmd_status(args) -> int:
    root, policy, analysis, bases = _load(args, fresh=args.no_cache)
    signoffs = store.load(root)["signoffs"]
    print("%s  (Rocq %s%s)" % (root, analysis.info["rocq"], ", cached" if analysis.cached else ""))
    print()
    rows = [("THEOREM", "PROOF", "SIGN-OFF", "TO REVIEW", "PROBLEMS")]
    for name in policy.theorems:
        tb = bases[name]
        st = store.state(signoffs.get(name), tb)
        problems = []
        if tb.errors:
            problems.append(_plural(len(tb.errors), "error"))
        if tb.warnings:
            problems.append(_plural(len(tb.warnings), "warning"))
        rows.append((name, "proved" if tb.proved else "NOT PROVED", st,
                     _plural(tb.review_lines, "line"), ", ".join(problems) or "-"))
    widths = [max(len(r[i]) for r in rows) for i in range(len(rows[0]))]
    for n, row in enumerate(rows):
        cells = [cell.ljust(widths[i]) for i, cell in enumerate(row)]
        if n > 0:
            cells[2] = _color(cells[2], _STATE_COLOR[row[2]])
            if row[1] != "proved":
                cells[1] = _color(cells[1], "red")
        print("  ".join(cells).rstrip())
    return OK


def cmd_show(args) -> int:
    root, policy, analysis, bases = _load(args, fresh=args.no_cache)
    signoffs = store.load(root)["signoffs"]
    names = _pick(args, policy)
    views = _evidence(root, policy, bases, args.no_cache)
    for n, name in enumerate(names):
        if n:
            print("\n" + "=" * 72 + "\n")
        print(_sheet(bases[name], signoffs.get(name), args.explicit, args.trusted, views[name]))
    return OK


def cmd_diff(args) -> int:
    root, policy, analysis, bases = _load(args, fresh=args.no_cache)
    signoffs = store.load(root)["signoffs"]
    changed = False
    for name in _pick(args, policy):
        tb = bases[name]
        record = signoffs.get(name)
        st = store.state(record, tb)
        if st == "unsigned":
            print("%s: never signed" % _color(name, "bold"))
        elif st == "signed":
            print("%s: unchanged since the sign-off" % _color(name, "bold"))
        else:
            changed = True
            print(_render_diff(name, record, diff_against(record, tb)))
    return FAILED if changed else OK


def cmd_sign(args) -> int:
    root = Path(args.project).resolve()
    policy = Policy.load(root)
    if not args.theorem and len(policy.theorems) != 1:
        raise ToolError("name the theorem to sign; one sign-off covers one theorem")
    # Always rebuilt: a sign-off must describe the sources as they are now.
    root, policy, analysis, bases = _load(args, fresh=True)
    name = _pick(args, policy)[0]
    tb = bases[name]
    data = store.load(root)
    record = data["signoffs"].get(name)

    # Whatever would stop the signing is said before the sheet, not after a
    # thousand lines of it.
    will_sign = not tb.errors and not (record is not None and store.state(record, tb) == "signed")
    reviewer = args.reviewer or git_identity(root)
    if will_sign and not reviewer:
        raise ToolError("who is signing? pass --reviewer 'Name <email>'")
    if will_sign and not args.yes and not sys.stdin.isatty():
        raise ToolError("a sign-off is a human decision: run this in a terminal, "
                        "or pass --yes if a person has reviewed the sheet")

    seen = _evidence(root, policy, bases, True)[name]
    print(_sheet(tb, record, args.explicit, False, seen))
    print()
    if record is not None and store.state(record, tb) == "stale":
        print(_render_diff(name, record, diff_against(record, tb)))
        print()
    if tb.errors:
        print(_color("Not signed:", "red") + " fix the errors above first.")
        return FAILED
    if record is not None and store.state(record, tb) == "signed":
        print("Already signed; nothing changed.")
        return OK

    print("Signing records that %s has read the statement, the definitions and the\n"
          "assumptions above and that they say what was intended." % reviewer)
    if not args.yes:
        if input("Type 'yes' to sign: ").strip().lower() != "yes":
            print("Not signed.")
            return FAILED

    from .evidence import digest
    data["signoffs"][name] = store.make_record(tb, reviewer, args.note or "", analysis.info["rocq"],
                                               digest(seen) if seen["available"] else None)
    path = store.save(root, data)
    EventLog(root).append("human", "signoff", {"theorem": name, "reviewer": reviewer,
                                               "trust_hash": tb.trust_hash})
    print("%s %s -> %s" % (_color("Signed", "green"), name, path))
    print("Commit this file; the sign-off is only as good as the review of that commit.")
    return OK


def cmd_verify(args) -> int:
    from . import verify
    root = Path(args.project).resolve()
    print("rocq-pacta verify  %s" % root)
    report, ctx = verify.run(root, allow_unsigned=args.allow_unsigned, strict=args.strict,
                             skip_rocqchk=args.skip_rocqchk)
    if ctx is not None:
        info, analysis = ctx.analysis.info, ctx.analysis
        print("  toolchain   Rocq %s, OCaml %s" % (info["rocq"], info["ocaml"]))
        print("  sources     %s, tree %s" % (_plural(len(analysis.manifest), "file"),
                                             analysis.tree_hash[:16]))
        print("  build       clean build from the declared sources: ok")
        if analysis.rocqchk is None:
            print("  rocqchk     %s" % _color("skipped", "yellow"))
        elif analysis.rocqchk["ok"]:
            print("  rocqchk     ok")
        else:
            print("  rocqchk     %s" % _color("FAILED", "red"))
        notes = analysis.lint["notes"]
        print("  lint        ok%s" % (", %s (see report)" % _plural(len(notes), "note") if notes else ""))
        for name in ctx.policy.theorems:
            tb = ctx.bases[name]
            record = ctx.signoffs.get(name)
            print()
            print("  " + _color(name, "bold"))
            print("    proof     %s" % _proof_line(tb))
            print("    sign-off  %s" % _signoff_line(record, tb))
            print("    review    %s (%s, %s)" % (
                _plural(tb.review_lines, "line"),
                _plural(len(tb.by_role("spec")) + len(tb.by_role("outside_spec")), "definition"),
                _plural(len(tb.by_role("subject")), "subject")))
            for m in tb.errors:
                print("    %s %s" % (_color("error:", "red"), m))
            for m in tb.warnings:
                print("    %s %s" % (_color("warning:", "yellow"), m))

    if args.report:
        Path(args.report).write_text(
            json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
            encoding="utf-8")
    print()
    if report["ok"]:
        print(_color("PASS", "green") + " - every audited theorem is proved from the "
              "reviewed trust base.")
        return OK
    print(_color("FAIL", "red") + " - %s:" % _plural(len(report["problems"]), "problem"))
    for problem in report["problems"]:
        print("  - " + problem.replace("\n", "\n    "))
    return FAILED


# ------------------------------------------------------- workspaces and gate


def _confirm(args, question: str) -> bool:
    if args.yes:
        return True
    if not sys.stdin.isatty():
        raise ToolError("this is a human decision: run it in a terminal, or pass --yes "
                        "if a person has reviewed it")
    return input(question + " Type 'yes': ").strip().lower() == "yes"


def cmd_workspace(args) -> int:
    root = Path(args.project).resolve()
    policy = Policy.load(root)
    if args.action == "new":
        ws = wsp.create(root, policy, args.name)
        print("Workspace %s created:" % ws.name)
        print("  %s" % ws.path)
        print("Point the agent at that directory. Its changes reach the project only through")
        print("'rocq-pacta submit --workspace %s' (or the trust_submit MCP tool)." % ws.name)
        return OK
    if args.action == "list":
        for name in wsp.list_workspaces(root):
            print(name)
        return OK
    ws = wsp.open_workspace(root, args.name)
    found = wsp.changes(ws)
    if not found:
        print("%s: no changes" % ws.name)
    for c in found:
        mark = _color("needs approval", "yellow") + " (%s)" % c.why if c.owner == "protected" \
            else _color("agent-owned", "green")
        print("  %-8s %-32s %s" % (c.kind, c.path, mark))
    return OK


def cmd_submit(args) -> int:
    root = Path(args.project).resolve()
    ws = wsp.open_workspace(root, args.workspace)
    result = wsp.submit(ws, args.message or "", session=None, author=args.author)
    print(render_submit(result))
    return OK if result["outcome"] in ("applied", "nothing", "proposal") else FAILED


def cmd_proposals(args) -> int:
    root = Path(args.project).resolve()
    shown = [p for p in wsp.list_proposals(root) if args.all or p["status"] == "open"]
    if not shown:
        print("no %sproposals" % ("" if args.all else "open "))
    for p in shown:
        print("%s  %-10s %s  %s" % (p["id"], p["status"], p["created_at"][:10],
                                    (p.get("message") or "").splitlines()[0][:60] if p.get("message") else ""))
    return OK


def _current_texts(root: Path, proposal: dict) -> dict:
    out = {}
    for path in proposal["files"]:
        target = root / path
        out[path] = target.read_text(encoding="utf-8") if target.is_file() else None
    return out


def cmd_proposal(args) -> int:
    root = Path(args.project).resolve()
    proposal = wsp.load_proposal(root, args.id)
    if args.action == "show":
        print(render_proposal(proposal, _current_texts(root, proposal), args.all))
        return OK
    approve = args.action == "approve"
    print(render_proposal(proposal, _current_texts(root, proposal), False))
    print()
    reviewer = args.reviewer or git_identity(root)
    if not reviewer:
        raise ToolError("who is deciding? pass --reviewer 'Name <email>'")
    verb = "Approve and apply" if approve else "Reject"
    if not _confirm(args, "%s proposal %s as %s?" % (verb, proposal["id"], reviewer)):
        print("No decision recorded.")
        return FAILED
    proposal = wsp.decide(root, proposal["id"], approve, reviewer, args.note or "")
    if not approve:
        print("%s %s" % (_color("Rejected", "yellow"), proposal["id"]))
        return OK
    print("%s %s: %s written to the project." % (
        _color("Approved", "green"), proposal["id"], _plural(len(proposal["files"]), "file")))
    stale = [i["theorem"] for i in proposal["impact"]
             if i["signed_before"] and i["after"] and i["before"]
             and i["after"]["trust_hash"] != i["before"]["trust_hash"]]
    if stale:
        print("Sign-offs now stale: %s. Review with 'rocq-pacta diff' and sign again."
              % ", ".join(stale))
    return OK


def cmd_gate(args) -> int:
    """For changes that did not come through a workspace (a branch, a pull
    request): do they touch anything only a person may change?"""
    root = Path(args.project).resolve()
    found = wsp.git_changes(root, Policy.load(root), args.base)
    for f in found["files"]:
        mark = _color("protected", "red") + " (%s)" % f["why"] if f["owner"] == "protected" \
            else _color("agent-owned", "green")
        print("  %-36s %s" % (f["path"], mark))
    if found["protected"]:
        print("%s - %s only a person may change, relative to %s."
              % (_color("FAIL", "red"), _plural(len(found["protected"]), "file"), args.base))
        return FAILED
    print("%s - nothing protected changed relative to %s." % (_color("PASS", "green"), args.base))
    return OK


def cmd_deps(args) -> int:
    """The libraries the sources load that nothing provides, and the opam
    packages that would. Installs nothing: with --plan, says what installing
    would do."""
    from . import deps
    root = Path(args.project).resolve()
    policy = start.policy_for(root, None)
    project = parse_coqproject(root, policy)
    found = deps.check(root, project)
    tc = found["toolchain"]
    if tc and tc["ok"] is False:
        print("%s the project asks for %s %s; this switch has %s." % (
            _color("Wrong Rocq:", "red"), tc["package"], tc["wanted"], tc["have"]))
        print("  Installing libraries will not change that: use an opam switch with a matching Rocq.")
    if not found["missing"]:
        print("Every library the sources load is installed%s." % (
            " in the opam switch " + found["switch"] if found["switch"] else ""))
        return FAILED if tc and tc["ok"] is False else OK
    print("Not installed%s:" % (" in the opam switch " + found["switch"] if found["switch"] else ""))
    for g in found["missing"]:
        print("  %s  %s" % (_color(g["library"], "bold"), _color("loaded by " + ", ".join(g["files"][:3]), "dim")))
        print("      %s" % "  ".join(g["modules"][:6]))
        if g["packages"]:
            for pkg in g["packages"]:
                print("      opam: %s%s" % (pkg["name"], " " + pkg["constraint"] if pkg["constraint"] else ""))
        else:
            print("      no opam package installs it")
    if found["command"]:
        print()
        print("To install:")
        print("  " + found["command"])
        if args.plan and found["opam"]:
            planned = deps.plan(found["suggested"], found["switch"])
            print()
            if planned["error"]:
                print(_color("opam cannot install these as they are:", "red"))
                print(planned["error"])
            else:
                for a in planned["actions"]:
                    tone = "green" if a["kind"] == "install" else "red"
                    print("  %s %s %s%s" % (_color("%-10s" % a["kind"], tone), a["name"], a["version"],
                                             " -> " + a["to"] if a["to"] else ""))
                if planned["pure"]:
                    print("Only new packages: nothing that is installed now changes.")
                else:
                    print(_color("This changes packages that are already installed;", "yellow") +
                          " other projects on this switch may use them.")
    return FAILED


def cmd_mutate(args) -> int:
    from . import mutate
    root, policy, analysis, bases = _load(args, fresh=False)
    print("rocq-pacta mutate  %s" % root)
    budget = None if args.all else args.max

    def progress(done: int, total: int, r: dict) -> None:
        by = ""
        if r["outcome"] == "noticed" and r["by"]:
            by = "  by %s %s" % (r["by"]["kind"], r["by"]["name"] or r["by"]["file"])
        tone = {"unnoticed": "yellow", "noticed": "green"}.get(r["outcome"], "dim")
        print("  [%*d/%d] %s  %s  %s (line %d)%s" % (
            len(str(total)), done, total, _color("%-9s" % r["outcome"], tone),
            r["name"], r["operator"], r["line"], by), flush=True)

    result = mutate.run(root, policy, bases, analysis.dump["roots"], only=args.only,
                        budget=budget, jobs=args.jobs, limit=args.timeout,
                        report=progress, dry=args.list)
    print("  %s of %s the audited statements rest on" % (
        _plural(result["planned"], "mutant"), _plural(result["definitions"], "definition")))
    if args.list:
        print("  would run next:")
        for m in result["todo"]:
            print("    %s  %s:%d  %s" % (m["name"], m["file"], m["line"], m["operator"]))
            print("      - %s\n      + %s" % (m["before"], m["after"]))
        return OK

    s = mutate.summary(result["current"])
    print()
    print("%s run now, %d with a current result, %d not run yet" % (
        _plural(len(result["ran"]), "mutant"), len(result["current"]), result["pending"]))
    print("  noticed    %d  (%d by an example, %d by a proof or another definition)" % (
        s["noticed"], s["by_example"], s["noticed"] - s["by_example"]))
    print("  unnoticed  %d" % len(s["survived"]))
    if s["timeout"]:
        print("  timed out  %d" % s["timeout"])
    print("  invalid    %d  (the changed definition does not typecheck; not counted)" % s["invalid"])
    if s["survived"]:
        print()
        print(_color("Unnoticed", "bold") + " - no proof and no example tells these from the original:")
        for r in s["survived"]:
            print("  %s  %s:%d  %s" % (r["name"], r["file"], r["line"], r["operator"]))
            print("    - %s\n    + %s" % (r["before"], r["after"]))
    if result["ran"]:
        EventLog(root).append("human", "mutation_run", {
            "ran": len(result["ran"]), "unnoticed": len(s["survived"]), "noticed": s["noticed"]})
    if result["pending"]:
        print()
        print("Run again for the next ones, or pass --all.")
    return OK


def cmd_log(args) -> int:
    root = Path(args.project).resolve()
    log = EventLog(root)
    if args.verify:
        problem = log.verify()
        if problem:
            print("%s %s" % (_color("BROKEN:", "red"), problem))
            return FAILED
        print("%s %s, head %s" % (_color("intact:", "green"),
                                  _plural(len(log.entries()), "entry").replace("entrys", "entries"),
                                  log.head()))
        return OK
    entries = log.entries()
    if args.session:
        entries = [e for e in entries if e.get("session") == args.session]
    for e in entries[-args.tail:]:
        data = e.get("data") or {}
        if e["event"] == "tool_call":
            detail = "%s %s -> %s" % (data.get("tool"), json.dumps(data.get("arguments"), ensure_ascii=False),
                                      "error" if data.get("is_error") else "ok")
        else:
            detail = json.dumps(data, ensure_ascii=False)
        if len(detail) > 150:
            detail = detail[:147] + "..."
        print("%5s  %s  %-6s %-9s %-18s %s" % (e.get("seq"), (e.get("ts") or "")[:19], e.get("actor"),
                                               (e.get("session") or "-")[:9], e["event"], detail))
    return OK


def cmd_serve(args) -> int:
    from .web import serve
    return serve(Path(args.project).resolve(), args.port, args.open, args.editor_url)


def cmd_mcp(args) -> int:
    from .mcp import serve
    root = Path(args.project).resolve()
    policy = Policy.load(root)
    if args.workspace in wsp.list_workspaces(root) or (Path(args.workspace) / wsp.META).is_file():
        ws = wsp.open_workspace(root, args.workspace)
    else:
        ws = wsp.create(root, policy, args.workspace)
    return serve(ws)


# ------------------------------------------------------------ getting started
#
# What someone types before they know the tool: nothing at all, `open`, and
# on a project of their own `init`. Each answer ends with the one command to
# type next.

# The tool as the person called it (bin/rocq-pacta, ./rocq-pacta, rocq-pacta):
# a suggested command that cannot be copied is no help to someone new.
_ME = os.environ.get("ROCQ_PACTA_CMD") or "rocq-pacta"


def _say(text: str, out=None) -> None:
    print(text.replace("rocq-pacta ", _ME + " "), file=out or sys.stdout)


_TAGLINE = "you read what a theorem says; the kernel checks its proof"


def _switches() -> List[str]:
    """opam switches on this machine that have a rocq, by name. Read from the
    folder opam keeps them in; nothing is run."""
    home = Path(os.environ.get("OPAMROOT") or "~/.opam").expanduser()
    try:
        return sorted(d.name for d in home.iterdir() if (d / "bin" / "rocq").is_file())
    except OSError:
        return []


def _no_rocq(command: str = "open") -> str:
    """What to type when rocq is not on the PATH: with the names of the
    switches that have one, so that the line can be copied as it is."""
    found = _switches()
    if not found:
        return ("'rocq' is not on your PATH. Run inside your Rocq environment, e.g.\n"
                "  opam exec --switch=<switch> -- %s %s" % (_ME, command))
    lines = ["'rocq' is not on your PATH. Run inside the opam switch the project is built with:"]
    lines += ["  opam exec --switch=%s -- %s %s" % (name, _ME, command) for name in found[:6]]
    return "\n".join(lines)


def _no_project(where: Path, out) -> None:
    """Said instead of "no trust.json": what is in this folder, and what to type."""
    where = where.resolve()
    files = start.project_files(where) if where.is_dir() else []
    if files:
        print("%s is a Rocq project (%s) that is not set up for rocq-pacta yet.\n" % (where, files[0]),
              file=out)
        _say("  rocq-pacta open     open it in your browser: look around, work on proofs, set it up there", out)
        _say("  rocq-pacta init     or set it up here: choose the theorems to audit; writes trust.json", out)
        return
    print("No project here: %s has no trust.json, and neither has any folder above it.\n" % where,
          file=out)
    _say("  rocq-pacta open           choose a project or a .v file in your browser", out)
    _say("  rocq-pacta open PATH      open a project folder, or a .v file of one", out)
    _say("  rocq-pacta init -C DIR    set up a Rocq project (a folder with a _CoqProject)", out)
    example = example_dir()
    if (example / POLICY_FILE).is_file():
        _say("  rocq-pacta open %s" % example, out)
        print("                            try the example that comes with the tool", file=out)


def cmd_start(args) -> int:
    """`rocq-pacta` with nothing after it. It starts nothing and opens
    nothing: agents type it too, to see what the tool is."""
    print("rocq-pacta %s: %s" % (__version__, _TAGLINE))
    print()
    root = start.find_root(Path("."))
    if root is None:
        _no_project(Path("."), sys.stdout)
    else:
        policy = Policy.load(root)
        print("Project %s  (%s), %s" % (root.name, root, _plural(len(policy.theorems), "audited theorem")))
        print()
        _say("  rocq-pacta open      the review desk in your browser: read, judge, sign")
        _say("  rocq-pacta status    one line per theorem, here in the terminal")
        _say("  rocq-pacta verify    the independent check, for CI")
    print()
    if shutil.which("rocq") is None:
        print(_no_rocq())
    _say("All commands: rocq-pacta --help")
    return OK


def _listing(seen: dict, word: Optional[str], cap: int) -> List[dict]:
    """Which statements to print when none was named: the search results, or
    the ones most likely to be final results."""
    if word is not None:
        return [s for s in seen["statements"] if word.lower() in s["name"].lower()]
    return start.likely_results(seen)


def cmd_audit(args) -> int:
    """Which theorems a set-up project audits, and changing that list."""
    root = Path(args.project).resolve()
    data, base = start.current(root)
    now = [t for t in data.get("theorems") or [] if isinstance(t, str)]
    if args.action and not args.names:
        raise ToolError("name the theorems to %s" % args.action)
    if not args.names:
        print("Audited in %s:" % (root / POLICY_FILE))
        for name in now:
            print("  %s" % name)
        print()
        _say("  rocq-pacta audit add NAME [NAME ...]     audit these too")
        _say("  rocq-pacta audit remove NAME [NAME ...]  stop auditing these")
        print("The page (rocq-pacta open, then \"+ Audit more theorems\") lists the candidates.")
        return OK
    policy = Policy.load(root)
    seen = start.survey(root, policy.coqproject)
    if args.action == "add":
        chosen, problems = start.resolve(args.names, seen["statements"], seen["project"])
        wanted = now + [n for n in chosen if n not in now]
    else:
        problems, gone = [], []
        for typed in args.names:
            hits = [n for n in now if n == typed or n.endswith("." + typed)]
            if len(hits) != 1:
                problems.append("'%s' %s" % (typed, "is not audited" if not hits else
                                "names %d audited theorems; write more of the name" % len(hits)))
            else:
                gone.append(hits[0])
        wanted = [n for n in now if n not in gone]
    if problems:
        for problem in problems:
            print("%s %s" % (_color("error:", "red"), problem), file=sys.stderr)
        return USAGE
    changed, what = start.change(data, wanted, seen)
    if not (what["added"] or what["removed"]):
        print("Nothing changes: %s already audits %s." % (POLICY_FILE, "them" if args.action == "add" else "only what is left"))
        return OK
    start.rewrite(root, changed, base)
    EventLog(root).append("human", "policy_changed", what)
    print("Wrote %s" % (root / POLICY_FILE))
    for name in what["added"]:
        print("  + %s   waits for a person to read and sign it" % name)
    for name in what["removed"]:
        print("  - %s   no longer audited; its sign-offs stay in the ledger" % name)
    for name in what["spec_added"]:
        print("  spec_modules + %s   only a person may change it" % name)
    return OK


def cmd_init(args) -> int:
    root = Path(args.project).resolve()
    if (root / POLICY_FILE).exists():
        raise ToolError("%s is already set up: %s exists. Open it with:\n  %s open %s"
                        % (root, POLICY_FILE, _ME, root))
    files = start.project_files(root) if root.is_dir() else []
    above = start.find_root(root)
    if above is not None and not files and not args.coqproject:
        raise ToolError("%s is inside %s, which is already set up. Open it with:\n  %s open"
                        % (root, above, _ME))
    if args.coqproject:
        coqproject = args.coqproject
    elif not files:
        raise ToolError(
            "%s has no _CoqProject.\nrocq-pacta reads the list of sources from one. A minimal "
            "_CoqProject:\n  -Q theories MyLib\n  theories\n" % root)
    else:
        coqproject = files[0]
    seen = start.survey(root, coqproject)
    found = seen["statements"]
    others = [f for f in files + start.nested_project_files(root) if f != coqproject]

    if not args.theorem:
        cap = 60
        shown = _listing(seen, args.find, cap)
        count = "1 theorem or lemma" if len(found) == 1 else "%d theorems and lemmas" % len(found)
        print("%s: %s, %s (%s)" % (root, _plural(len(seen["project"].files), "file"), count, coqproject))
        if others:
            print("Other project files here: %s (choose one with --coqproject)" % ", ".join(others))
        print()
        if args.find is not None:
            print("Names containing '%s' (%d):" % (args.find, len(shown)))
        else:
            print("Which of them should a person vouch for? Usually the few final results:")
            print("everything they rest on is found for you.")
            print()
            final = shown and all(x["name"] in seen["unused"] for x in shown)
            what = ('Theorems that no other statement uses' if final and shown[0]["kind"] == "Theorem"
                    else 'Stated with the word "Theorem"' if any(x["kind"] == "Theorem" for x in found)
                    else "Statements")
            print("%s (%s):" % (what, "%d" % len(shown) if len(shown) <= cap
                                else "the last %d of %d" % (cap, len(shown))))
        file = None
        for s in shown[-cap:]:
            if s["file"] != file:
                file = s["file"]
                print("  %s" % file)
            mark = "" if s["status"] == "proved" else "  [%s]" % s["status"]
            print("      %s  :%d%s" % (s["name"].split(".")[-1], s["line"], mark))
        if not shown:
            print("  (none)")
        print()
        _say("  rocq-pacta init NAME [NAME ...]    set the project up for these theorems;")
        print("                                     the last part of a name is enough")
        _say("  rocq-pacta init --find WORD        search all %d names" % len(found))
        return OK

    chosen, problems = start.resolve(args.theorem, found, seen["project"])
    if problems:
        for problem in problems:
            print("%s %s" % (_color("error:", "red"), problem), file=sys.stderr)
        _say("\n  rocq-pacta init --find WORD        search all %d names" % len(found), sys.stderr)
        return USAGE
    data = start.draft(coqproject, chosen, seen)
    path = start.write(root, data)

    print("Wrote %s" % path)
    print()
    print("  theorems           what a person is asked to read and sign")
    for name in data["theorems"]:
        print("                       %s" % name)
    print("  spec_modules       the files they are stated in: only a person may change these")
    for name in data["spec_modules"] or ["(none)"]:
        print("                       %s" % name)
    print("  trusted_libraries  installed libraries the sources import: taken on trust, never shown")
    print("                       %s" % ", ".join(data["trusted_libraries"]))
    if data["allowed_rocq_args"]:
        print("  allowed_rocq_args  what %s passes to rocq" % coqproject)
        print("                       %s" % " ".join(data["allowed_rocq_args"]))
    refused = [a for a in seen["args"] if a in start.LOGIC_FLAGS]
    if refused or seen["plugins"]:
        print()
    for arg in refused:
        print("%s %s passes %s, which changes the logic. It was not allowed: add it to "
              "allowed_rocq_args yourself if you mean it." % (_color("note:", "yellow"), coqproject, arg))
    if seen["plugins"]:
        print("%s the sources load OCaml plugins (%s), which run arbitrary code. They were not "
              "allowed: list them under allowed_plugins yourself if you trust them."
              % (_color("note:", "yellow"), ", ".join(seen["plugins"])))
    print()
    print("The review desk shows what these statements rest on.")
    _say("Next:  rocq-pacta open%s" % ("" if root == Path(".").resolve() else " %s" % root))
    return OK


def cmd_open(args) -> int:
    """A project, a source file of one, or nothing at all: then the page
    that opens in the browser asks which project or file to open."""
    target = args.dir or (args.project if args.project != "." else None)
    if shutil.which("rocq") is None:
        raise ToolError(_no_rocq("open %s" % target if target else "open"))
    from .web import serve
    root, file = None, None
    if target is not None:
        found = start.locate(Path(target))      # says what is wrong with the path, if anything
        root, file = found["root"], found["file"]
    else:
        try:
            root = start.locate(Path("."))["root"]
        except ToolError:
            root = None                          # not in a project: start on the page that opens one
    return serve(root, args.port, not args.no_browser, args.editor_url,
                 any_port=args.port is None, file=file)


# --------------------------------------------------------------------- main


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="rocq-pacta", formatter_class=argparse.RawDescriptionHelpFormatter,
        description="Pin and audit what a person must trust about machine-checked Rocq proofs:\n"
                    + _TAGLINE + ".\n\n"
                    "start here:\n"
                    "  rocq-pacta open [PATH]  a project or a .v file, in your browser\n"
                    "  rocq-pacta init         set a Rocq project up: choose the theorems to audit\n"
                    "  rocq-pacta              what this folder is, and what to type next")
    parser.add_argument("--version", action="version", version="rocq-pacta " + __version__)
    parser.set_defaults(func=cmd_start, command=None)
    sub = parser.add_subparsers(dest="command", metavar="command", title="commands")

    def common(p, cache=True):
        p.add_argument("-C", "--project", default=".", help="project directory (default: .)")
        p.add_argument("--jobs", type=int, metavar="N",
                       help="files compiled at once (default: half the physical cores, "
                            "fewer if memory is short; or $ROCQ_PACTA_JOBS)")
        if cache:
            p.add_argument("--no-cache", action="store_true",
                           help="rebuild even if the sources are unchanged")

    p = sub.add_parser("open", help="open a project or a .v file in your browser; with no "
                                    "project here, the page asks which")
    common(p, cache=False)
    p.add_argument("dir", nargs="?", metavar="PATH",
                   help="a project folder, any folder inside one, or a .v file (default: here)")
    p.add_argument("--port", type=int, help="default: 8765, or a free one if that is taken")
    p.add_argument("--no-browser", action="store_true", help="print the address and do not open it")
    p.add_argument("--editor-url", metavar="URL", help="as for serve")
    p.set_defaults(func=cmd_open)

    p = sub.add_parser("init", help="set a Rocq project up: choose the theorems to audit, "
                                    "write trust.json")
    common(p, cache=False)
    p.add_argument("theorem", nargs="*", help="theorems to audit; without any, the project's are listed")
    p.add_argument("--find", metavar="WORD", help="list the statements whose name contains WORD")
    p.add_argument("--coqproject", metavar="FILE", help="the project file (default: _CoqProject)")
    p.set_defaults(func=cmd_init)

    p = sub.add_parser("audit", help="which theorems are audited: list, add or remove them")
    common(p, cache=False)
    p.add_argument("action", nargs="?", choices=("add", "remove"), help="add or remove theorems")
    p.add_argument("names", nargs="*", help="theorem names; the last part of a name is enough")
    p.set_defaults(func=cmd_audit)

    p = sub.add_parser("status", help="one line per audited theorem")
    common(p)
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("show", help="the review sheet: everything a person has to read")
    common(p)
    p.add_argument("theorem", nargs="*", help="theorem name (default: all)")
    p.add_argument("--explicit", action="store_true",
                   help="print with notations, implicit arguments and coercions expanded")
    p.add_argument("--trusted", action="store_true",
                   help="also print the definitions taken from trusted libraries")
    p.set_defaults(func=cmd_show)

    p = sub.add_parser("diff", help="what changed in the trust base since it was signed")
    common(p)
    p.add_argument("theorem", nargs="*", help="theorem name (default: all)")
    p.set_defaults(func=cmd_diff)

    p = sub.add_parser("sign", help="record that a person reviewed a theorem's trust base")
    common(p, cache=False)
    p.add_argument("theorem", nargs="*", help="theorem name")
    p.add_argument("--reviewer", help="'Name <email>' (default: git identity)")
    p.add_argument("--note", help="free-form note stored with the sign-off")
    p.add_argument("--explicit", action="store_true", help="show the sheet with notations expanded")
    p.add_argument("--yes", action="store_true", help="do not ask for confirmation")
    p.set_defaults(func=cmd_sign)

    p = sub.add_parser("verify", help="independent check: clean build, rocqchk, policy, sign-offs")
    common(p, cache=False)
    p.add_argument("--report", metavar="FILE", help="write the full report as JSON")
    p.add_argument("--allow-unsigned", action="store_true",
                   help="do not fail on theorems nobody has signed yet")
    p.add_argument("--strict", action="store_true", help="treat warnings as failures")
    p.add_argument("--skip-rocqchk", action="store_true", help="skip the independent checker")
    p.set_defaults(func=cmd_verify)

    p = sub.add_parser("workspace", help="private copies in which agents work")
    common(p, cache=False)
    p.add_argument("action", choices=["new", "list", "status"])
    p.add_argument("name", nargs="?", default="agent")
    p.set_defaults(func=cmd_workspace)

    p = sub.add_parser("submit", help="the write gate: apply a workspace's changes or turn "
                                      "them into a proposal")
    common(p, cache=False)
    p.add_argument("--workspace", required=True)
    p.add_argument("-m", "--message", help="what changed and why (shown to the reviewer)")
    p.add_argument("--author", help="who or what produced the change")
    p.set_defaults(func=cmd_submit)

    p = sub.add_parser("proposals", help="changes waiting for a person's approval")
    common(p, cache=False)
    p.add_argument("--all", action="store_true", help="include decided and superseded ones")
    p.set_defaults(func=cmd_proposals)

    p = sub.add_parser("proposal", help="show, approve or reject one proposal")
    common(p, cache=False)
    p.add_argument("action", choices=["show", "approve", "reject"])
    p.add_argument("id")
    p.add_argument("--all", action="store_true", help="show diffs of agent-owned files too")
    p.add_argument("--reviewer", help="'Name <email>' (default: git identity)")
    p.add_argument("--note", help="stored with the decision")
    p.add_argument("--yes", action="store_true", help="do not ask for confirmation")
    p.set_defaults(func=cmd_proposal)

    p = sub.add_parser("deps", help="libraries the sources load that are not installed, and the "
                                     "opam packages that would provide them")
    common(p, cache=False)
    p.add_argument("--plan", action="store_true", help="also ask opam what installing them would do "
                                                        "(installs nothing)")
    p.set_defaults(func=cmd_deps)

    p = sub.add_parser("gate", help="git check: did a branch touch files only a person may change")
    common(p, cache=False)
    p.add_argument("--base", default="HEAD", help="git ref to compare with (default: HEAD)")
    p.set_defaults(func=cmd_gate)

    p = sub.add_parser("mutate", help="spec evidence: change the definitions slightly and see "
                                      "whether any proof or example notices")
    common(p, cache=False)
    p.add_argument("--only", metavar="TEXT", help="only definitions whose name contains TEXT")
    p.add_argument("--max", type=int, default=40, metavar="N",
                   help="run at most N mutants that have no result yet (default: 40)")
    p.add_argument("--all", action="store_true", help="run every mutant that has no result yet")
    p.add_argument("--timeout", type=float, default=300, metavar="SECONDS",
                   help="time one file may take to compile (default: 300)")
    p.add_argument("--list", action="store_true", help="show what would run, without running it")
    p.set_defaults(func=cmd_mutate)

    p = sub.add_parser("log", help="the event log")
    common(p, cache=False)
    p.add_argument("--tail", type=int, default=30)
    p.add_argument("--session")
    p.add_argument("--verify", action="store_true", help="check the hash chain")
    p.set_defaults(func=cmd_log)

    p = sub.add_parser("serve", help="the review desk and ledger in your browser (local only)")
    common(p, cache=False)
    p.add_argument("--port", type=int, default=8765, help="0 picks a free port (default: 8765)")
    p.add_argument("--open", action="store_true", help="open the page in your browser")
    p.add_argument("--editor-url", metavar="URL",
                   help="link that opens a source position in your editor; {path} and {line} are "
                        "filled in (default: $ROCQ_PACTA_EDITOR_URL, else %s; '' for none)"
                        % "vscode://file/{path}:{line}")
    p.set_defaults(func=cmd_serve)

    p = sub.add_parser("mcp", help="serve the proof and trust tools to an agent over stdio")
    common(p, cache=False)
    p.add_argument("--workspace", default="agent",
                   help="workspace name or path (created if missing)")
    p.set_defaults(func=cmd_mcp)

    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        try:  # Rocq output is UTF-8; do not let a C locale turn that into a crash
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    if getattr(args, "theorem", None) and args.command == "sign" and len(args.theorem) > 1:
        parser.error("sign takes one theorem at a time")
    if args.command not in (None, "init", "open", "deps"):
        # Like git: a command works from any folder inside the project.
        found = start.find_root(Path(args.project))
        if found is None:
            _no_project(Path(args.project), sys.stderr)
            return USAGE
        args.project = str(found)
    if getattr(args, "jobs", None):
        set_jobs(args.jobs)
    try:
        return args.func(args)
    except (ToolError, PolicyError) as exc:
        sys.stdout.flush()      # what was printed so far comes before the error, also in a file
        print("%s %s" % (_color("error:", "red"), str(exc).strip()), file=sys.stderr)
        return USAGE
    except KeyboardInterrupt:
        return USAGE
