"""Agent workspaces and the write gate.

An agent never edits the project. It gets a workspace, a private copy of the
declared sources, and may change anything there. `submit` is the only way
back, and it is the gate:

  * A change that touches only agent-owned files, leaves the trust base of
    every theorem that has a sign-off as it is, and breaks no theorem that
    was clean is applied at once.
  * Anything else (a spec file, the policy, the file list, a new axiom under
    a signed theorem) becomes a proposal. Nothing is applied until a person
    approves it; the proposal carries the whole change set so that a spec
    change and the proofs adapted to it land together.

What is agent-owned is decided by the project's own policy, never by the copy
in the workspace, and by comparing the workspace with the project directly.
The workspace's bookkeeping is only used to tell "the agent changed this" from
"the project moved on", so tampering with it cannot widen what gets applied.
"""

from __future__ import annotations

import datetime
import fnmatch
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from . import store
from .closure import TrustBase, build_trust_base, diff_against
from .events import EventLog
from .objects import Store
from .policy import POLICY_FILE, Policy, PolicyError
from .toolchain import (Analysis, Project, ToolError, analyze, ensure_gitignore,
                        parse_coqproject, read_sources, sha256_bytes, sha256_json)

WORKSPACES = ".trust/workspaces"
PROPOSALS = ".trust/proposals"
META = ".rocq-pacta-workspace.json"
_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


def _now() -> str:
    now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
    return now.isoformat().replace("+00:00", "Z")


def _hash_of(path: Path) -> Optional[str]:
    return sha256_bytes(path.read_bytes()) if path.is_file() else None


def _declared(root: Path, policy: Policy) -> Tuple[Project, List[str]]:
    project = parse_coqproject(root, policy)
    return project, sorted(set(read_sources(project)) | {POLICY_FILE})


# ---------------------------------------------------------------- workspace


@dataclass
class Change:
    path: str
    kind: str    # added | modified | deleted
    owner: str   # agent | protected
    why: str     # why it is protected


@dataclass
class Workspace:
    root: Path   # the project
    path: Path   # the agent's copy
    name: str

    @property
    def meta_path(self) -> Path:
        return self.path / META

    def meta(self) -> dict:
        try:
            return json.loads(self.meta_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"base": {}}

    def save_meta(self, meta: dict) -> None:
        self.meta_path.write_text(json.dumps(meta, indent=2, sort_keys=True) + "\n",
                                  encoding="utf-8")


def create(root: Path, policy: Policy, name: str) -> Workspace:
    if not _NAME.match(name):
        raise ToolError("workspace names use letters, digits, '.', '_' and '-': %r" % name)
    if not (root / POLICY_FILE).is_file():
        raise ToolError("set the project up first: the gate decides by its %s which files an agent "
                        "may change" % POLICY_FILE)
    path = root / WORKSPACES / name
    if path.exists():
        raise ToolError("workspace %s already exists (%s)" % (name, path))
    _, files = _declared(root, policy)
    base = {}
    for rel in files:
        data = (root / rel).read_bytes()
        dest = path / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        base[rel] = sha256_bytes(data)
    ws = Workspace(root=root, path=path, name=name)
    ws.save_meta({"project": str(root), "name": name, "created_at": _now(), "base": base})
    ensure_gitignore(root)
    EventLog(root).append("system", "workspace_created", {"workspace": name, "files": len(base)})
    return ws


def open_workspace(root: Path, ref: str) -> Workspace:
    candidate = root / WORKSPACES / ref
    path = candidate if candidate.is_dir() else Path(ref).resolve()
    if not (path / META).is_file():
        raise ToolError("no workspace %r (create one with: rocq-pacta workspace new %s)" % (ref, ref))
    return Workspace(root=root, path=path, name=path.name)


def list_workspaces(root: Path) -> List[str]:
    base = root / WORKSPACES
    if not base.is_dir():
        return []
    return sorted(p.name for p in base.iterdir() if (p / META).is_file())


def owner_of(path: str, policy: Policy, project: Optional[Project],
             proposed: Optional[Project]) -> Tuple[str, str]:
    """('agent', '') or ('protected', reason), under the project's own policy."""
    if path == POLICY_FILE:
        return "protected", "the trust policy"
    if path == policy.coqproject:
        return "protected", "the list of source files"
    module = None
    for candidate in (project, proposed):
        if candidate is not None and path in candidate.modules:
            module = candidate.modules[path]
            break
    if module is not None and policy.classify(module) == "spec":
        return "protected", "spec module %s" % module
    if any(fnmatch.fnmatchcase(path, pattern) for pattern in policy.agent_paths):
        return "agent", ""
    return "protected", "not listed in agent_paths"


@dataclass
class View:
    """The project and the workspace side by side."""
    policy: Policy                    # the project's policy: decides ownership
    proposed_policy: Policy           # the workspace's copy: may be a proposal
    project: Optional[Project]
    proposed: Project
    paths: List[str]


def view(ws: Workspace) -> View:
    policy = Policy.load(ws.root)
    proposed_policy = Policy.load(ws.path)
    try:
        project, files = _declared(ws.root, policy)
    except ToolError:
        project, files = None, [POLICY_FILE, policy.coqproject]
    proposed, proposed_files = _declared(ws.path, proposed_policy)
    # Only paths one of the two sides declares. The workspace's own bookkeeping
    # is never a source of paths: the agent can write to it.
    paths = sorted(set(files) | set(proposed_files))
    for rel in paths:
        parts = Path(rel).parts
        if os.path.isabs(rel) or ".." in parts or (parts and parts[0] == ".trust"):
            raise ToolError("refusing to track %s" % rel)
    return View(policy, proposed_policy, project, proposed, paths)


def sync(ws: Workspace, v: Optional[View] = None) -> Tuple[List[str], List[str]]:
    """Bring files the agent has not touched up to date with the project.
    Returns (refreshed, conflicts); a conflict is a file both sides changed."""
    v = v or view(ws)
    meta = ws.meta()
    base: Dict[str, Optional[str]] = meta.setdefault("base", {})
    refreshed: List[str] = []
    conflicts: List[str] = []
    for rel in v.paths:
        in_project = _hash_of(ws.root / rel)
        in_workspace = _hash_of(ws.path / rel)
        known = base.get(rel)
        if in_project == in_workspace:
            base[rel] = in_project
        elif in_workspace == known:
            target = ws.path / rel
            if in_project is None:
                target.unlink()
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes((ws.root / rel).read_bytes())
            base[rel] = in_project
            refreshed.append(rel)
        elif in_project != known:
            conflicts.append(rel)
    ws.save_meta(meta)
    return refreshed, conflicts


def changes(ws: Workspace, v: Optional[View] = None) -> List[Change]:
    """Every tracked file whose content differs between workspace and project."""
    v = v or view(ws)
    out: List[Change] = []
    for rel in v.paths:
        in_project = _hash_of(ws.root / rel)
        in_workspace = _hash_of(ws.path / rel)
        if in_project == in_workspace:
            continue
        kind = "added" if in_project is None else "deleted" if in_workspace is None else "modified"
        owner, why = owner_of(rel, v.policy, v.project, v.proposed)
        out.append(Change(rel, kind, owner, why))
    return out


# --------------------------------------------------------------------- gate


def evaluate(root: Path, policy: Policy, fresh: bool,
             build_dir: Optional[Path] = None,
             store: Optional[Store] = None) -> Tuple[Analysis, Dict[str, TrustBase]]:
    analysis = analyze(root, policy, fresh=fresh, with_rocqchk=False, build_dir=build_dir,
                       store=store)
    bases = {r["request"]: build_trust_base(analysis.dump, r, policy)
             for r in analysis.dump["roots"]}
    return analysis, bases


def _impact(theorem: str, before: Optional[TrustBase], after: Optional[TrustBase],
            signed: bool) -> dict:
    entry = {
        "theorem": theorem,
        "signed_before": signed,
        "before": None if before is None else
        {"trust_hash": before.trust_hash, "proved": before.proved, "errors": before.errors},
        "after": None if after is None else
        {"trust_hash": after.trust_hash, "proved": after.proved, "errors": after.errors,
         "warnings": after.warnings},
        "diff": None,
    }
    if before is not None and after is not None and before.trust_hash != after.trust_hash:
        record = store.make_record(before, "", "", "")
        entry["diff"] = diff_against(record, after)
    return entry


def assess(ws: Workspace, do_sync: bool, fresh: bool) -> dict:
    """What the gate would do with the workspace as it stands. Applies
    nothing; with do_sync it refreshes files the agent has not touched."""
    result: dict = {"changes": [], "reasons": [], "refreshed": [], "conflicts": [],
                    "error": None, "impact": [], "after": {}}
    try:
        v = view(ws)
        if do_sync:
            result["refreshed"], result["conflicts"] = sync(ws, v)
            v = view(ws)
    except (ToolError, PolicyError) as exc:
        result["error"] = "the workspace is not a valid project: %s" % str(exc).strip()
        return result
    result["view"] = v
    if result["conflicts"]:
        result["error"] = ("the project changed these files after you did: %s. Reconcile your "
                           "copy with the project's version, then submit again."
                           % ", ".join(result["conflicts"]))
        return result

    found = changes(ws, v)
    result["found"] = found
    result["changes"] = [c.__dict__ for c in found]

    # The proposed state has to build before anyone looks at it. The build
    # lives under the project, not in the workspace: the agent can write to
    # the workspace, and must not be able to hand the gate a prepared .vo.
    try:
        _, after = evaluate(ws.path, v.proposed_policy, fresh=fresh,
                            build_dir=ws.root / ".trust" / "gate" / ws.name,
                            store=Store.for_project(ws.root))
    except (ToolError, PolicyError) as exc:
        result["error"] = "the workspace does not build:\n%s" % str(exc).strip()
        return result
    result["after"] = after
    try:
        _, before = evaluate(ws.root, v.policy, fresh=False)
    except (ToolError, PolicyError):
        before = {}  # a broken project cannot be made worse

    signoffs = store.load(ws.root)["signoffs"]
    reasons: List[str] = result["reasons"]
    for c in found:
        if c.owner == "protected":
            reasons.append("%s is %s" % (c.path, c.why))
    for theorem in v.policy.theorems:
        tb_before, tb_after = before.get(theorem), after.get(theorem)
        signed = (tb_before is not None
                  and store.state(signoffs.get(theorem), tb_before) == "signed")
        result["impact"].append(_impact(theorem, tb_before, tb_after, signed))
        if tb_after is None:
            continue  # only possible with a policy change, already a reason
        record = signoffs.get(theorem)
        moved = tb_before is None or tb_after.trust_hash != tb_before.trust_hash
        if record is not None and moved and tb_after.trust_hash != record.get("trust_hash"):
            # Also while a sign-off is stale: a person is in the middle of a
            # review, and what they are reviewing must not shift under them.
            reasons.append("the trust base of %s has a sign-off on record and would change"
                           % theorem)
        if tb_before is not None and not tb_before.errors and tb_after.errors:
            reasons.append("%s is clean now and would not be: %s" % (theorem, tb_after.errors[0]))
    return result


def submit(ws: Workspace, message: str, session: Optional[str] = None,
           author: Optional[str] = None, actor: str = "agent") -> dict:
    """Run the gate. Returns a dict with 'outcome' in
    nothing | rejected | applied | proposal. `actor` is who pressed submit:
    the agent, or a person on its behalf from the review desk. The gate is
    the same for both."""
    assessed = assess(ws, do_sync=True, fresh=True)
    result = {key: assessed[key] for key in
              ("changes", "reasons", "refreshed", "conflicts", "error", "impact")}
    result.update({"message": message, "proposal": None})
    found: List[Change] = assessed.get("found", [])

    if result["error"]:
        result["outcome"] = "rejected"
    elif not found:
        result["outcome"] = "nothing"
    elif result["reasons"]:
        result["proposal"] = _create_proposal(ws, assessed["view"], found, message,
                                              result["reasons"], result["impact"], session, author)
        result["outcome"] = "proposal"
    else:
        for c in found:
            target = ws.root / c.path
            if c.kind == "deleted":
                target.unlink()
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes((ws.path / c.path).read_bytes())
        sync(ws)
        result["outcome"] = "applied"

    EventLog(ws.root).append(actor, "submit", {
        "workspace": ws.name, "outcome": result["outcome"], "message": message,
        "changes": result["changes"], "reasons": result["reasons"],
        "proposal": result["proposal"], "error": result["error"]}, session=session)
    return result


# ------------------------------------------------------------------- git


def git_changes(root: Path, policy: Policy, base: str) -> dict:
    """For changes that did not come through a workspace (a branch, a pull
    request): which files differ from `base`, and which of them only a
    person may change."""
    import subprocess

    def git(*argv: str) -> List[str]:
        try:
            proc = subprocess.run(["git", "-C", str(root)] + list(argv), capture_output=True, text=True)
        except OSError as exc:
            raise ToolError("git could not be run: %s" % exc)
        if proc.returncode != 0:
            raise ToolError("git %s failed: %s" % (" ".join(argv), proc.stderr.strip()))
        return [line for line in proc.stdout.splitlines() if line]

    base = (base or "HEAD").strip()
    if not base or base.startswith("-"):
        raise ToolError("'%s' is not a git revision" % base)
    changed = set(git("diff", "--name-only", "--relative", base, "--", "."))
    changed |= set(git("ls-files", "--others", "--exclude-standard", "--", "."))
    project = parse_coqproject(root, policy)
    tracked = set(read_sources(project)) | {POLICY_FILE}
    files = []
    for path in sorted(changed):
        if path == store.SIGNOFF_FILE:
            owner, why = "protected", "the sign-offs"
        elif path in tracked or path == policy.coqproject or path.endswith(".v"):
            owner, why = owner_of(path, policy, project, None)
        else:
            continue
        files.append({"path": path, "owner": owner, "why": why})
    return {"base": base, "files": files,
            "protected": [f["path"] for f in files if f["owner"] == "protected"]}


# ---------------------------------------------------------------- proposals


def _proposal_path(root: Path, proposal_id: str) -> Path:
    return root / PROPOSALS / (proposal_id + ".json")


def _create_proposal(ws: Workspace, v: View, found: List[Change], message: str,
                     reasons: List[str], impact: List[dict], session: Optional[str],
                     author: Optional[str]) -> str:
    files = {}
    base = {}
    for c in found:
        base[c.path] = _hash_of(ws.root / c.path)
        files[c.path] = (None if c.kind == "deleted"
                         else (ws.path / c.path).read_text(encoding="utf-8"))
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d")
    proposal_id = "p-%s-%s" % (stamp, sha256_json([files, base, message])[:8])

    # A newer proposal from the same workspace replaces its open predecessors.
    for old in list_proposals(ws.root):
        if old["status"] == "open" and old.get("workspace") == ws.name and old["id"] != proposal_id:
            old["status"] = "superseded"
            old["superseded_by"] = proposal_id
            _save_proposal(ws.root, old)

    _save_proposal(ws.root, {
        "format": "rocq-pacta-proposal/1",
        "id": proposal_id,
        "status": "open",
        "created_at": _now(),
        "workspace": ws.name,
        "session": session,
        "author": author,
        "message": message,
        "reasons": reasons,
        "changes": [c.__dict__ for c in found],
        "base": base,
        "files": files,
        "impact": impact,
    })
    return proposal_id


def _save_proposal(root: Path, proposal: dict) -> None:
    path = _proposal_path(root, proposal["id"])
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(proposal, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    os.replace(str(tmp), str(path))


def list_proposals(root: Path) -> List[dict]:
    folder = root / PROPOSALS
    if not folder.is_dir():
        return []
    out = []
    for path in sorted(folder.glob("p-*.json")):
        try:
            out.append(json.loads(path.read_text(encoding="utf-8")))
        except ValueError:
            continue
    return sorted(out, key=lambda p: p.get("created_at", ""))


def load_proposal(root: Path, ref: str) -> dict:
    matches = [p for p in list_proposals(root) if p["id"] == ref or p["id"].endswith(ref)]
    if len(matches) != 1:
        raise ToolError("'%s' does not name exactly one proposal" % ref)
    return matches[0]


def decide(root: Path, ref: str, approve: bool, reviewer: str, note: str) -> dict:
    """A person's decision on a proposal. Approval writes the whole change set
    into the project, provided the project still looks the way it did when the
    proposal was made."""
    proposal = load_proposal(root, ref)
    if proposal["status"] != "open":
        raise ToolError("proposal %s is already %s" % (proposal["id"], proposal["status"]))
    if approve:
        moved = [path for path, expected in proposal["base"].items()
                 if _hash_of(root / path) != expected]
        if moved:
            raise ToolError("the project changed since this proposal was made (%s); "
                            "ask for a fresh submit" % ", ".join(sorted(moved)))
        for path, content in proposal["files"].items():
            target = root / path
            if content is None:
                if target.exists():
                    target.unlink()
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(content, encoding="utf-8")
        # The workspace's files now descend from what was just written: later
        # edits there are the agent's changes, not a conflict with the project.
        try:
            ws = open_workspace(root, proposal.get("workspace") or "")
            meta = ws.meta()
            for path in proposal["files"]:
                meta.setdefault("base", {})[path] = _hash_of(root / path)
            ws.save_meta(meta)
        except ToolError:
            pass
    proposal["status"] = "approved" if approve else "rejected"
    proposal["decided_by"] = reviewer
    proposal["decided_at"] = _now()
    proposal["decision_note"] = note
    _save_proposal(root, proposal)
    EventLog(root).append("human", "proposal_" + proposal["status"], {
        "proposal": proposal["id"], "reviewer": reviewer, "note": note,
        "files": sorted(proposal["files"])})
    return proposal
