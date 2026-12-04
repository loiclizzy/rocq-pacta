"""The independent check: clean build, rocqchk, policy, sign-offs.

One implementation for the command line, CI and the web UI. It returns a
report (plain data, what `verify --report` writes) and, when the project
built, the objects the callers render from.
"""

from __future__ import annotations

import datetime
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Optional, Tuple

from . import __version__, store
from .closure import TrustBase, build_trust_base, diff_against
from .policy import Policy, PolicyError
from .toolchain import Analysis, LintError, ToolError, analyze, git_state


@dataclass
class Context:
    policy: Policy
    analysis: Analysis
    bases: Dict[str, TrustBase]
    signoffs: Dict[str, dict]


def run(root: Path, allow_unsigned: bool = False, strict: bool = False,
        skip_rocqchk: bool = False) -> Tuple[dict, Optional[Context]]:
    started = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
    report: dict = {
        "format": "rocq-pacta-report/1",
        "tool_version": __version__,
        "generated_at": started.isoformat().replace("+00:00", "Z"),
        "project": str(root),
        "ok": False,
        "problems": [],
    }
    problems = report["problems"]

    try:
        policy = Policy.load(root)
        # The check of record: nothing reused, everything rebuilt in an empty directory.
        analysis = analyze(root, policy, fresh=True, with_rocqchk=not skip_rocqchk, clean=True)
    except LintError as exc:
        report["lint"] = exc.lint
        problems.append(str(exc))
        return report, None
    except (ToolError, PolicyError) as exc:
        problems.append("could not build and analyse the project:\n%s" % str(exc).strip())
        return report, None

    bases = {r["request"]: build_trust_base(analysis.dump, r, policy)
             for r in analysis.dump["roots"]}
    signoffs = store.load(root)["signoffs"]
    report.update({
        "toolchain": analysis.info,
        "environment": {k: os.environ[k] for k in ("ROCQPATH", "COQPATH", "ROCQLIB", "COQLIB")
                        if k in os.environ},
        "source": {"tree_hash": analysis.tree_hash, "files": analysis.manifest,
                   "git": git_state(root)},
        "policy": {"file": policy.path.name, "sha256": policy.digest,
                   "spec_modules": policy.spec_modules,
                   "trusted_libraries": policy.trusted_libraries,
                   "allowed_axioms": policy.allowed_axioms},
        "commands": analysis.log.entries,
        "lint": analysis.lint,
        "rocqchk": analysis.rocqchk,
        "theorems": [],
    })
    if analysis.rocqchk is not None and not analysis.rocqchk["ok"]:
        problems.append("rocqchk rejected the compiled libraries:\n%s"
                        % analysis.rocqchk["output"][-2000:])

    for name in policy.theorems:
        tb = bases[name]
        record = signoffs.get(name)
        state = store.state(record, tb)
        for m in tb.errors:
            problems.append("%s: %s" % (name, m))
        if strict:
            for m in tb.warnings:
                problems.append("%s: %s (warning, --strict)" % (name, m))
        if state == "unsigned" and not allow_unsigned:
            problems.append("%s: nobody has signed off the statement (rocq-pacta sign)" % name)
        if state == "stale":
            d = diff_against(record, tb)
            touched = [e["name"] for e in d["changed"] + d["added"] + d["removed"]]
            what = []
            if d["statement"]:
                what.append("the statement")
            if touched:
                what.append(", ".join(touched[:5]) + (" ..." if len(touched) > 5 else ""))
            what += ["new assumption " + a for a in d["assumptions_added"]]
            problems.append("%s: the trust base changed after it was signed (%s); "
                            "review with 'rocq-pacta diff' and sign again"
                            % (name, "; ".join(what) or "classification"))
        report["theorems"].append({
            "name": name,
            "proved": tb.proved,
            "trust_hash": tb.trust_hash,
            "statement": tb.statement,
            "signoff": {"state": state,
                        "reviewer": record.get("reviewer") if record else None,
                        "signed_at": record.get("signed_at") if record else None,
                        "trust_hash": record.get("trust_hash") if record else None},
            "review_lines": tb.review_lines,
            "subjects": [i.name for i in tb.by_role("subject")],
            "spec": [i.name for i in tb.by_role("spec")],
            "outside_spec": [i.name for i in tb.by_role("outside_spec")],
            "trusted": [i.name for i in tb.by_role("trusted")],
            "assumptions": tb.assumptions,
            "errors": tb.errors,
            "warnings": tb.warnings,
        })
    report["ok"] = not problems
    return report, Context(policy, analysis, bases, signoffs)
